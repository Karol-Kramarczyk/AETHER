"""Hears the user over AETHER's own voice, so that speaking up interrupts a reply instead of being ignored."""

from __future__ import annotations

from collections import deque

from aether.voice.segmenter import rms_pcm16

# Speech at the microphone while something plays has to be clearly louder than the speaker echo.
_MIN_LEVEL = 0.018
_OVER_ECHO = 1.55
_NEEDED_MS = 220.0
_LEARN_MS = 240.0
_KEEP_MS = 800.0
_OUTPUT_AUDIBLE = 0.04
_MAX_ECHO = 0.12


class BargeInGate:
    """Learns how loud the speakers are at the microphone and opens for user speech without ratcheting.

    With headphones the learned echo is near zero and the plain threshold applies.
    """

    def __init__(self, sample_rate: int = 16000) -> None:
        self._rate = sample_rate
        self.reset()

    def reset(self) -> None:
        self._echo = 0.0
        self._learned_ms = 0.0
        self._over_ms = 0.0
        self._blocks: deque[bytes] = deque()
        self._kept_ms = 0.0

    @property
    def threshold(self) -> float:
        return max(_MIN_LEVEL, self._echo * _OVER_ECHO)

    def feed(self, pcm: bytes, output_level: float) -> list[bytes] | None:
        """The last moments of sound once the user is clearly speaking, otherwise None."""
        block_ms = len(pcm) / 2 / self._rate * 1000.0
        if block_ms <= 0:
            return None
        self._blocks.append(pcm)
        self._kept_ms += block_ms
        while self._kept_ms > _KEEP_MS and len(self._blocks) > 1:
            self._kept_ms -= len(self._blocks.popleft()) / 2 / self._rate * 1000.0
        level = rms_pcm16(pcm)
        playing = output_level > _OUTPUT_AUDIBLE
        if playing and self._learned_ms < _LEARN_MS:
            self._learned_ms += block_ms
            if self._echo == 0.0:
                self._echo = min(_MAX_ECHO, level)
            else:
                self._echo = min(_MAX_ECHO, self._echo + 0.35 * (level - self._echo))
            self._over_ms = 0.0
            return None
        if level > self.threshold:
            self._over_ms += block_ms
            if self._over_ms >= _NEEDED_MS:
                blocks = list(self._blocks)
                self.reset()
                return blocks
            return None
        self._over_ms = 0.0
        if playing:
            # Adapt slowly only to steady background echo; never ratchet up on speech onset.
            if level < self.threshold * 0.75:
                self._echo = min(_MAX_ECHO, 0.96 * self._echo + 0.04 * level)
        else:
            self._echo *= 0.95
        return None
