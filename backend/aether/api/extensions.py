"""FastAPI router for AETHER Extension Store (/api/extensions/*), protected by desktop session_token."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.api.tool_runs import run_from_button
from aether.core.tasks.manager import TaskConflictError
from aether.core.xp_stats import XPError
from aether.extensions.installer import (
    ExtensionArchiveSecurityError,
    ExtensionInstallError,
    ExtensionIntegrityError,
)
from aether.extensions.manager import (
    ExtensionManager,
    ExtensionNotFoundError,
    ExtensionPolicyError,
)
from aether.extensions.page_watcher import EXTENSION_ID as PAGE_WATCHER_ID, PageWatcherError

router = APIRouter(
    prefix="/api/extensions",
    dependencies=[Depends(require_session_token)],
)


def _get_extension_manager(request: Request) -> ExtensionManager:
    return request.app.state.extension_manager


class ExtensionInstallRequest(BaseModel):
    """Two-stage install payload: 'preview' returns manifest + permissions + SHA-256; 'confirm' installs."""

    model_config = ConfigDict(extra="forbid")

    extension_id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{1,48}$")
    action: Literal["preview", "confirm"] = "preview"
    consent_level: Literal["R2", "R3"] | None = None
    accept_python_deps: bool = False


class ExtensionToggleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class ExtensionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent_level: Literal["R2", "R3"] | None = None
    accept_python_deps: bool = False


class ExtensionSourceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=80)
    url: str = Field(..., min_length=12, max_length=500)


class ExtensionRunToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(..., pattern=r"^[a-z][a-z0-9_]{1,48}$")
    args: dict[str, Any] = Field(default_factory=dict)
    confirmed_risk: Literal["R2", "R3"] | None = None


class ExtensionHostActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., pattern=r"^[a-z][a-z_]{1,30}$")
    args: dict[str, Any] = Field(default_factory=dict)
    preview: bool = False
    confirmed_risk: Literal["R2", "R3"] | None = None


class ExtensionStateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: dict[str, Any] = Field(default_factory=dict)


@router.get("/catalog")
def get_extension_catalog(
    request: Request,
    query: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=40),
    check_remote: bool = Query(default=False),
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Return available Store packages (offline-first; remote HTTPS checked only when check_remote=true)."""
    catalog = manager.get_catalog(query=query, category=category, check_remote=check_remote)
    if getattr(request.app.state, "aether_space_service", None) is None and isinstance(catalog.get("items"), list):
        items = [item for item in catalog["items"] if item.get("id") != "aether-space"]
        catalog = {**catalog, "items": items, "total": len(items)}
    return catalog


