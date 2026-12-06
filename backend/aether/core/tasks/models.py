"""Task domain models and status definitions for AETHER."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class TaskStatus(StrEnum):
    """Lifecycle states of a top-level AETHER task."""

    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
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
    """Lifecycle states of an individual task step."""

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
    """A planned action produced prior to execution."""

    title: str
    description: str
    action_type: str
    tool_name: str | None = None
    tool_args: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TaskPlan:
    """Output of a planner separating intent from execution."""

    title: str
    task_type: str
    supported: bool
    steps: tuple[PlannedStep, ...] = ()
    unsupported_reason: str | None = None


@dataclass(slots=True)
class StepExecutionResult:
    """Structured output returned by an individual step executor."""

    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
