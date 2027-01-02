"""VoiceEngine & ConversationController: push-to-talk, Conversation Mode, interrupt, and safe shutdown."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import queue
import math
import struct
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Literal, TypeAlias, get_args

from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.voice.audio_input import AudioInputAdapter, LocalAudioInput
from aether.core.quick_context import detect_language
from aether.voice.audio_output import AudioOutputAdapter, LocalAudioOutput
from aether.voice.barge_in import BargeInGate
from aether.voice.clap_detector import DoubleClapConfig, DoubleClapDetector
from aether.voice.dsp import DEFAULT_EFFECT, VOICE_EFFECTS, loudness
from aether.voice.level import LevelMeter
from aether.voice.models import (
    StandbyStatus,
    StandbyTestResult,
    SttLanguage,
    STTResult,
    SttStatus,
    TTSResult,
    VoiceSettingsModel,
    VoiceState,
    VoiceStatusResponse,
    WakeEventRecord,
)
from aether.voice.note import VoiceNote
from aether.voice.segmenter import UtteranceSegmenter, pcm16_to_wav
from aether.voice.neural_tts import NeuralTTSEngine
from aether.voice.speech_text import SentenceSplitter
from aether.voice.standby import (
    WAKE_PROMPT,
    WAKE_PROMPTS,
    HeardPhrase,
    StandbyListener,
    recognize_wake_phrase,
    speech_fragments,
)
from aether.voice.stt import FasterWhisperSTTEngine, STTEngine, STTUnavailableError
from aether.voice.stt_text import is_hallucination, same_words
from aether.voice.text_normalizer import checked_pronunciations, normalize_for_speech
from aether.voice.tts import DEFAULT_VOICE_ID, SPEECH_CANCEL, SPEECH_LANGUAGE, TTSEngine
from aether.voice.wake_word import OpenWakeWordAdapter, WakeWordDetector

_logger = logging.getLogger("aether.voice.controller")

SETTING_VOICE_ENABLED = "voice.enabled"
SETTING_DEFAULT_VOICE_ID = "voice.default_voice_id"
SETTING_SPEECH_RATE = "voice.speech_rate"
SETTING_VOLUME = "voice.volume"
SETTING_CONVERSATION_MODE = "voice.conversation_mode"
SETTING_PTT_SHORTCUT = "voice.push_to_talk_shortcut"
SETTING_WAKE_WORD_ENABLED = "voice.wake_word_enabled"
SETTING_WAKE_WORD_SENSITIVITY = "voice.wake_word_sensitivity"
SETTING_WAKE_ALIAS_ENABLED = "voice.wake_alias_enabled"
SETTING_DOUBLE_CLAP_ENABLED = "voice.double_clap_enabled"
SETTING_CLAP_SENSITIVITY = "voice.clap_sensitivity"
SETTING_AUTO_SPEAK = "voice.auto_speak_replies"
SETTING_STANDBY_AUTOSTART = "voice.standby_autostart"
SETTING_VOICE_EFFECT = "voice.effect"
SETTING_INPUT_DEVICE = "voice.input_device"
SETTING_MIC_SOUNDS = "voice.mic_sounds"
SETTING_NORMALIZE_SPEECH = "voice.normalize_speech"
SETTING_PRONUNCIATION_MAP = "voice.pronunciation_map"
SETTING_STT_LANGUAGE = "voice.stt_language"
SETTING_FAST_WAKE_STT = "voice.fast_wake_stt"
STT_LANGUAGES: tuple[SttLanguage, ...] = get_args(SttLanguage)

MICROPHONE_MUTED = "Mikrofon jest wyciszony. Włącz go przyciskiem mikrofonu, skrótem albo komendą /mute off."

WakeSource: TypeAlias = Literal["wake_word", "double_clap", "standby"]
# After "Hej AETHER" the session waits this long for a command (and for a follow-up) and then
# returns to standby.
STANDBY_COMMAND_SECONDS = 8.0
STANDBY_TEST_SECONDS = 3.0
# How often a missing or unplugged microphone is looked for while something should be listening.
MICROPHONE_RETRY_SECONDS = 5.0
_QUIET_TEST_LEVEL = 0.12
_WATCHER_TIMEOUT_SECONDS = 5.0
_WAKE_SOUND_RATE = 22050
_WAKE_SOUND_LEVEL = 0.35

# Ignore the microphone briefly after own speech / wake so AETHER does not hear itself.
_ECHO_GUARD_SECONDS = 0.3
# An utterance this soon after a reply may still be the reply, reflected by the room.
_OWN_VOICE_SECONDS = 3.0

MAX_SPOKEN_CHARS = 4000
_QUEUE_POLL_SECONDS = 0.05
# Receives the audio (or the error) of one sentence.
_SynthesisSlot: TypeAlias = "queue.Queue[TTSResult | Exception]"
MAX_AUDIO_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB upper bound for base64 audio payloads


def _notes(*notes: tuple[float, float]) -> bytes:
    samples: list[int] = []
    for frequency, seconds in notes:
        count = int(_WAKE_SOUND_RATE * seconds)
        for i in range(count):
            fade = math.sin(math.pi * i / count) ** 2
            samples.append(int(12000 * fade * math.sin(2 * math.pi * frequency * i / _WAKE_SOUND_RATE)))
    return struct.pack(f"<{len(samples)}h", *samples)


def wake_sound() -> bytes:
    """Two short soft notes (PCM16) that confirm "Hej AETHER"."""
    return _notes((587.3, 0.07), (880.0, 0.11))


def microphone_sound(muted: bool) -> bytes:
    """Falling when the microphone goes off, rising when it is back."""
    low, high = 440.0, 659.3
    return _notes((high, 0.08), (low, 0.12)) if muted else _notes((low, 0.08), (high, 0.12))


def timer_sound() -> bytes:
    """Three calm notes when a timer or a reminder is due."""
    return _notes((523.3, 0.12), (659.3, 0.12), (784.0, 0.2))


def _pronunciations(raw: str | None) -> dict[str, str]:
    try:
        return checked_pronunciations(json.loads(raw)) if raw else {}
    except (ValueError, AttributeError):
        return {}


class VoiceStateError(ValueError):
    """Raised when a voice action conflicts with current voice settings or session state."""


class SpokenReply:
    """One spoken reply: text goes in as it is generated, whole sentences are played in order.

    Interrupting (Stop, Esc, Kill-Switch, newer speech) drops the queue and all later text.
    """

    def __init__(
        self, engine: VoiceEngine, voice_id: str, speech_rate: float, volume: float,
        splitter: SentenceSplitter | None = None,
    ) -> None:  # fmt: skip
        self.voice_id = voice_id
        self.speech_rate = speech_rate
        self.volume = volume
        # Only for this utterance; None follows the interface language and the saved effect.
        self.language: str | None = None
        self.effect: str | None = None
        self.cancel_event = threading.Event()
        self.sentences: queue.Queue[str | None] = queue.Queue()
        self._engine = engine
        self._splitter = splitter or SentenceSplitter()
        self._text = ""

    def feed(self, delta: str) -> None:
        delta = delta[: MAX_SPOKEN_CHARS - len(self._text)]
        if delta and not self.cancel_event.is_set():
            self._text += delta
            self._enqueue(self._splitter.push(delta))

    def finish(self) -> None:
        self._enqueue(self._splitter.flush())
        self.sentences.put(None)

    def cancel(self) -> None:
        self.cancel_event.set()
        while True:
            try:
                self.sentences.get_nowait()
            except queue.Empty:
                break
        self.sentences.put(None)

    def _enqueue(self, sentences: list[str]) -> None:
        for sentence in sentences:
            self.sentences.put(sentence)
        if sentences:
            self._engine._speech_queued(self, self._text.strip())


class VoiceEngine:
    """Coordinates AudioInput, STT, TTS, AudioOutput, and Conversation Mode safely.

    Invariants (README.md §7):
    - No voice session is ever active on startup or restart (`session_active=False`, `microphone_active=False`).
    - Wake Word and Double Clap are disabled by default. Only after the user opts in is the microphone
      monitored by local CPU detectors (`wake_monitor_active=True`); that audio stays in RAM and is
      never transcribed or sent anywhere.
    - Commands are transcribed ONLY during an active session (push-to-talk or a local wake event).
    - Standby ("Hej AETHER") is off by default too. It transcribes the start of short utterances with
      the local Whisper model to look for the wake phrase; neither sound nor text is stored or sent.
    - Kill-Switch and "pause listening" also suspend the wake monitor until the user resumes it, and
      turn standby off.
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
        wake_word_detector: WakeWordDetector | None = None,
        clap_detector: DoubleClapDetector | None = None,
        session_id_provider: Callable[[], str] | None = None,
        language: Callable[[], str] = lambda: "pl",
        speech_language: Callable[[], str] | None = None,
        expects_polish: Callable[[], bool] | None = None,
        redact: Callable[[str], str] = redact_text,
    ) -> None:
        self._store = store
        self.language = language
        self._speech_language = speech_language or (lambda: self.language())
        self._expects_polish = expects_polish or (lambda: self.language() == "pl")
        self._redact = redact
        self._muted = False
        self._audio_input: AudioInputAdapter = audio_input or LocalAudioInput()
        self._stt_engine: STTEngine = stt_engine or FasterWhisperSTTEngine()
        self._tts_engine: TTSEngine = tts_engine or NeuralTTSEngine()
        self._audio_output: AudioOutputAdapter = audio_output or LocalAudioOutput()
        self._wake_word_detector: WakeWordDetector = wake_word_detector or OpenWakeWordAdapter()
        self._clap_detector: DoubleClapDetector = clap_detector or DoubleClapDetector(DoubleClapConfig())
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")

        self._lock = threading.RLock()
        self._state: VoiceState = "idle"
        self._session_active = False
        self._session_id: str | None = None
        self._microphone_active = False
        self._speaking = False
        self._last_transcript: str | None = None
        self._last_spoken_text: str | None = None
        self._current_spoken_text: str | None = None
        self._last_played: tuple[str, str] | None = None  # engine and voice that were really heard
        self._last_error: str | None = None
        self._active_cancel_event: threading.Event | None = None
        self._active_speech: SpokenReply | None = None
        self._wake_event_seq: int = 0
        self._last_wake_event: WakeEventRecord | None = None
        self._transcript_seq: int = 0
        self._monitor_suspended_reason: str | None = None
        self._ignore_audio_until: float = 0.0
        self._segmenter = UtteranceSegmenter()
        self._barge_in = BargeInGate()
        self._over_reply = False
        self._speech_ended_at = float("-inf")
        self._last_language: str | None = None
        files = getattr(self._stt_engine, "files", None)
        if files is not None:
            files.on_ready = self._speech_model_ready
        self._microphone_meter = LevelMeter()
        self._cached_settings: VoiceSettingsModel | None = None
        self._standby = StandbyListener(
            self._transcribe_wake,
            self._on_standby_phrase,
            allow_short_alias=lambda: self._load_settings().wake_alias_enabled,
            sensitivity=lambda: self._load_settings().wake_word_sensitivity,
        )
        self._standby_enabled = False
        self._standby_last: HeardPhrase | None = None
        self._standby_test: threading.Event | None = None
        self._test_audio: list[bytes] = []
        self._level_watchers: dict[object, float] = {}  # token -> when it last read the level
        self._microphone_watchdog: threading.Thread | None = None
        self._closed = threading.Event()
        self.note = VoiceNote(self._transcribe_note, self._sync_wake_monitor)
        self._return_to_standby_at: float | None = None
        attach = getattr(self._audio_input, "set_consumer", None)
        self._live_input = callable(attach)
        if callable(attach):
            attach(self._on_audio_chunk)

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

        wake_word_enabled = (
            self._store.get_setting(SETTING_WAKE_WORD_ENABLED, "false") or "false"
        ).lower() == "true"
        double_clap_enabled = (
            self._store.get_setting(SETTING_DOUBLE_CLAP_ENABLED, "false") or "false"
        ).lower() == "true"

        raw_wake_sens = self._store.get_setting(SETTING_WAKE_WORD_SENSITIVITY, "0.55") or "0.55"
        try:
            wake_sens = max(0.1, min(1.0, float(raw_wake_sens)))
        except ValueError:
            wake_sens = 0.55

        raw_clap_sens = self._store.get_setting(SETTING_CLAP_SENSITIVITY, "0.60") or "0.60"
        try:
            clap_sens = max(0.1, min(1.0, float(raw_clap_sens)))
        except ValueError:
            clap_sens = 0.6

        auto_speak = (self._store.get_setting(SETTING_AUTO_SPEAK, "false") or "false").lower() == "true"

        # Older versions had only the "wake word" switch, which listened with a model that does not know
        # the phrase. Whoever turned it on wants "Hej AETHER" after every start.
        stored_autostart = self._store.get_setting(SETTING_STANDBY_AUTOSTART)
        standby_autostart = wake_word_enabled if stored_autostart is None else stored_autostart.lower() == "true"
        wake_alias_enabled = (self._store.get_setting(SETTING_WAKE_ALIAS_ENABLED, "true") or "true").lower() == "true"

        effect = self._store.get_setting(SETTING_VOICE_EFFECT, DEFAULT_EFFECT)
        stt_language = self._store.get_setting(SETTING_STT_LANGUAGE, "app")

        return VoiceSettingsModel(
            voice_effect=effect if effect in VOICE_EFFECTS else DEFAULT_EFFECT,
            standby_autostart=standby_autostart,
            auto_speak_replies=auto_speak,
            voice_enabled=voice_enabled,
            default_voice_id=default_voice,
            speech_rate=round(speech_rate, 2),
            volume=round(volume, 2),
            conversation_mode=conv_mode,
            push_to_talk_shortcut=shortcut,
            wake_word_enabled=wake_word_enabled,
            wake_word_sensitivity=round(wake_sens, 2),
            wake_alias_enabled=wake_alias_enabled,
            double_clap_enabled=double_clap_enabled,
            clap_sensitivity=round(clap_sens, 2),
            input_device=self._store.get_setting(SETTING_INPUT_DEVICE, "") or None,
            mic_sounds=self._store.get_setting(SETTING_MIC_SOUNDS, "true") != "false",
            normalize_speech=self._store.get_setting(SETTING_NORMALIZE_SPEECH, "true") != "false",
            pronunciation_map=_pronunciations(self._store.get_setting(SETTING_PRONUNCIATION_MAP)),
            stt_language=stt_language if stt_language in STT_LANGUAGES else "app",
            fast_wake_stt=self._store.get_setting(SETTING_FAST_WAKE_STT, "true") != "false",
        )

    # -- speech recognition --------------------------------------------------------------------

    def stt_language(self) -> Literal["pl", "en", "auto"]:
        """The language given to Whisper: always an explicit one, unless both are to be recognized."""
        chosen = self._load_settings().stt_language
        language = self._speech_language() if chosen == "app" else chosen
        return language if language in {"en", "auto"} else "pl"  # type: ignore[return-value]

    def _preferred_language(self) -> str:
        return "pl" if self._expects_polish() else "en"

    def _hear(self, audio: bytes, mime_type: str = "audio/wav") -> STTResult:
        """Speech in the chosen language, without the sentences Whisper makes up in silence."""
        language = self.stt_language()
        options: dict[str, Any] = {"preferred": self._preferred_language()} if language == "auto" else {}
        result = self._stt_engine.transcribe(audio, mime_type=mime_type, language=language, **options)
        text = result.transcript.strip()
        self._last_language = result.language or (language if language != "auto" else None)
        return result.model_copy(update={"transcript": "" if is_hallucination(text) else text})

    def _stt_status(self) -> SttStatus:
        describe = getattr(self._stt_engine, "details", None)
        details = describe() if callable(describe) else {"engine": self._stt_engine.name}
        return SttStatus(
            **details, language=self.stt_language(), last_language=self._last_language,
            fast_wake_stt=self._load_settings().fast_wake_stt,
            sample_rate=getattr(self._audio_input, "source_rate", None),
        )  # fmt: skip

    def download_speech_model(self) -> None:
        files = getattr(self._stt_engine, "files", None)
        if files is None:
            raise VoiceStateError("Ten silnik rozpoznawania mowy nie ma modelu do pobrania.")
        files.start_download()

    def _speech_model_ready(self) -> None:
        """The model has just been downloaded: listening that waited for it starts now."""
        if not self._closed.is_set():
            self._last_error = None
            self.resume_wake_monitor()

    def _apply_input_device(self, name: str | None) -> None:
        choose = getattr(self._audio_input, "set_device", None)
        if callable(choose):
            choose(name)

    def _apply_effect(self, effect: str) -> None:
        apply = getattr(self._audio_output, "set_effect", None)
        if callable(apply):
            apply(effect)

    def audio_level(self) -> tuple[Literal["speaking", "listening", "idle"], float]:
        """What the ring around the Orb should show right now."""
        with self._lock:
            speaking, listening = self._speaking, self._session_active and self._microphone_active
        if speaking:
            meter = getattr(self._audio_output, "meter", None)
            return "speaking", meter.read() if meter is not None else 0.0
        return ("listening", self._microphone_meter.read()) if listening else ("idle", 0.0)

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
                microphone_muted=self._muted,
                speaking=self._speaking,
                conversation_mode=settings.conversation_mode,
                wake_word_enabled=settings.wake_word_enabled,
                double_clap_enabled=settings.double_clap_enabled,
                wake_word_engine=self._wake_word_detector.capability(),
                last_wake_event=self._last_wake_event,
                audio_input_available=self._audio_input.device_available,
                audio_output_available=self._audio_output.device_available,
                stt_engine=self._stt_engine.capability(),
                stt=self._stt_status(),
                tts_engine=self._tts_engine.capability(),
                settings=settings,
                voices=voices,
                last_transcript=self._last_transcript,
                last_spoken_text=self._last_spoken_text,
                current_spoken_text=self._current_spoken_text,
                last_engine=self._last_played[0] if self._last_played else None,
                last_voice_id=self._last_played[1] if self._last_played else None,
                last_error=self._last_error,
                transcript_seq=self._transcript_seq,
                live_microphone=self._live_input and self._microphone_active,
                wake_monitor_active=self._wake_monitor_active(),
                wake_monitor_reason=self._monitor_suspended_reason,
                standby=self._standby_status(),
                audio_input_device=getattr(self._audio_input, "device_name", None),
                audio_input_reason=self._audio_input.availability_reason(),
                audio_output_device=getattr(self._audio_output, "device_name", None),
                audio_output_reason=self._audio_output.availability_reason(),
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
        wake_word_enabled: bool | None = None,
        wake_word_sensitivity: float | None = None,
        wake_alias_enabled: bool | None = None,
        double_clap_enabled: bool | None = None,
        clap_sensitivity: float | None = None,
        auto_speak_replies: bool | None = None,
        standby_autostart: bool | None = None,
        voice_effect: str | None = None,
        input_device: str | None = None,
        mic_sounds: bool | None = None,
        normalize_speech: bool | None = None,
        pronunciation_map: dict[str, str] | None = None,
        stt_language: SttLanguage | None = None,
        fast_wake_stt: bool | None = None,
    ) -> dict[str, Any]:
        """Validate and persist non-secret Voice Engine preferences in SQLite."""
        if stt_language is not None and stt_language not in STT_LANGUAGES:
            raise ValueError("Nieznany język rozpoznawania mowy.")
        if pronunciation_map is not None:
            pronunciation_map = checked_pronunciations(pronunciation_map)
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

        if voice_effect is not None and voice_effect not in VOICE_EFFECTS:
            raise ValueError(f"Nieznany efekt głosu '{voice_effect}'.")

        if input_device:
            known = {device["name"] for device in self.input_devices()}
            if input_device not in known:
                raise ValueError("Ten mikrofon nie jest teraz podłączony. Odśwież listę i wybierz inny.")

        reopen = False
        with self._lock:
            if input_device is not None:  # "" goes back to the Windows default
                self._store.set_setting(SETTING_INPUT_DEVICE, input_device)
                self._apply_input_device(input_device or None)
                reopen = bool(self._audio_input.active)
            if voice_effect is not None:
                self._store.set_setting(SETTING_VOICE_EFFECT, voice_effect)
                self._apply_effect(voice_effect)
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
                if self._active_speech is not None:
                    self._active_speech.volume = vol_val
            if conversation_mode is not None:
                self._store.set_setting(
                    SETTING_CONVERSATION_MODE, "true" if conversation_mode else "false"
                )
            if cleaned_shortcut is not None:
                self._store.set_setting(SETTING_PTT_SHORTCUT, cleaned_shortcut)
            if wake_word_enabled is not None:
                self._store.set_setting(
                    SETTING_WAKE_WORD_ENABLED, "true" if wake_word_enabled else "false"
                )
            if wake_word_sensitivity is not None:
                val = max(0.1, min(1.0, float(wake_word_sensitivity)))
                self._store.set_setting(SETTING_WAKE_WORD_SENSITIVITY, f"{val:.2f}")
            if wake_alias_enabled is not None:
                self._store.set_setting(
                    SETTING_WAKE_ALIAS_ENABLED, "true" if wake_alias_enabled else "false"
                )
            if double_clap_enabled is not None:
                self._store.set_setting(
                    SETTING_DOUBLE_CLAP_ENABLED, "true" if double_clap_enabled else "false"
                )
            if clap_sensitivity is not None:
                val = max(0.1, min(1.0, float(clap_sensitivity)))
                self._store.set_setting(SETTING_CLAP_SENSITIVITY, f"{val:.2f}")
                self._clap_detector.set_sensitivity(val)
            if auto_speak_replies is not None:
                self._store.set_setting(SETTING_AUTO_SPEAK, "true" if auto_speak_replies else "false")
            if standby_autostart is not None:
                self._store.set_setting(SETTING_STANDBY_AUTOSTART, "true" if standby_autostart else "false")
            for key, switch in (
                (SETTING_MIC_SOUNDS, mic_sounds),
                (SETTING_NORMALIZE_SPEECH, normalize_speech),
                (SETTING_FAST_WAKE_STT, fast_wake_stt),
            ):
                if switch is not None:
                    self._store.set_setting(key, "true" if switch else "false")
            if stt_language is not None:
                self._store.set_setting(SETTING_STT_LANGUAGE, stt_language)
            if pronunciation_map is not None:
                self._store.set_setting(SETTING_PRONUNCIATION_MAP, json.dumps(pronunciation_map, ensure_ascii=False))
            if voice_enabled is False:
                self._standby_enabled = False
            if wake_word_enabled or double_clap_enabled:
                # Explicit opt-in click also resumes a monitor suspended by Kill-Switch.
                self._monitor_suspended_reason = None
            self._cached_settings = None

        if reopen:
            self._audio_input.release()
            if self._session_active and not self._muted:
                self._audio_input.start()
        if wake_word_sensitivity is not None:
            self._standby.reset()
        if voice_enabled is False:
            # Disabling voice immediately tears down any active session and releases mic/audio.
            self.stop_session()
        else:
            self._sync_wake_monitor()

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

            if self._muted:
                raise VoiceStateError(MICROPHONE_MUTED)
            self._monitor_suspended_reason = None
            self.note.discard()
            self._segmenter.reset()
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
        self.note.discard()
        with self._lock:
            was_active = self._session_active
            self._return_to_standby_at = None
            if self._active_speech is not None:
                self._active_speech.cancel()
                self._active_speech = None
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()
            self._session_active = False
            self._session_id = None
            self._microphone_active = False
            self._speaking = False
            self._current_spoken_text = None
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
        self._sync_wake_monitor()
        return self.get_status()

    def _wake_monitor_active(self) -> bool:
        return self._live_input and not self._session_active and bool(self._audio_input.active)

    def _sync_wake_monitor(self) -> None:
        """Open the microphone for local wake detection only when opted in; otherwise close it."""
        if not self._live_input:
            return
        with self._lock:
            if self._session_active:
                return
            settings = self._load_settings()
            wanted = not self._muted and ((
                self._monitor_suspended_reason is None
                and settings.voice_enabled
                and (
                    (settings.wake_word_enabled and self._own_wake_model())
                    or settings.double_clap_enabled
                    or self._standby_enabled
                )
            ) or self._standby_test is not None or self.note.recording or bool(self._level_watchers))
            if wanted:
                if not self._audio_input.active:
                    self._clap_detector.reset()
                    self._wake_word_detector.reset()
                    self._standby.reset()
                    self._ignore_audio_until = time.monotonic() + _ECHO_GUARD_SECONDS
                    self._audio_input.start()
                self._watch_microphone()
            elif self._audio_input.active:
                self._audio_input.release()

    def _own_wake_model(self) -> bool:
        """The bundled openWakeWord model only knows a different phrase."""
        own = getattr(self._wake_word_detector, "has_own_model", None)
        return own() if callable(own) else True

    def _watch_microphone(self) -> None:
        """Bring listening back when the microphone was missing at start-up or was unplugged.

        Call with the lock held."""
        if self._microphone_watchdog is not None or not hasattr(self._audio_input, "stalled"):
            return
        self._microphone_watchdog = threading.Thread(target=self._watchdog, name="aether-mic-watch", daemon=True)
        self._microphone_watchdog.start()

    def _watchdog(self) -> None:
        source: Any = self._audio_input
        while not self._closed.wait(MICROPHONE_RETRY_SECONDS):
            with self._lock:
                listening = self._session_active and self._microphone_active
                stalled = source.active and source.stalled
                if stalled:
                    source.release()
            if stalled and listening:
                with self._lock:
                    self._last_error = "Mikrofon przestał działać w trakcie sesji. Sprawdź, czy jest podłączony."
                self.stop_session()
            if self._session_active or self.note.recording or self._muted:
                continue
            if not source.active:
                source.rescan()
            self._sync_wake_monitor()
            with self._lock:
                settings = self._load_settings()
                if self._monitor_suspended_reason or not settings.voice_enabled or not (
                    self._standby_enabled or settings.double_clap_enabled or self._level_watchers
                ):
                    self._microphone_watchdog = None
                    return

    # -- microphone choice and live level -----------------------------------------------------

    def input_devices(self, *, rescan: bool = False) -> list[dict[str, Any]]:
        if rescan and not self._audio_input.active:
            look = getattr(self._audio_input, "rescan", None)
            if callable(look):
                look()
        listed = getattr(self._audio_input, "list_devices", None)
        return listed() if callable(listed) else []

    def watch_input_level(self) -> object:
        """Open the microphone for the level meter in Settings. Nothing is recognized or stored."""
        if self._muted:
            raise VoiceStateError(MICROPHONE_MUTED)
        watcher = object()
        with self._lock:
            self._level_watchers[watcher] = time.monotonic()
        self._sync_wake_monitor()
        if not self._audio_input.active:
            self.unwatch_input_level(watcher)
            raise VoiceStateError(self._audio_input.availability_reason() or "Nie znaleziono mikrofonu.")
        return watcher

    def unwatch_input_level(self, watcher: object) -> None:
        with self._lock:
            self._level_watchers.pop(watcher, None)
        self._sync_wake_monitor()

    def input_level(self, watcher: object) -> dict[str, Any] | None:
        """Current level, or None once the watcher was dismissed (e.g. by the Kill-Switch)."""
        with self._lock:
            if watcher not in self._level_watchers:
                return None
            self._level_watchers[watcher] = time.monotonic()
        return {
            "level": self._microphone_meter.read(),
            "silent": bool(getattr(self._audio_input, "silent", False)),
            "clipping": bool(getattr(self._audio_input, "clipping", False)),
            "sample_rate": getattr(self._audio_input, "source_rate", None),
        }

    def resume_wake_monitor(self) -> None:
        """Start opted-in wake detection (called once the backend is ready)."""
        self._apply_input_device(self._load_settings().input_device)
        if self._load_settings().standby_autostart:
            try:
                self.set_standby(True)
                return
            except VoiceStateError as exc:
                with self._lock:
                    self._last_error = str(exc)
                    if self._load_settings().voice_enabled and self._stt_engine.capability().available:
                        # Right after signing in to Windows the microphone may not be ready yet.
                        self._standby_enabled = True
                        self._watch_microphone()
        self._sync_wake_monitor()

    def uses_voice(self, voice_id: str) -> bool:
        """True when replies are read by this voice."""
        settings = self._load_settings()
        return settings.voice_enabled and settings.default_voice_id == voice_id

    @property
    def tts_engine(self) -> TTSEngine:
        return self._tts_engine

    @property
    def standby_enabled(self) -> bool:
        return self._standby_enabled

    def _standby_status(self) -> StandbyStatus:
        stt = self._stt_engine.capability()
        last = self._standby_last
        if not stt.available:
            reason = f"Tryb uśpienia wymaga lokalnego rozpoznawania mowy. {stt.reason or ''}".strip()
        elif not self._audio_input.device_available:
            reason = self._audio_input.availability_reason() or "Nie znaleziono mikrofonu."
        else:
            reason = last.error if last else None
        return StandbyStatus(
            enabled=self._standby_enabled,
            listening=self._standby_enabled and self._wake_monitor_active(),
            testing=self._standby_test is not None,
            available=stt.available and self._audio_input.device_available,
            reason=reason,
            last_phrase=last.text or None if last else None,
            last_matched=last.matched if last else None,
            last_heard_at=last.at if last else None,
        )

    def _require_standby_hardware(self) -> None:
        stt = self._stt_engine.capability()
        if not stt.available:
            raise VoiceStateError(f"Tryb uśpienia wymaga lokalnego rozpoznawania mowy. {stt.reason or ''}".strip())
        if not self._audio_input.device_available:
            raise VoiceStateError(self._audio_input.availability_reason() or "Nie znaleziono mikrofonu.")

    def set_standby(self, enabled: bool) -> dict[str, Any]:
        """Turn listening for "Hej AETHER" on or off until the backend stops."""
        if enabled:
            if not self._load_settings().voice_enabled:
                raise VoiceStateError("Tryb głosowy jest wyłączony w Ustawieniach.")
            self._require_standby_hardware()
            preload = getattr(self._stt_engine, "preload", None)
            if callable(preload):
                threading.Thread(target=self._preload_quietly, args=(preload,), name="aether-stt", daemon=True).start()
        with self._lock:
            changed = self._standby_enabled != enabled
            self._standby_enabled = enabled
            self._standby.reset()
            if enabled:
                self._monitor_suspended_reason = None
        self._sync_wake_monitor()
        if enabled and self._live_input and not self._audio_input.active and not self._muted:
            with self._lock:
                self._standby_enabled = False
            raise VoiceStateError(self._audio_input.availability_reason() or "Nie udało się otworzyć mikrofonu.")
        if changed:
            self._record_event(
                "voice_standby_changed", f"Tryb uśpienia („Hej AETHER”): {'włączony' if enabled else 'wyłączony'}"
            )
        return self.get_status()

    @staticmethod
    def _preload_quietly(preload: Callable[[], None]) -> None:
        try:
            preload()
        except Exception:
            pass  # the same problem is reported by the first recognition

    def test_standby(self, timeout: float = STANDBY_TEST_SECONDS) -> dict[str, Any]:
        """Record a moment after an explicit click and tell what was understood; wakes nothing.

        The recording goes through the same cutting and matching as live listening and stays in memory.
        """
        if self._muted:
            raise VoiceStateError(MICROPHONE_MUTED)
        self._require_standby_hardware()
        preload = getattr(self._stt_engine, "preload", None)
        if callable(preload):
            threading.Thread(target=self._preload_quietly, args=(preload,), name="aether-stt", daemon=True).start()
        done = threading.Event()
        with self._lock:
            if self._session_active or self._standby_test is not None:
                raise VoiceStateError("Mikrofon jest teraz używany. Zakończ sesję głosową i spróbuj ponownie.")
            self._standby_last = None
            self._standby_test = done
            self._test_audio = []
            self._standby.reset()
        try:
            self._sync_wake_monitor()
            if self._live_input and not self._audio_input.active:
                raise VoiceStateError(self._audio_input.availability_reason() or "Nie udało się otworzyć mikrofonu.")
            done.wait(timeout)
        finally:
            with self._lock:
                stopped = self._standby_test is not done
                if not stopped:
                    self._standby_test = None
                blocks, self._test_audio = self._test_audio, []
                self._standby.reset()
            self._sync_wake_monitor()
        level = max(map(loudness, blocks), default=0.0)
        heard, matched = "", False
        transcript: STTResult | None = None
        if stopped:
            message = "Test przerwany."
        elif not any(block.count(0) != len(block) for block in blocks):
            message = (
                "Mikrofon nie daje żadnego sygnału. Sprawdź, czy nie jest wyciszony, i czy Windows pozwala go używać: "
                "Ustawienia → Prywatność i zabezpieczenia → Mikrofon."
            )
        else:
            settings = self._load_settings()
            try:
                for fragment in speech_fragments(b"".join(blocks), settings.wake_word_sensitivity):
                    heard, matched = recognize_wake_phrase(
                        fragment,
                        self._transcribe_wake,
                        allow_short_alias=settings.wake_alias_enabled,
                        sensitivity=settings.wake_word_sensitivity,
                    )
                    if matched:
                        break
                if level >= _QUIET_TEST_LEVEL:
                    transcript = self._hear(pcm16_to_wav(b"".join(blocks)))
                if matched:
                    message = "Rozpoznano „Hej AETHER”. Wybudzanie zadziała."
                elif heard:
                    message = "To nie brzmiało jak „Hej AETHER”."
                elif level < _QUIET_TEST_LEVEL:
                    message = "Mikrofon działa, ale jest za cicho. Podejdź bliżej albo zwiększ jego głośność lub czułość."
                else:
                    message = "Słyszę mikrofon, ale nie rozpoznaję mowy. Powiedz wyraźnie „Hej AETHER”."
            except Exception as exc:
                message = str(exc)
        return StandbyTestResult(
            heard=heard or None,
            matched=matched,
            message=message,
            level=round(level, 3),
            device=getattr(self._audio_input, "device_name", None),
            transcript=transcript.transcript or None if transcript else None,
            language=transcript.language if transcript else None,
        ).model_dump()

    # -- one dictated note -------------------------------------------------------------------

    def start_note(self) -> dict[str, Any]:
        """Record a note (at most a minute). It never becomes a command and is kept only in memory."""
        with self._lock:
            if not self._load_settings().voice_enabled:
                raise VoiceStateError("Tryb głosowy jest wyłączony w Ustawieniach.")
            if not self._stt_engine.capability().available:
                raise VoiceStateError(self._stt_engine.capability().reason or "Rozpoznawanie mowy jest niedostępne.")
        if self._muted:
            raise VoiceStateError(MICROPHONE_MUTED)
        if self.note.view()["state"] in {"recording", "transcribing"}:
            raise VoiceStateError("Notatka głosowa już jest nagrywana.")
        self.stop_session()  # also silences a reply that is being read, so it does not end up in the note
        with self._lock:
            self._monitor_suspended_reason = None
            self.note.begin()
            started = self._audio_input.active or self._audio_input.start()
        if self._live_input and not started:
            self.note.discard()
            self._sync_wake_monitor()
            raise VoiceStateError("Nie udało się uruchomić mikrofonu.")
        self._record_event("voice_note_started", "Rozpoczęto notatkę głosową (dźwięk tylko w pamięci)")
        return self.note.view()

    def _transcribe_note(self, wav: bytes) -> str:
        return self._hear(wav).transcript

    def discard_note(self) -> dict[str, Any]:
        if self.note.discard():
            self._sync_wake_monitor()
        return self.note.view()

    def _transcribe_wake(self, pcm: bytes) -> str:
        language = self.stt_language()
        if language == "auto":
            language = self._preferred_language()  # two words are too little to recognize a language
        options: dict[str, Any] = {"wake_prompt": WAKE_PROMPTS.get(language, WAKE_PROMPT)}
        if isinstance(self._stt_engine, FasterWhisperSTTEngine):
            options["fast_wake"] = self._load_settings().fast_wake_stt
        return self._stt_engine.transcribe(
            pcm16_to_wav(pcm),
            mime_type="audio/wav",
            language=language,
            **options,
        ).transcript

    def _on_standby_phrase(self, phrase: HeardPhrase) -> None:
        """Called on the recognition thread."""
        with self._lock:
            if self._session_active or self._standby_test or not self._standby_enabled:
                return
            self._standby_last = phrase
            wake = phrase.matched and self._monitor_suspended_reason is None
        if wake:
            try:
                self.trigger_wake("standby")
            except VoiceStateError:
                pass

    def _turn_standby_off(self) -> None:
        """Call with the lock held."""
        self._standby_enabled = False
        self._level_watchers.clear()
        self._standby.reset()
        if self._standby_test is not None:
            self._standby_test.set()
            self._standby_test = None

    def _end_idle_session(self) -> None:
        """Go back to standby when nobody spoke; a reply being read is not interrupted."""
        with self._lock:
            self._return_to_standby_at = None
            self._session_active = False
            self._session_id = None
            self._microphone_active = False
            self._segmenter.reset()
            self._state = "speaking" if self._speaking else "idle"
        self._record_event("voice_session_stopped", "Brak dalszych poleceń — powrót do trybu uśpienia")
        self._sync_wake_monitor()

    @property
    def microphone_muted(self) -> bool:
        return self._muted

    def set_microphone_muted(self, muted: bool) -> bool:
        """Close the microphone and open it again; what was listening before listens again afterwards.

        A reply that is being read goes on. Returns True when the state changed.
        """
        with self._lock:
            if self._muted == muted:
                return False
            self._muted = muted
            in_session = self._session_active
            if muted:
                self._microphone_active = False
                self._segmenter.reset()
                self._standby.reset()
                self._level_watchers.clear()
                if self._standby_test is not None:
                    self._standby_test.set()
                    self._standby_test = None
        if muted:
            self.note.discard()
            self._audio_input.stop()
            self._audio_input.release()
        elif in_session:
            started = bool(self._audio_input.start())
            with self._lock:
                self._ignore_audio_until = time.monotonic() + _ECHO_GUARD_SECONDS
                if self._session_active:
                    self._microphone_active = started
                    if self._return_to_standby_at is not None:
                        self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
        self._sync_wake_monitor()
        self._record_event("voice_microphone_muted", "Mikrofon wyciszony." if muted else "Mikrofon aktywny.")
        return True

    def play_microphone_sound(self, muted: bool) -> None:
        with self._lock:
            settings = self._load_settings()
            if settings.mic_sounds and not self._speaking and self._audio_output.device_available:
                self._play_sound(microphone_sound(muted), settings.volume)

    def play_timer_sound(self) -> float:
        """Returns how long the sound lasts; 0 when nothing was played."""
        with self._lock:
            if self._speaking or not self._audio_output.device_available:
                return 0.0
            sound = timer_sound()
            self._play_sound(sound, self._load_settings().volume)
            return len(sound) / 2 / _WAKE_SOUND_RATE

    def pause_listening(self) -> dict[str, Any]:
        """End the session and keep the microphone fully closed until the user resumes listening."""
        with self._lock:
            self._monitor_suspended_reason = "Nasłuch wstrzymany przez użytkownika."
            self._turn_standby_off()
        return self.stop_session()

    def _on_audio_chunk(self, pcm: bytes) -> None:
        """Handle one live microphone block (called on the capture worker thread)."""
        if self._level_watchers:
            self._microphone_meter.push(loudness(pcm))
            for watcher, read_at in list(self._level_watchers.items()):
                if time.monotonic() - read_at > _WATCHER_TIMEOUT_SECONDS:
                    self.unwatch_input_level(watcher)  # the caller vanished without closing the stream
        if self.note.recording:
            self._microphone_meter.push(loudness(pcm))
            self.note.feed(pcm)
            return
        with self._lock:
            if self._muted:
                return  # a block that was on its way when the microphone closed
            if self._standby_test is not None:
                self._test_audio.append(pcm)
                return
            barged_in = False
            if self._speaking:
                self._ignore_audio_until = time.monotonic() + _ECHO_GUARD_SECONDS
                if self._return_to_standby_at is not None:
                    self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
                spoken_over = self._hear_over_reply(pcm)
                if spoken_over is not None:
                    self._ignore_audio_until = 0.0
                    if not self._session_active:
                        self._session_active = True
                        self._session_id = str(uuid.uuid4())
                        self._microphone_active = True
                        if self._standby_enabled:
                            self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
                    self._segmenter.start_with(spoken_over)
                    self._over_reply = barged_in = True
            else:
                self._barge_in.reset()
            if not barged_in and time.monotonic() < self._ignore_audio_until:
                self._segmenter.reset()
                self._standby.reset()
                return
            session_id = self._session_id if self._session_active else None
            settings = self._cached_settings
            if settings is None:
                settings = self._cached_settings = self._load_settings()
            standby = self._standby_enabled
            suspended = self._monitor_suspended_reason is not None
            waited_enough = (
                self._return_to_standby_at is not None
                and time.monotonic() > self._return_to_standby_at
                and not self._segmenter.in_speech
            )

        if barged_in:
            self.interrupt()
            self._microphone_meter.push(loudness(pcm))
            return
        if session_id is None:
            if suspended:
                return
            source = self._detect_wake(pcm, settings)
            if source is not None:
                with self._lock:
                    self._ignore_audio_until = time.monotonic() + _ECHO_GUARD_SECONDS
                self.trigger_wake(source)
            elif standby:
                self._standby.feed(pcm)
            return

        if waited_enough:
            self._end_idle_session()
            return
        self._microphone_meter.push(loudness(pcm))
        utterance = self._segmenter.feed(pcm)
        if utterance is not None:
            self._transcribe_live(utterance, session_id)

    def _hear_over_reply(self, pcm: bytes) -> list[bytes] | None:
        """Sound of the user speaking over AETHER while the microphone is open. Call with the lock held."""
        can_listen = self._session_active and self._microphone_active
        if not can_listen and not (
            self._monitor_suspended_reason is None
            and self._audio_input.active
            and (self._standby_enabled or self._wake_monitor_active())
        ):
            return None
        meter = getattr(self._audio_output, "meter", None)
        return self._barge_in.feed(pcm, meter.read() if meter is not None else 0.0)

    def _is_own_voice(self, text: str, over_reply: bool) -> bool:
        recent = over_reply or time.monotonic() - self._speech_ended_at < _OWN_VOICE_SECONDS
        return recent and same_words(text, self._last_spoken_text or "")

    def _transcribe_live(self, pcm: bytes, session_id: str) -> None:
        with self._lock:
            if self._session_id != session_id:
                return
            self._state = "processing"
            over_reply, self._over_reply = self._over_reply, False
        text = ""
        error: str | None = None
        try:
            text = self._hear(pcm16_to_wav(pcm)).transcript
        except Exception as exc:
            error = str(exc)
        if self._is_own_voice(text, over_reply):
            text = ""
        with self._lock:
            if self._session_id != session_id:
                return  # stopped (e.g. Kill-Switch) while transcribing: drop the result
            if self._state == "processing":
                self._state = "listening"
            if error is not None:
                self._last_error = error
            if text:
                self._last_error = None
                self._last_transcript = text
                self._transcript_seq += 1
                if self._return_to_standby_at is not None:
                    self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
            finish = bool(text) and not self._load_settings().conversation_mode
        if finish:
            self.stop_session()

    def _detect_wake(
        self, pcm: bytes, settings: VoiceSettingsModel
    ) -> WakeSource | None:
        if not settings.voice_enabled:
            return None
        if settings.double_clap_enabled:
            self._clap_detector.set_sensitivity(settings.clap_sensitivity)
            if self._clap_detector.process_pcm16(pcm):
                return "double_clap"
        if settings.wake_word_enabled and self._own_wake_model() and self._wake_word_detector.detect_pcm16(
            pcm, sensitivity=settings.wake_word_sensitivity
        ):
            self._wake_word_detector.reset()
            return "wake_word"
        return None

    def interrupt(self) -> dict[str, Any]:
        """Immediately interrupt ongoing speech playback; stay listening in active Conversation Mode."""
        with self._lock:
            if self._active_speech is not None:
                self._active_speech.cancel()
                self._active_speech = None
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()
            if self._speaking:
                self._speech_ended_at = time.monotonic()
            self._speaking = False
            self._current_spoken_text = None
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
        wait: bool = True,
        language: str | None = None,
        voice_effect: str | None = None,
    ) -> dict[str, Any]:
        """Synthesize and play speech (or signal UI browser TTS fallback), returning to listening in Conversation Mode.

        With ``wait=False`` local playback runs in the background (poll ``speaking`` in the status);
        any previous speech is interrupted first.
        """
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

            available = self._tts_engine.capability().available and self._audio_output.device_available
            speech = self._new_speech(effective_voice, effective_rate, effective_vol)
            speech.language = language
            speech.effect = voice_effect
            if self._return_to_standby_at is not None:
                self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
            speech.feed(cleaned)
            speech.finish()
            self._state = "speaking"
            self._speaking = True

        started = False
        spoken = interrupted = fallback_to_browser_tts = False
        if not wait and available:
            self._run_in_background(speech)
            started = True
        else:
            spoken, interrupted, fallback_to_browser_tts = self._run_speech(speech)

        return {
            "started": started,
            "spoken": spoken,
            "interrupted": interrupted,
            "fallback_to_browser_tts": fallback_to_browser_tts,
            "text": cleaned,
            "voice_id": effective_voice,
            "speech_rate": round(effective_rate, 2),
            "volume": round(effective_vol, 2),
            "status": self.get_status(),
        }

    def open_reply(self, splitter: SentenceSplitter | None = None) -> SpokenReply | None:
        """Start speaking a reply that is still being generated; feed it text as it arrives.

        ``splitter`` decides what of the text is read; without it everything is.

        Returns None when nothing can be played here (the UI may then use the browser voice).
        """
        with self._lock:
            settings = self._load_settings()
            if not (
                settings.voice_enabled
                and self._tts_engine.capability().available
                and self._audio_output.device_available
            ):
                return None
            speech = self._new_speech(settings.default_voice_id, settings.speech_rate, settings.volume, splitter)
            if self._return_to_standby_at is not None:
                self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
        self._run_in_background(speech)
        return speech

    def _new_speech(
        self, voice_id: str, speech_rate: float, volume: float, splitter: SentenceSplitter | None = None
    ) -> SpokenReply:
        """Replace whatever is being spoken. Call with the lock held."""
        if self._active_cancel_event is not None:
            self._active_cancel_event.set()
        speech = SpokenReply(self, voice_id, speech_rate, volume, splitter)
        self._active_cancel_event = speech.cancel_event
        self._active_speech = speech
        self._speaking = False
        self._last_error = None
        self._last_played = None
        return speech

    def _speech_queued(self, speech: SpokenReply, text: str) -> None:
        with self._lock:
            if self._active_cancel_event is speech.cancel_event and not speech.cancel_event.is_set():
                self._state = "speaking"
                self._speaking = True
                self._last_spoken_text = text

    def _run_in_background(self, speech: SpokenReply) -> None:
        def run() -> None:
            try:
                self._run_speech(speech)
            except Exception:
                pass  # reported through last_error in the status

        threading.Thread(target=run, name="aether-tts", daemon=True).start()

    def _synthesize_ahead(self, speech: SpokenReply, ready: queue.Queue[tuple[str, _SynthesisSlot] | None]) -> None:
        """Prepare a few next sentences at once while the current one plays, so there are no gaps.

        The slots enter ``ready`` in reading order; its size limits how many sentences are in progress.
        """

        def put(item: tuple[str, _SynthesisSlot] | None) -> bool:
            while not speech.cancel_event.is_set():
                try:
                    ready.put(item, timeout=_QUEUE_POLL_SECONDS)
                    return True
                except queue.Full:
                    continue
            return False

        settings = self._load_settings()

        def language_of(sentence: str) -> str | None:
            """An answer in the other language, e.g. to a Polish question in the English interface, is read in it."""
            if speech.language:
                return speech.language
            found = detect_language(sentence)
            return found if found in {"pl", "en"} and found != self.language() else None

        def spoken_form(sentence: str) -> str:
            """Secrets are masked first: digits written out as words would no longer look like one."""
            if not settings.normalize_speech:
                return sentence
            language = language_of(sentence) or self.language()
            return normalize_for_speech(self._redact(sentence), language, settings.pronunciation_map) or sentence

        def synthesize(sentence: str, slot: _SynthesisSlot) -> None:
            SPEECH_CANCEL.set(speech.cancel_event)  # this thread has its own context
            SPEECH_LANGUAGE.set(language_of(sentence))
            try:
                slot.put(
                    self._tts_engine.synthesize(
                        spoken_form(sentence),
                        voice_id=speech.voice_id,
                        speech_rate=speech.speech_rate,
                        volume=speech.volume,
                    )
                )
            except Exception as exc:
                slot.put(exc)

        while not speech.cancel_event.is_set():
            try:
                sentence = speech.sentences.get(timeout=_QUEUE_POLL_SECONDS)
            except queue.Empty:
                continue
            if sentence is None:
                put(None)
                return
            slot: _SynthesisSlot = queue.Queue(maxsize=1)
            if put((sentence, slot)):
                threading.Thread(
                    target=synthesize, args=(sentence, slot), name="aether-tts-synth", daemon=True
                ).start()

    def _run_speech(self, speech: SpokenReply) -> tuple[bool, bool, bool]:
        """Play all sentences in order; returns (spoken, interrupted, fallback_to_browser_tts)."""
        cancel_event = speech.cancel_event
        self._apply_effect(speech.effect or self._load_settings().voice_effect)
        ready: queue.Queue[tuple[str, _SynthesisSlot] | None] = queue.Queue(maxsize=2)
        pending: tuple[str, _SynthesisSlot] | None = None
        threading.Thread(
            target=self._synthesize_ahead, args=(speech, ready), name="aether-tts-queue", daemon=True
        ).start()
        spoken = False
        try:
            while True:
                if cancel_event.is_set():
                    return False, True, False
                try:
                    if pending is None:
                        pending = ready.get(timeout=_QUEUE_POLL_SECONDS)
                        if pending is None:
                            return spoken, False, False
                    sentence, slot = pending
                    result = slot.get(timeout=_QUEUE_POLL_SECONDS)
                except queue.Empty:
                    continue
                pending = None
                if cancel_event.is_set():
                    return False, True, False
                if isinstance(result, Exception):
                    raise result
                if not (result.synthesized and result.audio_bytes and self._audio_output.device_available):
                    with self._lock:
                        self._last_error = self._last_error or "Żaden głos na tym komputerze nie jest teraz dostępny."
                    return spoken, False, not spoken
                with self._lock:
                    volume = speech.volume
                    if self._active_speech is speech:
                        self._last_played = (result.engine, result.voice_id)
                        self._current_spoken_text = sentence
                completed = self._audio_output.play(
                    result.audio_bytes,
                    sample_rate=result.sample_rate or 22050,
                    volume=volume,
                    cancel_event=cancel_event,
                )
                if cancel_event.is_set():
                    return False, True, False
                if not completed:
                    with self._lock:
                        self._last_error = (
                            getattr(self._audio_output, "last_error", None)
                            or "Odtwarzanie mowy nie powiodło się."
                        )
                        _logger.warning("%s", self._last_error)
                    return spoken, False, not spoken
                spoken = True
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            _logger.warning("Synteza mowy (%s): %s: %s", speech.voice_id, type(exc).__name__, exc)
            raise
        finally:
            cancel_event.set()  # stops the synthesis thread and ignores text that arrives later
            with self._lock:
                # A newer utterance may already own the speaking state.
                if self._active_cancel_event is cancel_event:
                    self._active_cancel_event = None
                    if self._active_speech is speech:
                        self._active_speech = None
                    if self._speaking:
                        self._speech_ended_at = time.monotonic()
                        if not self._over_reply:
                            self._ignore_audio_until = max(
                                self._ignore_audio_until, self._speech_ended_at + _ECHO_GUARD_SECONDS
                            )
                    self._speaking = False
                    self._current_spoken_text = None
                    keep_listening = self._session_active and self._load_settings().conversation_mode
                    self._state = "listening" if keep_listening else "idle"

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
                stt_res = self._hear(audio_bytes, mime_type)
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

    def trigger_wake(self, source: WakeSource) -> dict[str, Any]:
        """Handle a local wake phrase, Wake Word or Double Clap by entering listening mode."""
        with self._lock:
            settings = self._load_settings()
            if not settings.voice_enabled:
                raise VoiceStateError("Tryb głosowy jest wyłączony w Ustawieniach.")
            if source == "wake_word" and not settings.wake_word_enabled:
                raise VoiceStateError("Lokalny Wake Word jest wyłączony w Ustawieniach.")
            if source == "double_clap" and not settings.double_clap_enabled:
                raise VoiceStateError("Detektor podwójnego klaśnięcia jest wyłączony w Ustawieniach.")

            if source == "standby" and not self._standby_enabled:
                raise VoiceStateError("Tryb uśpienia jest wyłączony.")

            self._wake_event_seq += 1
            self._last_wake_event = WakeEventRecord(
                seq=self._wake_event_seq,
                source=source,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
            status_payload = self.start_session()
            if source == "standby":
                self._return_to_standby_at = time.monotonic() + STANDBY_COMMAND_SECONDS
                self._play_wake_sound(settings.volume)

        self._record_event(
            "voice_wake_triggered",
            f"Lokalne wybudzenie głosowe ({source}) — przejście Orba w stan listening.",
        )
        return status_payload

    def _play_wake_sound(self, volume: float) -> None:
        """Call with the lock held."""
        self._play_sound(wake_sound(), volume)

    def _play_sound(self, sound: bytes, volume: float) -> None:
        """Call with the lock held. Plays in the background; the microphone ignores it."""
        seconds = len(sound) / 2 / _WAKE_SOUND_RATE
        self._ignore_audio_until = time.monotonic() + seconds + _ECHO_GUARD_SECONDS

        def play() -> None:
            try:
                self._audio_output.play(sound, sample_rate=_WAKE_SOUND_RATE, volume=volume * _WAKE_SOUND_LEVEL)
            except Exception:
                pass

        threading.Thread(target=play, name="aether-sound", daemon=True).start()

    def process_wake_audio_chunk(self, pcm16_bytes: bytes) -> dict[str, Any]:
        """Evaluate a local 16 kHz mono PCM16 audio chunk against enabled CPU detectors (0 MB VRAM)."""
        source = self._detect_wake(pcm16_bytes, self._load_settings())
        if source is None:
            return {"triggered": False, "source": None, "status": self.get_status()}
        return {"triggered": True, "source": source, "status": self.trigger_wake(source)}

    def emergency_stop(self) -> None:
        """Immediate stop invoked by Global Kill-Switch (Ctrl+Alt+F9)."""
        with self._lock:
            self._monitor_suspended_reason = (
                "Nasłuch wstrzymany przez Kill-Switch. Włącz ponownie tryb uśpienia, Wake Word / Double Clap "
                "lub mikrofon."
            )
            self._turn_standby_off()
        self.stop_session()
        self._clap_detector.reset()
        self._wake_word_detector.reset()

    def shutdown(self) -> None:
        """Called during backend lifespan shutdown to guarantee microphone & audio cleanup."""
        self._closed.set()
        self.emergency_stop()


ConversationController = VoiceEngine
