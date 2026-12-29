"""Typed Pydantic models for AETHER HoloDesk (CPU-only MediaPipe Hands + OpenCV)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

GestureType = Literal[
    "none",
    "open_palm",
    "pinch",
    "swipe_left",
    "swipe_right",
    "thumbs_up",
    "thumbs_down",
]


class HandLandmark(BaseModel):
    """Single normalized 3D hand landmark in MediaPipe Hands coordinate space [0..1]."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float
    z: float = 0.0


class CameraDeviceInfo(BaseModel):
    """Selectable local camera device (built-in, USB webcam, or phone-as-webcam)."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0, le=16)
    name: str
    available: bool = True


class HoloDeskSettings(BaseModel):
    """Persisted non-secret HoloDesk preferences (default OFF)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    camera_index: int = Field(default=0, ge=0, le=16)
    sensitivity: float = Field(default=0.65, ge=0.1, le=1.0)
    mirror_horizontal: bool = True


class GestureDetection(BaseModel):
    """Structured gesture classification result and safety enforcement outcome."""

    model_config = ConfigDict(extra="forbid")

    gesture: GestureType
    confidence: float = Field(ge=0.0, le=1.0)
    action: str | None = None
    blocked_reason: str | None = None
    timestamp: str


class HoloDeskStatusResponse(BaseModel):
    """Honest runtime status of HoloDesk CPU camera & gesture pipeline."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    running: bool
    mediapipe_available: bool
    opencv_available: bool
    availability_reason: str | None = None
    settings: HoloDeskSettings
    cameras: list[CameraDeviceInfo]
    last_gesture: GestureDetection | None = None
