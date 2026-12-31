"""Audio Input adapter: a real 16 kHz microphone stream that is opened only on explicit request."""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable, Protocol

from aether.voice.audio_devices import (
    PORTAUDIO_LOCK,
    find_default_device,
    input_candidates,
    list_input_devices,
    microphone_blocked_by_windows,
    refresh_devices,
    stream_closed,
    stream_opened,
)
from aether.voice.resample import StreamResampler, is_clipped

INPUT_SAMPLE_RATE = 16000
INPUT_BLOCK_SAMPLES = 1280  # 80 ms: native frame size of openWakeWord
_PROBE_TTL_SECONDS = 15.0
_QUEUE_BLOCKS = 250  # ~20 s in RAM, enough to cover one transcription
_STALLED_SECONDS = 3.0
_CLIPPING_SHOWN_SECONDS = 1.5
MICROPHONE_BLOCKED = (
    "Windows blokuje mikrofon dla programów. Włącz go w Ustawieniach Windows → Prywatność i zabezpieczenia → "
    "Mikrofon („Zezwalaj aplikacjom klasycznym na dostęp do mikrofonu”)."
)

AudioChunkConsumer = Callable[[bytes], None]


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
    """Microphone chosen by the user, or the Windows default one.

    Whatever the device supports is converted to 16 kHz mono. Audio lives only in a bounded RAM queue
    and is never written to disk.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active = False
        self._stream: Any = None
        self._queue: queue.Queue[bytes | None] | None = None
        self._consumer: AudioChunkConsumer | None = None
        self._probe: tuple[float, int | None, str | None, str | None] | None = None
        self._open_error: str | None = None
        self._device_name: str | None = None
        self._last_block_at = 0.0
        self._sound_seen = False
        self._clipped_at = float("-inf")
        self.source_rate: int | None = None

    def set_device(self, name: str | None) -> None:
        """Use this microphone from the next opening; None follows the Windows default."""
        with self._lock:
            self._device_name = name or None
            self._probe = None
            self._open_error = None

    @staticmethod
    def list_devices() -> list[dict[str, Any]]:
        return list_input_devices()

    def rescan(self) -> None:
        """Look for microphones connected since the start."""
        if refresh_devices():
            with self._lock:
                self._probe = None

    @property
    def stalled(self) -> bool:
        """True when an open microphone stopped sending audio, e.g. because it was unplugged."""
        with self._lock:
            return self._active and time.monotonic() - self._last_block_at > _STALLED_SECONDS

    @property
    def silent(self) -> bool:
        """True when only digital zeros have arrived since opening: muted, or blocked by Windows."""
        with self._lock:
            return self._active and not self._sound_seen

    @property
    def clipping(self) -> bool:
        """True for a moment after the microphone reached the end of its scale."""
        with self._lock:
            return self._active and time.monotonic() - self._clipped_at < _CLIPPING_SHOWN_SECONDS

    def set_consumer(self, consumer: AudioChunkConsumer | None) -> None:
        """Register the callback receiving PCM16 mono 16 kHz blocks on a worker thread."""
        with self._lock:
            self._consumer = consumer

    def _probe_hardware(self) -> tuple[int | None, str | None, str | None]:
        with self._lock:
            cached = self._probe
        if cached is not None and time.monotonic() - cached[0] < _PROBE_TTL_SECONDS:
            return cached[1], cached[2], cached[3]
        index, name, error = find_default_device("input")
        chosen = self._device_name
        if chosen and index is not None:
            if any(device["name"] == chosen for device in list_input_devices()):
                name = chosen
            else:
                index, error = None, f"Wybrany mikrofon „{chosen}” nie jest podłączony. Podłącz go lub wybierz inny."
        with self._lock:
            self._probe = (time.monotonic(), index, name, error)
        return index, name, error

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def released(self) -> bool:
        with self._lock:
            return self._stream is None

    @property
    def device_available(self) -> bool:
        return self._probe_hardware()[0] is not None

    @property
    def device_name(self) -> str | None:
        return self._probe_hardware()[1]

    def availability_reason(self) -> str | None:
        with self._lock:
            open_error = self._open_error
        return self._probe_hardware()[2] or open_error

    def _worker(self, blocks: queue.Queue[bytes | None]) -> None:
        while True:
            block = blocks.get()
            if block is None:
                return
            with self._lock:
                current = self._queue is blocks and self._active
                consumer = self._consumer
            if not current:
                return
            if consumer is not None:
                try:
                    consumer(block)
                except Exception:
                    # One bad frame must not silently kill the listener.
                    continue

    def _open_stream(self, blocks: queue.Queue[bytes | None]) -> Any:
        """Try every driver of the device at its own rate: our filter is cleaner than the one of an old driver."""
        import sounddevice as sd  # type: ignore[import-not-found]

        problem: Exception = RuntimeError("nie znaleziono urządzenia")
        for index, native_rate, channels in input_candidates(self._device_name):
            for rate, width in dict.fromkeys(
                [(native_rate, 1), (native_rate, channels), (INPUT_SAMPLE_RATE, 1), (48000, channels), (44100, channels)]
            ):
                try:
                    return self._open_format(sd, blocks, index, rate, width)
                except Exception as exc:
                    problem = exc
        raise problem

    def _open_format(self, sd: Any, blocks: queue.Queue[bytes | None], index: int, rate: int, channels: int) -> Any:
        convert = StreamResampler(rate, channels).process

        def on_audio(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            block = bytes(indata)
            self._last_block_at = time.monotonic()
            if not self._sound_seen and block.count(0) != len(block):
                self._sound_seen = True
            if is_clipped(block):
                self._clipped_at = self._last_block_at
            try:
                blocks.put_nowait(convert(block))
            except queue.Full:
                pass

        with PORTAUDIO_LOCK:
            stream = sd.RawInputStream(
                samplerate=rate,
                blocksize=round(INPUT_BLOCK_SAMPLES * rate / INPUT_SAMPLE_RATE),
                channels=channels,
                dtype="int16",
                device=index,
                callback=on_audio,
            )
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            stream_opened()
        self.source_rate = rate
        return stream

    def start(self) -> bool:
        """Open the microphone. Returns False (with a reason) when it cannot be opened."""
        with self._lock:
            if self._active:
                return True
            if self._probe_hardware()[0] is None:
                return False
            if microphone_blocked_by_windows():
                self._open_error = MICROPHONE_BLOCKED
                return False
            blocks: queue.Queue[bytes | None] = queue.Queue(maxsize=_QUEUE_BLOCKS)

            try:
                stream = self._open_stream(blocks)
            except Exception as exc:
                self._open_error = (
                    "Nie udało się otworzyć mikrofonu. Może go używać inny program: zamknij go, wybierz inny "
                    f"mikrofon w Ustawieniach → Głos albo podłącz go ponownie. ({exc})"
                )
                self._probe = None
                return False

            self._open_error = None
            self._stream = stream
            self._queue = blocks
            self._active = True
            self._sound_seen = False
            self._last_block_at = time.monotonic()
            threading.Thread(target=self._worker, args=(blocks,), name="aether-mic", daemon=True).start()
            return True

    def stop(self) -> None:
        """Stop microphone capture immediately and drop buffered audio."""
        self.release()

    def release(self) -> None:
        """Stop capture and release the microphone handle."""
        with self._lock:
            stream, blocks = self._stream, self._queue
            self._stream = None
            self._queue = None
            self._active = False
        if blocks is not None:
            while True:
                try:
                    blocks.get_nowait()
                except queue.Empty:
                    break
            try:
                blocks.put_nowait(None)
            except queue.Full:
                pass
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
