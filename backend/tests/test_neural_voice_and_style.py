"""Neural voices with offline fallback, sentence-by-sentence speech, and the reply style prompt."""

from __future__ import annotations

import io
import json
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable

import pytest
from fastapi.testclient import TestClient

from aether.ai.prompts.system import RESPONSE_STYLES, build_chat_system_prompt
from aether.ai.providers.base import AIProviderError, ChatMessage, ProviderCapabilities, StreamChunk
from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.voice.controller import VoiceEngine
from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile
from aether.voice.neural_tts import NeuralTTSEngine, decode_mp3_to_pcm16, speech_rate_to_edge
from aether.voice.speech_text import CODE_BLOCK_NOTICE, SentenceSplitter, sanitize_text_for_tts

TOKEN = "test-token-neural-voice-123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _wait(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    limit = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < limit, "timeout"
        time.sleep(0.005)


class LocalVoice:
    """Stands in for the offline Windows voice and records what it was asked to say."""

    name = "windows-sapi"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name=self.name, available=True, reason="Głos lokalny.")

    def list_voices(self) -> list[VoiceProfile]:
        return [
            VoiceProfile(id=vid, name=vid, language="pl-PL", engine=self.name)
            for vid in ("pl-PL-aether-neutral", "pl-PL-aether-calm")
        ]

    def synthesize(self, text: str, *, voice_id: str, speech_rate: float, volume: float) -> TTSResult:
        self.calls.append((voice_id, text))
        return TTSResult(
            text=text, voice_id=voice_id, speech_rate=speech_rate, volume=volume, engine=self.name,
            synthesized=True, fallback_to_browser_tts=False, sample_rate=22050, audio_bytes=text.encode(),
        )


class Speaker:
    """Records played sentences; with ``block`` each one lasts until it is interrupted."""

    device_available = True
    released = True
    playing = False

    def __init__(self, *, block: bool = False) -> None:
        self.block = block
        self.played: list[str] = []

    def availability_reason(self) -> None:
        return None

    def set_volume(self, volume: float) -> None: ...

    def play(self, audio: bytes, *, sample_rate: int, volume: float, cancel_event: threading.Event) -> bool:
        self.played.append(audio.decode())
        return not (self.block and cancel_event.wait(3))

    def interrupt(self) -> bool:
        return True

    def stop(self) -> None: ...

    def release(self) -> None: ...


def _voice(tmp_path: Path, speaker: Speaker) -> tuple[VoiceEngine, LocalVoice]:
    store = SQLiteStore(tmp_path / "voice.db")
    store.initialize()
    local = LocalVoice()
    return VoiceEngine(store, tts_engine=local, audio_output=speaker), local


def test_sanitizer_removes_markdown_code_and_links() -> None:
    text = (
        "# Nagłówek\n**Kliknij** *teraz* `Start` 😀\n* punkt\n1. krok\n"
        "Zobacz [dokumentację](https://a.pl/x_(1)?y=2).\n```py\nprint({'a': 1})\n```\n| A | B |\n|---|---|"
    )
    spoken = sanitize_text_for_tts(text)
    assert spoken.startswith("Nagłówek\nKliknij teraz Start\npunkt\n1. krok\nZobacz dokumentację")
    assert CODE_BLOCK_NOTICE in spoken
    assert not any(token in spoken for token in ("*", "`", "#", "print", "https", "|", "😀", "---"))
    assert sanitize_text_for_tts("2*3 oraz 2 * 3") == "2*3 oraz 2 * 3"


def test_sentences_are_released_early_but_code_abbreviations_and_numbers_stay_whole() -> None:
    splitter = SentenceSplitter()
    reply = (
        "Otwórz ustawienia, np. Bluetooth. Wersja 3.13 działa! Oto kod:\n"
        "```py\nx = 1. \ny = 2\n```\n1. Zapisz plik. Koniec"
    )
    released: list[str] = []
    first_after = None
    for index, char in enumerate(reply):
        released += splitter.push(char)
        if released and first_after is None:
            first_after = index
    assert first_after == reply.index("Wersja") - 1, "the first sentence must not wait for the rest"
    released += splitter.flush()
    assert released == [
        "Otwórz ustawienia, np. Bluetooth.", "Wersja 3.13 działa!", "Oto kod:",
        CODE_BLOCK_NOTICE, "1. Zapisz plik.", "Koniec",
    ]
    long_text = "słowo " * 200
    assert all(len(part) <= 350 for part in SentenceSplitter().push(long_text + "\n"))


