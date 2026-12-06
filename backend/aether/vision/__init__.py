"""AETHER Stage 9 Vision package (strictly on-demand, local-first screen & image analysis)."""

from aether.vision.analyzer import VisionAnalyzer, extract_error_observations
from aether.vision.capture import LocalScreenCapture, ScreenCaptureAdapter, decode_uploaded_image
from aether.vision.models import (
    OBSERVATION_DISCLAIMER,
    DetectedErrorObservation,
    OCRResult,
    ScreenCaptureResult,
    VisionAnalysisRequest,
    VisionAnalysisResponse,
    VisionMode,
    VisionStatusResponse,
)
from aether.vision.ocr import LocalOCREngine, OCREngine
from aether.vision.service import VisionPolicyError, VisionService

__all__ = [
    "DetectedErrorObservation",
    "LocalOCREngine",
    "LocalScreenCapture",
    "OBSERVATION_DISCLAIMER",
    "OCREngine",
    "OCRResult",
    "ScreenCaptureAdapter",
    "ScreenCaptureResult",
    "VisionAnalysisRequest",
    "VisionAnalysisResponse",
    "VisionAnalyzer",
    "VisionMode",
    "VisionPolicyError",
    "VisionService",
    "VisionStatusResponse",
    "decode_uploaded_image",
    "extract_error_observations",
]
