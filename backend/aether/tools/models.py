"""Tool contract, risk levels R0-R4, and structured execution types."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel


class RiskLevel(StrEnum):
    """Risk classification defined in README.md §10.1."""

    R0 = "R0"  # Read-only without changing system state
    R1 = "R1"  # Low risk, bounded, easily reversible
    R2 = "R2"  # Medium risk, data/config modification; approval or trusted session
    R3 = "R3"  # High risk, destructive/install/external; always separate approval
    R4 = "R4"  # Critical/admin; blocked by default


RISK_LEVEL_ORDER: dict[RiskLevel, int] = {
    RiskLevel.R0: 0,
    RiskLevel.R1: 1,
    RiskLevel.R2: 2,
    RiskLevel.R3: 3,
    RiskLevel.R4: 4,
}


def max_risk_level(base: RiskLevel, override: RiskLevel | None) -> RiskLevel:
    """Return the monotonically higher risk level (never allows downgrading base risk)."""
    if override is None:
        return base
    return override if RISK_LEVEL_ORDER[override] > RISK_LEVEL_ORDER[base] else base


class ToolError(Exception):
    """Base error for Tool Registry operations."""


class UnknownToolError(ToolError):
    """Raised when an invocation references a tool not in ToolRegistry."""


class ToolValidationError(ToolError):
    """Raised when tool arguments fail strict schema validation."""


class ToolScopeViolationError(ToolError):
    """Raised when validated arguments target a resource outside allowed scope."""


class ToolUnavailableError(ToolError):
    """Raised when a registered tool is currently unavailable."""


class ToolExecutionError(ToolError):
    """Raised when a tool handler fails during execution."""


class ToolVerificationError(ToolError):
    """Raised when independent result verification fails after execution."""


@dataclass(frozen=True, slots=True)
class ScopeAssessment:
    """Result of validating an invocation against tool resource boundaries."""

    allowed: bool
    scope_path: str
    target_resources: tuple[str, ...]
    expected_effect: str
    denial_reason: str | None = None
    effective_risk_level: RiskLevel | None = None
    reversible_override: bool | None = None
    sends_data_externally_override: bool | None = None
    require_explicit_approval: bool = False
    action_preview: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class VerificationOutcome:
    """Result of independent post-execution verification."""

    verified: bool
    details: str | None = None


@dataclass(frozen=True, slots=True)
class ToolExecutionContext:
    """Least-privilege execution context passed to tools (no direct DB or PermissionManager access)."""

    workspace_notes_dir: Path
    host: str
    port: int
    diagnostics_provider: Callable[[], dict[str, Any]]
    registry_summary_provider: Callable[[], list[dict[str, Any]]]
    workspace_dir: Path | None = None
    allowed_read_roots: tuple[Path, ...] = ()
    allowed_write_roots: tuple[Path, ...] = ()
    app_launcher: Callable[[str, Path], dict[str, Any]] | None = None
    memory_search_provider: Callable[[str, str], dict[str, Any]] | None = None
    memory_remember_provider: Callable[[str, str, str], dict[str, Any]] | None = None
    playbook_save_provider: Callable[[str, list[str], str], dict[str, Any]] | None = None
    playbook_list_provider: Callable[[str | None], dict[str, Any]] | None = None
    playbook_delete_provider: Callable[[str], dict[str, Any]] | None = None
    plugin_factory_generate_provider: Callable[[str, str | None], dict[str, Any]] | None = None
    vision_analyze_provider: Callable[..., dict[str, Any]] | None = None
    vision_foreground_window_provider: Callable[[], tuple[str | None, str | None]] | None = None
    deep_windows_adapter: Any | None = None
    ui_automation_adapter: Any | None = None
    browser_adapter: Any | None = None
    browser_allowed_private_hosts: frozenset[str] = frozenset()
    browser_dns_resolver: Any | None = None
    computer: Any | None = None
    reminders: Any | None = None
    clipboard_ai: Any | None = None
    pause_listening_provider: Callable[[], object] | None = None
    brief: Any | None = None
    workspaces: Any | None = None
    knowledge: Any | None = None
    pc: Any | None = None
    environment: Any | None = None
    watchers: Any | None = None
    dev: Any | None = None
    vault: Any | None = None
    briefing: Any | None = None

    def effective_workspace_dir(self) -> Path:
        return self.workspace_dir or self.workspace_notes_dir

    def effective_read_roots(self) -> tuple[Path, ...]:
        return self.allowed_read_roots or (self.effective_workspace_dir(), self.workspace_notes_dir)

    def effective_write_roots(self) -> tuple[Path, ...]:
        return self.allowed_write_roots or (self.effective_workspace_dir(), self.workspace_notes_dir)


@dataclass(frozen=True, slots=True)
class AuthorizationToken:
    """Single-use capability token issued exclusively by PermissionManager."""

    token_id: str
    tool_name: str
    arguments_sha256: str
    gate_signature: str


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Immutable specification of a registered AETHER tool."""

    name: str
    title: str
    description: str
    risk_level: RiskLevel
    args_model: type[BaseModel]
    required_capabilities: frozenset[str]
    reversible: bool
    sends_data_externally: bool
    timeout_seconds: float
    scope_validator: Callable[[BaseModel, ToolExecutionContext], ScopeAssessment]
    handler: Callable[[BaseModel, ToolExecutionContext], dict[str, Any]]
    verifier: Callable[[BaseModel, dict[str, Any], ToolExecutionContext], VerificationOutcome]
    availability_check: Callable[[ToolExecutionContext], tuple[bool, str | None]]
    short_description: str = ""
    examples: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

