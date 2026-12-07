"""Typed Pydantic models for Stage 9 Vision (on-demand screen analysis)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VisionMode = Literal["general", "explain_error", "ocr_only"]

OBSERVATION_DISCLAIMER = (
    "Wyniki analizy obrazu i OCR są obserwacjami pomocniczymi — "
    "zweryfikuj je przed podjęciem działań."
)


class ScreenCaptureResult(BaseModel):
    """Result of an on-demand screen capture or decoded user-uploaded image."""

    model_config = ConfigDict(extra="forbid")

    captured: bool
    source: Literal["screen", "uploaded_image", "unavailable"]
    engine: str
    mime_type: str = "image/png"
    width: int | None = None
    height: int | None = None
    reason: str | None = None
    image_bytes: bytes | None = Field(default=None, exclude=True)


class OCRResult(BaseModel):
    """Result of local OCR text extraction from an image."""

    model_config = ConfigDict(extra="forbid")

    text: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    engine: str
    available: bool = True
    reason: str | None = None


class DetectedErrorObservation(BaseModel):
    """Structured observation of a detected error message on screen."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    excerpt: str
    possible_cause: str
    suggested_steps: list[str]


class VisionStatusResponse(BaseModel):
    """Honest Vision readiness and hard privacy guarantees (README.md §4.5)."""

    model_config = ConfigDict(extra="forbid")

    background_recording: Literal[False] = False
    cloud_upload_default: Literal[False] = False
    capture_available: bool
    capture_engine: str
    capture_reason: str | None = None
    ocr_available: bool
    ocr_engine: str
    ocr_reason: str | None = None
    last_analysis_at: str | None = None
    last_error: str | None = None


class VisionAnalysisRequest(BaseModel):
    """Request payload for explicit on-demand screen or image analysis."""

    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(default="", max_length=2000)
    mode: VisionMode = "general"
    image_base64: str | None = Field(default=None, max_length=15_000_000)
    allow_cloud: bool = False
    save_screenshot: bool = False


class VisionAnalysisResponse(BaseModel):
    """Structured, observation-only Vision analysis response."""

    model_config = ConfigDict(extra="forbid")

    analysis_id: str
    timestamp: str
    mode: VisionMode
    source: str
    capture_engine: str
    ocr_engine: str
    ocr_text: str
    ocr_confidence: float = Field(ge=0.0, le=1.0)
    observations: list[str]
    detected_errors: list[DetectedErrorObservation]
    summary: str
    disclaimer: str = OBSERVATION_DISCLAIMER
    used_cloud: bool = False
    screenshot_saved: bool = False
    model_used: str | None = None
    warning: str | None = None
