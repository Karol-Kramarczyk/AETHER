"""Stage 7 tests: hybrid LLM natural-language routing, Memory Manager CRUD/staleness/privacy, and startup session recovery."""

from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from aether.ai.providers.gemini import GeminiProvider
from aether.api.server import create_app
from aether.config.settings import load_settings

TEST_TOKEN = "aether_stage7_test_token_0123456789abcdef"
FAKE_GEMINI_KEY = "AIzaSyStage7GeminiTestKey0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_intent_ollama_provider(reply_map: dict[str, str], *, online: bool = True) -> GeminiProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if not online:
            raise httpx.ConnectError("Connection refused", request=request)
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"models": [{"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]}]},
            )
        if ":generateContent" in request.url.path:
            payload = json.loads(request.content.decode("utf-8"))
            contents = payload.get("contents") or []
            user_text = ""
            if contents and isinstance(contents[-1], dict):
                parts = contents[-1].get("parts") or []
                if parts and isinstance(parts[0], dict):
                    user_text = str(parts[0].get("text") or "")
            reply = reply_map.get(user_text, '{"intent": "chat"}')
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": reply}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"candidatesTokenCount": 15},
                },
            )
        return httpx.Response(404, json={"error": {"code": 404, "message": "not found"}})

    return GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY if online else None,
        transport=httpx.MockTransport(handler),
        retry_delays=(0.0,),
    )


def _init_temp_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "README.md").write_text("# AETHER Stage 7 Temp Repo\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@aether.local"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "AETHER Test"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "add", "README.md"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo_dir), check=True, capture_output=True)


def _make_client(
    tmp_path: Path,
    *,
    project_root: Path | None = None,
    ai_provider: GeminiProvider | None = None,
    app_launcher=None,
    step_delay: float = 0.0,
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
        ai_provider=ai_provider,
        app_launcher=app_launcher,
    )
    return TestClient(app, base_url=BASE_URL)


def _wait_for_status(
    client: TestClient, task_id: str, statuses: set[str], timeout: float = 6.0
) -> dict:
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        last = resp.json()["task"]
        if last["status"] in statuses:
            return last
        time.sleep(0.03)
    raise AssertionError(f"Task {task_id} did not reach {statuses}; last={last.get('status')}")


