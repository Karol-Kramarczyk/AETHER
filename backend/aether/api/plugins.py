"""FastAPI router for Stage 10 Plugin System (validate -> test -> accept -> enable/disable/revoke)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from aether.api.security import require_session_token
from aether.plugins.manager import PluginManager, PluginNotFoundError, PluginPolicyError

router = APIRouter(
    prefix="/api/v1/plugins",
    dependencies=[Depends(require_session_token)],
)


def _get_plugin_manager(request: Request) -> PluginManager:
    return request.app.state.plugin_manager


@router.get("")
def list_plugins(manager: PluginManager = Depends(_get_plugin_manager)) -> dict[str, Any]:
    """Return all discovered plugins and their validation, test, acceptance, and enabled states."""
    return manager.list_plugins_payload()


@router.post("/refresh")
def refresh_plugins(manager: PluginManager = Depends(_get_plugin_manager)) -> dict[str, Any]:
    """Rescan the plugins directory, verify SHA-256 integrity, and return updated plugin records."""
    return manager.refresh()


@router.post("/{plugin_id}/validate")
def validate_plugin(
    plugin_id: str,
    manager: PluginManager = Depends(_get_plugin_manager),
) -> dict[str, Any]:
    """Run static manifest and Python AST security validation for a plugin."""
    try:
        return manager.validate_plugin(plugin_id)
    except PluginNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{plugin_id}/test")
def test_plugin(
    plugin_id: str,
    manager: PluginManager = Depends(_get_plugin_manager),
) -> dict[str, Any]:
    """Run isolated subprocess smoke and security tests for a validated plugin."""
    try:
        return manager.test_plugin(plugin_id)
    except PluginNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PluginPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{plugin_id}/accept")
def accept_plugin(
    plugin_id: str,
    manager: PluginManager = Depends(_get_plugin_manager),
) -> dict[str, Any]:
    """Record explicit user acceptance after passing static validation and isolated tests."""
    try:
        return manager.accept_plugin(plugin_id)
    except PluginNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PluginPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{plugin_id}/enable")
def enable_plugin(
    plugin_id: str,
    manager: PluginManager = Depends(_get_plugin_manager),
) -> dict[str, Any]:
    """Enable an accepted plugin and register its tools into ToolRegistry."""
    try:
        return manager.enable_plugin(plugin_id)
    except PluginNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PluginPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{plugin_id}/disable")
def disable_plugin(
    plugin_id: str,
    manager: PluginManager = Depends(_get_plugin_manager),
) -> dict[str, Any]:
    """Disable an active plugin and immediately unregister its tools from ToolRegistry."""
    try:
        return manager.disable_plugin(plugin_id)
    except PluginNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{plugin_id}/revoke")
def revoke_plugin(
    plugin_id: str,
    manager: PluginManager = Depends(_get_plugin_manager),
) -> dict[str, Any]:
    """Revoke user acceptance, disable plugin, and remove all its tools from ToolRegistry."""
    try:
        return manager.revoke_plugin(plugin_id)
    except PluginNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
