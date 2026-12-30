"""Sends each sentence to the engine of the chosen voice and falls back to a local voice."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from aether.voice.cloud_tts import CloudTTS, CloudTTSError, ElevenLabsTTS, GeminiTTS, change_tempo
from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile
from aether.voice.neural_tts import ENGINE_NAME as EDGE_ENGINE
from aether.voice.neural_tts import NEURAL_SAMPLE_RATE, NeuralTTSEngine
from aether.voice.piper_tts_engine import PiperTTS
from aether.voice.tts import SpeechCancelled, TTSEngine
from aether.voice.xtts_local import XttsLocalTTS

_logger = logging.getLogger("aether.voice.tts_router")
_LOCAL_VOICE = "pl-PL-aether-calm"

EnginePrivacy = Literal["offline", "cloud"]


class TTSEngineInfo(BaseModel):
    """One row of Settings -> Głos i Audio."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    privacy: EnginePrivacy
    ready: bool
    detail: str


class TTSRouter:
    """TTSEngine with several engines behind it; ``base`` provides Edge and Windows voices."""

    def __init__(
        self,
        *,
        base: TTSEngine | None = None,
        gemini: GeminiTTS | None = None,
        elevenlabs: ElevenLabsTTS | None = None,
        piper: PiperTTS | None = None,
        xtts: XttsLocalTTS | None = None,
    ) -> None:
        self._base: TTSEngine = base or NeuralTTSEngine()
        self.gemini = gemini
        self.elevenlabs = elevenlabs
        self.piper = piper
        self.xtts = xtts
        self._cloud: dict[str, CloudTTS] = {engine.id: engine for engine in (gemini, elevenlabs) if engine}
        self._lock = threading.Lock()
        self._paused: dict[str, tuple[float, str]] = {}
        self.on_fallback: Callable[[str], None] = lambda _text: None

    @property
    def base(self) -> TTSEngine:
        return self._base

    @property
    def name(self) -> str:
        return self._base.name

    def capability(self) -> VoiceEngineCapability:
        base = self._base.capability()
        if base.available or not self.piper or not self.piper.first_installed():
            return base
        return VoiceEngineCapability(name=self.piper.id, available=True, reason="Lokalny głos Piper (bez internetu).")

    def list_voices(self) -> list[VoiceProfile]:
        voices = self._base.list_voices()
        for engine in (self.piper, self.xtts, self.gemini, self.elevenlabs):
            if engine:
                voices += engine.voices()
        return voices

    def problem(self, engine_id: str) -> str | None:
        """Why the engine is skipped right now, if it is."""
        with self._lock:
            until, reason = self._paused.get(engine_id, (0.0, ""))
        return reason if time.monotonic() < until else None

    def retry_now(self, engine_id: str) -> None:
        """Forget earlier failures, e.g. after the key or model was changed."""
        with self._lock:
            self._paused.pop(engine_id, None)

    def engines(self) -> list[TTSEngineInfo]:
        voices = self._base.list_voices()
        windows = [voice for voice in voices if voice.engine == "windows-sapi"]
        rows = [
            TTSEngineInfo(
                id="sapi",
                name="Windows SAPI5",
                privacy="offline",
                ready=bool(windows),
                detail=", ".join(v.name.split(" (")[0] for v in windows) or "Brak polskiego głosu Windows.",
            )
        ]
        if self.piper:
            ready = [voice["name"] for voice in self.piper.catalog() if voice["installed"]]
            installed = self.piper.package_installed()
            rows.append(
                TTSEngineInfo(
                    id="piper",
                    name="Piper",
                    privacy="offline",
                    ready=installed and bool(ready),
                    detail=", ".join(ready)
                    if ready
                    else ("Pobierz głos poniżej." if installed else "Pakiet piper-tts nie jest zainstalowany."),
                )
            )
        edge = any(voice.engine == EDGE_ENGINE and voice.available for voice in voices)
        rows.append(
            TTSEngineInfo(
                id="edge",
                name="Microsoft Edge (Marek, Zofia)",
                privacy="cloud",
                ready=edge,
                detail="Bez klucza API." if edge else "Pakiet edge-tts nie jest zainstalowany.",
            )
        )
        for engine in self._cloud.values():
            problem = self.problem(engine.id)
            detail = problem or ("Gotowy." if engine.configured() else engine.missing())
            if engine is self.gemini and engine.configured() and not problem:
                detail = f"Model: {self.gemini.model()}."
            rows.append(
                TTSEngineInfo(
                    id=engine.id,
                    name=engine.label,
                    privacy="cloud",
                    ready=engine.configured() and problem is None,
                    detail=detail,
                )
            )
        return rows

    def _result(self, text: str, voice_id: str, rate: float, volume: float, **audio: Any) -> TTSResult:
        return TTSResult(
            text=text,
            voice_id=voice_id,
            speech_rate=rate,
            volume=volume,
            synthesized=True,
            fallback_to_browser_tts=False,
            **audio,
        )

    def synthesize(self, text: str, *, voice_id: str, speech_rate: float, volume: float) -> TTSResult:
        if not text.strip():
            raise ValueError("Tekst do syntezy mowy nie może być pusty.")
        engine_id, separator, voice = voice_id.partition(":")
        if not separator:
            return self._base.synthesize(text, voice_id=voice_id, speech_rate=speech_rate, volume=volume)
        if engine_id == "piper":
            return self._speak_locally(text, voice, speech_rate, volume)
        engine: XttsLocalTTS | CloudTTS | None
        if engine_id == XttsLocalTTS.id:
            engine = self.xtts
        else:
            engine = self._cloud.get(engine_id)
            if engine and not engine.configured():
                engine = None
        if engine and self.problem(engine_id) is None:
            try:
                pcm = change_tempo(engine.synthesize(text, voice), speech_rate)
                if pcm:
                    return self._result(
                        text, voice_id, speech_rate, volume,
                        engine=engine_id, sample_rate=NEURAL_SAMPLE_RATE, audio_bytes=pcm,
                    )
            except SpeechCancelled:
                raise
            except CloudTTSError as exc:
                with self._lock:
                    self._paused[engine_id] = (time.monotonic() + exc.pause_seconds, str(exc))
                _logger.warning("%s Czyta głos lokalny.", exc)
                self.on_fallback(f"{exc} Czyta głos lokalny.")
            except Exception as exc:
                _logger.warning("%s: %s. To zdanie czyta głos lokalny.", engine.label, type(exc).__name__)
        return self._speak_locally(text, None, speech_rate, volume)

    def _speak_locally(self, text: str, voice: str | None, speech_rate: float, volume: float) -> TTSResult:
        """Never uses the network."""
        chosen = voice or (self.piper.first_installed() if self.piper else None)
        if self.piper and chosen:
            try:
                pcm, rate = self.piper.synthesize(text, chosen, speech_rate)
                return self._result(
                    text, f"piper:{chosen}", speech_rate, volume, engine="piper", sample_rate=rate, audio_bytes=pcm
                )
            except Exception as exc:
                _logger.warning("Piper: %s. Czyta głos Windows.", type(exc).__name__)
        return self._base.synthesize(text, voice_id=_LOCAL_VOICE, speech_rate=speech_rate, volume=volume)
