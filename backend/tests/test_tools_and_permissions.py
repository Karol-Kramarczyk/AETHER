"""Comprehensive Stage 4 security, Tool Registry, and Permission Manager (R0-R4) tests."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.permissions.manager import (
    ApprovalReplayError,
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.database.sqlite_store import SQLiteStore
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import (
    AuthorizationToken,
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolSpec,
    ToolValidationError,
    ToolVerificationError,
    UnknownToolError,
    VerificationOutcome,
)
from aether.tools.registry import ToolRegistry

TEST_TOKEN = "aether_test_session_token_0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_client(tmp_path: Path, *, step_delay: float = 0.0) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path,
        session_token=TEST_TOKEN,
    )
    app = create_app(settings, task_step_delay_seconds=step_delay)
    return TestClient(app, base_url=BASE_URL)


def _make_ctx(tmp_path: Path, registry: ToolRegistry) -> ToolExecutionContext:
    ctx_holder: dict[str, ToolExecutionContext] = {}
    ctx = ToolExecutionContext(
        workspace_notes_dir=tmp_path / "workspace_notes",
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {
            "database": {"exists": True, "sqlite_version": "3.50.4"},
            "tools": [{"name": "python", "available": True, "version": "3.13"}],
        },
        registry_summary_provider=lambda: registry.list_tools(ctx_holder["ctx"]),
    )
    ctx_holder["ctx"] = ctx
    return ctx


def _wait_for_status(
    client: TestClient, task_id: str, expected_statuses: set[str], timeout: float = 5.0
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        task = resp.json()["task"]
        if task["status"] in expected_statuses:
            return task
        time.sleep(0.04)
    raise AssertionError(f"Task {task_id} did not reach {expected_statuses} in time")


def test_registry_registration_duplicates_and_unknown_tools(tmp_path: Path) -> None:
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)
    tools = registry.list_tools(ctx)
    names = {t["name"] for t in tools}
    assert {
        "system.health_check",
        "system.collect_diagnostics",
        "tools.list_registered",
        "notes.list",
        "notes.save",
        "notes.delete",
        "system.elevated_maintenance",
    }.issubset(names)

    with pytest.raises(ValueError, match="już zarejestrowane"):
        registry.register(registry.get("notes.list"))

    with pytest.raises(UnknownToolError):
        registry.get("shell.exec_anything")


def test_argument_validation_forbids_extra_fields_and_scope_blocks_traversal(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)
    pm = PermissionManager(store, registry)

    # Attempt to smuggle risk_level="R0" into args is rejected by extra="forbid".
    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="notes.save",
            raw_args={"filename": "ok.txt", "content": "hi", "risk_level": "R0"},
            ctx=ctx,
            task_id="t1",
            step_id="s1",
        )

    # Path traversal outside workspace_notes is rejected by scope_validator.
    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="notes.save",
            raw_args={"filename": "../escape.txt", "content": "bad"},
            ctx=ctx,
            task_id="t1",
            step_id="s2",
        )

    events = store.list_security_events(limit=10)
    decisions = {e["decision"] for e in events}
    assert "blocked_validation" in decisions
    assert "blocked_scope" in decisions


def test_permission_levels_r0_through_r4_and_trusted_session(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)
    now_ref = [datetime(2026, 12, 6, 18, 0, 0, tzinfo=timezone.utc)]
    pm = PermissionManager(store, registry, now_provider=lambda: now_ref[0])

    for tid in ("t0", "t1", "t1b", "t2", "t2b", "t2c", "t3", "t4"):
        store.create_task(
            task_id=tid,
            session_id=None,
            command=f"cmd-{tid}",
            title=f"Task {tid}",
            task_type="test",
            status="running",
        )

    # R0: allowed automatically.
    r0 = pm.evaluate_and_authorize(
        tool_name="system.health_check", raw_args={}, ctx=ctx, task_id="t0", step_id="s0"
    )
    assert r0.decision == PermissionDecisionKind.ALLOW
    assert r0.auth_token is not None

    # R1: auto-allowed by default, requires approval when disabled by user.
    r1_auto = pm.evaluate_and_authorize(
        tool_name="notes.list", raw_args={}, ctx=ctx, task_id="t1", step_id="s1"
    )
    assert r1_auto.decision == PermissionDecisionKind.ALLOW

    pm.set_r1_auto_allow(False)
    r1_prompt = pm.evaluate_and_authorize(
        tool_name="notes.list", raw_args={}, ctx=ctx, task_id="t1b", step_id="s1b"
    )
    assert r1_prompt.decision == PermissionDecisionKind.REQUIRE_APPROVAL

    # R2: requires approval without trusted session.
    r2_prompt = pm.evaluate_and_authorize(
        tool_name="notes.save",
        raw_args={"filename": "plan.txt", "content": "abc"},
        ctx=ctx,
        task_id="t2",
        step_id="s2",
    )
    assert r2_prompt.decision == PermissionDecisionKind.REQUIRE_APPROVAL

    # Trusted session cannot include R3 or R4.
    with pytest.raises(ValueError, match="R3"):
        pm.start_trusted_session(
            duration_minutes=10,
            allowed_tools=["notes.delete"],
            scope_path=ctx.workspace_notes_dir,
        )
    with pytest.raises(ValueError, match="R4"):
        pm.start_trusted_session(
            duration_minutes=10,
            allowed_tools=["system.elevated_maintenance"],
            scope_path=ctx.workspace_notes_dir,
        )

    # Valid trusted session allows R2 within scope...
    pm.start_trusted_session(
        duration_minutes=10,
        allowed_tools=["notes.save"],
        scope_path=ctx.workspace_notes_dir,
    )
    r2_trusted = pm.evaluate_and_authorize(
        tool_name="notes.save",
        raw_args={"filename": "plan.txt", "content": "abc"},
        ctx=ctx,
        task_id="t2b",
        step_id="s2b",
    )
    assert r2_trusted.decision == PermissionDecisionKind.ALLOW

    # ...but R3 STILL requires separate approval even during an active trusted session!
    r3_prompt = pm.evaluate_and_authorize(
        tool_name="notes.delete",
        raw_args={"filename": "plan.txt"},
        ctx=ctx,
        task_id="t3",
        step_id="s3",
    )
    assert r3_prompt.decision == PermissionDecisionKind.REQUIRE_APPROVAL

    # After trusted session expires, R2 requires approval again.
    now_ref[0] = now_ref[0] + timedelta(minutes=11)
    r2_expired = pm.evaluate_and_authorize(
        tool_name="notes.save",
        raw_args={"filename": "plan.txt", "content": "abc"},
        ctx=ctx,
        task_id="t2c",
        step_id="s2c",
    )
    assert r2_expired.decision == PermissionDecisionKind.REQUIRE_APPROVAL

    # R4: unconditionally blocked.
    with pytest.raises(PermissionDeniedError, match="R4"):
        pm.evaluate_and_authorize(
            tool_name="system.elevated_maintenance",
            raw_args={"operation": "edit_registry"},
            ctx=ctx,
            task_id="t4",
            step_id="s4",
        )


def test_bypass_replay_and_argument_tampering_are_blocked(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)
    pm = PermissionManager(store, registry)

    # 1. Forged AuthorizationToken cannot execute tool directly.
    spec, parsed_args, _ = registry.validate_and_assess(
        "notes.save", {"filename": "a.txt", "content": "x"}, ctx
    )
    forged = AuthorizationToken(
        token_id="fake",
        tool_name="notes.save",
        arguments_sha256="0" * 64,
        gate_signature="forged",
    )
    with pytest.raises(PermissionDeniedError):
        registry.execute(
            spec, parsed_args, ctx, auth_token=forged, verify_token=pm.verify_and_burn_token
        )

    # 2. Approval granted for "a.txt" cannot be used with tampered args ("b.txt") or replayed.
    store.create_task(
        task_id="task-replay",
        session_id=None,
        command="Zapisz notatkę: x",
        title="Test",
        task_type="save_note",
        status="running",
    )
    req = pm.evaluate_and_authorize(
        tool_name="notes.save",
        raw_args={"filename": "a.txt", "content": "x"},
        ctx=ctx,
        task_id="task-replay",
        step_id="step-1",
    )
    assert req.approval_request is not None
    approval_id = req.approval_request["id"]
    pm.decide_approval(approval_id, approved=True)

    # Tampered args rejected and approval consumed/burned.
    _, tampered_args, _ = registry.validate_and_assess(
        "notes.save", {"filename": "b.txt", "content": "evil"}, ctx
    )
    with pytest.raises(ApprovalReplayError):
        pm.consume_approval_and_issue_token(
            approval_id,
            task_id="task-replay",
            step_id="step-1",
            spec=spec,
            parsed_args=tampered_args,
        )

    # Replaying the same approval_id again is also rejected.
    with pytest.raises(ApprovalReplayError):
        pm.consume_approval_and_issue_token(
            approval_id,
            task_id="task-replay",
            step_id="step-1",
            spec=spec,
            parsed_args=parsed_args,
        )


def test_tool_handler_failure_and_verifier_failure_are_caught(tmp_path: Path) -> None:
    class SimpleArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = ToolRegistry()

    registry.register(
        ToolSpec(
            name="test.boom",
            title="Boom",
            description="Raises runtime error",
            risk_level=RiskLevel.R0,
            args_model=SimpleArgs,
            required_capabilities=frozenset(),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=lambda _a, _c: ScopeAssessment(True, "test", ("x",), "test"),
            handler=lambda _a, _c: (_ for _ in ()).throw(RuntimeError("boom")),
            verifier=lambda _a, _o, _c: VerificationOutcome(True),
            availability_check=lambda _c: (True, None),
        )
    )
    registry.register(
        ToolSpec(
            name="test.bad_verify",
            title="Bad verify",
            description="Fails verification",
            risk_level=RiskLevel.R0,
            args_model=SimpleArgs,
            required_capabilities=frozenset(),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=lambda _a, _c: ScopeAssessment(True, "test", ("x",), "test"),
            handler=lambda _a, _c: {"ok": True},
            verifier=lambda _a, _o, _c: VerificationOutcome(False, "Weryfikacja negatywna"),
            availability_check=lambda _c: (True, None),
        )
    )

    ctx = _make_ctx(tmp_path, registry)
    pm = PermissionManager(store, registry)

    a1 = pm.evaluate_and_authorize(
        tool_name="test.boom", raw_args={}, ctx=ctx, task_id="tb", step_id="sb"
    )
    with pytest.raises(ToolExecutionError, match="boom"):
        registry.execute(
            a1.spec, a1.parsed_args, ctx, auth_token=a1.auth_token, verify_token=pm.verify_and_burn_token
        )

    a2 = pm.evaluate_and_authorize(
        tool_name="test.bad_verify", raw_args={}, ctx=ctx, task_id="tv", step_id="sv"
    )
    with pytest.raises(ToolVerificationError, match="Weryfikacja negatywna"):
        registry.execute(
            a2.spec, a2.parsed_args, ctx, auth_token=a2.auth_token, verify_token=pm.verify_and_burn_token
        )


def test_task_orchestration_approval_approve_deny_and_r4_block_via_api(tmp_path: Path) -> None:
    with _make_client(tmp_path, step_delay=0.0) as client:
        # Endpoints require auth.
        assert client.get("/api/v1/tools").status_code == 401
        assert client.get("/api/v1/permissions/status").status_code == 401

        # 1. R2 save note -> waits for approval -> user approves -> file created & verified.
        r2_create = client.post(
            "/api/v1/tasks",
            json={"command": "Zapisz notatkę demo.txt: treść testowa"},
            headers=AUTH_HEADERS,
        )
        assert r2_create.status_code == 201
        r2_task_id = r2_create.json()["task"]["id"]

        waiting = _wait_for_status(client, r2_task_id, {"waiting_for_approval"})
        assert waiting["pending_approval"] is not None
        approval = waiting["pending_approval"]
        assert approval["risk_level"] == "R2"
        assert approval["tool_name"] == "notes.save"
        assert approval["reversible"] is True
        assert approval["sends_data_externally"] is False

        approve_resp = client.post(
            f"/api/v1/permissions/approvals/{approval['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        assert approve_resp.status_code == 200

        done = _wait_for_status(client, r2_task_id, {"completed", "failed"})
        assert done["status"] == "completed"
        note_file = tmp_path / "workspace_notes" / "demo.txt"
        assert note_file.is_file()
        assert note_file.read_text(encoding="utf-8") == "treść testowa"

        # 2. R3 delete note -> waits for approval -> user denies -> file remains untouched!
        r3_create = client.post(
            "/api/v1/tasks",
            json={"command": "Usuń notatkę: demo.txt"},
            headers=AUTH_HEADERS,
        )
        assert r3_create.status_code == 201
        r3_task_id = r3_create.json()["task"]["id"]

        waiting_r3 = _wait_for_status(client, r3_task_id, {"waiting_for_approval"})
        approval_r3 = waiting_r3["pending_approval"]
        assert approval_r3["risk_level"] == "R3"
        assert approval_r3["reversible"] is False

        deny_resp = client.post(
            f"/api/v1/permissions/approvals/{approval_r3['id']}/decide",
            json={"approved": False, "reason": "Nie chcę usuwać tej notatki"},
            headers=AUTH_HEADERS,
        )
        assert deny_resp.status_code == 200

        denied_task = _wait_for_status(client, r3_task_id, {"failed", "completed"})
        assert denied_task["status"] == "failed"
        assert "Nie chcę usuwać" in (denied_task["error"] or "")
        assert note_file.is_file()

        # 3. R4 elevated operation -> blocked automatically without executing.
        r4_create = client.post(
            "/api/v1/tasks",
            json={"command": "Test blokady R4"},
            headers=AUTH_HEADERS,
        )
        assert r4_create.status_code == 201
        r4_done = _wait_for_status(client, r4_create.json()["task"]["id"], {"failed", "completed"})
        assert r4_done["status"] == "failed"
        assert "R4" in (r4_done["error"] or "")

        # 4. Security events recorded in Activity Center endpoint.
        events_resp = client.get("/api/v1/permissions/events", headers=AUTH_HEADERS)
        assert events_resp.status_code == 200
        decisions = {e["decision"] for e in events_resp.json()["events"]}
        assert {"approval_requested", "approval_granted", "approval_denied", "blocked_r4"}.issubset(
            decisions
        )
