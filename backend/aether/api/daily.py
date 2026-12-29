"""Endpoints for timers/reminders and scenes."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from aether.api.security import require_session_token
from aether.core.reminders import ReminderService
from aether.core.scenes import SceneError, SceneInput, SceneService
from aether.core.tasks.manager import TaskConflictError

router = APIRouter(prefix="/api/v1", tags=["daily"], dependencies=[Depends(require_session_token)])


def _reminders(request: Request) -> ReminderService:
    return request.app.state.reminder_service


def _scenes(request: Request) -> SceneService:
    return request.app.state.scene_service


@router.get("/reminders")
def list_reminders(service: ReminderService = Depends(_reminders)) -> dict[str, Any]:
    """Running timers and fired ones that still wait to be dismissed."""
    return {"now": time.time(), "active": service.active(), "due": service.due()}


@router.delete("/reminders/{reminder_id}")
def remove_reminder(reminder_id: str, service: ReminderService = Depends(_reminders)) -> dict[str, Any]:
    """Cancel an active reminder or dismiss a fired one."""
    if not service.cancel(reminder_id) and not service.dismiss(reminder_id):
        raise HTTPException(status_code=404, detail="Nie ma takiego przypomnienia.")
    return list_reminders(service)


@router.get("/scenes")
def list_scenes(service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    return {"scenes": service.list()}


def _save(service: SceneService, payload: SceneInput, scene_id: str | None = None) -> dict[str, Any]:
    try:
        service.save(payload, scene_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Nie ma takiej sceny.") from exc
    except SceneError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return list_scenes(service)


@router.post("/scenes", status_code=201)
def create_scene(payload: SceneInput, service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    return _save(service, payload)


@router.put("/scenes/{scene_id}")
def update_scene(scene_id: str, payload: SceneInput, service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    return _save(service, payload, scene_id)


@router.delete("/scenes/{scene_id}")
def delete_scene(scene_id: str, service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    if not service.delete(scene_id):
        raise HTTPException(status_code=404, detail="Nie ma takiej sceny.")
    return list_scenes(service)


@router.post("/scenes/{scene_id}/run", status_code=201)
def run_scene(scene_id: str, request: Request, service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    """Run the scene as an ordinary task: every step goes through the Permission Manager."""
    plan = service.plan(scene_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Nie ma takiej sceny.")
    try:
        return {"task": request.app.state.task_manager.submit_command(plan.title, resolved_plan=plan)}
    except TaskConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
