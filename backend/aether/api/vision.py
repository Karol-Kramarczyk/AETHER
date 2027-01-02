"""FastAPI router for Stage 9 Vision (strictly on-demand screen & image analysis)."""

from __future__ import annotations

import base64
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.core.tasks.computer_commands import single_step_plan
from aether.core.tasks.manager import TaskConflictError
from aether.vision.models import VisionAnalysisRequest
from aether.vision.region import RegionBlockedError, RegionPicker, RegionUnavailableError
from aether.vision.service import (
    VisionPolicyError,
    VisionSensitiveWindowError,
    VisionService,
)

router = APIRouter(
    prefix="/api/v1/vision",
    dependencies=[Depends(require_session_token)],
)


def _get_vision_service(request: Request) -> VisionService:
    return request.app.state.vision_service


@router.get("/status")
def get_vision_status(service: VisionService = Depends(_get_vision_service)) -> dict[str, Any]:
    """Return honest Vision capture/OCR availability and hard privacy invariants."""
    return service.get_status()


@router.post("/analyze")
async def analyze_vision(
    payload: VisionAnalysisRequest,
    request: Request,
    service: VisionService = Depends(_get_vision_service),
) -> dict[str, Any]:
    """Execute a single explicit user-initiated Vision analysis (never runs in background)."""
    store = request.app.state.store
    session_id = getattr(request.app.state, "session_id", "uninitialized")
    risk_level = "R3" if (payload.allow_cloud or payload.save_screenshot) else "R1"

    try:
        result = await service.analyze(
            prompt=payload.prompt,
            mode=payload.mode,
            image_base64=payload.image_base64,
            allow_cloud=payload.allow_cloud,
            save_screenshot=payload.save_screenshot,
        )
    except VisionSensitiveWindowError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except VisionPolicyError as exc:
        store.record_security_event(
            session_id=session_id if session_id != "uninitialized" else None,
            task_id=None,
            step_id=None,
            tool_name="vision.analyze_screen",
            risk_level=risk_level,
            decision="blocked_policy",
            reason=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        store.record_security_event(
            session_id=session_id if session_id != "uninitialized" else None,
            task_id=None,
            step_id=None,
            tool_name="vision.analyze_screen",
            risk_level=risk_level,
            decision="blocked_validation",
            reason=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    store.record_security_event(
        session_id=session_id if session_id != "uninitialized" else None,
        task_id=None,
        step_id=None,
        tool_name="vision.analyze_screen",
        risk_level=risk_level,
        decision="allowed_on_demand",
        reason=(
            f"Jednorazowa analiza Vision na żądanie użytkownika "
            f"(mode={payload.mode}, source={result['source']}, used_cloud={result['used_cloud']})."
        ),
    )
    return result


class RegionAnalysisRequest(BaseModel):
    """What to do with the area the user has just marked."""

    model_config = ConfigDict(extra="forbid")

    ref: str = Field(..., pattern=r"^[0-9a-f]{32}$")
    mode: Literal["ocr_only", "general", "explain_error"] = "ocr_only"
    prompt: str = Field(default="", max_length=1000)


@router.post("/region")
def pick_region(request: Request) -> dict[str, Any]:
    """Show the overlay and wait for the user's rectangle; ``region`` is null when they cancelled."""
    picker: RegionPicker = request.app.state.region_picker
    try:
        return {"region": picker.pick()}
    except RegionBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RegionUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/region/analyze")
def analyze_region(
    payload: RegionAnalysisRequest, request: Request, service: VisionService = Depends(_get_vision_service)
) -> dict[str, Any]:
    """Read the text locally (``result``) or ask for consent (R2) before Gemini sees the picture (``task``)."""
    try:
        request.app.state.region_picker.picture(payload.ref)  # still there?
        if payload.mode == "ocr_only":
            return {"result": service.analyze_sync_for_tool(mode="ocr_only", target=f"region:{payload.ref}")}
        plan = single_step_plan(
            "Zaznaczony obszar", "vision.analyze_screen",
            {"mode": payload.mode, "prompt": payload.prompt, "region_ref": payload.ref}, mutates=False,
        )  # fmt: skip
        return {"task": request.app.state.task_manager.submit_command(plan.title, resolved_plan=plan)}
    except (RegionUnavailableError, TaskConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/pick-image")
def pick_region_image(request: Request) -> dict[str, Any]:
    """Capture a screen region in RAM (with R4 sensitive-window check, zero disk writes) for /pick Color Picker & Ruler."""
    picker: RegionPicker = request.app.state.region_picker
    try:
        region = picker.pick()
    except RegionBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RegionUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if region is None:
        return {"cancelled": True, "width": 0, "height": 0, "image_base64": None}
    try:
        picture = picker.picture(str(region["ref"]))
    finally:
        picker.forget()
    raw_bytes = picture.image_bytes or b""
    return {
        "cancelled": False,
        "width": picture.width,
        "height": picture.height,
        "image_base64": base64.b64encode(raw_bytes).decode("ascii"),
    }


@router.post("/desktop-image")
def capture_desktop_image(request: Request) -> dict[str, Any]:
    """Capture the primary desktop screen directly in RAM (with R4 sensitive-window check, zero disk writes)."""
    picker: RegionPicker = request.app.state.region_picker
    try:
        picture = picker.capture_primary()
    except RegionBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RegionUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    raw_bytes = picture.image_bytes or b""
    return {
        "cancelled": False,
        "width": picture.width,
        "height": picture.height,
        "image_base64": base64.b64encode(raw_bytes).decode("ascii"),
    }
