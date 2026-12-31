"""One shape for all Windows tools: a tool has typed actions, each with its own risk level, plan, work and check."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
    max_risk_level,
)
from aether.tools.pc.catalog import AppCatalog
from aether.tools.pc.system import PcSystem

PLAN_SECONDS = 15 * 60


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PcServices:
    """What the Windows tools share while AETHER is running. Nothing here is written to the disk."""

    def __init__(
        self,
        system: PcSystem | None = None,
        *,
        protected: tuple[Path, ...] = (),
        clipboard_history: Any | None = None,
        language: Callable[[], str] = lambda: "pl",
        clock: Callable[[], float] = time.monotonic,
        store: Any | None = None,
    ) -> None:
        self.system = system or PcSystem()
        self.catalog = AppCatalog(self.system)
        self.protected = protected
        self.clipboard_history = clipboard_history
        self.language = language
        self.store = store
        self.power_timer: threading.Timer | None = None
        self.muted_programs: set[str] = set()  # silenced by "mute_background", so that only they come back
        self._clock = clock
        self._held: dict[tuple[str, str], tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def say(self, polish: str, english: str) -> str:
        """For lines of a result, which the interface shows exactly as they are."""
        return english if self.language() == "en" else polish

    # What the user saw on the consent card is kept, so exactly that is carried out.
    def hold(self, kind: str, key: str, value: Any) -> Any:
        with self._lock:
            self._held[kind, key] = (self._clock(), value)
            while len(self._held) > 20:
                del self._held[next(iter(self._held))]
        return value

    def held(self, kind: str, key: str) -> Any | None:
        with self._lock:
            at, value = self._held.get((kind, key), (0.0, None))
            return value if value is not None and self._clock() - at <= PLAN_SECONDS else None

    def take(self, kind: str, key: str) -> Any:
        value = self.held(kind, key)
        with self._lock:
            self._held.pop((kind, key), None)
        if value is None:
            raise ToolExecutionError("Podgląd wygasł. Powtórz polecenie.")
        return value

    def save_files_undo(self, folder: str, payload: dict[str, Any]) -> int | None:
        if self.store is not None:
            return self.store.push_undo_entry("files", folder, payload)
        return None

    def latest_files_undo(self) -> dict[str, Any] | None:
        if self.store is not None:
            return self.store.latest_undo_entry("files")
        return None

    def clear_files_undo(self, entry_id: int | None = None) -> None:
        with self._lock:
            self._held.pop(("undo", ""), None)
        if self.store is not None and entry_id is not None:
            self.store.delete_undo_entry(entry_id)


@dataclass(frozen=True, slots=True)
class Action:
    """``plan`` says what will happen, ``run`` does it, ``check`` looks at the system again and returns a problem."""

    risk: RiskLevel
    plan: Callable[[Any, ToolExecutionContext], ScopeAssessment]
    run: Callable[[Any, ToolExecutionContext], dict[str, Any]]
    check: Callable[[Any, dict[str, Any], ToolExecutionContext], str | None] = field(default=lambda *_: None)


def services(ctx: ToolExecutionContext) -> PcServices:
    if ctx.pc is None:
        raise ToolExecutionError("To narzędzie działa tylko w Windows.")
    return ctx.pc


def allow(effect: str, *targets: str, **changes: Any) -> ScopeAssessment:
    return ScopeAssessment(True, "windows:pc", targets, effect, **changes)


def deny(reason: str, *targets: str) -> ScopeAssessment:
    return ScopeAssessment(False, "windows:pc", targets, "Zablokowano.", denial_reason=reason)


def critical(reason: str, *targets: str) -> ScopeAssessment:
    """A hard R4 stop: Permission Manager records it and no consent can lift it."""
    return ScopeAssessment(
        True, "windows:pc:critical", targets, f"Zablokowano (R4): {reason}", effective_risk_level=RiskLevel.R4,
        reversible_override=False, require_explicit_approval=True,
    )  # fmt: skip


def report(summary: str, lines: list[str] | None = None, **data: Any) -> dict[str, Any]:
    """``summary`` is one stiff sentence, ``content`` the details line by line."""
    return {"done": True, "summary": summary, **({"content": "\n".join(lines)} if lines else {}), **data}


def wait_until(ready: Callable[[], bool], seconds: float = 1.5) -> bool:
    deadline = time.monotonic() + seconds
    while not ready():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def size_text(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit != "MB" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def pc_tool(actions: dict[str, Action], *, args_model: type[Args], title: str, **fields: Any) -> ToolSpec:
    """The base level is the lowest of the actions; Permission Manager only ever raises it."""

    def scope(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
        action = actions[args.action]
        plan = action.plan(args, ctx)
        risk = max_risk_level(action.risk, plan.effective_risk_level)
        reversible = plan.reversible_override
        return ScopeAssessment(
            plan.allowed, plan.scope_path, plan.target_resources, plan.expected_effect, denial_reason=plan.denial_reason,
            effective_risk_level=risk, reversible_override=risk is not RiskLevel.R3 if reversible is None else reversible,
            require_explicit_approval=plan.require_explicit_approval or risk is RiskLevel.R3,
        )  # fmt: skip

    def handler(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
        return {"action": args.action, **actions[args.action].run(args, ctx)}

    def verifier(args: Any, output: dict[str, Any], ctx: ToolExecutionContext) -> VerificationOutcome:
        problem = None if output.get("done") is True else "Nie potwierdzono wykonania."
        problem = problem or actions[args.action].check(args, output, ctx)
        return VerificationOutcome(problem is None, problem or "Wynik zweryfikowany.")

    lowest = min((action.risk for action in actions.values()), key=lambda level: level.value)
    return ToolSpec(
        **{
            "title": title, "risk_level": lowest, "args_model": args_model, "reversible": True,
            "required_capabilities": frozenset({"windows_pc"}), "sends_data_externally": False, "timeout_seconds": 30.0,
            "scope_validator": scope, "handler": handler, "verifier": verifier,
            "availability_check": lambda ctx: (ctx.pc is not None, None if ctx.pc else "To narzędzie działa tylko w Windows."),
            **fields,
        }
    )  # fmt: skip
