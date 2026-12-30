"""Task domain models, deterministic status derivation, and Stage 6 recovery contracts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class TaskStatus(StrEnum):
    """Lifecycle states of a top-level AETHER task."""

    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in {
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }


class StepStatus(StrEnum):
    """Lifecycle states of an individual task step (README.md §6.3)."""

    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class PlannedStep:
    """A typed planned step separating intent, execution, dependencies, and success condition."""

    title: str
    description: str
    action_type: str
    tool_name: str | None = None
    tool_args: dict[str, Any] = field(default_factory=dict)
    intent: str = ""
    success_condition: str = "Operacja zakończona i niezależnie zweryfikowana."
    depends_on: tuple[int, ...] = ()
    mutates_state: bool = False
    output_key: str | None = None
    condition_type: str = "tool_verified"


@dataclass(frozen=True, slots=True)
class TaskPlan:
    """Output of a planner separating intent from execution."""

    title: str
    task_type: str
    supported: bool
    steps: tuple[PlannedStep, ...] = ()
    unsupported_reason: str | None = None


@dataclass(frozen=True, slots=True)
class StepVerificationRecord:
    """Independent verification outcome for a step's success condition (README.md §6.4)."""

    verified: bool
    condition: str
    details: str
    verified_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "condition": self.condition,
            "details": self.details,
            "verified_at": self.verified_at,
        }


@dataclass(frozen=True, slots=True)
class RepairRecord:
    """Audit record of bounded self-repair for a step (max 1 controlled attempt, README.md §18)."""

    attempted: bool
    attempts_count: int
    actions: list[str] = field(default_factory=list)
    reverification: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempted": self.attempted,
            "attempts_count": self.attempts_count,
            "actions": list(self.actions),
            "reverification": self.reverification,
        }


@dataclass(frozen=True, slots=True)
class TaskErrorReport:
    """Structured error report produced when a task halts on failure (README.md §18.4)."""

    step_index: int
    step_title: str
    tool_name: str | None
    action_type: str
    error_excerpt: str
    repair_attempts: list[str] = field(default_factory=list)
    reverification_result: str | None = None
    possible_causes: list[str] = field(default_factory=list)
    suggested_solutions: list[str] = field(default_factory=list)
    system_state_changed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_index": self.step_index,
            "step_title": self.step_title,
            "tool_name": self.tool_name,
            "action_type": self.action_type,
            "error_excerpt": self.error_excerpt,
            "repair_attempts": list(self.repair_attempts),
            "reverification_result": self.reverification_result,
            "possible_causes": list(self.possible_causes),
            "suggested_solutions": list(self.suggested_solutions),
            "system_state_changed": self.system_state_changed,
        }


@dataclass(slots=True)
class StepExecutionResult:
    """Structured output returned by an individual step executor."""

    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    verification: StepVerificationRecord | None = None
    repair: RepairRecord | None = None
    error_kind: str | None = None


def derive_task_status(
    steps: Sequence[Mapping[str, Any]],
    *,
    pause_requested: bool = False,
    planning: bool = False,
    unsupported: bool = False,
) -> TaskStatus:
    """Deterministically compute parent TaskStatus strictly from step states and verifications.

    Never returns ``TaskStatus.COMPLETED`` unless every step is ``completed`` AND
    independently verified (``verification.verified is True``). Only a scene may also have skipped steps.
    """
    if unsupported:
        return TaskStatus.FAILED
    if planning:
        return TaskStatus.PLANNING
    if not steps:
        return TaskStatus.FAILED

    statuses = [str(step.get("status", "")) for step in steps]

    if StepStatus.CANCELLED in statuses:
        return TaskStatus.CANCELLED
    if StepStatus.FAILED in statuses:
        return TaskStatus.FAILED
    if StepStatus.WAITING_FOR_APPROVAL in statuses:
        return TaskStatus.WAITING_FOR_APPROVAL
    if StepStatus.RUNNING in statuses:
        return TaskStatus.RUNNING

    # A step skipped without any failure belongs to a scene, where one missing thing does not stop the rest.
    steps = [step for step, status in zip(steps, statuses, strict=True) if status != StepStatus.SKIPPED]
    if steps and all(step.get("status") == StepStatus.COMPLETED for step in steps):
        all_verified = all(
            isinstance(step.get("verification"), Mapping)
            and step["verification"].get("verified") is True
            for step in steps
        )
        return TaskStatus.COMPLETED if all_verified else TaskStatus.FAILED

    if not steps:
        return TaskStatus.FAILED
    if pause_requested:
        return TaskStatus.PAUSED
    if StepStatus.READY in statuses:
        return TaskStatus.RUNNING
    return TaskStatus.PENDING
