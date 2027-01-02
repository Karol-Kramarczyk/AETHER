"""Optional CPU-only camera + MediaPipe Hands adapter (0 MB VRAM)."""

from __future__ import annotations

import importlib.util
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from aether.camera.models import CameraDeviceInfo, HandLandmark
from aether.config.settings import default_data_dir

HAND_MODEL_FILENAME = "hand_landmarker.task"
_JPEG_QUALITY = 75


@dataclass(frozen=True, slots=True)
class CaptureConfig:
    camera_index: int = 0
    width: int = 640
    height: int = 360
    fps: int = 20
    num_hands: int = 1  # 0: only the picture, without MediaPipe
    preview: bool = False


@dataclass(frozen=True, slots=True)
class Hand:
    landmarks: list[HandLandmark]
    side: str = ""


@dataclass(frozen=True, slots=True)
class CameraFrame:
    """One processed frame; the picture is present only when a preview was requested."""

    width: int
    height: int
    hands: list[Hand] = field(default_factory=list)
    jpeg: bytes | None = None


class CameraAdapter(Protocol):
    """Contract for local camera capture with hand tracking. Used by one thread at a time."""

    def availability_reason(self) -> str | None: ...

    def open_error(self) -> str | None: ...

    def list_cameras(self) -> list[CameraDeviceInfo]: ...

    def open(self, config: CaptureConfig) -> bool: ...

    def read(self) -> CameraFrame | None: ...

    def close(self) -> None: ...


class OpenCVCameraAdapter:
    """OpenCV capture + MediaPipe Hands. Frames stay in RAM: never uploaded, never saved to disk."""

    def __init__(self, *, models_dir: Path | None = None) -> None:
        self._model_path = (models_dir or default_data_dir() / "models") / HAND_MODEL_FILENAME
        self._config = CaptureConfig()
        self._cap: Any = None
        self._landmarker: Any = None
        self._last_timestamp_ms = 0
        self._next_frame_at = 0.0
        self._open_error: str | None = None

    def availability_reason(self, *, hands: bool = True) -> str | None:
        needed = (("cv2", "opencv-python"), *((("mediapipe", "mediapipe"),) if hands else ()))
        missing = [package for module, package in needed if importlib.util.find_spec(module) is None]
        if missing:
            return (
                f"Brak opcjonalnych pakietów kamery ({', '.join(missing)}). "
                "Zainstaluj w backend\\.venv: pip install mediapipe (zawiera OpenCV)"
            )
        if hands and not self._model_path.is_file():
            return (
                "Brak lokalnego modelu dłoni MediaPipe. Uruchom: "
                "backend\\.venv\\Scripts\\python.exe scripts\\media_setup.py"
            )
        return None

    def open_error(self) -> str | None:
        return self._open_error

    def list_cameras(self) -> list[CameraDeviceInfo]:
        available = importlib.util.find_spec("cv2") is not None
        names = ("Kamera domyślna (0)", "Kamera USB / Telefon (1)", "Kamera dodatkowa (2)")
        return [CameraDeviceInfo(index=i, name=name, available=available) for i, name in enumerate(names)]

    def _open_capture(self, config: CaptureConfig) -> Any:
        import cv2  # type: ignore[import-not-found]

        # DirectShow opens webcams in ~1 s; the default MSMF backend can take much longer.
        cap = cv2.VideoCapture(config.camera_index, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
        # USB 2.0 webcams reach 30 fps above 640x480 only with MJPG.
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)
        cap.set(cv2.CAP_PROP_FPS, 30)
        return cap

    def _load_landmarker(self, num_hands: int) -> Any:
        from mediapipe.tasks import python as mp_tasks  # type: ignore[import-not-found]
        from mediapipe.tasks.python import vision  # type: ignore[import-not-found]

        return vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                # Loaded from a buffer: native code cannot open paths with non-ASCII characters.
                base_options=mp_tasks.BaseOptions(
                    model_asset_buffer=self._model_path.read_bytes(),
                    delegate=mp_tasks.BaseOptions.Delegate.CPU,
                ),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=num_hands,
                min_hand_detection_confidence=0.6,
                min_tracking_confidence=0.5,
            )
        )

    def open(self, config: CaptureConfig) -> bool:
        self.close()
        self._config = config
        self._open_error = self.availability_reason(hands=config.num_hands > 0)
        if self._open_error is not None:
            return False
        try:
            # The model loads first, so the camera light goes on only when everything else is ready.
            if config.num_hands > 0:
                self._landmarker = self._load_landmarker(config.num_hands)
            self._cap = self._open_capture(config)
            if not self._cap.isOpened():
                self.close()
                self._open_error = (
                    f"Kamera {config.camera_index} jest niedostępna lub zajęta przez inny program."
                )
                return False
            self._next_frame_at = 0.0
            return True
        except Exception as exc:
            self.close()
            self._open_error = f"Nie udało się uruchomić kamery: {exc}"
            return False

    def read(self) -> CameraFrame | None:
        """Return the newest frame, dropping undecoded ones to keep the configured frame rate."""
        import cv2  # type: ignore[import-not-found]

        if self._cap is None:
            return None
        while True:
            if not self._cap.grab():
                return None
            now = time.monotonic()
            # Half a camera frame of tolerance, otherwise 30 fps would alias down to 15.
            if now >= self._next_frame_at - 0.016:
                break
        self._next_frame_at = max(now, self._next_frame_at) + 1.0 / self._config.fps
        ok, image = self._cap.retrieve()
        if not ok or image is None:
            return None

        height, width = image.shape[:2]
        if width > self._config.width:  # the camera chose a bigger mode than requested
            height, width = round(height * self._config.width / width), self._config.width
            image = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
        hands = self._find_hands(image, now) if self._landmarker is not None else []
        jpeg = None
        if self._config.preview:
            encoded, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, _JPEG_QUALITY])
            jpeg = data.tobytes() if encoded else None
        return CameraFrame(width=width, height=height, hands=hands, jpeg=jpeg)

    def _find_hands(self, image: Any, now: float) -> list[Hand]:
        import cv2  # type: ignore[import-not-found]
        import mediapipe as mp  # type: ignore[import-not-found]

        # VIDEO mode requires strictly increasing timestamps.
        self._last_timestamp_ms = max(self._last_timestamp_ms + 1, int(now * 1000))
        result = self._landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(image, cv2.COLOR_BGR2RGB)),
            self._last_timestamp_ms,
        )
        return [
            Hand(
                landmarks=[HandLandmark(x=float(p.x), y=float(p.y), z=float(p.z or 0.0)) for p in points],
                side=side[0].category_name if side else "",
            )
            for points, side in zip(result.hand_landmarks, result.handedness)
        ]

    def close(self) -> None:
        cap, self._cap = self._cap, None
        landmarker, self._landmarker = self._landmarker, None
        # The device goes first: the camera light must not wait for anything else.
        for release in (cap.release if cap is not None else None, landmarker.close if landmarker else None):
            if release is not None:
                try:
                    release()
                except Exception:
                    pass
