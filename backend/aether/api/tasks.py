"""FastAPI router for AETHER task endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from aether.api.security import require_session_token
from aether.core.tasks.manager import TaskConflictError, TaskManager, TaskNotFoundError
from aether.core.tasks.models import TaskStatus

router = APIRouter(
    prefix="/api/v1/tasks",
    dependencies=[Depends(require_session_token)],
)


class CreateTaskRequest(BaseModel):
    """Payload to submit a new user command as a task."""

    command: str = Field(..., min_length=1, max_length=2000)


def _get_task_manager(request: Request) -> TaskManager:
    return request.app.state.task_manager


@router.post("", status_code=status.HTTP_201_CREATED)
def create_task(
    payload: CreateTaskRequest,
    request: Request,
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Create, plan (deterministic or pre-classified via /commands/route), and start a task."""
    cleaned = payload.command.strip()
    resolved_plan = None
    if cleaned and not manager.supports_command(cleaned):
        intent_planner = getattr(request.app.state, "intent_planner", None)
        if intent_planner is not None:
            resolved_plan = intent_planner.pop_cached_plan(cleaned)
    try:
        task = manager.submit_command(payload.command, resolved_plan=resolved_plan)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except TaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return {"task": task}


@router.get("/current")
def get_current_task(
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Return the active task or most recent task."""
    return {"task": manager.get_current_task()}


@router.get("")
def list_tasks(
    limit: int = Query(default=30, ge=1, le=100),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Return persisted task history from SQLite."""
    tasks = manager.list_tasks(
        limit=limit,
        status=status_filter.value if status_filter else None,
    )
    return {"tasks": tasks}


@router.get("/{task_id}")
def get_task(
    task_id: str,
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Return detailed information for a specific task."""
    task = manager.get_task(task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono zadania.",
        )
    return {"task": task}


@router.post("/{task_id}/pause")
def pause_task(
    task_id: str,
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Pause an active task at a safe checkpoint."""
    try:
        task = manager.pause_task(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except TaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return {"task": task}


@router.post("/{task_id}/resume")
def resume_task(
    task_id: str,
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Safely resume a paused task from its last checkpoint."""
    try:
        task = manager.resume_task(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except TaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return {"task": task}


@router.post("/{task_id}/cancel")
def cancel_task(
    task_id: str,
    manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Cancel an active or paused task."""
    try:
        task = manager.cancel_task(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except TaskConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return {"task": task}
