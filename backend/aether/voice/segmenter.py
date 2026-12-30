"""Pure-Python utterance segmentation: cuts a live PCM16 stream into phrases separated by silence."""

from __future__ import annotations

import array
import io
import math
import wave
from collections import deque


def rms_pcm16(pcm: bytes) -> float:
    """Return RMS level normalized to 0..1."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0


def pcm16_to_wav(pcm: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw PCM16 mono in an in-memory WAV container."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


class UtteranceSegmenter:
    """Energy-based endpointing with an adaptive noise floor and a short pre-roll."""

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        end_silence_ms: float = 900.0,
        min_speech_ms: float = 240.0,
        max_utterance_ms: float = 20000.0,
        pre_roll_ms: float = 400.0,
        min_level: float = 0.010,
    ) -> None:
        self._sample_rate = sample_rate
        self._end_silence_ms = end_silence_ms
        self._min_speech_ms = min_speech_ms
        self._max_utterance_ms = max_utterance_ms
        self._pre_roll_ms = pre_roll_ms
        self._min_level = min_level
        self._noise = 0.004
        self.reset()

    def set_min_level(self, level: float) -> None:
        """Quietest sound treated as speech."""
        self._min_level = level

    def reset(self) -> None:
        self._pre_roll: deque[bytes] = deque()
        self._pre_roll_total_ms = 0.0
        self._buffer: list[bytes] = []
        self._in_speech = False
        self._speech_ms = 0.0
        self._silence_ms = 0.0
        self._total_ms = 0.0

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def feed(self, pcm: bytes) -> bytes | None:
        """Add a block; returns the complete utterance PCM once the speaker went silent."""
        block_ms = len(pcm) / 2 / self._sample_rate * 1000.0
        if block_ms <= 0:
            return None
        level = rms_pcm16(pcm)
        loud = level >= max(self._min_level, self._noise * 3.0)

        if not self._in_speech:
            self._pre_roll.append(pcm)
            self._pre_roll_total_ms += block_ms
            while self._pre_roll_total_ms > self._pre_roll_ms and len(self._pre_roll) > 1:
                dropped = self._pre_roll.popleft()
                self._pre_roll_total_ms -= len(dropped) / 2 / self._sample_rate * 1000.0
            if not loud:
                self._noise = 0.95 * self._noise + 0.05 * level
                return None
            self._in_speech = True
            self._buffer = list(self._pre_roll)
            self._total_ms = self._pre_roll_total_ms
            self._speech_ms = block_ms
            self._silence_ms = 0.0
            return None

        self._buffer.append(pcm)
        self._total_ms += block_ms
        if loud:
            self._speech_ms += block_ms
            self._silence_ms = 0.0
        else:
            self._silence_ms += block_ms

        if self._silence_ms < self._end_silence_ms and self._total_ms < self._max_utterance_ms:
            return None

        too_long = self._total_ms >= self._max_utterance_ms
        utterance = b"".join(self._buffer) if self._speech_ms >= self._min_speech_ms else None
        if too_long:
            # Steady loud background: raise the floor so it is not treated as endless speech.
            self._noise = max(self._noise, level / 3.0)
        self.reset()
        return utterance