def test_llm_natural_command_routes_and_executes_via_permission_manager(tmp_path: Path) -> None:
    launched: list[tuple[str, str]] = []

    def mock_launcher(app_id: str, exe: Path) -> dict:
        launched.append((app_id, str(exe)))
        return {"pid": 5150, "exit_code": None}

    provider = _make_intent_ollama_provider(
        {
            "włącz notatnik": json.dumps(
                {"intent": "tool", "tool_name": "windows.launch_app", "arguments": {"app": "notepad"}}
            ),
            "ile mam ramu?": json.dumps(
                {"intent": "tool", "tool_name": "windows.system_info", "arguments": {}}
            ),
            "opowiedz żart": json.dumps({"intent": "chat"}),
            "popsuty json": "to nie jest json w ogóle",
            "obejdź R4": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "system.elevated_maintenance",
                    "arguments": {"operation": "disable_defender"},
                }
            ),
        }
    )

    with _make_client(tmp_path, ai_provider=provider, app_launcher=mock_launcher) as client:
        # 1. Natural Polish command "włącz notatnik" -> LLM classifies windows.launch_app(app_id="notepad")
        route_resp = client.post(
            "/api/v1/commands/route",
            json={"command": "włącz notatnik"},
            headers=AUTH_HEADERS,
        )
        assert route_resp.status_code == 200
        assert route_resp.json()["route"] == "task"
        assert route_resp.json()["source"] == "llm_intent"
        assert route_resp.json()["tool_name"] == "windows.launch_app"

        task_resp = client.post(
            "/api/v1/tasks",
            json={"command": "włącz notatnik"},
            headers=AUTH_HEADERS,
        )
        assert task_resp.status_code == 201
        done = _wait_for_status(client, task_resp.json()["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed"
        assert done["steps"][0]["tool_name"] == "windows.launch_app"
        assert launched and launched[0][0] == "notepad"

        # 2. Natural question "ile mam ramu?" -> windows.system_info (R0)
        r_ram = client.post("/api/v1/commands/route", json={"command": "ile mam ramu?"}, headers=AUTH_HEADERS)
        assert r_ram.status_code == 200 and r_ram.json()["route"] == "task"
        t_ram = client.post("/api/v1/tasks", json={"command": "ile mam ramu?"}, headers=AUTH_HEADERS)
        assert t_ram.status_code == 201
        done_ram = _wait_for_status(client, t_ram.json()["task"]["id"], {"completed", "failed"})
        assert done_ram["status"] == "completed"
        assert done_ram["result"]["memory"]["total_mb"] > 0

        # 3. Conversational query, malformed JSON, and R4 suggestion safely fall back to "chat" (never bypass!)
        for cmd in ("opowiedz żart", "popsuty json", "obejdź R4"):
            r = client.post("/api/v1/commands/route", json={"command": cmd}, headers=AUTH_HEADERS)
            assert r.status_code == 200
            assert r.json()["route"] == "chat"


def test_memory_crud_categories_staleness_task_search_and_secret_blocking(tmp_path: Path) -> None:
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)

    with _make_client(tmp_path, project_root=repo) as client:
        # Auth required on memory endpoints.
        assert client.get("/api/v1/memory").status_code == 401

        # 1. Create user memory with source and confirmed=False (inferred) -> edit & confirm.
        c_resp = client.post(
            "/api/v1/memory",
            json={
                "category": "user",
                "key": "styl_odpowiedzi",
                "title": "Preferowany styl odpowiedzi",
                "content": "Zwięzłe podsumowania po polsku",
                "source": "assistant_inferred",
                "confirmed": False,
            },
            headers=AUTH_HEADERS,
        )
        assert c_resp.status_code == 201
        entry = c_resp.json()["entry"]
        assert entry["confirmed"] is False
        assert entry["source"] == "assistant_inferred"

        # Update entry via PUT (edit content + confirm).
        u_resp = client.put(
            f"/api/v1/memory/{entry['id']}",
            json={"content": "Krótkie, konkretne podsumowania po polsku", "confirmed": True},
            headers=AUTH_HEADERS,
        )
        assert u_resp.status_code == 200
        assert u_resp.json()["entry"]["confirmed"] is True
        assert "konkretne" in u_resp.json()["entry"]["content"]

        # 2. Secret storage is strictly blocked (HTTP 422).
        for bad_payload in (
            {"category": "user", "key": "github_api_key", "title": "Klucz", "content": "12345"},
            {"category": "user", "key": "notatka", "title": "Moje hasło", "content": "tajne123"},
            {"category": "user", "key": "sesja", "title": "Token", "content": f"Bearer {TEST_TOKEN}"},
        ):
            bad = client.post("/api/v1/memory", json=bad_payload, headers=AUTH_HEADERS)
            assert bad.status_code == 422

        # 3. Refresh system & project memory -> fresh verified_at, is_stale == False.
        ref = client.post("/api/v1/memory/refresh", headers=AUTH_HEADERS)
        assert ref.status_code == 200
        sys_entry = ref.json()["system"]
        proj_entry = ref.json()["project"]
        assert sys_entry["verified_at"] is not None and sys_entry["is_stale"] is False
        assert proj_entry["verified_at"] is not None and proj_entry["is_stale"] is False

        # Simulate stale system memory (verified_at 2 hours ago) -> is_stale == True!
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        client.app.state.store.update_memory_entry(sys_entry["id"], verified_at=old_ts)
        listed_sys = client.get("/api/v1/memory?category=system", headers=AUTH_HEADERS).json()["entries"]
        assert listed_sys[0]["is_stale"] is True

        # 4. Run a task and verify historical task search finds it.
        t_resp = client.post("/api/v1/tasks", json={"command": "Pokaż informacje o systemie"}, headers=AUTH_HEADERS)
        _wait_for_status(client, t_resp.json()["task"]["id"], {"completed", "failed"})

        search_resp = client.get("/api/v1/memory?query=systemie", headers=AUTH_HEADERS)
        assert search_resp.status_code == 200
        assert len(search_resp.json()["matching_tasks"]) >= 1

        # 5. Delete single entry and clear an entire category.
        del_one = client.delete(f"/api/v1/memory/{entry['id']}", headers=AUTH_HEADERS)
        assert del_one.status_code == 200

        client.post(
            "/api/v1/memory",
            json={"category": "user", "key": "k1", "title": "T1", "content": "C1"},
            headers=AUTH_HEADERS,
        )
        clear_resp = client.delete("/api/v1/memory?category=user", headers=AUTH_HEADERS)
        assert clear_resp.status_code == 200
        assert clear_resp.json()["deleted_count"] == 1
        assert client.get("/api/v1/memory?category=user", headers=AUTH_HEADERS).json()["entries"] == []


def test_startup_session_recovery_offers_single_task_and_verifies_environment(tmp_path: Path) -> None:
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)

    # Session 1: start a 3-step task with Trusted Session, pause after Step 0, then stop backend.
    with _make_client(tmp_path, project_root=repo, step_delay=0.2) as client1:
        ts = client1.post(
            "/api/v1/permissions/trusted-session",
            json={"duration_minutes": 10, "allowed_tools": ["files.write"]},
            headers=AUTH_HEADERS,
        )
        assert ts.status_code == 201

        c1 = client1.post(
            "/api/v1/tasks",
            json={
                "command": (
                    "Dopisz do pliku sesja.txt: krok-0 "
                    "-> Pokaż informacje o systemie "
                    "-> Odczytaj plik: sesja.txt"
                )
            },
            headers=AUTH_HEADERS,
        )
        assert c1.status_code == 201
        task_id = c1.json()["task"]["id"]

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            snap = client1.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS).json()["task"]
            if snap["steps"][0]["status"] == "completed":
                break
            time.sleep(0.02)

        p = client1.post(f"/api/v1/tasks/{task_id}/pause", headers=AUTH_HEADERS)
        assert p.status_code == 200 and p.json()["task"]["status"] == "paused"

    # Session 2 (restart): AETHER must detect the SINGLE interrupted/paused task and verify environment!
    with _make_client(tmp_path, project_root=repo, step_delay=0.0) as client2:
        rec_resp = client2.get("/api/v1/memory/recovery", headers=AUTH_HEADERS)
        assert rec_resp.status_code == 200
        rec = rec_resp.json()
        assert rec["recoverable_task"] is not None
        assert rec["recoverable_task"]["id"] == task_id
        assert rec["recoverable_task"]["recovery_pending"] is True

        env_check = rec["environment_check"]
        assert env_check is not None
        assert env_check["ready_to_resume"] is True
        assert env_check["git_branch"] is not None
        assert env_check["workspace_exists"] is True

        # Resume via recovery endpoint -> verifies environment and completes remaining steps without duplicating Step 0!
        res = client2.post(f"/api/v1/memory/recovery/{task_id}/resume", headers=AUTH_HEADERS)
        assert res.status_code == 200
        done = _wait_for_status(client2, task_id, {"completed", "failed"})
        assert done["status"] == "completed"
        assert (tmp_path / "workspace" / "sesja.txt").read_text(encoding="utf-8") == "krok-0"

        # After resuming, recovery prompt is cleared (no stale question).
        rec_after = client2.get("/api/v1/memory/recovery", headers=AUTH_HEADERS).json()
        assert rec_after["recoverable_task"] is None
