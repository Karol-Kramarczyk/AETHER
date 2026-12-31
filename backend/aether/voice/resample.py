"""Streaming conversion of microphone audio to 16 kHz mono PCM16, the format Whisper needs."""

from __future__ import annotations

from math import ceil, gcd
from typing import Any

TARGET_RATE = 16000
# Zero crossings of the filter on each side; 40 of them stop everything above 8 kHz without touching speech.
_HALF_WIDTH = 40
_DC_SECONDS = 0.5


class StreamResampler:
    """Mixes to mono, removes the constant offset and what 16 kHz cannot carry, and resamples exactly.

    A polyphase windowed-sinc filter: every output sample has its own set of weights, so 44.1 kHz is as clean as 48 kHz.
    State is kept between blocks, which therefore join without clicks.
    """

    def __init__(self, source_rate: int, channels: int = 1) -> None:
        import numpy as np

        if source_rate < 8000 or channels < 1:
            raise ValueError("Nieobsługiwany format mikrofonu.")
        self._np = np
        self._channels = channels
        self._rate = source_rate
        self._passthrough = source_rate == TARGET_RATE
        common = gcd(source_rate, TARGET_RATE)
        self._up, self._down = TARGET_RATE // common, source_rate // common
        ratio = max(1.0, source_rate / TARGET_RATE)
        self._half = ceil(_HALF_WIDTH * ratio)
        cutoff = 0.47 * min(source_rate, TARGET_RATE) / source_rate
        offsets = np.arange(-self._half + 1, self._half + 1)
        distance = offsets[None, :] - np.arange(self._up)[:, None] / self._up
        weights = 2 * cutoff * np.sinc(2 * cutoff * distance) * (0.54 + 0.46 * np.cos(np.pi * distance / self._half))
        self._weights = weights / weights.sum(axis=1, keepdims=True)
        self._buffer = np.zeros(self._half - 1)
        self._position = 0  # of the next output sample, in 1/up of an input sample
        self._offset: float | None = None

    def _without_offset(self, samples: Any) -> Any:
        """Cheap microphones add a constant; the estimate moves slowly and without steps."""
        np, mean = self._np, float(samples.mean())
        before = mean if self._offset is None else self._offset
        share = min(1.0, samples.size / (self._rate * _DC_SECONDS))
        self._offset = before + (mean - before) * share
        return samples - np.linspace(before, self._offset, samples.size)

    def process(self, pcm: bytes) -> bytes:
        np = self._np
        frame = 2 * self._channels
        samples: Any = np.frombuffer(pcm[: len(pcm) - len(pcm) % frame], dtype="<i2").astype(np.float64)
        if self._channels > 1:
            samples = samples.reshape(-1, self._channels).mean(axis=1)
        if not samples.size:
            return b""
        samples = self._without_offset(samples)
        if not self._passthrough:
            self._buffer = np.concatenate([self._buffer, samples])
            width = 2 * self._half
            last = (self._buffer.size - width) * self._up
            positions = np.arange(self._position, last + 1, self._down) if last >= self._position else np.zeros(0, int)
            starts, phases = positions // self._up, positions % self._up
            windows = np.lib.stride_tricks.sliding_window_view(self._buffer, width) if positions.size else None
            samples = np.einsum("ij,ij->i", windows[starts], self._weights[phases]) if positions.size else np.zeros(0)
            following = int(positions[-1]) + self._down if positions.size else self._position
            drop = min(following // self._up, self._buffer.size)
            self._buffer = self._buffer[drop:]
            self._position = following - drop * self._up
        peak = float(np.abs(samples).max()) if samples.size else 0.0
        if peak > 32767:
            samples = samples * (32767 / peak)  # the filter may overshoot a full-scale signal; it must not be cut flat
        return np.rint(samples).astype("<i2").tobytes()


def is_clipped(pcm: bytes) -> bool:
    """True when the signal sits at the end of the scale: the microphone is too loud and speech is distorted."""
    import numpy as np

    samples = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype="<i2").astype(np.int32)
    return bool((np.abs(samples) >= 32700).sum() >= 4)
