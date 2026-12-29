"""FastAPI router for Stage 10 Plugin System (validate -> test -> accept -> enable/disable/revoke)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.api.security import require_session_token
from aether.core.permissions.manager import PermissionDecisionKind
from aether.core.tasks.computer_commands import single_step_plan
from aether.core.tasks.manager import TaskConflictError
from aether.plugins.factory import (
    PluginFactoryConflictError,
    PluginFactoryError,
    PluginFactoryGenerateRequest,
    PluginFactoryNotFoundError,
    PluginFactoryService,
    PluginFactoryValidationError,
)
from aether.plugins.host import CONFIG_MODELS, HostServices
from aether.plugins.manager import PluginManager, PluginNotFoundError, PluginPolicyError
from aether.tools.models import RiskLevel, ToolError, UnknownToolError, max_risk_level

router = APIRouter(
    prefix="/api/v1/plugins",
    dependencies=[Depends(require_session_token)],
)


def _get_plugin_manager(request: Request) -> PluginManager:
    return request.app.state.plugin_manager


def _get_plugin_factory(request: Request) -> PluginFactoryService:
    return request.app.state.plugin_factory


@router.get("/factory/candidates")
def list_factory_candidates(
    factory: PluginFactoryService = Depends(_get_plugin_factory),
) -> dict[str, Any]:
    """List staged and historical Plugin Factory candidates."""
    return factory.list_candidates()


@router.post("/factory/generate")
async def generate_plugin_candidate(
    payload: PluginFactoryGenerateRequest,
    factory: PluginFactoryService = Depends(_get_plugin_factory),
) -> dict[str, Any]:
    """Generate, AST-validate, and test a plugin candidate in isolated python -I subprocesses (max 3 attempts)."""
    try:
        candidate = await factory.generate_plugin(
            goal=payload.goal,
            plugin_name=payload.plugin_name,
        )
        return candidate.model_dump()
    except PluginFactoryValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except PluginFactoryError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/factory/candidates/{candidate_id}/install")
def install_factory_candidate(
    candidate_id: str,
    factory: PluginFactoryService = Depends(_get_plugin_factory),
) -> dict[str, Any]:
    """Manually approve & install a verified candidate into PluginManager (re-verifies AST & SHA-256)."""
    try:
        return factory.install_candidate(candidate_id)
    except PluginFactoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PluginFactoryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PluginFactoryValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post("/factory/candidates/{candidate_id}/reject")
def reject_factory_candidate(
    candidate_id: str,
    factory: PluginFactoryService = Depends(_get_plugin_factory),
) -> dict[str, Any]:
    """Reject a staged plugin candidate and clean up temporary staging files."""
    try:
        return factory.reject_candidate(candidate_id)
    except PluginFactoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PluginFactoryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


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


class PluginRunRequest(BaseModel):
    """One tool of an enabled plugin, started by the user from its panel."""

    model_config = ConfigDict(extra="forbid")

    tool: str = Field(..., pattern=r"^[a-z][a-z0-9_]{1,48}$")
    args: dict[str, Any] = Field(default_factory=dict)


@router.post("/{plugin_id}/run")
def run_plugin_tool(plugin_id: str, payload: PluginRunRequest, request: Request) -> dict[str, Any]:
    """Return ``{result}`` for R0/R1 tools; anything that needs consent becomes an ordinary task: ``{task}``."""
    state = request.app.state
    name = f"plugin.{plugin_id}.{payload.tool}"
    try:
        spec, _args, scope = state.tool_registry.validate_and_assess(name, payload.args, state.tool_context)
        risk = max_risk_level(spec.risk_level, scope.effective_risk_level)
        direct = risk is RiskLevel.R0 or (risk is RiskLevel.R1 and state.permission_manager.get_r1_auto_allow())
        if direct and not scope.require_explicit_approval:
            granted = state.permission_manager.evaluate_and_authorize(
                tool_name=name, raw_args=payload.args, ctx=state.tool_context, task_id=None, step_id=None
            )
            if granted.decision is PermissionDecisionKind.ALLOW:
                result = state.tool_registry.execute(
                    granted.spec, granted.parsed_args, state.tool_context, auth_token=granted.auth_token,
                    verify_token=state.permission_manager.verify_and_burn_token,
                )  # fmt: skip
                return {"result": result}
        plan = single_step_plan(spec.title, name, payload.args)
        return {"task": state.task_manager.submit_command(plan.title, resolved_plan=plan)}
    except UnknownToolError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Najpierw włącz tę wtyczkę.") from exc
    except TaskConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


def _config_payload(host: HostServices, plugin_id: str) -> dict[str, Any]:
    if plugin_id not in CONFIG_MODELS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ta wtyczka nie ma ustawień.")
    fields = []
    for name, schema in CONFIG_MODELS[plugin_id].model_json_schema()["properties"].items():
        fields.append(
            {"name": name, "title": schema["title"], "type": schema["type"], "minimum": schema.get("minimum"),
             "maximum": schema.get("maximum"), "options": schema.get("enum")}
        )  # fmt: skip
    return {"values": host.config(plugin_id).model_dump(), "fields": fields}


@router.get("/{plugin_id}/config")
def get_plugin_config(plugin_id: str, request: Request) -> dict[str, Any]:
    """Settings of a built-in plugin with field descriptions for the form."""
    return _config_payload(request.app.state.host_services, plugin_id)


@router.put("/{plugin_id}/config")
def save_plugin_config(plugin_id: str, values: dict[str, Any], request: Request) -> dict[str, Any]:
    """Replace the settings; only the user's own form calls this, never a plugin or a model."""
    host: HostServices = request.app.state.host_services
    if plugin_id in CONFIG_MODELS:
        try:
            host.save_config(plugin_id, values)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(first["msg"]).removeprefix("Value error, "),
            ) from exc
    return _config_payload(host, plugin_id)
