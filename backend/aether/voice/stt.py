"""Speech-to-Text interface and lazy optional faster-whisper adapter."""

from __future__ import annotations

import importlib.util
import io
import os
import threading
import wave
from typing import Any, Protocol

from aether.voice.models import STTResult, VoiceEngineCapability


DEFAULT_STT_MODEL = "base"
_ALLOWED_STT_MODELS: tuple[str, ...] = ("tiny", "base", "small", "medium")
_WHISPER_SAMPLE_RATE = 16000


def resolve_stt_model_size() -> str:
    """Whisper size from ``AETHER_STT_MODEL`` (tiny/base/small/medium), defaulting to ``base``."""
    configured = os.environ.get("AETHER_STT_MODEL", "").strip().lower()
    return configured if configured in _ALLOWED_STT_MODELS else DEFAULT_STT_MODEL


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
    """Contract for Speech-to-Text engines."""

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


class FasterWhisperSTTEngine:
    """Lazy optional faster-whisper adapter (never loads models at backend startup)."""

    def __init__(self, *, model_size: str | None = None, device: str = "cpu") -> None:
        self._model_size = model_size or resolve_stt_model_size()
        self._device = device
        self._lock = threading.Lock()
        self._model: Any = None

    @property
    def name(self) -> str:
        return "faster-whisper"

    def capability(self) -> VoiceEngineCapability:
        if importlib.util.find_spec("faster_whisper") is None:
            return VoiceEngineCapability(
                name=self.name,
                available=False,
                reason=(
                    "Opcjonalny pakiet 'faster-whisper' nie jest zainstalowany — "
                    "lokalne rozpoznawanie audio jest niedostępne (działa tryb transkrypcji tekstowej/UI)."
                ),
            )
        location = (
            "model jest pobrany, działa bez internetu"
            if self._model is not None or self._model_downloaded()
            else "model zostanie jednorazowo pobrany z Hugging Face przy pierwszym użyciu"
        )
        return VoiceEngineCapability(
            name=self.name,
            available=True,
            reason=f"Lokalne rozpoznawanie mowy faster-whisper ({self._model_size}, {self._device}) — {location}.",
        )

    def _model_downloaded(self) -> bool:
        try:
            from huggingface_hub import try_to_load_from_cache  # type: ignore[import-not-found]

            cached = try_to_load_from_cache(f"Systran/faster-whisper-{self._model_size}", "model.bin")
            return isinstance(cached, str)
        except Exception:
            return False

    def _ensure_model(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            if importlib.util.find_spec("faster_whisper") is None:
                raise STTUnavailableError(
                    "Lokalny silnik STT (faster-whisper) nie jest zainstalowany."
                )
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type="int8",
            )
            return self._model

    def preload(self) -> None:
        """Load the model in advance, so the first phrase in standby is not missed."""
        self._ensure_model()

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/wav",
        language: str = "pl",
        wake_prompt: str | None = None,
    ) -> STTResult:
        """Transcribe speech; ``wake_prompt`` hints at a short expected phrase."""
        if not audio_bytes:
            raise ValueError("Przekazany bufor audio jest pusty.")
        try:
            model = self._ensure_model()
        except STTUnavailableError:
            raise
        except Exception as exc:
            raise STTUnavailableError(
                f"Nie udało się załadować modelu mowy '{self._model_size}' (pierwsze użycie wymaga internetu): {exc}"
            ) from exc

        # Decoded from RAM only; microphone audio is never written to disk.
        source: Any = io.BytesIO(audio_bytes)
        pcm = _wav_pcm16_mono_16k(audio_bytes)
        if pcm is not None:
            import numpy as np  # type: ignore[import-not-found]

            source = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, info = model.transcribe(
            source,
            language=language or None,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=wake_prompt,
            max_new_tokens=32 if wake_prompt else None,
        )
        text = " ".join(seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()).strip()
        prob = getattr(info, "language_probability", None)
        confidence = float(prob) if isinstance(prob, (int, float)) else None
        detected_lang = getattr(info, "language", language)
        return STTResult(
            transcript=text,
            engine=self.name,
            confidence=max(0.0, min(1.0, confidence)) if confidence is not None else None,
            language=str(detected_lang) if detected_lang else language,
        )
