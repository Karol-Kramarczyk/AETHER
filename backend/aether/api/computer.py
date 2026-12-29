"""Computer Control settings: plan preview (dry run) and the directory opened to file operations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.computer.tools import files_root_problem
from aether.core.tasks.manager import SETTING_DRY_RUN

SETTING_FILES_ROOT = "computer.files_root"

router = APIRouter(
    prefix="/api/v1/computer",
    tags=["computer"],
    dependencies=[Depends(require_session_token)],
)


class ComputerSettings(BaseModel):
    available: bool
    dry_run: bool
    files_root: str | None


class ComputerSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dry_run: bool | None = None
    files_root: str | None = Field(default=None, max_length=400, description="Pusty tekst wyłącza operacje na plikach.")


def _settings(request: Request) -> dict[str, Any]:
    store = request.app.state.store
    return ComputerSettings(
        available=request.app.state.tool_context.computer is not None,
        dry_run=store.get_setting(SETTING_DRY_RUN, "false") == "true",
        files_root=store.get_setting(SETTING_FILES_ROOT, "") or None,
    ).model_dump()


@router.get("/settings", response_model=ComputerSettings)
def get_computer_settings(request: Request) -> dict[str, Any]:
    return _settings(request)


@router.post("/settings", response_model=ComputerSettings)
def update_computer_settings(payload: ComputerSettingsUpdate, request: Request) -> dict[str, Any]:
    store = request.app.state.store
    if payload.files_root is not None:
        raw = payload.files_root.strip().strip('"')
        if raw and (problem := files_root_problem(Path(raw))):
            raise HTTPException(status_code=422, detail=problem)
        store.set_setting(SETTING_FILES_ROOT, str(Path(raw).resolve()) if raw else "")
    if payload.dry_run is not None:
        store.set_setting(SETTING_DRY_RUN, "true" if payload.dry_run else "false")
    store.record_event(
        event_type="computer_settings_updated",
        source="aether.computer",
        message="Zmieniono ustawienia obsługi komputera.",
        session_id=request.app.state.session_id,
    )
    return _settings(request)
