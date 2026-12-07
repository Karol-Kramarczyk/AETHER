"""VoiceEngine & ConversationController: push-to-talk, Conversation Mode, interrupt, and safe shutdown."""

from __future__ import annotations

import base64
import binascii
import threading
import uuid
from typing import Any, Callable

from aether.database.sqlite_store import SQLiteStore
from aether.voice.audio_input import AudioInputAdapter, LocalAudioInput
from aether.voice.audio_output import AudioOutputAdapter, LocalAudioOutput
from aether.voice.models import (
    VoiceSettingsModel,
    VoiceState,
    VoiceStatusResponse,
)
from aether.voice.stt import FasterWhisperSTTEngine, STTEngine, STTUnavailableError
from aether.voice.tts import DEFAULT_VOICE_ID, LocalTTSEngine, TTSEngine

SETTING_VOICE_ENABLED = "voice.enabled"
SETTING_DEFAULT_VOICE_ID = "voice.default_voice_id"
SETTING_SPEECH_RATE = "voice.speech_rate"
SETTING_VOLUME = "voice.volume"
SETTING_CONVERSATION_MODE = "voice.conversation_mode"
SETTING_PTT_SHORTCUT = "voice.push_to_talk_shortcut"

MAX_AUDIO_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB upper bound for base64 audio payloads


class VoiceStateError(ValueError):
    """Raised when a voice action conflicts with current voice settings or session state."""


