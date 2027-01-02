"""One way for buttons in the interface to run a registered tool."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from aether.core.permissions.manager import PermissionDecisionKind, PermissionDeniedError
from aether.core.tasks.computer_commands import single_step_plan
from aether.core.tasks.manager import TaskConflictError
from aether.tools.models import RiskLevel, ToolError, ToolSpec, max_risk_level


def run_without_consent(state: Any, name: str, args: dict[str, Any]) -> tuple[ToolSpec, dict[str, Any] | None]:
    """Run an R0/R1 tool now; the result is None when the user would have to agree first."""
    spec, _args, scope = state.tool_registry.validate_and_assess(name, args, state.tool_context)
    risk = max_risk_level(spec.risk_level, scope.effective_risk_level)
    direct = risk is RiskLevel.R0 or (risk is RiskLevel.R1 and state.permission_manager.get_r1_auto_allow())
    if direct and not scope.require_explicit_approval:
        granted = state.permission_manager.evaluate_and_authorize(
            tool_name=name, raw_args=args, ctx=state.tool_context, task_id=None, step_id=None
        )
        if granted.decision is PermissionDecisionKind.ALLOW:
            result = state.tool_registry.execute(
                granted.spec, granted.parsed_args, state.tool_context, auth_token=granted.auth_token,
                verify_token=state.permission_manager.verify_and_burn_token,
            )  # fmt: skip
            return spec, result
    return spec, None


def run_or_submit(state: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """``{result}`` for R0/R1 tools; anything that needs consent becomes an ordinary task: ``{task}``."""
    spec, result = run_without_consent(state, name, args)
    if result is not None:
        return {"result": result}
    plan = single_step_plan(spec.title, name, args)
    return {"task": state.task_manager.submit_command(plan.title, resolved_plan=plan)}


def run_from_button(request: Request, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Buttons use the same tools and the same Permission Manager as commands."""
    try:
        return run_or_submit(request.app.state, name, args)
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except TaskConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
