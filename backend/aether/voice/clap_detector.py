"""Deterministic, pure-Python Double Clap Detector (CPU-only, 0 MB VRAM, zero external deps).

Algorithm:
- Processes mono PCM audio in short windows (default 20 ms at 16 kHz = 320 samples).
- Tracks an adaptive background noise RMS floor (EMA).
- Detects sharp transient impulses whose RMS exceeds both an absolute floor and a
  sensitivity-scaled multiple of the noise floor, AND whose duration does NOT exceed
  ``max_clap_duration_ms`` (rejecting continuous speech, music, or steady hum).
- Triggers a double-clap wake event iff two valid transient claps occur within
  ``min_gap_ms <= (t2 - t1) <= max_gap_ms`` (default 150..600 ms), followed by a
  cooldown period so echoes or triple claps do not double-fire.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True, slots=True)
class DoubleClapConfig:
    """Configuration for the local CPU Double Clap Detector."""

    sample_rate: int = 16000
    frame_ms: int = 20
    sensitivity: float = 0.6
    min_gap_ms: float = 150.0
    max_gap_ms: float = 600.0
    max_clap_duration_ms: float = 120.0
    cooldown_ms: float = 800.0


def pcm16_bytes_to_floats(pcm_bytes: bytes) -> list[float]:
    """Convert little-endian signed 16-bit mono PCM bytes to normalized [-1.0, 1.0] floats."""
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable <= 0:
        return []
    count = usable // 2
    samples = struct.unpack(f"<{count}h", pcm_bytes[:usable])
    return [s / 32768.0 for s in samples]


def _frame_rms(samples: Sequence[float]) -> float:
    if not samples:
        return 0.0
    total = 0.0
    for s in samples:
        total += s * s
    return math.sqrt(total / len(samples))


def _frame_peak(samples: Sequence[float]) -> float:
    peak = 0.0
    for s in samples:
        a = abs(s)
        if a > peak:
            peak = a
    return peak


class DoubleClapDetector:
    """Stateful, deterministic double-clap detector operating on streaming mono audio frames."""

    def __init__(self, config: DoubleClapConfig | None = None) -> None:
        self._config = config or DoubleClapConfig()
        self._noise_rms: float = 0.008
        self._clock_ms: float = 0.0
        self._in_impulse: bool = False
        self._impulse_start_ms: float = 0.0
        self._impulse_peak_rms: float = 0.0
        self._impulse_too_long: bool = False
        self._last_clap_ms: float | None = None
        self._cooldown_until_ms: float = -1.0
        self._pending_samples: list[float] = []

    @property
    def config(self) -> DoubleClapConfig:
        return self._config

    def set_sensitivity(self, sensitivity: float) -> None:
        clamped = max(0.1, min(1.0, float(sensitivity)))
        self._config = DoubleClapConfig(
            sample_rate=self._config.sample_rate,
            frame_ms=self._config.frame_ms,
            sensitivity=clamped,
            min_gap_ms=self._config.min_gap_ms,
            max_gap_ms=self._config.max_gap_ms,
            max_clap_duration_ms=self._config.max_clap_duration_ms,
            cooldown_ms=self._config.cooldown_ms,
        )

    def reset(self) -> None:
        self._noise_rms = 0.008
        self._clock_ms = 0.0
        self._in_impulse = False
        self._impulse_start_ms = 0.0
        self._impulse_peak_rms = 0.0
        self._impulse_too_long = False
        self._last_clap_ms = None
        self._cooldown_until_ms = -1.0
        self._pending_samples.clear()

    def _thresholds(self) -> tuple[float, float, float]:
        """Return (abs_rms_threshold, ratio_threshold, abs_peak_threshold) from sensitivity."""
        sens = max(0.1, min(1.0, self._config.sensitivity))
        # Higher sensitivity -> lower threshold.
        abs_rms = 0.28 - 0.20 * sens  # sens=0.6 -> 0.16, sens=1.0 -> 0.08, sens=0.1 -> 0.26
        ratio = 5.5 - 3.0 * sens      # sens=0.6 -> 3.7, sens=1.0 -> 2.5, sens=0.1 -> 5.2
        abs_peak = 0.42 - 0.26 * sens # sens=0.6 -> 0.264
        return abs_rms, ratio, abs_peak

    def _process_single_frame(self, frame: Sequence[float], frame_start_ms: float) -> bool:
        rms = _frame_rms(frame)
        peak = _frame_peak(frame)
        abs_rms_thr, ratio_thr, abs_peak_thr = self._thresholds()
        dynamic_thr = max(abs_rms_thr, self._noise_rms * ratio_thr)
        release_thr = dynamic_thr * 0.45

        is_loud = rms >= dynamic_thr and peak >= abs_peak_thr
        triggered = False

        if not self._in_impulse:
            if is_loud:
                self._in_impulse = True
                self._impulse_start_ms = frame_start_ms
                self._impulse_peak_rms = rms
                self._impulse_too_long = False
            else:
                # Slowly adapt noise floor when quiet.
                self._noise_rms = 0.94 * self._noise_rms + 0.06 * max(rms, 0.002)
        else:
            duration_ms = (frame_start_ms + self._config.frame_ms) - self._impulse_start_ms
            if rms > self._impulse_peak_rms:
                self._impulse_peak_rms = rms

            if duration_ms > self._config.max_clap_duration_ms and rms >= release_thr:
                # Sustained loud sound (speech / music / steady tone) — NOT a clap!
                self._impulse_too_long = True

            if rms < release_thr:
                # Impulse ended: validate whether it was a crisp transient clap.
                self._in_impulse = False
                if not self._impulse_too_long:
                    clap_time = self._impulse_start_ms
                    if clap_time >= self._cooldown_until_ms:
                        if self._last_clap_ms is not None:
                            gap = clap_time - self._last_clap_ms
                            if self._config.min_gap_ms <= gap <= self._config.max_gap_ms:
                                triggered = True
                                self._last_clap_ms = None
                                self._cooldown_until_ms = clap_time + self._config.cooldown_ms
                            elif gap > self._config.max_gap_ms:
                                # Previous clap expired; treat current clap as the new first clap.
                                self._last_clap_ms = clap_time
                            else:
                                # Too close (< min_gap_ms, e.g. reverberation/echo): ignore second spike.
                                pass
                        else:
                            self._last_clap_ms = clap_time
                self._impulse_too_long = False

        # Expire stale single clap if max_gap_ms has elapsed.
        if (
            self._last_clap_ms is not None
            and (frame_start_ms - self._last_clap_ms) > self._config.max_gap_ms
        ):
            self._last_clap_ms = None

        return triggered

    def process_samples(
        self,
        samples: Sequence[float],
        *,
        timestamp_ms: float | None = None,
    ) -> bool:
        """Process normalized [-1.0, 1.0] mono audio samples; returns True if double clap detected."""
        if timestamp_ms is not None and not self._pending_samples:
            self._clock_ms = float(timestamp_ms)

        frame_len = max(1, int(self._config.sample_rate * self._config.frame_ms / 1000))
        self._pending_samples.extend(float(s) for s in samples)

        detected = False
        while len(self._pending_samples) >= frame_len:
            frame = self._pending_samples[:frame_len]
            del self._pending_samples[:frame_len]
            if self._process_single_frame(frame, self._clock_ms):
                detected = True
            self._clock_ms += float(self._config.frame_ms)
        return detected

    def process_pcm16(
        self,
        pcm_bytes: bytes,
        *,
        timestamp_ms: float | None = None,
    ) -> bool:
        """Process little-endian signed 16-bit mono PCM bytes; returns True if double clap detected."""
        return self.process_samples(pcm16_bytes_to_floats(pcm_bytes), timestamp_ms=timestamp_ms)
