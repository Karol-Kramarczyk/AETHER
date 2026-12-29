"""Authenticated REST API for AETHER HoloDesk (CPU hand gestures)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.holodesk.models import HandLandmark
from aether.holodesk.service import HoloDeskService

router = APIRouter(
    prefix="/api/v1/holodesk",
    tags=["holodesk"],
    dependencies=[Depends(require_session_token)],
)


class HoloDeskSettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    camera_index: int | None = Field(default=None, ge=0, le=16)
    sensitivity: float | None = Field(default=None, ge=0.1, le=1.0)
    mirror_horizontal: bool | None = None


class EvaluateLandmarksRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    landmarks: list[HandLandmark] = Field(..., min_length=21, max_length=21)
    timestamp_ms: float | None = None
    enforce_cooldown: bool = False


def _get_holodesk(request: Request) -> HoloDeskService:
    return request.app.state.holodesk_service


@router.get("/status")
def get_holodesk_status(svc: HoloDeskService = Depends(_get_holodesk)) -> dict[str, Any]:
    return svc.get_status()


@router.post("/settings")
def update_holodesk_settings(
    payload: HoloDeskSettingsUpdateRequest,
    svc: HoloDeskService = Depends(_get_holodesk),
) -> dict[str, Any]:
    return svc.update_settings(
        enabled=payload.enabled,
        camera_index=payload.camera_index,
        sensitivity=payload.sensitivity,
        mirror_horizontal=payload.mirror_horizontal,
    )


@router.post("/start")
def start_holodesk(svc: HoloDeskService = Depends(_get_holodesk)) -> dict[str, Any]:
    return svc.start()


@router.post("/stop")
def stop_holodesk(svc: HoloDeskService = Depends(_get_holodesk)) -> dict[str, Any]:
    return svc.stop()


@router.post("/evaluate-landmarks")
def evaluate_holodesk_landmarks(
    payload: EvaluateLandmarksRequest,
    svc: HoloDeskService = Depends(_get_holodesk),
) -> dict[str, Any]:
    return svc.evaluate_landmarks(
        payload.landmarks,
        timestamp_ms=payload.timestamp_ms,
        enforce_cooldown=payload.enforce_cooldown,
    ).model_dump()
