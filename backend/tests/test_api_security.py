"""Security and HTTP API tests for the AETHER local backend."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings

TEST_TOKEN = "aether_test_session_token_0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"


def _make_client(tmp_path: Path) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path,
        session_token=TEST_TOKEN,
    )
    app = create_app(settings)
    return TestClient(app, base_url=BASE_URL)


def test_health_endpoint_returns_ok_without_sensitive_data(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert TEST_TOKEN not in response.text


def test_protected_endpoints_reject_missing_and_invalid_tokens(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        for path in ("/api/v1/status", "/api/v1/diagnostics"):
            assert client.get(path).status_code == 401
            assert (
                client.get(path, headers={"Authorization": "Bearer wrong-token"}).status_code
                == 401
            )
            assert (
                client.get(path, headers={"Authorization": f"Basic {TEST_TOKEN}"}).status_code
                == 401
            )


def test_protected_endpoints_succeed_with_valid_token(tmp_path: Path) -> None:
    headers = {"Authorization": f"Bearer {TEST_TOKEN}"}
    with _make_client(tmp_path) as client:
        status_resp = client.get("/api/v1/status", headers=headers)
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["status"] == "online"
        assert status_data["orb_state"] == "idle"
        assert status_data["host"] == "127.0.0.1"
        assert status_data["database"]["exists"] is True

        diag_resp = client.get("/api/v1/diagnostics", headers=headers)
        assert diag_resp.status_code == 200
        diag_data = diag_resp.json()
        assert diag_data["readiness"]["core_backend"] is True
        assert any(t["name"] == "python" for t in diag_data["tools"])


def test_disallowed_host_and_origin_are_rejected(tmp_path: Path) -> None:
    headers = {"Authorization": f"Bearer {TEST_TOKEN}"}
    with _make_client(tmp_path) as client:
        bad_host = client.get("/health", headers={"Host": "evil.example.com:8765"})
        assert bad_host.status_code == 403

        bad_origin = client.get(
            "/api/v1/status",
            headers={**headers, "Origin": "https://attacker.example"},
        )
        assert bad_origin.status_code == 403

        good_origin = client.get(
            "/api/v1/status",
            headers={**headers, "Origin": "http://127.0.0.1:5173"},
        )
        assert good_origin.status_code == 200
        assert good_origin.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"


def test_v1_health_endpoint_returns_200_and_backend_status_command_succeeds(tmp_path: Path) -> None:
    import time

    headers = {"Authorization": f"Bearer {TEST_TOKEN}"}
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        session_token=TEST_TOKEN,
    )
    app = create_app(settings, task_step_delay_seconds=0.0)
    with TestClient(app, base_url=BASE_URL) as client:
        # Unauthenticated request to /api/v1/health is rejected with 401.
        assert client.get("/api/v1/health").status_code == 401

        # Authenticated request returns 200 OK with backend + SQLite status (not 404).
        resp = client.get("/api/v1/health", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"]["exists"] is True
        assert body["database"]["sqlite_version"]

        # Command "Sprawdź stan backendu" routes to system.health_check and completes.
        route_resp = client.post(
            "/api/v1/commands/route",
            json={"command": "Sprawdź stan backendu"},
            headers=headers,
        )
        assert route_resp.status_code == 200
        assert route_resp.json()["route"] == "task"
        assert route_resp.json()["tool_name"] == "system.health_check"

        task_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Sprawdź stan backendu"},
            headers=headers,
        )
        assert task_resp.status_code == 201
        task_id = task_resp.json()["task"]["id"]
        deadline = time.monotonic() + 5.0
        final_task = {}
        while time.monotonic() < deadline:
            poll = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["task"]
            final_task = poll
            if poll["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)
        assert final_task["status"] == "completed"
        assert final_task["result"]["status"] == "ok"
        assert final_task["result"]["database_exists"] is True

