"""Unit, integration, and security tests for Stage 5 Windows Control tools (tmp_path only)."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.permissions.manager import PermissionDecisionKind, PermissionManager
from aether.database.sqlite_store import SQLiteStore
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import (
    ToolExecutionContext,
    ToolScopeViolationError,
    ToolValidationError,
    ToolVerificationError,
)
from aether.tools.path_security import (
    has_allowed_write_extension,
    is_secret_file,
    resolve_within_roots,
)

TEST_TOKEN = "aether_test_session_token_0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_client(
    tmp_path: Path,
    *,
    project_dir: Path | None = None,
    app_launcher=None,
) -> TestClient:
    proj = project_dir or (tmp_path / "project_repo")
    proj.mkdir(parents=True, exist_ok=True)
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "app_data",
        workspace_dir=tmp_path / "workspace",
        project_root=proj,
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        app_launcher=app_launcher,
    )
    return TestClient(app, base_url=BASE_URL)


def _wait_for_status(
    client: TestClient, task_id: str, expected: set[str], timeout: float = 8.0
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        task = resp.json()["task"]
        if task["status"] in expected:
            return task
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not reach {expected}")


def test_path_security_blocks_traversal_unc_reserved_secrets_and_executables(tmp_path: Path) -> None:
    ws = tmp_path / "workspace"
    ws.mkdir()

    # Valid relative path inside workspace
    ok = resolve_within_roots("docs/report.md", default_base=ws, allowed_roots=(ws,))
    assert ok == (ws / "docs" / "report.md").resolve()

    # Path traversal blocked
    assert resolve_within_roots("../../Windows/win.ini", default_base=ws, allowed_roots=(ws,)) is None
    # Absolute path outside allowed root blocked
    assert resolve_within_roots(str(tmp_path / "outside.txt"), default_base=ws, allowed_roots=(ws,)) is None
    # UNC network share blocked
    assert resolve_within_roots(r"\\evil-server\share\file.txt", default_base=ws, allowed_roots=(ws,)) is None
    # Reserved Windows device names blocked
    assert resolve_within_roots("CON.txt", default_base=ws, allowed_roots=(ws,)) is None
    assert resolve_within_roots("sub/NUL.md", default_base=ws, allowed_roots=(ws,)) is None

    # Secret files blocked from reading
    assert is_secret_file(Path(".env")) is True
    assert is_secret_file(Path(".env.local")) is True
    assert is_secret_file(Path("session.token")) is True
    assert is_secret_file(Path("id_rsa")) is True
    assert is_secret_file(Path(".env.example")) is False

    # Executable / script extensions blocked from writing
    assert has_allowed_write_extension(Path("notes.txt")) is True
    assert has_allowed_write_extension(Path("script.ps1")) is False
    assert has_allowed_write_extension(Path("run.cmd")) is False
    assert has_allowed_write_extension(Path("dropper.exe")) is False


def test_windows_system_info_and_launch_app_with_mock_launcher(tmp_path: Path) -> None:
    launched_calls: list[tuple[str, str]] = []

    def ok_launcher(app_id: str, exe: Path) -> dict:
        launched_calls.append((app_id, str(exe)))
        return {"pid": 4242, "exit_code": None}

    with _make_client(tmp_path, app_launcher=ok_launcher) as client:
        # R0: system info
        resp = client.post(
            "/api/v1/tasks",
            json={"command": "Pokaż informacje o systemie"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        done = _wait_for_status(client, resp.json()["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed"
        assert done["result"]["cpu_logical_cores"] >= 1
        assert done["result"]["disk"]["total_gb"] > 0

        # R1: launch approved app (notepad) via safe injected launcher (no GUI popup)
        app_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom Notatnik"},
            headers=AUTH_HEADERS,
        )
        assert app_resp.status_code == 201
        app_done = _wait_for_status(client, app_resp.json()["task"]["id"], {"completed", "failed"})
        assert app_done["status"] == "completed"
        assert app_done["result"]["pid"] == 4242
        assert len(launched_calls) == 1 and launched_calls[0][0] == "notepad"

        # Unapproved app blocked by allowlist and logged as blocked_scope
        bad_app = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom aplikację: powershell"},
            headers=AUTH_HEADERS,
        )
        assert bad_app.status_code == 201
        bad_done = _wait_for_status(client, bad_app.json()["task"]["id"], {"failed", "completed"})
        assert bad_done["status"] == "failed"
        assert "allowliście" in (bad_done["error"] or "").lower()


def test_launch_app_verifier_fails_when_process_crashes_immediately(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    ctx = ToolExecutionContext(
        workspace_notes_dir=tmp_path / "notes",
        workspace_dir=tmp_path / "ws",
        allowed_read_roots=(tmp_path / "ws",),
        allowed_write_roots=(tmp_path / "ws",),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {},
        registry_summary_provider=lambda: [],
        app_launcher=lambda _id, _exe: {"pid": 999, "exit_code": 1},
    )
    pm = PermissionManager(store, registry)
    store.create_task(
        task_id="t-crash",
        session_id=None,
        command="Uruchom Notatnik",
        title="Crash test",
        task_type="windows_launch_app",
        status="running",
    )
    auth = pm.evaluate_and_authorize(
        tool_name="windows.launch_app",
        raw_args={"app_id": "notepad"},
        ctx=ctx,
        task_id="t-crash",
        step_id="s-crash",
    )
    assert auth.decision == PermissionDecisionKind.ALLOW
    with pytest.raises(ToolVerificationError, match="kod 1"):
        registry.execute(
            auth.spec,
            auth.parsed_args,
            ctx,
            auth_token=auth.auth_token,
            verify_token=pm.verify_and_burn_token,
        )


def test_files_search_read_write_backup_and_scope_denials(tmp_path: Path) -> None:
    proj = tmp_path / "project_repo"
    proj.mkdir()
    (proj / "README.md").write_text("# Test Repo\nHello AETHER", encoding="utf-8")
    (proj / ".env").write_text("SECRET_KEY=should_never_be_read", encoding="utf-8")

    with _make_client(tmp_path, project_dir=proj) as client:
        # 1. R0 search in project skips .env and finds README.md
        s_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Wyszukaj pliki w projekcie: README"},
            headers=AUTH_HEADERS,
        )
        assert s_resp.status_code == 201
        s_done = _wait_for_status(client, s_resp.json()["task"]["id"], {"completed", "failed"})
        assert s_done["status"] == "completed"
        assert s_done["result"]["count"] == 1

        # 2. R0 read secret .env is blocked
        sec_resp = client.post(
            "/api/v1/tasks",
            json={"command": f"Odczytaj plik: {proj / '.env'}"},
            headers=AUTH_HEADERS,
        )
        assert sec_resp.status_code == 201
        sec_done = _wait_for_status(client, sec_resp.json()["task"]["id"], {"failed", "completed"})
        assert sec_done["status"] == "failed"
        assert "sekret" in (sec_done["error"] or "").lower()

        # 3. R0 read outside allowed roots is blocked
        out_file = tmp_path / "outside_secret.txt"
        out_file.write_text("private", encoding="utf-8")
        out_resp = client.post(
            "/api/v1/tasks",
            json={"command": f"Odczytaj plik: {out_file}"},
            headers=AUTH_HEADERS,
        )
        out_done = _wait_for_status(client, out_resp.json()["task"]["id"], {"failed", "completed"})
        assert out_done["status"] == "failed"

        # 4. R2 write file requires approval, creates file, and creates .bak on overwrite
        w1 = client.post(
            "/api/v1/tasks",
            json={"command": "Zapisz plik raport.txt: pierwsza wersja"},
            headers=AUTH_HEADERS,
        )
        w1_wait = _wait_for_status(client, w1.json()["task"]["id"], {"waiting_for_approval"})
        assert w1_wait["pending_approval"]["risk_level"] == "R2"
        client.post(
            f"/api/v1/permissions/approvals/{w1_wait['pending_approval']['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        w1_done = _wait_for_status(client, w1_wait["id"], {"completed", "failed"})
        assert w1_done["status"] == "completed"
        written = tmp_path / "workspace" / "raport.txt"
        assert written.read_text(encoding="utf-8") == "pierwsza wersja"

        # Activate Trusted Session for files.write so overwrite + append run cleanly
        ts_resp = client.post(
            "/api/v1/permissions/trusted-session",
            json={"duration_minutes": 10, "allowed_tools": ["files.write"]},
            headers=AUTH_HEADERS,
        )
        assert ts_resp.status_code == 201

        w2 = client.post(
            "/api/v1/tasks",
            json={"command": "Zapisz plik raport.txt: druga wersja"},
            headers=AUTH_HEADERS,
        )
        w2_done = _wait_for_status(client, w2.json()["task"]["id"], {"completed", "failed"})
        assert w2_done["status"] == "completed"
        assert written.read_text(encoding="utf-8") == "druga wersja"
        bak = tmp_path / "workspace" / ".backups" / "raport.txt.bak"
        assert bak.is_file() and bak.read_text(encoding="utf-8") == "pierwsza wersja"

        w3 = client.post(
            "/api/v1/tasks",
            json={"command": "Dopisz do pliku raport.txt: +linia"},
            headers=AUTH_HEADERS,
        )
        w3_done = _wait_for_status(client, w3.json()["task"]["id"], {"completed", "failed"})
        assert w3_done["status"] == "completed"
        assert written.read_text(encoding="utf-8") == "druga wersja+linia"

        # 5. Writing .ps1 or writing into read-only project_root is blocked even during Trusted Session
        bad_ext = client.post(
            "/api/v1/tasks",
            json={"command": "Zapisz plik evil.ps1: Write-Host hi"},
            headers=AUTH_HEADERS,
        )
        bad_ext_done = _wait_for_status(client, bad_ext.json()["task"]["id"], {"failed", "completed"})
        assert bad_ext_done["status"] == "failed"

        bad_proj_write = client.post(
            "/api/v1/tasks",
            json={"command": f"Zapisz plik {proj / 'hack.txt'}: nope"},
            headers=AUTH_HEADERS,
        )
        bad_pw_done = _wait_for_status(
            client, bad_proj_write.json()["task"]["id"], {"failed", "completed"}
        )
        assert bad_pw_done["status"] == "failed"
        assert not (proj / "hack.txt").exists()


def test_controlled_terminal_runs_allowlisted_git_and_blocks_shell_commands(tmp_path: Path) -> None:
    proj = tmp_path / "git_sandbox"
    proj.mkdir()
    subprocess.run(["git", "init"], cwd=str(proj), capture_output=True, check=True)

    with _make_client(tmp_path, project_dir=proj) as client:
        # 1. Allowed terminal command (R2) -> requires approval -> executes in temp git repo
        t_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Sprawdź status Git"},
            headers=AUTH_HEADERS,
        )
        assert t_resp.status_code == 201
        t_wait = _wait_for_status(client, t_resp.json()["task"]["id"], {"waiting_for_approval"})
        assert t_wait["pending_approval"]["tool_name"] == "terminal.run_allowed"
        assert t_wait["pending_approval"]["risk_level"] == "R2"

        client.post(
            f"/api/v1/permissions/approvals/{t_wait['pending_approval']['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        t_done = _wait_for_status(client, t_wait["id"], {"completed", "failed"})
        assert t_done["status"] == "completed"
        assert t_done["result"]["exit_code"] == 0

        # 2. Disallowed shell / PowerShell commands are blocked before approval
        for forbidden in ("Terminal: powershell -EncodedCommand AAA", "Terminal: rm -rf /", "Terminal: cmd /c dir"):
            bad = client.post(
                "/api/v1/tasks",
                json={"command": forbidden},
                headers=AUTH_HEADERS,
            )
            assert bad.status_code == 201
            bad_done = _wait_for_status(client, bad.json()["task"]["id"], {"failed", "completed"})
            assert bad_done["status"] == "failed"
            assert "allowlisty" in (bad_done["error"] or "").lower()

        # Security events recorded blocked_scope
        events = client.get("/api/v1/permissions/events", headers=AUTH_HEADERS).json()["events"]
        assert any(e["decision"] == "blocked_scope" and e["tool_name"] == "terminal.run_allowed" for e in events)


def test_terminal_rejects_extra_args_and_invalid_types(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    ctx = ToolExecutionContext(
        workspace_notes_dir=tmp_path / "notes",
        workspace_dir=tmp_path / "ws",
        allowed_read_roots=(tmp_path / "ws",),
        allowed_write_roots=(tmp_path / "ws",),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {},
        registry_summary_provider=lambda: [],
    )
    pm = PermissionManager(store, registry)

    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="terminal.run_allowed",
            raw_args={"command_id": "git_status", "shell": True},
            ctx=ctx,
            task_id="t-val",
            step_id="s-val",
        )

    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="terminal.run_allowed",
            raw_args={"command_id": "powershell"},
            ctx=ctx,
            task_id="t-scope",
            step_id="s-scope",
        )


@pytest.mark.parametrize(
    ("command", "expected_tool", "expected_path", "expected_content"),
    [
        ("Zapisz plik test_aether.txt z treścią: działa", "files.write", "test_aether.txt", "działa"),
        ("Utwórz plik test_aether.txt o treści: działa", "files.write", "test_aether.txt", "działa"),
        ("Zapisz plik test_aether.txt z zawartością: działa", "files.write", "test_aether.txt", "działa"),
        ('Zapisz plik "notes/raport.md" z treścią: OK', "files.write", "notes/raport.md", "OK"),
        ("Dopisz do pliku test_aether.txt z treścią: kolejna linia", "files.write", "test_aether.txt", "kolejna linia"),
    ],
)
def test_files_write_and_append_parser_strips_polish_content_connectors(
    command: str,
    expected_tool: str,
    expected_path: str,
    expected_content: str,
) -> None:
    from aether.core.tasks.planner import RuleBasedTaskPlanner

    planner = RuleBasedTaskPlanner()
    plan = planner.plan(command)
    assert plan.supported is True
    assert len(plan.steps) == 1
    assert plan.steps[0].tool_name == expected_tool
    assert plan.steps[0].tool_args["path"] == expected_path
    assert plan.steps[0].tool_args["content"] == expected_content
    if command.lower().startswith("dopisz"):
        assert plan.steps[0].tool_args["mode"] == "append"

