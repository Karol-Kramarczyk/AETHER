"""Speech-to-Text interface and the local multilingual faster-whisper engine (CPU, int8, no torch)."""

from __future__ import annotations

import importlib.util
import io
import os
import threading
import wave
from typing import Any, Literal, Protocol

from aether.voice.models import STTResult, VoiceEngineCapability
from aether.voice.stt_text import PROMPTS, is_hallucination
from aether.voice.whisper_model import (
    MODEL_MB,
    MODEL_NAME,
    WAKE_MODEL_NAME,
    WakeWhisperModelFiles,
    WhisperModelFiles,
)

SpokenLanguage = Literal["pl", "en", "auto"]
LANGUAGES = ("pl", "en")
COMPUTE_TYPE = "int8"
BEAM_SIZE = 5
WAKE_BEAM_SIZE = 1
_WAKE_MAX_TOKENS = 32
_WHISPER_SAMPLE_RATE = 16000
_VAD = {"min_silence_duration_ms": 500, "speech_pad_ms": 300}
# The other language has to be clearly more likely than the preferred one.
_LANGUAGE_MARGIN = 1.5


def _threads() -> int:
    """Four are nearly as fast as eight, and the interface and the speaker keep their share."""
    return max(2, min(4, (os.cpu_count() or 4) - 1))


def _wav_pcm16_mono_16k(audio_bytes: bytes) -> bytes | None:
    """Return raw samples when the payload already has Whisper's native format."""
    try:
        with wave.open(io.BytesIO(audio_bytes)) as wav:
            native = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, _WHISPER_SAMPLE_RATE)
            return wav.readframes(wav.getnframes()) if native else None
    except (wave.Error, EOFError):
        return None


class STTUnavailableError(RuntimeError):
    """Raised when no local STT engine is available to transcribe raw audio."""


class STTEngine(Protocol):
    """Contract for Speech-to-Text engines. ``language`` is "pl", "en" or "auto" (one of these two)."""

    @property
    def name(self) -> str: ...

    def capability(self) -> VoiceEngineCapability: ...

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/wav",
        language: str = "pl",
        wake_prompt: str | None = None,
    ) -> STTResult: ...


def polish_or_english(probabilities: dict[str, float], preferred: str = "pl") -> str:
    """Only the two supported languages compete; a near tie goes to the preferred one."""
    other = "en" if preferred == "pl" else "pl"
    return other if probabilities.get(other, 0.0) > probabilities.get(preferred, 0.0) * _LANGUAGE_MARGIN else preferred


