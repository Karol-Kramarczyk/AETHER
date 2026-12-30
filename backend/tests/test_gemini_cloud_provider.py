"""Tests for GeminiProvider: exponential backoff retry (503/429), mandatory outbound secret redaction, and API config."""

from __future__ import annotations

import io
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.providers.base import (
    AIProviderError,
    ChatMessage,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.ai.providers.gemini import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GEMINI_MODELS,
    GeminiProvider,
    normalize_gemini_model_name,
)
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED, configure_logging
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings

TEST_TOKEN = "aether_gemini_test_session_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyFakeGeminiKeyForTestsOnly0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


@pytest.mark.anyio
async def test_gemini_provider_retries_on_503_and_429_and_masks_logs() -> None:
    """GeminiProvider retries transient HTTP 503 and 429 with short backoff and never logs API key."""
    log_stream = io.StringIO()
    configure_logging(level="WARNING", extra_secrets=(FAKE_GEMINI_KEY,), stream=log_stream)

    attempts = {"count": 0}
    seen_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        seen_headers.append(request.headers.get("x-goog-api-key", ""))
        assert "key=" not in str(request.url)
        if attempts["count"] == 1:
            return httpx.Response(503, json={"error": {"code": 503, "message": "Overloaded"}})
        if attempts["count"] == 2:
            return httpx.Response(429, json={"error": {"code": 429, "message": "Rate limited"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": "Odpowiedź po ponowieniu!"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"candidatesTokenCount": 9},
            },
        )

    provider = GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY,
        transport=httpx.MockTransport(handler),
        retry_delays=(0.01, 0.02, 0.04),
    )
    try:
        res = await provider.generate(
            [ChatMessage(role="user", content="Test retry")],
            model=DEFAULT_GEMINI_MODEL,
        )
        assert res.content == "Odpowiedź po ponowieniu!"
        assert res.model == DEFAULT_GEMINI_MODEL
        assert attempts["count"] == 3
        assert all(h == FAKE_GEMINI_KEY for h in seen_headers)
    finally:
        await provider.close()

    logs = log_stream.getvalue()
    assert FAKE_GEMINI_KEY not in logs
    assert "HTTP 503" in logs
    assert "HTTP 429" in logs
    logging.getLogger("aether").handlers.clear()


@pytest.mark.anyio
async def test_gemini_provider_exhausts_retries_on_persistent_503_and_429() -> None:
    for status_code, expected_msg in (
        (503, "HTTP 503"),
        (429, "HTTP 429"),
    ):
        calls = {"n": 0}

        def _make_handler(code: int, counter: dict[str, int]):
            def handler(_request: httpx.Request) -> httpx.Response:
                counter["n"] += 1
                return httpx.Response(code, json={"error": {"code": code}})

            return handler

        provider = GeminiProvider(
            api_key_provider=lambda: FAKE_GEMINI_KEY,
            transport=httpx.MockTransport(_make_handler(status_code, calls)),
            retry_delays=(0.005, 0.005),
        )
        try:
            with pytest.raises(AIProviderError, match=expected_msg) as exc_info:
                await provider.generate(
                    [ChatMessage(role="user", content="Ping")],
                    model=DEFAULT_GEMINI_MODEL,
                )
            assert FAKE_GEMINI_KEY not in str(exc_info.value)
            # 1 initial attempt + 2 configured retries = 3 total attempts.
            assert calls["n"] == 3
        finally:
            await provider.close()


@pytest.mark.anyio
async def test_gemini_provider_stream_retries_on_503_and_redacts_outbound_secrets() -> None:
    """Every outbound Gemini request (generate & stream) masks secrets BEFORE sending over network."""
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAtokenBody123\n-----END RSA PRIVATE KEY-----"
    jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    raw_secrets = [
        FAKE_GEMINI_KEY,
        "AIzaSyOtherUserApiKey998877665544332211",
        "super_secret_bearer_token_98765",
        "ghp_1234567890abcdefghij1234567890",
        "github_pat_11ABCDEF0123456789_xyz9876543210",
        "sk-proj-OpenAiSecretValue1234567890",
        "AKIAIOSFODNN7EXAMPLE",
        jwt,
        "MyTopSecretPass123",
        "TajneHasloPolskie99",
        TEST_TOKEN,
        "MIIEowIBAAKCAQEAtokenBody123",
    ]
    sensitive_prompt = (
        f"klucz={raw_secrets[1]} Bearer {raw_secrets[2]} {raw_secrets[3]} {raw_secrets[4]} "
        f"{raw_secrets[5]} {raw_secrets[6]} jwt={jwt} password={raw_secrets[8]} "
        f"hasło: {raw_secrets[9]} session={TEST_TOKEN} {pem}"
    )

    captured_bodies: list[str] = []
    stream_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(request.content.decode("utf-8", errors="replace"))
        stream_calls["n"] += 1
        if stream_calls["n"] == 1:
            return httpx.Response(503, json={"error": {"code": 503}})
        chunk = {"candidates": [{"content": {"parts": [{"text": "OK bezpiecznie"}]}, "finishReason": "STOP"}]}
        return httpx.Response(200, content=f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))

    provider = GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY,
        transport=httpx.MockTransport(handler),
        retry_delays=(0.005, 0.01),
        extra_secrets_provider=lambda: (TEST_TOKEN,),
    )
    try:
        chunks = []
        async for ch in provider.stream(
            [ChatMessage(role="user", content=sensitive_prompt)],
            model=DEFAULT_GEMINI_MODEL,
        ):
            chunks.append(ch.delta)
        assert "".join(chunks) == "OK bezpiecznie"
        assert stream_calls["n"] == 2
        assert len(captured_bodies) == 2
        for body in captured_bodies:
            assert REDACTED in body
            for secret in raw_secrets:
                assert secret not in body, f"Secret leaked in Gemini HTTP body: {secret}"
    finally:
        await provider.close()


