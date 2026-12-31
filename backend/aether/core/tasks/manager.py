"""Agent Engine & TaskManager: multi-step execution, pause/resume, verification, and §18 self-repair."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from aether.ai.protocol import refusal, styled_result
from aether.config.secret_scan import mask_secrets
from aether.core import orbital
from aether.core.permissions.manager import (
    ApprovalReplayError,
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.core.tasks.executor import (
    StepDependencyError,
    execute_task_step,
    resolve_step_tool_args,
    verify_step_condition,
)
from aether.core.tasks.models import (
    RepairRecord,
    StepExecutionResult,
    StepStatus,
    StepVerificationRecord,
    TaskPlan,
    TaskStatus,
    derive_task_status,
)
from aether.core.tasks.planner import RuleBasedTaskPlanner, TaskPlanner
from aether.core.tasks.recovery import (
    MAX_REPAIR_ATTEMPTS_PER_STEP,
    build_task_error_report,
    propose_safe_repair,
)
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import (
    RiskLevel,
    ToolError,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolValidationError,
    ToolVerificationError,
    UnknownToolError,
    max_risk_level,
)
from aether.tools.registry import ToolRegistry

logger = logging.getLogger("aether.tasks")

SETTING_DRY_RUN = "computer.dry_run"
SCENE_TASK = "scene"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _classify_exception(exc: Exception) -> str:
    if isinstance(exc, ApprovalReplayError):
        return "approval_replay"
    if isinstance(exc, PermissionDeniedError):
        return "permission_denied"
    if isinstance(exc, ToolScopeViolationError):
        return "scope_violation"
    if isinstance(exc, ToolValidationError):
        return "validation_error"
    if isinstance(exc, UnknownToolError):
        return "unknown_tool"
    if isinstance(exc, ToolVerificationError):
        return "verification_failed"
    if isinstance(exc, StepDependencyError):
        return "dependency_error"
    if isinstance(exc, ToolExecutionError):
        return "execution_error"
    return "unexpected_error"


def _scene_result(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """What a scene did, with every step that could not be done and why."""
    done = [step for step in steps if step["status"] == StepStatus.COMPLETED]
    lines = [
        f"{step['title']}: {(step.get('result') or {}).get('summary') or step['title']}"
        if step["status"] == StepStatus.COMPLETED else f"Pominięto: {step['title']}: {step.get('error') or 'brak powodu'}"
        for step in steps
    ]  # fmt: skip
    skipped = len(steps) - len(done)
    summary = f"Wykonano kroki sceny: {len(done)} z {len(steps)}."
    return {
        "summary": f"{summary} Pominięto: {skipped}." if skipped else summary, "completed_steps": len(done),
        "skipped_steps": skipped, "content": "\n".join(lines),
    }  # fmt: skip


def _wait_interruptible(
    delay_seconds: float,
    cancel_event: threading.Event,
    pause_event: threading.Event,
) -> Literal["ok", "cancel", "pause"]:
    """Wait for ``delay_seconds`` while waking immediately on cancel or pause."""
    if cancel_event.is_set():
        return "cancel"
    if pause_event.is_set():
        return "pause"
    if delay_seconds <= 0:
        return "ok"
    deadline = time.monotonic() + delay_seconds
    while True:
        if cancel_event.is_set():
            return "cancel"
        if pause_event.is_set():
            return "pause"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "ok"
        cancel_event.wait(timeout=min(0.02, remaining))


class TaskConflictError(Exception):
    """Raised when an operation conflicts with current task state."""


class TaskNotFoundError(Exception):
    """Raised when a task id does not exist."""


class TaskManager:
    """Manages multi-step planning, permission checks, execution, pause/resume, and §18 self-repair."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        host: str,
        port: int,
        session_id_provider: Callable[[], str],
        tool_registry: ToolRegistry,
        permission_manager: PermissionManager,
        tool_context: ToolExecutionContext,
        planner: TaskPlanner | None = None,
        step_delay_seconds: float = 0.15,
        on_task_finished: Callable[[dict[str, Any]], None] | None = None,
        task_guard: Callable[[list[str]], AbstractContextManager[None]] | None = None,
        on_cancel: Callable[[], None] | None = None,
        formal: Callable[[], bool] = lambda: False,
    ) -> None:
        self._store = store
        self._host = host
        self._port = port
        self._session_id_provider = session_id_provider
        self._tool_registry = tool_registry
        self._permission_manager = permission_manager
        self._tool_context = tool_context
        self._planner: TaskPlanner = planner or RuleBasedTaskPlanner()
        self._step_delay_seconds = max(0.0, step_delay_seconds)
        self._on_task_finished = on_task_finished
        self._formal = formal  # results and refusals in the "Protocol" manner
        self._task_guard = task_guard or (lambda _tools: nullcontext())
        self._on_cancel = on_cancel or (lambda: None)
        self._lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._pause_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}

    def plan_command(self, command: str) -> TaskPlan | None:
        """Return a deterministic TaskPlan when supported, or None otherwise."""
        cleaned = command.strip()
        if not cleaned:
            return None
        plan = self._planner.plan(cleaned)
        return plan if plan.supported and plan.steps else None

    def plan_fast_path(self, command: str) -> TaskPlan | None:
        """Return a fast-path deterministic TaskPlan for unambiguous preset/structured commands."""
        cleaned = command.strip()
        if not cleaned:
            return None
        fast_fn = getattr(self._planner, "plan_fast_path", None)
        if callable(fast_fn):
            return fast_fn(cleaned)
        return None

    def supports_command(self, command: str) -> bool:
        """Return True if the deterministic planner has an executable plan for the command."""
        return self.plan_command(command) is not None

    def submit_command(
        self, command: str, *, resolved_plan: TaskPlan | None = None
    ) -> dict[str, Any]:
        """Validate, plan, persist, and launch a new task for a user command."""
        cleaned = command.strip()
        if not cleaned:
            raise ValueError("Polecenie nie może być puste.")

        with self._lock:
            current = self._store.get_current_task()
            if current and current["status"] in {
                TaskStatus.PENDING,
                TaskStatus.PLANNING,
                TaskStatus.RUNNING,
                TaskStatus.WAITING_FOR_APPROVAL,
                TaskStatus.PAUSED,
            }:
                raise TaskConflictError(
                    "Inne zadanie jest obecnie aktywne lub wstrzymane. Wznów je, rozstrzygnij zgodę lub zatrzymaj."
                )

            task_id = str(uuid.uuid4())
            session_id = self._session_id_provider()
            resolved_session = session_id if session_id != "uninitialized" else None

            self._store.create_task(
                task_id=task_id,
                session_id=resolved_session,
                command=mask_secrets(cleaned)[0],
                title="Analiza polecenia...",
                task_type="pending",
                status=TaskStatus.PLANNING,
            )
            self._store.record_event(
                event_type="task_created",
                source="aether.tasks",
                message=f"Utworzono zadanie {task_id}",
                session_id=resolved_session,
            )

            plan = resolved_plan if resolved_plan is not None else self._planner.plan(cleaned)
            if not plan.supported:
                now = _utc_now_iso()
                derived = derive_task_status((), unsupported=True)
                failed_task = self._store.update_task(
                    task_id,
                    title=plan.title,
                    task_type=plan.task_type,
                    status=derived,
                    started_at=now,
                    completed_at=now,
                    error=plan.unsupported_reason,
                )
                self._store.record_event(
                    event_type="task_unsupported",
                    source="aether.tasks",
                    message=f"Zadanie {task_id} odrzucone: nieobsługiwane polecenie",
                    session_id=resolved_session,
                )
                if failed_task is None:
                    raise RuntimeError("Failed to load unsupported task")
                return failed_task

            step_rows = [
                {
                    "id": str(uuid.uuid4()),
                    "step_index": idx,
                    "title": planned.title,
                    "description": planned.description,
                    "action_type": planned.action_type,
                    "tool_name": planned.tool_name,
                    "tool_args": planned.tool_args,
                    "intent": planned.intent or planned.description,
                    "success_condition": planned.success_condition,
                    "depends_on": list(planned.depends_on),
                    "mutates_state": planned.mutates_state,
                    "output_key": planned.output_key,
                    "condition_type": planned.condition_type,
                    "status": StepStatus.READY if not planned.depends_on else StepStatus.PENDING,
                }
                for idx, planned in enumerate(plan.steps)
            ]
            self._store.add_task_steps(task_id, step_rows)
            now = _utc_now_iso()
            derived_start = derive_task_status(step_rows)
            task = self._store.update_task(
                task_id,
                title=plan.title,
                task_type=plan.task_type,
                status=derived_start,
                current_step_index=0 if step_rows else None,
                started_at=now,
                execution_context={},
            )

            self._start_worker_locked(task_id, resolved_session)
            if task is None:
                raise RuntimeError("Failed to load started task")
            return task

    def _start_worker_locked(self, task_id: str, session_id: str | None) -> None:
        cancel_event = threading.Event()
        pause_event = threading.Event()
        self._cancel_events[task_id] = cancel_event
        self._pause_events[task_id] = pause_event
        worker = threading.Thread(
            target=self._run_guarded_task,
            args=(task_id, session_id, cancel_event, pause_event),
            name=f"aether-task-{task_id[:8]}",
            daemon=True,
        )
        self._threads[task_id] = worker
        worker.start()

    def _run_guarded_task(
        self, task_id: str, session_id: str | None, cancel_event: threading.Event, pause_event: threading.Event
    ) -> None:
        task = self._store.get_task(task_id)
        with self._task_guard([str(step.get("tool_name")) for step in (task or {}).get("steps", [])]):
            self._run_task(task_id, session_id, cancel_event, pause_event)

    def _dry_run_output(self, tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any] | None:
        """In "plan preview only" mode, describe the step instead of changing anything."""
        if self._store.get_setting(SETTING_DRY_RUN, "false") != "true":
            return None
        spec, _args, scope = self._tool_registry.validate_and_assess(tool_name, raw_args, self._tool_context)
        risk = max_risk_level(spec.risk_level, scope.effective_risk_level)
        if risk in {RiskLevel.R0, RiskLevel.R4}:
            return None  # reading is harmless; R4 must be refused the usual way
        return {
            "dry_run": True,
            "risk_level": risk.value,
            "summary": f"Podgląd, nic nie wykonano ({risk.value}): {scope.expected_effect}",
        }

    def _refresh_step_readiness(self, task_id: str) -> list[dict[str, Any]]:
        """Promote PENDING steps whose upstream dependencies are all COMPLETED into READY."""
        task = self._store.get_task(task_id)
        if task is None:
            return []
        steps = task["steps"]
        completed_indices = {
            s["step_index"] for s in steps if s["status"] == StepStatus.COMPLETED
        }
        changed = False
        for step in steps:
            if step["status"] == StepStatus.PENDING:
                deps = step.get("depends_on") or []
                if all(dep in completed_indices for dep in deps):
                    self._store.update_task_step(step["id"], status=StepStatus.READY)
                    step["status"] = StepStatus.READY
                    changed = True
        if changed:
            refreshed = self._store.get_task(task_id)
            return refreshed["steps"] if refreshed else steps
        return steps

    def _refresh_status(self, task_id: str, steps: list[dict[str, Any]], **fields: Any) -> None:
        refreshed = self._store.get_task(task_id)
        self._store.update_task(task_id, status=derive_task_status(refreshed["steps"] if refreshed else steps), **fields)

    def _await_decision(
        self,
        task_id: str,
        step_id: str,
        step_index: int,
        approval_id: str,
        steps: list[dict[str, Any]],
        cancel_event: threading.Event,
        pause_event: threading.Event,
    ) -> tuple[Literal["approved", "denied", "cancel", "pause"], str | None]:
        """Show the consent card and wait for the user, a pause or a stop."""
        waiter = self._permission_manager.register_approval_waiter(approval_id)
        try:
            self._store.update_task_step(step_id, status=StepStatus.WAITING_FOR_APPROVAL)
            self._refresh_status(task_id, steps, current_step_index=step_index)
            while not waiter.is_set():
                if cancel_event.is_set():
                    self._store.cancel_pending_approvals_for_task(task_id, "Zadanie zostało zatrzymane przez użytkownika.")
                    return "cancel", None
                if pause_event.is_set():
                    self._store.cancel_pending_approvals_for_task(task_id, "Zadanie zostało wstrzymane przez użytkownika.")
                    return "pause", None
                waiter.wait(timeout=0.04)
            record = self._store.get_approval_request(approval_id)
            if record is None or record["status"] != "approved":
                return "denied", record.get("decision_reason") if record else None
            return "approved", None
        finally:
            self._permission_manager.unregister_approval_waiter(approval_id)

    def _scene_consent(
        self,
        task: dict[str, Any],
        steps: list[dict[str, Any]],
        cancel_event: threading.Event,
        pause_event: threading.Event,
    ) -> tuple[Literal["approved", "denied", "cancel", "pause"], str | None]:
        """One consent card with every step that is still to do, before the first of them starts."""
        waiting = [step for step in steps if step["status"] in {StepStatus.READY, StepStatus.PENDING}]
        if not waiting or self._store.get_setting(SETTING_DRY_RUN, "false") == "true":
            return "approved", None
        approval = self._permission_manager.request_scene_approval(
            title=str(task["title"]), steps=waiting, ctx=self._tool_context, task_id=task["id"]
        )
        if approval is None:
            return "approved", None
        first = waiting[0]
        decision, reason = self._await_decision(
            task["id"], first["id"], first["step_index"], approval["id"], steps, cancel_event, pause_event
        )
        if decision != "approved":
            return decision, reason
        try:
            self._permission_manager.grant_scene_steps(approval["id"], task_id=task["id"])
        except PermissionDeniedError as exc:
            return "denied", str(exc)
        self._store.update_task_step(first["id"], status=StepStatus.READY)
        self._refresh_status(task["id"], steps)
        return "approved", None

    def _invoke_tool_once(
        self,
        *,
        task_id: str,
        step_id: str,
        step_index: int,
        tool_name: str,
        raw_args: dict[str, Any],
        steps: list[dict[str, Any]],
        session_id: str | None,
        cancel_event: threading.Event,
        pause_event: threading.Event,
    ) -> tuple[dict[str, Any] | None, str | None, str | None, Literal["ok", "cancel", "pause"]]:
        """Authorize via PermissionManager and execute via ToolRegistry.

        Returns ``(output, error_message, error_kind, control_signal)``.
        """
        try:
            if (preview := self._dry_run_output(tool_name, raw_args)) is not None:
                return preview, None, None, "ok"
            auth = self._permission_manager.evaluate_and_authorize(
                tool_name=tool_name,
                raw_args=raw_args,
                ctx=self._tool_context,
                task_id=task_id,
                step_id=step_id,
            )
        except (PermissionDeniedError, ToolError) as exc:
            message = refusal(str(exc)) if self._formal() else str(exc)
            return None, message, _classify_exception(exc), "ok"

        token = auth.auth_token
        if auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL:
            assert auth.approval_request is not None
            approval_id = auth.approval_request["id"]
            decision, reason = self._await_decision(
                task_id, step_id, step_index, approval_id, steps, cancel_event, pause_event
            )
            if decision in {"cancel", "pause"}:
                return None, None, None, decision
            if decision == "denied":
                reason = reason or f"Operacja '{auth.spec.title}' została odrzucona przez użytkownika."
                return None, reason, "approval_denied", "ok"
            try:
                token = self._permission_manager.consume_approval_and_issue_token(
                    approval_id,
                    task_id=task_id,
                    step_id=step_id,
                    spec=auth.spec,
                    parsed_args=auth.parsed_args,
                )
            except (ApprovalReplayError, PermissionDeniedError) as exc:
                return None, str(exc), _classify_exception(exc), "ok"
            self._store.update_task_step(step_id, status=StepStatus.RUNNING)
            self._refresh_status(task_id, steps)

        assert token is not None
        if cancel_event.is_set():
            return None, None, None, "cancel"
        try:
            output = self._tool_registry.execute(
                auth.spec,
                auth.parsed_args,
                self._tool_context,
                auth_token=token,
                verify_token=self._permission_manager.verify_and_burn_token,
            )
            return output, None, None, "ok"
        except (PermissionDeniedError, ToolError) as exc:
            return None, str(exc), _classify_exception(exc), "ok"

    def _execute_tool_step_with_recovery(
        self,
        *,
        task_id: str,
        step: dict[str, Any],
        steps: list[dict[str, Any]],
        session_id: str | None,
        cancel_event: threading.Event,
        pause_event: threading.Event,
        context: dict[str, Any],
    ) -> tuple[StepExecutionResult | None, Literal["ok", "cancel", "pause"]]:
        """Run a tool step with dependency binding, independent verification, and <= 1 safe repair."""
        tool_name = str(step["tool_name"])
        raw_template_args = step.get("tool_args") if isinstance(step.get("tool_args"), dict) else {}
        step_id = step["id"]
        step_index = step["step_index"]
        condition_type = str(step.get("condition_type") or "tool_verified")
        success_condition = str(
            step.get("success_condition") or "Operacja zakończona i niezależnie zweryfikowana."
        )

        try:
            resolved_args = resolve_step_tool_args(raw_template_args, context)
        except StepDependencyError as exc:
            return (
                StepExecutionResult(
                    success=False,
                    error=str(exc),
                    error_kind="dependency_error",
                    verification=StepVerificationRecord(
                        verified=False,
                        condition=success_condition,
                        details=str(exc),
                        verified_at=_utc_now_iso(),
                    ),
                ),
                "ok",
            )

        output, err_msg, err_kind, ctrl = self._invoke_tool_once(
            task_id=task_id,
            step_id=step_id,
            step_index=step_index,
            tool_name=tool_name,
            raw_args=resolved_args,
            steps=steps,
            session_id=session_id,
            cancel_event=cancel_event,
            pause_event=pause_event,
        )
        if ctrl != "ok":
            return None, ctrl

        verification: StepVerificationRecord | None = None
        if err_msg is None and output is not None:
            verification = verify_step_condition(
                condition_type="tool_verified" if output.get("dry_run") else condition_type,
                success_condition=success_condition,
                output=output,
                ctx=self._tool_context,
            )
            if verification.verified:
                final_output = self._record_step_context(tool_name, step, output, context)
                return (
                    StepExecutionResult(
                        success=True,
                        output=final_output,
                        verification=verification,
                    ),
                    "ok",
                )
            err_msg = verification.details
            err_kind = "verification_failed"

        # Initial attempt failed or failed independent condition verification.
        # Consult bounded self-repair policy (MAX_REPAIR_ATTEMPTS_PER_STEP = 1).
        repair_plan = propose_safe_repair(
            tool_name=tool_name,
            original_args=resolved_args,
            error_message=err_msg or "Błąd kroku.",
            error_kind=err_kind,
            condition_type=condition_type,
        )
        if repair_plan is None or MAX_REPAIR_ATTEMPTS_PER_STEP < 1:
            return (
                StepExecutionResult(
                    success=False,
                    error=err_msg or "Krok zakończył się błędem.",
                    error_kind=err_kind,
                    verification=verification
                    or StepVerificationRecord(
                        verified=False,
                        condition=success_condition,
                        details=err_msg or "Weryfikacja kroku nie powiodła się.",
                        verified_at=_utc_now_iso(),
                    ),
                ),
                "ok",
            )

        # Execute strictly 1 bounded, safe repair attempt + independent re-verification.
        repair_actions = [repair_plan.description]
        self._store.record_event(
            event_type="task_self_repair_attempt",
            source="aether.tasks",
            message=f"Próba samonaprawy (1/1) w zadaniu {task_id}, krok {step_index + 1}: {repair_plan.description}",
            session_id=session_id,
        )

        repaired_args = dict(repair_plan.repaired_args)
        if repair_plan.strategy == "search_project_then_read" and repair_plan.lookup_query:
            search_out, search_err, _search_kind, search_ctrl = self._invoke_tool_once(
                task_id=task_id,
                step_id=step_id,
                step_index=step_index,
                tool_name="files.search",
                raw_args={"query": repair_plan.lookup_query, "scope": "project", "max_results": 10},
                steps=steps,
                session_id=session_id,
                cancel_event=cancel_event,
                pause_event=pause_event,
            )
            if search_ctrl != "ok":
                return None, search_ctrl
            matches = (search_out or {}).get("matches") if isinstance(search_out, dict) else []
            exact = next(
                (
                    m
                    for m in (matches or [])
                    if isinstance(m, dict)
                    and Path(str(m.get("path", ""))).name.lower()
                    == repair_plan.lookup_query.lower()
                ),
                None,
            )
            chosen = exact or (matches[0] if isinstance(matches, list) and matches else None)
            if not isinstance(chosen, dict) or not chosen.get("path"):
                reverify_msg = (
                    f"Ponowna weryfikacja nieudana: nie znaleziono pliku '{repair_plan.lookup_query}' "
                    "również w katalogu projektu."
                )
                if search_err:
                    reverify_msg = f"{reverify_msg} ({search_err})"
                return (
                    StepExecutionResult(
                        success=False,
                        error=err_msg or reverify_msg,
                        error_kind=err_kind or "execution_error",
                        verification=StepVerificationRecord(
                            verified=False,
                            condition=success_condition,
                            details=reverify_msg,
                            verified_at=_utc_now_iso(),
                        ),
                        repair=RepairRecord(
                            attempted=True,
                            attempts_count=1,
                            actions=repair_actions,
                            reverification=reverify_msg,
                        ),
                    ),
                    "ok",
                )
            repaired_args = {**resolved_args, "path": str(chosen["path"])}

        # Enforce §18.3 invariant: never repeat identical tool + identical arguments.
        if repaired_args == resolved_args:
            reverify_msg = "Przerwano samonaprawę: nowe argumenty nie różnią się od pierwotnego wywołania."
            return (
                StepExecutionResult(
                    success=False,
                    error=err_msg or reverify_msg,
                    error_kind=err_kind or "execution_error",
                    verification=StepVerificationRecord(
                        verified=False,
                        condition=success_condition,
                        details=reverify_msg,
                        verified_at=_utc_now_iso(),
                    ),
                    repair=RepairRecord(
                        attempted=True,
                        attempts_count=1,
                        actions=repair_actions,
                        reverification=reverify_msg,
                    ),
                ),
                "ok",
            )

        r_output, r_err, r_kind, r_ctrl = self._invoke_tool_once(
            task_id=task_id,
            step_id=step_id,
            step_index=step_index,
            tool_name=repair_plan.target_tool,
            raw_args=repaired_args,
            steps=steps,
            session_id=session_id,
            cancel_event=cancel_event,
            pause_event=pause_event,
        )
        if r_ctrl != "ok":
            return None, r_ctrl

        if r_err is None and r_output is not None:
            reverification = verify_step_condition(
                condition_type=condition_type,
                success_condition=success_condition,
                output=r_output,
                ctx=self._tool_context,
            )
            if reverification.verified:
                final_output = self._record_step_context(
                    repair_plan.target_tool, step, r_output, context
                )
                return (
                    StepExecutionResult(
                        success=True,
                        output=final_output,
                        verification=reverification,
                        repair=RepairRecord(
                            attempted=True,
                            attempts_count=1,
                            actions=repair_actions,
                            reverification=reverification.details,
                        ),
                    ),
                    "ok",
                )
            r_err = reverification.details
            r_kind = "verification_failed"

        fail_detail = r_err or "Ponowna weryfikacja po próbie samonaprawy nie powiodła się."
        return (
            StepExecutionResult(
                success=False,
                error=fail_detail,
                error_kind=r_kind or err_kind or "execution_error",
                verification=StepVerificationRecord(
                    verified=False,
                    condition=success_condition,
                    details=fail_detail,
                    verified_at=_utc_now_iso(),
                ),
                repair=RepairRecord(
                    attempted=True,
                    attempts_count=1,
                    actions=repair_actions,
                    reverification=fail_detail,
                ),
            ),
            "ok",
        )

    def _record_step_context(
        self,
        tool_name: str,
        step: dict[str, Any],
        output: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Store verified step output in execution context for downstream dependent steps."""
        persisted_output = output
        if tool_name == "system.health_check":
            context["backend_health"] = output
        elif tool_name == "system.collect_diagnostics":
            context["diagnostics"] = output
            tools = output.get("tools", [])
            persisted_output = {
                "collected_at": output.get("collected_at"),
                "available_tools": [t["name"] for t in tools if t.get("available")],
                "missing_tools": [t["name"] for t in tools if not t.get("available")],
                "readiness": output.get("readiness", {}),
            }

        output_key = step.get("output_key")
        if isinstance(output_key, str) and output_key.strip():
            context[output_key] = persisted_output

        context["last_step_output"] = persisted_output
        return persisted_output

    def _finalize_paused(
        self,
        task_id: str,
        next_step_index: int,
        context: dict[str, Any],
        session_id: str | None,
    ) -> None:
        task = self._store.get_task(task_id)
        if task is None:
            return
        steps = self._refresh_step_readiness(task_id)
        derived = derive_task_status(steps, pause_requested=True)
        now = _utc_now_iso()
        self._store.update_task(
            task_id,
            status=derived,
            current_step_index=next_step_index if derived == TaskStatus.PAUSED else None,
            paused_at=now if derived == TaskStatus.PAUSED else None,
            execution_context=context,
        )
        self._store.record_event(
            event_type="task_paused",
            source="aether.tasks",
            message=f"Zadanie {task_id} wstrzymane w bezpiecznym punkcie przed krokiem {next_step_index + 1}",
            session_id=session_id,
        )

    def _finalize_cancelled(
        self,
        task_id: str,
        steps: list[dict[str, Any]],
        from_index: int,
        session_id: str | None,
        context: dict[str, Any] | None = None,
    ) -> None:
        now = _utc_now_iso()
        for step in steps[from_index:]:
            if step["status"] not in {StepStatus.COMPLETED, StepStatus.FAILED}:
                self._store.update_task_step(
                    step["id"],
                    status=StepStatus.CANCELLED,
                    completed_at=now,
                )
        refreshed = self._store.get_task(task_id)
        derived = derive_task_status(refreshed["steps"] if refreshed else steps)
        self._store.update_task(
            task_id,
            status=derived if derived == TaskStatus.CANCELLED else TaskStatus.CANCELLED,
            current_step_index=None,
            paused_at=None,
            completed_at=now,
            execution_context=context if context is not None else self._store.get_task_execution_context(task_id),
            error="Zadanie zostało zatrzymane przez użytkownika.",
        )
        self._store.record_event(
            event_type="task_cancelled",
            source="aether.tasks",
            message=f"Zadanie {task_id} anulowane przez użytkownika",
            session_id=session_id,
        )

    def _build_final_result(
        self,
        task: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        if isinstance(context.get("final_report"), dict):
            return context["final_report"]

        steps = task.get("steps", [])
        previews = [str(s["result"]["summary"]) for s in steps if (s.get("result") or {}).get("dry_run")]
        if previews:
            return {
                "summary": f"Podgląd planu: {len(previews)} z {len(steps)} kroków pominięto, nic nie zmieniono.",
                "dry_run": True,
                "step_summaries": previews,
            }
        if task.get("task_type") == SCENE_TASK:
            return _scene_result(steps)
        last_output = context.get("last_step_output")
        if not isinstance(last_output, dict) and steps:
            last_output = steps[-1].get("result")

        if len(steps) == 1 and isinstance(last_output, dict) and "summary" in last_output:
            return last_output

        step_summaries = [
            str((s.get("result") or {}).get("summary") or s["title"])
            for s in steps
            if s.get("status") == StepStatus.COMPLETED
        ]
        summary = (
            f"Ukończono i zweryfikowano wszystkie kroki ({len(steps)}/{len(steps)})."
            if not step_summaries
            else f"Ukończono i zweryfikowano {len(steps)}/{len(steps)} kroków. Ostatni wynik: {step_summaries[-1]}"
        )
        payload: dict[str, Any] = {
            "summary": summary,
            "completed_steps": len(steps),
            "step_summaries": step_summaries,
        }
        if isinstance(last_output, dict):
            for preview_key in ("stdout", "content", "path"):
                if preview_key in last_output and last_output[preview_key] is not None:
                    payload[preview_key] = last_output[preview_key]
        return payload

    def _run_task(
        self,
        task_id: str,
        session_id: str | None,
        cancel_event: threading.Event,
        pause_event: threading.Event,
    ) -> None:
        context: dict[str, Any] = self._store.get_task_execution_context(task_id)
        try:
            task = self._store.get_task(task_id)
            if task is None:
                return

            steps = self._refresh_step_readiness(task_id)
            is_scene = task["task_type"] == SCENE_TASK
            if is_scene:
                decision, reason = self._scene_consent(task, steps, cancel_event, pause_event)
                first = next(
                    (step for step in steps if step["status"] in {StepStatus.READY, StepStatus.PENDING}), steps[0]
                )
                if decision == "cancel":
                    self._finalize_cancelled(task_id, steps, first["step_index"], session_id, context)
                    return
                if decision == "pause":
                    self._store.update_task_step(first["id"], status=StepStatus.READY, started_at=None)
                    self._finalize_paused(task_id, first["step_index"], context, session_id)
                    return
                if decision == "denied":
                    self._handle_step_failure(
                        task_id=task_id, steps=steps, step=first, error_kind="approval_denied", verification=None,
                        error_message=reason or "Scena została odrzucona przez użytkownika. Żaden krok nie został wykonany.",
                        repair=None, context=context, session_id=session_id,
                    )  # fmt: skip
                    return
            for step in steps:
                step_index = step["step_index"]
                step_id = step["id"]

                # Safe Resume invariant: NEVER re-execute already completed & verified steps!
                if step["status"] == StepStatus.COMPLETED:
                    continue

                if cancel_event.is_set():
                    self._finalize_cancelled(task_id, steps, step_index, session_id, context)
                    return
                if pause_event.is_set():
                    self._finalize_paused(task_id, step_index, context, session_id)
                    return

                # Ensure dependencies are satisfied before running.
                deps = step.get("depends_on") or []
                latest_task = self._store.get_task(task_id)
                latest_steps = latest_task["steps"] if latest_task else steps
                completed_indices = {
                    s["step_index"] for s in latest_steps if s["status"] == StepStatus.COMPLETED
                }
                if not all(dep in completed_indices for dep in deps):
                    err = f"Krok {step_index + 1} ma niespełnione zależności ({deps})."
                    self._handle_step_failure(
                        task_id=task_id,
                        steps=latest_steps,
                        step=step,
                        error_message=err,
                        error_kind="dependency_error",
                        verification=StepVerificationRecord(
                            verified=False,
                            condition=str(step.get("success_condition") or ""),
                            details=err,
                            verified_at=_utc_now_iso(),
                        ),
                        repair=None,
                        context=context,
                        session_id=session_id,
                    )
                    return

                self._store.update_task_step(
                    step_id,
                    status=StepStatus.RUNNING,
                    started_at=_utc_now_iso(),
                )
                refreshed = self._store.get_task(task_id)
                self._store.update_task(
                    task_id,
                    status=derive_task_status(refreshed["steps"] if refreshed else latest_steps),
                    current_step_index=step_index,
                    paused_at=None,
                )

                # Interruptible pre-execution delay: if paused/cancelled here, tool has NOT executed yet.
                wait_signal = _wait_interruptible(
                    self._step_delay_seconds, cancel_event, pause_event
                )
                if wait_signal == "cancel":
                    self._finalize_cancelled(task_id, latest_steps, step_index, session_id, context)
                    return
                if wait_signal == "pause":
                    self._store.update_task_step(
                        step_id,
                        status=StepStatus.READY,
                        started_at=None,
                    )
                    self._finalize_paused(task_id, step_index, context, session_id)
                    return

                if step.get("tool_name"):
                    outcome, ctrl = self._execute_tool_step_with_recovery(
                        task_id=task_id,
                        step=step,
                        steps=latest_steps,
                        session_id=session_id,
                        cancel_event=cancel_event,
                        pause_event=pause_event,
                        context=context,
                    )
                    if ctrl == "cancel":
                        self._finalize_cancelled(task_id, latest_steps, step_index, session_id, context)
                        return
                    if ctrl == "pause":
                        self._store.update_task_step(
                            step_id,
                            status=StepStatus.READY,
                            started_at=None,
                        )
                        self._finalize_paused(task_id, step_index, context, session_id)
                        return
                    assert outcome is not None
                else:
                    outcome = execute_task_step(
                        step["action_type"],
                        store=self._store,
                        host=self._host,
                        port=self._port,
                        context=context,
                    )
                    if outcome.success:
                        outcome.verification = verify_step_condition(
                            condition_type=str(step.get("condition_type") or "tool_verified"),
                            success_condition=str(step.get("success_condition") or ""),
                            output=outcome.output,
                            ctx=self._tool_context,
                        )
                        if not outcome.verification.verified:
                            outcome.success = False
                            outcome.error = outcome.verification.details
                            outcome.error_kind = "verification_failed"

                if not outcome.success and is_scene and outcome.error_kind != "approval_denied":
                    # The steps of a scene are independent: a missing program or headphones must not stop the rest.
                    self._store.update_task_step(
                        step_id,
                        status=StepStatus.SKIPPED,
                        error=outcome.error or "Krok zakończył się błędem.",
                        completed_at=_utc_now_iso(),
                    )
                    steps = self._refresh_step_readiness(task_id)
                    continue

                if not outcome.success:
                    self._handle_step_failure(
                        task_id=task_id,
                        steps=latest_steps,
                        step=step,
                        error_message=outcome.error or "Krok zakończył się błędem.",
                        error_kind=outcome.error_kind,
                        verification=outcome.verification,
                        repair=outcome.repair,
                        context=context,
                        session_id=session_id,
                    )
                    return

                # Independent verification MUST be True before marking step COMPLETED.
                if outcome.verification is None or not outcome.verification.verified:
                    err = "Niezależna weryfikacja warunku sukcesu nie potwierdziła ukończenia kroku."
                    self._handle_step_failure(
                        task_id=task_id,
                        steps=latest_steps,
                        step=step,
                        error_message=err,
                        error_kind="verification_failed",
                        verification=outcome.verification
                        or StepVerificationRecord(
                            verified=False,
                            condition=str(step.get("success_condition") or ""),
                            details=err,
                            verified_at=_utc_now_iso(),
                        ),
                        repair=outcome.repair,
                        context=context,
                        session_id=session_id,
                    )
                    return

                self._store.update_task_step(
                    step_id,
                    status=StepStatus.COMPLETED,
                    result=outcome.output,
                    verification=outcome.verification.to_dict(),
                    repair=outcome.repair.to_dict() if outcome.repair else None,
                    completed_at=_utc_now_iso(),
                )
                steps = self._refresh_step_readiness(task_id)
                self._store.update_task(task_id, execution_context=context)

                # Safe-point check AFTER atomic step completion & verification.
                next_remaining = next(
                    (s for s in steps if s["status"] in {StepStatus.READY, StepStatus.PENDING}),
                    None,
                )
                if cancel_event.is_set() and next_remaining is not None:
                    self._finalize_cancelled(
                        task_id, steps, next_remaining["step_index"], session_id, context
                    )
                    return
                if pause_event.is_set() and next_remaining is not None:
                    self._finalize_paused(task_id, next_remaining["step_index"], context, session_id)
                    return

            final_task = self._store.get_task(task_id)
            if final_task is None:
                return
            derived_final = derive_task_status(final_task["steps"])
            now = _utc_now_iso()
            if derived_final == TaskStatus.COMPLETED:
                result_payload = self._build_final_result(final_task, context)
                if self._formal():
                    changed = any(step.get("mutates_state") for step in final_task["steps"])
                    result_payload = styled_result(result_payload, changed=changed)
                self._store.update_task(
                    task_id,
                    status=TaskStatus.COMPLETED,
                    current_step_index=None,
                    paused_at=None,
                    completed_at=now,
                    result=result_payload,
                    execution_context=context,
                )
                self._store.record_event(
                    event_type="task_completed",
                    source="aether.tasks",
                    message=f"Zadanie {task_id} zakończone i zweryfikowane ({len(final_task['steps'])} kroków)",
                    session_id=session_id,
                )
                if self._on_task_finished is not None:
                    done_snap = self._store.get_task(task_id)
                    if done_snap is not None:
                        try:
                            self._on_task_finished(done_snap)
                        except Exception:
                            pass
            else:
                skipped = _scene_result(final_task["steps"])["summary"] if is_scene else None
                self._store.update_task(
                    task_id,
                    status=TaskStatus.FAILED,
                    current_step_index=None,
                    completed_at=now,
                    execution_context=context,
                    error=skipped or "Nie wszystkie kroki zostały niezależnie zweryfikowane jako ukończone.",
                )
        except Exception as exc:
            logger.error("Unexpected error in task %s: %s", task_id, type(exc).__name__)
            self._store.update_task(
                task_id,
                status=TaskStatus.FAILED,
                completed_at=_utc_now_iso(),
                execution_context=context,
                error=f"Wystąpił nieoczekiwany błąd wykonania ({type(exc).__name__}).",
            )
            self._store.record_event(
                event_type="task_error",
                source="aether.tasks",
                message=f"Nieoczekiwany błąd zadania {task_id}: {type(exc).__name__}",
                session_id=session_id,
            )
        finally:
            self._permission_manager.revoke_scene_grants(task_id)
            with self._lock:
                self._cancel_events.pop(task_id, None)
                self._pause_events.pop(task_id, None)
                self._threads.pop(task_id, None)

    def _handle_step_failure(
        self,
        *,
        task_id: str,
        steps: list[dict[str, Any]],
        step: dict[str, Any],
        error_message: str,
        error_kind: str | None,
        verification: StepVerificationRecord | None,
        repair: RepairRecord | None,
        context: dict[str, Any],
        session_id: str | None,
    ) -> None:
        now = _utc_now_iso()
        step_index = step["step_index"]
        self._store.update_task_step(
            step["id"],
            status=StepStatus.FAILED,
            error=error_message,
            verification=verification.to_dict() if verification else None,
            repair=repair.to_dict() if repair else None,
            completed_at=now,
        )
        for remaining in steps[step_index + 1 :]:
            if remaining["status"] in {StepStatus.PENDING, StepStatus.READY}:
                self._store.update_task_step(
                    remaining["id"],
                    status=StepStatus.SKIPPED,
                    error="Pominięto — wcześniejszy krok zakończył się błędem.",
                    completed_at=now,
                )

        refreshed = self._store.get_task(task_id)
        updated_steps = refreshed["steps"] if refreshed else steps
        system_state_changed = any(
            s["status"] == StepStatus.COMPLETED and bool(s.get("mutates_state"))
            for s in updated_steps
        )
        error_report = build_task_error_report(
            step_index=step_index,
            step_title=str(step["title"]),
            tool_name=step.get("tool_name"),
            action_type=str(step["action_type"]),
            error_message=error_message,
            error_kind=error_kind,
            repair_attempts=repair.actions if repair else [],
            reverification_result=(
                repair.reverification
                if repair and repair.reverification
                else (verification.details if verification else None)
            ),
            system_state_changed=system_state_changed,
        )
        derived = derive_task_status(updated_steps)
        self._store.update_task(
            task_id,
            status=derived if derived == TaskStatus.FAILED else TaskStatus.FAILED,
            current_step_index=None,
            paused_at=None,
            completed_at=now,
            execution_context=context,
            error=error_message,
            error_report=error_report.to_dict(),
        )
        self._store.record_event(
            event_type="task_failed",
            source="aether.tasks",
            message=f"Zadanie {task_id} nie powiodło się na kroku {step_index + 1}",
            session_id=session_id,
        )
        if self._on_task_finished is not None:
            fail_snap = self._store.get_task(task_id)
            if fail_snap is not None:
                try:
                    self._on_task_finished(fail_snap)
                except Exception:
                    pass

    def get_current_task(self) -> dict[str, Any] | None:
        """Return the active/paused task if any, otherwise the most recent task."""
        return self._with_bar(self._store.get_current_task())

    @staticmethod
    def _with_bar(task: dict[str, Any] | None) -> dict[str, Any] | None:
        """Adds ``orbital_widget``: what the Orb should slide out for this task, usually nothing."""
        return task and {**task, "orbital_widget": orbital.for_task(task)}

    def list_tasks(self, *, limit: int = 30, status: str | None = None) -> list[dict[str, Any]]:
        """Return persisted tasks ordered newest first."""
        return self._store.list_tasks(limit=limit, status=status)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        """Return a task by ID."""
        return self._with_bar(self._store.get_task(task_id))

    def pause_task(self, task_id: str) -> dict[str, Any]:
        """Request a safe-point pause of a running or waiting_for_approval task."""
        with self._lock:
            task = self._store.get_task(task_id)
            if task is None:
                raise TaskNotFoundError(f"Zadanie {task_id} nie istnieje.")
            status_val = TaskStatus(task["status"])
            if status_val == TaskStatus.PAUSED:
                raise TaskConflictError("Zadanie jest już wstrzymane.")
            if status_val.is_terminal:
                raise TaskConflictError("Zadanie zostało już zakończone i nie można go wstrzymać.")
            pause_event = self._pause_events.get(task_id)
            worker = self._threads.get(task_id)
            if pause_event is not None:
                pause_event.set()

        if worker is not None:
            worker.join(timeout=3.0)

        updated = self._store.get_task(task_id)
        if updated is None:
            raise TaskNotFoundError(f"Zadanie {task_id} nie istnieje.")
        if updated["status"] not in {
            TaskStatus.PAUSED,
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }:
            # Fallback if worker was not present (e.g. pending state).
            self._store.cancel_pending_approvals_for_task(
                task_id, "Zadanie zostało wstrzymane przez użytkownika."
            )
            for s in updated["steps"]:
                if s["status"] in {StepStatus.RUNNING, StepStatus.WAITING_FOR_APPROVAL}:
                    self._store.update_task_step(s["id"], status=StepStatus.READY, started_at=None)
            steps = self._refresh_step_readiness(task_id)
            next_step = next(
                (s["step_index"] for s in steps if s["status"] in {StepStatus.READY, StepStatus.PENDING}),
                None,
            )
            derived = derive_task_status(steps, pause_requested=True)
            updated = (
                self._store.update_task(
                    task_id,
                    status=derived,
                    current_step_index=next_step,
                    paused_at=_utc_now_iso(),
                )
                or updated
            )
        return updated

    def resume_task(self, task_id: str) -> dict[str, Any]:
        """Safely resume a paused task without repeating already-completed mutating steps."""
        with self._lock:
            task = self._store.get_task(task_id)
            if task is None:
                raise TaskNotFoundError(f"Zadanie {task_id} nie istnieje.")
            if TaskStatus(task["status"]) != TaskStatus.PAUSED:
                raise TaskConflictError("Wznowić można wyłącznie zadanie w stanie wstrzymanym (paused).")

            current = self._store.get_current_task()
            if (
                current
                and current["id"] != task_id
                and current["status"]
                in {
                    TaskStatus.PENDING,
                    TaskStatus.PLANNING,
                    TaskStatus.RUNNING,
                    TaskStatus.WAITING_FOR_APPROVAL,
                }
            ):
                raise TaskConflictError(
                    "Inne zadanie jest obecnie aktywne. Zatrzymaj je przed wznowieniem tego zadania."
                )

            session_id = self._session_id_provider()
            resolved_session = session_id if session_id != "uninitialized" else None
            context = self._store.get_task_execution_context(task_id)

            # Pre-resume check on already completed mutating steps (do NOT re-run them!).
            resume_checks: list[dict[str, Any]] = []
            for s in task["steps"]:
                if s["status"] == StepStatus.COMPLETED and s.get("mutates_state"):
                    out = s.get("result") or {}
                    file_path = out.get("path") if isinstance(out, dict) else None
                    if isinstance(file_path, str) and file_path:
                        resume_checks.append(
                            {
                                "step_index": s["step_index"],
                                "path": file_path,
                                "exists": Path(file_path).exists(),
                            }
                        )
            if resume_checks:
                context["resume_checks"] = resume_checks

            steps = self._refresh_step_readiness(task_id)
            next_step = next(
                (s["step_index"] for s in steps if s["status"] in {StepStatus.READY, StepStatus.PENDING}),
                None,
            )
            derived = derive_task_status(steps, pause_requested=False)
            updated = self._store.update_task(
                task_id,
                status=derived,
                current_step_index=next_step,
                paused_at=None,
                execution_context=context,
            )
            self._store.record_event(
                event_type="task_resumed",
                source="aether.tasks",
                message=f"Wznowiono zadanie {task_id} od kroku {(next_step + 1) if next_step is not None else '-'}",
                session_id=resolved_session,
            )

            self._start_worker_locked(task_id, resolved_session)
            if updated is None:
                raise RuntimeError("Failed to load resumed task")
            return updated

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        """Request cancellation of an active, waiting, or paused task."""
        with self._lock:
            task = self._store.get_task(task_id)
            if task is None:
                raise TaskNotFoundError(f"Zadanie {task_id} nie istnieje.")
            status_val = TaskStatus(task["status"])
            if status_val.is_terminal:
                raise TaskConflictError("Zadanie zostało już zakończone i nie można go anulować.")
            cancel_event = self._cancel_events.get(task_id)
            worker = self._threads.get(task_id)
            if cancel_event is not None:
                cancel_event.set()
        self._on_cancel()

        self._store.cancel_pending_approvals_for_task(
            task_id, "Zadanie zostało zatrzymane przez użytkownika."
        )
        if worker is not None:
            worker.join(timeout=2.0)

        updated = self._store.get_task(task_id)
        if updated is None:
            raise TaskNotFoundError(f"Zadanie {task_id} nie istnieje.")
        if not TaskStatus(updated["status"]).is_terminal:
            now = _utc_now_iso()
            for step in updated["steps"]:
                if step["status"] in {
                    StepStatus.PENDING,
                    StepStatus.READY,
                    StepStatus.RUNNING,
                    StepStatus.WAITING_FOR_APPROVAL,
                }:
                    self._store.update_task_step(
                        step["id"],
                        status=StepStatus.CANCELLED,
                        completed_at=now,
                    )
            refreshed = self._store.get_task(task_id)
            derived = derive_task_status(refreshed["steps"] if refreshed else updated["steps"])
            updated = (
                self._store.update_task(
                    task_id,
                    status=derived if derived == TaskStatus.CANCELLED else TaskStatus.CANCELLED,
                    current_step_index=None,
                    paused_at=None,
                    completed_at=now,
                    error="Zadanie zostało zatrzymane przez użytkownika.",
                )
                or updated
            )
        return updated

    def cancel_all_active_tasks(
        self, reason: str = "Globalny Kill-Switch (Ctrl+Alt+F9)"
    ) -> list[str]:
        """Immediately cancel all active, waiting, or paused tasks (Global Kill-Switch)."""
        cancelled_ids: list[str] = []
        with self._lock:
            active_events = list(self._cancel_events.items())
            active_threads = list(self._threads.values())

        for _tid, ev in active_events:
            ev.set()
        self._on_cancel()

        recent = self._store.list_tasks(limit=25)
        for task in recent:
            tid = task["id"]
            try:
                status_val = TaskStatus(task["status"])
            except ValueError:
                continue
            if status_val.is_terminal:
                continue
            self._store.cancel_pending_approvals_for_task(tid, reason)
            now = _utc_now_iso()
            for step in task["steps"]:
                if step["status"] in {
                    StepStatus.PENDING,
                    StepStatus.READY,
                    StepStatus.RUNNING,
                    StepStatus.WAITING_FOR_APPROVAL,
                }:
                    self._store.update_task_step(
                        step["id"],
                        status=StepStatus.CANCELLED,
                        completed_at=now,
                    )
            self._store.update_task(
                tid,
                status=TaskStatus.CANCELLED,
                current_step_index=None,
                paused_at=None,
                completed_at=now,
                error=reason,
            )
            cancelled_ids.append(tid)

        for worker in active_threads:
            if worker.is_alive() and worker is not threading.current_thread():
                worker.join(timeout=1.0)
        return cancelled_ids

    def pause_active_tasks(
        self, reason: str = "Wstrzymano gestem dłoni (Hand Steering)"
    ) -> list[str]:
        """Safely pause any currently running/pending tasks (used by Hand Steering)."""
        paused_ids: list[str] = []
        current = self._store.get_current_task()
        if current and current["status"] in {
            TaskStatus.PENDING,
            TaskStatus.PLANNING,
            TaskStatus.RUNNING,
        }:
            try:
                self.pause_task(current["id"])
                paused_ids.append(current["id"])
            except (TaskConflictError, TaskNotFoundError):
                pass
        if paused_ids:
            sid = self._session_id_provider()
            self._store.record_event(
                event_type="task_paused_gesture",
                source="aether.tasks",
                message=f"{reason} (zadania: {', '.join(paused_ids)})",
                session_id=sid if sid != "uninitialized" else None,
            )
        return paused_ids

    def derive_orb_state(self) -> str:
        """Map active task state to the Orb visual state."""
        current = self._store.get_current_task()
        if not current:
            return "idle"
        status_val = current["status"]
        if status_val in {TaskStatus.PENDING, TaskStatus.PLANNING}:
            return "planning"
        if status_val == TaskStatus.RUNNING:
            return "executing"
        if status_val == TaskStatus.WAITING_FOR_APPROVAL:
            return "awaiting_approval"
        if status_val == TaskStatus.PAUSED:
            return "paused"
        return "idle"

    def shutdown(self, timeout: float = 2.0) -> None:
        """Signal any running task workers to stop cleanly during backend shutdown."""
        with self._lock:
            events = list(self._cancel_events.values())
            threads = list(self._threads.values())
        for ev in events:
            ev.set()
        for t in threads:
            t.join(timeout=timeout)
