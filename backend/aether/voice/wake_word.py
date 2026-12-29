"""Optional local CPU Wake Word detector interface with OpenWakeWord adapter (0 MB VRAM)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Protocol

from aether.voice.models import VoiceEngineCapability


class WakeWordDetector(Protocol):
    """Contract for strictly local CPU wake-word detection (zero cloud audio transmission)."""

    @property
    def name(self) -> str: ...

    def capability(self) -> VoiceEngineCapability: ...

    def detect_pcm16(self, pcm_bytes: bytes, *, sensitivity: float = 0.55) -> bool: ...

    def reset(self) -> None: ...


WAKE_PHRASES: dict[str, str] = {"hey_jarvis": "Hey Jarvis"}
_FEATURE_MODELS: tuple[str, ...] = ("melspectrogram.onnx", "embedding_model.onnx")


class OpenWakeWordAdapter:
    """Lazy-loading local CPU adapter for openWakeWord (ONNX runtime, 0 MB VRAM).

    Never crashes when ``openwakeword`` is not installed; reports honest capability status.
    """

    def __init__(self, *, model_name: str = "hey_jarvis") -> None:
        self._model_name = model_name
        self._model: Any = None
        self._load_error: str | None = None

    @property
    def name(self) -> str:
        return "openwakeword"

    def capability(self) -> VoiceEngineCapability:
        if importlib.util.find_spec("openwakeword") is None:
            return VoiceEngineCapability(
                name=self.name,
                available=False,
                reason=(
                    "Pakiet 'openwakeword' nie jest zainstalowany (opcjonalny lokalny detektor CPU). "
                    "Zainstaluj: pip install openwakeword"
                ),
            )
        if self._load_error is not None:
            return VoiceEngineCapability(
                name=self.name,
                available=False,
                reason=self._load_error,
            )
        if self._model is None and not self._models_present():
            return VoiceEngineCapability(
                name=self.name,
                available=False,
                reason=(
                    "Pakiet openwakeword jest zainstalowany, ale brakuje plików modelu. Uruchom: "
                    "backend\\.venv\\Scripts\\python.exe scripts\\media_setup.py"
                ),
            )
        phrase = WAKE_PHRASES.get(self._model_name, self._model_name)
        return VoiceEngineCapability(
            name=self.name,
            available=True,
            reason=f"Lokalny detektor CPU (ONNX, 0 MB VRAM). Powiedz: „{phrase}”.",
        )

    def _models_present(self) -> bool:
        spec = importlib.util.find_spec("openwakeword")
        if spec is None or not spec.origin:
            return False
        models_dir = Path(spec.origin).parent / "resources" / "models"
        return all((models_dir / name).is_file() for name in _FEATURE_MODELS) and any(
            models_dir.glob(f"{self._model_name}*.onnx")
        )

    def _ensure_model(self) -> Any | None:
        if self._model is not None:
            return self._model
        if importlib.util.find_spec("openwakeword") is None:
            return None
        try:
            from openwakeword.model import Model  # type: ignore[import-not-found]

            self._model = Model(
                wakeword_models=[self._model_name],
                inference_framework="onnx",
            )
            self._load_error = None
            return self._model
        except Exception as exc:
            self._load_error = f"Nie udało się zainicjalizować openWakeWord na CPU: {exc}"
            return None

    def detect_pcm16(self, pcm_bytes: bytes, *, sensitivity: float = 0.55) -> bool:
        """Evaluate a 16 kHz mono int16 PCM chunk strictly locally on CPU."""
        if not pcm_bytes:
            return False
        model = self._ensure_model()
        if model is None:
            return False
        try:
            import numpy as np  # type: ignore[import-not-found]

            usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
            samples = np.frombuffer(pcm_bytes[:usable], dtype=np.int16)
            scores = model.predict(samples)
            threshold = max(0.15, min(0.95, 1.0 - float(sensitivity) * 0.7))
            if isinstance(scores, dict):
                return any(float(v) >= threshold for v in scores.values())
            return False
        except Exception:
            return False

    def reset(self) -> None:
        if self._model is not None and hasattr(self._model, "reset"):
            try:
                self._model.reset()
            except Exception:
                pass
