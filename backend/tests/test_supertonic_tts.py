"""Supertonic 3 as the default voice: conversion, "AETHER AI" filter, language, download and the Windows fallback."""

from __future__ import annotations

import hashlib
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.voice import supertonic_tts
from aether.voice.controller import SETTING_DEFAULT_VOICE_ID, SETTING_VOICE_EFFECT, VoiceEngine
from aether.voice.dsp import VoiceProcessor
from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile
from aether.voice.supertonic_tts import SUPERTONIC_VOICES, SupertonicTTS, to_pcm16
from aether.voice.tts import SPEECH_LANGUAGE
from aether.voice.tts_router import TTSRouter

RATE = 24000
TOKEN = "aether_supertonic_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def wave(seconds: float = 1.0, freq: float = 440.0, level: float = 0.4) -> np.ndarray:
    t = np.arange(int(44100 * seconds)) / 44100
    return (np.sin(2 * np.pi * freq * t) * level).astype(np.float32).reshape(1, -1)


class FakeTTS:
    """Same calls as ``supertonic.TTS``; it refuses characters outside its alphabet like the real one."""

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.error = error
        self.model = SimpleNamespace(text_processor=self)

    def validate_text(self, text: str) -> tuple[bool, list[str]]:
        unknown = [char for char in text if char in "→„”"]
        return not unknown, unknown

    def get_voice_style(self, name: str) -> str:
        return f"style-{name}"

    def synthesize(self, text: str, **options: Any) -> tuple[np.ndarray, list[float]]:
        if self.error:
            raise self.error
        self.calls.append({"text": text, **options})
        return wave(), [1.0]


class WindowsVoice:
    name = "windows-sapi"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name=self.name, available=True)

    def list_voices(self) -> list[VoiceProfile]:
        return [VoiceProfile(id="pl-PL-aether-calm", name="Paulina", language="pl-PL", engine=self.name)]

    def synthesize(self, text: str, *, voice_id: str, speech_rate: float, volume: float) -> TTSResult:
        self.calls.append((text, voice_id))
        return TTSResult(
            text=text, voice_id=voice_id, speech_rate=speech_rate, volume=volume, engine=self.name,
            synthesized=True, fallback_to_browser_tts=False, sample_rate=22050, audio_bytes=b"\1\0" * 100,
        )  # fmt: skip


class Speaker:
    device_available = True

    def __init__(self) -> None:
        self.effects: list[str] = []
        self.played: list[tuple[int, int]] = []

    def set_effect(self, effect: str) -> None:
        self.effects.append(effect)

    def set_volume(self, _volume: float) -> None: ...

    def availability_reason(self) -> None: ...

    def play(self, audio: bytes, *, sample_rate: int, volume: float, cancel_event: threading.Event) -> bool:
        self.played.append((len(audio), sample_rate))
        return True

    def interrupt(self) -> bool:
        return False

    stop = release = interrupt


def make_store(tmp_path: Path) -> SQLiteStore:
    store = SQLiteStore(tmp_path / "voice.db")
    store.initialize()
    return store


def fake_engine(tmp_path: Path, model: FakeTTS | None = None) -> tuple[SupertonicTTS, FakeTTS]:
    model = model or FakeTTS()
    return SupertonicTTS(tmp_path / "model", factory=lambda _path: model), model


@pytest.mark.parametrize("freq", [220.0, 1000.0, 5000.0])
def test_float32_44k_becomes_pcm16_mono_at_the_neural_rate(freq: float) -> None:
    pcm = to_pcm16(wave(1.0, freq))
    assert isinstance(pcm, bytes)
    samples = np.frombuffer(pcm, dtype="<i2")
    assert samples.size == RATE
    middle = samples[2000:-2000] / 32767
    assert np.abs(middle).max() == pytest.approx(0.4, abs=0.01)
    spectrum = np.abs(np.fft.rfft(middle * np.hanning(middle.size)))
    assert spectrum.argmax() * RATE / middle.size == pytest.approx(freq, abs=3)


def test_conversion_removes_what_24k_cannot_carry_and_survives_bad_samples() -> None:
    assert np.abs(np.frombuffer(to_pcm16(wave(0.5, 15000)), "<i2")[1000:-1000]).max() < 60  # no aliasing to 9 kHz
    broken = wave(0.2) * 10
    broken[0, 100], broken[0, 200] = np.nan, np.inf
    samples = np.frombuffer(to_pcm16(broken), "<i2")
    assert samples.max() == 32767 and samples.min() == -32768
    assert to_pcm16(np.zeros((1, 0), dtype=np.float32)) == b""


