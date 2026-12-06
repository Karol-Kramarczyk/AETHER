"""FastAPI endpoints for Tool Registry inspection and Permission Manager R0-R4."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from aether.api.security import require_session_token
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


@router.get("/permissions/status")
def get_permissions_status(
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Return active R0-R4 policy, active trusted session, and pending approvals."""
    return pm.get_status()


@router.post("/permissions/policy")
def update_permission_policy(
    payload: UpdatePolicyRequest,
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Update user-configurable R1 auto-allow policy (R2/R3/R4 rules remain fixed)."""
    pm.set_r1_auto_allow(payload.r1_auto_allow)
    return pm.get_status()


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
    """Start a time-limited trusted session strictly for R1/R2 tools in workspace_notes."""
    tool_ctx = request.app.state.tool_context
    try:
        session = pm.start_trusted_session(
            duration_minutes=payload.duration_minutes,
            allowed_tools=payload.allowed_tools,
            scope_path=tool_ctx.workspace_notes_dir,
        )
    except (ValueError, UnknownToolError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return {"trusted_session": session}


@router.delete("/permissions/trusted-session")
def revoke_trusted_session(
    pm: PermissionManager = Depends(_get_permission_manager),
) -> dict[str, Any]:
    """Immediately revoke any active trusted session."""
    revoked = pm.revoke_trusted_session()
    return {"revoked": revoked, "status": pm.get_status()}


@router.get("/permissions/events")
def list_security_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    """Return persisted security and permission decisions for Activity Center."""
    store = request.app.state.store
    return {"events": store.list_security_events(limit=limit)}
