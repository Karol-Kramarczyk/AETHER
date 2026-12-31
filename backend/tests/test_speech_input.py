"""Speech recognition path: clean 16 kHz audio, whole utterances, the right language, no invented text, barge-in."""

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
from test_standby import Rig

from aether.api.server import create_app
from aether.config.settings import Settings
from aether.core.language import LanguageService
from aether.database.sqlite_store import SQLiteStore
from aether.voice.audio_input import LocalAudioInput
from aether.voice.barge_in import BargeInGate
from aether.voice.models import STTResult
from aether.voice.resample import StreamResampler, is_clipped
from aether.voice.segmenter import UtteranceSegmenter, pcm16_to_wav
from aether.voice.stt import FasterWhisperSTTEngine, STTUnavailableError, polish_or_english
from aether.voice.stt_text import PROMPTS, is_hallucination, same_words
from aether.voice.whisper_model import WhisperModelFiles

TOKEN = "speech-input-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BLOCK = 1280


def _pcm(samples: Any) -> bytes:
    return np.clip(np.rint(samples), -32768, 32767).astype("<i2").tobytes()


def _tone(rate: int, hz: float, seconds: float, level: float = 12000) -> Any:
    return level * np.sin(2 * np.pi * hz * np.arange(int(rate * seconds)) / rate)


def _convert(samples: Any, rate: int) -> Any:
    convert, raw = StreamResampler(rate), _pcm(samples)
    step = round(rate * 0.08) * 2
    return np.frombuffer(b"".join(convert.process(raw[i : i + step]) for i in range(0, len(raw), step)), "<i2").astype(float)


# -- resampling --------------------------------------------------------------------------------


@pytest.mark.parametrize("rate", [48000, 44100])
@pytest.mark.parametrize("hz", [8600, 9500, 12000, 15000, 20000])
def test_sounds_above_8k_do_not_fold_into_speech(rate: int, hz: float) -> None:
    """Dropping two samples of three would turn 12 kHz into a loud 4 kHz whistle."""
    out = _convert(_tone(rate, hz, 0.5), rate)[1600:-400]
    assert np.abs(out).max() < 12000 * 0.01  # at least 40 dB down


@pytest.mark.parametrize("rate", [48000, 44100])
@pytest.mark.parametrize("hz", [200, 1000, 3000, 6500])
def test_speech_band_keeps_its_level(rate: int, hz: float) -> None:
    out = _convert(_tone(rate, hz, 0.5), rate)[1600:-400]
    assert abs(out.std() * 2**0.5 - 12000) < 150


def test_offset_is_removed_and_a_full_scale_signal_is_not_cut_flat() -> None:
    out = _convert(_tone(48000, 300, 1.0, 5000) + 6000, 48000)
    assert abs(out[8000:].mean()) < 60
    square = np.sign(np.sin(2 * np.pi * 200 * np.arange(24000) / 48000)) * 32767  # the filter overshoots on this
    loud = _convert(square, 48000)
    at_the_end = np.abs(loud) >= 32700
    assert at_the_end.any() and not (at_the_end[1:] & at_the_end[:-1]).any()  # single peaks, never a flat top


def test_overdriven_microphone_is_noticed(monkeypatch: pytest.MonkeyPatch) -> None:
    assert is_clipped(_pcm(_tone(48000, 200, 0.08, 60000))) and not is_clipped(_pcm(_tone(48000, 200, 0.08, 20000)))
    mic = LocalAudioInput()
    mic._active = True
    assert not mic.clipping
    mic._clipped_at = time.monotonic()
    assert mic.clipping


# -- cutting the stream into utterances --------------------------------------------------------


def _block(level: float) -> bytes:
    return _pcm(_tone(16000, 300, 0.08, level))


def _feed(segmenter: UtteranceSegmenter, *blocks: bytes) -> list[bytes]:
    return [found for found in map(segmenter.feed, blocks) if found]


def test_sound_from_before_the_threshold_is_kept() -> None:
    quiet = [_pcm(np.full(BLOCK, number)) for number in range(1, 11)]  # each block can be recognized later
    found = _feed(UtteranceSegmenter(), *quiet, *[_block(9000)] * 5, *[b"\0\0" * BLOCK] * 12)
    samples = np.frombuffer(found[0], "<i2")
    before = [int(samples[at]) for at in range(0, BLOCK * 5, BLOCK)]
    assert before == [6, 7, 8, 9, 10]  # 400 ms: between 350 and 450


