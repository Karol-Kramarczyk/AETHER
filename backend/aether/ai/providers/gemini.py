"""Optional Google AI Studio / Gemini REST API provider implementing the common AIProvider contract."""

from __future__ import annotations

import json
import re
from typing import Any, AsyncIterator, Callable, Sequence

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

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
)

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
    """Async adapter for optional Google AI Studio / Gemini API (disabled by default)."""

    def __init__(
        self,
        api_key_provider: Callable[[], str | None],
        *,
        base_url: str = DEFAULT_GEMINI_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 45.0,
    ) -> None:
        self._api_key_provider = api_key_provider
        self._base_url = base_url.strip().rstrip("/")
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(connect=5.0, read=timeout_seconds, write=15.0, pool=5.0),
        )

    @property
    def name(self) -> str:
        return "gemini"

    @property
    def base_url(self) -> str:
        return self._base_url

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, local=False, requires_network=True)

    def _require_api_key(self) -> str:
        key = self._api_key_provider()
        if not key or not key.strip():
            raise ProviderUnavailableError(
                "Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Ustawieniach."
            )
        return key.strip()

    def _auth_headers(self, api_key: str) -> dict[str, str]:
        # Pass the API key strictly via HTTP header — never in URL query parameters.
        return {"x-goog-api-key": api_key}

    def _raise_for_http_error(self, status_code: int, *, model: str | None = None) -> None:
        if status_code in (401, 403):
            raise AIProviderError(
                "Nieprawidłowy lub odrzucony klucz API Google Gemini (HTTP 401/403). "
                "Sprawdź klucz w Ustawieniach."
            )
        if status_code == 404:
            if model:
                raise ModelNotFoundError(
                    f"Model Google Gemini '{model}' nie został znaleziony w Google AI Studio (HTTP 404)."
                )
            raise AIProviderError("Endpoint Google Gemini API nie został znaleziony (HTTP 404).")
        if status_code == 429:
            raise AIProviderError(
                "Przekroczono limit zapytań lub darmowy limit Google Gemini API (HTTP 429). "
                "Spróbuj ponownie później lub wróć do lokalnej Ollamy."
            )
        raise AIProviderError(f"Błąd usługi Google Gemini API (HTTP {status_code}).")

    def _build_request_body(
        self,
        messages: Sequence[ChatMessage],
        *,
        options: GenerationOptions | None,
    ) -> dict[str, Any]:
        opts = options or GenerationOptions()
        system_chunks: list[str] = []
        contents: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                if msg.content.strip():
                    system_chunks.append(msg.content.strip())
            elif msg.role == "assistant":
                contents.append({"role": "model", "parts": [{"text": msg.content}]})
            else:
                contents.append({"role": "user", "parts": [{"text": msg.content}]})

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

    async def health_check(self) -> ProviderHealth:
        api_key = self._api_key_provider()
        if not api_key or not api_key.strip():
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Klucz API Google Gemini nie jest skonfigurowany.",
            )
        cleaned_key = api_key.strip()
        try:
            resp = await self._client.get(
                f"{self._base_url}/models",
                headers=self._auth_headers(cleaned_key),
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
        return ProviderHealth(
            provider=self.name,
            available=False,
            base_url=self._base_url,
            details=f"Google Gemini API zwróciło kod HTTP {resp.status_code}.",
        )

    async def list_models(self) -> list[ModelInfo]:
        api_key = self._require_api_key()
        try:
            resp = await self._client.get(
                f"{self._base_url}/models",
                headers=self._auth_headers(api_key),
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
        body = self._build_request_body(messages, options=options)

        try:
            resp = await self._client.post(
                f"{self._base_url}/models/{clean_model}:generateContent",
                headers=self._auth_headers(api_key),
                json=body,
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

        content, _, eval_count = _extract_gemini_text(data)
        safe_content = redact_text(content, extra_secrets=(api_key,))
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
        body = self._build_request_body(messages, options=options)

        try:
            async with self._client.stream(
                "POST",
                f"{self._base_url}/models/{clean_model}:streamGenerateContent",
                params={"alt": "sse"},
                headers=self._auth_headers(api_key),
                json=body,
            ) as resp:
                if resp.status_code != 200:
                    self._raise_for_http_error(resp.status_code, model=clean_model)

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

                    delta, done, eval_count = _extract_gemini_text(chunk_data)
                    if delta or done:
                        yield StreamChunk(
                            model=clean_model,
                            delta=delta,
                            done=done,
                            eval_count=eval_count,
                        )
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