def test_network_failure_uses_matching_windows_voice_and_pauses_retries(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    attempts: list[str] = []

    async def offline(self: Any, text: str, voice_id: str, rate: str) -> bytes:
        attempts.append(text)
        raise ConnectionError

    monkeypatch.setattr(NeuralTTSEngine, "installed", staticmethod(lambda: True))
    monkeypatch.setattr(NeuralTTSEngine, "_fetch_mp3", offline)
    local = LocalVoice()
    engine = NeuralTTSEngine(local)
    for voice in ("pl-PL-MarekNeural", "pl-PL-ZofiaNeural"):
        result = engine.synthesize("Tajna treść.", voice_id=voice, speech_rate=1.0, volume=1.0)
        assert result.synthesized and result.engine == "windows-sapi"
    assert [voice for voice, _ in local.calls] == ["pl-PL-aether-calm", "pl-PL-aether-neutral"]
    assert len(attempts) == 1, "an outage must not delay every sentence"
    assert "Edge TTS niedostępny (ConnectionError)" in caplog.text and "Tajna treść" not in caplog.text
    assert "offline" in (engine.capability().reason or "")


def test_one_slow_sentence_does_not_switch_off_the_neural_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[str] = []

    async def slow(self: Any, text: str, voice_id: str, rate: str) -> bytes:
        attempts.append(text)
        raise TimeoutError

    monkeypatch.setattr(NeuralTTSEngine, "installed", staticmethod(lambda: True))
    monkeypatch.setattr(NeuralTTSEngine, "_fetch_mp3", slow)
    engine = NeuralTTSEngine(LocalVoice())
    for text in ("Raz.", "Dwa.", "Trzy."):
        assert engine.synthesize(text, voice_id="pl-PL-MarekNeural", speech_rate=1.0, volume=1.0).synthesized
    assert attempts == ["Raz.", "Dwa."]


def test_neural_voice_masks_secrets_and_offline_voice_never_uses_the_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[str, str, str]] = []

    async def fetch(self: Any, text: str, voice_id: str, rate: str) -> bytes:
        sent.append((text, voice_id, rate))
        return b"mp3"

    monkeypatch.setattr(NeuralTTSEngine, "installed", staticmethod(lambda: True))
    monkeypatch.setattr(NeuralTTSEngine, "_fetch_mp3", fetch)
    monkeypatch.setattr("aether.voice.neural_tts.decode_mp3_to_pcm16", lambda mp3: b"\x01\x00")
    engine = NeuralTTSEngine(LocalVoice())
    engine.synthesize("Lokalnie.", voice_id="pl-PL-aether-calm", speech_rate=1.0, volume=1.0)
    assert sent == []
    result = engine.synthesize(
        "Token ghp_abcdefghijklmnopqrstuvwxyz0123456789", voice_id="pl-PL-MarekNeural", speech_rate=1.2, volume=1.0
    )
    assert result.engine == "edge-tts" and result.sample_rate == 24000
    assert sent == [("Token ukryte", "pl-PL-MarekNeural", "+20%")]
    assert speech_rate_to_edge(0.8) == "-20%" and speech_rate_to_edge(1.0) == "+0%"


def test_mp3_is_decoded_in_memory_and_silence_is_trimmed() -> None:
    av = pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    tone = (np.sin(np.arange(24000) * 0.1) * 12000).astype("<i2")
    samples = np.concatenate([np.zeros(24000, "<i2"), tone, np.zeros(24000, "<i2")])
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="mp3") as container:
        stream = container.add_stream("libmp3lame", rate=24000, layout="mono")
        frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = 24000
        resampler = av.AudioResampler(format=stream.format, layout="mono", rate=24000, frame_size=stream.frame_size)
        for part in [*resampler.resample(frame), *resampler.resample(None)]:
            container.mux(stream.encode(part))
        container.mux(stream.encode(None))
    seconds = len(decode_mp3_to_pcm16(buffer.getvalue())) / 2 / 24000
    assert 1.0 <= seconds <= 1.5


def test_default_voice_is_marek_and_local_voices_are_labelled_offline(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "v.db")
    store.initialize()
    status = VoiceEngine(store).get_status()
    assert status["settings"]["default_voice_id"] == "pl-PL-MarekNeural"
    names = {v["id"]: (v["name"], v["online"]) for v in status["voices"]}
    assert names["pl-PL-MarekNeural"] == ("Marek (Neural — naturalny, męski)", True)
    assert names["pl-PL-ZofiaNeural"] == ("Zofia (Neural — naturalny, kobiecy)", True)
    assert names["pl-PL-aether-calm"][0].endswith("(Offline — Windows SAPI5)")
    assert names["pl-PL-aether-calm"][1] is False


def test_reply_is_spoken_in_order_while_it_is_still_being_generated(tmp_path: Path) -> None:
    speaker = Speaker()
    engine, _ = _voice(tmp_path, speaker)
    reply = engine.open_reply()
    assert reply is not None
    assert engine.get_status()["speaking"] is False, "nothing to say yet"
    reply.feed("Pierwsze zdanie gotowe. Drugie jesz")
    _wait(lambda: speaker.played == ["Pierwsze zdanie gotowe."])
    assert engine.get_status()["speaking"] is True
    reply.feed("cze trwa.")
    reply.finish()
    _wait(lambda: engine.get_status()["speaking"] is False)
    assert speaker.played == ["Pierwsze zdanie gotowe.", "Drugie jeszcze trwa."]


