"""Microphone path: 16 kHz conversion, PL/EN wake phrases, device choice, recovery and honest errors."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from test_standby import Rig

from aether.voice import audio_devices, audio_input, controller
from aether.voice.audio_input import LocalAudioInput
from aether.voice.controller import VoiceStateError
from aether.voice.resample import StreamResampler
from aether.voice.standby import WAKE_PROMPTS, matches_wake_phrase, min_speech_level


def _tone(rate: int, hz: float, seconds: float = 0.5, channels: int = 1) -> bytes:
    wave = 12000 * np.sin(2 * np.pi * hz * np.arange(int(rate * seconds)) / rate)
    return np.repeat(wave.astype("<i2"), channels).tobytes()


def _resample(pcm: bytes, rate: int, channels: int = 1, block: int = 3840) -> Any:
    convert = StreamResampler(rate, channels)
    size = block * 2 * channels
    return np.frombuffer(b"".join(convert.process(pcm[i : i + size]) for i in range(0, len(pcm), size)), "<i2")


@pytest.mark.parametrize(("rate", "channels"), [(48000, 1), (48000, 2), (44100, 1), (32000, 1), (16000, 2)])
def test_speech_band_survives_conversion_to_16k_mono(rate: int, channels: int) -> None:
    out = _resample(_tone(rate, 1000, channels=channels), rate, channels).astype(float)
    assert abs(len(out) - 8000) <= 40
    spectrum = np.abs(np.fft.rfft(out * np.hanning(len(out))))
    assert abs(spectrum.argmax() * 16000 / len(out) - 1000) < 5
    assert 11000 < np.abs(out[500:-500]).max() < 12500  # no level change
    assert np.abs(np.diff(out)).max() < 12000 * 2 * np.pi * 1000 / 16000 * 1.1  # no clicks between blocks


def test_tones_above_8k_are_removed_instead_of_folding_into_speech() -> None:
    assert np.abs(_resample(_tone(48000, 11000), 48000)[200:]).max() < 200


@pytest.mark.parametrize(
    "text",
    ["hej aether", "ej aether", "hej eter", "hej aeter", "aether", "eter", "ether",
     "hey aether", "Hi Aether!", "either", "Hey, either.", "Hey Ether, open notepad", "Okay Aether"],
)  # fmt: skip
def test_polish_and_english_phrases_wake(text: str) -> None:
    assert matches_wake_phrase(text)


@pytest.mark.parametrize(
    "text",
    ["Either way we go", "hey there, how are you", "hi Peter", "Hey Esther", "the weather is nice", "hey, after lunch",
     "Dzień dobry", "to jest inny temat", "either one", "hello everyone", "hejka co tam", "Hi, enter the room"],
)  # fmt: skip
def test_random_polish_and_english_words_do_not_wake(text: str) -> None:
    assert not matches_wake_phrase(text)


def test_sensitivity_changes_loudness_and_spelling_tolerance() -> None:
    assert min_speech_level(1.0) < min_speech_level(0.55) < min_speech_level(0.1)
    assert min_speech_level(0.55) == pytest.approx(0.010, abs=1e-3)
    assert matches_wake_phrase("hej eder") and not matches_wake_phrase("hej eder", sensitivity=0.1)
    assert matches_wake_phrase("eder", sensitivity=1.0) and not matches_wake_phrase("eder")
    assert matches_wake_phrase("hej eter", sensitivity=0.1)


class FakeStream:
    def __init__(self, options: dict[str, Any]) -> None:
        self.options = options
        self.closed = False

    def start(self) -> None: ...

    def abort(self) -> None: ...

    def close(self) -> None:
        self.closed = True


def _fake_portaudio(monkeypatch: pytest.MonkeyPatch, *, refuses: Any) -> list[FakeStream]:
    streams: list[FakeStream] = []
    devices = [
        {"name": "Mapper", "max_input_channels": 2, "default_samplerate": 44100.0},
        {"name": "Mikrofon USB z bardzo długą naz", "max_input_channels": 1, "default_samplerate": 44100.0},
        {"name": "Mikrofon USB z bardzo długą nazwą", "max_input_channels": 2, "default_samplerate": 48000.0},
    ]
    apis = [
        {"name": "MME", "devices": [0, 1], "default_input_device": 1},
        {"name": "Windows WASAPI", "devices": [2], "default_input_device": 2},
    ]

    def open_stream(**options: Any) -> FakeStream:
        if refuses(options):
            raise RuntimeError("Invalid sample rate")
        streams.append(FakeStream(options))
        return streams[-1]

    monkeypatch.setitem(
        sys.modules, "sounddevice",
        SimpleNamespace(query_devices=lambda: devices, query_hostapis=lambda: apis, RawInputStream=open_stream),
    )  # fmt: skip
    monkeypatch.setattr(audio_devices, "sounddevice_installed", lambda: True)
    monkeypatch.setattr(audio_input, "microphone_blocked_by_windows", lambda: False)
    monkeypatch.setattr(audio_input, "find_default_device", audio_devices.find_default_device)
    return streams


def test_device_without_16k_is_opened_at_its_own_rate_and_converted(monkeypatch: pytest.MonkeyPatch) -> None:
    streams = _fake_portaudio(monkeypatch, refuses=lambda o: o["samplerate"] != 48000 or o["channels"] != 2)
    mic = LocalAudioInput()
    got: list[bytes] = []
    arrived = threading.Event()
    mic.set_consumer(lambda pcm: (got.append(pcm), arrived.set()))
    mic.set_device("Mikrofon USB z bardzo długą nazwą")
    assert mic.start() and mic.source_rate == 48000 and mic.silent
    streams[0].options["callback"](_tone(48000, 500, 0.08, 2), 3840, None, None)
    assert arrived.wait(2)
    assert abs(len(got[0]) // 2 - 1280) <= 40
    assert not mic.silent and not mic.stalled
    mic.release()
    assert streams[0].closed and mic.released


def test_long_name_cut_by_mme_is_still_found(monkeypatch: pytest.MonkeyPatch) -> None:
    streams = _fake_portaudio(monkeypatch, refuses=lambda _o: False)
    assert audio_devices.list_input_devices() == [{"name": "Mikrofon USB z bardzo długą nazwą", "is_default": True}]
    mic = LocalAudioInput()
    mic.set_device("Mikrofon USB z bardzo długą nazwą")
    assert mic.start()
    assert (streams[0].options["device"], streams[0].options["samplerate"]) == (1, 48000)  # its real rate, not the one MME reports
    mic.release()


def test_missing_and_blocked_microphone_are_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_portaudio(monkeypatch, refuses=lambda _o: False)
    mic = LocalAudioInput()
    mic.set_device("Odłączony mikrofon")
    assert not mic.start()
    assert "nie jest podłączony" in (mic.availability_reason() or "")
    mic.set_device(None)
    monkeypatch.setattr(audio_input, "microphone_blocked_by_windows", lambda: True)
    assert not mic.start()
    assert "Prywatność" in (mic.availability_reason() or "")
    _fake_portaudio(monkeypatch, refuses=lambda _o: True)
    assert not mic.start()
    assert "inny program" in (mic.availability_reason() or "")


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_old_wake_word_switch_starts_real_listening_after_restart(rig: Rig) -> None:
    rig.store.set_setting("voice.wake_word_enabled", "true")
    rig.engine.resume_wake_monitor()
    assert rig.engine.get_status()["standby"]["listening"] is True
    rig.engine.update_settings(standby_autostart=False)
    assert rig.engine.get_status()["settings"]["standby_autostart"] is False
    rig.engine.set_standby(False)
    assert not rig.mic.active  # the "Hey Jarvis" model alone never keeps the microphone open


def test_microphone_missing_at_start_is_picked_up_later(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(controller, "MICROPHONE_RETRY_SECONDS", 0.02)
    mic: Any = rig.mic
    mic.stalled, mic.rescan = False, lambda: None
    mic.device_available = False
    start = mic.start
    mic.start = lambda: mic.device_available and start()
    rig.store.set_setting("voice.standby_autostart", "true")
    rig.engine.resume_wake_monitor()
    status = rig.engine.get_status()
    assert status["last_error"] and not status["standby"]["listening"]
    mic.device_available = True
    assert rig.wait(lambda s: s["standby"]["listening"])
    mic.stalled = True  # unplugged: the stream is closed and opened again
    original = mic.release
    mic.release = lambda: (original(), setattr(mic, "stalled", False))
    rig.wait(lambda _s: not mic.stalled and mic.active)
    rig.engine.shutdown()
    assert not mic.active


def test_english_interface_listens_in_english(rig: Rig) -> None:
    rig.engine.language = lambda: "en"
    rig.engine.set_standby(True)
    rig.stt.heard = "Hey Either"
    rig.say()
    rig.wait(lambda s: s["session_active"])
    assert rig.stt.prompts == [WAKE_PROMPTS["en"]]


def test_level_meter_opens_the_microphone_only_while_watched(rig: Rig) -> None:
    watcher = rig.engine.watch_input_level()
    assert rig.mic.active and rig.engine.input_level(watcher) is not None
    rig.engine._ignore_audio_until = 0.0
    rig.mic.consumer(_tone(16000, 300, 0.08))
    reading = rig.engine.input_level(watcher)
    assert reading is not None and reading["level"] > 0.5
    rig.engine.emergency_stop()
    assert rig.engine.input_level(watcher) is None and not rig.mic.active
    abandoned = rig.engine.watch_input_level()
    rig.engine._level_watchers[abandoned] = time.monotonic() - 10
    rig.mic.consumer(b"\0\0" * 1280)
    assert not rig.mic.active


def test_three_second_test_tells_silence_from_quiet_and_from_other_words(rig: Rig) -> None:
    def run(feed: Any) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        thread = threading.Thread(target=lambda: results.append(rig.engine.test_standby(0.3)))
        thread.start()
        rig.wait(lambda s: s["standby"]["testing"] and rig.mic.active)
        feed()
        thread.join(3)
        return results[0]

    assert "żadnego sygnału" in run(lambda: rig.quiet(10))["message"]
    faint = (np.sin(np.arange(12800) * 0.3) * 60).astype("<i2").tobytes()
    assert "za cicho" in run(lambda: rig.mic.consumer(faint))["message"]
    rig.stt.heard = "Dzień dobry"
    other = run(rig.say)
    assert other["heard"] == "Dzień dobry" and not other["matched"] and other["level"] > 0.5


def test_unknown_microphone_is_refused(rig: Rig) -> None:
    with pytest.raises(ValueError, match="nie jest teraz podłączony"):
        rig.engine.update_settings(input_device="Nie ma takiego")
    rig.mic.device_available = False  # type: ignore[misc]
    with pytest.raises(VoiceStateError):
        rig.engine.test_standby(0.1)
