"""Fresh-install smoke test: empty SQLite DB, no Gemini key, no local Whisper/Supertonic models."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import Settings
from aether.database.sqlite_store import CURRENT_SCHEMA_VERSION

TOKEN = "aether_fresh_install_smoke_token_012345"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def test_fresh_install_clean_startup_without_api_key_or_local_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ensure zero external keys and zero pre-downloaded models in the environment.
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "AETHER_WAKE_MODEL_PATH", "AETHER_WAKE_WHISPER_DIR"):
        monkeypatch.delenv(var, raising=False)
    empty_local = tmp_path / "empty_localappdata"
    empty_hf = tmp_path / "empty_hf_cache"
    empty_local.mkdir()
    empty_hf.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(empty_local))
    monkeypatch.setenv("HF_HOME", str(empty_hf))
    monkeypatch.setenv("HF_HUB_CACHE", str(empty_hf / "hub"))

    data_dir = tmp_path / "data"
    settings = Settings(
        host="127.0.0.1",
        port=8765,
        session_token=TOKEN,
        db_path=data_dir / "aether.db",
        allowed_origins=("http://127.0.0.1:1420",),
        data_dir=data_dir,
        project_root=tmp_path,
    )

    with TestClient(create_app(settings=settings), base_url="http://127.0.0.1:8765") as client:
        # 1. Core readiness and authenticated status start cleanly with SQLite v14 and version 1.0.0.
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        status_res = client.get("/api/v1/status", headers=HEADERS)
        assert status_res.status_code == 200
        status_body = status_res.json()
        assert status_body["database"]["schema_version"] == CURRENT_SCHEMA_VERSION
        assert status_body.get("version", status_body.get("backend_version")) == "1.0.0"

        # 2. Default persona on a brand-new database is "protocol".
        ai_status = client.get("/api/v1/ai/status", headers=HEADERS)
        assert ai_status.status_code == 200
        ai_body = ai_status.json()
        assert ai_body["persona_mode"] == "protocol"
        assert ai_body["api_key_configured"] is False
        assert ai_body["ready"] is False
        assert ai_body["status_message"]

        # 3. Local R0 endpoints work immediately without any AI key or model.
        hud = client.get("/api/v1/system/hud", headers=HEADERS)
        assert hud.status_code == 200

        audit_res = client.get("/api/v1/system/audit", headers=HEADERS)
        assert audit_res.status_code == 200
        assert audit_res.json()["undo"] == []

        vault_res = client.get("/api/v1/vault", headers=HEADERS)
        assert vault_res.status_code == 200
        assert vault_res.json()["notes"] == []

        # 4. Missing local Whisper/Supertonic models yield readable status (never HTTP 500).
        voice_res = client.get("/api/v1/voice/status", headers=HEADERS)
        assert voice_res.status_code == 200
        voice_body = voice_res.json()
        assert voice_body["stt"]["ready"] is False
        assert voice_body["settings"]["fast_wake_stt"] is True
        assert voice_body["stt_engine"]["available"] is False
        assert voice_body["stt_engine"]["reason"]

        # 5. Attempting audio transcription without a downloaded model returns a polite non-500 status.
        dummy_wav = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80\x3e\x00\x00\x00\x7d\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00").decode("ascii")
        transcribe_res = client.post(
            "/api/v1/voice/transcribe",
            json={"audio_base64": dummy_wav, "mime_type": "audio/wav"},
            headers=HEADERS,
        )
        assert transcribe_res.status_code < 500
        assert transcribe_res.json().get("detail")

        # 6. Attempting Gemini chat without an API key returns a polite 503/4xx status (never HTTP 500).
        chat_res = client.post(
            "/api/v1/ai/chat",
            json={"message": "Cześć", "provider": "gemini"},
            headers=HEADERS,
        )
        assert chat_res.status_code != 500
        assert chat_res.status_code in {200, 400, 422, 503}
        assert chat_res.json().get("detail")
