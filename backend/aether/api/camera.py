"""Authenticated REST API for the two camera features: AetherSpace and Hand Steering."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.aether_space.service import AetherSpaceService, PreviewFps, PreviewSize
from aether.api.security import require_session_token
from aether.hand_steering.service import BindableGesture, HandSteeringService, SteeringAction

aether_space_router = APIRouter(
    prefix="/api/v1/aether-space",
    tags=["aether-space"],
    dependencies=[Depends(require_session_token)],
)
hand_steering_router = APIRouter(
    prefix="/api/v1/hand-steering",
    tags=["hand-steering"],
    dependencies=[Depends(require_session_token)],
)


class AetherSpaceSettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_index: int | None = Field(default=None, ge=0, le=16)
    mirror: bool | None = None
    show_skeleton: bool | None = None
    preview_size: PreviewSize | None = None
    preview_fps: PreviewFps | None = None


class HandSteeringSettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_index: int | None = Field(default=None, ge=0, le=16)
    sensitivity: float | None = Field(default=None, ge=0.1, le=1.0)
    smoothing: float | None = Field(default=None, ge=0.0, le=0.95)
    deadzone: float | None = Field(default=None, ge=0.0, le=0.15)
    cursor_enabled: bool | None = None
    bindings: dict[BindableGesture, SteeringAction] | None = None


def _space(request: Request) -> AetherSpaceService:
    svc = getattr(request.app.state, "aether_space_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Moduł AetherSpace AR jest tymczasowo wyłączony (pojawi się w kolejnej aktualizacji).",
        )
    return svc


def _steering(request: Request) -> HandSteeringService:
    return request.app.state.hand_steering_service


@aether_space_router.get("/status")
def get_aether_space_status(svc: AetherSpaceService = Depends(_space)) -> dict[str, Any]:
    return svc.get_status()


@aether_space_router.post("/settings")
def update_aether_space_settings(
    payload: AetherSpaceSettingsUpdateRequest, svc: AetherSpaceService = Depends(_space)
) -> dict[str, Any]:
    return svc.update_settings(payload.model_dump(exclude_none=True))


@aether_space_router.post("/start")
def start_aether_space(svc: AetherSpaceService = Depends(_space)) -> dict[str, Any]:
    return svc.start()


@aether_space_router.post("/stop")
def stop_aether_space(svc: AetherSpaceService = Depends(_space)) -> dict[str, Any]:
    return svc.stop()


@aether_space_router.get("/frame")
def get_aether_space_frame(
    after: int = Query(default=0, ge=0), svc: AetherSpaceService = Depends(_space)
) -> dict[str, Any]:
    """Long-poll for the next preview frame; asking for it is what keeps the camera on."""
    return svc.next_frame(after)


@hand_steering_router.get("/status")
def get_hand_steering_status(svc: HandSteeringService = Depends(_steering)) -> dict[str, Any]:
    return svc.get_status()


@hand_steering_router.post("/settings")
def update_hand_steering_settings(
    payload: HandSteeringSettingsUpdateRequest, svc: HandSteeringService = Depends(_steering)
) -> dict[str, Any]:
    try:
        return svc.update_settings(payload.model_dump(exclude_none=True))
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=exc.errors()[0]["msg"]
        ) from exc


@hand_steering_router.post("/start")
def start_hand_steering(svc: HandSteeringService = Depends(_steering)) -> dict[str, Any]:
    return svc.start()


@hand_steering_router.post("/stop")
def stop_hand_steering(svc: HandSteeringService = Depends(_steering)) -> dict[str, Any]:
    return svc.stop()
