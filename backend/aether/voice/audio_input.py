"""Audio Input adapter: a real 16 kHz microphone stream that is opened only on explicit request."""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable, Protocol

from aether.voice.audio_devices import PORTAUDIO_LOCK, find_default_device

INPUT_SAMPLE_RATE = 16000
INPUT_BLOCK_SAMPLES = 1280  # 80 ms: native frame size of openWakeWord
_PROBE_TTL_SECONDS = 15.0
_QUEUE_BLOCKS = 250  # ~20 s in RAM, enough to cover one transcription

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
    """Default-microphone adapter. Audio lives only in a bounded RAM queue and is never written to disk."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active = False
        self._stream: Any = None
        self._queue: queue.Queue[bytes | None] | None = None
        self._consumer: AudioChunkConsumer | None = None
        self._probe: tuple[float, int | None, str | None, str | None] | None = None
        self._open_error: str | None = None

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

    def start(self) -> bool:
        """Open the default microphone. Returns False (with a reason) when it cannot be opened."""
        with self._lock:
            if self._active:
                return True
            device = self._probe_hardware()[0]
            if device is None:
                return False
            blocks: queue.Queue[bytes | None] = queue.Queue(maxsize=_QUEUE_BLOCKS)

            def on_audio(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
                try:
                    blocks.put_nowait(bytes(indata))
                except queue.Full:
                    pass

            try:
                import sounddevice as sd  # type: ignore[import-not-found]

                with PORTAUDIO_LOCK:
                    stream = sd.RawInputStream(
                        samplerate=INPUT_SAMPLE_RATE,
                        blocksize=INPUT_BLOCK_SAMPLES,
                        channels=1,
                        dtype="int16",
                        device=device,
                        callback=on_audio,
                    )
                    try:
                        stream.start()
                    except Exception:
                        stream.close()
                        raise
            except Exception as exc:
                self._open_error = (
                    "Nie udało się otworzyć mikrofonu (może być zajęty lub zablokowany w "
                    f"Ustawieniach Windows → Prywatność → Mikrofon): {exc}"
                )
                self._probe = None
                return False

            self._open_error = None
            self._stream = stream
            self._queue = blocks
            self._active = True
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
