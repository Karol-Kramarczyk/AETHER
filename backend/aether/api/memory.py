"""FastAPI router for Stage 7 Memory System and startup session recovery endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.core.memory.manager import (
    MemoryManager,
    MemoryNotFoundError,
    MemoryValidationError,
)
from aether.core.memory.playbooks import (
    PlaybookNotFoundError,
    PlaybookService,
    PlaybookValidationError,
)
from aether.core.tasks.manager import TaskConflictError, TaskManager, TaskNotFoundError

router = APIRouter(
    prefix="/api/v1/memory",
    dependencies=[Depends(require_session_token)],
)


class CreateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Literal["user", "project", "system"] = "user"
    key: str = Field(..., min_length=1, max_length=120)
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=4000)
    source: str = Field(default="user_explicit", min_length=1, max_length=80)
    confirmed: bool = True


class UpdateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=4000)
    confirmed: bool | None = None


class CreatePlaybookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger_pattern: str = Field(..., min_length=2, max_length=240)
    steps: list[str] = Field(..., min_length=1, max_length=20)
    avoid_errors: str = Field(default="", max_length=1000)


def _get_memory_manager(request: Request) -> MemoryManager:
    return request.app.state.memory_manager


def _get_playbook_service(request: Request) -> PlaybookService:
    return request.app.state.playbook_service


def _get_task_manager(request: Request) -> TaskManager:
    return request.app.state.task_manager


@router.get("/playbooks")
def list_playbooks(
    query: str | None = Query(default=None),
    playbooks: PlaybookService = Depends(_get_playbook_service),
) -> dict[str, Any]:
    """List saved procedural playbooks (optionally filtered by query)."""
    return playbooks.list_playbooks(query=query)


@router.post("/playbooks", status_code=status.HTTP_201_CREATED)
def create_playbook(
    payload: CreatePlaybookRequest,
    playbooks: PlaybookService = Depends(_get_playbook_service),
) -> dict[str, Any]:
    """Create or update a procedural playbook with strict secret blocking."""
    try:
        return playbooks.save_playbook(
            trigger_pattern=payload.trigger_pattern,
            steps=payload.steps,
            avoid_errors=payload.avoid_errors,
        )
    except PlaybookValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.delete("/playbooks/{playbook_id}")
def delete_playbook(
    playbook_id: str,
    playbooks: PlaybookService = Depends(_get_playbook_service),
) -> dict[str, Any]:
    """Delete a saved playbook by ID."""
    try:
        return playbooks.delete_playbook(playbook_id)
    except PlaybookNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("")
def list_memories(
    category: str | None = Query(default=None),
    query: str | None = Query(default=None),
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """List persisted memory entries and matching tasks."""
    try:
        return memory.list_memories(category=category, query=query)
    except MemoryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
def create_memory(
    payload: CreateMemoryRequest,
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """Create or upsert a memory entry with secret protection."""
    try:
        entry = memory.create_or_upsert_entry(
            category=payload.category,
            key=payload.key,
            title=payload.title,
            content=payload.content,
            source=payload.source,
            confirmed=payload.confirmed,
        )
    except MemoryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return {"entry": entry}


@router.put("/{entry_id}")
def update_memory(
    entry_id: str,
    payload: UpdateMemoryRequest,
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """Edit title, content, or confirmation status of a memory entry."""
    try:
        entry = memory.update_entry(
            entry_id,
            title=payload.title,
            content=payload.content,
            confirmed=payload.confirmed,
        )
    except MemoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except MemoryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return {"entry": entry}


@router.delete("/{entry_id}")
def delete_memory(
    entry_id: str,
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """Delete a single memory entry."""
    try:
        memory.delete_entry(entry_id)
    except MemoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"deleted": True, "id": entry_id}


@router.delete("")
def clear_memory_category(
    category: str = Query(...),
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """Delete all entries belonging to a specific memory category."""
    try:
        removed = memory.clear_category(category)
    except MemoryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return {"category": category, "deleted_count": removed}


@router.post("/refresh")
def refresh_memory(
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """Live-probe and refresh system and project memory entries."""
    system_entry = memory.refresh_system_memory()
    project_entry = memory.refresh_project_memory()
    return {
        "system": system_entry,
        "project": project_entry,
    }


@router.get("/recovery")
def get_session_recovery(
    memory: MemoryManager = Depends(_get_memory_manager),
) -> dict[str, Any]:
    """Return strictly at most ONE recoverable interrupted/paused task and live environment check."""
    return memory.get_session_recovery_state()


@router.post("/recovery/{task_id}/resume")
def resume_recovered_task(
    task_id: str,
    request: Request,
    memory: MemoryManager = Depends(_get_memory_manager),
    task_manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Verify environment non-destructively and safely resume the recovered task."""
    task = task_manager.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nie znaleziono zadania.")

    env_check = memory.verify_environment_for_resume(task)
    if not env_check["ready_to_resume"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Środowisko nie przeszło weryfikacji przed wznowieniem: "
            + "; ".join(env_check["warnings"]),
        )

    request.app.state.store.clear_task_recovery_pending(task_id)
    try:
        resumed = task_manager.resume_task(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TaskConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return {"task": resumed, "environment_check": env_check}


@router.post("/recovery/{task_id}/dismiss")
def dismiss_recovered_task(
    task_id: str,
    request: Request,
    task_manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    """Dismiss the startup recovery prompt and close the leftover paused task."""
    task = task_manager.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nie znaleziono zadania.")

    request.app.state.store.clear_task_recovery_pending(task_id)
    if task["status"] == "paused":
        try:
            task = task_manager.cancel_task(task_id)
        except (TaskNotFoundError, TaskConflictError):
            pass
    return {"task": task, "dismissed": True}
