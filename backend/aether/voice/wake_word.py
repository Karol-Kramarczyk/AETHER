"""Optional local CPU Wake Word detector interface with OpenWakeWord adapter (0 MB VRAM)."""

from __future__ import annotations

import importlib.util
import os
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


WAKE_DISPLAY_PHRASE = "Hej AETHER"
WAKE_ALIASES: tuple[str, ...] = ("hej aether", "aether")
WAKE_PHRASES: dict[str, str] = {"hej_aether": "Hej AETHER", "aether": "AETHER"}
_FEATURE_MODELS: tuple[str, ...] = ("melspectrogram.onnx", "embedding_model.onnx")

# openWakeWord does not bundle a pre-trained Polish "Hej AETHER" ONNX file out of the box.
# When the user drops a custom trained `hej_aether.onnx` into `%LOCALAPPDATA%\AETHER\data\models\`
# (or points `AETHER_WAKE_MODEL_PATH` to it), this adapter loads it directly. Otherwise it falls
# back to the ready-made model below. That model was trained on its own English phrase and does NOT
# recognise "Hej AETHER", so `capability()` says so and points to the standby mode, which does.
# This file name is fixed by openWakeWord. See `docs/DOCUMENTATION.md` for custom ONNX setup.
_BUNDLED_OPENWAKEWORD_MODEL = "hey_jarvis"


def bundled_openwakeword_model_id() -> str:
    """Internal bundled openWakeWord model identifier used only as fallback until a custom ONNX is provided."""
    return _BUNDLED_OPENWAKEWORD_MODEL


class OpenWakeWordAdapter:
    """Lazy-loading local CPU adapter for openWakeWord (ONNX runtime, 0 MB VRAM).

    Never crashes when ``openwakeword`` is not installed; reports honest capability status.
    Prefers a custom ``hej_aether.onnx`` model if present, and otherwise uses openWakeWord's
    bundled acoustic wake model transparently behind the "Hej AETHER" / "AETHER" interface.
    """

    def __init__(self, *, model_name: str = "hej_aether", custom_model_path: Path | None = None) -> None:
        self._model_name = model_name
        self._custom_model_path = custom_model_path
        self._model: Any = None
        self._load_error: str | None = None

    @property
    def name(self) -> str:
        return "openwakeword"

    def _resolve_custom_onnx(self) -> Path | None:
        if self._custom_model_path is not None and self._custom_model_path.is_file():
            return self._custom_model_path
        env_path = (os.environ.get("AETHER_WAKE_MODEL_PATH") or "").strip()
        if env_path:
            candidate = Path(env_path)
            if candidate.is_file() and candidate.suffix.lower() == ".onnx":
                return candidate
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            for name in ("hej_aether.onnx", "aether.onnx"):
                candidate = Path(local_app_data) / "AETHER" / "data" / "models" / name
                if candidate.is_file():
                    return candidate
        return None

    def _has_own_model(self) -> bool:
        return self._resolve_model_target() != _BUNDLED_OPENWAKEWORD_MODEL

    def _resolve_model_target(self) -> str:
        custom = self._resolve_custom_onnx()
        if custom is not None:
            return str(custom)
        spec = importlib.util.find_spec("openwakeword")
        if spec is not None and spec.origin:
            models_dir = Path(spec.origin).parent / "resources" / "models"
            for pattern in (f"{self._model_name}*.onnx", "hej_aether*.onnx", "aether*.onnx"):
                matched = next(models_dir.glob(pattern), None)
                if matched is not None:
                    return str(matched)
        return _BUNDLED_OPENWAKEWORD_MODEL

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
        phrase = WAKE_PHRASES.get(self._model_name, WAKE_DISPLAY_PHRASE)
        if self._has_own_model():
            reason = f"Lokalny detektor CPU (własny model .onnx), 0 MB VRAM. Fraza: „{phrase}”."
        else:
            reason = (
                f"Wbudowany model nie zna frazy „{phrase}”. Włącz tryb uśpienia, który ją rozpoznaje, "
                "albo dodaj własny model hej_aether.onnx."
            )
        return VoiceEngineCapability(
            name=self.name,
            available=True,
            reason=reason,
        )

    def _models_present(self) -> bool:
        spec = importlib.util.find_spec("openwakeword")
        if spec is None or not spec.origin:
            return False
        models_dir = Path(spec.origin).parent / "resources" / "models"
        if not all((models_dir / name).is_file() for name in _FEATURE_MODELS):
            return False
        if self._resolve_custom_onnx() is not None:
            return True
        return any(models_dir.glob(f"{self._model_name}*.onnx")) or any(
            models_dir.glob(f"{_BUNDLED_OPENWAKEWORD_MODEL}*.onnx")
        )

    def _ensure_model(self) -> Any | None:
        if self._model is not None:
            return self._model
        if importlib.util.find_spec("openwakeword") is None:
            return None
        try:
            from openwakeword.model import Model  # type: ignore[import-not-found]

            self._model = Model(
                wakeword_models=[self._resolve_model_target()],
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
