"""Tests for settings validation and secret-masking logging."""

from __future__ import annotations

import io
import logging
from pathlib import Path

import pytest

from aether.config.logging_setup import REDACTED, configure_logging, redact_text
from aether.config.settings import default_data_dir, load_settings


def test_load_settings_enforces_loopback_host(tmp_path: Path) -> None:
    settings = load_settings(data_dir=tmp_path)
    assert settings.host == "127.0.0.1"
    assert settings.port == 8765
    assert len(settings.session_token) >= 32

    with pytest.raises(ValueError, match="127.0.0.1"):
        load_settings(host="0.0.0.0", data_dir=tmp_path)

    with pytest.raises(ValueError, match="127.0.0.1"):
        load_settings(host="192.168.1.50", data_dir=tmp_path)


def test_load_settings_rejects_wildcard_origin_and_short_token(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Wildcard"):
        load_settings(allowed_origins=("*",), data_dir=tmp_path)

    with pytest.raises(ValueError, match="16 characters"):
        load_settings(session_token="too-short", data_dir=tmp_path)


def test_default_data_dir_uses_localappdata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert default_data_dir() == tmp_path / "AETHER" / "data"


def test_logging_masks_tokens_and_secrets() -> None:
    secret_token = "super_secret_session_token_123456"
    stream = io.StringIO()
    logger = configure_logging(level="INFO", extra_secrets=(secret_token,), stream=stream)

    logger.info("Connecting with Bearer %s", secret_token)
    logger.warning("Header Authorization: Bearer abcdef123456 and api_key=sk-test-99999")
    logger.error("Leak check token=%s password=my_password", secret_token)

    output = stream.getvalue()
    assert secret_token not in output
    assert "abcdef123456" not in output
    assert "sk-test-99999" not in output
    assert "my_password" not in output
    assert output.count(REDACTED) >= 4


def test_redact_text_preserves_normal_messages() -> None:
    msg = "Backend started on 127.0.0.1:8765"
    assert redact_text(msg) == msg
