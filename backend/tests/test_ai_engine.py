"""Tests for Gemini-only AI Engine: config, missing-key state, SQLite context, and SSE streaming."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.providers.gemini import DEFAULT_GEMINI_MODEL, GeminiProvider
from aether.api.server import create_app
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings

TEST_TOKEN = "aether_test_session_token_0123456789abcdef"
FAKE_GEMINI_KEY = "AIzaSyEngineTestKeyOnly0123456789abcdefgh"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_mock_gemini_provider(
    *,
    api_key: str | None = FAKE_GEMINI_KEY,
    models: list[str] | None = None,
    stream_tokens: tuple[str, ...] = ("Cześć, ", "tu AETHER."),
    captured_requests: list[dict[str, Any]] | None = None,
) -> GeminiProvider:
    available = models or [DEFAULT_GEMINI_MODEL, "gemini-2.5-flash-lite", "gemini-2.5-pro"]

    def handler(request: httpx.Request) -> httpx.Response:
        if captured_requests is not None:
            captured_requests.append(
                {
                    "method": request.method,
                    "path": request.url.path,
                    "body": request.content.decode("utf-8", errors="replace"),
                }
            )
        if request.url.path.endswith("/models") and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": f"models/{m}",
                            "supportedGenerationMethods": ["generateContent"],
                        }
                        for m in available
                    ]
                },
            )
        if ":streamGenerateContent" in request.url.path:
            lines: list[str] = []
            for tok in stream_tokens:
                chunk = {
                    "candidates": [{"content": {"parts": [{"text": tok}]}}],
                }
                lines.append(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n")
            done_chunk = {
                "candidates": [{"content": {"parts": []}, "finishReason": "STOP"}],
                "usageMetadata": {"candidatesTokenCount": 12},
            }
            lines.append(f"data: {json.dumps(done_chunk, ensure_ascii=False)}\n\n")
            return httpx.Response(200, content="".join(lines).encode("utf-8"))
        if ":generateContent" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"parts": [{"text": "".join(stream_tokens)}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"candidatesTokenCount": 12},
                },
            )
        return httpx.Response(404, json={"error": {"code": 404, "message": "not found"}})

    return GeminiProvider(
        api_key_provider=lambda: api_key,
        transport=httpx.MockTransport(handler),
        retry_delays=(0.01, 0.02, 0.04),
    )


def _make_client(
    tmp_path: Path,
    *,
    provider: GeminiProvider | None = None,
    configure_key: bool = True,
) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path,
        session_token=TEST_TOKEN,
    )
    secret_store = SecretStore(tmp_path / "secrets")
    if configure_key:
        secret_store.set_secret(GEMINI_API_KEY_SECRET, FAKE_GEMINI_KEY)
    resolved_provider = provider or _make_mock_gemini_provider(
        api_key=FAKE_GEMINI_KEY if configure_key else None
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=resolved_provider,
        secret_store=secret_store,
    )
    return TestClient(app, base_url=BASE_URL)


def test_ai_endpoints_require_auth(tmp_path: Path) -> None:
    with _make_client(tmp_path, configure_key=False) as client:
        assert client.get("/api/v1/ai/status").status_code == 401
        assert client.post("/api/v1/ai/config", json={"model": DEFAULT_GEMINI_MODEL}).status_code == 401
        assert client.post("/api/v1/ai/test").status_code == 401
        assert client.get("/api/v1/ai/conversations/current").status_code == 401
        assert client.post("/api/v1/ai/chat/stream", json={"message": "Cześć"}).status_code == 401


def test_ai_status_without_api_key_makes_zero_network_calls_and_prompts_settings(
    tmp_path: Path,
) -> None:
    captured: list[dict[str, Any]] = []
    provider = _make_mock_gemini_provider(api_key=None, captured_requests=captured)
    with _make_client(tmp_path, provider=provider, configure_key=False) as client:
        st = client.get("/api/v1/ai/status", headers=AUTH_HEADERS)
        assert st.status_code == 200
        data = st.json()
        assert data["provider"] == "gemini"
        assert data["api_key_configured"] is False
        assert data["ready"] is False
        assert data["status"] == "not_configured"
        assert data["selected_model"] == DEFAULT_GEMINI_MODEL
        assert "Ustawienia → AI / Gemini" in data["status_message"]
        assert "100% lokalnie" in data["local_execution_notice"]
        assert captured == []

        # Chat without key returns clean 503 with Settings hint and zero network calls.
        chat_resp = client.post(
            "/api/v1/ai/chat/stream",
            json={"message": "Cześć"},
            headers=AUTH_HEADERS,
        )
        assert chat_resp.status_code == 503
        assert "Ustawienia → AI / Gemini" in chat_resp.json()["detail"]
        assert captured == []


def test_ai_model_config_and_streaming_context_persist_in_sqlite(tmp_path: Path) -> None:
    provider = _make_mock_gemini_provider(stream_tokens=("Witaj ", "użytkowniku!"))
    with _make_client(tmp_path, provider=provider, configure_key=True) as client:
        cfg = client.post(
            "/api/v1/ai/config",
            json={"model": "gemini-2.5-pro", "persona_mode": "natural"},
            headers=AUTH_HEADERS,
        )
        assert cfg.status_code == 200
        assert cfg.json()["selected_model"] == "gemini-2.5-pro"
        assert cfg.json()["ready"] is True

        with client.stream(
            "POST",
            "/api/v1/ai/chat/stream",
            json={"message": "Kim jesteś?"},
            headers=AUTH_HEADERS,
        ) as stream_resp:
            assert stream_resp.status_code == 200
            raw_sse = "".join(stream_resp.iter_text())

        assert "event: meta" in raw_sse
        assert "event: token" in raw_sse
        assert "Witaj " in raw_sse
        assert "event: done" in raw_sse

        conv = client.get("/api/v1/ai/conversations/current", headers=AUTH_HEADERS)
        assert conv.status_code == 200
        msgs = conv.json()["messages"]
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[0]["content"] == "Kim jesteś?"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "Witaj użytkowniku!"
        assert msgs[1]["model"] == "gemini-2.5-pro"

        cleared = client.delete("/api/v1/ai/conversations/current", headers=AUTH_HEADERS)
        assert cleared.status_code == 200
        assert cleared.json()["messages"] == []


def test_empty_model_reply_does_not_persist_orphan_user_message(tmp_path: Path) -> None:
    provider = _make_mock_gemini_provider(stream_tokens=("   ",))
    with _make_client(tmp_path, provider=provider, configure_key=True) as client:
        with client.stream(
            "POST",
            "/api/v1/ai/chat/stream",
            json={"message": "Pusta odpowiedź"},
            headers=AUTH_HEADERS,
        ) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
        assert "event: error" in body

        conv = client.get("/api/v1/ai/conversations/current", headers=AUTH_HEADERS)
        assert conv.status_code == 200
        assert conv.json()["messages"] == []
