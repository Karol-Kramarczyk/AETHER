"""Phase 2 tests: optional Google AI Studio / Gemini cloud provider, SecretStore, log redaction, and API integration."""

from __future__ import annotations

import io
import json
import os
import stat
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.providers.base import (
    AIProviderError,
    ChatMessage,
    GenerationOptions,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.ai.providers.gemini import GeminiProvider
from aether.ai.providers.ollama import OllamaProvider
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED, configure_logging, redact_text
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings

TEST_TOKEN = "aether_phase2_cloud_test_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyFakeTestKeyForUnitTestsOnly0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_mock_ollama(*, online: bool = True) -> OllamaProvider:
    installed = [
        {
            "name": "qwen2.5:3b",
            "size": 1_900_000_000,
            "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M", "family": "qwen2"},
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if not online:
            raise httpx.ConnectError("Ollama offline", request=request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": installed})
        if request.url.path == "/api/chat":
            payload = json.loads(request.content.decode("utf-8"))
            req_model = payload.get("model", "qwen2.5:3b")
            if payload.get("stream"):
                lines = [
                    json.dumps(
                        {"model": req_model, "message": {"role": "assistant", "content": "Lokalna odpowiedź."}, "done": False}
                    ),
                    json.dumps(
                        {"model": req_model, "message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 5}
                    ),
                ]
                return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "model": req_model,
                    "message": {"role": "assistant", "content": "Lokalna odpowiedź."},
                    "done": True,
                    "eval_count": 5,
                },
            )
        return httpx.Response(404)

    return OllamaProvider(transport=httpx.MockTransport(handler))


def _make_mock_gemini_transport(
    *,
    expected_key: str = FAKE_GEMINI_KEY,
    models: list[dict[str, Any]] | None = None,
    generate_reply: str = "Cześć z Google Gemini!",
    reply_map: dict[str, str] | None = None,
    stream_chunks: tuple[str, ...] = ("Cześć ", "z Google ", "Gemini!"),
    force_status: int | None = None,
    force_timeout: bool = False,
    force_connect_error: bool = False,
    captured_requests: list[httpx.Request] | None = None,
) -> httpx.MockTransport:
    model_entries = (
        models
        if models is not None
        else [
            {
                "name": "models/gemini-2.5-flash",
                "supportedGenerationMethods": ["generateContent", "countTokens"],
            },
            {
                "name": "models/gemini-2.5-flash-lite",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-2.5-pro",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/text-embedding-004",
                "supportedGenerationMethods": ["embedContent"],
            },
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if captured_requests is not None:
            captured_requests.append(request)

        # Security invariant: API key MUST NEVER appear in URL query params!
        assert "key" not in request.url.params

        if force_timeout:
            raise httpx.ReadTimeout("Gemini timeout", request=request)
        if force_connect_error:
            raise httpx.ConnectError("Network unreachable", request=request)
        if force_status is not None:
            return httpx.Response(
                force_status,
                json={"error": {"code": force_status, "message": f"Forced error {force_status}"}},
            )

        provided_key = request.headers.get("x-goog-api-key")
        if provided_key != expected_key:
            return httpx.Response(401, json={"error": {"code": 401, "message": "Invalid API key"}})

        if request.method == "GET" and request.url.path == "/v1beta/models":
            return httpx.Response(200, json={"models": model_entries})

        if request.method == "POST" and request.url.path.endswith(":generateContent"):
            body = json.loads(request.content.decode("utf-8"))
            contents = body.get("contents") or []
            last_text = ""
            if contents:
                parts = contents[-1].get("parts") or []
                if parts:
                    last_text = str(parts[0].get("text", ""))
            chosen_reply = (reply_map or {}).get(last_text, generate_reply)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"role": "model", "parts": [{"text": chosen_reply}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"candidatesTokenCount": 14},
                },
            )

        if request.method == "POST" and request.url.path.endswith(":streamGenerateContent"):
            assert request.url.params.get("alt") == "sse"
            lines: list[str] = []
            for idx, chunk in enumerate(stream_chunks):
                is_last = idx == len(stream_chunks) - 1
                event_obj: dict[str, Any] = {
                    "candidates": [
                        {
                            "content": {"role": "model", "parts": [{"text": chunk}]},
                            **({"finishReason": "STOP"} if is_last else {}),
                        }
                    ]
                }
                if is_last:
                    event_obj["usageMetadata"] = {"candidatesTokenCount": 18}
                lines.append(f"data: {json.dumps(event_obj, ensure_ascii=False)}\n\n")
            return httpx.Response(200, content="".join(lines).encode("utf-8"))

        return httpx.Response(404, json={"error": {"code": 404, "message": "Not found"}})

    return httpx.MockTransport(handler)


def _make_client(
    tmp_path: Path,
    *,
    ollama_online: bool = True,
    gemini_transport: httpx.MockTransport | None = None,
    secret_store: SecretStore | None = None,
) -> TestClient:
    store_secrets = secret_store or SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False)
    cloud = GeminiProvider(
        api_key_provider=lambda: store_secrets.get_secret(GEMINI_API_KEY_SECRET),
        transport=gemini_transport or _make_mock_gemini_transport(),
    )
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=_make_mock_ollama(online=ollama_online),
        cloud_provider=cloud,
        secret_store=store_secrets,
    )
    return TestClient(app, base_url=BASE_URL)


