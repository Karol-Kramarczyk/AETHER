"""Standby ("Hej AETHER"): local recognition, privacy defaults, session timing and emergency stop."""

from __future__ import annotations

import math
import struct
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.voice import controller
from aether.voice.controller import VoiceEngine, VoiceStateError
from aether.voice.models import STTResult, VoiceEngineCapability
from aether.voice.standby import WAKE_PROMPT, matches_wake_phrase, recognize_wake_phrase

TOKEN = "aether_standby_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.mark.parametrize(
    "text",
    ["Hej AETHER!", "hej aether", "Ej aether", "hey aether", "hej eter.", "Hej ajter", "eiter", "Aether", "ej, eter",
     "Hej Aeter, otwórz notatnik", "hejeter", "Hej a eter", "hej etter", "No hej eter", "GY-ETER."],
)  # fmt: skip
def test_spellings_of_the_wake_phrase(text: str) -> None:
    assert matches_wake_phrase(text)


@pytest.mark.parametrize(
    "text",
    ["", "...", "Hej Piotrek, chodź", "Hej Peter", "hej, teraz", "Hej, ale to ładne", "No hej, co tam", "Dobrze",
     "naciśnij enter", "Hej, enter", "Kup mi eter w aptece jutro", "Jaki jest metr", "Ej, terapia była wczoraj",
     "Hej ka, idziemy", "Aether, ej eter, ej eter, ej eter"],
)  # fmt: skip
def test_other_speech_does_not_wake(text: str) -> None:
    assert not matches_wake_phrase(text)


def test_start_is_heard_again_only_when_the_greeting_was_lost() -> None:
    long_pcm = b"\0\0" * 40000
    heard = iter(["Otwórz notatnik", "Hej Aether!"])
    assert recognize_wake_phrase(long_pcm, lambda _pcm: next(heard)) == ("Hej Aether! Otwórz notatnik", True)
    # A clear greeting to someone else is final: the shortened sound would only invite a false match.
    heard = iter(["Hej, ale to ładne", "Hej Aether"])
    assert recognize_wake_phrase(long_pcm, lambda _pcm: next(heard)) == ("Hej, ale to ładne", False)


class FakeMic:
    device_available = True
    device_name = "Test"

    def __init__(self) -> None:
        self.active = False
        self.consumer: Callable[[bytes], None] = lambda _pcm: None

    def set_consumer(self, consumer: Callable[[bytes], None]) -> None:
        self.consumer = consumer

    def availability_reason(self) -> str | None:
        return None

    def start(self) -> bool:
        self.active = True
        return True

    def stop(self) -> None:
        self.active = False

    release = stop


class FakeSpeaker:
    device_available = True
    device_name = "Test"
    last_error = None

    def __init__(self) -> None:
        self.played: list[bytes] = []

    def availability_reason(self) -> str | None:
        return None

    def set_volume(self, volume: float) -> None: ...

    def play(self, audio: bytes, **_options: Any) -> bool:
        self.played.append(audio)
        return True

    def interrupt(self) -> bool:
        return False

    def stop(self) -> None: ...

    release = stop


