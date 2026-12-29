"""AETHER HoloDesk: optional 100% local CPU hand-gesture recognition (MediaPipe Hands + OpenCV)."""

from aether.holodesk.classifier import HoloDeskGestureClassifier
from aether.holodesk.models import (
    CameraDeviceInfo,
    GestureDetection,
    GestureType,
    HandLandmark,
    HoloDeskSettings,
    HoloDeskStatusResponse,
)
from aether.holodesk.service import HoloDeskService

__all__ = [
    "CameraDeviceInfo",
    "GestureDetection",
    "GestureType",
    "HandLandmark",
    "HoloDeskGestureClassifier",
    "HoloDeskService",
    "HoloDeskSettings",
    "HoloDeskStatusResponse",
]
