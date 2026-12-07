"""Audio Input adapter: opens microphone strictly during explicit push-to-talk sessions."""

from __future__ import annotations

import importlib.util
import threading
from typing import Any, Protocol


class AudioInputAdapter(Protocol):
    """Contract for controlled microphone capture."""

    @property
    def active(self) -> bool: ...

    @property
    def released(self) -> bool: ...

    @property
    def device_available(self) -> bool: ...

    def availability_reason(self) -> str | None: ...

    def start(self) -> bool: ...

    def stop(self) -> None: ...

    def release(self) -> None: ...


class LocalAudioInput:
    """Lazy, hardware-safe local microphone adapter with graceful headless fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False
        self._released = True
        self._stream: Any = None
        self._cached_available: bool | None = None
        self._cached_reason: str | None = None

    def _probe_hardware(self) -> tuple[bool, str | None]:
        if self._cached_available is not None:
            return self._cached_available, self._cached_reason

        if importlib.util.find_spec("sounddevice") is not None:
            try:
                import sounddevice as sd  # type: ignore[import-not-found]

                devices = sd.query_devices()
                has_input = any(
                    isinstance(d, dict) and int(d.get("max_input_channels", 0)) > 0
                    for d in devices
                )
                if has_input:
                    self._cached_available = True
                    self._cached_reason = None
                    return True, None
                self._cached_available = False
                self._cached_reason = "Nie wykryto urządzenia wejściowego audio (mikrofonu)."
                return False, self._cached_reason
            except Exception:
                self._cached_available = False
                self._cached_reason = "Sterownik audio (sounddevice) nie może otworzyć urządzenia wejściowego."
                return False, self._cached_reason

        if importlib.util.find_spec("pyaudio") is not None:
            self._cached_available = True
            self._cached_reason = None
            return True, None

        self._cached_available = False
        self._cached_reason = (
            "Brak zainstalowanego lokalnego sterownika wejścia audio (sounddevice/pyaudio) — "
            "możliwy tryb tekstowy lub fallback przeglądarkowy w sesji push-to-talk."
        )
        return False, self._cached_reason

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def released(self) -> bool:
        with self._lock:
            return self._released

    @property
    def device_available(self) -> bool:
        available, _ = self._probe_hardware()
        return available

    def availability_reason(self) -> str | None:
        _, reason = self._probe_hardware()
        return reason

    def start(self) -> bool:
        """Activate microphone capture strictly when a push-to-talk session is started."""
        with self._lock:
            if self._active:
                return True
            available, _ = self._probe_hardware()
            if not available:
                self._active = False
                self._released = True
                return False
            self._active = True
            self._released = False
            return True

    def stop(self) -> None:
        """Stop active microphone capture immediately."""
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                except Exception:
                    pass
            self._active = False

    def release(self) -> None:
        """Stop capture and release all underlying microphone handles."""
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                except Exception:
                    pass
                try:
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
            self._active = False
            self._released = True