def _wait_for_status(
    client: TestClient, task_id: str, expected: set[str], timeout: float = 6.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        last = resp.json()["task"]
        if last["status"] in expected:
            return last
        time.sleep(0.02)
    raise AssertionError(f"Task {task_id} did not reach {expected}; last={last.get('status')}")


def test_secret_store_and_log_redaction_protect_gemini_api_keys(tmp_path: Path) -> None:
    secrets_dir = tmp_path / "isolated_secrets"
    secret_store = SecretStore(secrets_dir, prefer_keyring=False)
    assert secret_store.storage_backend == "local_secret_file"
    assert secret_store.has_secret(GEMINI_API_KEY_SECRET) is False

    secret_store.set_secret(GEMINI_API_KEY_SECRET, FAKE_GEMINI_KEY)
    assert secret_store.has_secret(GEMINI_API_KEY_SECRET) is True
    assert secret_store.get_secret(GEMINI_API_KEY_SECRET) == FAKE_GEMINI_KEY
    assert secret_store.secrets_file_path.is_file()

    if os.name != "nt":
        file_mode = stat.S_IMODE(secret_store.secrets_file_path.stat().st_mode)
        assert file_mode == 0o600

    assert secret_store.delete_secret(GEMINI_API_KEY_SECRET) is True
    assert secret_store.has_secret(GEMINI_API_KEY_SECRET) is False
    assert secret_store.get_secret(GEMINI_API_KEY_SECRET) is None

    # Log redaction must mask AIza..., x-goog-api-key header, and ?key= query params.
    stream = io.StringIO()
    logger = configure_logging(level="INFO", stream=stream)
    logger.warning(
        "Gemini error key=%s header x-goog-api-key: %s url https://example.test/models?key=%s",
        FAKE_GEMINI_KEY,
        FAKE_GEMINI_KEY,
        FAKE_GEMINI_KEY,
    )
    logged = stream.getvalue()
    assert FAKE_GEMINI_KEY not in logged
    assert REDACTED in logged
    assert FAKE_GEMINI_KEY not in redact_text(f"raw token {FAKE_GEMINI_KEY}")


@pytest.mark.anyio
async def test_gemini_provider_generate_stream_list_models_and_error_paths() -> None:
    captured: list[httpx.Request] = []
    provider = GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY,
        transport=_make_mock_gemini_transport(captured_requests=captured),
    )
    try:
        caps = provider.capabilities()
        assert caps.streaming is True
        assert caps.local is False
        assert caps.requires_network is True

        health = await provider.health_check()
        assert health.available is True
        assert health.provider == "gemini"

        models = await provider.list_models()
        model_names = [m.name for m in models]
        assert model_names == ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"]
        # Embedding-only model filtered out!
        assert "text-embedding-004" not in model_names

        gen = await provider.generate(
            [
                ChatMessage(role="system", content="Bądź zwięzły."),
                ChatMessage(role="user", content="Hej"),
            ],
            model="gemini-2.5-flash",
            options=GenerationOptions(temperature=0.0, json_mode=True),
        )
        assert gen.content == "Cześć z Google Gemini!"
        assert gen.eval_count == 14

        # Verify request body used JSON mode & header auth only.
        gen_req = next(r for r in captured if r.url.path.endswith(":generateContent"))
        assert gen_req.headers["x-goog-api-key"] == FAKE_GEMINI_KEY
        gen_body = json.loads(gen_req.content.decode("utf-8"))
        assert gen_body["generationConfig"]["response_mime_type"] == "application/json"
        assert "systemInstruction" in gen_body

        chunks = [
            c.delta
            async for c in provider.stream(
                [ChatMessage(role="user", content="Hej")],
                model="gemini-2.5-flash",
            )
        ]
        assert "".join(chunks) == "Cześć z Google Gemini!"
    finally:
        await provider.close()

    # Error paths: 401 invalid key, 429 quota exceeded, 404 unknown model, timeout, network error.
    for code, expected_exc, expected_word in (
        (401, AIProviderError, "klucz"),
        (429, AIProviderError, "limit"),
        (404, ModelNotFoundError, "nie został znaleziony"),
    ):
        err_provider = GeminiProvider(
            api_key_provider=lambda: FAKE_GEMINI_KEY,
            transport=_make_mock_gemini_transport(force_status=code),
        )
        try:
            with pytest.raises(expected_exc) as exc_info:
                await err_provider.generate([ChatMessage(role="user", content="x")], model="gemini-2.5-flash")
            msg = str(exc_info.value)
            assert expected_word in msg.lower()
            assert FAKE_GEMINI_KEY not in msg
        finally:
            await err_provider.close()

    for kwargs in ({"force_timeout": True}, {"force_connect_error": True}):
        net_provider = GeminiProvider(
            api_key_provider=lambda: FAKE_GEMINI_KEY,
            transport=_make_mock_gemini_transport(**kwargs),
        )
        try:
            health = await net_provider.health_check()
            assert health.available is False
            assert FAKE_GEMINI_KEY not in (health.details or "")
            with pytest.raises(ProviderUnavailableError) as exc_info:
                await net_provider.generate([ChatMessage(role="user", content="x")], model="gemini-2.5-flash")
            assert FAKE_GEMINI_KEY not in str(exc_info.value)
        finally:
            await net_provider.close()


