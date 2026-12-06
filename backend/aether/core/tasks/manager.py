"""Task lifecycle coordinator integrating ToolRegistry and PermissionManager R0-R4."""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from aether.core.permissions.manager import (
    ApprovalReplayError,
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.core.tasks.executor import execute_task_step
from aether.core.tasks.models import StepExecutionResult, StepStatus, TaskStatus
from aether.core.tasks.planner import RuleBasedTaskPlanner, TaskPlanner
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolError, ToolExecutionContext
from aether.tools.registry import ToolRegistry

logger = logging.getLogger("aether.tasks")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskConflictError(Exception):
    """Raised when an operation conflicts with current task state."""


class TaskNotFoundError(Exception):
    """Raised when a task id does not exist."""


class TaskManager:
    """Manages planning, permission checks, execution, cancellation, and persistence of tasks."""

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
        self._lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}

    def supports_command(self, command: str) -> bool:
        """Return True if the deterministic planner has an executable plan for the command."""
        cleaned = command.strip()
        return bool(cleaned) and self._planner.plan(cleaned).supported

    def submit_command(self, command: str) -> dict[str, Any]:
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
            }:
                raise TaskConflictError(
                    "Inne zadanie jest obecnie wykonywane lub oczekuje na zgodę. Zatrzymaj je lub rozstrzygnij."
                )

            task_id = str(uuid.uuid4())
            session_id = self._session_id_provider()
            resolved_session = session_id if session_id != "uninitialized" else None

            self._store.create_task(
                task_id=task_id,
                session_id=resolved_session,
                command=cleaned,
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

            plan = self._planner.plan(cleaned)
            if not plan.supported:
                now = _utc_now_iso()
                failed_task = self._store.update_task(
                    task_id,
                    title=plan.title,
                    task_type=plan.task_type,
                    status=TaskStatus.FAILED,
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
                    "status": StepStatus.PENDING,
                }
                for idx, planned in enumerate(plan.steps)
            ]
            self._store.add_task_steps(task_id, step_rows)
            now = _utc_now_iso()
            task = self._store.update_task(
                task_id,
                title=plan.title,
                task_type=plan.task_type,
                status=TaskStatus.RUNNING,
                current_step_index=0 if step_rows else None,
                started_at=now,
            )

            cancel_event = threading.Event()
            self._cancel_events[task_id] = cancel_event
            worker = threading.Thread(
                target=self._run_task,
                args=(task_id, resolved_session, cancel_event),
                name=f"aether-task-{task_id[:8]}",
                daemon=True,
            )
            self._threads[task_id] = worker
            worker.start()

            if task is None:
                raise RuntimeError("Failed to load started task")
            return task

    def _execute_tool_step(
        self,
        *,
        task_id: str,
        step: dict[str, Any],
        steps: list[dict[str, Any]],
        session_id: str | None,
        cancel_event: threading.Event,
        context: dict[str, Any],
    ) -> tuple[StepExecutionResult | None, bool]:
        """Run a step through PermissionManager and ToolRegistry. Returns (result, cancelled)."""
        tool_name = str(step["tool_name"])
        raw_args = step.get("tool_args") if isinstance(step.get("tool_args"), dict) else {}
        step_id = step["id"]
        step_index = step["step_index"]

        try:
            auth = self._permission_manager.evaluate_and_authorize(
                tool_name=tool_name,
                raw_args=raw_args,
                ctx=self._tool_context,
                task_id=task_id,
                step_id=step_id,
            )
        except (PermissionDeniedError, ToolError) as exc:
            return StepExecutionResult(success=False, error=str(exc)), False

        token = auth.auth_token
        if auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL:
            assert auth.approval_request is not None
            approval_id = auth.approval_request["id"]
            waiter = self._permission_manager.register_approval_waiter(approval_id)
            try:
                self._store.update_task_step(step_id, status=StepStatus.WAITING_FOR_APPROVAL)
                self._store.update_task(
                    task_id,
                    status=TaskStatus.WAITING_FOR_APPROVAL,
                    current_step_index=step_index,
                )

                while not waiter.is_set():
                    if cancel_event.is_set():
                        self._store.cancel_pending_approvals_for_task(
                            task_id, "Zadanie zostało zatrzymane przez użytkownika."
                        )
                        self._finalize_cancelled(task_id, steps, step_index, session_id)
                        return None, True
                    waiter.wait(timeout=0.05)

                decision_record = self._store.get_approval_request(approval_id)
                if decision_record is None or decision_record["status"] != "approved":
                    reason = (
                        decision_record.get("decision_reason")
                        if decision_record and decision_record.get("decision_reason")
                        else f"Operacja '{auth.spec.title}' została odrzucona przez użytkownika."
                    )
                    return StepExecutionResult(success=False, error=reason), False

                try:
                    token = self._permission_manager.consume_approval_and_issue_token(
                        approval_id,
                        task_id=task_id,
                        step_id=step_id,
                        spec=auth.spec,
                        parsed_args=auth.parsed_args,
                    )
                except (ApprovalReplayError, PermissionDeniedError) as exc:
                    return StepExecutionResult(success=False, error=str(exc)), False

                self._store.update_task(task_id, status=TaskStatus.RUNNING)
                self._store.update_task_step(step_id, status=StepStatus.RUNNING)
            finally:
                self._permission_manager.unregister_approval_waiter(approval_id)

        assert token is not None
        try:
            output = self._tool_registry.execute(
                auth.spec,
                auth.parsed_args,
                self._tool_context,
                auth_token=token,
                verify_token=self._permission_manager.verify_and_burn_token,
            )
        except (PermissionDeniedError, ToolError) as exc:
            return StepExecutionResult(success=False, error=str(exc)), False

        # Feed downstream context for multi-step diagnostics or single-step tool summaries.
        if tool_name == "system.health_check":
            context["backend_health"] = output
        elif tool_name == "system.collect_diagnostics":
            context["diagnostics"] = output
            tools = output.get("tools", [])
            output = {
                "collected_at": output.get("collected_at"),
                "available_tools": [t["name"] for t in tools if t.get("available")],
                "missing_tools": [t["name"] for t in tools if not t.get("available")],
                "readiness": output.get("readiness", {}),
            }
        elif "summary" in output:
            context["final_report"] = output

        return StepExecutionResult(success=True, output=output), False

    def _run_task(
        self,
        task_id: str,
        session_id: str | None,
        cancel_event: threading.Event,
    ) -> None:
        context: dict[str, Any] = {}
        try:
            task = self._store.get_task(task_id)
            if task is None:
                return

            steps = task["steps"]
            for step in steps:
                if cancel_event.is_set():
                    self._finalize_cancelled(task_id, steps, step["step_index"], session_id)
                    return

                step_index = step["step_index"]
                step_id = step["id"]
                self._store.update_task(task_id, current_step_index=step_index)
                self._store.update_task_step(
                    step_id,
                    status=StepStatus.RUNNING,
                    started_at=_utc_now_iso(),
                )

                if self._step_delay_seconds > 0:
                    if cancel_event.wait(self._step_delay_seconds):
                        self._finalize_cancelled(task_id, steps, step_index, session_id)
                        return

                if step.get("tool_name"):
                    outcome, was_cancelled = self._execute_tool_step(
                        task_id=task_id,
                        step=step,
                        steps=steps,
                        session_id=session_id,
                        cancel_event=cancel_event,
                        context=context,
                    )
                    if was_cancelled or outcome is None:
                        return
                else:
                    outcome = execute_task_step(
                        step["action_type"],
                        store=self._store,
                        host=self._host,
                        port=self._port,
                        context=context,
                    )

                if cancel_event.is_set():
                    self._finalize_cancelled(task_id, steps, step_index, session_id)
                    return

                if not outcome.success:
                    now = _utc_now_iso()
                    self._store.update_task_step(
                        step_id,
                        status=StepStatus.FAILED,
                        error=outcome.error or "Krok zakończył się błędem.",
                        completed_at=now,
                    )
                    for remaining in steps[step_index + 1 :]:
                        self._store.update_task_step(
                            remaining["id"],
                            status=StepStatus.SKIPPED,
                            completed_at=now,
                        )
                    self._store.update_task(
                        task_id,
                        status=TaskStatus.FAILED,
                        current_step_index=None,
                        completed_at=now,
                        error=outcome.error or "Zadanie nie powiodło się.",
                    )
                    self._store.record_event(
                        event_type="task_failed",
                        source="aether.tasks",
                        message=f"Zadanie {task_id} nie powiodło się na kroku {step_index + 1}",
                        session_id=session_id,
                    )
                    return

                self._store.update_task_step(
                    step_id,
                    status=StepStatus.COMPLETED,
                    result=outcome.output,
                    completed_at=_utc_now_iso(),
                )

            final_task = self._store.get_task(task_id)
            all_verified = bool(
                final_task
                and final_task["steps"]
                and all(s["status"] == StepStatus.COMPLETED for s in final_task["steps"])
            )
            now = _utc_now_iso()
            if all_verified:
                result_payload = context.get("final_report") or {"summary": "Zadanie ukończone."}
                self._store.update_task(
                    task_id,
                    status=TaskStatus.COMPLETED,
                    current_step_index=None,
                    completed_at=now,
                    result=result_payload,
                )
                self._store.record_event(
                    event_type="task_completed",
                    source="aether.tasks",
                    message=f"Zadanie {task_id} zakończone i zweryfikowane",
                    session_id=session_id,
                )
            else:
                self._store.update_task(
                    task_id,
                    status=TaskStatus.FAILED,
                    current_step_index=None,
                    completed_at=now,
                    error="Nie wszystkie kroki zostały zweryfikowane jako ukończone.",
                )
        except Exception as exc:
            logger.error("Unexpected error in task %s: %s", task_id, type(exc).__name__)
            self._store.update_task(
                task_id,
                status=TaskStatus.FAILED,
                completed_at=_utc_now_iso(),
                error=f"Wystąpił nieoczekiwany błąd wykonania ({type(exc).__name__}).",
            )
            self._store.record_event(
                event_type="task_error",
                source="aether.tasks",
                message=f"Nieoczekiwany błąd zadania {task_id}: {type(exc).__name__}",
                session_id=session_id,
            )
        finally:
            with self._lock:
                self._cancel_events.pop(task_id, None)
                self._threads.pop(task_id, None)

    def _finalize_cancelled(
        self,
        task_id: str,
        steps: list[dict[str, Any]],
        from_index: int,
        session_id: str | None,
    ) -> None:
        now = _utc_now_iso()
        for step in steps[from_index:]:
            if step["status"] not in {StepStatus.COMPLETED, StepStatus.FAILED}:
                self._store.update_task_step(
                    step["id"],
                    status=StepStatus.CANCELLED,
                    completed_at=now,
                )
        self._store.update_task(
            task_id,
            status=TaskStatus.CANCELLED,
            current_step_index=None,
            completed_at=now,
            error="Zadanie zostało zatrzymane przez użytkownika.",
        )
        self._store.record_event(
            event_type="task_cancelled",
            source="aether.tasks",
            message=f"Zadanie {task_id} anulowane przez użytkownika",
            session_id=session_id,
        )

    def get_current_task(self) -> dict[str, Any] | None:
        """Return the currently running or most recent task."""
        return self._store.get_current_task()

    def list_tasks(self, *, limit: int = 30, status: str | None = None) -> list[dict[str, Any]]:
        """Return persisted tasks ordered newest first."""
        return self._store.list_tasks(limit=limit, status=status)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        """Return a task by ID."""
        return self._store.get_task(task_id)

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        """Request cancellation of an active or waiting task."""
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
            updated = (
                self._store.update_task(
                    task_id,
                    status=TaskStatus.CANCELLED,
                    current_step_index=None,
                    completed_at=now,
                    error="Zadanie zostało zatrzymane przez użytkownika.",
                )
                or updated
            )
        return updated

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
