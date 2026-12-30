"""Optional comparison with a model running in Ollama on this computer. AETHER never needs it.

Only the fixed loopback address is ever contacted, without a proxy, and nothing is installed or started.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

OLLAMA_URL = "http://127.0.0.1:11434"
_DETECT_SECONDS = 0.8
_ANSWER_SECONDS = 40.0  # the desktop shell gives up after 45
_MAX_TOKENS = 400
_SYSTEM = "Odpowiadaj po polsku, zwięźle i konkretnie."


class LocalModelError(RuntimeError):
    """The local model did not answer; the message is shown to the user."""


class LocalModel:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def _client(self, seconds: float) -> httpx.Client:
        timeout = httpx.Timeout(seconds, connect=_DETECT_SECONDS)
        return httpx.Client(base_url=OLLAMA_URL, transport=self._transport, timeout=timeout, trust_env=False)

    def models(self) -> list[str]:
        """Names of the installed chat models, smallest first; empty when Ollama is not running."""
        try:
            with self._client(_DETECT_SECONDS) as http:
                found = http.get("/api/tags").raise_for_status().json()["models"]
            rows = [(item.get("size", 0), str(item["name"])) for item in found]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return []
        return [name for _size, name in sorted(rows) if "embed" not in name.lower()][:20]

    def answer(
        self, question: str, model: str, *, system: str = _SYSTEM, seconds: float = _ANSWER_SECONDS, as_json: bool = False
    ) -> dict[str, Any]:
        started = time.monotonic()
        body = {
            "model": model, "stream": False, "options": {"num_predict": _MAX_TOKENS, "temperature": 0.3},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": question},
            ],
        }  # fmt: skip
        if as_json:
            body["format"] = "json"
        try:
            with self._client(seconds) as http:
                text = str(http.post("/api/chat", json=body).raise_for_status().json()["message"]["content"]).strip()
        except httpx.TimeoutException as exc:
            raise LocalModelError(f"Model {model} nie odpowiedział w {seconds:.0f} s.") from exc
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise LocalModelError("Lokalny model nie odpowiedział. Sprawdź, czy Ollama działa.") from exc
        if not text:
            raise LocalModelError("Lokalny model zwrócił pustą odpowiedź.")
        return {"model": model, "answer": text, "seconds": round(time.monotonic() - started, 1)}
