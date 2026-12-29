"""Optional CPU-only camera + MediaPipe Hands adapter for AETHER HoloDesk (0 MB VRAM)."""

from __future__ import annotations

import importlib.util
from typing import Protocol

from aether.holodesk.models import CameraDeviceInfo, HandLandmark


class HoloDeskCameraAdapter(Protocol):
    """Contract for local CPU-only camera + hand landmark extraction."""

    def is_opencv_available(self) -> bool: ...

    def is_mediapipe_available(self) -> bool: ...

    def availability_reason(self) -> str | None: ...

    def list_cameras(self) -> list[CameraDeviceInfo]: ...

    def open(self, camera_index: int) -> bool: ...

    def read_hand_landmarks(self) -> list[HandLandmark] | None: ...

    def close(self) -> None: ...


class OpenCVCameraAdapter:
    """Lazy-loading OpenCV + MediaPipe Hands adapter running strictly on CPU (0 MB VRAM).

    Never uploads video frames to the cloud and never saves frames to disk.
    """

    def __init__(self) -> None:
        self._cap = None
        self._hands = None

    def is_opencv_available(self) -> bool:
        return importlib.util.find_spec("cv2") is not None

    def is_mediapipe_available(self) -> bool:
        return importlib.util.find_spec("mediapipe") is not None

    def availability_reason(self) -> str | None:
        missing: list[str] = []
        if not self.is_opencv_available():
            missing.append("opencv-python")
        if not self.is_mediapipe_available():
            missing.append("mediapipe")
        if missing:
            return (
                f"Brak opcjonalnych pakietów HoloDesk ({', '.join(missing)}). "
                "Zainstaluj: pip install opencv-python mediapipe"
            )
        return None

    def list_cameras(self) -> list[CameraDeviceInfo]:
        return [
            CameraDeviceInfo(index=0, name="Kamera domyślna (0)", available=self.is_opencv_available()),
            CameraDeviceInfo(index=1, name="Kamera USB / Telefon (1)", available=self.is_opencv_available()),
            CameraDeviceInfo(index=2, name="Kamera dodatkowa (2)", available=self.is_opencv_available()),
        ]

    def open(self, camera_index: int) -> bool:
        if not (self.is_opencv_available() and self.is_mediapipe_available()):
            return False
        self.close()
        try:
            import cv2  # type: ignore[import-not-found]
            import mediapipe as mp  # type: ignore[import-not-found]

            cap = cv2.VideoCapture(int(camera_index))
            if not cap.isOpened():
                cap.release()
                return False
            self._cap = cap
            self._hands = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=1,
                model_complexity=0,
                min_detection_confidence=0.6,
                min_tracking_confidence=0.5,
            )
            return True
        except Exception:
            self.close()
            return False

    def read_hand_landmarks(self) -> list[HandLandmark] | None:
        if self._cap is None or self._hands is None:
            return None
        try:
            import cv2  # type: ignore[import-not-found]

            ok, frame = self._cap.read()
            if not ok or frame is None:
                return None
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = self._hands.process(rgb)
            if not result.multi_hand_landmarks:
                return None
            first = result.multi_hand_landmarks[0]
            return [
                HandLandmark(x=float(lm.x), y=float(lm.y), z=float(lm.z))
                for lm in first.landmark
            ]
        except Exception:
            return None

    def close(self) -> None:
        if self._hands is not None:
            try:
                self._hands.close()
            except Exception:
                pass
            self._hands = None
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
