"""The user's own XTTS-v2 server behind mocked HTTP: loopback only, one request at a time, fallback, stop."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.voice import xtts_local
from aether.voice.controller import VoiceEngine
from aether.voice.models import TTSResult
from aether.voice.segmenter import pcm16_to_wav
from aether.voice.tts_router import TTSRouter
from aether.voice.xtts_local import XttsLocalTTS, local_url, split_text
from test_tts_engines import LocalVoice, tone

pytest.importorskip("av")

VOICE = XttsLocalTTS.voice_id
WAV = pcm16_to_wav(tone(), 24000)
HEALTH = {
    "status": "ok", "device": "cuda", "model_loaded": True, "cached_voices": [],
    "available_voices": ["custom_ref.wav", "../zly.wav", "druga.wav", 7],
}  # fmt: skip


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.requests: list[httpx.Request] = []
        self.health: dict[str, Any] = dict(HEALTH)
        self.answer: Any = lambda _request: httpx.Response(200, content=WAV)
        self.store = SQLiteStore(tmp_path / "t.db")
        self.store.initialize()
        self.local = LocalVoice()
        self.xtts = XttsLocalTTS(self.store, transport=httpx.MockTransport(self._handle))
        self.router = TTSRouter(base=self.local, xtts=self.xtts)
        self.told: list[str] = []
        self.router.on_fallback = self.told.append

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json=self.health) if request.url.path == "/health" else self.answer(request)

    def texts(self) -> list[str]:
        return [json.loads(r.content)["text"] for r in self.requests if r.url.path == "/synthesize"]

    def speak(self, text: str) -> TTSResult:
        return self.router.synthesize(text, voice_id=VOICE, speech_rate=1.0, volume=1.0)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_speaks_the_wav_of_the_server(rig: Rig) -> None:
    rig.xtts.configure(language="en", voice="druga.wav")
    result = rig.speak("Dzień dobry.")
    assert (result.engine, result.sample_rate) == ("xtts_local", 24000)
    assert 0.4 < len(result.audio_bytes or b"") / 48000 < 0.65
    assert [str(r.url) for r in rig.requests] == [f"http://127.0.0.1:8770/{p}" for p in ("health", "synthesize")]
    assert json.loads(rig.requests[-1].content) == {"text": "Dzień dobry.", "language": "en", "voice": "druga.wav"}
    assert not rig.local.spoken and not rig.told


@pytest.mark.parametrize("url", ["http://127.0.0.1:8770", "http://localhost:8770/", " HTTP://LOCALHOST "])
def test_loopback_addresses_are_accepted(url: str) -> None:
    assert local_url(url) == "http://127.0.0.1:8770"


@pytest.mark.parametrize(
    "url",
    [
        "", "http://example.com:8770", "http://192.168.1.5:8770", "http://0.0.0.0:8770", "http://127.0.0.2:8770",
        "https://127.0.0.1:8770", "file:///c:/x.wav", "http://127.0.0.1.evil.com", "http://localhost.evil.com",
        "http://127.0.0.1@evil.com", "http://user:x@127.0.0.1:8770", "http://evil.com#127.0.0.1",
        "http://127.0.0.1:8770/../x", "http://127.0.0.1:8770?u=http://evil.com", "http://127.0.0.1:0",
        "http://127.0.0.1:65536", "http://127.0.0.1:8770\r\nHost: evil.com", "http://2130706433:8770", "http://[::1]:8770",
        "http://127.0.0.1:８７７０",
    ],
)  # fmt: skip
def test_other_addresses_are_refused(rig: Rig, url: str) -> None:
    with pytest.raises(ValueError, match="ten komputer"):
        rig.xtts.configure(url=url)
    # Even a changed database cannot send the text elsewhere.
    rig.store.set_setting(xtts_local.SETTING_URL, url)
    rig.speak("Tekst.")
    assert {r.url.host for r in rig.requests} == {"127.0.0.1"}


def test_redirect_is_not_followed(rig: Rig) -> None:
    rig.answer = lambda _request: httpx.Response(307, headers={"location": "http://evil.com/"})
    assert rig.speak("Tekst.").engine == "windows-sapi"
    assert len(rig.texts()) == 1
    assert {r.url.host for r in rig.requests} == {"127.0.0.1"}


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (httpx.ConnectError, "wyłączony"), (httpx.ReadTimeout, "nie odpowiedział na czas"),
        (httpx.RemoteProtocolError, "przerwał"), (404, "nie ma próbki"), (500, "HTTP 500"), ("text", "nie zwrócił dźwięku"),
    ],
)  # fmt: skip
def test_failure_is_read_by_the_local_voice_and_not_repeated_for_every_sentence(rig: Rig, failure: Any, reason: str) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if isinstance(failure, type):
            raise failure("x", request=request)
        return httpx.Response(200, text="to nie dźwięk") if failure == "text" else httpx.Response(failure)

    rig.answer = answer
    assert rig.speak("Pierwsze.").engine == "windows-sapi"
    assert rig.speak("Drugie.").engine == "windows-sapi"
    assert rig.local.spoken == ["Pierwsze.", "Drugie."]
    assert len(rig.texts()) == 1
    assert len(rig.told) == 1 and reason in rig.told[0]


def test_a_loading_model_gets_no_second_request(rig: Rig) -> None:
    def late(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("x", request=request)

    rig.answer = late
    rig.health["model_loaded"] = False
    rig.speak("Pierwsze.")
    rig.router.retry_now("xtts_local")
    assert rig.speak("Drugie.").engine == "windows-sapi"
    assert rig.texts() == ["Pierwsze."]
    rig.answer = lambda _request: httpx.Response(200, content=WAV)
    rig.health["model_loaded"] = True
    rig.router.retry_now("xtts_local")
    assert rig.speak("Trzecie.").engine == "xtts_local"


def test_only_a_loading_model_gets_the_long_timeout(rig: Rig) -> None:
    timeouts: list[tuple[float, float]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        timeouts.append((request.extensions["timeout"]["connect"], request.extensions["timeout"]["read"]))
        return httpx.Response(200, content=WAV)

    rig.answer = answer
    rig.health["model_loaded"] = False
    assert rig.speak("Pierwsze.").engine == "xtts_local"
    assert rig.speak("Drugie.").engine == "xtts_local"
    assert timeouts == [(1.0, 60.0), (1.0, 30.0)]
    # Later sentences do not ask for the state again.
    assert [r.url.path for r in rig.requests] == ["/health", "/synthesize", "/synthesize"]


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadTimeout])
def test_a_server_that_is_off_or_hangs_never_gets_the_text(rig: Rig, failure: Any) -> None:
    def dead(request: httpx.Request) -> httpx.Response:
        rig.requests.append(request)
        raise failure("x", request=request)

    rig.xtts._client = httpx.Client(transport=httpx.MockTransport(dead))
    assert rig.speak("Pierwsze.").engine == "windows-sapi"
    assert [r.url.path for r in rig.requests] == ["/health"]
    assert "wyłączony" in rig.told[0]


def test_long_text_is_split_without_losing_words(rig: Rig) -> None:
    text = " ".join(f"To jest zdanie numer {i}, które ma kilka słów." for i in range(40)) + " " + "x" * 700
    parts = split_text(text)
    assert max(map(len, parts)) <= xtts_local.CHUNK_CHARS
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")
    assert parts[0].endswith("słów.")
    assert max(map(len, split_text(text, limit=5000))) <= 600
    assert split_text(" … ") == []
    result = rig.speak(text)
    assert rig.texts() == parts
    assert len(result.audio_bytes or b"") > len(parts) * 0.4 * 48000


def test_sentences_wait_for_their_turn_and_share_one_failure(rig: Rig) -> None:
    release, running, most = threading.Event(), [0], [0]
    fail = [False]

    def slow(request: httpx.Request) -> httpx.Response:
        running[0] += 1
        most[0] = max(most[0], running[0])
        release.wait(5)
        running[0] -= 1
        if fail[0]:
            raise httpx.ReadTimeout("x", request=request)
        return httpx.Response(200, content=WAV)

    rig.answer = slow
    for fail[0], sent, engine in ((False, 3, "xtts_local"), (True, 1, "windows-sapi")):
        release.clear()
        rig.requests.clear()
        results: list[TTSResult] = []
        threads = [threading.Thread(target=lambda i=i: results.append(rig.speak(f"Zdanie {i}."))) for i in range(3)]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 3
        while len(rig.xtts._turns) < 3 and time.monotonic() < deadline:
            time.sleep(0.005)
        release.set()
        for thread in threads:
            thread.join(5)
        assert [r.engine for r in results] == [engine] * 3
        assert len(rig.texts()) == sent
    assert most[0] == 1


def test_stop_is_immediate_and_drops_the_waiting_sentences(rig: Rig) -> None:
    release = threading.Event()

    def slow(_request: httpx.Request) -> httpx.Response:
        release.wait(5)
        return httpx.Response(200, content=WAV)

    class Speaker:
        device_available = True
        device_name = "Test"
        last_error = None
        play = staticmethod(lambda *_args, **_options: pytest.fail("nothing may be played after stop"))
        interrupt = stop = release = availability_reason = staticmethod(lambda: None)

    rig.answer = slow
    engine = VoiceEngine(rig.store, tts_engine=rig.router, audio_output=Speaker())  # type: ignore[arg-type]
    done = threading.Event()
    text = " ".join(f"To jest całkiem długie zdanie testowe numer {i}." for i in range(20))
    threading.Thread(target=lambda: (engine.speak(text, voice_id=VOICE), done.set())).start()
    deadline = time.monotonic() + 3
    while len(rig.xtts._turns) < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    engine.interrupt()
    assert done.wait(1)
    release.set()
    while rig.xtts._turns and time.monotonic() < deadline:
        time.sleep(0.005)
    assert not rig.xtts._turns
    assert len(rig.texts()) == 1
    assert not rig.local.spoken and not rig.told
    assert engine.get_status()["last_error"] is None


def test_api_reports_the_server_and_refuses_foreign_addresses(tmp_path: Path) -> None:
    token = "aether_xtts_test_token_0123456789"
    online = [False]

    def handle(request: httpx.Request) -> httpx.Response:
        if not online[0]:
            raise httpx.ConnectError("x", request=request)
        return httpx.Response(200, json=HEALTH)

    app = create_app(
        load_settings(data_dir=tmp_path / "data", session_token=token), tts_transport=httpx.MockTransport(handle)
    )
    headers, path = {"Authorization": f"Bearer {token}"}, "/api/v1/voice/tts/xtts"
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get(path).status_code == client.post(path, json={}).status_code == 401
        off = client.get(path, headers=headers)
        assert off.status_code == 200
        assert off.json() == {
            "url": "http://127.0.0.1:8770", "language": "pl", "voice": "custom_ref.wav", "voices": ["custom_ref.wav"],
            "online": False, "device": None, "model_loaded": False,
        }  # fmt: skip
        online[0] = True
        saved = client.post(path, json={"url": "http://localhost:9000", "voice": "druga.wav"}, headers=headers).json()
        assert (saved["url"], saved["voice"], saved["device"]) == ("http://127.0.0.1:9000", "druga.wav", "cuda")
        assert saved["online"] and saved["model_loaded"] and saved["voices"] == ["custom_ref.wav", "druga.wav"]
        for bad in ({"url": "http://example.com"}, {"voice": "../../x.wav"}, {"language": "de"}):
            assert client.post(path, json=bad, headers=headers).status_code == 422
        chosen = client.post("/api/v1/voice/settings", json={"default_voice_id": VOICE}, headers=headers)
        assert chosen.json()["settings"]["default_voice_id"] == VOICE
        voice = next(v for v in chosen.json()["voices"] if v["id"] == VOICE)
        assert voice["online"] is False


def _until(done: Any) -> None:
    deadline = time.monotonic() + 3
    while not done() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert done()


def test_warm_up_loads_the_model_once_and_the_first_sentence_waits_for_it(rig: Rig) -> None:
    release = threading.Event()

    def slow(_request: httpx.Request) -> httpx.Response:
        release.wait(5)
        return httpx.Response(200, content=WAV)

    rig.answer = slow
    rig.health["model_loaded"] = False
    assert rig.xtts.warm_up()
    _until(lambda: len(rig.texts()) == 1)
    assert not rig.xtts.warm_up()
    results: list[TTSResult] = []
    speaking = threading.Thread(target=lambda: results.append(rig.speak("Prawdziwe zdanie.")))
    speaking.start()
    _until(lambda: len(rig.xtts._turns) == 2)
    release.set()
    speaking.join(5)
    assert results[0].engine == "xtts_local"
    assert rig.texts() == ["Dzień dobry.", "Prawdziwe zdanie."]
    assert not rig.xtts.warm_up()  # already loaded


def test_a_failed_warm_up_is_not_repeated_at_every_check(rig: Rig) -> None:
    rig.answer = lambda _request: httpx.Response(500, json={"detail": "RuntimeError: x"})
    rig.health["model_loaded"] = False
    assert rig.xtts.warm_up()
    _until(lambda: len(rig.texts()) == 1 and not rig.xtts._turns)
    assert not rig.xtts.warm_up()


def test_a_server_busy_with_our_sentence_is_not_reported_as_off(rig: Rig) -> None:
    rig.speak("Zdanie.")
    rig.xtts.status()

    def late(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("x", request=request)

    rig.xtts._client = httpx.Client(transport=httpx.MockTransport(late))
    with rig.xtts._my_turn():
        busy = rig.xtts.status()
    assert (busy["online"], busy["model_loaded"], busy["device"]) == (True, True, "cuda")
    assert rig.xtts.status()["online"] is False


def test_reason_of_a_server_error_is_logged_and_lack_of_memory_is_named(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    logged: list[str] = []
    monkeypatch.setattr(xtts_local._logger, "warning", lambda text, *args: logged.append(text % args))
    rig.answer = lambda _request: httpx.Response(500, json={"detail": "OutOfMemoryError: CUDA out of memory."})
    assert rig.speak("Zdanie.").engine == "windows-sapi"
    assert "brakuje pamięci karty" in rig.told[0]
    assert "HTTP 500" in logged[0] and "OutOfMemoryError" in logged[0] and "Zdanie" not in logged[0]


@pytest.mark.parametrize(("voice", "expected"), [(VOICE, ["Dzień dobry."]), ("pl-PL-aether-calm", [])])
def test_only_the_chosen_clone_is_warmed_up_by_a_status_check(tmp_path: Path, voice: str, expected: list[str]) -> None:
    token, texts = "aether_xtts_test_token_0123456789", []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json=HEALTH | {"model_loaded": False})
        texts.append(json.loads(request.content)["text"])
        return httpx.Response(200, content=WAV)

    app = create_app(
        load_settings(data_dir=tmp_path / "data", session_token=token), tts_transport=httpx.MockTransport(handle)
    )
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.post("/api/v1/voice/settings", json={"default_voice_id": voice}, headers=headers)
        assert client.get("/api/v1/voice/tts/xtts", headers=headers).json()["online"]
        if expected:
            _until(lambda: bool(texts))
        time.sleep(0.05)
    assert texts == expected


def test_quiet_windows_speech_is_raised_without_clipping() -> None:
    np = pytest.importorskip("numpy")
    from aether.voice.tts import level_speech

    wave = np.sin(np.arange(22050) / 8)
    quiet = (wave * 1500).astype("<i2").tobytes()
    raised = np.frombuffer(level_speech(quiet), "<i2")
    assert 4300 < raised.max() <= 4500  # at most three times
    loud = (wave * 30000).astype("<i2").tobytes()
    assert level_speech(loud) == loud
    spiky = wave * 1500
    spiky[100] = 20000
    assert np.abs(np.frombuffer(level_speech(spiky.astype("<i2").tobytes()), "<i2").astype(int)).max() <= 29500
    assert level_speech(b"") == b"" and level_speech(bytes(200)) == bytes(200)
