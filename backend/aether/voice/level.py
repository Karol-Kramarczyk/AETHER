"""Live loudness of speech and of the microphone for the ring around the Orb. Only numbers, never sound."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

_STALE_SECONDS = 0.25


class LevelMeter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._points: deque[tuple[float, float]] = deque(maxlen=64)

    def push(self, level: float, *, delay: float = 0.0) -> None:
        """``delay`` is the time until the sound leaves the speaker."""
        with self._lock:
            self._points.append((self._clock() + delay, level))

    def clear(self) -> None:
        with self._lock:
            self._points.clear()

    def read(self) -> float:
        now = self._clock()
        with self._lock:
            while len(self._points) > 1 and self._points[1][0] <= now:
                self._points.popleft()
            if not self._points or not (0 <= now - self._points[0][0] <= _STALE_SECONDS):
                return 0.0
            return round(self._points[0][1], 3)
