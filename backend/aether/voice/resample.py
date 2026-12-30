"""Streaming conversion of microphone audio to 16 kHz mono PCM16, the format Whisper needs."""

from __future__ import annotations

from typing import Any

TARGET_RATE = 16000
_TAPS = 63


class StreamResampler:
    """Mixes to mono, removes what 16 kHz cannot carry and resamples; blocks join without clicks."""

    def __init__(self, source_rate: int, channels: int = 1) -> None:
        import numpy as np

        if source_rate < 8000 or channels < 1:
            raise ValueError("Nieobsługiwany format mikrofonu.")
        self._np = np
        self._channels = channels
        self._step = source_rate / TARGET_RATE
        self._passthrough = source_rate == TARGET_RATE
        # Windowed-sinc low-pass just below the lower of the two Nyquist frequencies.
        cutoff = 0.46 * min(source_rate, TARGET_RATE) / source_rate
        n = np.arange(_TAPS) - (_TAPS - 1) / 2
        taps = 2 * cutoff * np.sinc(2 * cutoff * n) * np.hamming(_TAPS)
        self._taps = taps / taps.sum()
        self._history = np.zeros(_TAPS - 1)
        self._tail = np.zeros(0)  # filtered samples that still wait for their right neighbour
        self._position = 0.0

    def process(self, pcm: bytes) -> bytes:
        np = self._np
        frame = 2 * self._channels
        samples: Any = np.frombuffer(pcm[: len(pcm) - len(pcm) % frame], dtype="<i2").astype(np.float64)
        if self._channels > 1:
            samples = samples.reshape(-1, self._channels).mean(axis=1)
        if not samples.size:
            return b""
        if not self._passthrough:
            padded = np.concatenate([self._history, samples])
            self._history = padded[-(_TAPS - 1) :]
            filtered = np.concatenate([self._tail, np.convolve(padded, self._taps, mode="valid")])
            positions = np.arange(self._position, filtered.size - 1, self._step)
            samples = np.interp(positions, np.arange(filtered.size), filtered)
            following = positions[-1] + self._step if positions.size else self._position
            keep_from = min(int(following), filtered.size - 1)
            self._tail = filtered[keep_from:]
            self._position = following - keep_from
        return np.clip(np.rint(samples), -32768, 32767).astype("<i2").tobytes()
