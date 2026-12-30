"""AetherSpaceService: camera preview frames and hand landmarks for the AR scene in the UI.

The scene interprets the hands itself, inside its own windows. Nothing here can move the Windows
cursor, answer an approval or run a tool.
"""

from __future__ import annotations

import base64
import threading
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from aether.camera.adapter import CameraFrame, CaptureConfig
from aether.camera.gestures import is_fist, is_open_palm, pinch_ratio
from aether.camera.models import CameraMode
from aether.camera.pipeline import MODE_LABELS, CameraPipeline
from aether.database.sqlite_store import SQLiteStore

MODE: CameraMode = "aether_space"
PreviewSize = Literal["640x360", "960x540", "1280x720"]
PreviewFps = Literal[15, 24, 30]

_SETTING_PREFIX = "aether_space."
# The preview asks for every next frame. If it stops asking (closed or crashed window), the camera
# must not stay on.
_ABANDONED_AFTER_SECONDS = 5.0


class AetherSpaceSettings(BaseModel):
    """Persisted preferences. Whether the camera is on is deliberately not one of them."""

    model_config = ConfigDict(extra="ignore")

    mirror: bool = True
    show_skeleton: bool = True
    preview_size: PreviewSize = "960x540"
    preview_fps: PreviewFps = 30


class AetherSpaceService:
    def __init__(self, store: SQLiteStore, pipeline: CameraPipeline) -> None:
        self._store = store
        self._pipeline = pipeline
        self._frame_ready = threading.Condition()
        self._frame: dict[str, Any] | None = None
        self._seq = 0

    def load_settings(self) -> AetherSpaceSettings:
        raw = self._store.get_setting(_SETTING_PREFIX + "settings", None)
        try:
            return AetherSpaceSettings.model_validate_json(raw) if raw else AetherSpaceSettings()
        except ValueError:
            return AetherSpaceSettings()

    def get_status(self, *, notice: str | None = None) -> dict[str, Any]:
        return {
            "running": self._pipeline.is_running(MODE),
            "active_mode": self._pipeline.mode,
            "availability_reason": self._pipeline.availability_reason(),
            "error": self._pipeline.error(MODE),
            "notice": notice,
            "settings": {
                **self.load_settings().model_dump(),
                "camera_index": self._pipeline.get_camera_index(),
            },
            "cameras": [camera.model_dump() for camera in self._pipeline.list_cameras()],
        }

    def update_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        before = self._capture_config()
        camera_index = changes.pop("camera_index", None)
        if camera_index is not None:
            self._pipeline.set_camera_index(camera_index)
        settings = self.load_settings().model_copy(update=changes)
        self._store.set_setting(_SETTING_PREFIX + "settings", settings.model_dump_json())
        if self._capture_config() != before and self._pipeline.is_running(MODE):
            return self.start()
        return self.get_status()

    def _capture_config(self) -> CaptureConfig:
        settings = self.load_settings()
        width, height = map(int, settings.preview_size.split("x"))
        return CaptureConfig(
            camera_index=self._pipeline.get_camera_index(),
            width=width,
            height=height,
            fps=settings.preview_fps,
            num_hands=2,
            preview=True,
        )

    def start(self) -> dict[str, Any]:
        result = self._pipeline.start(
            MODE,
            self._capture_config(),
            self._publish,
            on_end=self._clear,
            abandoned_after=_ABANDONED_AFTER_SECONDS,
        )
        notice = (
            f"Wyłączono {MODE_LABELS[result.switched_from]} — kamerę przejął AetherSpace."
            if result.switched_from
            else None
        )
        return self.get_status(notice=notice)

    def stop(self) -> dict[str, Any]:
        self._pipeline.stop(MODE)
        return self.get_status()

    def _publish(self, frame: CameraFrame) -> None:
        packet = {
            "width": frame.width,
            "height": frame.height,
            "jpeg": base64.b64encode(frame.jpeg).decode("ascii") if frame.jpeg else None,
            "hands": [
                {
                    "side": hand.side,
                    "landmarks": [[round(p.x, 4), round(p.y, 4)] for p in hand.landmarks],
                    "pinch": None if is_fist(hand.landmarks) else round(pinch_ratio(hand.landmarks), 3),
                    "open_palm": is_open_palm(hand.landmarks),
                }
                for hand in frame.hands
                if len(hand.landmarks) == 21
            ],
        }
        with self._frame_ready:
            self._seq += 1
            self._frame = {"seq": self._seq, **packet}
            self._frame_ready.notify_all()

    def _clear(self) -> None:
        with self._frame_ready:
            self._frame = None
            self._frame_ready.notify_all()

    def next_frame(self, after: int, *, timeout: float = 1.0) -> dict[str, Any]:
        """Wait for a frame newer than ``after``; only the latest one is ever kept."""
        self._pipeline.touch(MODE)
        with self._frame_ready:
            self._frame_ready.wait_for(
                lambda: (self._frame is not None and self._frame["seq"] != after)
                or not self._pipeline.is_running(MODE),
                timeout,
            )
            frame = self._frame if self._frame is not None and self._frame["seq"] != after else None
        running = self._pipeline.is_running(MODE)
        return {
            "running": running,
            "error": None if running else self._pipeline.error(MODE),
            "frame": frame if running else None,
        }