def test_default_local_first_state_and_cloud_switching_with_persistence(tmp_path: Path) -> None:
    captured_gemini: list[httpx.Request] = []
    transport = _make_mock_gemini_transport(
        reply_map={
            "ile mam ramu?": json.dumps(
                {"intent": "tool", "tool_name": "windows.system_info", "arguments": {}}
            )
        },
        captured_requests=captured_gemini,
    )

    with _make_client(tmp_path, ollama_online=True, gemini_transport=transport) as client:
        # Auth enforced on all new cloud endpoints.
        assert client.get("/api/v1/ai/cloud").status_code == 401
        assert client.post("/api/v1/ai/cloud/config", json={"enabled": True}).status_code == 401
        assert client.post("/api/v1/ai/cloud/test").status_code == 401

        # 1. Default state: local-first Ollama active, cloud disabled, ZERO Gemini network calls!
        status_default = client.get("/api/v1/ai/status", headers=AUTH_HEADERS).json()
        assert status_default["provider"] == "ollama"
        assert status_default["active_provider"] == "ollama"
        assert status_default["cloud_enabled"] is False
        assert status_default["cloud_active"] is False
        assert status_default["cloud_notice"] is None
        assert status_default["cloud"]["enabled"] is False
        assert status_default["cloud"]["api_key_configured"] is False
        assert status_default["cloud"]["status"] == "disabled"
        assert captured_gemini == []

        # 2. Activating Gemini while disabled or without API key must return HTTP 400.
        bad_activate = client.post(
            "/api/v1/ai/cloud/config",
            json={"active_provider": "gemini"},
            headers=AUTH_HEADERS,
        )
        assert bad_activate.status_code == 400

        bad_no_key = client.post(
            "/api/v1/ai/cloud/config",
            json={"enabled": True, "active_provider": "gemini"},
            headers=AUTH_HEADERS,
        )
        assert bad_no_key.status_code == 400

        # 3. Enable Gemini, store API key, choose model, and test connection.
        cfg_resp = client.post(
            "/api/v1/ai/cloud/config",
            json={
                "enabled": True,
                "model": "gemini-2.5-flash",
                "api_key": FAKE_GEMINI_KEY,
                "active_provider": "gemini",
            },
            headers=AUTH_HEADERS,
        )
        assert cfg_resp.status_code == 200
        # Secret NEVER echoed in response!
        assert FAKE_GEMINI_KEY not in cfg_resp.text
        cfg_data = cfg_resp.json()
        assert cfg_data["active_provider"] == "gemini"
        assert cfg_data["provider"] == "gemini"
        assert cfg_data["cloud_enabled"] is True
        assert cfg_data["cloud_active"] is True
        assert cfg_data["cloud_notice"] is not None
        assert cfg_data["cloud"]["api_key_configured"] is True
        assert cfg_data["cloud"]["selected_model"] == "gemini-2.5-flash"
        assert cfg_data["cloud"]["status"] == "ready"
        assert cfg_data["ready"] is True

        # GET /api/v1/ai/cloud never returns the API key.
        cloud_resp = client.get("/api/v1/ai/cloud", headers=AUTH_HEADERS)
        assert cloud_resp.status_code == 200
        assert FAKE_GEMINI_KEY not in cloud_resp.text
        assert cloud_resp.json()["api_key_configured"] is True

        # POST /api/v1/ai/cloud/test validates connection and returns models.
        test_resp = client.post("/api/v1/ai/cloud/test", headers=AUTH_HEADERS)
        assert test_resp.status_code == 200
        assert FAKE_GEMINI_KEY not in test_resp.text
        test_data = test_resp.json()
        assert test_data["ok"] is True
        assert test_data["provider"] == "gemini"
        assert "gemini-2.5-flash" in test_data["models"]

        # 4. Non-streaming /api/v1/ai/chat & streaming /api/v1/ai/chat/stream mark is_cloud=True.
        chat_resp = client.post(
            "/api/v1/ai/chat",
            json={"message": "Cześć chmuro"},
            headers=AUTH_HEADERS,
        )
        assert chat_resp.status_code == 200
        chat_json = chat_resp.json()
        assert chat_json["provider"] == "gemini"
        assert chat_json["is_cloud"] is True
        assert chat_json["assistant_message"]["content"] == "Cześć z Google Gemini!"

        stream_resp = client.post(
            "/api/v1/ai/chat/stream",
            json={"message": "Strumieniuj z Gemini"},
            headers=AUTH_HEADERS,
        )
        assert stream_resp.status_code == 200
        assert '"provider": "gemini"' in stream_resp.text
        assert '"is_cloud": true' in stream_resp.text
        assert "Cześć " in stream_resp.text

        # 5. LLM-first routing works seamlessly with Gemini while enforcing ToolRegistry + PermissionManager!
        route_resp = client.post(
            "/api/v1/commands/route",
            json={"command": "ile mam ramu?"},
            headers=AUTH_HEADERS,
        )
        assert route_resp.status_code == 200
        assert route_resp.json()["route"] == "task"
        assert route_resp.json()["source"] == "llm_intent"
        assert route_resp.json()["tool_name"] == "windows.system_info"

        task_resp = client.post("/api/v1/tasks", json={"command": "ile mam ramu?"}, headers=AUTH_HEADERS)
        assert task_resp.status_code == 201
        done = _wait_for_status(client, task_resp.json()["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed"

        # 6. Verify SQLite database NEVER contains the Gemini API key!
        db_bytes = (tmp_path / "data" / "aether.db").read_bytes()
        assert FAKE_GEMINI_KEY.encode("utf-8") not in db_bytes

    # 7. Restart backend -> cloud config & key persist; clearing key reverts cleanly to local Ollama.
    with _make_client(tmp_path, ollama_online=True, gemini_transport=_make_mock_gemini_transport()) as restarted:
        st_after = restarted.get("/api/v1/ai/status", headers=AUTH_HEADERS).json()
        assert st_after["active_provider"] == "gemini"
        assert st_after["cloud_active"] is True
        assert st_after["cloud"]["api_key_configured"] is True

        # Clear API key -> immediately reverts to local Ollama.
        cleared = restarted.post(
            "/api/v1/ai/cloud/config",
            json={"clear_api_key": True},
            headers=AUTH_HEADERS,
        )
        assert cleared.status_code == 200
        cleared_data = cleared.json()
        assert cleared_data["active_provider"] == "ollama"
        assert cleared_data["cloud_active"] is False
        assert cleared_data["cloud_notice"] is None
        assert cleared_data["cloud"]["api_key_configured"] is False
        assert cleared_data["cloud"]["status"] == "not_configured"

        # Local Ollama chat still works cleanly with is_cloud=False!
        local_chat = restarted.post(
            "/api/v1/ai/chat",
            json={"message": "Hej lokalnie"},
            headers=AUTH_HEADERS,
        )
        assert local_chat.status_code == 200
        assert local_chat.json()["provider"] == "ollama"
        assert local_chat.json()["is_cloud"] is False
        assert local_chat.json()["assistant_message"]["content"] == "Lokalna odpowiedź."
