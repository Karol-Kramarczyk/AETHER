"""Speech-to-Text interface and lazy optional faster-whisper adapter."""

from __future__ import annotations

import importlib.util
import tempfile
import threading
from pathlib import Path
from typing import Any, Protocol

from aether.voice.models import STTResult, VoiceEngineCapability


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
    ) -> STTResult: ...


class FasterWhisperSTTEngine:
    """Lazy optional faster-whisper adapter (never loads models at backend startup)."""

    def __init__(self, *, model_size: str = "tiny", device: str = "cpu") -> None:
        self._model_size = model_size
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
        return VoiceEngineCapability(
            name=self.name,
            available=True,
            reason=f"Lokalny silnik faster-whisper ({self._model_size}, {self._device}) gotowy do ładowania na żądanie.",
        )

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

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/wav",
        language: str = "pl",
    ) -> STTResult:
        if not audio_bytes:
            raise ValueError("Przekazany bufor audio jest pusty.")
        model = self._ensure_model()
        suffix = ".webm" if "webm" in mime_type.lower() else ".wav"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as fh:
                fh.write(audio_bytes)
                tmp_path = Path(fh.name)
            segments, info = model.transcribe(str(tmp_path), language=language or None)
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
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