@pytest.mark.parametrize("source", ["loud", "silence", "noise"])
def test_aether_ai_filter_keeps_length_and_never_clips(source: str) -> None:
    if source == "loud":
        pcm = np.where(np.arange(RATE) % 200 < 100, 32767, -32768).astype("<i2").tobytes()
    elif source == "silence":
        pcm = bytes(RATE * 2)
    else:
        pcm = np.random.default_rng(1).integers(-32768, 32767, RATE).astype("<i2").tobytes()
    processor, out = VoiceProcessor(RATE, "aether_ai"), b""
    for start in range(0, len(pcm), 1920):
        block = processor._chain.process(np.frombuffer(pcm[start : start + 1920], "<i2") / 32768)
        assert np.isfinite(block).all()
    processor = VoiceProcessor(RATE, "aether_ai")
    for start in range(0, len(pcm), 1920):
        out += processor.process(pcm[start : start + 1920], "aether_ai")
    assert len(out) == len(pcm)
    samples = np.frombuffer(out, "<i2").astype(int)
    assert np.abs(samples).max() <= 32767
    assert (samples == 0).all() == (source == "silence")


def test_aether_ai_adds_one_quiet_reflection_after_12_ms() -> None:
    click = np.zeros(RATE // 4, dtype="<i2")
    click[2000] = 8000
    dry = np.frombuffer(VoiceProcessor(RATE, "assistant").process(click.tobytes(), "assistant"), "<i2").astype(float)
    wet = np.frombuffer(VoiceProcessor(RATE, "aether_ai").process(click.tobytes(), "aether_ai"), "<i2").astype(float)
    difference = np.abs(wet - 0.94 * dry)
    peak = int(np.abs(dry).argmax())
    assert int(difference.argmax()) == pytest.approx(peak + round(RATE * 0.012), abs=2)
    assert difference.max() / np.abs(dry).max() == pytest.approx(0.06, abs=0.01)


def test_aether_ai_costs_less_than_10_ms_per_block() -> None:
    pcm = np.random.default_rng(2).integers(-9000, 9000, RATE).astype("<i2").tobytes()
    processor = VoiceProcessor(RATE, "aether_ai")
    times = []
    for start in range(0, len(pcm), 1920):
        began = time.perf_counter()
        processor.process(pcm[start : start + 1920], "aether_ai")
        times.append(time.perf_counter() - began)
    assert sorted(times)[len(times) // 2] < 0.010


def test_language_speed_and_steps_reach_the_model(tmp_path: Path) -> None:
    engine, model = fake_engine(tmp_path)
    ui = {"language": "pl"}
    router = TTSRouter(base=WindowsVoice(), supertonic=engine, language=lambda: ui["language"])

    def speak(text: str, voice: str = "supertonic:M1", rate: float = 1.0) -> TTSResult:
        return router.synthesize(text, voice_id=voice, speech_rate=rate, volume=1.0)

    first = speak("Cześć.")
    assert (first.engine, first.voice_id, first.sample_rate) == ("supertonic", "supertonic:M1", RATE)
    ui["language"] = "en"
    speak("Hello.", "supertonic:M5", 1.3)
    token = SPEECH_LANGUAGE.set("pl")
    try:
        speak("Znowu po polsku → „cytat”.")
    finally:
        SPEECH_LANGUAGE.reset(token)
    assert [call["lang"] for call in model.calls] == ["pl", "en", "pl"]
    assert [call["voice_style"] for call in model.calls] == ["style-M1", "style-M5", "style-M1"]
    assert [call["speed"] for call in model.calls] == [1.0, 1.3, 1.0]
    assert {call["total_steps"] for call in model.calls} == {5}
    assert model.calls[2]["text"] == 'Znowu po polsku   "cytat".'
    speak("Bardzo wolno.", rate=0.5)
    assert model.calls[3]["speed"] == 0.7  # the rest is done without changing the pitch


def test_voices_start_with_m1_and_m5(tmp_path: Path) -> None:
    router = TTSRouter(base=WindowsVoice(), supertonic=fake_engine(tmp_path)[0])
    ids = [voice.id for voice in router.list_voices()]
    assert ids[:10] == [f"supertonic:{voice}" for voice in ("M1", "M5", "M2", "M3", "M4", "F1", "F2", "F3", "F4", "F5")]
    assert router.engines()[0].id == "supertonic" and router.engines()[0].privacy == "offline"


def test_default_is_m1_with_aether_ai_and_reports_what_was_heard(tmp_path: Path) -> None:
    store, speaker = make_store(tmp_path), Speaker()
    router = TTSRouter(base=WindowsVoice(), supertonic=fake_engine(tmp_path)[0])
    voice = VoiceEngine(store, tts_engine=router, audio_output=speaker)
    settings = voice.get_status()["settings"]
    assert (settings["default_voice_id"], settings["voice_effect"]) == ("supertonic:M1", "aether_ai")
    status = voice.speak("Dzień dobry.")["status"]
    assert (status["last_engine"], status["last_voice_id"]) == ("supertonic", "supertonic:M1")
    assert speaker.effects[-1] == "aether_ai"
    voice.speak("Tylko to zdanie.", voice_effect="natural", language="en")
    voice.speak("Kolejne zdanie.")
    assert speaker.effects[-2:] == ["natural", "aether_ai"]
    assert store.get_setting(SETTING_VOICE_EFFECT) is None


@pytest.mark.parametrize("stored", [None, "supertonic:M1", "supertonic:M5"])
def test_without_the_model_windows_reads_and_the_choice_stays(tmp_path: Path, stored: str | None) -> None:
    store, windows = make_store(tmp_path), WindowsVoice()
    if stored:
        store.set_setting(SETTING_DEFAULT_VOICE_ID, stored)
    engine = SupertonicTTS(tmp_path / "missing")
    assert not engine.ready()
    voice = VoiceEngine(store, tts_engine=TTSRouter(base=windows, supertonic=engine), audio_output=Speaker())
    status = voice.speak("Czyta głos Windows.")["status"]
    assert status["last_engine"] == "windows-sapi"
    assert windows.calls == [("Czyta głos Windows.", "pl-PL-aether-calm")]
    assert status["settings"]["default_voice_id"] == (stored or "supertonic:M1")
    assert store.get_setting(SETTING_DEFAULT_VOICE_ID) == stored


def test_broken_model_falls_back_once_and_says_why(tmp_path: Path) -> None:
    windows, notices = WindowsVoice(), []
    engine, model = fake_engine(tmp_path, FakeTTS(RuntimeError("onnx")))
    router = TTSRouter(base=windows, supertonic=engine)
    router.on_fallback = notices.append
    for text in ("Pierwsze.", "Drugie."):
        assert router.synthesize(text, voice_id="supertonic:M1", speech_rate=1.0, volume=1.0).engine == "windows-sapi"
    assert len(notices) == 1 and "Windows" in notices[0]
    assert not router.engines()[0].ready
    model.error = None
    router.retry_now("supertonic")
    assert router.synthesize("Trzecie.", voice_id="supertonic:M1", speech_rate=1.0, volume=1.0).engine == "supertonic"


def test_punctuation_alone_does_not_switch_the_voice_off(tmp_path: Path) -> None:
    router = TTSRouter(base=WindowsVoice(), supertonic=fake_engine(tmp_path)[0])
    assert router.synthesize("→", voice_id="supertonic:M1", speech_rate=1.0, volume=1.0).engine == "windows-sapi"
    assert router.synthesize("Dalej.", voice_id="supertonic:M1", speech_rate=1.0, volume=1.0).engine == "supertonic"


@pytest.fixture
def small_model(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files = {"onnx/a.onnx": b"a" * 3000, "voice_styles/M1.json": b"{}", "LICENSE": b"text"}
    specs = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in files.items()}
    monkeypatch.setattr(supertonic_tts, "MODEL_FILES", specs)
    monkeypatch.setattr(supertonic_tts, "MODEL_BYTES", sum(map(len, files.values())))
    monkeypatch.setattr(supertonic_tts, "_package_found", lambda: True)
    return files


def wait_for(condition: Any, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.01)


def test_download_is_pinned_verified_and_resumed(tmp_path: Path, small_model: dict[str, bytes]) -> None:
    served, asked = dict(small_model), []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=served[str(request.url).split(supertonic_tts._REVISION + "/")[1]])

    served["voice_styles/M1.json"] = b"[]"  # same size, other content
    engine = SupertonicTTS(tmp_path / "model", transport=httpx.MockTransport(handler))
    engine.start_download()
    wait_for(lambda: engine.status()["error"])
    assert "uszkodzony" in engine.status()["error"] and not engine.ready()
    assert not list(tmp_path.rglob("*.part"))
    served.update(small_model)
    engine.start_download()
    wait_for(engine.ready)
    wait_for(lambda: not engine.status()["downloading"])
    assert sum(url.endswith("a.onnx") for url in asked) == 1  # already complete, not downloaded again
    assert all(url.startswith("https://huggingface.co/Supertone/supertonic-3/resolve/") for url in asked)


def test_copy_from_the_package_cache_is_used(
    tmp_path: Path, small_model: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    for name, data in small_model.items():
        (cache / name).parent.mkdir(parents=True, exist_ok=True)
        (cache / name).write_bytes(data)
    monkeypatch.setattr(supertonic_tts, "PACKAGE_CACHE_DIRS", (cache,))
    engine = SupertonicTTS(tmp_path / "model")
    assert engine.ready() and engine.model_dir() == cache
    (cache / "LICENSE").write_bytes(b"cut")
    assert not SupertonicTTS(tmp_path / "model").ready()


def test_api_lists_supertonic_and_starts_without_the_model(tmp_path: Path) -> None:
    app = create_app(load_settings(data_dir=tmp_path, session_token=TOKEN))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        overview = client.get("/api/v1/voice/tts", headers=HEADERS).json()
        assert overview["supertonic"]["ready"] is False
        assert overview["engines"][0]["id"] == "supertonic"
        status = client.get("/api/v1/voice/status", headers=HEADERS).json()
        assert [voice["id"] for voice in status["voices"]][:2] == ["supertonic:M1", "supertonic:M5"]
        assert status["settings"]["default_voice_id"] == "supertonic:M1"
        assert client.post("/api/v1/voice/tts/supertonic/download").status_code == 401
        bad = client.post("/api/v1/voice/speak", headers=HEADERS, json={"text": "x", "language": "de"})
        assert bad.status_code == 422


def test_every_voice_has_a_description() -> None:
    assert len(SUPERTONIC_VOICES) == 10 and all(label.startswith(voice) for voice, label in SUPERTONIC_VOICES.items())
