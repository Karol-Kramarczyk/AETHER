"""Voice effects (sound, shape, no clipping), live switching and the level meter behind the Orb ring."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.voice.audio_output import LocalAudioOutput
from aether.voice.dsp import VOICE_EFFECTS, VoiceProcessor, loudness
from aether.voice.level import LevelMeter

RATE = 24000
BLOCK = int(RATE * 0.04) * 2
TOKEN = "aether_voice_effects_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def tone(freq: float, level: float = 0.02, seconds: float = 0.6) -> bytes:
    time_axis = np.arange(int(RATE * seconds)) / RATE
    return (np.sin(2 * np.pi * freq * time_axis) * level * 32767).astype("<i2").tobytes()


def speech(level: float = 0.5) -> bytes:
    """Voice-like: 130 Hz harmonics with syllables."""
    t = np.arange(RATE) / RATE
    wave = sum(np.sin(2 * np.pi * 130 * k * t) / k for k in range(1, 30)) * (0.55 + 0.45 * np.sin(2 * np.pi * 4 * t))
    return (wave / np.abs(wave).max() * level * 32767).astype("<i2").tobytes()


def render(pcm: bytes, effect: str) -> np.ndarray:
    processor = VoiceProcessor(RATE, effect)
    out = b"".join(processor.process(pcm[i : i + BLOCK], effect) for i in range(0, len(pcm), BLOCK))
    assert len(out) == len(pcm)
    return np.frombuffer(out, dtype="<i2") / 32768


def gain_db(freq: float, effect: str) -> float:
    pcm = tone(freq)
    before = np.frombuffer(pcm, dtype="<i2")[RATE // 5 :] / 32768
    return 20 * np.log10(np.sqrt(np.mean(render(pcm, effect)[RATE // 5 :] ** 2)) / np.sqrt(np.mean(before**2)))


def test_natural_is_bit_exact() -> None:
    pcm = speech()
    processor = VoiceProcessor(RATE)
    assert b"".join(processor.process(pcm[i : i + BLOCK], "natural") for i in range(0, len(pcm), BLOCK)) == pcm


def test_assistant_cuts_rumble_and_lifts_presence() -> None:
    middle = gain_db(600, "assistant")
    assert gain_db(45, "assistant") < middle - 10
    assert 2 < gain_db(2500, "assistant") - middle < 5


def test_radio_keeps_only_the_telephone_band() -> None:
    middle = gain_db(1500, "radio")
    assert gain_db(120, "radio") < middle - 20 and gain_db(8000, "radio") < middle - 20
    assert abs(gain_db(700, "radio") - middle) < 5


def test_robot_adds_a_quiet_echo_after_17_ms() -> None:
    click = np.zeros(RATE // 5, dtype="<i2")
    click[2000] = 8000
    dry, wet = render(click.tobytes(), "assistant"), render(click.tobytes(), "robot")
    echo = slice(2000 + int(RATE * 0.016), 2000 + int(RATE * 0.022))
    assert np.abs(wet[echo]).max() > 4 * np.abs(dry[echo]).max()
    assert 0.08 < np.abs(wet[echo]).max() / np.abs(wet).max() < 0.25


@pytest.mark.parametrize("effect", VOICE_EFFECTS)
def test_loud_speech_never_clips_and_keeps_its_loudness(effect: str) -> None:
    loud = render(speech(1.0), effect)
    assert np.abs(loud).max() <= 1.0
    if effect != "natural":
        assert np.abs(loud).max() < 0.985
    normal = render(speech(0.4), effect)
    change = 20 * np.log10(np.sqrt(np.mean(normal**2)) / np.sqrt(np.mean((np.frombuffer(speech(0.4), "<i2") / 32768) ** 2)))
    assert -9 < change < 6


@pytest.mark.parametrize("effect", ["assistant", "robot", "radio"])
def test_blocks_join_without_clicks(effect: str) -> None:
    """Whole audio at once and in blocks of any size give the same sound."""
    pcm = speech(0.3)
    whole = np.frombuffer(VoiceProcessor(RATE, effect).process(pcm, effect), dtype="<i2") / 32768
    jump = np.abs(np.diff(render(pcm, effect))).max()
    assert jump < 1.3 * np.abs(np.diff(whole)).max()


def test_effect_changes_during_speech_without_a_click() -> None:
    pcm = tone(400, 0.3, 1.0)
    processor, parts = VoiceProcessor(RATE), []
    order = ["natural", "natural", "robot", "robot", "radio", "natural", "natural", "assistant"]
    for index in range(0, len(pcm), BLOCK):
        parts.append(processor.process(pcm[index : index + BLOCK], order[index // BLOCK % len(order)]))
    out = np.frombuffer(b"".join(parts), dtype="<i2") / 32768
    assert np.abs(np.diff(out)).max() < 3 * np.abs(np.diff(np.frombuffer(pcm, "<i2") / 32768)).max()


class FakeStream:
    latency = 0.01

    def __init__(self) -> None:
        self.written: list[bytes] = []

    def write(self, data: bytes) -> None:
        self.written.append(data)
        time.sleep(0.02)

    def abort(self) -> None: ...

    def close(self) -> None: ...


def test_interrupting_processed_speech_is_immediate(monkeypatch: pytest.MonkeyPatch) -> None:
    output, stream = LocalAudioOutput(), FakeStream()
    monkeypatch.setattr(output, "_probe_hardware", lambda: (0, "Głośnik", None))
    monkeypatch.setattr(output, "_open_stream", lambda _device, _rate: stream)
    output.set_effect("robot")
    done: list[bool] = []
    thread = threading.Thread(target=lambda: done.append(output.play(speech() * 20, sample_rate=RATE)))
    thread.start()
    while len(stream.written) < 5:
        time.sleep(0.005)
    assert stream.written[0] != speech()[:BLOCK] and output.meter.read() > 0.2
    started = time.monotonic()
    output.interrupt()
    thread.join(timeout=2)
    assert done == [False] and time.monotonic() - started < 0.06
    assert output.meter.read() == 0


def test_level_meter_waits_for_the_speaker_and_forgets_old_values() -> None:
    now = [0.0]
    meter = LevelMeter(lambda: now[0])
    meter.push(0.5, delay=0.1)
    meter.push(0.8, delay=0.14)
    assert meter.read() == 0
    now[0] = 0.11
    assert meter.read() == 0.5
    now[0] = 0.15
    assert meter.read() == 0.8
    now[0] = 1.0
    assert meter.read() == 0
    assert loudness(b"") == 0 and loudness(tone(300, 0.0)) == 0 and 0.4 < loudness(tone(300, 0.05)) < loudness(tone(300, 0.5))


def test_effect_setting_and_level_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aether.api.voice._LEVEL_IDLE_SECONDS", 0.1)
    app = create_app(load_settings(data_dir=tmp_path, session_token=TOKEN))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:

        def post(path: str, body: dict[str, Any]) -> Any:
            return client.post(f"/api/v1/voice/{path}", headers=HEADERS, json=body)

        assert client.get("/api/v1/voice/status", headers=HEADERS).json()["settings"]["voice_effect"] == "aether_ai"
        assert post("settings", {"voice_effect": "radio"}).json()["settings"]["voice_effect"] == "radio"
        assert app.state.voice_engine._audio_output._effect == "radio"
        assert post("settings", {"voice_effect": "demon"}).status_code == 422
        levels = iter([("speaking", 0.4), ("speaking", 0.4), ("listening", 0.1)])
        monkeypatch.setattr(app.state.voice_engine, "audio_level", lambda: next(levels, ("idle", 0.0)))
        lines = [line for line in post("level/stream", {}).text.split("\n\n") if line]
        assert [json.loads(line.removeprefix("data: ")) for line in lines] == [
            {"state": "speaking", "level": 0.4}, {"state": "listening", "level": 0.1}, {"state": "idle", "level": 0.0},
        ]  # fmt: skip
        assert client.post("/api/v1/voice/level/stream").status_code == 401