class FasterWhisperSTTEngine:
    """Two-stage local CPU Whisper engine: lightweight wake profile + multilingual "small" for commands."""

    def __init__(
        self,
        files: WhisperModelFiles | None = None,
        *,
        factory: Any = None,
        wake_files: WakeWhisperModelFiles | None = None,
        wake_factory: Any = None,
    ) -> None:
        self.files = files or WhisperModelFiles()
        self.wake_files = wake_files or WakeWhisperModelFiles()
        self._factory = factory
        self._wake_factory = wake_factory
        self._lock = threading.Lock()
        self._wake_lock = threading.Lock()
        self._busy = threading.Lock()
        self._model: Any = None
        self._wake_model: Any = None

    @property
    def name(self) -> str:
        return "faster-whisper"

    def _installed(self) -> bool:
        return self._factory is not None or importlib.util.find_spec("faster_whisper") is not None

    def _ready(self) -> bool:
        return self._model is not None or self.files.path() is not None

    def _wake_ready(self) -> bool:
        return self._wake_model is not None or self._wake_factory is not None or self.wake_files.path() is not None

    def capability(self) -> VoiceEngineCapability:
        if not self._installed():
            reason = (
                "Opcjonalny pakiet 'faster-whisper' nie jest zainstalowany — "
                "lokalne rozpoznawanie audio jest niedostępne (działa tryb transkrypcji tekstowej/UI)."
            )
            return VoiceEngineCapability(name=self.name, available=False, reason=reason)
        if not self._ready():
            reason = f"Model mowy nie jest jeszcze pobrany (około {MODEL_MB} MB). Pobierz go w Ustawienia → Głos."
            return VoiceEngineCapability(name=self.name, available=False, reason=reason)
        reason = f"Lokalne rozpoznawanie mowy faster-whisper ({MODEL_NAME}, {COMPUTE_TYPE}, cpu) — działa bez internetu."
        return VoiceEngineCapability(name=self.name, available=True, reason=reason)

    def details(self) -> dict[str, Any]:
        """For the diagnostics in Settings."""
        return {
            "engine": self.name, "model": MODEL_NAME, "compute_type": COMPUTE_TYPE, "beam_size": BEAM_SIZE,
            "wake_model": WAKE_MODEL_NAME, "wake_beam_size": WAKE_BEAM_SIZE, "wake_ready": self._wake_ready(),
            "installed": self._installed(), **self.files.status(),
        }  # fmt: skip

    def _ensure_model(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            if not self._installed():
                raise STTUnavailableError("Lokalny silnik STT (faster-whisper) nie jest zainstalowany.")
            folder = self.files.path()
            if folder is None:
                raise STTUnavailableError("Model mowy nie jest jeszcze pobrany. Pobierz go w Ustawienia → Głos.")
            if self._factory is not None:
                self._model = self._factory(str(folder))
            else:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]

                self._model = WhisperModel(
                    str(folder), device="cpu", compute_type=COMPUTE_TYPE, cpu_threads=_threads(), local_files_only=True
                )
            return self._model

    def _ensure_wake_model(self) -> Any | None:
        """Load the lightweight wake-word model when available on disk; otherwise return None to fall back cleanly."""
        with self._wake_lock:
            if self._wake_model is not None:
                return self._wake_model
            folder = self.wake_files.path()
            if self._wake_factory is not None:
                self._wake_model = self._wake_factory(str(folder or WAKE_MODEL_NAME))
                return self._wake_model
            if folder is None or not self._installed():
                return None
            try:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]

                self._wake_model = WhisperModel(
                    str(folder), device="cpu", compute_type=COMPUTE_TYPE, cpu_threads=_threads(), local_files_only=True
                )
                return self._wake_model
            except Exception:
                return None

    def preload(self) -> None:
        """Load the wake and command models in advance, so the first phrase in standby is not missed."""
        self._ensure_wake_model()
        self._ensure_model()

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/wav",
        language: str = "pl",
        wake_prompt: str | None = None,
        preferred: str = "pl",
        fast_wake: bool = True,
    ) -> STTResult:
        """Transcribe speech; two-stage wake detection uses the lightweight wake profile when ``fast_wake`` is enabled."""
        if not audio_bytes:
            raise ValueError("Przekazany bufor audio jest pusty.")
        use_fast_wake = bool(wake_prompt) and fast_wake
        try:
            model = self._ensure_wake_model() if use_fast_wake else None
            if model is None:
                model = self._ensure_model()
        except STTUnavailableError:
            raise
        except Exception as exc:
            raise STTUnavailableError(f"Nie udało się załadować modelu mowy '{MODEL_NAME}': {exc}") from exc

        # Decoded from RAM only; microphone audio is never written to disk.
        pcm = _wav_pcm16_mono_16k(audio_bytes)
        if pcm is not None:
            import numpy as np  # type: ignore[import-not-found]

            source: Any = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            from faster_whisper.audio import decode_audio  # type: ignore[import-not-found]

            source = decode_audio(io.BytesIO(audio_bytes), sampling_rate=_WHISPER_SAMPLE_RATE)

        # One recognition at a time: two at once would only slow each other down.
        with self._busy:
            spoken = language if language in LANGUAGES else None
            if spoken is None:
                likely = dict(model.detect_language(source)[2])
                spoken = polish_or_english(likely, preferred)
            segments, info = model.transcribe(
                source,
                language=spoken,
                beam_size=WAKE_BEAM_SIZE if use_fast_wake else BEAM_SIZE,
                vad_filter=not use_fast_wake,
                vad_parameters=dict(_VAD),
                condition_on_previous_text=False,
                initial_prompt=wake_prompt or PROMPTS[spoken],
                max_new_tokens=_WAKE_MAX_TOKENS if use_fast_wake else None,
                no_speech_threshold=0.6,
            )
            segments = list(segments)
        kept = [
            segment.text.strip() for segment in segments
            if wake_prompt or not is_hallucination(
                segment.text, getattr(segment, "no_speech_prob", None), getattr(segment, "avg_logprob", None)
            )
        ]  # fmt: skip
        prob = getattr(info, "language_probability", None)
        confidence = max(0.0, min(1.0, float(prob))) if isinstance(prob, (int, float)) else None
        return STTResult(
            transcript=" ".join(text for text in kept if text), engine=self.name, confidence=confidence, language=spoken
        )
