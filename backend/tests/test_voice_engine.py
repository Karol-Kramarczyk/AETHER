"""Stage 8 tests: Voice Engine (push-to-talk, Conversation Mode, interrupt, STT/TTS mocks, shutdown cleanup, fallback)."""

from __future__ import annotations

import base64
import threading
from pathlib import Path

from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.voice.controller import VoiceEngine
from aether.voice.models import STTResult, TTSResult, VoiceEngineCapability, VoiceProfile

TEST_TOKEN = "aether_stage8_voice_test_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


class MockAudioInput:
    """Deterministic mock AudioInputAdapter tracking open/stop/release lifecycle."""

    def __init__(self, *, available: bool = True) -> None:
        self._available = available
        self._active = False
        self._released = True
        self.start_calls = 0
        self.stop_calls = 0
        self.release_calls = 0

    @property
    def active(self) -> bool:
        return self._active

    @property
    def released(self) -> bool:
        return self._released

    @property
    def device_available(self) -> bool:
        return self._available

    def availability_reason(self) -> str | None:
        return None if self._available else "Brak mikrofonu (mock)."

    def start(self) -> bool:
        self.start_calls += 1
        if not self._available:
            self._active = False
            self._released = True
            return False
        self._active = True
        self._released = False
        return True

    def stop(self) -> None:
        self.stop_calls += 1
        self._active = False

    def release(self) -> None:
        self.release_calls += 1
        self._active = False
        self._released = True


class MockSTTEngine:
    """Deterministic mock STTEngine verifying raw audio bytes transcription."""

    def __init__(self, transcript: str = "sprawdź informacje o systemie") -> None:
        self._transcript = transcript
        self.received_bytes: list[bytes] = []

    @property
    def name(self) -> str:
        return "mock-faster-whisper"

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name=self.name, available=True, reason="Mock STT ready")

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/wav",
        language: str = "pl",
    ) -> STTResult:
        self.received_bytes.append(audio_bytes)
        return STTResult(
            transcript=self._transcript,
            engine=self.name,
            confidence=0.96,
            language=language,
        )


