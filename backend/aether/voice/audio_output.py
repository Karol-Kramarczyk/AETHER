"""Audio Output adapter supporting immediate interruption, volume control, and resource release."""

from __future__ import annotations

import array
import sys
import threading
import time
from typing import Any, Protocol

from aether.voice.audio_devices import (
    PORTAUDIO_LOCK,
    device_scan,
    find_default_device,
    stream_closed,
    stream_opened,
)
from aether.voice.dsp import VoiceProcessor, loudness
from aether.voice.level import LevelMeter

_CHUNK_SECONDS = 0.04
_PROBE_TTL_SECONDS = 15.0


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


def scale_pcm16(chunk: bytes, volume: float) -> bytes:
    """Apply linear volume to little-endian PCM16 samples."""
    if volume >= 0.999:
        return chunk
    samples = array.array("h")
    samples.frombytes(chunk[: len(chunk) - (len(chunk) % 2)])
    if sys.byteorder != "little":  # pragma: no cover - Windows is little-endian
        samples.byteswap()
    return array.array("h", (int(s * volume) for s in samples)).tobytes()


class LocalAudioOutput:
    """Plays PCM16 through the Windows default speaker in short, interruptible chunks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._play_lock = threading.Lock()
        self._playing = False
        self._released = True
        self._volume = 0.85
        self._effect = "natural"
        self.meter = LevelMeter()
        self._current_cancel: threading.Event | None = None
        self._probe: tuple[float, int | None, str | None, str | None] | None = None
        self._probe_scan = 0
        self._last_error: str | None = None

    def _probe_hardware(self) -> tuple[int | None, str | None, str | None]:
        with self._lock:
            cached = self._probe
        scan = device_scan()
        if cached is not None and scan == self._probe_scan and time.monotonic() - cached[0] < _PROBE_TTL_SECONDS:
            return cached[1], cached[2], cached[3]
        index, name, error = find_default_device("output")
        with self._lock:
            self._probe_scan = scan
            self._probe = (time.monotonic(), index, name, error)
        return index, name, error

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
        return self._probe_hardware()[0] is not None

    @property
    def device_name(self) -> str | None:
        return self._probe_hardware()[1]

    @property
    def last_error(self) -> str | None:
        with self._lock:
            return self._last_error

    def availability_reason(self) -> str | None:
        return self._probe_hardware()[2]

    def set_volume(self, volume: float) -> None:
        """Change volume; also applies to speech that is already playing."""
        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))

    def set_effect(self, effect: str) -> None:
        """Change the voice effect; also applies to speech that is already playing."""
        with self._lock:
            self._effect = effect

    def _open_stream(self, device: int, sample_rate: int) -> Any:
        import sounddevice as sd  # type: ignore[import-not-found]

        with PORTAUDIO_LOCK:
            stream = sd.RawOutputStream(
                samplerate=sample_rate, channels=1, dtype="int16", device=device, latency=0.12
            )
            stream.start()
            stream_opened()
            return stream

    def play(
        self,
        audio_bytes: bytes,
        *,
        sample_rate: int = 22050,
        volume: float = 0.85,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        """Play PCM16 mono audio; returns False if interrupted or if the device failed."""
        device = self._probe_hardware()[0]
        if not audio_bytes or device is None:
            return False

        own_cancel = threading.Event()

        def cancelled() -> bool:
            return own_cancel.is_set() or (cancel_event is not None and cancel_event.is_set())

        with self._lock:
            previous = self._current_cancel
            self._current_cancel = own_cancel
        if previous is not None:
            previous.set()

        stream: Any = None
        with self._play_lock:
            if cancelled():
                return False
            with self._lock:
                self._volume = max(0.0, min(1.0, float(volume)))
                self._playing = True
                self._released = False
                self._last_error = None
            try:
                stream = self._open_stream(device, sample_rate)
                step = max(2, int(sample_rate * _CHUNK_SECONDS)) * 2
                usable = len(audio_bytes) - (len(audio_bytes) % 2)
                with self._lock:
                    processor = VoiceProcessor(sample_rate, self._effect)
                latency = float(getattr(stream, "latency", 0.12) or 0.12)
                for offset in range(0, usable, step):
                    if cancelled():
                        return False
                    with self._lock:
                        current_volume, effect = self._volume, self._effect
                    chunk = processor.process(audio_bytes[offset : min(offset + step, usable)], effect)
                    self.meter.push(loudness(chunk), delay=latency)
                    stream.write(scale_pcm16(chunk, current_volume))
                # Buffered tail still sounds after the last write; keep it interruptible.
                deadline = time.monotonic() + latency + 0.05
                while time.monotonic() < deadline:
                    if cancelled():
                        return False
                    time.sleep(0.02)
                return True
            except Exception as exc:
                with self._lock:
                    self._last_error = f"Nie udało się odtworzyć dźwięku: {exc}"
                    self._probe = None
                return False
            finally:
                if stream is not None:
                    with PORTAUDIO_LOCK:
                        try:
                            stream.abort()
                        except Exception:
                            pass
                        try:
                            stream.close()
                        except Exception:
                            pass
                        stream_closed()
                with self._lock:
                    self._playing = False
                    self._released = True
                    self.meter.clear()
                    if self._current_cancel is own_cancel:
                        self._current_cancel = None

    def interrupt(self) -> bool:
        """Immediately halt ongoing speech playback."""
        with self._lock:
            was_playing = self._playing
            if self._current_cancel is not None:
                self._current_cancel.set()
        return was_playing

    def stop(self) -> None:
        self.interrupt()

    def release(self) -> None:
        """Stop playback; the playing thread closes the device handle itself within one chunk."""
        self.interrupt()
        with self._lock:
            if not self._playing:
                self._released = True
