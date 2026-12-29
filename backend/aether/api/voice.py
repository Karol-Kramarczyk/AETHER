"""FastAPI router for Stage 8 Voice Engine (push-to-talk, Conversation Mode, STT/TTS, interrupt)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from aether.api.security import require_session_token
from aether.voice.controller import VoiceEngine, VoiceStateError
from aether.voice.stt import STTUnavailableError

router = APIRouter(
    prefix="/api/v1/voice",
    dependencies=[Depends(require_session_token)],
)


class UpdateVoiceSettingsRequest(BaseModel):
    """Payload for updating non-secret Voice Engine preferences."""

    voice_enabled: bool | None = None
    default_voice_id: str | None = Field(default=None, min_length=1, max_length=80)
    speech_rate: float | None = Field(default=None, ge=0.5, le=2.0)
    volume: float | None = Field(default=None, ge=0.0, le=1.0)
    conversation_mode: bool | None = None
    push_to_talk_shortcut: str | None = Field(default=None, min_length=1, max_length=64)
    wake_word_enabled: bool | None = None
    wake_word_sensitivity: float | None = Field(default=None, ge=0.1, le=1.0)
    double_clap_enabled: bool | None = None
    clap_sensitivity: float | None = Field(default=None, ge=0.1, le=1.0)


class WakeCheckRequest(BaseModel):
    """Payload for feeding a local 16 kHz PCM16 audio chunk into CPU Wake Word / Double Clap detectors."""

    audio_pcm16_base64: str = Field(..., min_length=2, max_length=4_000_000)


class VoiceSpeakRequest(BaseModel):
    """Payload to synthesize and play a spoken assistant reply."""

    text: str = Field(..., min_length=1, max_length=4000)
    voice_id: str | None = Field(default=None, min_length=1, max_length=80)
    speech_rate: float | None = Field(default=None, ge=0.5, le=2.0)
    volume: float | None = Field(default=None, ge=0.0, le=1.0)


class VoiceUtteranceRequest(BaseModel):
    """Payload carrying either captured base64 audio or a client-side transcript during an active session."""

    transcript: str | None = Field(default=None, max_length=8000)
    audio_base64: str | None = Field(default=None, max_length=14_000_000)
    mime_type: str = Field(default="audio/wav", min_length=3, max_length=64)


def _get_voice_engine(request: Request) -> VoiceEngine:
    return request.app.state.voice_engine


@router.get("/status")
def get_voice_status(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Return current Voice Engine session state, settings, voices, and honest hardware readiness."""
    return engine.get_status()


@router.post("/settings")
def update_voice_settings(
    payload: UpdateVoiceSettingsRequest,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Persist updated Voice Engine settings; disabling voice stops active sessions and releases mic."""
    try:
        return engine.update_settings(
            voice_enabled=payload.voice_enabled,
            default_voice_id=payload.default_voice_id,
            speech_rate=payload.speech_rate,
            volume=payload.volume,
            conversation_mode=payload.conversation_mode,
            push_to_talk_shortcut=payload.push_to_talk_shortcut,
            wake_word_enabled=payload.wake_word_enabled,
            wake_word_sensitivity=payload.wake_word_sensitivity,
            double_clap_enabled=payload.double_clap_enabled,
            clap_sensitivity=payload.clap_sensitivity,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/wake-check")
def check_wake_audio_chunk(
    payload: WakeCheckRequest,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Process a local 16 kHz mono PCM16 chunk with CPU Wake Word / Double Clap detectors."""
    import base64
    import binascii

    try:
        pcm_bytes = base64.b64decode(payload.audio_pcm16_base64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Nieprawidłowe kodowanie base64 danych audio_pcm16_base64.",
        ) from exc
    return engine.process_wake_audio_chunk(pcm_bytes)


@router.post("/session/start")
def start_voice_session(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Start an explicit push-to-talk voice session (microphone activates only now)."""
    try:
        return engine.start_session()
    except VoiceStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/session/stop")
def stop_voice_session(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Stop the active voice session and immediately release microphone & audio output resources."""
    return engine.stop_session()


@router.post("/interrupt")
def interrupt_voice_playback(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Immediately interrupt active speech synthesis/playback."""
    return engine.interrupt()


@router.post("/speak")
def speak_text(
    payload: VoiceSpeakRequest,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Speak text using configured voice, speech rate, and volume (or signal browser TTS fallback)."""
    try:
        return engine.speak(
            payload.text,
            voice_id=payload.voice_id,
            speech_rate=payload.speech_rate,
            volume=payload.volume,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/wake-check")
def check_wake_audio_chunk(
    payload: WakeCheckRequest,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Process a local 16 kHz mono PCM16 chunk with CPU Wake Word / Double Clap detectors."""
    import base64
    import binascii

    try:
        pcm_bytes = base64.b64decode(payload.audio_pcm16_base64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Nieprawidłowe kodowanie base64 danych audio_pcm16_base64.",
        ) from exc
    return engine.process_wake_audio_chunk(pcm_bytes)


@router.post("/utterance")
def process_voice_utterance(
    payload: VoiceUtteranceRequest,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Process a user utterance via STT or transcript during an active push-to-talk session."""
    try:
        return engine.process_utterance(
            transcript=payload.transcript,
            audio_base64=payload.audio_base64,
            mime_type=payload.mime_type,
        )
    except VoiceStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except STTUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/wake-check")
def check_wake_audio_chunk(
    payload: WakeCheckRequest,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Process a local 16 kHz mono PCM16 chunk with CPU Wake Word / Double Clap detectors."""
    import base64
    import binascii

    try:
        pcm_bytes = base64.b64decode(payload.audio_pcm16_base64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Nieprawidłowe kodowanie base64 danych audio_pcm16_base64.",
        ) from exc
    return engine.process_wake_audio_chunk(pcm_bytes)