class VoiceEngine:
    """Coordinates AudioInput, STT, TTS, AudioOutput, and Conversation Mode safely.

    Invariants (README.md §7):
    - Microphone is strictly OFF on startup and restart (`session_active=False`, `microphone_active=False`).
    - Wake word is disabled (`wake_word_enabled=False`).
    - Audio input is opened ONLY during an explicit push-to-talk session.
    - Conversation Mode keeps the session listening after each assistant reply until explicitly stopped.
    - Stopping a session or shutting down the backend ALWAYS releases audio input and output resources.
    """

    def __init__(
        self,
        store: SQLiteStore,
        *,
        audio_input: AudioInputAdapter | None = None,
        stt_engine: STTEngine | None = None,
        tts_engine: TTSEngine | None = None,
        audio_output: AudioOutputAdapter | None = None,
        session_id_provider: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._audio_input: AudioInputAdapter = audio_input or LocalAudioInput()
        self._stt_engine: STTEngine = stt_engine or FasterWhisperSTTEngine()
        self._tts_engine: TTSEngine = tts_engine or LocalTTSEngine()
        self._audio_output: AudioOutputAdapter = audio_output or LocalAudioOutput()
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")

        self._lock = threading.RLock()
        self._state: VoiceState = "idle"
        self._session_active = False
        self._session_id: str | None = None
        self._microphone_active = False
        self._speaking = False
        self._last_transcript: str | None = None
        self._last_spoken_text: str | None = None
        self._last_error: str | None = None
        self._active_cancel_event: threading.Event | None = None

    def _record_event(self, event_type: str, message: str) -> None:
        try:
            sid = self._session_id_provider()
            self._store.record_event(
                event_type=event_type,
                source="aether.voice",
                message=message,
                session_id=sid if sid != "uninitialized" else None,
            )
        except Exception:
            pass

    def _load_settings(self) -> VoiceSettingsModel:
        """Read non-secret voice preferences from SQLite with safe defaults."""
        voice_enabled = (self._store.get_setting(SETTING_VOICE_ENABLED, "true") or "true").lower() == "true"
        conv_mode = (self._store.get_setting(SETTING_CONVERSATION_MODE, "true") or "true").lower() == "true"

        raw_rate = self._store.get_setting(SETTING_SPEECH_RATE, "1.0") or "1.0"
        try:
            speech_rate = max(0.5, min(2.0, float(raw_rate)))
        except ValueError:
            speech_rate = 1.0

        raw_vol = self._store.get_setting(SETTING_VOLUME, "0.85") or "0.85"
        try:
            volume = max(0.0, min(1.0, float(raw_vol)))
        except ValueError:
            volume = 0.85

        shortcut = (
            self._store.get_setting(SETTING_PTT_SHORTCUT, "Ctrl+Shift+Space") or "Ctrl+Shift+Space"
        ).strip() or "Ctrl+Shift+Space"

        voices = self._tts_engine.list_voices()
        valid_ids = {v.id for v in voices}
        stored_voice = self._store.get_setting(SETTING_DEFAULT_VOICE_ID, DEFAULT_VOICE_ID) or DEFAULT_VOICE_ID
        default_voice = stored_voice if stored_voice in valid_ids else (voices[0].id if voices else DEFAULT_VOICE_ID)

        return VoiceSettingsModel(
            voice_enabled=voice_enabled,
            default_voice_id=default_voice,
            speech_rate=round(speech_rate, 2),
            volume=round(volume, 2),
            conversation_mode=conv_mode,
            push_to_talk_shortcut=shortcut,
        )

    def get_status(self) -> dict[str, Any]:
        """Return the full honest runtime status of Voice Engine and hardware capabilities."""
        with self._lock:
            settings = self._load_settings()
            voices = self._tts_engine.list_voices()
            status = VoiceStatusResponse(
                state=self._state,
                session_active=self._session_active,
                session_id=self._session_id,
                microphone_active=self._microphone_active,
                speaking=self._speaking,
                conversation_mode=settings.conversation_mode,
                wake_word_enabled=False,
                audio_input_available=self._audio_input.device_available,
                audio_output_available=self._audio_output.device_available,
                stt_engine=self._stt_engine.capability(),
                tts_engine=self._tts_engine.capability(),
                settings=settings,
                voices=voices,
                last_transcript=self._last_transcript,
                last_spoken_text=self._last_spoken_text,
                last_error=self._last_error,
            )
            return status.model_dump()

    def update_settings(
        self,
        *,
        voice_enabled: bool | None = None,
        default_voice_id: str | None = None,
        speech_rate: float | None = None,
        volume: float | None = None,
        conversation_mode: bool | None = None,
        push_to_talk_shortcut: str | None = None,
    ) -> dict[str, Any]:
        """Validate and persist non-secret Voice Engine preferences in SQLite."""
        voices = self._tts_engine.list_voices()
        valid_ids = {v.id for v in voices}

        if default_voice_id is not None:
            cleaned_voice = default_voice_id.strip()
            if cleaned_voice not in valid_ids:
                raise ValueError(
                    f"Nieznany profil głosu '{default_voice_id}'. "
                    f"Dostępne profile: {', '.join(sorted(valid_ids))}."
                )
        else:
            cleaned_voice = None

        if speech_rate is not None and not (0.5 <= float(speech_rate) <= 2.0):
            raise ValueError("Szybkość mówienia musi mieścić się w zakresie od 0.5 do 2.0.")

        if volume is not None and not (0.0 <= float(volume) <= 1.0):
            raise ValueError("Głośność musi mieścić się w zakresie od 0.0 do 1.0.")

        if push_to_talk_shortcut is not None:
            cleaned_shortcut = push_to_talk_shortcut.strip()
            if not cleaned_shortcut or len(cleaned_shortcut) > 64:
                raise ValueError("Skrót push-to-talk musi zawierać od 1 do 64 znaków.")
        else:
            cleaned_shortcut = None

        with self._lock:
            if voice_enabled is not None:
                self._store.set_setting(SETTING_VOICE_ENABLED, "true" if voice_enabled else "false")
            if cleaned_voice is not None:
                self._store.set_setting(SETTING_DEFAULT_VOICE_ID, cleaned_voice)
            if speech_rate is not None:
                self._store.set_setting(SETTING_SPEECH_RATE, f"{float(speech_rate):.2f}")
            if volume is not None:
                vol_val = float(volume)
                self._store.set_setting(SETTING_VOLUME, f"{vol_val:.2f}")
                self._audio_output.set_volume(vol_val)
            if conversation_mode is not None:
                self._store.set_setting(
                    SETTING_CONVERSATION_MODE, "true" if conversation_mode else "false"
                )
            if cleaned_shortcut is not None:
                self._store.set_setting(SETTING_PTT_SHORTCUT, cleaned_shortcut)

        if voice_enabled is False:
            # Disabling voice immediately tears down any active session and releases mic/audio.
            self.stop_session()

        self._record_event("voice_settings_updated", "Zaktualizowano ustawienia Voice Engine")
        return self.get_status()

    def start_session(self) -> dict[str, Any]:
        """Explicitly start a push-to-talk voice session (transitions idle -> listening)."""
        with self._lock:
            settings = self._load_settings()
            if not settings.voice_enabled:
                raise VoiceStateError(
                    "Tryb głosowy jest wyłączony w Ustawieniach. Włącz go przed rozpoczęciem sesji."
                )

            if self._session_active:
                self._state = "listening" if not self._speaking else "speaking"
                return self.get_status()

            mic_started = self._audio_input.start()
            self._session_active = True
            self._session_id = str(uuid.uuid4())
            self._microphone_active = bool(mic_started)
            self._speaking = False
            self._state = "listening"
            self._last_error = None

        self._record_event(
            "voice_session_started",
            f"Rozpoczęto sesję głosową push-to-talk (mic_active={self._microphone_active})",
        )
        return self.get_status()

    def stop_session(self) -> dict[str, Any]:
        """End any active voice session, interrupt playback, and release all audio resources."""
        with self._lock:
            was_active = self._session_active
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()
            self._session_active = False
            self._session_id = None
            self._microphone_active = False
            self._speaking = False
            self._state = "idle"

        # Always release hardware adapters safely outside the state lock.
        try:
            self._audio_output.interrupt()
            self._audio_output.stop()
            self._audio_output.release()
        except Exception:
            pass
        try:
            self._audio_input.stop()
            self._audio_input.release()
        except Exception:
            pass

        if was_active:
            self._record_event(
                "voice_session_stopped",
                "Zakończono sesję głosową i zwolniono zasoby mikrofonu oraz wyjścia audio",
            )
        return self.get_status()

    def interrupt(self) -> dict[str, Any]:
        """Immediately interrupt ongoing speech playback; stay listening in active Conversation Mode."""
        with self._lock:
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()
            self._speaking = False
            settings = self._load_settings()
            if self._session_active and settings.conversation_mode:
                self._state = "listening"
            elif self._session_active:
                self._state = "listening"
            else:
                self._state = "idle"

        try:
            self._audio_output.interrupt()
        except Exception:
            pass

        self._record_event("voice_playback_interrupted", "Przerwano odtwarzanie wypowiedzi głosowej")
        return self.get_status()

    def speak(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        speech_rate: float | None = None,
        volume: float | None = None,
    ) -> dict[str, Any]:
        """Synthesize and play speech (or signal UI browser TTS fallback), returning to listening in Conversation Mode."""
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Tekst do odczytania głosowego nie może być pusty.")

        with self._lock:
            settings = self._load_settings()
            effective_voice = (voice_id or settings.default_voice_id).strip()
            effective_rate = settings.speech_rate if speech_rate is None else float(speech_rate)
            effective_vol = settings.volume if volume is None else float(volume)

            valid_ids = {v.id for v in self._tts_engine.list_voices()}
            if effective_voice not in valid_ids:
                raise ValueError(f"Nieznany profil głosu: '{effective_voice}'.")
            if not (0.5 <= effective_rate <= 2.0):
                raise ValueError("Szybkość mówienia musi mieścić się w zakresie od 0.5 do 2.0.")
            if not (0.0 <= effective_vol <= 1.0):
                raise ValueError("Głośność musi mieścić się w zakresie od 0.0 do 1.0.")

            cancel_event = threading.Event()
            self._active_cancel_event = cancel_event
            self._state = "speaking"
            self._speaking = True
            self._last_spoken_text = cleaned
            self._last_error = None

        spoken = False
        interrupted = False
        fallback_to_browser_tts = False

        try:
            tts_res = self._tts_engine.synthesize(
                cleaned,
                voice_id=effective_voice,
                speech_rate=effective_rate,
                volume=effective_vol,
            )
            if cancel_event.is_set():
                interrupted = True
            elif (
                tts_res.synthesized
                and tts_res.audio_bytes
                and self._audio_output.device_available
            ):
                completed = self._audio_output.play(
                    tts_res.audio_bytes,
                    sample_rate=tts_res.sample_rate or 22050,
                    volume=effective_vol,
                    cancel_event=cancel_event,
                )
                interrupted = (not completed) or cancel_event.is_set()
                spoken = completed and not interrupted
                fallback_to_browser_tts = False
            else:
                interrupted = cancel_event.is_set()
                spoken = False
                fallback_to_browser_tts = not interrupted
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            raise
        finally:
            with self._lock:
                self._speaking = False
                if self._active_cancel_event is cancel_event:
                    self._active_cancel_event = None
                current_settings = self._load_settings()
                if self._session_active and current_settings.conversation_mode:
                    self._state = "listening"
                elif self._session_active:
                    self._state = "idle"
                else:
                    self._state = "idle"

        return {
            "spoken": spoken,
            "interrupted": interrupted,
            "fallback_to_browser_tts": fallback_to_browser_tts,
            "text": cleaned,
            "voice_id": effective_voice,
            "speech_rate": round(effective_rate, 2),
            "volume": round(effective_vol, 2),
            "status": self.get_status(),
        }

    def process_utterance(
        self,
        *,
        transcript: str | None = None,
        audio_base64: str | None = None,
        mime_type: str = "audio/wav",
    ) -> dict[str, Any]:
        """Process a spoken utterance during an active session via STT or validated transcript."""
        with self._lock:
            if not self._session_active:
                raise VoiceStateError(
                    "Brak aktywnej sesji głosowej. Najpierw uruchom sesję push-to-talk."
                )
            has_transcript = bool(transcript and transcript.strip())
            has_audio = bool(audio_base64 and audio_base64.strip())
            if not has_transcript and not has_audio:
                raise ValueError("Wymagana jest transkrypcja tekstowa lub zakodowane audio (audio_base64).")
            self._state = "processing"
            self._last_error = None

        engine_name = "client_transcript"
        confidence: float | None = 1.0
        final_transcript = ""

        try:
            if has_audio and audio_base64 is not None:
                try:
                    audio_bytes = base64.b64decode(audio_base64.strip(), validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise ValueError("Nieprawidłowy format danych audio_base64.") from exc
                if not audio_bytes:
                    raise ValueError("Przekazany ładunek audio jest pusty.")
                if len(audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
                    raise ValueError("Rozmiar pliku audio przekracza limit 10 MB.")
                stt_res = self._stt_engine.transcribe(audio_bytes, mime_type=mime_type)
                final_transcript = stt_res.transcript.strip()
                engine_name = stt_res.engine
                confidence = stt_res.confidence
            else:
                final_transcript = (transcript or "").strip()
        except STTUnavailableError as exc:
            with self._lock:
                self._last_error = str(exc)
            raise
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            raise
        finally:
            with self._lock:
                if final_transcript:
                    self._last_transcript = final_transcript
                current_settings = self._load_settings()
                if self._session_active and current_settings.conversation_mode:
                    self._state = "listening"
                else:
                    self._state = "idle"

        return {
            "transcript": final_transcript,
            "engine": engine_name,
            "confidence": confidence,
            "status": self.get_status(),
        }

    def shutdown(self) -> None:
        """Called during backend lifespan shutdown to guarantee microphone & audio cleanup."""
        self.stop_session()


ConversationController = VoiceEngine