class MockTTSEngine:
    """Deterministic mock TTSEngine returning synthetic PCM audio bytes."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, float, float]] = []

    @property
    def name(self) -> str:
        return "mock-piper"

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name=self.name, available=True, reason="Mock TTS ready")

    def list_voices(self) -> list[VoiceProfile]:
        return [
            VoiceProfile(
                id="pl-PL-aether-neutral",
                name="AETHER Polski (Neutralny)",
                language="pl-PL",
                engine=self.name,
                available=True,
            ),
            VoiceProfile(
                id="pl-PL-aether-calm",
                name="AETHER Polski (Spokojny)",
                language="pl-PL",
                engine=self.name,
                available=True,
            ),
            VoiceProfile(
                id="en-US-aether-neutral",
                name="AETHER English (Neutral)",
                language="en-US",
                engine=self.name,
                available=True,
            ),
        ]

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        speech_rate: float,
        volume: float,
    ) -> TTSResult:
        self.calls.append((text, voice_id, speech_rate, volume))
        return TTSResult(
            text=text,
            voice_id=voice_id,
            speech_rate=speech_rate,
            volume=volume,
            engine=self.name,
            synthesized=True,
            fallback_to_browser_tts=False,
            sample_rate=22050,
            audio_bytes=b"\x00\x01" * 64,
        )


class MockAudioOutput:
    """Deterministic mock AudioOutputAdapter supporting blocking playback & immediate interrupt."""

    def __init__(self, *, block_until_cancel: bool = False) -> None:
        self._block_until_cancel = block_until_cancel
        self._playing = False
        self._released = True
        self.volume = 0.85
        self.play_calls = 0
        self.interrupt_calls = 0
        self.stop_calls = 0
        self.release_calls = 0
        self.started_playing_event = threading.Event()

    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def released(self) -> bool:
        return self._released

    @property
    def device_available(self) -> bool:
        return True

    def availability_reason(self) -> str | None:
        return None

    def set_volume(self, volume: float) -> None:
        self.volume = volume

    def play(
        self,
        audio_bytes: bytes,
        *,
        sample_rate: int = 22050,
        volume: float = 0.85,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        self.play_calls += 1
        self.volume = volume
        self._playing = True
        self._released = False
        self.started_playing_event.set()
        try:
            if self._block_until_cancel and cancel_event is not None:
                cancel_event.wait(timeout=5.0)
                return not cancel_event.is_set()
            if cancel_event is not None and cancel_event.is_set():
                return False
            return True
        finally:
            self._playing = False

    def interrupt(self) -> bool:
        self.interrupt_calls += 1
        was = self._playing
        self._playing = False
        return was

    def stop(self) -> None:
        self.stop_calls += 1
        self._playing = False

    def release(self) -> None:
        self.release_calls += 1
        self._playing = False
        self._released = True


def _make_app_client(
    tmp_path: Path,
    *,
    voice_engine: VoiceEngine | None = None,
) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        voice_engine=voice_engine,
    )
    return TestClient(app, base_url=BASE_URL)


def test_voice_default_state_auth_and_push_to_talk_conversation_flow(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data" / "aether.db")
    store.initialize()
    audio_in = MockAudioInput(available=True)
    stt = MockSTTEngine(transcript="pokaż informacje o systemie")
    tts = MockTTSEngine()
    audio_out = MockAudioOutput()
    engine = VoiceEngine(
        store,
        audio_input=audio_in,
        stt_engine=stt,
        tts_engine=tts,
        audio_output=audio_out,
    )

    with _make_app_client(tmp_path, voice_engine=engine) as client:
        # Auth enforced on all voice endpoints.
        assert client.get("/api/v1/voice/status").status_code == 401
        assert client.post("/api/v1/voice/session/start").status_code == 401
        assert client.post("/api/v1/voice/settings", json={"speech_rate": 1.2}).status_code == 401

        # 1. Default state: microphone strictly OFF, session inactive, wake word OFF!
        st0 = client.get("/api/v1/voice/status", headers=AUTH_HEADERS).json()
        assert st0["state"] == "idle"
        assert st0["session_active"] is False
        assert st0["microphone_active"] is False
        assert st0["speaking"] is False
        assert st0["wake_word_enabled"] is False
        assert audio_in.start_calls == 0
        assert audio_in.active is False

        # 2. Push-to-talk start -> listening, opens microphone ONLY now.
        st1 = client.post("/api/v1/voice/session/start", headers=AUTH_HEADERS)
        assert st1.status_code == 200
        d1 = st1.json()
        assert d1["state"] == "listening"
        assert d1["session_active"] is True
        assert d1["session_id"] is not None
        assert d1["microphone_active"] is True
        assert audio_in.start_calls == 1
        assert audio_in.active is True

        # Top-level /api/v1/status reflects orb_state="listening".
        app_status = client.get("/api/v1/status", headers=AUTH_HEADERS).json()
        assert app_status["orb_state"] == "listening"

        # 3. Process audio utterance through mocked STT -> stays listening in Conversation Mode.
        raw_audio = b"RIFF....WAVEfmt mock-pcm-data"
        utt_resp = client.post(
            "/api/v1/voice/utterance",
            json={
                "audio_base64": base64.b64encode(raw_audio).decode("ascii"),
                "mime_type": "audio/wav",
            },
            headers=AUTH_HEADERS,
        )
        assert utt_resp.status_code == 200
        utt = utt_resp.json()
        assert utt["transcript"] == "pokaż informacje o systemie"
        assert utt["engine"] == "mock-faster-whisper"
        assert utt["confidence"] == 0.96
        assert utt["status"]["state"] == "listening"
        assert utt["status"]["last_transcript"] == "pokaż informacje o systemie"
        assert stt.received_bytes == [raw_audio]

        # 4. Speak via mocked TTS + AudioOutput -> Conversation Mode returns automatically to listening!
        speak_resp = client.post(
            "/api/v1/voice/speak",
            json={"text": "System działa poprawnie."},
            headers=AUTH_HEADERS,
        )
        assert speak_resp.status_code == 200
        sp = speak_resp.json()
        assert sp["spoken"] is True
        assert sp["interrupted"] is False
        assert sp["fallback_to_browser_tts"] is False
        assert sp["status"]["state"] == "listening"
        assert sp["status"]["session_active"] is True
        assert sp["status"]["speaking"] is False
        assert sp["status"]["last_spoken_text"] == "System działa poprawnie."
        assert audio_out.play_calls == 1
        assert len(tts.calls) == 1

        # 5. Stop session -> releases BOTH AudioInput & AudioOutput and turns mic OFF.
        st_stop = client.post("/api/v1/voice/session/stop", headers=AUTH_HEADERS)
        assert st_stop.status_code == 200
        ds = st_stop.json()
        assert ds["state"] == "idle"
        assert ds["session_active"] is False
        assert ds["microphone_active"] is False
        assert audio_in.active is False
        assert audio_in.released is True
        assert audio_in.release_calls >= 1
        assert audio_out.released is True
        assert audio_out.release_calls >= 1


def test_voice_interrupt_stops_playback_and_keeps_conversation_mode_listening(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data" / "aether.db")
    store.initialize()
    audio_in = MockAudioInput(available=True)
    tts = MockTTSEngine()
    audio_out = MockAudioOutput(block_until_cancel=True)
    engine = VoiceEngine(
        store,
        audio_input=audio_in,
        stt_engine=MockSTTEngine(),
        tts_engine=tts,
        audio_output=audio_out,
    )

    with _make_app_client(tmp_path, voice_engine=engine) as client:
        assert client.post("/api/v1/voice/session/start", headers=AUTH_HEADERS).status_code == 200

        speak_result_holder: dict[str, dict] = {}

        def _run_speak() -> None:
            speak_result_holder["res"] = engine.speak("Długa wypowiedź asystenta AETHER.")

        worker = threading.Thread(target=_run_speak)
        worker.start()
        assert audio_out.started_playing_event.wait(timeout=3.0)

        # While playing, status reports speaking=True.
        mid = client.get("/api/v1/voice/status", headers=AUTH_HEADERS).json()
        assert mid["state"] == "speaking"
        assert mid["speaking"] is True

        # Interrupt via API -> stops playback immediately and returns to listening (Conversation Mode)!
        int_resp = client.post("/api/v1/voice/interrupt", headers=AUTH_HEADERS)
        assert int_resp.status_code == 200
        assert int_resp.json()["state"] == "listening"
        assert int_resp.json()["speaking"] is False

        worker.join(timeout=3.0)
        assert not worker.is_alive()
        assert speak_result_holder["res"]["interrupted"] is True
        assert speak_result_holder["res"]["spoken"] is False
        assert audio_out.interrupt_calls >= 1

    # Exiting TestClient runs lifespan shutdown() -> guarantees mic & audio resources are released!
    assert audio_in.active is False
    assert audio_in.released is True
    assert audio_out.released is True
    assert engine.get_status()["session_active"] is False
    assert engine.get_status()["microphone_active"] is False


def test_voice_headless_fallback_diagnostics_settings_validation_and_persistence(tmp_path: Path) -> None:
    # Default VoiceEngine on headless Linux VM: zero crashes, honest hardware reporting.
    with _make_app_client(tmp_path) as client:
        st = client.get("/api/v1/voice/status", headers=AUTH_HEADERS).json()
        assert st["state"] == "idle"
        assert st["session_active"] is False
        assert st["microphone_active"] is False
        assert st["wake_word_enabled"] is False
        assert len(st["voices"]) >= 3

        # Utterance without an active session must return HTTP 400.
        no_session = client.post(
            "/api/v1/voice/utterance",
            json={"transcript": "hej"},
            headers=AUTH_HEADERS,
        )
        assert no_session.status_code == 400

        # Start session in headless fallback mode -> works cleanly, does NOT fake mic hardware!
        started = client.post("/api/v1/voice/session/start", headers=AUTH_HEADERS).json()
        assert started["session_active"] is True
        assert started["state"] == "listening"

        # Client transcript works cleanly in fallback mode.
        t_utt = client.post(
            "/api/v1/voice/utterance",
            json={"transcript": "jaki jest status git?"},
            headers=AUTH_HEADERS,
        )
        assert t_utt.status_code == 200
        assert t_utt.json()["transcript"] == "jaki jest status git?"
        assert t_utt.json()["engine"] == "client_transcript"

        # Speak without local Piper/audio output signals browser TTS fallback cleanly.
        sp = client.post("/api/v1/voice/speak", json={"text": "Test mowy"}, headers=AUTH_HEADERS)
        assert sp.status_code == 200
        assert sp.json()["fallback_to_browser_tts"] is True
        assert sp.json()["status"]["state"] == "listening"

        # Diagnostics includes honest voice checks.
        diag = client.get("/api/v1/diagnostics", headers=AUTH_HEADERS).json()
        tool_names = {t["name"] for t in diag["tools"]}
        assert {"voice_microphone", "voice_stt", "voice_tts"}.issubset(tool_names)

        # Validation rejects invalid speech_rate, volume, and unknown voice_id.
        assert (
            client.post("/api/v1/voice/settings", json={"speech_rate": 3.5}, headers=AUTH_HEADERS).status_code
            == 422
        )
        assert (
            client.post("/api/v1/voice/settings", json={"volume": 1.5}, headers=AUTH_HEADERS).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/voice/settings",
                json={"default_voice_id": "nonexistent-voice"},
                headers=AUTH_HEADERS,
            ).status_code
            == 422
        )

        # Valid settings update persists to SQLite.
        updated = client.post(
            "/api/v1/voice/settings",
            json={
                "default_voice_id": "pl-PL-aether-calm",
                "speech_rate": 1.25,
                "volume": 0.65,
                "conversation_mode": True,
                "push_to_talk_shortcut": "Ctrl+Alt+V",
            },
            headers=AUTH_HEADERS,
        )
        assert updated.status_code == 200
        us = updated.json()["settings"]
        assert us["default_voice_id"] == "pl-PL-aether-calm"
        assert us["speech_rate"] == 1.25
        assert us["volume"] == 0.65
        assert us["push_to_talk_shortcut"] == "Ctrl+Alt+V"

        # Disabling voice_enabled immediately ends active session and blocks new sessions.
        disabled = client.post(
            "/api/v1/voice/settings",
            json={"voice_enabled": False},
            headers=AUTH_HEADERS,
        )
        assert disabled.status_code == 200
        assert disabled.json()["session_active"] is False
        assert disabled.json()["microphone_active"] is False
        assert disabled.json()["state"] == "idle"
        assert client.post("/api/v1/voice/session/start", headers=AUTH_HEADERS).status_code == 400

        # Re-enable voice before restart test.
        assert (
            client.post(
                "/api/v1/voice/settings", json={"voice_enabled": True}, headers=AUTH_HEADERS
            ).status_code
            == 200
        )

    # Restart backend: preferences persist, and microphone NEVER auto-starts!
    with _make_app_client(tmp_path) as restarted:
        st_after = restarted.get("/api/v1/voice/status", headers=AUTH_HEADERS).json()
        assert st_after["session_active"] is False
        assert st_after["microphone_active"] is False
        assert st_after["state"] == "idle"
        assert st_after["settings"]["default_voice_id"] == "pl-PL-aether-calm"
        assert st_after["settings"]["speech_rate"] == 1.25
        assert st_after["settings"]["volume"] == 0.65
        assert st_after["settings"]["push_to_talk_shortcut"] == "Ctrl+Alt+V"
