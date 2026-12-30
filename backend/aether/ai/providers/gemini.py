"""Google AI Studio / Gemini REST API provider implementing the common AIProvider contract."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import threading
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Iterable, Sequence

import httpx

from aether.ai.providers.base import (
    AIProviderError,
    ChatMessage,
    GenerateResult,
    GenerationOptions,
    ModelInfo,
    ModelNotFoundError,
    ProviderCapabilities,
    ProviderHealth,
    ProviderUnavailableError,
    StreamChunk,
)
from aether.config.logging_setup import redact_text

_logger = logging.getLogger("aether.ai.providers.gemini")

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.5-pro",
)
DEFAULT_GEMINI_RETRY_DELAYS: tuple[float, ...] = (1.0, 2.0, 4.0)
_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 503})

_SAFE_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")


def normalize_gemini_model_name(model: str) -> str:
    """Strip optional 'models/' prefix and validate model identifier characters."""
    cleaned = model.strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :]
    if not _SAFE_MODEL_NAME_RE.match(cleaned):
        raise ValueError(f"Nieprawidłowa nazwa modelu Google Gemini: {model!r}")
    return cleaned


def _extract_gemini_text(payload: dict[str, Any]) -> tuple[str, bool, int | None]:
    """Extract assistant text delta, finish flag, and token count from a Gemini REST response."""
    candidates = payload.get("candidates")
    text_parts: list[str] = []
    done = False
    if isinstance(candidates, list) and candidates:
        first = candidates[0] if isinstance(candidates[0], dict) else {}
        content = first.get("content") if isinstance(first.get("content"), dict) else {}
        parts = content.get("parts") if isinstance(content.get("parts"), list) else []
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                if part.get("thought") is True:
                    continue
                text_parts.append(part["text"])
        finish_reason = first.get("finishReason")
        if isinstance(finish_reason, str) and finish_reason not in {"", "FINISH_REASON_UNSPECIFIED"}:
            done = True

    usage = payload.get("usageMetadata") if isinstance(payload.get("usageMetadata"), dict) else {}
    eval_count = usage.get("candidatesTokenCount")
    if not isinstance(eval_count, int):
        eval_count = None
    return "".join(text_parts), done, eval_count


class GeminiProvider:
    """Async adapter for Google AI Studio / Gemini API with secret redaction and 429/503 retry."""

    def __init__(
        self,
        api_key_provider: Callable[[], str | None],
        *,
        base_url: str = DEFAULT_GEMINI_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 45.0,
        retry_delays: Sequence[float] = DEFAULT_GEMINI_RETRY_DELAYS,
        extra_secrets_provider: Callable[[], Iterable[str]] | None = None,
    ) -> None:
        self._api_key_provider = api_key_provider
        self._base_url = base_url.strip().rstrip("/")
        self._retry_delays: tuple[float, ...] = tuple(
            max(0.0, float(d)) for d in retry_delays
        )[:3]
        self._extra_secrets_provider = extra_secrets_provider or (lambda: ())
        self._timeout = httpx.Timeout(connect=5.0, read=timeout_seconds, write=15.0, pool=5.0)
        self._has_custom_transport = transport is not None
        self._client = httpx.AsyncClient(transport=transport, timeout=self._timeout)
        self._home_loop: asyncio.AbstractEventLoop | None = None
        self._usage_lock = threading.Lock()
        # Daily statistics: called for every generation request and for its token counts.
        self.on_request: Callable[[], None] = lambda: None
        self.on_tokens: Callable[[int, int], None] = lambda _prompt, _output: None
        self._usage: dict[str, int] = {
            "requests": 0,
            "failed_requests": 0,
            "prompt_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
        }

    def bind_home_loop(self) -> None:
        """Remember the loop that owns the shared connection pool."""
        self._home_loop = asyncio.get_running_loop()

    @asynccontextmanager
    async def _client_for_current_loop(self) -> AsyncIterator[httpx.AsyncClient]:
        """Pooled connections belong to one event loop; tools running in worker threads get their own client.

        Reusing the shared client from another loop fails with "bound to a different event loop",
        which used to break Screen Vision and Plugin Factory right after any normal chat request.
        """
        if self._has_custom_transport or self._home_loop in (None, asyncio.get_running_loop()):
            yield self._client
            return
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            yield client

    def _count_request(self, *, failed: bool) -> None:
        with self._usage_lock:
            self._usage["requests"] += 1
            if failed:
                self._usage["failed_requests"] += 1
        self.on_request()

    def _count_tokens(self, payload: dict[str, Any]) -> None:
        usage = payload.get("usageMetadata")
        if not isinstance(usage, dict):
            return

        def number(key: str) -> int:
            value = usage.get(key)
            return value if isinstance(value, int) and value > 0 else 0

        prompt = number("promptTokenCount")
        output = number("candidatesTokenCount") + number("thoughtsTokenCount")
        with self._usage_lock:
            self._usage["prompt_tokens"] += prompt
            self._usage["output_tokens"] += output
            self._usage["total_tokens"] += number("totalTokenCount") or prompt + output
        self.on_tokens(prompt, output)

    def usage_snapshot(self) -> dict[str, int]:
        """Counters since backend start; contains numbers only."""
        with self._usage_lock:
            return dict(self._usage)

    @property
    def name(self) -> str:
        return "gemini"

    @property
    def base_url(self) -> str:
        return self._base_url

    def has_api_key(self) -> bool:
        key = self._api_key_provider()
        return bool(key and key.strip())

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, local=False, requires_network=True)

    def _require_api_key(self) -> str:
        key = self._api_key_provider()
        if not key or not key.strip():
            raise ProviderUnavailableError(
                "Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Ustawienia → AI / Gemini."
            )
        return key.strip()

    def _auth_headers(self, api_key: str) -> dict[str, str]:
        # Pass the API key strictly via HTTP header — never in URL query parameters.
        return {"x-goog-api-key": api_key}

    def _collect_extra_secrets(self, api_key: str) -> tuple[str, ...]:
        secrets: list[str] = [api_key]
        try:
            for item in self._extra_secrets_provider():
                if isinstance(item, str) and len(item) >= 6:
                    secrets.append(item)
        except Exception:
            pass
        return tuple(secrets)

    def _redact_outbound(self, text: str, api_key: str) -> str:
        """Mandatory secret masking applied to EVERY outbound text before reaching Gemini API."""
        return redact_text(text, extra_secrets=self._collect_extra_secrets(api_key))

    def _raise_for_http_error(self, status_code: int, *, model: str | None = None) -> None:
        if status_code in (401, 403):
            raise AIProviderError(
                "Nieprawidłowy lub odrzucony klucz API Google Gemini (HTTP 401/403). "
                "Sprawdź klucz w Ustawienia → AI / Gemini."
            )
        if status_code == 404:
            if model:
                raise ModelNotFoundError(
                    f"Model Google Gemini '{model}' nie został znaleziony w Google AI Studio (HTTP 404). "
                    "Wybierz dostępny model w Ustawienia → AI / Gemini."
                )
            raise AIProviderError("Endpoint Google Gemini API nie został znaleziony (HTTP 404).")
        if status_code == 429:
            raise AIProviderError(
                "Przekroczono limit zapytań Google Gemini API (HTTP 429) po ponowieniach. "
                "Spróbuj ponownie za chwilę."
            )
        if status_code == 503:
            raise AIProviderError(
                "Usługa Google Gemini API jest chwilowo przeciążona (HTTP 503) po ponowieniach. "
                "Spróbuj ponownie za chwilę."
            )
        raise AIProviderError(f"Błąd usługi Google Gemini API (HTTP {status_code}).")

    def _build_request_body(
        self,
        messages: Sequence[ChatMessage],
        *,
        api_key: str,
        options: GenerationOptions | None,
    ) -> dict[str, Any]:
        opts = options or GenerationOptions()
        system_chunks: list[str] = []
        contents: list[dict[str, Any]] = []

        for msg in messages:
            safe_content = self._redact_outbound(msg.content, api_key)
            if msg.role == "system":
                if safe_content.strip():
                    system_chunks.append(safe_content.strip())
            elif msg.role == "assistant":
                contents.append({"role": "model", "parts": [{"text": safe_content}]})
            else:
                parts: list[dict[str, Any]] = []
                for mime_type, img_bytes in getattr(msg, "images", ()) or ():
                    if img_bytes:
                        parts.append(
                            {
                                "inline_data": {
                                    "mime_type": mime_type or "image/png",
                                    "data": base64.b64encode(img_bytes).decode("ascii"),
                                }
                            }
                        )
                parts.append({"text": safe_content})
                contents.append({"role": "user", "parts": parts})

        if not contents:
            contents.append({"role": "user", "parts": [{"text": ""}]})

        generation_config: dict[str, Any] = {
            "temperature": opts.temperature,
        }
        if opts.json_mode:
            generation_config["response_mime_type"] = "application/json"

        max_tokens = (
            opts.num_predict
            or opts.extra.get("max_output_tokens")
            or opts.extra.get("num_predict")
        )
        if isinstance(max_tokens, int) and max_tokens > 0:
            generation_config["maxOutputTokens"] = max_tokens

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_chunks:
            body["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_chunks)}],
            }
        return body

    async def _send_with_retry(
        self,
        method: str,
        url: str,
        *,
        api_key: str,
        operation_label: str,
        json_body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Execute an HTTP request with bounded exponential backoff retry on HTTP 429 and 503."""
        max_attempts = len(self._retry_delays) + 1
        is_generation = method == "POST"
        kwargs: dict[str, Any] = {"headers": self._auth_headers(api_key)}
        if json_body is not None:
            kwargs["json"] = json_body
        if timeout is not None:
            kwargs["timeout"] = timeout

        async with self._client_for_current_loop() as client:
            attempt = 0
            while True:
                try:
                    resp = await client.request(method, url, **kwargs)
                except httpx.HTTPError:
                    if is_generation:
                        self._count_request(failed=True)
                    raise
                if is_generation:
                    self._count_request(failed=resp.status_code != 200)
                if resp.status_code not in _RETRYABLE_STATUS_CODES or attempt >= len(self._retry_delays):
                    return resp
                delay = self._retry_delays[attempt]
                attempt += 1
                _logger.warning(
                    "Gemini API transient HTTP %d during %s (attempt %d/%d); retrying in %.2fs",
                    resp.status_code,
                    operation_label,
                    attempt,
                    max_attempts,
                    delay,
                )
                await asyncio.sleep(delay)

    async def health_check(self) -> ProviderHealth:
        api_key = self._api_key_provider()
        if not api_key or not api_key.strip():
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Ustawienia → AI / Gemini.",
            )
        cleaned_key = api_key.strip()
        try:
            resp = await self._send_with_retry(
                "GET",
                f"{self._base_url}/models",
                api_key=cleaned_key,
                operation_label="health_check",
                timeout=5.0,
            )
        except httpx.TimeoutException:
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Przekroczono limit czasu połączenia z Google Gemini API.",
            )
        except httpx.HTTPError:
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Nie można połączyć się z usługą Google Gemini API (błąd sieci).",
            )

        if resp.status_code == 200:
            return ProviderHealth(
                provider=self.name,
                available=True,
                base_url=self._base_url,
                details="Google AI Studio (Gemini API) odpowiada poprawnie.",
            )
        if resp.status_code in (401, 403):
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Nieprawidłowy lub odrzucony klucz API Google Gemini (HTTP 401/403).",
            )
        if resp.status_code == 429:
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Przekroczono limit zapytań Google Gemini API (HTTP 429).",
            )
        if resp.status_code == 503:
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Usługa Google Gemini API jest chwilowo przeciążona (HTTP 503).",
            )
        return ProviderHealth(
            provider=self.name,
            available=False,
            base_url=self._base_url,
            details=f"Google Gemini API zwróciło kod HTTP {resp.status_code}.",
        )

    async def list_models(self) -> list[ModelInfo]:
        api_key = self._require_api_key()
        try:
            resp = await self._send_with_retry(
                "GET",
                f"{self._base_url}/models",
                api_key=api_key,
                operation_label="list_models",
                timeout=8.0,
            )
        except httpx.TimeoutException as exc:
            raise ProviderUnavailableError(
                "Przekroczono limit czasu podczas pobierania listy modeli Google Gemini."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "Nie można połączyć się z usługą Google Gemini API (błąd sieci)."
            ) from exc

        if resp.status_code != 200:
            self._raise_for_http_error(resp.status_code)

        try:
            payload = resp.json()
        except json.JSONDecodeError as exc:
            raise AIProviderError("Google Gemini API zwróciło niepoprawną odpowiedź JSON.") from exc

        raw_models = payload.get("models", []) if isinstance(payload, dict) else []
        models: list[ModelInfo] = []
        seen: set[str] = set()
        for entry in raw_models:
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            methods = entry.get("supportedGenerationMethods")
            if isinstance(methods, list) and "generateContent" not in methods:
                continue
            raw_name = str(entry["name"])
            short_name = raw_name[len("models/") :] if raw_name.startswith("models/") else raw_name
            if not _SAFE_MODEL_NAME_RE.match(short_name) or short_name in seen:
                continue
            if not short_name.lower().startswith("gemini"):
                continue
            seen.add(short_name)
            models.append(ModelInfo(name=short_name, family="gemini"))

        if not models:
            return [ModelInfo(name=m, family="gemini") for m in DEFAULT_GEMINI_MODELS]
        return models

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        options: GenerationOptions | None = None,
    ) -> GenerateResult:
        api_key = self._require_api_key()
        clean_model = normalize_gemini_model_name(model)
        body = self._build_request_body(messages, api_key=api_key, options=options)

        try:
            resp = await self._send_with_retry(
                "POST",
                f"{self._base_url}/models/{clean_model}:generateContent",
                api_key=api_key,
                operation_label=f"generate:{clean_model}",
                json_body=body,
            )
        except httpx.TimeoutException as exc:
            raise ProviderUnavailableError(
                "Przekroczono limit czasu odpowiedzi z Google Gemini API."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "Nie można połączyć się z usługą Google Gemini API (błąd sieci)."
            ) from exc

        if resp.status_code != 200:
            self._raise_for_http_error(resp.status_code, model=clean_model)

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise AIProviderError("Google Gemini API zwróciło niepoprawny JSON.") from exc

        if not isinstance(data, dict):
            raise AIProviderError("Google Gemini API zwróciło nieoczekiwany format odpowiedzi.")

        self._count_tokens(data)
        content, _, eval_count = _extract_gemini_text(data)
        safe_content = self._redact_outbound(content, api_key)
        return GenerateResult(
            model=clean_model,
            content=safe_content,
            done=True,
            eval_count=eval_count,
        )

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        options: GenerationOptions | None = None,
    ) -> AsyncIterator[StreamChunk]:
        api_key = self._require_api_key()
        clean_model = normalize_gemini_model_name(model)
        body = self._build_request_body(messages, api_key=api_key, options=options)
        max_attempts = len(self._retry_delays) + 1

        try:
            for attempt in range(max_attempts):
                retry_delay: float | None = None
                async with self._client.stream(
                    "POST",
                    f"{self._base_url}/models/{clean_model}:streamGenerateContent",
                    params={"alt": "sse"},
                    headers=self._auth_headers(api_key),
                    json=body,
                ) as resp:
                    self._count_request(failed=resp.status_code != 200)
                    if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < len(self._retry_delays):
                        retry_delay = self._retry_delays[attempt]
                        _logger.warning(
                            "Gemini API transient HTTP %d during stream:%s (attempt %d/%d); retrying in %.2fs",
                            resp.status_code,
                            clean_model,
                            attempt + 1,
                            max_attempts,
                            retry_delay,
                        )
                    elif resp.status_code != 200:
                        self._raise_for_http_error(resp.status_code, model=clean_model)
                    else:
                        # Usage is cumulative across chunks: count only the most recent one.
                        last_usage: dict[str, Any] = {}
                        async for line in resp.aiter_lines():
                            stripped = line.strip()
                            if not stripped or not stripped.startswith("data:"):
                                continue
                            raw_json = stripped[len("data:") :].strip()
                            if not raw_json or raw_json == "[DONE]":
                                continue
                            try:
                                chunk_data = json.loads(raw_json)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(chunk_data, dict):
                                continue
                            if isinstance(chunk_data.get("error"), dict):
                                err_code = chunk_data["error"].get("code")
                                if isinstance(err_code, int):
                                    self._raise_for_http_error(err_code, model=clean_model)
                                raise AIProviderError("Błąd podczas strumieniowania odpowiedzi Google Gemini.")

                            if "usageMetadata" in chunk_data:
                                last_usage = chunk_data
                            delta, done, eval_count = _extract_gemini_text(chunk_data)
                            if delta or done:
                                safe_delta = self._redact_outbound(delta, api_key) if delta else ""
                                yield StreamChunk(
                                    model=clean_model,
                                    delta=safe_delta,
                                    done=done,
                                    eval_count=eval_count,
                                )
                        self._count_tokens(last_usage)
                        return

                if retry_delay is not None:
                    await asyncio.sleep(retry_delay)
        except httpx.TimeoutException as exc:
            raise ProviderUnavailableError(
                "Przekroczono limit czasu strumieniowania odpowiedzi Google Gemini API."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "Utracono połączenie sieciowe z Google Gemini API."
            ) from exc

    async def close(self) -> None:
        await self._client.aclose()