def test_a_pause_inside_a_sentence_does_not_end_it_but_a_longer_one_does() -> None:
    speech, silence = _block(9000), b"\0\0" * BLOCK
    assert len(_feed(UtteranceSegmenter(), *[speech] * 6, *[silence] * 8, *[speech] * 6, *[silence] * 10)) == 1  # 640 ms
    assert len(_feed(UtteranceSegmenter(), *[speech] * 6, *[silence] * 12, *[speech] * 6, *[silence] * 12)) == 2  # 960 ms


def test_clicks_and_typing_are_ignored() -> None:
    click, silence = _block(9000), b"\0\0" * BLOCK
    assert not _feed(UtteranceSegmenter(), click, *[silence] * 12)
    assert not _feed(UtteranceSegmenter(), *[click, silence, silence] * 10, *[silence] * 12)


def test_quiet_word_ending_belongs_to_the_utterance() -> None:
    ending = _block(400)  # below the level that starts speech, above the one that keeps it going
    found = _feed(UtteranceSegmenter(min_level=0.010), *[_block(9000)] * 5, *[ending] * 12, *[b"\0\0" * BLOCK] * 12)
    assert len(found) == 1 and len(found[0]) >= 17 * BLOCK * 2


# -- language ----------------------------------------------------------------------------------


class Whisper:
    """Stands in for faster-whisper; the answers are (text, no_speech_prob, avg_logprob)."""

    def __init__(self, answers: dict[str, list[tuple[str, float, float]]], detected: dict[str, float] | None = None) -> None:
        self.answers, self.detected, self.calls = answers, detected or {}, []

    def detect_language(self, _audio: Any) -> tuple[str, float, list[tuple[str, float]]]:
        best = max(self.detected, key=lambda key: self.detected[key])
        return best, self.detected[best], list(self.detected.items())

    def transcribe(self, _audio: Any, **options: Any) -> tuple[Any, Any]:
        self.calls.append(options)
        segments = [
            SimpleNamespace(text=text, no_speech_prob=silence, avg_logprob=certainty)
            for text, silence, certainty in self.answers.get(options["language"], [])
        ]
        return iter(segments), SimpleNamespace(language=options["language"], language_probability=1.0)


def _engine(model: Whisper, tmp_path: Path) -> FasterWhisperSTTEngine:
    (tmp_path / "a.bin").write_bytes(b"x")
    files = WhisperModelFiles(tmp_path, copies=(), files={"a.bin": (1, "")})
    return FasterWhisperSTTEngine(files, factory=lambda _folder: model)


WAV = pcm16_to_wav(_block(9000))


@pytest.mark.parametrize("language", ["pl", "en"])
def test_the_language_is_always_given_to_whisper(tmp_path: Path, language: str) -> None:
    model = Whisper({language: [("Otwórz Spotify", 0.01, -0.2)]})
    result = _engine(model, tmp_path).transcribe(WAV, language=language)
    options = model.calls[0]
    assert (options["language"], options["beam_size"], options["vad_filter"]) == (language, 5, True)
    assert options["initial_prompt"] == PROMPTS[language] and "Wikipedia" in PROMPTS[language]
    assert result.transcript == "Otwórz Spotify" and result.language == language


def test_auto_recognizes_only_polish_and_english(tmp_path: Path) -> None:
    english = Whisper({"en": [("Open Wikipedia", 0.01, -0.2)]}, {"en": 0.95, "pl": 0.02})
    assert _engine(english, tmp_path).transcribe(WAV, language="auto").language == "en"
    # Polish that sounds like Ukrainian to Whisper is still written down as Polish, with the Polish hint.
    slavic = Whisper({"pl": [("Otwórz", 0.01, -0.2)]}, {"uk": 0.5, "pl": 0.4, "en": 0.05})
    result = _engine(slavic, tmp_path).transcribe(WAV, language="auto")
    assert (result.transcript, result.language) == ("Otwórz", "pl")
    assert [call["initial_prompt"] for call in slavic.calls] == [PROMPTS["pl"]]
    assert polish_or_english({"pl": 0.4, "en": 0.45}, "pl") == "pl"  # a near tie never jumps to English
    assert polish_or_english({"pl": 0.1, "en": 0.8}, "pl") == "en"


