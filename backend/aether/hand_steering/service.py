"""HandSteeringService: turns hand gestures into a few safe AETHER actions, without the AR scene.

Safety rules:
- off until the user switches it on, and never switched on again after a restart;
- no gesture can approve anything (R1–R4) and nothing here can click;
- scrolling and moving the cursor stop over windows from the hard R4 denylist;
- Esc (in any application) and the Kill-Switch release the camera at once.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aether.camera.adapter import CameraFrame, CaptureConfig
from aether.camera.gestures import HandGestureClassifier, is_pointing, palm_center
from aether.camera.models import CameraMode, GestureType, HandLandmark
from aether.camera.pipeline import MODE_LABELS, CameraPipeline
from aether.database.sqlite_store import SQLiteStore
from aether.hand_steering.pointer import PointerAdapter, WindowsPointer
from aether.tools.ui_automation import classify_sensitive_window

_logger = logging.getLogger("aether.hand_steering")

MODE: CameraMode = "hand_steering"
SETTING_KEY = "hand_steering.settings"

BindableGesture = Literal[
    "open_palm", "pinch", "swipe_left", "swipe_right", "thumbs_up", "thumbs_down"
]
# Deliberately has no "approve" and no "click".
SteeringAction = Literal[
    "none",
    "show_orb",
    "scroll",
    "pause_resume_task",
    "pause_listening",
    "interrupt_speech",
    "deny_approval",
]

DEFAULT_BINDINGS: dict[BindableGesture, SteeringAction] = {
    "open_palm": "pause_resume_task",
    "pinch": "scroll",
    "swipe_left": "pause_listening",
    "swipe_right": "show_orb",
    "thumbs_up": "none",
    "thumbs_down": "deny_approval",
}
_SWIPES = frozenset({"swipe_left", "swipe_right"})

_HOLD_MS = 450.0  # a still pose must be kept this long, so passing hands trigger nothing
_HOLD_MOVE_LIMIT = 0.05
_AFTER_SWIPE_MS = 900.0
_LOST_HAND_MS = 250.0
_SCROLL_SPEED = 2600.0  # wheel units per second for a full-frame hand offset
_CURSOR_MARGIN = 0.2  # the middle 60% of the picture covers the whole screen
_SENSITIVE_CHECK_MS = 300.0


class HandSteeringSettings(BaseModel):
    """Persisted preferences. Whether steering is on is deliberately not one of them."""

    model_config = ConfigDict(extra="ignore")

    sensitivity: float = Field(default=0.65, ge=0.1, le=1.0)
    smoothing: float = Field(default=0.6, ge=0.0, le=0.95)
    deadzone: float = Field(default=0.03, ge=0.0, le=0.15)
    cursor_enabled: bool = False
    bindings: dict[BindableGesture, SteeringAction] = Field(default_factory=lambda: dict(DEFAULT_BINDINGS))

    @field_validator("bindings")
    @classmethod
    def _complete_bindings(
        cls, value: dict[BindableGesture, SteeringAction]
    ) -> dict[BindableGesture, SteeringAction]:
        for gesture, action in value.items():
            if gesture in _SWIPES and action == "scroll":
                raise ValueError("Przewijanie wymaga gestu, który da się przytrzymać.")
        return {**DEFAULT_BINDINGS, **value}


class HandSteeringService:
    def __init__(
        self,
        store: SQLiteStore,
        pipeline: CameraPipeline,
        *,
        task_manager: Any = None,
        permission_manager: Any = None,
        voice_engine: Any = None,
        pointer: PointerAdapter | None = None,
        session_id_provider: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._pipeline = pipeline
        self._task_manager = task_manager
        self._permission_manager = permission_manager
        self._voice_engine = voice_engine
        self._pointer: PointerAdapter = pointer or WindowsPointer()
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")

        self._lock = threading.Lock()
        self._cached: HandSteeringSettings | None = None  # the database opens after construction
        self._classifier = HandGestureClassifier()
        self._last_gesture: dict[str, Any] | None = None
        self._orb_requests = 0
        self._reset_tracking()

    # --- settings and lifecycle ------------------------------------------------------------------

    @property
    def _settings(self) -> HandSteeringSettings:
        """Current preferences; read from the database once, because every frame needs them."""
        if self._cached is None:
            raw = self._store.get_setting(SETTING_KEY, None)
            try:
                self._cached = HandSteeringSettings.model_validate_json(raw) if raw else HandSteeringSettings()
            except ValueError:
                self._cached = HandSteeringSettings()
        return self._cached

    def get_status(self, *, notice: str | None = None) -> dict[str, Any]:
        with self._lock:
            settings, last_gesture, orb_requests = self._settings, self._last_gesture, self._orb_requests
        return {
            "running": self._pipeline.is_running(MODE),
            "active_mode": self._pipeline.mode,
            "availability_reason": self._pipeline.availability_reason(),
            "error": self._pipeline.error(MODE),
            "notice": notice,
            "settings": {**settings.model_dump(), "camera_index": self._pipeline.get_camera_index()},
            "cameras": [camera.model_dump() for camera in self._pipeline.list_cameras()],
            "last_gesture": last_gesture,
            "orb_requests": orb_requests,
        }

    def update_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        camera_index = changes.pop("camera_index", None)
        camera_changed = camera_index is not None and camera_index != self._pipeline.get_camera_index()
        if camera_index is not None:
            self._pipeline.set_camera_index(camera_index)
        with self._lock:
            current = self._settings.model_dump()
            changes["bindings"] = {**current["bindings"], **changes.get("bindings", {})}
            self._cached = HandSteeringSettings.model_validate({**current, **changes})
            self._store.set_setting(SETTING_KEY, self._cached.model_dump_json())
        if camera_changed and self._pipeline.is_running(MODE):
            return self.start()
        return self.get_status()

    def start(self) -> dict[str, Any]:
        self._reset_tracking()
        result = self._pipeline.start(
            MODE, CaptureConfig(camera_index=self._pipeline.get_camera_index()), self._on_frame
        )
        notice = (
            f"Wyłączono {MODE_LABELS[result.switched_from]} — kamerę przejął Hand Steering."
            if result.switched_from
            else None
        )
        return self.get_status(notice=notice)

    def stop(self) -> dict[str, Any]:
        self._pipeline.stop(MODE)
        return self.get_status()

    # --- per-frame logic (camera thread) ---------------------------------------------------------

    def _reset_tracking(self) -> None:
        self._classifier.reset()
        self._held: GestureType = "none"
        self._held_since = 0.0
        self._held_at = (0.0, 0.0)
        self._held_done = False
        self._static_blocked_until = 0.0
        self._last_hand_ms = 0.0
        self._last_tick_ms = 0.0
        self._smooth: tuple[float, float] | None = None
        self._cursor: tuple[float, float] | None = None
        self._cursor_sent: tuple[float, float] | None = None
        self._scroll_anchor: float | None = None
        self._scroll_rest = 0.0
        self._sensitive_checked_ms = float("-inf")
        self._sensitive_reason: str | None = None

    def _on_frame(self, frame: CameraFrame) -> None:
        if self._pointer.escape_pressed():
            self._pipeline.stop(MODE)
            return
        self.process_hand(frame.hands[0].landmarks if frame.hands else None, time.monotonic() * 1000.0)

    def process_hand(self, landmarks: list[HandLandmark] | None, now_ms: float) -> None:
        """Advance gesture recognition by one frame and run whatever it triggers."""
        with self._lock:
            settings = self._settings
        elapsed = min(0.2, max(0.0, (now_ms - self._last_tick_ms) / 1000.0))
        self._last_tick_ms = now_ms
        if landmarks is None or len(landmarks) != 21:
            # Tracking drops single frames; only a hand that is really gone resets the pose.
            if now_ms - self._last_hand_ms > _LOST_HAND_MS:
                self._held, self._scroll_anchor, self._smooth, self._cursor = "none", None, None, None
            return
        self._last_hand_ms = now_ms
        self._classifier.set_options(sensitivity=settings.sensitivity)
        out = self._classifier.classify(landmarks, timestamp_ms=now_ms, enforce_cooldown=False)

        if out.gesture in _SWIPES:
            if now_ms >= self._static_blocked_until:
                self._trigger(out.gesture, out.confidence, settings)
            self._static_blocked_until = now_ms + _AFTER_SWIPE_MS
            self._held = "none"
            return

        palm = palm_center(landmarks)
        self._smooth = _blend(self._smooth, palm, settings.smoothing)
        self._track_static_gesture(out.gesture, out.confidence, palm, now_ms, elapsed, settings)
        if settings.cursor_enabled and is_pointing(landmarks):
            self._move_cursor(landmarks[8], now_ms, settings)
        else:
            self._cursor = None

    def _track_static_gesture(
        self,
        gesture: GestureType,
        confidence: float,
        palm: tuple[float, float],
        now_ms: float,
        elapsed: float,
        settings: HandSteeringSettings,
    ) -> None:
        if gesture != self._held:
            self._held, self._held_since, self._held_at, self._held_done = gesture, now_ms, palm, False
            self._scroll_anchor = None
        if gesture == "none" or now_ms < self._static_blocked_until:
            self._held_since = now_ms
            return
        if settings.bindings[gesture] == "scroll":
            self._scroll(gesture, confidence, now_ms, elapsed, settings)
            return
        if self._held_done:
            return
        if abs(palm[0] - self._held_at[0]) + abs(palm[1] - self._held_at[1]) > _HOLD_MOVE_LIMIT:
            self._held_since, self._held_at = now_ms, palm
        elif now_ms - self._held_since >= _HOLD_MS:
            self._held_done = True
            self._trigger(gesture, confidence, settings)

    def _scroll(
        self,
        gesture: GestureType,
        confidence: float,
        now_ms: float,
        elapsed: float,
        settings: HandSteeringSettings,
    ) -> None:
        """Joystick-like: the further the hand moves from where the pose began, the faster it goes."""
        assert self._smooth is not None
        if self._scroll_anchor is None:
            if now_ms - self._held_since < _HOLD_MS / 2:
                return
            self._scroll_anchor, self._scroll_rest = self._smooth[1], 0.0
            self._note(gesture, confidence, "scroll", self._sensitive_target(now_ms))
        offset = self._scroll_anchor - self._smooth[1]  # up is positive, like the wheel
        beyond = max(0.0, abs(offset) - settings.deadzone)
        if beyond == 0.0:
            return
        self._scroll_rest += (1 if offset > 0 else -1) * beyond * _SCROLL_SPEED * 2 * settings.sensitivity * elapsed
        amount = int(self._scroll_rest / 30) * 30
        if amount:
            self._scroll_rest -= amount
            if self._sensitive_target(now_ms) is None:
                self._pointer.scroll(amount)

    def _move_cursor(self, tip: HandLandmark, now_ms: float, settings: HandSteeringSettings) -> None:
        def stretch(value: float) -> float:
            return min(1.0, max(0.0, (value - _CURSOR_MARGIN) / (1.0 - 2 * _CURSOR_MARGIN)))

        # The camera faces the user, so the picture is flipped to move with the hand.
        self._cursor = _blend(self._cursor, (stretch(1.0 - tip.x), stretch(tip.y)), settings.smoothing)
        sent = self._cursor_sent
        if sent is not None and max(abs(self._cursor[0] - sent[0]), abs(self._cursor[1] - sent[1])) < (
            settings.deadzone / 4
        ):
            return
        if self._sensitive_target(now_ms) is None:
            self._cursor_sent = self._cursor
            self._pointer.move_to(*self._cursor)

    def _sensitive_target(self, now_ms: float) -> str | None:
        """Reason why the window that would receive the input is off limits (hard R4 denylist)."""
        if now_ms - self._sensitive_checked_ms >= _SENSITIVE_CHECK_MS:
            self._sensitive_checked_ms = now_ms
            self._sensitive_reason = None
            for title, process in self._pointer.target_windows():
                match = classify_sensitive_window(window_title=title, process_name=process)
                if match.blocked:
                    self._sensitive_reason = f"Blokada R4: wrażliwe okno ({match.reason})."
        return self._sensitive_reason

    # --- actions ---------------------------------------------------------------------------------

    def _note(self, gesture: str, confidence: float, action: str, blocked: str | None = None) -> None:
        with self._lock:
            self._last_gesture = {
                "gesture": gesture,
                "confidence": confidence,
                "action": action,
                "blocked_reason": blocked,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

    def _trigger(self, gesture: GestureType, confidence: float, settings: HandSteeringSettings) -> None:
        action = settings.bindings[gesture]
        self._note(gesture, confidence, action)
        if action == "show_orb":
            with self._lock:
                self._orb_requests += 1
        elif action != "none":
            # Pausing may wait for a running step; the camera thread must stay responsive.
            threading.Thread(target=self._perform, args=(action,), name="aether-steering", daemon=True).start()

    def _perform(self, action: SteeringAction) -> None:
        try:
            if action == "pause_resume_task":
                self._pause_or_resume()
            elif action == "deny_approval":
                pending = self._store.list_pending_approvals()
                if pending:
                    self._permission_manager.decide_approval(
                        pending[0]["id"], approved=False, reason="Odrzucono gestem dłoni (Hand Steering)."
                    )
            elif action == "pause_listening":
                self._voice_engine.pause_listening()
            elif action == "interrupt_speech":
                self._voice_engine.interrupt()
        except Exception:
            _logger.exception("Hand Steering action failed: %s", action)

    def _pause_or_resume(self) -> None:
        """An open palm always silences speech; it resumes only a task that is already paused."""
        self._voice_engine.interrupt()
        task = self._store.get_current_task()
        if task is not None and task["status"] == "paused":
            self._task_manager.resume_task(task["id"])
        else:
            self._task_manager.pause_active_tasks()


def _blend(
    previous: tuple[float, float] | None, target: tuple[float, float], smoothing: float
) -> tuple[float, float]:
    if previous is None:
        return target
    return (
        previous[0] * smoothing + target[0] * (1 - smoothing),
        previous[1] * smoothing + target[1] * (1 - smoothing),
    )
