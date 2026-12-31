"""Voice effects applied to PCM16 speech while it plays, block by block, whatever engine produced it.

Each block is processed right before it is written to the speaker, so interrupting speech stays as fast as without
an effect. Only NumPy is needed; without it speech plays unchanged.
"""

from __future__ import annotations

import functools
import math
from typing import TYPE_CHECKING, Any, Literal, get_args

if TYPE_CHECKING:
    import numpy as np

VoiceEffect = Literal["aether_ai", "natural", "assistant", "robot", "radio"]
VOICE_EFFECTS: tuple[str, ...] = get_args(VoiceEffect)
DEFAULT_EFFECT = "aether_ai"

_TAPS = 512
_COMB_SECONDS = 0.017
_COMB_FEEDBACK = 0.45
_COMB_MIX = 0.16
_REFLECTION_SECONDS = 0.012
_REFLECTION_MIX = 0.06
_CEILING = 0.98


def _numpy() -> Any:
    try:
        import numpy
    except ImportError:
        return None
    return numpy


@functools.lru_cache(maxsize=16)
def _filter(effect: str, sample_rate: int) -> np.ndarray:
    """Minimum-phase FIR (no audible delay) with the magnitude described for the effect."""
    import numpy as np

    size = 8192
    freq = np.maximum(np.fft.rfftfreq(size, 1 / sample_rate), 1.0)

    def high_pass(cutoff: float, order: int) -> np.ndarray:
        return 1 / np.sqrt(1 + (cutoff / freq) ** (2 * order))

    def bell(center: float, gain_db: float, octaves: float) -> np.ndarray:
        return 10 ** (gain_db / 20 * np.exp(-0.5 * (np.log2(freq / center) / octaves) ** 2))

    if effect == "radio":
        magnitude = high_pass(300, 4) / np.sqrt(1 + (freq / 3400) ** 8) * bell(1800, 3.0, 0.8)
    else:
        magnitude = high_pass(110, 2) * bell(2500, 3.5, 0.7)
    # Real cepstrum folded onto positive time gives the minimum-phase response of the same magnitude.
    cepstrum = np.fft.irfft(np.log(np.maximum(magnitude, 1e-4)), size)
    cepstrum[1 : size // 2] *= 2
    cepstrum[size // 2 + 1 :] = 0
    response = np.fft.irfft(np.exp(np.fft.rfft(cepstrum)), size)[:_TAPS]
    fade = _TAPS // 4
    response[-fade:] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, fade))
    return response


class _Chain:
    """Filter, compressor and optional echo with the state they need between blocks."""

    def __init__(self, effect: str, sample_rate: int, past: np.ndarray) -> None:
        import numpy as np

        self.effect = effect
        self._np = np
        self._fir = _filter(effect, sample_rate) if effect != "natural" else None
        self._past = past
        self._envelope = 0.0
        self._gain = 1.0
        self._window = max(1, int(sample_rate * 0.005))
        echo = {"robot": _COMB_SECONDS, "aether_ai": _REFLECTION_SECONDS}.get(effect)
        self._delay = np.zeros(max(1, int(sample_rate * echo))) if echo else None

    def process(self, block: np.ndarray) -> np.ndarray:
        np = self._np
        if self._fir is None:
            return block
        joined = np.concatenate((self._past, block))
        self._past = joined[-(_TAPS - 1) :]
        out = self._compress(np.convolve(joined, self._fir, mode="valid"))
        if self._delay is not None:
            out = self._comb(out) if self.effect == "robot" else self._reflect(out)
        return self._limit(out)

    def _compress(self, block: np.ndarray) -> np.ndarray:
        """Gentle 2:1 above −22 dBFS with 3 dB of make-up gain."""
        np = self._np
        out = np.empty_like(block)
        for start in range(0, len(block), self._window):
            part = block[start : start + self._window]
            level = float(np.sqrt(np.mean(part * part)))
            self._envelope += (level - self._envelope) * (0.6 if level > self._envelope else 0.05)
            over_db = max(0.0, 20 * math.log10(max(self._envelope, 1e-6)) + 22)
            target = 10 ** ((3 - over_db / 2) / 20)
            out[start : start + self._window] = part * np.linspace(self._gain, target, len(part), endpoint=False)
            self._gain = target
        return out

    def _comb(self, block: np.ndarray) -> np.ndarray:
        """Metallic echo of 17 ms mixed quietly under the voice."""
        out = self._np.empty_like(block)
        size = len(self._delay)
        for start in range(0, len(block), size):
            part = block[start : start + size]
            echo = self._delay[: len(part)]
            wet = part * _COMB_FEEDBACK + echo * _COMB_FEEDBACK
            out[start : start + size] = part * (1 - _COMB_MIX) + echo * _COMB_MIX * 2
            self._delay = self._np.concatenate((self._delay[len(part) :], wet))
        return out

    def _reflect(self, block: np.ndarray) -> np.ndarray:
        """One very quiet reflection after 12 ms: the voice sounds slightly artificial, not metallic."""
        joined = self._np.concatenate((self._delay, block))
        self._delay = joined[len(block) :]
        return block * (1 - _REFLECTION_MIX) + joined[: len(block)] * _REFLECTION_MIX

    def _limit(self, block: np.ndarray) -> np.ndarray:
        """Leaves quiet samples alone and bends loud ones below full scale."""
        np = self._np
        size = np.abs(block)
        bent = 0.8 + (_CEILING - 0.8) * np.tanh((size - 0.8) / (_CEILING - 0.8))
        return np.where(size > 0.8, np.sign(block) * bent, block)


class VoiceProcessor:
    """Processes one utterance; the effect may change at any block and fades in over that block."""

    def __init__(self, sample_rate: int, effect: str = "natural") -> None:
        self._np = _numpy()
        self._rate = sample_rate
        self._history = None if self._np is None else self._np.zeros(_TAPS - 1)
        self._chain = None if self._np is None else _Chain(effect, sample_rate, self._history)

    def process(self, pcm: bytes, effect: str) -> bytes:
        np = self._np
        if np is None or not pcm or (effect == "natural" and self._chain.effect == "natural"):
            if np is not None and pcm:
                self._remember(np.frombuffer(pcm, dtype="<i2") / 32768.0)
            return pcm
        block = np.frombuffer(pcm, dtype="<i2") / 32768.0
        out = self._chain.process(block)
        if effect != self._chain.effect:
            self._chain = _Chain(effect, self._rate, self._history)
            fade = np.linspace(0, 1, len(block))
            out = out * (1 - fade) + self._chain.process(block) * fade
        self._remember(block)
        return np.clip(np.rint(out * 32768.0), -32768, 32767).astype("<i2").tobytes()

    def _remember(self, block: np.ndarray) -> None:
        self._history = self._np.concatenate((self._history, block))[-(_TAPS - 1) :]


def loudness(pcm: bytes) -> float:
    """RMS of PCM16 on a 0–1 scale that follows perceived loudness: −50 dBFS is 0, −10 dBFS is 1."""
    np = _numpy()
    if np is None or len(pcm) < 2:
        return 0.0
    samples = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype="<i2") / 32768.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    return min(1.0, max(0.0, (20 * math.log10(max(rms, 1e-6)) + 50) / 40))
