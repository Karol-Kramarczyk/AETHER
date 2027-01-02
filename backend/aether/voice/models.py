"""Typed Pydantic models for the Stage 8 Voice Engine."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.voice.dsp import VoiceEffect

VoiceState = Literal["idle", "listening", "processing", "speaking"]
# "app" follows the interface; "auto" recognizes Polish and English.
SttLanguage = Literal["app", "pl", "en", "auto"]


class VoiceProfile(BaseModel):
    """Describes a selectable synthetic voice profile."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=120)
    language: str = Field(..., min_length=2, max_length=20)
    engine: str = Field(..., min_length=1, max_length=60)
    available: bool = True
    online: bool = Field(default=False, description="Spoken text is sent to an external service.")


class VoiceEngineCapability(BaseModel):
    """Honest readiness report for an STT or TTS engine."""

    model_config = ConfigDict(extra="forbid")

    name: str
    available: bool
    reason: str | None = None


class VoiceSettingsModel(BaseModel):
    """User-configurable non-secret Voice Engine preferences."""

    model_config = ConfigDict(extra="forbid")

    voice_enabled: bool = True
    default_voice_id: str = "supertonic:M1"
    speech_rate: float = Field(default=1.0, ge=0.5, le=2.0)
    volume: float = Field(default=0.85, ge=0.0, le=1.0)
    conversation_mode: bool = True
    push_to_talk_shortcut: str = Field(default="Ctrl+Shift+Space", min_length=1, max_length=64)
    wake_word_enabled: bool = False
    wake_word_sensitivity: float = Field(default=0.55, ge=0.1, le=1.0)
    wake_alias_enabled: bool = True
    double_clap_enabled: bool = False
    clap_sensitivity: float = Field(default=0.6, ge=0.1, le=1.0)
    auto_speak_replies: bool = False
    standby_autostart: bool = False
    voice_effect: VoiceEffect = "aether_ai"
    input_device: str | None = Field(default=None, max_length=200, description="None follows the Windows default.")
    mic_sounds: bool = True
    normalize_speech: bool = True
    pronunciation_map: dict[str, str] = Field(default_factory=dict)
    stt_language: SttLanguage = "app"
    fast_wake_stt: bool = True


class StandbyStatus(BaseModel):
    """Local "Hej AETHER" listener; the last phrase is kept only in memory."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    listening: bool = False
    testing: bool = False
    available: bool = False
    reason: str | None = None
    last_phrase: str | None = None
    last_matched: bool | None = None
    last_heard_at: str | None = None


class StandbyTestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heard: str | None
    matched: bool
    message: str
    # Loudest moment of the recording, on the same 0–1 scale as the live meter.
    level: float = 0.0
    device: str | None = None
    # Exactly what ordinary dictation would have written down, and in which language.
    transcript: str | None = None
    language: str | None = None


class SttStatus(BaseModel):
    """What recognizes speech now, for the diagnostics in Settings."""

    model_config = ConfigDict(extra="ignore")

    engine: str
    model: str | None = None
    compute_type: str | None = None
    beam_size: int | None = None
    wake_model: str | None = None
    wake_beam_size: int | None = None
    wake_ready: bool = False
    fast_wake_stt: bool = True
    installed: bool = True
    ready: bool = True
    size_mb: int | None = None
    downloading: bool = False
    percent: int | None = None
    error: str | None = None
    language: Literal["pl", "en", "auto"] = "pl"
    last_language: str | None = None
    sample_rate: int | None = None


class WakeEventRecord(BaseModel):
    """Emitted when local Wake Word or Double Clap triggers listening mode."""

    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=1)
    source: Literal["wake_word", "double_clap", "push_to_talk", "standby"]
    timestamp: str


class STTResult(BaseModel):
    """Structured Speech-to-Text transcription result."""

    model_config = ConfigDict(extra="forbid")

    transcript: str
    engine: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    language: str | None = None


class TTSResult(BaseModel):
    """Structured Text-to-Speech synthesis outcome."""

    model_config = ConfigDict(extra="forbid")

    text: str
    voice_id: str
    speech_rate: float = Field(..., ge=0.5, le=2.0)
    volume: float = Field(..., ge=0.0, le=1.0)
    engine: str
    synthesized: bool
    fallback_to_browser_tts: bool
    sample_rate: int | None = None
    audio_bytes: bytes | None = Field(default=None, exclude=True)


class VoiceStatusResponse(BaseModel):
    """Complete runtime status of the Voice Engine (README.md §7 & §16.5)."""

    model_config = ConfigDict(extra="forbid")

    state: VoiceState
    session_active: bool
    session_id: str | None = None
    microphone_active: bool
    microphone_muted: bool = False
    speaking: bool
    conversation_mode: bool
    wake_word_enabled: bool = False
    double_clap_enabled: bool = False
    wake_word_engine: VoiceEngineCapability | None = None
    last_wake_event: WakeEventRecord | None = None
    audio_input_available: bool
    audio_output_available: bool
    stt_engine: VoiceEngineCapability
    stt: SttStatus | None = None
    tts_engine: VoiceEngineCapability
    settings: VoiceSettingsModel
    voices: list[VoiceProfile]
    last_transcript: str | None = None
    last_spoken_text: str | None = None
    current_spoken_text: str | None = None
    last_engine: str | None = Field(default=None, description="Engine heard in the latest speech; a fallback included.")
    last_voice_id: str | None = None
    last_error: str | None = None
    transcript_seq: int = Field(default=0, ge=0)
    live_microphone: bool = False
    wake_monitor_active: bool = False
    wake_monitor_reason: str | None = None
    standby: StandbyStatus = Field(default_factory=StandbyStatus)
    audio_input_device: str | None = None
    audio_input_reason: str | None = None
    audio_output_device: str | None = None
    audio_output_reason: str | None = None
