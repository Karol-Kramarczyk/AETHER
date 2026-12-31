"""FastAPI router for Stage 8 Voice Engine (push-to-talk, Conversation Mode, STT/TTS, interrupt)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from aether.ai.protocol import spoken_report
from aether.api.security import require_session_token
from aether.voice.cloud_tts import ELEVENLABS_API_KEY_SECRET, CloudTTSError
from aether.voice.controller import VoiceEngine, VoiceStateError
from aether.voice.dsp import VoiceEffect
from aether.voice.models import SttLanguage
from aether.voice.microphone import MicrophoneSwitch
from aether.voice.stt import STTUnavailableError
from aether.voice.tts_router import TTSRouter
from aether.voice.xtts_local import Language as XttsLanguage
from aether.voice.xtts_local import XttsLocalTTS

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
    wake_alias_enabled: bool | None = None
    double_clap_enabled: bool | None = None
    clap_sensitivity: float | None = Field(default=None, ge=0.1, le=1.0)
    auto_speak_replies: bool | None = None
    standby_autostart: bool | None = None
    voice_effect: VoiceEffect | None = None
    input_device: str | None = Field(default=None, max_length=200, description='"" = Windows default')
    mic_sounds: bool | None = None
    normalize_speech: bool | None = None
    pronunciation_map: dict[str, str] | None = Field(default=None, max_length=200)
    stt_language: SttLanguage | None = None
    fast_wake_stt: bool | None = None


class StandbyRequest(BaseModel):
    """Turn "Hej AETHER" listening on or off; null flips the current state (tray and Orb menu)."""

    enabled: bool | None = None


class MicrophoneMuteRequest(BaseModel):
    muted: bool


class WakeCheckRequest(BaseModel):
    """Payload for feeding a local 16 kHz PCM16 audio chunk into CPU Wake Word / Double Clap detectors."""

    audio_pcm16_base64: str = Field(..., min_length=2, max_length=4_000_000)


class VoiceSpeakRequest(BaseModel):
    """Payload to synthesize and play a spoken assistant reply."""

    text: str = Field(..., min_length=1, max_length=4000)
    voice_id: str | None = Field(default=None, min_length=1, max_length=80)
    speech_rate: float | None = Field(default=None, ge=0.5, le=2.0)
    volume: float | None = Field(default=None, ge=0.0, le=1.0)
    wait: bool = True
    # Only for this text; the saved settings do not change.
    language: Literal["pl", "en"] | None = None
    voice_effect: VoiceEffect | None = None
    # An answer read by itself, not at the user's request: in the Protocol manner only a short report of it.
    reply: bool = False


class VoiceUtteranceRequest(BaseModel):
    """Payload carrying either captured base64 audio or a client-side transcript during an active session."""

    transcript: str | None = Field(default=None, max_length=8000)
    audio_base64: str | None = Field(default=None, max_length=14_000_000)
    mime_type: str = Field(default="audio/wav", min_length=3, max_length=64)


def _get_voice_engine(request: Request) -> VoiceEngine:
    return request.app.state.voice_engine


def _get_microphone(request: Request) -> MicrophoneSwitch:
    return request.app.state.microphone


@router.get("/mic/state")
def get_microphone_state(microphone: MicrophoneSwitch = Depends(_get_microphone)) -> dict[str, Any]:
    """The one state shared by Windows and AETHER."""
    return microphone.state()


@router.post("/mic/toggle")
def toggle_microphone(microphone: MicrophoneSwitch = Depends(_get_microphone)) -> dict[str, Any]:
    """The user's own switch (button, global shortcut); no AI tool leads here."""
    return microphone.toggle()


@router.post("/mic/mute")
def mute_microphone(
    payload: MicrophoneMuteRequest, microphone: MicrophoneSwitch = Depends(_get_microphone)
) -> dict[str, Any]:
    return microphone.set(payload.muted)