@router.get("/installed")
def get_installed_extensions(
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Return all installed extensions from SQLite with update and environment status."""
    return manager.list_installed()


@router.post("/install")
def install_extension(
    payload: ExtensionInstallRequest,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Two-stage install: action='preview' returns Permission Card data; action='confirm' installs after consent."""
    try:
        if payload.action == "preview":
            preview = manager.preview_install(payload.extension_id)
            return {"stage": "preview", "preview": preview.model_dump()}
        record = manager.install_extension(
            payload.extension_id,
            consent_level=payload.consent_level,
            accept_python_deps=payload.accept_python_deps,
        )
        return {"stage": "installed", "extension": record.model_dump()}
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (ExtensionIntegrityError, ExtensionArchiveSecurityError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except ExtensionInstallError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{extension_id}/toggle")
def toggle_extension(
    extension_id: str,
    payload: ExtensionToggleRequest,
    request: Request,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Enable or disable an installed extension."""
    try:
        record = manager.toggle_extension(extension_id, enabled=payload.enabled)
        if extension_id == PAGE_WATCHER_ID and payload.enabled:
            request.app.state.page_watcher.start_if_enabled(initial_delay=0.0)
        return {"extension": record.model_dump()}
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{extension_id}/update")
def update_extension(
    extension_id: str,
    payload: ExtensionUpdateRequest,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Atomically update an installed extension to the latest catalog version with automatic rollback on error."""
    try:
        record = manager.update_extension(
            extension_id,
            consent_level=payload.consent_level,
            accept_python_deps=payload.accept_python_deps,
        )
        return {"extension": record.model_dump()}
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (ExtensionIntegrityError, ExtensionArchiveSecurityError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except ExtensionInstallError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{extension_id}")
def uninstall_extension(
    extension_id: str,
    keep_data: bool = Query(default=False),
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Uninstall an extension and its isolated site-packages without touching Core or other extensions."""
    try:
        return manager.uninstall_extension(extension_id, keep_data=keep_data)
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionInstallError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/sources")
def list_extension_sources(
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """List local offline catalog sources and any user-configured remote HTTPS indexes."""
    sources = [src.model_dump() for src in manager.list_sources()]
    return {"sources": sources}


@router.post("/sources")
def add_extension_source(
    payload: ExtensionSourceCreateRequest,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Add an optional remote HTTPS catalog URL (http://, file://, and private hosts are rejected)."""
    try:
        source = manager.add_source(name=payload.name, url=payload.url)
        return {"source": source.model_dump()}
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.delete("/sources/{source_id}")
def remove_extension_source(
    source_id: str,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Remove a user-added remote HTTPS catalog source."""
    try:
        manager.remove_source(source_id)
        return {"id": source_id, "removed": True}
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{extension_id}/ui")
def get_extension_sandbox_ui(
    extension_id: str,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Return HTML payload for an enabled sandbox_html extension (rendered inside sandboxed iframe)."""
    try:
        return manager.get_sandbox_ui_html(extension_id)
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{extension_id}/state")
def get_extension_state(
    extension_id: str,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Return persisted non-secret state for an installed extension from SQLite."""
    try:
        return manager.get_extension_state(extension_id)
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/{extension_id}/state")
def save_extension_state(
    extension_id: str,
    payload: ExtensionStateRequest,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Persist non-secret state for an installed extension in SQLite (zero localStorage)."""
    try:
        return manager.save_extension_state(extension_id, payload.state)
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post("/{extension_id}/unlock")
def unlock_extension(
    extension_id: str,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Pay for an Ultra extension with XP; installing it still needs the usual consent."""
    try:
        return manager.unlock_extension(extension_id)
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except XPError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{extension_id}/host-action")
def run_host_action(extension_id: str, payload: ExtensionHostActionRequest, request: Request) -> dict[str, Any]:
    """Preview or run one of the few things an extension may ask AETHER to do."""
    try:
        return request.app.state.host_bridge.run(
            extension_id, payload.action, payload.args, confirmed_risk=payload.confirmed_risk, preview=payload.preview
        )
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TaskConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/room-sentinel/alert")
def wait_for_sentinel_alert(request: Request, shown: int = Query(default=0, ge=0)) -> dict[str, Any]:
    """For the card by the Orb; while the watch is on, it answers as soon as there is something new to show."""
    return request.app.state.room_sentinel.wait_for_alert(shown)


@router.post("/room-sentinel/alert/{alert_id}/close")
def close_sentinel_alert(alert_id: int, request: Request) -> dict[str, Any]:
    request.app.state.room_sentinel.close_alert(alert_id)
    return {"id": alert_id, "closed": True}


@router.get("/page-watcher/alert")
def wait_for_page_watcher_alert(request: Request, shown: int = Query(default=0, ge=0)) -> dict[str, Any]:
    """Long-poll for the Page Watcher alert card beside the floating Orb."""
    return request.app.state.page_watcher.wait_for_alert(shown)


@router.post("/page-watcher/alert/{alert_id}/close")
def close_page_watcher_alert(alert_id: int, request: Request) -> dict[str, Any]:
    request.app.state.page_watcher.close_alert(alert_id)
    return {"id": alert_id, "closed": True}


@router.post("/page-watcher/alert/{alert_id}/open")
def open_page_watcher_alert(alert_id: int, request: Request) -> dict[str, Any]:
    """Open the exact SSRF-verified product page in the browser via computer.open_url (Tool Registry)."""
    try:
        url = request.app.state.page_watcher.alert_url_for_open(alert_id)
    except PageWatcherError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return run_from_button(request, "computer.open_url", {"url": url})


@router.post("/{extension_id}/run")
def run_extension_tool(
    extension_id: str,
    payload: ExtensionRunToolRequest,
    manager: ExtensionManager = Depends(_get_extension_manager),
) -> dict[str, Any]:
    """Execute a tool from an installed extension inside isolated python -I without tokens or secrets."""
    try:
        return manager.run_extension_tool(
            extension_id,
            tool_name=payload.tool,
            args=payload.args,
            confirmed_risk=payload.confirmed_risk,
        )
    except ExtensionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtensionPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ExtensionInstallError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