def _language(tmp_path: Path, *, system: str, polish: bool, installer: str | None = None) -> LanguageService:
    store = SQLiteStore(tmp_path / "language.db")
    store.initialize()
    return LanguageService(store, installer=lambda: installer, system=lambda: system, polish=lambda: polish)  # type: ignore[arg-type]


def test_polish_computer_with_english_windows_does_not_force_english_speech(tmp_path: Path) -> None:
    language = _language(tmp_path, system="en", polish=True)
    assert language.current() == "en" and language.speech() == "auto" and language.expects_polish()
    language.choose("en")
    assert language.speech() == "en"  # chosen by the user, so it is no longer a guess
    language.choose("pl")
    assert language.speech() == "pl"
    (tmp_path / "b").mkdir()
    assert _language(tmp_path / "b", system="en", polish=False).speech() == "en"


class LanguageSTT:
    name = "fake"

    def __init__(self) -> None:
        self.languages: list[str] = []
        self.preferred: list[str | None] = []

    def capability(self) -> Any:
        return SimpleNamespace(available=True, reason=None, model_dump=lambda: {})

    def transcribe(self, _audio: bytes, *, language: str, preferred: str | None = None, **_options: Any) -> STTResult:
        self.languages.append(language)
        self.preferred.append(preferred)
        return STTResult(transcript="tekst", engine="fake", language="pl" if language == "auto" else language)


def test_language_choice_is_saved_and_used(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.engine._stt_engine = stt = LanguageSTT()  # type: ignore[assignment]
    rig.engine.language = lambda: "en"
    for choice, expected in (("app", "en"), ("pl", "pl"), ("en", "en"), ("auto", "auto")):
        rig.store.set_setting("voice.stt_language", choice)
        rig.engine._hear(WAV)
        assert stt.languages[-1] == expected
    assert stt.preferred[-1] == "en" and stt.preferred[0] is None
    rig.store.set_setting("voice.stt_language", "klingon")
    assert rig.engine._load_settings().stt_language == "app"


# -- invented sentences ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["Dziękuję za obejrzenie.", "Napisy stworzone przez społeczność Amara.org", "Dziękuję za uwagę!", "Thank you for watching!",
     "Thanks for watching.", "Subtitles by the Amara.org community", "...", "?", " – ", "", "Discord, Spotify, VS Code, Chrome",
     "Tak tak tak tak tak tak"],
)  # fmt: skip
def test_known_junk_is_dropped(text: str) -> None:
    assert is_hallucination(text, 0.1, -0.3)


@pytest.mark.parametrize(
    ("text", "silence", "certainty", "dropped"),
    [("Dobrze, to na razie", 0.8, -0.9, True), ("Otwórz notatnik", 0.02, -0.25, False), ("Otwórz notatnik", 0.65, -0.2, False),
     ("asdf qwer", 0.1, -1.6, True), ("Thank you.", 0.5, -0.4, True), ("Thank you.", 0.01, -0.1, False), ("Tak", 0.05, -0.3, False),
     ("Open Discord", 0.01, -0.2, False), ("Dziękuję, wyłącz muzykę", 0.05, -0.3, False)],
)  # fmt: skip
def test_silence_and_uncertainty_decide(text: str, silence: float, certainty: float, dropped: bool) -> None:
    assert is_hallucination(text, silence, certainty) is dropped


def test_only_the_invented_segment_is_removed(tmp_path: Path) -> None:
    model = Whisper({"pl": [("Otwórz Spotify.", 0.01, -0.2), ("Dziękuję za obejrzenie.", 0.4, -0.5)]})
    assert _engine(model, tmp_path).transcribe(WAV, language="pl").transcript == "Otwórz Spotify."


# -- speaking over a reply ---------------------------------------------------------------------