@router.get("/status")
def get_voice_status(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Return current Voice Engine session state, settings, voices, and honest hardware readiness."""
    return engine.get_status()


@router.get("/note")
def get_voice_note(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """State of the dictated note; the text is kept in memory only."""
    return engine.note.view()


@router.post("/note/start")
def start_voice_note(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    try:
        return engine.start_note()
    except VoiceStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/note/stop")
def stop_voice_note(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """End the recording and transcribe it locally in the background."""
    engine.note.finish()
    return engine.note.view()


@router.delete("/note")
def discard_voice_note(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    return engine.discard_note()


_LEVEL_INTERVAL_SECONDS = 0.06
_LEVEL_IDLE_SECONDS = 2.0


@router.post("/level/stream")
def stream_audio_level(engine: VoiceEngine = Depends(_get_voice_engine)) -> StreamingResponse:
    """Loudness about 16 times a second while AETHER speaks or listens; ends by itself when it goes quiet."""

    async def events() -> AsyncIterator[str]:
        idle, last = 0.0, None
        while idle < _LEVEL_IDLE_SECONDS:
            state, level = engine.audio_level()
            idle = idle + _LEVEL_INTERVAL_SECONDS if state == "idle" else 0.0
            if (state, level) != last:
                last = (state, level)
                yield f"data: {json.dumps({'state': state, 'level': level})}\n\n"
            await asyncio.sleep(_LEVEL_INTERVAL_SECONDS)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


_INPUT_LEVEL_MAX_SECONDS = 120.0


@router.get("/input-devices")
def list_input_devices(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Microphones available now, including ones plugged in after AETHER started."""
    return {"devices": engine.input_devices(rescan=True)}


@router.post("/input-level/stream")
def stream_input_level(engine: VoiceEngine = Depends(_get_voice_engine)) -> StreamingResponse:
    """Live microphone meter for Settings; the microphone closes when the caller disconnects."""
    try:
        watcher = engine.watch_input_level()
    except VoiceStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    async def events() -> AsyncIterator[str]:
        try:
            for _ in range(int(_INPUT_LEVEL_MAX_SECONDS / _LEVEL_INTERVAL_SECONDS)):
                reading = engine.input_level(watcher)
                if reading is None:
                    return
                yield f"data: {json.dumps(reading)}\n\n"
                await asyncio.sleep(_LEVEL_INTERVAL_SECONDS)
        finally:
            engine.unwatch_input_level(watcher)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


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
            wake_alias_enabled=payload.wake_alias_enabled,
            double_clap_enabled=payload.double_clap_enabled,
            clap_sensitivity=payload.clap_sensitivity,
            auto_speak_replies=payload.auto_speak_replies,
            standby_autostart=payload.standby_autostart,
            voice_effect=payload.voice_effect,
            input_device=payload.input_device,
            mic_sounds=payload.mic_sounds,
            normalize_speech=payload.normalize_speech,
            pronunciation_map=payload.pronunciation_map,
            stt_language=payload.stt_language,
            fast_wake_stt=payload.fast_wake_stt,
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


@router.post("/stt/download")
def download_speech_model(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Start downloading the speech recognition model (about 490 MB); poll GET /status for progress."""
    try:
        engine.download_speech_model()
    except VoiceStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return engine.get_status()


class TTSConfigRequest(BaseModel):
    """Speech engine settings; the key is stored in the SecretStore and never returned."""

    gemini_tts_model: str | None = Field(default=None, max_length=120)
    elevenlabs_api_key: str | None = Field(default=None, max_length=512)
    clear_elevenlabs_api_key: bool = False
    elevenlabs_voice_id: str | None = Field(default=None, max_length=64)


class XttsConfigRequest(BaseModel):
    """Settings of the user's own voice server on this computer."""

    url: str | None = Field(default=None, max_length=100)
    language: XttsLanguage | None = None
    voice: str | None = Field(default=None, max_length=120)


class PiperDownloadRequest(BaseModel):
    voice: str = Field(..., min_length=1, max_length=80)


def _get_tts(request: Request) -> TTSRouter:
    engine = request.app.state.voice_engine.tts_engine
    if not isinstance(engine, TTSRouter):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Silniki głosu nie są dostępne.")
    return engine


def _tts_overview(tts: TTSRouter, message: str | None = None) -> dict[str, Any]:
    return {
        "engines": [engine.model_dump() for engine in tts.engines()],
        "supertonic": tts.supertonic.status() if tts.supertonic else None,
        "gemini": {
            "key_configured": tts.gemini.has_key(),
            "model": tts.gemini.model(),
            "models": tts.gemini.known_models(),
        },
        "elevenlabs": {
            "key_configured": tts.elevenlabs.has_key(),
            "voice_id": tts.elevenlabs.voice_id(),
            "voice_count": len(tts.elevenlabs.known_voices()),
        },
        "piper": {"installed": tts.piper.package_installed(), "voices": tts.piper.catalog()},
        "message": message,
    }


@router.get("/tts")
def get_tts_engines(tts: TTSRouter = Depends(_get_tts)) -> dict[str, Any]:
    """Return every speech engine with its privacy label and readiness."""
    return _tts_overview(tts)


@router.post("/tts/config")
def update_tts_config(
    payload: TTSConfigRequest, request: Request, tts: TTSRouter = Depends(_get_tts)
) -> dict[str, Any]:
    secrets = request.app.state.secret_store
    try:
        if payload.gemini_tts_model is not None:
            tts.gemini.set_model(payload.gemini_tts_model)
            tts.retry_now("gemini")
        if payload.elevenlabs_voice_id is not None:
            tts.elevenlabs.set_voice_id(payload.elevenlabs_voice_id)
        if payload.clear_elevenlabs_api_key:
            secrets.delete_secret(ELEVENLABS_API_KEY_SECRET)
        elif payload.elevenlabs_api_key and payload.elevenlabs_api_key.strip():
            secrets.set_secret(ELEVENLABS_API_KEY_SECRET, payload.elevenlabs_api_key)
        tts.retry_now("elevenlabs")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return _tts_overview(tts, "Zapisano.")


@router.post("/tts/gemini/models")
def discover_gemini_tts_models(tts: TTSRouter = Depends(_get_tts)) -> dict[str, Any]:
    """Ask the Gemini API which speech models the saved key can use."""
    try:
        models = tts.gemini.discover_models()
    except CloudTTSError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    tts.retry_now("gemini")
    return _tts_overview(
        tts, f"Dostępne modele TTS: {len(models)}." if models else "To konto nie ma żadnego modelu TTS."
    )


@router.post("/tts/elevenlabs/voices")
def discover_elevenlabs_voices(tts: TTSRouter = Depends(_get_tts)) -> dict[str, Any]:
    try:
        voices = tts.elevenlabs.discover_voices()
    except CloudTTSError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    tts.retry_now("elevenlabs")
    return _tts_overview(tts, f"Pobrano głosy z konta: {len(voices)}.")


@router.post("/tts/supertonic/download")
def download_supertonic(tts: TTSRouter = Depends(_get_tts)) -> dict[str, Any]:
    """Start downloading the free default voice (about 400 MB); poll GET /tts for progress."""
    if tts.supertonic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Głos Supertonic nie jest dostępny.")
    try:
        tts.supertonic.start_download()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    tts.retry_now(tts.supertonic.id)
    return _tts_overview(tts)


@router.post("/tts/piper/download")
def download_piper_voice(payload: PiperDownloadRequest, tts: TTSRouter = Depends(_get_tts)) -> dict[str, Any]:
    """Start downloading one offline voice (about 60 MB); poll GET /tts for progress."""
    try:
        tts.piper.start_download(payload.voice)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return _tts_overview(tts)


def _get_xtts(tts: TTSRouter = Depends(_get_tts)) -> XttsLocalTTS:
    if tts.xtts is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lokalny klon głosu nie jest dostępny.")
    return tts.xtts


def _xtts_status(tts: TTSRouter, xtts: XttsLocalTTS, engine: VoiceEngine) -> dict[str, Any]:
    found = xtts.status()
    if found["online"]:
        tts.retry_now(xtts.id)  # the server was started after a failure
        if not found["model_loaded"] and engine.uses_voice(xtts.voice_id):
            xtts.warm_up()
    return found


@router.get("/tts/xtts")
def get_xtts(
    tts: TTSRouter = Depends(_get_tts),
    xtts: XttsLocalTTS = Depends(_get_xtts),
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Settings and state of the local clone; ``online: false`` only means that the user has not started it."""
    return _xtts_status(tts, xtts, engine)


@router.post("/tts/xtts")
def update_xtts(
    payload: XttsConfigRequest,
    tts: TTSRouter = Depends(_get_tts),
    xtts: XttsLocalTTS = Depends(_get_xtts),
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    try:
        xtts.configure(url=payload.url, language=payload.language, voice=payload.voice)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    tts.retry_now(xtts.id)
    return _xtts_status(tts, xtts, engine)


@router.post("/pause-listening")
def pause_listening(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Stop the session and keep the microphone closed (also for wake detection) until resumed."""
    return engine.pause_listening()


@router.post("/standby")
def set_standby(payload: StandbyRequest, engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Switch the local "Hej AETHER" listener for this run of the backend."""
    enabled = not engine.standby_enabled if payload.enabled is None else payload.enabled
    try:
        return engine.set_standby(enabled)
    except VoiceStateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/standby/test")
def test_standby(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Record 3 s and report whether it would wake AETHER."""
    try:
        return engine.test_standby()
    except VoiceStateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/interrupt")
def interrupt_voice_playback(engine: VoiceEngine = Depends(_get_voice_engine)) -> dict[str, Any]:
    """Immediately interrupt active speech synthesis/playback."""
    return engine.interrupt()


@router.post("/speak")
def speak_text(
    payload: VoiceSpeakRequest,
    request: Request,
    engine: VoiceEngine = Depends(_get_voice_engine),
) -> dict[str, Any]:
    """Speak text using configured voice, speech rate, and volume (or signal browser TTS fallback)."""
    ai = request.app.state.ai_engine
    formal = payload.reply and ai.get_persona_mode() == "protocol"
    text = spoken_report(payload.text, english=ai.language() == "en") if formal else payload.text
    try:
        return engine.speak(
            text,
            voice_id=payload.voice_id,
            speech_rate=payload.speech_rate,
            volume=payload.volume,
            wait=payload.wait,
            language=payload.language,
            voice_effect=payload.voice_effect,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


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
