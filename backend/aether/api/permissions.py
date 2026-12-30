"""FastAPI endpoints for Tool Registry inspection and Permission Manager R0-R4."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from aether.api.security import require_session_token
from aether.computer.tools import INPUT_SCOPE
from aether.core.permissions.manager import (
    ApprovalConflictError,
    ApprovalNotFoundError,
    PermissionManager,
)
from aether.tools.models import UnknownToolError

router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(require_session_token)],
)


class UpdatePolicyRequest(BaseModel):
    """User action to update allowed R1 automation setting."""

    r1_auto_allow: bool


class DecideApprovalRequest(BaseModel):
    """Explicit user decision on a pending approval request."""

    approved: bool
    reason: str | None = Field(default=None, max_length=500)


class StartTrustedSessionRequest(BaseModel):
    """Manual activation of a time-limited trusted session for R1/R2 tools."""

    duration_minutes: int = Field(default=15, ge=1, le=60)
    allowed_tools: list[str] = Field(..., min_length=1, max_length=20)


def _get_permission_manager(request: Request) -> PermissionManager:
    return request.app.state.permission_manager


@router.get("/tools")
def list_registered_tools(request: Request) -> dict[str, Any]:
    """Return metadata and availability of all registered tools."""
    registry = request.app.state.tool_registry
    tool_ctx = request.app.state.tool_context
    return {"tools": registry.list_tools(tool_ctx)}


@router.get("/tools/catalog")
def get_tool_catalog(
    request: Request,
    include_r4: bool = Query(default=False),
    include_unavailable: bool = Query(default=False),
) -> dict[str, Any]:
    """Return the structured JSON tool catalog used for LLM-first routing."""
    registry = request.app.state.tool_registry
    tool_ctx = request.app.state.tool_context
    return {
        "catalog": registry.build_tool_catalog(
            tool_ctx,
            include_r4=include_r4,
            include_unavailable=include_unavailable,
        )
    }


def _attach_scopes(status_payload: dict[str, Any], request: Request) -> dict[str, Any]:
    tool_ctx = request.app.state.tool_context
    return {
        **status_payload,
        "allowed_scopes": {
            "read_roots": [str(p.resolve()) for p in tool_ctx.effective_read_roots()],
            "write_roots": [str(p.resolve()) for p in tool_ctx.effective_write_roots()],
        },
    }


@router.get("/permissions/status")
def get_permissions_status(
    request: Request,
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Return active R0-R4 policy, active trusted session, allowed scopes, and pending approvals."""
    return _attach_scopes(pm.get_status(), request)


@router.post("/permissions/policy")
def update_permission_policy(
    payload: UpdatePolicyRequest,
    request: Request,
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Update user-configurable R1 auto-allow policy (R2/R3/R4 rules remain fixed)."""
    pm.set_r1_auto_allow(payload.r1_auto_allow)
    return _attach_scopes(pm.get_status(), request)


@router.post("/permissions/approvals/{approval_id}/decide")
def decide_approval(
    approval_id: str,
    payload: DecideApprovalRequest,
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Approve or deny a pending operation request."""
    try:
        decision = pm.decide_approval(
            approval_id,
            approved=payload.approved,
            reason=payload.reason,
        )
    except ApprovalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ApprovalConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return {"approval": decision}


@router.post("/permissions/trusted-session", status_code=status.HTTP_201_CREATED)
def start_trusted_session(
    payload: StartTrustedSessionRequest,
    request: Request,
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Start a time-limited trusted session strictly for R1/R2 tools in allowed scopes."""
    tool_ctx = request.app.state.tool_context
    scope_roots = list(tool_ctx.effective_write_roots())
    if "terminal.run_allowed" in payload.allowed_tools:
        scope_roots.extend(tool_ctx.effective_read_roots())
    if tool_ctx.computer is not None:
        if any(name.startswith("computer.") for name in payload.allowed_tools):
            scope_roots.append(Path(INPUT_SCOPE))
        files_root = tool_ctx.computer.files_root()
        if "computer.files" in payload.allowed_tools and files_root is not None:
            scope_roots.append(files_root)
    try:
        session = pm.start_trusted_session(
            duration_minutes=payload.duration_minutes,
            allowed_tools=payload.allowed_tools,
            scope_path=scope_roots,
        )
    except (ValueError, UnknownToolError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return {"trusted_session": session}


@router.delete("/permissions/trusted-session")
def revoke_trusted_session(
    request: Request,
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Immediately revoke any active trusted session."""
    revoked = pm.revoke_trusted_session()
    return {"revoked": revoked, "status": _attach_scopes(pm.get_status(), request)}


@router.get("/permissions/events")
def list_security_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    """Return persisted security and permission decisions for Activity Center."""
    store = request.app.state.store
    return {"events": store.list_security_events(limit=limit)}
