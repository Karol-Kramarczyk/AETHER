from __future__ import annotations

import struct
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from aether.ai.prompts.system import CHAT_MODE_DIRECTIVES
from aether.ai.protocol import (
    VerdictOnlySplitter,
    concise_process_spoken_summary,
    extract_decide_verdict,
    spoken_report,
)
from aether.api.system import DEFAULT_COMMAND_BAR_SHORTCUT, DesktopSettingsModel
from aether.config.features import ENABLE_AETHER_SPACE
from aether.core.tasks.pc_commands import PcCommands
from aether.tools.models import ToolExecutionContext
from aether.tools.deep_windows import short_window_name
from aether.tools.pc.hardware import DevOpsArgs, _services
from aether.tools.pc.system import PcSystem
from aether.tools.user_paths import resolve_local
from aether.tools.windows_control import LaunchAppArgs, _launch_app_handler
from aether.voice.barge_in import BargeInGate
from aether.voice.controller import SpokenReply


def _pcm16_block(level: float, duration_ms: int = 20, sample_rate: int = 16000) -> bytes:
    amp = int(max(-32767, min(32767, level * 32767)))
    count = int(sample_rate * duration_ms / 1000)
    return struct.pack(f"<{count}h", *([amp] * count))


def test_barge_in_triggers_on_speech_over_tts_without_echo_ratchet() -> None:
    gate = BargeInGate(sample_rate=16000)
    # Steady TTS echo at ~0.04 RMS during learning window
    for _ in range(15):
        assert gate.feed(_pcm16_block(0.04), output_level=0.35) is None
    # User starts speaking with a natural ramp above TTS echo (16 * 20ms >= 220ms)
    triggered_blocks = None
    for level in [0.06, 0.08, 0.11, 0.14] + [0.16] * 16:
        res = gate.feed(_pcm16_block(level), output_level=0.35)
        if res is not None:
            triggered_blocks = res
            break
    assert triggered_blocks is not None
    assert len(triggered_blocks) > 0


def test_spoken_reply_cancel_clears_queued_sentences_and_calls_stop() -> None:
    engine = MagicMock()
    reply = SpokenReply(engine=engine, voice_id="default", speech_rate=1.0, volume=1.0)
    reply.feed("Pierwsze zdanie. Drugie zdanie. Trzecie zdanie. ")
    reply.cancel()
    assert reply.cancel_event.is_set()
    assert reply.sentences.get_nowait() is None
    assert reply.sentences.empty()


def test_spooler_service_status_deterministic_routing_and_handler() -> None:
    plan = PcCommands(services=object()).plan("sprawdz status uslugi spooler")
    assert plan is not None
    assert plan.steps[0].tool_name == "windows.dev_ops"
    assert plan.steps[0].tool_args["action"] == "service_status"
    assert plan.steps[0].tool_args["service"] == "spooler"

    fake_pc = MagicMock(spec=PcSystem)
    fake_pc.query_service.return_value = [
        {
            "name": "Spooler",
            "label": "Print Spooler",
            "status": "running",
        }
    ]
    fake_ctx = SimpleNamespace(
        pc=SimpleNamespace(
            system=fake_pc,
            language=lambda: "pl",
            say=lambda pl, en: pl,
        )
    )
    res = _services(DevOpsArgs(action="service_status", service="spooler"), fake_ctx)  # type: ignore[arg-type]
    assert "Print Spooler" in res["summary"]
    assert "działa" in res["summary"]
    assert "Running" in res["summary"]
    assert res["services"][0]["status"] == "running"
    assert "Print Spooler" in res["spoken_summary"]


