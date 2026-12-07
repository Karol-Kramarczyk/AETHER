"""Audio Output adapter supporting immediate interruption, volume control, and resource release."""

from __future__ import annotations

import importlib.util
import threading
from typing import Protocol


class AudioOutputAdapter(Protocol):
    """Contract for controlled speech audio playback."""

    @property
    def playing(self) -> bool: ...

    @property
    def released(self) -> bool: ...

    @property
    def device_available(self) -> bool: ...

    def availability_reason(self) -> str | None: ...

    def set_volume(self, volume: float) -> None: ...

    def play(
        self,
        audio_bytes: bytes,
        *,
        sample_rate: int = 22050,
        volume: float = 0.85,
        cancel_event: threading.Event | None = None,
    ) -> bool: ...

    def interrupt(self) -> bool: ...

    def stop(self) -> None: ...

    def release(self) -> None: ...


class LocalAudioOutput:
    """Hardware-safe audio output adapter with immediate interrupt and headless fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._playing = False
        self._released = True
        self._volume = 0.85
        self._cancel_event = threading.Event()
        self._cached_available: bool | None = None
        self._cached_reason: str | None = None

    def _probe_hardware(self) -> tuple[bool, str | None]:
        if self._cached_available is not None:
            return self._cached_available, self._cached_reason

        if importlib.util.find_spec("sounddevice") is not None:
            try:
                import sounddevice as sd  # type: ignore[import-not-found]

                devices = sd.query_devices()
                has_output = any(
                    isinstance(d, dict) and int(d.get("max_output_channels", 0)) > 0
                    for d in devices
                )
                if has_output:
                    self._cached_available = True
                    self._cached_reason = None
                    return True, None
                self._cached_available = False
                self._cached_reason = "Nie wykryto urządzenia wyjściowego audio."
                return False, self._cached_reason
            except Exception:
                self._cached_available = False
                self._cached_reason = "Sterownik audio (sounddevice) nie może otworzyć urządzenia wyjściowego."
                return False, self._cached_reason

        self._cached_available = False
        self._cached_reason = (
            "Brak lokalnego sterownika wyjścia audio (sounddevice) — dostępny fallback Web Speech API w UI."
        )
        return False, self._cached_reason

    @property
    def playing(self) -> bool:
        with self._lock:
            return self._playing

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

    def set_volume(self, volume: float) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))

    def play(
        self,
        audio_bytes: bytes,
        *,
        sample_rate: int = 22050,
        volume: float = 0.85,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        """Play synthesized audio bytes; returns False if interrupted or unavailable."""
        if not audio_bytes or not self.device_available:
            return False

        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))
            self._cancel_event.clear()
            self._playing = True
            self._released = False

        try:
            if (cancel_event is not None and cancel_event.is_set()) or self._cancel_event.is_set():
                return False
            # Optional sounddevice playback only when library & device exist.
            import sounddevice as sd  # type: ignore[import-not-found]
            import array

            samples = array.array("h")
            even_len = len(audio_bytes) - (len(audio_bytes) % 2)
            samples.frombytes(audio_bytes[:even_len])
            if not samples:
                return False
            scaled = [s * self._volume / 32768.0 for s in samples]
            sd.play(scaled, samplerate=sample_rate)
            sd.wait()
            if (cancel_event is not None and cancel_event.is_set()) or self._cancel_event.is_set():
                sd.stop()
                return False
            return True
        except Exception:
            return False
        finally:
            with self._lock:
                self._playing = False

    def interrupt(self) -> bool:
        """Immediately halt ongoing speech playback."""
        with self._lock:
            was_playing = self._playing
            self._cancel_event.set()
            self._playing = False
        if importlib.util.find_spec("sounddevice") is not None:
            try:
                import sounddevice as sd  # type: ignore[import-not-found]

                sd.stop()
            except Exception:
                pass
        return was_playing

    def stop(self) -> None:
        self.interrupt()

    def release(self) -> None:
        """Stop playback and mark audio output resources cleanly released."""
        self.interrupt()
        with self._lock:
            self._playing = False
            self._released = True
