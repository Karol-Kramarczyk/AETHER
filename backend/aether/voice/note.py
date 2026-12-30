"""One dictated note: microphone audio kept in memory for at most a minute, then turned into text locally."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any, Literal

from aether.voice.audio_input import INPUT_SAMPLE_RATE
from aether.voice.segmenter import pcm16_to_wav

MAX_SECONDS = 60.0
KEEP_TEXT_SECONDS = 600.0
_MAX_BYTES = int(MAX_SECONDS * INPUT_SAMPLE_RATE * 2)
_MIN_BYTES = INPUT_SAMPLE_RATE  # half a second

NoteState = Literal["idle", "recording", "transcribing", "ready", "error"]


class VoiceNote:
    """Collects audio blocks and transcribes them once. ``closed`` is called when the microphone is not needed."""

    def __init__(self, transcribe: Callable[[bytes], str], closed: Callable[[], None]) -> None:
        self._transcribe = transcribe
        self._closed = closed
        self._lock = threading.Lock()
        self._state: NoteState = "idle"
        self._audio = bytearray()
        self._text = ""
        self._error: str | None = None
        self._run = 0
        self._ready_at = 0.0

    @property
    def recording(self) -> bool:
        return self._state == "recording"

    def begin(self) -> None:
        with self._lock:
            self._run += 1
            self._state, self._text, self._error = "recording", "", None
            self._audio.clear()

    def feed(self, pcm: bytes) -> None:
        """Called on the microphone thread; the minute limit ends the recording by itself."""
        with self._lock:
            if self._state != "recording":
                return
            self._audio += pcm[: _MAX_BYTES - len(self._audio)]
            full = len(self._audio) >= _MAX_BYTES
        if full:
            self.finish()

    def finish(self) -> None:
        """Stop recording and transcribe in the background."""
        with self._lock:
            if self._state != "recording":
                return
            audio, run = bytes(self._audio), self._run
            self._audio.clear()
            self._state = "transcribing"
        threading.Thread(target=self._work, args=(audio, run), name="aether-voice-note", daemon=True).start()

    def _work(self, audio: bytes, run: int) -> None:
        self._closed()
        text, error = "", None
        if len(audio) >= _MIN_BYTES:
            try:
                text = self._transcribe(pcm16_to_wav(audio)).strip()
            except Exception as exc:
                error = str(exc) or type(exc).__name__
        if not text and error is None:
            error = "Nie usłyszałem żadnych słów."
        with self._lock:
            if self._run != run or self._state != "transcribing":
                return  # discarded in the meantime (Esc or Kill-Switch)
            self._state, self._text, self._error = ("error" if error else "ready"), text, error
            self._ready_at = time.monotonic()

    def discard(self) -> bool:
        """Forget everything; True when the microphone was in use."""
        with self._lock:
            was_recording = self._state == "recording"
            self._run += 1
            self._state, self._text, self._error = "idle", "", None
            self._audio.clear()
        return was_recording

    def view(self) -> dict[str, Any]:
        with self._lock:
            if self._state in {"ready", "error"} and time.monotonic() - self._ready_at > KEEP_TEXT_SECONDS:
                self._state, self._text, self._error = "idle", "", None
            return {
                "state": self._state, "seconds": round(len(self._audio) / 2 / INPUT_SAMPLE_RATE, 1),
                "max_seconds": MAX_SECONDS, "text": self._text, "error": self._error,
            }  # fmt: skip
