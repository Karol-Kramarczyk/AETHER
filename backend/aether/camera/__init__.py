"""Shared local camera: the only place in AETHER that may open the webcam."""

from aether.camera.adapter import CameraAdapter, CameraFrame, CaptureConfig, Hand, OpenCVCameraAdapter
from aether.camera.models import CameraDeviceInfo, CameraMode, HandLandmark
from aether.camera.pipeline import CameraPipeline, CameraStart

__all__ = [
    "CameraAdapter",
    "CameraDeviceInfo",
    "CameraFrame",
    "CameraMode",
    "CameraPipeline",
    "CameraStart",
    "CaptureConfig",
    "Hand",
    "HandLandmark",
    "OpenCVCameraAdapter",
]
