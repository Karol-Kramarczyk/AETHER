"""Endpoints of the routines and of the greeting."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from aether.api.security import require_session_token
from aether.core.routines import ACTIONS, RoutineError, RoutineInput, RoutinePatch, RoutineService

router = APIRouter(prefix="/api/v1/routines", tags=["routines"], dependencies=[Depends(require_session_token)])


class GreetingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


def _service(request: Request) -> RoutineService:
    return request.app.state.routines


def _view(request: Request) -> dict[str, Any]:
    service, plugins = _service(request), request.app.state.plugin_manager
    return {
        "routines": service.list(),
        "greeting": service.greeting_enabled(),
        "actions": [
            {"id": key, "title": title, "plugin": plugin, "ready": plugin is None or plugins.is_enabled(plugin)}
            for key, (_tool, _args, title, plugin) in ACTIONS.items()
        ],
    }


def _missing(exc: RoutineError) -> HTTPException:
    return HTTPException(status_code=404 if "Nie ma" in str(exc) else 409, detail=str(exc))


@router.get("")
def list_routines(request: Request) -> dict[str, Any]:
    return _view(request)


@router.post("", status_code=201)
def create_routine(payload: RoutineInput, request: Request) -> dict[str, Any]:
    try:
        _service(request).create(payload)
    except RoutineError as exc:
        raise _missing(exc) from exc
    return _view(request)


@router.put("/settings/greeting")
def set_greeting(payload: GreetingRequest, request: Request) -> dict[str, Any]:
    _service(request).set_greeting(payload.enabled)
    return _view(request)


@router.post("/settings/greet")
def greet(request: Request) -> dict[str, Any]:
    """Called when the window is opened; speaks at most once a day and only when the user turned it on."""
    return {"text": _service(request).greet(request.app.state.brief.greeting_details)}


# The desktop shell forwards PUT but not PATCH; both change only the fields that were sent.
@router.patch("/{routine_id}")
@router.put("/{routine_id}")
def update_routine(routine_id: str, payload: RoutinePatch, request: Request) -> dict[str, Any]:
    try:
        _service(request).update(routine_id, payload)
    except RoutineError as exc:
        raise _missing(exc) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc
    return _view(request)


@router.delete("/{routine_id}")
def delete_routine(routine_id: str, request: Request) -> dict[str, Any]:
    try:
        _service(request).delete(routine_id)
    except RoutineError as exc:
        raise _missing(exc) from exc
    return _view(request)


@router.post("/{routine_id}/restore")
def restore_routine(routine_id: str, request: Request) -> dict[str, Any]:
    try:
        _service(request).restore(routine_id)
    except RoutineError as exc:
        raise _missing(exc) from exc
    return _view(request)


@router.post("/{routine_id}/pause")
def pause_routine(routine_id: str, request: Request) -> dict[str, Any]:
    try:
        _service(request).pause(routine_id)
    except RoutineError as exc:
        raise _missing(exc) from exc
    return _view(request)


@router.post("/{routine_id}/resume")
def resume_routine(routine_id: str, request: Request) -> dict[str, Any]:
    try:
        _service(request).resume(routine_id)
    except RoutineError as exc:
        raise _missing(exc) from exc
    return _view(request)


@router.post("/{routine_id}/run-now")
def run_routine(routine_id: str, request: Request) -> dict[str, Any]:
    try:
        _service(request).run(routine_id)
    except RoutineError as exc:
        raise _missing(exc) from exc
    return _view(request)
