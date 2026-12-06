"""Tests for Stage 2 task planner, lifecycle execution, SQLite history, and cancellation."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.tasks.planner import RuleBasedTaskPlanner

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


def _wait_for_terminal(client: TestClient, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        task = resp.json()["task"]
        if task["status"] in {"completed", "failed", "cancelled"}:
            return task
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not reach terminal state in time")


def test_planner_separates_supported_and_unsupported_commands() -> None:
    planner = RuleBasedTaskPlanner()
    diag_plan = planner.plan("  Uruchom diagnostykę systemu! ")
    assert diag_plan.supported is True
    assert diag_plan.task_type == "system_diagnostics"
    assert len(diag_plan.steps) == 4

    unknown_plan = planner.plan("Otwórz Spotify i zagraj muzykę")
    assert unknown_plan.supported is False
    assert unknown_plan.steps == ()
    assert unknown_plan.unsupported_reason is not None


def test_task_endpoints_require_authentication(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        assert client.get("/api/v1/tasks").status_code == 401
        assert client.get("/api/v1/tasks/current").status_code == 401
        assert client.post("/api/v1/tasks", json={"command": "diagnostyka"}).status_code == 401


def test_empty_command_is_rejected(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        assert client.post("/api/v1/tasks", json={"command": ""}, headers=AUTH_HEADERS).status_code == 422
        assert client.post("/api/v1/tasks", json={"command": "   "}, headers=AUTH_HEADERS).status_code == 422


def test_diagnostics_task_completes_verifies_and_persists_across_restart(tmp_path: Path) -> None:
    with _make_client(tmp_path, step_delay=0.0) as client:
        create_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom diagnostykę systemu"},
            headers=AUTH_HEADERS,
        )
        assert create_resp.status_code == 201
        created = create_resp.json()["task"]
        task_id = created["id"]

        finished = _wait_for_terminal(client, task_id)
        assert finished["status"] == "completed"
        assert finished["completed_at"] is not None
        assert finished["progress"]["completed_steps"] == 4
        assert finished["progress"]["total_steps"] == 4
        assert all(step["status"] == "completed" for step in finished["steps"])
        assert "summary" in finished["result"]
        assert "python" in finished["result"]["available_tools"]

    # Simulate backend restart pointing to the same SQLite data directory.
    with _make_client(tmp_path, step_delay=0.0) as restarted_client:
        history_resp = restarted_client.get("/api/v1/tasks", headers=AUTH_HEADERS)
        assert history_resp.status_code == 200
        tasks = history_resp.json()["tasks"]
        assert len(tasks) == 1
        assert tasks[0]["id"] == task_id
        assert tasks[0]["status"] == "completed"

        current_resp = restarted_client.get("/api/v1/tasks/current", headers=AUTH_HEADERS)
        assert current_resp.status_code == 200
        assert current_resp.json()["task"]["id"] == task_id


def test_unsupported_command_fails_honestly_without_fake_steps(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/v1/tasks",
            json={"command": "Zrób backup pulpitu"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        task = resp.json()["task"]
        assert task["status"] == "failed"
        assert task["steps"] == []
        assert task["error"] is not None
        assert "nie jest jeszcze obsługiwane" in task["error"].lower()

        failed_list = client.get("/api/v1/tasks?status=failed", headers=AUTH_HEADERS)
        assert failed_list.status_code == 200
        assert len(failed_list.json()["tasks"]) == 1


def test_cancel_running_task_stops_remaining_steps(tmp_path: Path) -> None:
    with _make_client(tmp_path, step_delay=0.35) as client:
        create_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom diagnostykę systemu"},
            headers=AUTH_HEADERS,
        )
        assert create_resp.status_code == 201
        task_id = create_resp.json()["task"]["id"]

        cancel_resp = client.post(f"/api/v1/tasks/{task_id}/cancel", headers=AUTH_HEADERS)
        assert cancel_resp.status_code == 200
        cancelled = cancel_resp.json()["task"]
        assert cancelled["status"] == "cancelled"
        assert cancelled["completed_at"] is not None
        assert any(step["status"] == "cancelled" for step in cancelled["steps"])

        # Cancelling an already-terminal task returns 409 Conflict.
        second_cancel = client.post(f"/api/v1/tasks/{task_id}/cancel", headers=AUTH_HEADERS)
        assert second_cancel.status_code == 409


def test_missing_task_returns_404(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        assert client.get("/api/v1/tasks/does-not-exist", headers=AUTH_HEADERS).status_code == 404
        assert client.post("/api/v1/tasks/does-not-exist/cancel", headers=AUTH_HEADERS).status_code == 404
