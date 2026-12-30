"""Endpoints of the HUD, the Audit Center, the vault of notes and the bars by the Orb."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.api.tool_runs import run_or_submit
from aether.core import audit
from aether.core.permissions.manager import PermissionDeniedError
from aether.core.tasks.manager import TaskConflictError
from aether.core.vault import DeleteArgs, ExportArgs, SaveArgs
from aether.tools.deep_windows import resolve_platform_adapter
from aether.tools.models import ToolError

router = APIRouter(prefix="/api/v1", tags=["operations"], dependencies=[Depends(require_session_token)])


def _run(request: Request, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Buttons use the same tools and the same Permission Manager as commands."""
    try:
        return run_or_submit(request.app.state, tool, args)
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except TaskConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# -- HUD and Audit Center ------------------------------------------------------------------------


@router.get("/system/hud")
def read_hud(request: Request) -> dict[str, Any]:
    """Asked for only while the HUD is open."""
    return request.app.state.hud.read()


@router.get("/system/audit")
def read_audit(
    request: Request, risk: audit.Risk | None = None, limit: int = Query(default=100, ge=1, le=audit.MAX_EVENTS)
) -> dict[str, Any]:
    state = request.app.state
    return {
        "events": audit.events(state.store, risk, limit), **audit.counts(state.store),
        "undo": audit.undoable(state.tool_context),
    }  # fmt: skip


class UndoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: audit.UndoId


@router.post("/system/audit/undo")
def undo_operation(payload: UndoRequest, request: Request) -> dict[str, Any]:
    tool, args = audit.UNDO_TOOLS[payload.id]
    return _run(request, tool, dict(args))


# -- vault of notes ------------------------------------------------------------------------------


@router.get("/vault")
def read_vault(
    request: Request, q: str = Query(default="", max_length=200), tag: str = Query(default="", max_length=30)
) -> dict[str, Any]:
    vault = request.app.state.vault
    return {"notes": vault.search(q, 50) if q.strip() else vault.list(tag, limit=200)}


@router.post("/vault")
def save_note(payload: SaveArgs, request: Request) -> dict[str, Any]:
    return _run(request, "vault.save", payload.model_dump())


@router.delete("/vault/{note_id}")
def delete_note(note_id: int, request: Request) -> dict[str, Any]:
    """R2: answers with a task that waits for consent."""
    return _run(request, "vault.delete", DeleteArgs(note_id=note_id).model_dump())


@router.post("/vault/export")
def export_vault(payload: ExportArgs, request: Request) -> dict[str, Any]:
    return _run(request, "vault.export_markdown", payload.model_dump())


# -- bars by the Orb -----------------------------------------------------------------------------


class AudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program: str | None = Field(default=None, min_length=1, max_length=120)
    volume: int | None = Field(default=None, ge=0, le=100)
    muted: bool | None = None


@router.get("/orbital/telemetry")
def read_telemetry(request: Request) -> dict[str, Any]:
    return request.app.state.telemetry.load()


@router.get("/orbital/audio")
def read_audio(request: Request) -> dict[str, Any]:
    """The main volume and the microphone; None when the computer has no sound device."""
    try:
        sound = resolve_platform_adapter(request.app.state.tool_context).audio_control(action="get")
    except Exception:
        sound = {}
    return {
        "volume": sound.get("volume"), "muted": sound.get("muted"),
        "microphone_muted": request.app.state.microphone.state()["muted"],
    }  # fmt: skip


@router.post("/orbital/audio")
def change_audio(payload: AudioRequest, request: Request) -> dict[str, Any]:
    """The slider and the mute button: the mixer tools (R1)."""
    if (payload.volume is None) == (payload.muted is None):
        raise HTTPException(status_code=422, detail="Podaj głośność albo wyciszenie.")
    change: Literal["set", "mute", "unmute"] = "set" if payload.volume is not None else "mute" if payload.muted else "unmute"
    if payload.program is None:
        args: dict[str, Any] = {"action": change, **({"volume": payload.volume} if change == "set" else {})}
        return _run(request, "windows.audio", args)
    action = {"set": "set_app_volume", "mute": "mute_app", "unmute": "unmute_app"}[change]
    args = {"action": action, "app": payload.program, **({"percent": payload.volume} if change == "set" else {})}
    return _run(request, "windows.audio_mixer", args)