class FakeSTT:
    name = "fake"

    def __init__(self) -> None:
        self.heard = "Hej Aether"
        self.prompts: list[str | None] = []
        self.gate = threading.Event()
        self.gate.set()

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name="fake", available=True, reason="Test")

    def transcribe(self, _audio: bytes, *, wake_prompt: str | None = None, **_options: Any) -> STTResult:
        self.prompts.append(wake_prompt)
        self.gate.wait(2)
        return STTResult(transcript=self.heard, engine="fake")


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.store = SQLiteStore(tmp_path / "t.db")
        self.store.initialize()
        self.mic, self.stt, self.speaker = FakeMic(), FakeSTT(), FakeSpeaker()
        self.engine = VoiceEngine(self.store, audio_input=self.mic, stt_engine=self.stt, audio_output=self.speaker)

    def say(self, seconds: float = 0.6) -> None:
        """Speech followed by a pause, in 80 ms blocks."""
        self.engine._ignore_audio_until = 0.0
        loud = [int(8000 * math.sin(i * 0.3)) for i in range(1280)]
        for _ in range(round(seconds / 0.08)):
            self.mic.consumer(struct.pack("<1280h", *loud))
        self.quiet(14)

    def quiet(self, blocks: int = 1) -> None:
        for _ in range(blocks):
            self.mic.consumer(b"\0\0" * 1280)

    def wait(self, condition: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = self.engine.get_status()
            if condition(status):
                return status
            time.sleep(0.01)
        raise AssertionError(status)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_off_by_default_and_the_microphone_stays_closed(rig: Rig) -> None:
    rig.engine.resume_wake_monitor()
    status = rig.engine.get_status()
    assert status["standby"]["enabled"] is False
    assert status["settings"]["standby_autostart"] is False
    assert not rig.mic.active
    # Enabling standby is not a persistent choice; only the separate switch is.
    rig.engine.set_standby(True)
    assert rig.store.get_setting("voice.standby_autostart") is None


def test_autostart_opens_standby_when_the_user_chose_it(rig: Rig) -> None:
    rig.engine.update_settings(standby_autostart=True)
    assert not rig.mic.active
    rig.engine.resume_wake_monitor()
    assert rig.engine.get_status()["standby"]["listening"] is True


def test_wake_phrase_starts_listening_with_a_sound(rig: Rig) -> None:
    rig.engine.set_standby(True)
    rig.say()
    status = rig.wait(lambda s: s["session_active"])
    assert status["state"] == "listening"
    assert status["last_wake_event"]["source"] == "standby"
    assert rig.stt.prompts == [WAKE_PROMPT]
    rig.wait(lambda _s: len(rig.speaker.played) == 1)
    # The phrase itself is never treated as a command.
    assert status["transcript_seq"] == 0


def test_other_speech_is_shown_but_neither_wakes_nor_is_stored(rig: Rig) -> None:
    rig.engine.set_standby(True)
    rig.stt.heard = "Tajna rozmowa przy stole"
    rig.say()
    status = rig.wait(lambda s: s["standby"]["last_phrase"] is not None)
    assert status["standby"]["last_matched"] is False
    assert not status["session_active"]
    assert "Tajna rozmowa" not in str(rig.store.list_recent_events(100))
    assert "Tajna rozmowa".encode() not in (rig.store.db_path.read_bytes())


def test_silence_after_waking_returns_to_standby(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(controller, "STANDBY_COMMAND_SECONDS", 0.05)
    rig.engine.set_standby(True)
    rig.say()
    rig.wait(lambda s: s["session_active"])
    time.sleep(0.1)
    rig.engine._ignore_audio_until = 0.0
    rig.quiet()
    status = rig.engine.get_status()
    assert not status["session_active"]
    assert status["standby"]["listening"] is True


def test_command_is_transcribed_and_then_standby_returns(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.engine.set_standby(True)
    rig.say()
    rig.wait(lambda s: s["session_active"])
    rig.stt.heard = "Otwórz notatnik"
    rig.say()
    status = rig.engine.get_status()
    assert (status["last_transcript"], status["transcript_seq"]) == ("Otwórz notatnik", 1)
    assert status["session_active"]  # conversation mode: a follow-up is possible
    monkeypatch.setattr(rig.engine, "_return_to_standby_at", time.monotonic() - 1)
    rig.quiet()
    assert rig.engine.get_status()["standby"]["listening"] is True


def test_manual_session_never_times_out(rig: Rig) -> None:
    rig.engine.set_standby(True)
    rig.engine.start_session()
    assert rig.engine._return_to_standby_at is None
    rig.engine.stop_session()
    assert rig.engine.get_status()["standby"]["listening"] is True


@pytest.mark.parametrize("stop", ["emergency_stop", "pause_listening"])
def test_stop_releases_the_microphone_and_turns_standby_off(rig: Rig, stop: str) -> None:
    rig.engine.set_standby(True)
    rig.stt.gate.clear()
    rig.say()  # recognition is in progress when the user stops everything
    getattr(rig.engine, stop)()
    assert not rig.mic.active
    rig.stt.gate.set()
    time.sleep(0.1)
    status = rig.engine.get_status()
    assert not status["standby"]["enabled"]
    assert not status["session_active"]
    assert not rig.mic.active


def test_disabling_voice_turns_standby_off(rig: Rig) -> None:
    rig.engine.set_standby(True)
    rig.engine.update_settings(voice_enabled=False)
    assert not rig.mic.active
    with pytest.raises(VoiceStateError):
        rig.engine.set_standby(True)


def _test_in_background(rig: Rig, timeout: float) -> tuple[threading.Thread, list[dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    thread = threading.Thread(target=lambda: results.append(rig.engine.test_standby(timeout)))
    thread.start()
    rig.wait(lambda s: s["standby"]["testing"] and rig.mic.active)
    return thread, results


def test_wake_test_reports_what_was_heard_without_waking(rig: Rig) -> None:
    thread, results = _test_in_background(rig, 0.5)
    rig.say()
    thread.join(3)
    assert results[0]["matched"] is True
    assert results[0]["heard"] == "Hej Aether"
    assert not rig.engine.get_status()["session_active"]
    assert not rig.mic.active


def test_wake_test_ends_on_silence_and_on_kill_switch(rig: Rig) -> None:
    assert rig.engine.test_standby(0.05)["heard"] is None
    thread, results = _test_in_background(rig, 5)
    rig.engine.emergency_stop()
    thread.join(1)
    assert results[0]["message"] == "Test przerwany."
    assert not rig.mic.active


def test_long_speech_is_recognized_only_at_its_start(rig: Rig) -> None:
    rig.engine.set_standby(True)
    rig.stt.heard = "Hej, telewizor gra"
    rig.say(9.0)
    time.sleep(0.1)
    assert len(rig.stt.prompts) == 1


def test_api_switches_standby_and_explains_a_missing_microphone(tmp_path: Path) -> None:
    app = create_app(load_settings(data_dir=tmp_path / "data", session_token=TOKEN))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        response = client.post("/api/v1/voice/standby", json={"enabled": True}, headers=HEADERS)
        assert response.status_code == 400
        assert client.post("/api/v1/voice/standby", json={"enabled": False}, headers=HEADERS).status_code == 200
        status = client.post("/api/v1/voice/settings", json={"standby_autostart": True}, headers=HEADERS).json()
        assert status["settings"]["standby_autostart"] is True
        assert client.post("/api/v1/voice/standby/test").status_code == 401
