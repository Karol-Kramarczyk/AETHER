"""Typed models shared by the camera features (AetherSpace, Hand Steering and the CFOP trainer)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CameraMode = Literal["aether_space", "hand_steering", "cfop_trainer"]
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
