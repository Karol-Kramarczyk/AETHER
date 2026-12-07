"""Local Ollama provider adapter communicating strictly over local HTTP."""

from __future__ import annotations

import json
from typing import AsyncIterator, Sequence
from urllib.parse import urlparse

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

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_local_ollama_url(url: str) -> str:
    """Ensure the default local provider points strictly to a loopback address."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"Ollama URL must point to a local loopback host (127.0.0.1/localhost), got {url!r}"
        )
    return url.rstrip("/")


class OllamaProvider:
    """Async adapter for a local Ollama daemon."""

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_URL,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._base_url = validate_local_ollama_url(base_url)
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            transport=transport,
            timeout=httpx.Timeout(connect=2.5, read=timeout_seconds, write=10.0, pool=5.0),
        )

    @property
    def name(self) -> str:
        return "ollama"

    @property
    def base_url(self) -> str:
        return self._base_url

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, local=True, requires_network=False)

    async def health_check(self) -> ProviderHealth:
        try:
            resp = await self._client.get("/api/tags", timeout=2.0)
            if resp.status_code == 200:
                return ProviderHealth(
                    provider=self.name,
                    available=True,
                    base_url=self._base_url,
                    details="Ollama odpowiada lokalnie",
                )
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details=f"Ollama zwróciła kod HTTP {resp.status_code}",
            )
        except httpx.HTTPError:
            return ProviderHealth(
                provider=self.name,
                available=False,
                base_url=self._base_url,
                details="Usługa Ollama nie jest uruchomiona lub nie jest zainstalowana na tym komputerze.",
            )

    async def list_models(self) -> list[ModelInfo]:
        try:
            resp = await self._client.get("/api/tags", timeout=3.0)
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "Nie można połączyć się z lokalną usługą Ollama."
            ) from exc

        if resp.status_code != 200:
            raise AIProviderError(f"Błąd pobierania listy modeli Ollama (HTTP {resp.status_code}).")

        payload = resp.json()
        raw_models = payload.get("models", []) if isinstance(payload, dict) else []
        models: list[ModelInfo] = []
        for entry in raw_models:
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            details = entry.get("details") if isinstance(entry.get("details"), dict) else {}
            models.append(
                ModelInfo(
                    name=str(entry["name"]),
                    size_bytes=int(entry["size"]) if isinstance(entry.get("size"), int) else None,
                    parameter_size=details.get("parameter_size"),
                    quantization=details.get("quantization_level"),
                    family=details.get("family"),
                )
            )
        return models

    def _build_chat_payload(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        stream: bool,
        options: GenerationOptions | None,
    ) -> dict[str, object]:
        opts = options or GenerationOptions()
        ollama_options: dict[str, object] = {
            "temperature": opts.temperature,
            "num_ctx": opts.num_ctx,
        }
        if opts.num_predict is not None:
            ollama_options["num_predict"] = opts.num_predict
        ollama_options.update(opts.extra)

        payload: dict[str, object] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": stream,
            "keep_alive": opts.keep_alive or "15m",
            "options": ollama_options,
        }
        if opts.json_mode:
            payload["format"] = "json"
        return payload

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        options: GenerationOptions | None = None,
    ) -> GenerateResult:
        payload = self._build_chat_payload(messages, model=model, stream=False, options=options)
        try:
            resp = await self._client.post("/api/chat", json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "Nie można połączyć się z lokalną usługą Ollama."
            ) from exc

        if resp.status_code == 404:
            raise ModelNotFoundError(
                f"Model '{model}' nie jest pobrany w lokalnej usłudze Ollama."
            )
        if resp.status_code != 200:
            raise AIProviderError(f"Błąd generowania odpowiedzi Ollama (HTTP {resp.status_code}).")

        data = resp.json()
        msg = data.get("message") if isinstance(data, dict) else {}
        content = msg.get("content", "") if isinstance(msg, dict) else ""
        return GenerateResult(
            model=str(data.get("model", model)),
            content=str(content),
            done=bool(data.get("done", True)),
            eval_count=data.get("eval_count") if isinstance(data.get("eval_count"), int) else None,
        )

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        options: GenerationOptions | None = None,
    ) -> AsyncIterator[StreamChunk]:
        payload = self._build_chat_payload(messages, model=model, stream=True, options=options)
        try:
            async with self._client.stream("POST", "/api/chat", json=payload) as resp:
                if resp.status_code == 404:
                    raise ModelNotFoundError(
                        f"Model '{model}' nie jest pobrany w lokalnej usłudze Ollama."
                    )
                if resp.status_code != 200:
                    raise AIProviderError(
                        f"Błąd strumieniowania odpowiedzi Ollama (HTTP {resp.status_code})."
                    )
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(chunk, dict) and chunk.get("error"):
                        err_text = str(chunk["error"])
                        if "not found" in err_text.lower():
                            raise ModelNotFoundError(
                                f"Model '{model}' nie jest pobrany w lokalnej usłudze Ollama."
                            )
                        raise AIProviderError(err_text)
                    msg = chunk.get("message") if isinstance(chunk, dict) else {}
                    delta = msg.get("content", "") if isinstance(msg, dict) else ""
                    done = bool(chunk.get("done", False))
                    eval_count = (
                        chunk.get("eval_count") if isinstance(chunk.get("eval_count"), int) else None
                    )
                    yield StreamChunk(
                        model=str(chunk.get("model", model)),
                        delta=str(delta),
                        done=done,
                        eval_count=eval_count,
                    )
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "Utracono połączenie z lokalną usługą Ollama podczas strumieniowania."
            ) from exc

    async def close(self) -> None:
        await self._client.aclose()
