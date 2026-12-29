"""HoloDeskService: orchestrates CPU-only camera loop, gesture classification, and R2-only approval safety."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Sequence

from aether.database.sqlite_store import SQLiteStore
from aether.holodesk.camera import HoloDeskCameraAdapter, OpenCVCameraAdapter
from aether.holodesk.classifier import HoloDeskGestureClassifier
from aether.holodesk.models import (
    GestureDetection,
    HandLandmark,
    HoloDeskSettings,
    HoloDeskStatusResponse,
)

SETTING_HOLODESK_ENABLED = "holodesk.enabled"
SETTING_HOLODESK_CAMERA_INDEX = "holodesk.camera_index"
SETTING_HOLODESK_SENSITIVITY = "holodesk.sensitivity"
SETTING_HOLODESK_MIRROR = "holodesk.mirror_horizontal"


class HoloDeskService:
    """Strictly local CPU hand-gesture controller with hard R3 click-only security enforcement."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        camera_adapter: HoloDeskCameraAdapter | None = None,
        classifier: HoloDeskGestureClassifier | None = None,
        task_manager: Any = None,
        permission_manager: Any = None,
        voice_engine: Any = None,
        session_id_provider: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._camera: HoloDeskCameraAdapter = camera_adapter or OpenCVCameraAdapter()
        self._classifier: HoloDeskGestureClassifier = classifier or HoloDeskGestureClassifier()
        self._task_manager = task_manager
        self._permission_manager = permission_manager
        self._voice_engine = voice_engine
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")

        self._lock = threading.RLock()
        self._running = False
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._last_gesture: GestureDetection | None = None

    def _sid(self) -> str | None:
        sid = self._session_id_provider()
        return sid if sid and sid != "uninitialized" else None

    def _load_settings(self) -> HoloDeskSettings:
        enabled = (self._store.get_setting(SETTING_HOLODESK_ENABLED, "false") or "false").lower() == "true"
        try:
            cam_idx = max(0, min(16, int(self._store.get_setting(SETTING_HOLODESK_CAMERA_INDEX, "0") or "0")))
        except ValueError:
            cam_idx = 0
        try:
            sens = max(0.1, min(1.0, float(self._store.get_setting(SETTING_HOLODESK_SENSITIVITY, "0.65") or "0.65")))
        except ValueError:
            sens = 0.65
        mirror = (self._store.get_setting(SETTING_HOLODESK_MIRROR, "true") or "true").lower() == "true"
        return HoloDeskSettings(
            enabled=enabled,
            camera_index=cam_idx,
            sensitivity=round(sens, 2),
            mirror_horizontal=mirror,
        )

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            settings = self._load_settings()
            resp = HoloDeskStatusResponse(
                enabled=settings.enabled,
                running=self._running,
                mediapipe_available=self._camera.is_mediapipe_available(),
                opencv_available=self._camera.is_opencv_available(),
                availability_reason=self._camera.availability_reason(),
                settings=settings,
                cameras=self._camera.list_cameras(),
                last_gesture=self._last_gesture,
            )
            return resp.model_dump()

    def update_settings(
        self,
        *,
        enabled: bool | None = None,
        camera_index: int | None = None,
        sensitivity: float | None = None,
        mirror_horizontal: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if enabled is not None:
                self._store.set_setting(SETTING_HOLODESK_ENABLED, "true" if enabled else "false")
            if camera_index is not None:
                cam = max(0, min(16, int(camera_index)))
                self._store.set_setting(SETTING_HOLODESK_CAMERA_INDEX, str(cam))
            if sensitivity is not None:
                sens = max(0.1, min(1.0, float(sensitivity)))
                self._store.set_setting(SETTING_HOLODESK_SENSITIVITY, f"{sens:.2f}")
                self._classifier.set_options(sensitivity=sens)
            if mirror_horizontal is not None:
                self._store.set_setting(SETTING_HOLODESK_MIRROR, "true" if mirror_horizontal else "false")
                self._classifier.set_options(mirror_horizontal=mirror_horizontal)

        if enabled is False:
            self.stop()
        elif enabled is True:
            self.start()
        return self.get_status()

    def start(self) -> dict[str, Any]:
        """Start local CPU camera loop if OpenCV + MediaPipe are available."""
        with self._lock:
            settings = self._load_settings()
            self._classifier.set_options(
                sensitivity=settings.sensitivity,
                mirror_horizontal=settings.mirror_horizontal,
            )
            if self._running:
                return self.get_status()
            if not self._camera.open(settings.camera_index):
                self._running = False
                return self.get_status()

            self._stop_event.clear()
            self._running = True
            self._worker = threading.Thread(
                target=self._capture_loop,
                name="aether-holodesk-cpu",
                daemon=True,
            )
            self._worker.start()
            return self.get_status()

    def stop(self) -> dict[str, Any]:
        """Immediately stop camera loop and release local webcam handle."""
        with self._lock:
            self._stop_event.set()
            worker = self._worker
            self._worker = None
            self._running = False
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.5)
        self._camera.close()
        self._classifier.reset()
        return self.get_status()

    def _capture_loop(self) -> None:
        while not self._stop_event.is_set():
            lms = self._camera.read_hand_landmarks()
            if lms is not None and len(lms) == 21:
                self.evaluate_landmarks(lms, timestamp_ms=time.monotonic() * 1000.0)
            self._stop_event.wait(timeout=0.05)

    def evaluate_landmarks(
        self,
        landmarks: Sequence[HandLandmark],
        *,
        timestamp_ms: float | None = None,
        enforce_cooldown: bool = True,
    ) -> GestureDetection:
        """Classify a 21-landmark frame and execute the corresponding safe AETHER action."""
        settings = self._load_settings()
        self._classifier.set_options(
            sensitivity=settings.sensitivity,
            mirror_horizontal=settings.mirror_horizontal,
        )
        out = self._classifier.classify(
            landmarks,
            timestamp_ms=timestamp_ms,
            enforce_cooldown=enforce_cooldown,
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        blocked_reason: str | None = None

        if out.gesture == "open_palm":
            if self._task_manager is not None and hasattr(self._task_manager, "pause_active_tasks"):
                self._task_manager.pause_active_tasks()
            if self._voice_engine is not None and hasattr(self._voice_engine, "interrupt"):
                try:
                    self._voice_engine.interrupt()
                except Exception:
                    pass

        elif out.gesture in {"thumbs_up", "thumbs_down"} and self._permission_manager is not None:
            pending = self._store.list_pending_approvals()
            if pending:
                top = pending[0]
                risk = str(top.get("risk_level") or "R3").upper()
                if out.gesture == "thumbs_down":
                    self._permission_manager.decide_approval(
                        top["id"],
                        approved=False,
                        reason="Odrzucono gestem HoloDesk (thumbs_down).",
                    )
                elif risk in {"R1", "R2"}:
                    self._permission_manager.decide_approval(
                        top["id"],
                        approved=True,
                        reason=f"Zatwierdzono gestem HoloDesk (thumbs_up, {risk}).",
                    )
                else:
                    # HARD SECURITY INVARIANT: R3/R4 NEVER approved by hand gesture!
                    blocked_reason = (
                        f"Operacja poziomu {risk} zawsze wymaga ręcznego kliknięcia przycisku Zatwierdź "
                        "(gest thumbs_up dozwolony wyłącznie dla R2)."
                    )
                    self._store.record_security_event(
                        session_id=self._sid(),
                        task_id=top.get("task_id"),
                        step_id=top.get("step_id"),
                        tool_name=top.get("tool_name"),
                        risk_level=risk,
                        decision="holodesk_r3_gesture_blocked",
                        reason=blocked_reason,
                    )

        detection = GestureDetection(
            gesture=out.gesture,
            confidence=out.confidence,
            action=None if blocked_reason else out.action,
            blocked_reason=blocked_reason,
            timestamp=now_iso,
        )
        if out.gesture != "none":
            with self._lock:
                self._last_gesture = detection
        return detection
