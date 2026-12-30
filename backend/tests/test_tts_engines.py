"""Gemini TTS, ElevenLabs and Piper behind mocked HTTP: keys, fallback, privacy labels, interruption."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import struct
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.voice.cloud_tts import CloudTTSError, ElevenLabsTTS, GeminiTTS, change_tempo
from aether.voice.controller import VoiceEngine
from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile
from aether.voice.piper_tts_engine import PiperTTS
from aether.voice.segmenter import pcm16_to_wav
from aether.voice.tts_router import TTSRouter

pytest.importorskip("av")

KEYS = {"gemini_api_key": "AIzaTestGeminiKey0123456789abcdef", "elevenlabs_api_key": "sk_testelevenlabs0123456789abcdef"}
VOICE = "elevenlabs:AbCdEfGh12345678"
MODELS = {
    "models": [
        {"name": "models/gemini-x-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-x-tts-preview", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-y-flash-tts", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-live-tts", "supportedGenerationMethods": ["bidiGenerateContent"]},
    ]
}


def tone(seconds: float = 0.5, rate: int = 24000) -> bytes:
    count = int(seconds * rate)
    return struct.pack(f"<{count}h", *(int(9000 * math.sin(i * 0.12)) for i in range(count)))


def mp3() -> bytes:
    import io

    import av
    import numpy as np

    out = io.BytesIO()
    with av.open(out, "w", format="mp3") as container:
        stream = container.add_stream("mp3", rate=44100, layout="mono")
        frame = av.AudioFrame.from_ndarray(np.frombuffer(tone(0.5, 44100), "<i2").reshape(1, -1), "s16", "mono")
        frame.sample_rate = 44100
        for item in (frame, None):
            for packet in stream.encode(item):
                container.mux(packet)
    return out.getvalue()


def gemini_audio(data: bytes, mime: str) -> dict[str, Any]:
    part = {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}}
    return {"candidates": [{"content": {"parts": [part]}}]}


class LocalVoice:
    name = "windows-sapi"

    def __init__(self) -> None:
        self.spoken: list[str] = []

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name=self.name, available=True)

    def list_voices(self) -> list[VoiceProfile]:
        return [VoiceProfile(id="pl-PL-aether-calm", name="Paulina", language="pl-PL", engine=self.name)]

    def synthesize(self, text: str, *, voice_id: str, speech_rate: float, volume: float) -> TTSResult:
        self.spoken.append(text)
        return TTSResult(
            text=text, voice_id=voice_id, speech_rate=speech_rate, volume=volume, engine=self.name,
            synthesized=True, fallback_to_browser_tts=False, sample_rate=22050, audio_bytes=b"\1\0" * 100,
        )  # fmt: skip


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.requests: list[httpx.Request] = []
        self.answer: Any = lambda _request: httpx.Response(200, json=MODELS)
        self.keys = dict(KEYS)
        self.store = SQLiteStore(tmp_path / "t.db")
        self.store.initialize()
        self.local = LocalVoice()
        transport = httpx.MockTransport(self._handle)
        self.router = TTSRouter(
            base=self.local,
            gemini=GeminiTTS(self.store, self.keys.get, transport=transport),
            elevenlabs=ElevenLabsTTS(self.store, self.keys.get, transport=transport),
            piper=PiperTTS(tmp_path / "piper", transport=transport),
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answer(request)

    def speak(self, text: str, voice: str, rate: float = 1.0) -> TTSResult:
        return self.router.synthesize(text, voice_id=voice, speech_rate=rate, volume=1.0)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_gemini_models_come_from_the_api_with_stable_ones_first(rig: Rig) -> None:
    assert not rig.router.gemini.configured()
    assert rig.router.gemini.discover_models() == ["gemini-y-flash-tts", "gemini-x-tts-preview"]
    assert rig.router.gemini.model() == "gemini-y-flash-tts"
    assert KEYS["gemini_api_key"] not in str(rig.requests[0].url)
    assert rig.requests[0].headers["x-goog-api-key"] == KEYS["gemini_api_key"]


@pytest.mark.parametrize(
    ("data", "mime"),
    [(pcm16_to_wav(tone(), 24000), "audio/wav"), (tone(), "audio/L16;codec=pcm;rate=24000"), (mp3(), "audio/mpeg")],
)
def test_gemini_speaks_in_every_audio_format(rig: Rig, data: bytes, mime: str) -> None:
    rig.router.gemini.set_model("gemini-y-flash-tts")
    rig.answer = lambda _request: httpx.Response(200, json=gemini_audio(data, mime))
    result = rig.speak("Hasło: tajne123. Cześć!", "gemini:Kore")
    assert result.engine == "gemini"
    assert 0.4 < len(result.audio_bytes or b"") / 2 / (result.sample_rate or 1) < 0.65
    body = json.loads(rig.requests[0].content)
    assert "tajne123" not in str(body)
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"
    assert not rig.local.spoken


def test_elevenlabs_streams_and_lists_the_voices_of_the_account(rig: Rig) -> None:
    rig.answer = lambda _request: httpx.Response(
        200, json={"voices": [{"voice_id": "AbCdEfGh12345678", "name": "Ola"}, {"voice_id": "../x", "name": "Zły"}]}
    )
    assert rig.router.elevenlabs.discover_voices() == [{"id": "AbCdEfGh12345678", "name": "Ola"}]
    assert any(v.id == VOICE and v.name.startswith("Ola") and v.online for v in rig.router.list_voices())
    sound = mp3()
    rig.answer = lambda _request: httpx.Response(200, content=iter([sound[:500], sound[500:]]))
    assert rig.speak("Dzień dobry", VOICE).engine == "elevenlabs"
    request = rig.requests[-1]
    assert request.url.path == "/v1/text-to-speech/AbCdEfGh12345678/stream"
    assert request.headers["xi-api-key"] == KEYS["elevenlabs_api_key"]
    with pytest.raises(ValueError):
        rig.router.elevenlabs.set_voice_id("../../user")


@pytest.mark.parametrize("failure", [401, 429, 500, "network", "silent"])
def test_failure_reads_the_same_sentence_locally_without_leaking_the_key(
    rig: Rig, failure: int | str, caplog: pytest.LogCaptureFixture
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if failure == "network":
            raise httpx.ConnectError(f"cannot connect with {KEYS['gemini_api_key']}", request=request)
        if failure == "silent":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Nie."}]}}]})
        return httpx.Response(int(failure), json={"error": KEYS["gemini_api_key"]})

    rig.answer = answer
    rig.router.gemini.set_model("gemini-y-flash-tts")
    logging.getLogger("aether").propagate = True
    told: list[str] = []
    rig.router.on_fallback = told.append
    with caplog.at_level(logging.DEBUG):
        assert rig.speak("Pierwsze zdanie.", "gemini:Kore").engine == "windows-sapi"
        rig.speak("Drugie zdanie.", "gemini:Kore")
    assert rig.local.spoken == ["Pierwsze zdanie.", "Drugie zdanie."]
    # An outage is not retried for every sentence.
    assert len(rig.requests) == (2 if failure == "silent" else 1)
    assert "Gemini TTS" in caplog.text
    assert told and all("Gemini TTS" in text and KEYS["gemini_api_key"] not in text for text in told)
    assert KEYS["gemini_api_key"] not in caplog.text
    assert KEYS["gemini_api_key"] not in str(rig.router.engines())


@pytest.mark.parametrize("body", [{"detail": {"code": "invalid_api_key"}}, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}])
def test_rejected_key_is_named_even_when_the_service_answers_400(rig: Rig, body: dict[str, object]) -> None:
    rig.answer = lambda _request: httpx.Response(400, json=body)
    with pytest.raises(CloudTTSError, match="klucz API odrzucony"):
        rig.router.elevenlabs.discover_voices()
    rig.answer = lambda _request: httpx.Response(400, json={"detail": "inny błąd"})
    with pytest.raises(CloudTTSError, match="HTTP 400"):
        rig.router.elevenlabs.discover_voices()


def test_missing_key_never_touches_the_network(rig: Rig) -> None:
    rig.router.gemini.set_model("gemini-y-flash-tts")
    rig.keys.clear()
    assert rig.speak("Tekst", "gemini:Kore").engine == "windows-sapi"
    assert rig.speak("Tekst", VOICE).engine == "windows-sapi"
    assert rig.requests == []


def test_tempo_changes_length(rig: Rig) -> None:
    sound = tone(1.0)
    assert change_tempo(sound, 1.0) == sound
    assert len(change_tempo(sound, 2.0)) == pytest.approx(len(sound) / 2, rel=0.15)
    assert len(change_tempo(sound, 0.5)) == pytest.approx(len(sound) * 2, rel=0.15)


def test_engines_are_labelled_offline_or_cloud(rig: Rig) -> None:
    privacy = {engine.id: engine.privacy for engine in rig.router.engines()}
    assert privacy == {"sapi": "offline", "piper": "offline", "edge": "cloud", "gemini": "cloud", "elevenlabs": "cloud"}


def _install_fake_piper(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    paces: list[float] = []

    class PiperVoice:
        config = types.SimpleNamespace(length_scale=1.0)

        @classmethod
        def load(cls, path: str) -> PiperVoice:
            assert Path(path).is_file()
            return cls()

        def synthesize(self, _text: str, config: Any) -> list[Any]:
            paces.append(config.length_scale)
            return [types.SimpleNamespace(audio_int16_bytes=b"\1\0" * 50, sample_rate=22050)] * 2

    fake = types.ModuleType("piper_tts")
    fake.PiperVoice = PiperVoice  # type: ignore[attr-defined]
    fake.SynthesisConfig = lambda length_scale: types.SimpleNamespace(length_scale=length_scale)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "piper_tts", fake)
    monkeypatch.setattr(PiperTTS, "package_installed", staticmethod(lambda: True))
    return paces


def _voice_files(model: bytes, checksum: str) -> Any:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".json"):
            return httpx.Response(200, json={"audio": {}})
        if request.method == "HEAD":
            return httpx.Response(302, headers={"x-linked-etag": f'"{checksum}"'})
        return httpx.Response(200, content=model)

    return answer


def test_piper_voice_is_verified_and_then_becomes_the_offline_fallback(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    paces = _install_fake_piper(monkeypatch)
    piper, name = rig.router.piper, "pl_PL-gosia-medium"
    assert piper.voices() == []
    assert rig.requests == []  # nothing is downloaded on its own
    model = b"x" * (2 * 1024 * 1024)
    rig.answer = _voice_files(model, "0" * 64)
    with pytest.raises(RuntimeError, match="uszkodzony"):
        piper.download(name)
    assert not piper.installed(name)
    rig.answer = _voice_files(model, hashlib.sha256(model).hexdigest())
    piper.start_download(name)
    deadline = time.monotonic() + 3
    while not piper.installed(name) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert [voice.id for voice in piper.voices()] == [f"piper:{name}"]
    assert not list(piper._dir.glob("*.part"))

    sent = len(rig.requests)
    result = rig.speak("Tekst", f"piper:{name}", rate=2.0)
    assert (result.engine, result.sample_rate, len(result.audio_bytes or b"")) == ("piper", 22050, 200)
    assert paces == [0.5]
    rig.keys.clear()
    assert rig.speak("Tekst", "gemini:Kore").engine == "piper"
    assert len(rig.requests) == sent
    with pytest.raises(ValueError):
        piper.start_download("../../evil")


def test_stop_does_not_wait_for_a_slow_cloud_voice(rig: Rig) -> None:
    release = threading.Event()

    def slow(_request: httpx.Request) -> httpx.Response:
        release.wait(5)
        return httpx.Response(500)

    class Speaker:
        device_available = True
        device_name = "Test"
        last_error = None
        play = staticmethod(lambda *_args, **_options: pytest.fail("nothing may be played after stop"))
        interrupt = stop = release = availability_reason = staticmethod(lambda: None)

    rig.answer = slow
    rig.router.gemini.set_model("gemini-y-flash-tts")
    engine = VoiceEngine(rig.store, tts_engine=rig.router, audio_output=Speaker())  # type: ignore[arg-type]
    done = threading.Event()
    threading.Thread(target=lambda: (engine.speak("Długi tekst.", voice_id="gemini:Kore"), done.set())).start()
    while not rig.requests:
        time.sleep(0.005)
    started = time.monotonic()
    engine.interrupt()
    assert done.wait(1)
    assert time.monotonic() - started < 0.2
    release.set()


def test_api_stores_the_key_only_in_the_secret_store(tmp_path: Path) -> None:
    token = "aether_tts_test_token_0123456789"
    transport = httpx.MockTransport(lambda _request: httpx.Response(200, json=MODELS))
    app = create_app(load_settings(data_dir=tmp_path / "data", session_token=token), tts_transport=transport)
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get("/api/v1/voice/tts").status_code == 401
        assert client.post("/api/v1/voice/tts/gemini/models", headers=headers).status_code == 502
        app.state.secret_store.set_secret("gemini_api_key", KEYS["gemini_api_key"])
        found = client.post("/api/v1/voice/tts/gemini/models", headers=headers).json()
        assert found["gemini"]["models"] == ["gemini-y-flash-tts", "gemini-x-tts-preview"]
        saved = client.post(
            "/api/v1/voice/tts/config",
            json={"elevenlabs_api_key": KEYS["elevenlabs_api_key"], "elevenlabs_voice_id": "AbCdEfGh12345678"},
            headers=headers,
        )
        assert saved.json()["elevenlabs"] == {"key_configured": True, "voice_id": "AbCdEfGh12345678", "voice_count": 1}
        assert KEYS["elevenlabs_api_key"] not in saved.text
        chosen = client.post("/api/v1/voice/settings", json={"default_voice_id": VOICE}, headers=headers)
        assert chosen.json()["settings"]["default_voice_id"] == VOICE
        assert client.post(
            "/api/v1/voice/tts/piper/download", json={"voice": "../x"}, headers=headers
        ).status_code == 422  # fmt: skip
        assert app.state.ai_engine.redact_for_cloud(KEYS["elevenlabs_api_key"]) == "[REDACTED]"
    assert KEYS["elevenlabs_api_key"].encode() not in app.state.store.db_path.read_bytes()