def test_sentences_are_prepared_in_parallel_but_played_in_order(tmp_path: Path) -> None:
    speaker = Speaker()
    engine, local = _voice(tmp_path, speaker)
    second_ready = threading.Event()
    original = local.synthesize

    def synthesize(text: str, **options: Any) -> TTSResult:
        if text.startswith("Pierwsze"):
            assert second_ready.wait(2), "the next sentence must not wait for this one"
        else:
            second_ready.set()
        return original(text, **options)

    local.synthesize = synthesize  # type: ignore[method-assign]
    engine.speak("Pierwsze zdanie gotowe. Drugie zdanie gotowe. Trzecie zdanie gotowe.", wait=True)
    assert speaker.played == ["Pierwsze zdanie gotowe.", "Drugie zdanie gotowe.", "Trzecie zdanie gotowe."]


@pytest.mark.parametrize("stop", ["interrupt", "emergency_stop"])
def test_interrupt_drops_queue_and_text_generated_later(tmp_path: Path, stop: str) -> None:
    speaker = Speaker(block=True)
    engine, _ = _voice(tmp_path, speaker)
    reply = engine.open_reply()
    assert reply is not None
    reply.feed("Pierwsze zdanie gotowe. Drugie zdanie czeka. ")
    _wait(lambda: len(speaker.played) == 1)
    getattr(engine, stop)()
    reply.feed("Trzecie zdanie po przerwaniu. ")
    reply.finish()
    time.sleep(0.2)
    assert speaker.played == ["Pierwsze zdanie gotowe."]
    assert engine.get_status()["speaking"] is False


class StreamingProvider:
    """Minimal Gemini stand-in that streams fixed chunks."""

    name = "gemini"

    def __init__(self, chunks: list[str], *, fail: bool = False) -> None:
        self.chunks, self.fail = chunks, fail
        self.systems: list[str] = []

    def has_api_key(self) -> bool:
        return True

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, local=False, requires_network=True)

    async def stream(self, messages: list[ChatMessage], **_: Any) -> AsyncIterator[StreamChunk]:
        self.systems.append(messages[0].content)
        for chunk in self.chunks:
            yield StreamChunk(delta=chunk, done=False, model="gemini-test")
        if self.fail:
            raise AIProviderError("Przerwane.")

    async def close(self) -> None: ...


def _client(tmp_path: Path, provider: StreamingProvider, speaker: Speaker) -> TestClient:
    app = create_app(
        load_settings(data_dir=tmp_path / "data", session_token=TOKEN),
        voice_engine=_voice(tmp_path, speaker)[0],
        ai_provider=provider,  # type: ignore[arg-type]
    )
    return TestClient(app, base_url="http://127.0.0.1:8765")


def _done(body: str) -> dict[str, Any]:
    return json.loads(body.split("event: done\ndata: ")[1].split("\n")[0])


def test_chat_stream_speaks_only_on_request_and_stops_after_failure(tmp_path: Path) -> None:
    speaker = Speaker()
    provider = StreamingProvider(["To jest odpowiedź. ", "A to jej koniec."])
    with _client(tmp_path, provider, speaker) as client:
        url = "/api/v1/ai/chat/stream"
        silent = client.post(url, json={"message": "Cześć"}, headers=AUTH)
        assert _done(silent.text)["speech_handled"] is False and speaker.played == []

        spoken = client.post(url, json={"message": "Cześć", "speak": True}, headers=AUTH)
        assert _done(spoken.text)["speech_handled"] is True
        _wait(lambda: speaker.played == ["To jest odpowiedź.", "A to jej koniec."])

        provider.fail, speaker.block = True, True
        failed = client.post(url, json={"message": "Cześć", "speak": True}, headers=AUTH)
        assert "event: error" in failed.text
        _wait(lambda: client.get("/api/v1/voice/status", headers=AUTH).json()["speaking"] is False)


def test_reply_style_is_saved_by_backend_and_never_weakens_safety_rules(tmp_path: Path) -> None:
    provider = StreamingProvider(["Ok."])
    with _client(tmp_path, provider, Speaker()) as client:
        ask = lambda: client.post("/api/v1/ai/chat/stream", json={"message": "Cześć"}, headers=AUTH)  # noqa: E731
        ask()
        assert "1–3 krótkich zdaniach" in provider.systems[-1]
        updated = client.post("/api/v1/ai/config", json={"response_style": "detailed"}, headers=AUTH)
        assert updated.json()["response_style"] == "detailed"
        ask()
        assert "wyczerpująco" in provider.systems[-1] and "1–3" not in provider.systems[-1]
        assert client.post("/api/v1/ai/config", json={"response_style": "x"}, headers=AUTH).status_code == 422
    for style in RESPONSE_STYLES:
        prompt = build_chat_system_prompt(style, memory_context="PAMIĘĆ")
        assert "Permission Manager" in prompt and "nigdy nie próbuj omijać wymaganych zgód" in prompt
        assert "PAMIĘĆ" in prompt and "po polsku" in prompt
