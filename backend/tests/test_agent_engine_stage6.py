"""Stage 6 tests: multi-step planning, deterministic status derivation, pause/resume, and §18 self-repair."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.tasks.models import StepStatus, TaskStatus, derive_task_status
from aether.core.tasks.planner import RuleBasedTaskPlanner
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import RiskLevel, ScopeAssessment, ToolSpec, VerificationOutcome

TEST_TOKEN = "aether_stage6_test_token_0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _init_temp_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "README.md").write_text("# Temp AETHER Project\nEtap 6 test.\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@aether.local"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "AETHER Test"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "README.md"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "initial commit"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )


def _make_client(
    tmp_path: Path,
    *,
    project_root: Path | None = None,
    step_delay: float = 0.0,
    tool_registry=None,
) -> TestClient:
    proj = project_root or (tmp_path / "project")
    proj.mkdir(parents=True, exist_ok=True)
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=proj,
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=step_delay,
        tool_registry=tool_registry,
    )
    return TestClient(app, base_url=BASE_URL)


def _wait_for_status(
    client: TestClient, task_id: str, target_statuses: set[str], timeout: float = 8.0
) -> dict:
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        last = resp.json()["task"]
        if last["status"] in target_statuses:
            return last
        time.sleep(0.03)
    raise AssertionError(
        f"Task {task_id} did not reach {target_statuses}; last status={last.get('status')}, err={last.get('error')}"
    )


def test_multistep_planner_dependencies_and_chained_commands() -> None:
    planner = RuleBasedTaskPlanner()

    report_plan = planner.plan("Przygotuj raport projektu: audyt.md")
    assert report_plan.supported is True
    assert report_plan.task_type == "project_audit_report"
    assert len(report_plan.steps) == 4
    assert report_plan.steps[0].depends_on == ()
    assert report_plan.steps[1].depends_on == (0,)
    assert report_plan.steps[3].depends_on == (0, 1, 2)
    assert report_plan.steps[3].mutates_state is True
    assert all(s.intent and s.success_condition for s in report_plan.steps)

    find_read = planner.plan("Znajdź i odczytaj plik: README")
    assert find_read.supported is True
    assert len(find_read.steps) == 2
    assert find_read.steps[0].condition_type == "non_empty_search_matches"
    assert find_read.steps[1].depends_on == (0,)

    git_plan = planner.plan("Pełny przegląd Git")
    assert git_plan.supported is True
    assert len(git_plan.steps) == 3

    chained = planner.plan(
        "Zapisz plik a.txt: jeden -> Dopisz do pliku a.txt: dwa -> Odczytaj plik: a.txt"
    )
    assert chained.supported is True
    assert chained.task_type == "chained_workflow"
    assert len(chained.steps) == 3
    assert chained.steps[0].depends_on == ()
    assert chained.steps[1].depends_on == (0,)
    assert chained.steps[2].depends_on == (1,)

    # Semicolon inside file content must NOT accidentally split into invalid chain.
    single_write = planner.plan("Zapisz plik notes.txt: punkt pierwszy; punkt drugi")
    assert single_write.supported is True
    assert len(single_write.steps) == 1


def test_deterministic_task_status_derivation_rejects_unverified_completion() -> None:
    verified = {"verified": True, "condition": "ok", "details": "ok", "verified_at": "2026-12-06T00:00:00Z"}
    unverified = {"verified": False, "condition": "ok", "details": "fail", "verified_at": "2026-12-06T00:00:00Z"}

    # All 8 step statuses map deterministically.
    assert derive_task_status([{"status": StepStatus.PENDING}]) == TaskStatus.PENDING
    assert derive_task_status([{"status": StepStatus.READY}]) == TaskStatus.RUNNING
    assert derive_task_status([{"status": StepStatus.READY}], pause_requested=True) == TaskStatus.PAUSED
    assert derive_task_status([{"status": StepStatus.RUNNING}]) == TaskStatus.RUNNING
    assert (
        derive_task_status(
            [{"status": StepStatus.COMPLETED, "verification": verified}, {"status": StepStatus.WAITING_FOR_APPROVAL}]
        )
        == TaskStatus.WAITING_FOR_APPROVAL
    )
    assert (
        derive_task_status(
            [{"status": StepStatus.FAILED}, {"status": StepStatus.SKIPPED}]
        )
        == TaskStatus.FAILED
    )
    assert (
        derive_task_status(
            [{"status": StepStatus.COMPLETED, "verification": verified}, {"status": StepStatus.CANCELLED}]
        )
        == TaskStatus.CANCELLED
    )

    # Critical invariant: COMPLETED requires EVERY step to be independently verified.
    assert (
        derive_task_status([{"status": StepStatus.COMPLETED, "verification": verified}])
        == TaskStatus.COMPLETED
    )
    assert (
        derive_task_status([{"status": StepStatus.COMPLETED, "verification": unverified}])
        == TaskStatus.FAILED
    )
    assert derive_task_status([{"status": StepStatus.COMPLETED}]) == TaskStatus.FAILED
    assert derive_task_status([]) == TaskStatus.FAILED


def test_multistep_project_report_execution_with_approvals_and_verification(tmp_path: Path) -> None:
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)

    with _make_client(tmp_path, project_root=repo, step_delay=0.0) as client:
        resp = client.post(
            "/api/v1/tasks",
            json={"command": "Przygotuj raport projektu: raport_etap6.md"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        task_id = resp.json()["task"]["id"]

        # Step 0 (R0 sysinfo) runs automatically; Step 1 (R2 git_status) requests approval.
        w1 = _wait_for_status(client, task_id, {"waiting_for_approval", "failed"})
        assert w1["status"] == "waiting_for_approval"
        assert w1["pending_approval"]["tool_name"] == "terminal.run_allowed"
        assert w1["steps"][0]["status"] == "completed"
        assert w1["steps"][0]["verification"]["verified"] is True

        dec1 = client.post(
            f"/api/v1/permissions/approvals/{w1['pending_approval']['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        assert dec1.status_code == 200

        # Step 2 (R0 files.search) runs automatically; Step 3 (R2 files.write) requests approval.
        w1_id = w1["pending_approval"]["id"]
        deadline = time.monotonic() + 8.0
        w2: dict = {}
        while time.monotonic() < deadline:
            w2 = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS).json()["task"]
            if w2["status"] in {"failed", "completed"}:
                break
            if (
                w2["status"] == "waiting_for_approval"
                and w2["pending_approval"] is not None
                and w2["pending_approval"]["id"] != w1_id
            ):
                break
            time.sleep(0.03)
        assert w2["status"] == "waiting_for_approval"
        assert w2["pending_approval"] is not None
        assert w2["pending_approval"]["tool_name"] == "files.write"
        assert w2["steps"][2]["status"] == "completed"

        dec2 = client.post(
            f"/api/v1/permissions/approvals/{w2['pending_approval']['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        assert dec2.status_code == 200

        done = _wait_for_status(client, task_id, {"completed", "failed"})
        assert done["status"] == "completed"
        assert done["progress"] == {"completed_steps": 4, "total_steps": 4}
        assert all(s["status"] == "completed" and s["verification"]["verified"] is True for s in done["steps"])

        report_file = tmp_path / "workspace" / "raport_etap6.md"
        assert report_file.is_file()
        content = report_file.read_text(encoding="utf-8")
        assert "# Raport stanu projektu i systemu AETHER" in content
        assert "README.md" in content


def test_pause_and_safe_resume_never_duplicates_completed_mutating_steps(tmp_path: Path) -> None:
    repo = tmp_path / "project"
    repo.mkdir(parents=True, exist_ok=True)

    with _make_client(tmp_path, project_root=repo, step_delay=0.25) as client:
        # Activate Trusted Session for files.write so Step 0 runs immediately.
        ts = client.post(
            "/api/v1/permissions/trusted-session",
            json={"duration_minutes": 10, "allowed_tools": ["files.write"]},
            headers=AUTH_HEADERS,
        )
        assert ts.status_code == 201

        create = client.post(
            "/api/v1/tasks",
            json={
                "command": (
                    "Dopisz do pliku log.txt: wpis-1 "
                    "-> Pokaż informacje o systemie "
                    "-> Odczytaj plik: log.txt"
                )
            },
            headers=AUTH_HEADERS,
        )
        assert create.status_code == 201
        task_id = create.json()["task"]["id"]

        # Wait until Step 0 (mutating append) is completed, while Step 1 is still in pre-step delay.
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            snap = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS).json()["task"]
            if snap["steps"][0]["status"] == "completed":
                break
            time.sleep(0.02)

        pause_resp = client.post(f"/api/v1/tasks/{task_id}/pause", headers=AUTH_HEADERS)
        assert pause_resp.status_code == 200
        paused = pause_resp.json()["task"]
        assert paused["status"] == "paused"
        assert paused["paused_at"] is not None
        assert paused["steps"][0]["status"] == "completed"
        assert paused["steps"][1]["status"] in {"ready", "pending"}

        log_file = tmp_path / "workspace" / "log.txt"
        assert log_file.read_text(encoding="utf-8") == "wpis-1"

        # Submitting a second task while paused must be rejected with 409 Conflict.
        conflict = client.post(
            "/api/v1/tasks",
            json={"command": "Pokaż informacje o systemie"},
            headers=AUTH_HEADERS,
        )
        assert conflict.status_code == 409

        # Resume task: Step 0 MUST NOT run again (no duplicate append!).
        resume_resp = client.post(f"/api/v1/tasks/{task_id}/resume", headers=AUTH_HEADERS)
        assert resume_resp.status_code == 200
        done = _wait_for_status(client, task_id, {"completed", "failed"})
        assert done["status"] == "completed"
        assert done["progress"] == {"completed_steps": 3, "total_steps": 3}
        assert log_file.read_text(encoding="utf-8") == "wpis-1"
        assert done["steps"][2]["result"]["content"] == "wpis-1"

        # Also test pausing during waiting_for_approval and then cancelling from paused state.
        client.delete("/api/v1/permissions/trusted-session", headers=AUTH_HEADERS)
        c2 = client.post(
            "/api/v1/tasks",
            json={"command": "Zapisz plik anulowane.txt: test"},
            headers=AUTH_HEADERS,
        )
        assert c2.status_code == 201
        t2_id = c2.json()["task"]["id"]
        _wait_for_status(client, t2_id, {"waiting_for_approval"})

        p2 = client.post(f"/api/v1/tasks/{t2_id}/pause", headers=AUTH_HEADERS)
        assert p2.status_code == 200
        assert p2.json()["task"]["status"] == "paused"
        assert p2.json()["task"]["pending_approval"] is None
        assert p2.json()["task"]["steps"][0]["status"] == "ready"

        cancel_paused = client.post(f"/api/v1/tasks/{t2_id}/cancel", headers=AUTH_HEADERS)
        assert cancel_paused.status_code == 200
        assert cancel_paused.json()["task"]["status"] == "cancelled"
        assert not (tmp_path / "workspace" / "anulowane.txt").exists()


def test_bounded_self_repair_succeeds_once_and_halts_after_one_failed_attempt(tmp_path: Path) -> None:
    repo = tmp_path / "project"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "README.md").write_text("# AETHER Projekt\nTest samonaprawy.\n", encoding="utf-8")

    with _make_client(tmp_path, project_root=repo, step_delay=0.0) as client:
        # 1. Successful 1-attempt safe repair: README.md is not in workspace, found in project via R0 search.
        r1 = client.post(
            "/api/v1/tasks",
            json={"command": "Odczytaj plik: README.md"},
            headers=AUTH_HEADERS,
        )
        assert r1.status_code == 201
        d1 = _wait_for_status(client, r1.json()["task"]["id"], {"completed", "failed"})
        assert d1["status"] == "completed"
        assert d1["steps"][0]["verification"]["verified"] is True
        assert d1["steps"][0]["repair"]["attempted"] is True
        assert d1["steps"][0]["repair"]["attempts_count"] == 1
        assert "Test samonaprawy" in d1["steps"][0]["result"]["content"]

        # 2. Failed repair after strictly 1 attempt -> halts task, skips remaining steps, builds §18.4 report.
        r2 = client.post(
            "/api/v1/tasks",
            json={
                "command": "Odczytaj plik: nieistniejacy_plik_etap6.txt -> Pokaż informacje o systemie"
            },
            headers=AUTH_HEADERS,
        )
        assert r2.status_code == 201
        d2 = _wait_for_status(client, r2.json()["task"]["id"], {"completed", "failed"})
        assert d2["status"] == "failed"
        assert d2["steps"][0]["status"] == "failed"
        assert d2["steps"][0]["repair"]["attempted"] is True
        assert d2["steps"][0]["repair"]["attempts_count"] == 1
        assert d2["steps"][1]["status"] == "skipped"

        report = d2["error_report"]
        assert report is not None
        assert report["step_index"] == 0
        assert report["tool_name"] == "files.read"
        assert len(report["repair_attempts"]) == 1
        assert report["reverification_result"]
        assert report["possible_causes"]
        assert report["suggested_solutions"]
        assert report["system_state_changed"] is False

        # 3. Non-repairable security block (R4) performs ZERO repair attempts.
        r3 = client.post(
            "/api/v1/tasks",
            json={"command": "Test blokady R4"},
            headers=AUTH_HEADERS,
        )
        assert r3.status_code == 201
        d3 = _wait_for_status(client, r3.json()["task"]["id"], {"completed", "failed"})
        assert d3["status"] == "failed"
        assert d3["steps"][0]["repair"] is None
        assert d3["error_report"]["repair_attempts"] == []

    # 4. Custom tool whose independent verifier fails must NEVER be marked completed.
    call_count = {"n": 0}

    class EmptyArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    custom_registry = build_default_tool_registry()
    custom_registry._tools["windows.system_info"] = ToolSpec(
        name="windows.system_info",
        title="Mock failing verifier",
        description="Fails independent verification",
        risk_level=RiskLevel.R0,
        args_model=EmptyArgs,
        required_capabilities=frozenset({"read_system"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=5.0,
        scope_validator=lambda _a, _c: ScopeAssessment(True, "system:info", ("OS",), "test"),
        handler=lambda _a, _c: (call_count.__setitem__("n", call_count["n"] + 1) or {"ok": True}),
        verifier=lambda _a, _o, _c: VerificationOutcome(False, "Niezależna weryfikacja odrzuciła wynik."),
        availability_check=lambda _c: (True, None),
    )

    with _make_client(tmp_path / "custom", project_root=repo, tool_registry=custom_registry) as client2:
        rv = client2.post(
            "/api/v1/tasks",
            json={"command": "Pokaż informacje o systemie"},
            headers=AUTH_HEADERS,
        )
        assert rv.status_code == 201
        dv = _wait_for_status(client2, rv.json()["task"]["id"], {"completed", "failed"})
        assert dv["status"] == "failed"
        assert call_count["n"] == 1  # Never blindly repeated identical command!
        assert dv["error_report"] is not None
        assert "Niezależna weryfikacja" in dv["error_report"]["error_excerpt"]