@pytest.mark.anyio
async def test_gemini_provider_errors_401_404_timeout_and_model_name_validation() -> None:
    assert normalize_gemini_model_name("models/gemini-3.5-flash-lite") == "gemini-3.5-flash-lite"
    with pytest.raises(ValueError):
        normalize_gemini_model_name("../bad/model")

    no_key = GeminiProvider(api_key_provider=lambda: None)
    try:
        with pytest.raises(ProviderUnavailableError, match="Ustawienia → AI / Gemini"):
            await no_key.generate([ChatMessage(role="user", content="x")], model=DEFAULT_GEMINI_MODEL)
    finally:
        await no_key.close()

    for code, exc_cls in ((401, AIProviderError), (404, ModelNotFoundError)):
        prov = GeminiProvider(
            api_key_provider=lambda: FAKE_GEMINI_KEY,
            transport=httpx.MockTransport(lambda _r, c=code: httpx.Response(c)),
            retry_delays=(0.0,),
        )
        try:
            with pytest.raises(exc_cls):
                await prov.generate([ChatMessage(role="user", content="x")], model="gemini-missing")
        finally:
            await prov.close()


def test_gemini_api_config_test_dynamic_models_and_zero_sqlite_secret_storage(tmp_path: Path) -> None:
    """Saving key stores it strictly in SecretStore (not SQLite); /api/v1/ai/test refreshes live models."""
    secret_store = SecretStore(tmp_path / "secrets")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            assert request.headers.get("x-goog-api-key") == FAKE_GEMINI_KEY
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-3.5-flash-lite",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/gemini-2.5-pro",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ]
                },
            )
        return httpx.Response(404)

    provider = GeminiProvider(
        api_key_provider=lambda: secret_store.get_secret(GEMINI_API_KEY_SECRET),
        transport=httpx.MockTransport(handler),
        retry_delays=(0.01,),
    )
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=provider,
        secret_store=secret_store,
    )

    with TestClient(app, base_url=BASE_URL) as client:
        # Initially unconfigured with default Free Tier fallback model.
        st0 = client.get("/api/v1/ai/status", headers=AUTH_HEADERS).json()
        assert st0["api_key_configured"] is False
        assert st0["selected_model"] == DEFAULT_GEMINI_MODEL
        assert DEFAULT_GEMINI_MODEL in DEFAULT_GEMINI_MODELS

        # Save API key and pick model -> never echoed in response or SQLite.
        cfg = client.post(
            "/api/v1/ai/config",
            json={"api_key": FAKE_GEMINI_KEY, "model": "gemini-2.5-pro"},
            headers=AUTH_HEADERS,
        )
        assert cfg.status_code == 200
        assert FAKE_GEMINI_KEY not in cfg.text
        assert cfg.json()["api_key_configured"] is True
        assert cfg.json()["selected_model"] == "gemini-2.5-pro"

        # Test connection fetches live model list.
        tested = client.post("/api/v1/ai/test", headers=AUTH_HEADERS)
        assert tested.status_code == 200
        test_data = tested.json()
        assert test_data["ok"] is True
        assert "gemini-3.5-flash-lite" in test_data["models"]
        assert "gemini-2.5-pro" in test_data["models"]
        assert FAKE_GEMINI_KEY not in tested.text

        # Confirm SQLite database NEVER contains the raw Gemini API key.
        conn = sqlite3.connect(tmp_path / "data" / "aether.db")
        try:
            dump = "\n".join(conn.iterdump())
        finally:
            conn.close()
        assert FAKE_GEMINI_KEY not in dump

        # Clearing key resets status cleanly.
        cleared = client.post(
            "/api/v1/ai/config",
            json={"clear_api_key": True},
            headers=AUTH_HEADERS,
        )
        assert cleared.status_code == 200
        assert cleared.json()["api_key_configured"] is False
        assert cleared.json()["status"] == "not_configured"
