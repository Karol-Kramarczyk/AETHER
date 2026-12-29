"""Pure, deterministic 21-landmark hand gesture classifier (shared by AetherSpace and Hand Steering).

MediaPipe Hands landmark indices:
- 0: WRIST
- 1..4: THUMB (CMC=1, MCP=2, IP=3, TIP=4)
- 5..8: INDEX (MCP=5, PIP=6, DIP=7, TIP=8)
- 9..12: MIDDLE (MCP=9, PIP=10, DIP=11, TIP=12)
- 13..16: RING (MCP=13, PIP=14, DIP=15, TIP=16)
- 17..20: PINKY (MCP=17, PIP=18, DIP=19, TIP=20)

Screen coordinates: x in [0..1] (left -> right), y in [0..1] (top -> bottom).
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Sequence

from aether.camera.models import GestureType, HandLandmark

def _dist2d(a: HandLandmark, b: HandLandmark) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _is_finger_extended(lms: Sequence[HandLandmark], mcp_idx: int, pip_idx: int, tip_idx: int) -> bool:
    d_tip = _dist2d(lms[0], lms[tip_idx])
    return d_tip > _dist2d(lms[0], lms[pip_idx]) * 1.12 and d_tip > _dist2d(lms[0], lms[mcp_idx]) * 1.25


def _is_finger_curled(lms: Sequence[HandLandmark], mcp_idx: int, pip_idx: int, tip_idx: int) -> bool:
    d_tip = _dist2d(lms[0], lms[tip_idx])
    return d_tip <= _dist2d(lms[0], lms[pip_idx]) * 1.02 or d_tip <= _dist2d(lms[0], lms[mcp_idx]) * 1.12


def _palm_scale(lms: Sequence[HandLandmark]) -> float:
    return max(_dist2d(lms[0], lms[9]), 1e-4)


def palm_center(lms: Sequence[HandLandmark]) -> tuple[float, float]:
    """Average of the wrist and the four finger bases."""
    points = [lms[i] for i in (0, 5, 9, 13, 17)]
    return sum(p.x for p in points) / 5.0, sum(p.y for p in points) / 5.0


def pinch_ratio(lms: Sequence[HandLandmark]) -> float:
    """Distance between thumb and index tips relative to the palm size (small = pinched)."""
    return _dist2d(lms[4], lms[8]) / _palm_scale(lms)


def is_open_palm(lms: Sequence[HandLandmark]) -> bool:
    """All four fingers extended and the thumb held away from the index finger (so not a pinch)."""
    fingers = all(_is_finger_extended(lms, *idx) for idx in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)))
    return fingers and _dist2d(lms[4], lms[5]) / _palm_scale(lms) >= 0.35 and pinch_ratio(lms) > 0.5


def is_fist(lms: Sequence[HandLandmark]) -> bool:
    """All four fingers curled; the thumb then rests on the index finger without being a pinch."""
    return all(_is_finger_curled(lms, *idx) for idx in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)))


def is_pointing(lms: Sequence[HandLandmark]) -> bool:
    """Index finger extended while the other three fingers are curled."""
    return _is_finger_extended(lms, 5, 6, 8) and all(
        _is_finger_curled(lms, *idx) for idx in ((9, 10, 12), (13, 14, 16), (17, 18, 20))
    )


@dataclass(frozen=True, slots=True)
class ClassificationOutput:
    gesture: GestureType
    confidence: float


class HandGestureClassifier:
    """Stateless-plus-swipe-history classifier for 4 core gesture families (6 discrete gestures)."""

    def __init__(
        self,
        *,
        sensitivity: float = 0.65,
        mirror_horizontal: bool = True,
        swipe_window_ms: float = 550.0,
        min_swipe_duration_ms: float = 120.0,
        cooldown_ms: float = 450.0,
    ) -> None:
        self._sensitivity = max(0.1, min(1.0, float(sensitivity)))
        self._mirror_horizontal = bool(mirror_horizontal)
        self._swipe_window_ms = float(swipe_window_ms)
        self._min_swipe_duration_ms = float(min_swipe_duration_ms)
        self._cooldown_ms = float(cooldown_ms)
        self._palm_history: deque[tuple[float, float, float]] = deque(maxlen=32)
        self._last_trigger_ms: dict[GestureType, float] = {}

    def set_options(
        self,
        *,
        sensitivity: float | None = None,
        mirror_horizontal: bool | None = None,
    ) -> None:
        if sensitivity is not None:
            self._sensitivity = max(0.1, min(1.0, float(sensitivity)))
        if mirror_horizontal is not None:
            self._mirror_horizontal = bool(mirror_horizontal)

    def reset(self) -> None:
        self._palm_history.clear()
        self._last_trigger_ms.clear()

    def _check_swipe(self, cx: float, cy: float, timestamp_ms: float) -> GestureType | None:
        self._palm_history.append((timestamp_ms, cx, cy))
        while self._palm_history and (timestamp_ms - self._palm_history[0][0]) > self._swipe_window_ms:
            self._palm_history.popleft()

        if len(self._palm_history) < 2:
            return None

        swipe_dx_thr = 0.30 - 0.12 * self._sensitivity  # sens=0.65 -> 0.222
        for t0, x0, y0 in self._palm_history:
            dt = timestamp_ms - t0
            if dt < self._min_swipe_duration_ms:
                continue
            dx = cx - x0
            dy = cy - y0
            if abs(dx) >= swipe_dx_thr and abs(dx) > abs(dy) * 1.8:
                # Clear history after swipe so it does not re-fire continuously.
                self._palm_history.clear()
                effective_dx = -dx if self._mirror_horizontal else dx
                return "swipe_right" if effective_dx > 0 else "swipe_left"
        return None

    def classify(
        self,
        landmarks: Sequence[HandLandmark],
        *,
        timestamp_ms: float | None = None,
        enforce_cooldown: bool = True,
    ) -> ClassificationOutput:
        """Classify 21 hand landmarks into one of the supported gestures."""
        if len(landmarks) != 21:
            return ClassificationOutput(gesture="none", confidence=0.0)

        palm_scale = _palm_scale(landmarks)
        cx, cy = palm_center(landmarks)

        # 1. Temporal swipe detection (when timestamp_ms is provided)
        if timestamp_ms is not None:
            swipe = self._check_swipe(cx, cy, float(timestamp_ms))
            if swipe is not None:
                return self._emit(swipe, 0.90, timestamp_ms, enforce_cooldown)

        index_curled = _is_finger_curled(landmarks, 5, 6, 8)
        middle_curled = _is_finger_curled(landmarks, 9, 10, 12)
        ring_curled = _is_finger_curled(landmarks, 13, 14, 16)
        pinky_curled = _is_finger_curled(landmarks, 17, 18, 20)

        # 2. Pinch: thumb tip (4) and index tip (8) very close relative to palm scale
        pinch_dist = pinch_ratio(landmarks)
        pinch_thr = 0.24 + 0.14 * self._sensitivity  # sens=0.65 -> 0.331
        if pinch_dist <= pinch_thr and not (middle_curled and ring_curled and pinky_curled):
            conf = max(0.65, min(0.99, 1.0 - (pinch_dist / max(pinch_thr * 1.4, 1e-4))))
            return self._emit("pinch", round(conf, 3), timestamp_ms, enforce_cooldown)

        # 3. Thumbs Up / Thumbs Down: all 4 non-thumb fingers curled, thumb extended vertically
        if index_curled and middle_curled and ring_curled and pinky_curled:
            thumb_tip = landmarks[4]
            thumb_mcp = landmarks[2]
            thumb_len = _dist2d(thumb_tip, thumb_mcp) / palm_scale
            dy = thumb_tip.y - thumb_mcp.y
            dx = thumb_tip.x - thumb_mcp.x
            if thumb_len >= 0.42 and abs(dy) > abs(dx) * 1.35:
                gesture: GestureType = "thumbs_up" if dy < 0 else "thumbs_down"
                return self._emit(gesture, 0.92, timestamp_ms, enforce_cooldown)

        # 4. Open Palm
        if is_open_palm(landmarks):
            return self._emit("open_palm", 0.94, timestamp_ms, enforce_cooldown)

        return ClassificationOutput(gesture="none", confidence=0.0)

    def _emit(
        self,
        gesture: GestureType,
        confidence: float,
        timestamp_ms: float | None,
        enforce_cooldown: bool,
    ) -> ClassificationOutput:
        if enforce_cooldown and timestamp_ms is not None and gesture != "none":
            prev = self._last_trigger_ms.get(gesture)
            if prev is not None and (timestamp_ms - prev) < self._cooldown_ms:
                return ClassificationOutput(gesture="none", confidence=0.0)
            self._last_trigger_ms[gesture] = float(timestamp_ms)
        return ClassificationOutput(
            gesture=gesture,
            confidence=confidence,
        )
