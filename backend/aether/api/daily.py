"""Endpoints for timers/reminders and scenes."""

from __future__ import annotations

import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from aether.api.security import require_session_token
from aether.core.scenes import SceneError, SceneInput, SceneService
from aether.core.tasks.manager import TaskConflictError
from aether.core.timers import TimerService
from aether.core.watchers import WatcherConfig
from aether.core.workspaces import WorkspaceError, WorkspaceInput, WorkspaceService

router = APIRouter(prefix="/api/v1", tags=["daily"], dependencies=[Depends(require_session_token)])


def _reminders(request: Request) -> TimerService:
    return request.app.state.reminder_service


def _scenes(request: Request) -> SceneService:
    return request.app.state.scene_service


@router.get("/reminders")
def list_reminders(request: Request, service: TimerService = Depends(_reminders)) -> dict[str, Any]:
    """Running timers, fired ones that still wait to be dismissed and warnings from the system monitor."""
    context = request.app.state.window_context
    alerts = request.app.state.host_services.monitor.alerts() + context.alerts()
    alerts += request.app.state.routines.alerts() + request.app.state.watchers.alerts()
    return {
        "now": time.time(), "active": service.active(), "paused": service.paused(), "due": service.due(), "alerts": alerts,
        "unread": request.app.state.notifications.unread(), "dnd": context.dnd(),
        "ambience": request.app.state.environment.ambience(),
    }  # fmt: skip


@router.delete("/alerts/{alert_id}")
def dismiss_alert(
    alert_id: str, request: Request, service: TimerService = Depends(_reminders)
) -> dict[str, Any]:
    request.app.state.host_services.monitor.dismiss(alert_id)
    request.app.state.window_context.dismiss(alert_id)
    request.app.state.routines.dismiss(alert_id)
    request.app.state.watchers.dismiss(alert_id)
    return list_reminders(request, service)


@router.delete("/reminders/{reminder_id}")
def remove_reminder(
    reminder_id: str, request: Request, service: TimerService = Depends(_reminders)
) -> dict[str, Any]:
    """Cancel an active reminder or dismiss a fired one."""
    if not service.cancel(reminder_id) and not service.dismiss(reminder_id):
        raise HTTPException(status_code=404, detail="Nie ma takiego przypomnienia.")
    return list_reminders(request, service)


@router.post("/reminders/{reminder_id}/{change}")
def change_timer(
    reminder_id: str, change: Literal["pause", "resume"], request: Request, service: TimerService = Depends(_reminders)
) -> dict[str, Any]:
    """The pause button of the countdown."""
    if not getattr(service, change)(reminder_id):
        raise HTTPException(status_code=404, detail="Nie ma takiego timera.")
    return list_reminders(request, service)


@router.get("/scenes")
def list_scenes(service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    return {"scenes": service.list(), "shortcut_scene": service.shortcut_scene()}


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


class ShortcutSceneRequest(BaseModel):
    scene_id: str | None = Field(default=None, max_length=64)


@router.put("/scene-shortcut")
def choose_shortcut_scene(payload: ShortcutSceneRequest, service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    """Which scene the global shortcut starts; the keys themselves are a desktop setting."""
    try:
        service.set_shortcut_scene(payload.scene_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Nie ma takiej sceny.") from exc
    return list_scenes(service)


@router.post("/scene-shortcut/run", status_code=201)
def run_shortcut_scene(request: Request, service: SceneService = Depends(_scenes)) -> dict[str, Any]:
    """Pressed anywhere in Windows. Consent for R2 and R3 steps is still asked on the card."""
    scene_id = service.shortcut_scene()
    if scene_id is None:
        raise HTTPException(status_code=409, detail="Wybierz scenę dla skrótu w Ustawienia → Automatyzacja.")
    return run_scene(scene_id, request, service)


@router.get("/watchers")
def get_watchers(request: Request) -> dict[str, Any]:
    watchers = request.app.state.watchers
    return {"config": watchers.config().model_dump(), "processes": watchers.watched()}


@router.put("/watchers")
def save_watchers(payload: WatcherConfig, request: Request) -> dict[str, Any]:
    request.app.state.watchers.save(payload)
    return get_watchers(request)


@router.delete("/watchers/processes/{watch_id}")
def stop_watching(watch_id: str, request: Request) -> dict[str, Any]:
    request.app.state.watchers.unwatch(watch_id)
    return get_watchers(request)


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


def _workspaces(request: Request) -> WorkspaceService:
    return request.app.state.workspace_service


@router.get("/workspaces")
def list_workspaces(service: WorkspaceService = Depends(_workspaces)) -> dict[str, Any]:
    return {"workspaces": service.list()}


def _save_workspace(service: WorkspaceService, payload: WorkspaceInput, workspace_id: str | None = None) -> dict[str, Any]:
    try:
        service.save(payload, workspace_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Nie ma takiego układu.") from exc
    except WorkspaceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return list_workspaces(service)


@router.post("/workspaces", status_code=201)
def create_workspace(payload: WorkspaceInput, service: WorkspaceService = Depends(_workspaces)) -> dict[str, Any]:
    """Save the windows that are open right now."""
    return _save_workspace(service, payload)


@router.put("/workspaces/{workspace_id}")
def update_workspace(
    workspace_id: str, payload: WorkspaceInput, service: WorkspaceService = Depends(_workspaces)
) -> dict[str, Any]:
    """Save the current windows over an existing preset."""
    return _save_workspace(service, payload, workspace_id)


@router.delete("/workspaces/{workspace_id}")
def delete_workspace(workspace_id: str, service: WorkspaceService = Depends(_workspaces)) -> dict[str, Any]:
    if not service.delete(workspace_id):
        raise HTTPException(status_code=404, detail="Nie ma takiego układu.")
    return list_workspaces(service)


@router.post("/workspaces/{workspace_id}/run", status_code=201)
def run_workspace(
    workspace_id: str, request: Request, service: WorkspaceService = Depends(_workspaces)
) -> dict[str, Any]:
    """Restore the preset as an ordinary task."""
    plan = service.plan(workspace_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Nie ma takiego układu.")
    try:
        return {"task": request.app.state.task_manager.submit_command(plan.title, resolved_plan=plan)}
    except TaskConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