def test_short_app_launch_and_window_messages_without_pid_or_english_dup() -> None:
    ctx = ToolExecutionContext(
        workspace_dir=Path.cwd(),
        workspace_notes_dir=Path.cwd(),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {},
        registry_summary_provider=lambda: {},
        app_launcher=lambda _app_id, _exe: {"pid": 26068, "exit_code": None},
    )
    res = _launch_app_handler(LaunchAppArgs(app_id="calc"), ctx)
    assert res["summary"] == "Uruchomiono Kalkulator."
    assert "(Calculator)" not in res["summary"]
    assert "PID" not in res["summary"]
    assert res["pid"] == 26068

    assert (
        short_window_name(
            "Konfiguracja Ollama i AETHER - Google Gemini — Mozilla Firefox",
            "firefox.exe",
        )
        == "Firefox"
    )
    assert short_window_name("Bez tytułu — Notatnik", "notepad.exe") == "Notatnik"


def test_concise_process_spoken_summary_and_spoken_report_strip_exe_and_pid() -> None:
    rows = [
        {"name": "firefox.exe", "ram_mb": 1897.48},
        {"name": "firefox.exe", "ram_mb": 512.11},
        {"name": "python.exe", "ram_mb": 892.19},
        {"name": "Code.exe", "ram_mb": 640.00},
        {"name": "explorer.exe", "ram_mb": 120.0},
    ]
    spoken = concise_process_spoken_summary(rows, english=False)
    assert "Firefox" in spoken
    assert "Python" in spoken
    assert ".exe" not in spoken
    assert "1897.48" not in spoken

    cleaned = spoken_report(
        "Top procesy RAM: firefox.exe (1897.48 MB), python.exe (892.19 MB), Code.exe (640.00 MB).",
        english=False,
    )
    assert ".exe" not in cleaned
    assert "1897.48" not in cleaned


def test_standard_user_folders_resolve_automatically_for_pl_and_en() -> None:
    pobrane = resolve_local("Pobrane")
    downloads = resolve_local("Downloads")
    assert pobrane is not None and downloads is not None
    assert pobrane == downloads
    assert resolve_local("Pulpit") == resolve_local("Desktop")
    assert resolve_local("Dokumenty") == resolve_local("Documents")
    sub = resolve_local("Pobrane/raporty")
    assert sub == pobrane / "raporty"
    # Arbitrary non-standard relative names are still rejected
    assert resolve_local("nieznany_katalog") is None


def test_decide_mode_is_concise_and_tts_reads_only_verdict() -> None:
    directive = CHAT_MODE_DIRECTIVES["decide"]
    assert "1 krótk" in directive or "maksymalnie" in directive.lower()
    assert "Werdykt" in directive

    sample_reply = (
        "**React**\n"
        "+ Największy ekosystem.\n"
        "- Więcej boilerplate.\n"
        "Ryzyko: wybór zależności.\n\n"
        "**Vue**\n"
        "+ Szybki start.\n"
        "- Mniejszy rynek.\n"
        "Ryzyko: mniejsza pula ofert.\n\n"
        "**Werdykt:** Wybierz React dla dużego projektu komercyjnego."
    )
    verdict = extract_decide_verdict(sample_reply)
    assert verdict is not None
    assert "Wybierz React dla dużego projektu komercyjnego." in verdict
    assert "Największy ekosystem" not in verdict

    splitter = VerdictOnlySplitter()
    for chunk in [sample_reply[:40], sample_reply[40:120], sample_reply[120:]]:
        assert splitter.push(chunk) == []
    flushed = " ".join(splitter.flush())
    assert "Wybierz React dla dużego projektu komercyjnego." in flushed
    assert "Największy ekosystem" not in flushed


def test_alt_p_default_shortcut_and_aetherspace_disabled_by_default(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from aether.api.server import create_app
    from aether.config.settings import load_settings

    assert DEFAULT_COMMAND_BAR_SHORTCUT == "Alt+P"
    settings = DesktopSettingsModel()
    assert settings.command_bar_shortcut == "Alt+P"
    assert settings.orb_live_captions_enabled is True
    assert ENABLE_AETHER_SPACE is False

    token = "aether_ux13_test_token_0123456789"
    app = create_app(
        load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "workspace", session_token=token),
        task_step_delay_seconds=0.0,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"Authorization": f"Bearer {token}"}) as client:
        assert getattr(app.state, "aether_space", None) is None
        assert client.get("/api/v1/aether-space/status").status_code == 404