def test_gate_ignores_the_echo_and_opens_for_a_louder_voice() -> None:
    gate, echo, voice = BargeInGate(), _block(2500), _block(9000)
    assert all(gate.feed(echo, 0.6) is None for _ in range(40))
    assert [gate.feed(voice, 0.6) for _ in range(2)] == [None, None]
    opened = gate.feed(voice, 0.6)
    assert opened is not None and opened[-3:] == [voice] * 3 and len(opened) > 3  # with the sound from just before


def test_gate_ignores_a_knock_and_works_with_headphones() -> None:
    gate = BargeInGate()
    for _ in range(10):
        assert gate.feed(b"\0\0" * BLOCK, 0.6) is None
    assert gate.feed(_block(9000), 0.6) is None and gate.feed(b"\0\0" * BLOCK, 0.6) is None  # one knock
    assert any(gate.feed(_block(4000), 0.6) for _ in range(4))


class Speaker:
    """Plays until it is interrupted."""

    device_available, device_name, playing, released = True, "Test", False, True

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self.meter = SimpleNamespace(read=lambda: 0.5)

    def availability_reason(self) -> None:
        return None

    def set_volume(self, _volume: float) -> None: ...

    def play(self, _audio: bytes, *, cancel_event: threading.Event | None = None, **_options: Any) -> bool:
        while cancel_event is not None and not cancel_event.is_set() and not self.stopped.wait(0.005):
            pass
        return not (cancel_event and cancel_event.is_set())

    def interrupt(self) -> bool:
        return True

    def stop(self) -> None: ...

    release = stop


@pytest.fixture
def talking(tmp_path: Path) -> Rig:
    from test_voice_engine import MockTTSEngine

    rig = Rig(tmp_path)
    rig.engine._audio_output = Speaker()  # type: ignore[assignment]
    rig.engine._tts_engine = MockTTSEngine()  # type: ignore[assignment]
    rig.engine.start_session()
    rig.engine.speak("Procesor jedenaście procent, pamięć pięćdziesiąt cztery procent.", wait=False)
    rig.wait(lambda s: s["speaking"])
    return rig


def _over(rig: Rig, level: float, blocks: int) -> None:
    for _ in range(blocks):
        rig.mic.consumer(_block(level))


def test_own_voice_from_the_speakers_is_not_a_command(talking: Rig) -> None:
    _over(talking, 2500, 40)
    status = talking.engine.get_status()
    assert status["speaking"] and status["transcript_seq"] == 0 and not talking.stt.prompts
    talking.engine._audio_output.stopped.set()  # type: ignore[attr-defined]
    talking.wait(lambda s: not s["speaking"])
    _over(talking, 9000, 3)  # the room is still ringing
    assert not talking.engine._segmenter.in_speech


def test_speaking_up_stops_the_reply_and_becomes_the_next_command(talking: Rig) -> None:
    talking.stt.heard = "Otwórz notatnik"
    _over(talking, 1500, 8)
    _over(talking, 12000, 3)
    status = talking.engine.get_status()
    assert not status["speaking"] and status["state"] == "listening" and status["session_active"]
    _over(talking, 12000, 3)
    talking.quiet(14)
    status = talking.wait(lambda s: s["transcript_seq"] == 1)
    assert status["last_transcript"] == "Otwórz notatnik" and status["last_error"] is None


def test_echo_that_slipped_through_is_recognized_by_its_words(talking: Rig) -> None:
    talking.stt.heard = "jedenaście procent, pamięć pięćdziesiąt cztery"
    _over(talking, 1500, 8)
    _over(talking, 12000, 6)
    talking.quiet(14)
    assert talking.stt.prompts and talking.engine.get_status()["transcript_seq"] == 0
    assert same_words("Pamięć pięćdziesiąt cztery procent", "Pamięć: pięćdziesiąt cztery procent.")
    assert not same_words("Otwórz notatnik i kalkulator", "Pamięć pięćdziesiąt cztery procent")


# -- the model file ----------------------------------------------------------------------------


def _files(tmp_path: Path, served: bytes, expected: bytes) -> WhisperModelFiles:
    return WhisperModelFiles(
        tmp_path / "whisper", copies=(), transport=httpx.MockTransport(lambda _request: httpx.Response(200, content=served)),
        files={"model.bin": (len(expected), hashlib.sha256(expected).hexdigest())},
    )  # fmt: skip


