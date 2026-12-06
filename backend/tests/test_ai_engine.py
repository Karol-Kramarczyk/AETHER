"""Tests for Stage 3 local AI Engine: Ollama adapter, routing, config, context, and SSE."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.providers.base import (
    ChatMessage,
    ModelInfo,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.ai.providers.ollama import OllamaProvider, validate_local_ollama_url
from aether.ai.routing.router import ModelRouter, VramSnapshot
from aether.api.server import create_app
from aether.config.settings import load_settings

TEST_TOKEN = "aether_test_session_token_0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_mock_ollama_provider(
    *,
    online: bool = True,
    models: list[dict] | None = None,
    stream_tokens: list[str] = ("Cześć, ", "tu AETHER."),
) -> OllamaProvider:
    installed = (
        models
        if models is not None
        else [
            {
                "name": "qwen2.5:3b",
                "size": 1_900_000_000,
                "details": {
                    "parameter_size": "3B",
                    "quantization_level": "Q4_K_M",
                    "family": "qwen2",
                },
            },
            {
                "name": "qwen2.5:1.5b",
                "size": 1_000_000_000,
                "details": {
                    "parameter_size": "1.5B",
                    "quantization_level": "Q4_K_M",
                    "family": "qwen2",
                },
            },
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if not online:
            raise httpx.ConnectError("Connection refused", request=request)

        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": installed})

        if request.url.path == "/api/chat":
            payload = json.loads(request.content.decode("utf-8"))
            req_model = payload.get("model")
            if not any(m["name"] == req_model for m in installed):
                return httpx.Response(404, json={"error": f"model '{req_model}' not found"})

            if payload.get("stream"):
                lines = [
                    json.dumps(
                        {"model": req_model, "message": {"role": "assistant", "content": tok}, "done": False}
                    )
                    for tok in stream_tokens
                ]
                lines.append(
                    json.dumps(
                        {
                            "model": req_model,
                            "message": {"role": "assistant", "content": ""},
                            "done": True,
                            "eval_count": 12,
                        }
                    )
                )
                body = ("\n".join(lines) + "\n").encode("utf-8")
                return httpx.Response(200, content=body)

            return httpx.Response(
                200,
                json={
                    "model": req_model,
                    "message": {"role": "assistant", "content": "".join(stream_tokens)},
                    "done": True,
                    "eval_count": 12,
                },
            )

        return httpx.Response(404, json={"error": "not found"})

    return OllamaProvider(transport=httpx.MockTransport(handler))


def _make_client(tmp_path: Path, provider: OllamaProvider) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path,
        session_token=TEST_TOKEN,
    )
    app = create_app(settings, task_step_delay_seconds=0.0, ai_provider=provider)
    return TestClient(app, base_url=BASE_URL)


def test_ollama_url_must_be_loopback() -> None:
    assert validate_local_ollama_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    with pytest.raises(ValueError, match="loopback"):
        validate_local_ollama_url("https://api.example.com")


def test_router_validates_models_and_vram_budget() -> None:
    router = ModelRouter(vram_probe=lambda: VramSnapshot(detected=True, total_mb=4096, free_mb=3600))
    small = ModelInfo(name="qwen2.5:3b", size_bytes=1_900_000_000)
    large = ModelInfo(name="llama3.1:8b", size_bytes=4_700_000_000)

    decision_small = router.select_model(
        task_kind="chat",
        configured_model="qwen2.5:3b",
        available_models=[small, large],
    )
    assert decision_small.model == "qwen2.5:3b"
    assert decision_small.fits_vram is True
    assert decision_small.warning is None

    decision_large = router.select_model(
        task_kind="chat",
        configured_model="llama3.1:8b",
        available_models=[small, large],
    )
    assert decision_large.fits_vram is False
    assert decision_large.warning is not None

    with pytest.raises(ModelNotFoundError, match="nie jest zainstalowany"):
        router.select_model(
            task_kind="chat",
            configured_model="missing:3b",
            available_models=[small],
        )


@pytest.mark.anyio
async def test_ollama_provider_generate_stream_and_errors() -> None:
    provider = _make_mock_ollama_provider()
    try:
        health = await provider.health_check()
        assert health.available is True
        models = await provider.list_models()
        assert [m.name for m in models] == ["qwen2.5:3b", "qwen2.5:1.5b"]

        gen = await provider.generate([ChatMessage(role="user", content="Hej")], model="qwen2.5:3b")
        assert gen.content == "Cześć, tu AETHER."

        chunks = [
            c.delta
            async for c in provider.stream([ChatMessage(role="user", content="Hej")], model="qwen2.5:3b")
        ]
        assert "".join(chunks) == "Cześć, tu AETHER."

        with pytest.raises(ModelNotFoundError):
            await provider.generate([ChatMessage(role="user", content="Hej")], model="absent:7b")
    finally:
        await provider.close()

    offline = _make_mock_ollama_provider(online=False)
    try:
        assert (await offline.health_check()).available is False
        with pytest.raises(ProviderUnavailableError):
            await offline.list_models()
    finally:
        await offline.close()


def test_ai_endpoints_require_auth(tmp_path: Path) -> None:
    with _make_client(tmp_path, _make_mock_ollama_provider()) as client:
        assert client.get("/api/v1/ai/status").status_code == 401
        assert client.post("/api/v1/ai/config", json={"model": "qwen2.5:1.5b"}).status_code == 401
        assert client.post("/api/v1/ai/chat/stream", json={"message": "Cześć"}).status_code == 401


def test_ai_status_handles_offline_provider_and_missing_model(tmp_path: Path) -> None:
    with _make_client(tmp_path, _make_mock_ollama_provider(online=False)) as client:
        status_resp = client.get("/api/v1/ai/status", headers=AUTH_HEADERS)
        assert status_resp.status_code == 200
        data = status_resp.json()
        assert data["provider_available"] is False
        assert data["ready"] is False
        assert data["cloud_enabled"] is False

        chat_resp = client.post(
            "/api/v1/ai/chat/stream",
            json={"message": "Cześć"},
            headers=AUTH_HEADERS,
        )
        assert chat_resp.status_code == 503

    with _make_client(tmp_path, _make_mock_ollama_provider(models=[])) as client:
        status_resp = client.get("/api/v1/ai/status", headers=AUTH_HEADERS)
        assert status_resp.status_code == 200
        assert status_resp.json()["provider_available"] is True
        assert status_resp.json()["model_available"] is False

        chat_resp = client.post(
            "/api/v1/ai/chat/stream",
            json={"message": "Cześć"},
            headers=AUTH_HEADERS,
        )
        assert chat_resp.status_code == 404


def test_ai_model_config_and_streaming_context_persist_in_sqlite(tmp_path: Path) -> None:
    with _make_client(tmp_path, _make_mock_ollama_provider()) as client:
        cfg_resp = client.post(
            "/api/v1/ai/config",
            json={"model": "qwen2.5:1.5b"},
            headers=AUTH_HEADERS,
        )
        assert cfg_resp.status_code == 200
        assert cfg_resp.json()["configured_model"] == "qwen2.5:1.5b"
        assert cfg_resp.json()["ready"] is True

        stream_resp = client.post(
            "/api/v1/ai/chat/stream",
            json={"message": "Kim jesteś?"},
            headers=AUTH_HEADERS,
        )
        assert stream_resp.status_code == 200
        assert "event: meta" in stream_resp.text
        assert "event: token" in stream_resp.text
        assert "event: done" in stream_resp.text
        assert "Cześć, " in stream_resp.text

    # Restart backend pointing to the same SQLite directory and verify model + context persisted.
    with _make_client(tmp_path, _make_mock_ollama_provider()) as restarted:
        status_resp = restarted.get("/api/v1/ai/status", headers=AUTH_HEADERS)
        assert status_resp.status_code == 200
        assert status_resp.json()["configured_model"] == "qwen2.5:1.5b"

        conv_resp = restarted.get("/api/v1/ai/conversations/current", headers=AUTH_HEADERS)
        assert conv_resp.status_code == 200
        messages = conv_resp.json()["messages"]
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[0]["content"] == "Kim jesteś?"
        assert messages[1]["role"] == "assistant"
        assert messages[1]["content"] == "Cześć, tu AETHER."
        assert messages[1]["model"] == "qwen2.5:1.5b"

        clear_resp = restarted.delete("/api/v1/ai/conversations/current", headers=AUTH_HEADERS)
        assert clear_resp.status_code == 200
        assert clear_resp.json()["messages"] == []


def test_empty_model_reply_is_reported_and_not_persisted(tmp_path: Path) -> None:
    with _make_client(tmp_path, _make_mock_ollama_provider(stream_tokens=[])) as client:
        resp = client.post(
            "/api/v1/ai/chat/stream",
            json={"message": "Powiedz coś"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 200
        assert "event: error" in resp.text
        assert "event: done" not in resp.text

        conv = client.get("/api/v1/ai/conversations/current", headers=AUTH_HEADERS)
        assert conv.json()["messages"] == []


def test_command_routing_prefers_real_tasks_and_falls_back_honestly(tmp_path: Path) -> None:
    with _make_client(tmp_path, _make_mock_ollama_provider()) as online_client:
        assert online_client.post("/api/v1/commands/route", json={"command": "x"}).status_code == 401
        assert (
            online_client.post(
                "/api/v1/commands/route",
                json={"command": "   "},
                headers=AUTH_HEADERS,
            ).status_code
            == 422
        )

        diag = online_client.post(
            "/api/v1/commands/route",
            json={"command": "Uruchom diagnostykę systemu"},
            headers=AUTH_HEADERS,
        )
        assert diag.status_code == 200
        assert diag.json()["route"] == "task"

        chat = online_client.post(
            "/api/v1/commands/route",
            json={"command": "Wyjaśnij, czym jest SQLite"},
            headers=AUTH_HEADERS,
        )
        assert chat.json()["route"] == "chat"

    with _make_client(tmp_path, _make_mock_ollama_provider(online=False)) as offline_client:
        fallback = offline_client.post(
            "/api/v1/commands/route",
            json={"command": "Wyjaśnij, czym jest SQLite"},
            headers=AUTH_HEADERS,
        )
        assert fallback.json()["route"] == "task"