def test_missing_model_is_explained_and_downloaded_on_request(tmp_path: Path) -> None:
    files = _files(tmp_path, b"model", b"model")
    engine = FasterWhisperSTTEngine(files, factory=lambda _folder: Whisper({"pl": [("Tak", 0.0, -0.1)]}))
    assert not engine.capability().available and "Pobierz" in (engine.capability().reason or "")
    with pytest.raises(STTUnavailableError, match="nie jest jeszcze pobrany"):
        engine.transcribe(WAV)
    ready = threading.Event()
    files.on_ready = ready.set
    files.start_download()
    assert ready.wait(5) and files.status()["ready"] and engine.capability().available
    assert engine.details()["model"] == "small" and engine.transcribe(WAV).transcript == "Tak"


def test_damaged_download_is_refused(tmp_path: Path) -> None:
    files = _files(tmp_path, b"wrong", b"model")
    files._download = {"percent": 0, "error": None}
    files._download_quietly()
    status = files.status()
    assert not status["ready"] and "uszkodzony" in status["error"] and not list((tmp_path / "whisper").iterdir())


def test_status_and_settings_over_the_api(tmp_path: Path) -> None:
    settings = Settings(
        host="127.0.0.1", port=8765, session_token=TOKEN, db_path=tmp_path / "data" / "aether.db",
        allowed_origins=("http://127.0.0.1:1420",), data_dir=tmp_path / "data", project_root=tmp_path,
    )  # fmt: skip
    with TestClient(create_app(settings=settings), base_url="http://127.0.0.1:8765") as client:
        stt = client.get("/api/v1/voice/status", headers=AUTH).json()["stt"]
        assert (stt["engine"], stt["model"], stt["compute_type"], stt["ready"], stt["language"]) == (
            "faster-whisper", "small", "int8", False, "pl",
        )  # fmt: skip
        saved = client.post("/api/v1/voice/settings", json={"stt_language": "auto"}, headers=AUTH).json()
        assert saved["settings"]["stt_language"] == "auto" and saved["stt"]["language"] == "auto"
        assert saved["settings"]["fast_wake_stt"] is True and saved["stt"]["fast_wake_stt"] is True
        toggled = client.post("/api/v1/voice/settings", json={"fast_wake_stt": False}, headers=AUTH).json()
        assert toggled["settings"]["fast_wake_stt"] is False and toggled["stt"]["fast_wake_stt"] is False
        assert client.post("/api/v1/voice/settings", json={"stt_language": "de"}, headers=AUTH).status_code == 422


def test_two_stage_stt_routes_wake_to_lightweight_model_and_commands_to_small(tmp_path: Path) -> None:
    files = _files(tmp_path, b"model", b"model")
    files.download()
    command_model = Whisper({"pl": [("Otwórz notatnik", 0.0, -0.1)]})
    wake_model = Whisper({"pl": [("Hej Aether", 0.0, -0.1)]})
    engine = FasterWhisperSTTEngine(
        files,
        factory=lambda _folder: command_model,
        wake_factory=lambda _folder: wake_model,
    )

    assert engine.details()["wake_model"] == "tiny"
    assert engine.details()["wake_beam_size"] == 1
    assert engine.details()["wake_ready"] is True

    # Wake phrase with fast_wake=True uses the lightweight wake model with beam_size=1.
    wake_res = engine.transcribe(WAV, language="pl", wake_prompt="Hej Aether", fast_wake=True)
    assert wake_res.transcript == "Hej Aether"
    assert len(wake_model.calls) == 1 and wake_model.calls[0]["beam_size"] == 1
    assert len(command_model.calls) == 0

    # Active command always uses the multilingual small model with beam_size=5.
    cmd_res = engine.transcribe(WAV, language="pl")
    assert cmd_res.transcript == "Otwórz notatnik"
    assert len(command_model.calls) == 1 and command_model.calls[0]["beam_size"] == 5

    # When fast_wake=False, wake_prompt uses the primary small model directly.
    single_res = engine.transcribe(WAV, language="pl", wake_prompt="Hej Aether", fast_wake=False)
    assert single_res.transcript == "Otwórz notatnik"
    assert len(command_model.calls) == 2 and command_model.calls[1]["beam_size"] == 5

