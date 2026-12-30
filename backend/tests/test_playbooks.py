"""Comprehensive Phase 3 tests for Procedural Memory (Playbooks & learning from errors).

Covers:
1. Non-destructive, idempotent SQLite v6 -> v7 migration preserving all prior rows.
2. Strict secret blocking (API keys, Bearer/JWT/GitHub/AWS/Gemini/OpenAI tokens,
   passwords, PEM keys, session secrets) across service, R1 tool, and REST API.
3. PlaybookService CRUD, trigger upsert & success_count tracking, Polish/English
   relevance matching, bounded advisory router hints, and safe task auto-learning.
4. R1 tools (`memory.save_playbook`, `memory.list_playbooks`, `memory.delete_playbook`)
   through ToolRegistry & PermissionManager (including r1_auto_allow toggle).
5. Router/planner playbook hint injection + proof that playbooks are strictly
   advisory and NEVER bypass PermissionManager R2/R3/R4 enforcement.
6. Authenticated REST API (`/api/v1/memory/playbooks`) + CSRF/Host checks +
   qwen2.5:3b router prompt budget (<= 5150 / 5500 chars).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.intent import build_intent_system_prompt, evaluate_llm_intent
from aether.ai.providers.gemini import GeminiProvider
from aether.api.server import create_app
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.core.memory.playbooks import (
    PlaybookNotFoundError,
    PlaybookService,
    PlaybookValidationError,
    assert_no_playbook_secrets,
)
from aether.core.permissions.manager import (
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.database.sqlite_store import CURRENT_SCHEMA_VERSION, SQLiteStore
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import (
    RiskLevel,
    ToolExecutionContext,
    ToolScopeViolationError,
    ToolUnavailableError,
    ToolValidationError,
)

TEST_TOKEN = "aether_phase3_playbooks_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyPhase3PlaybooksTestKey0123456789abc"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_mock_ollama(
    *,
    reply_map: dict[str, str] | None = None,
    captured_requests: list[dict[str, Any]] | None = None,
) -> GeminiProvider:
    replies = reply_map or {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"models": [{"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]}]},
            )
        if ":generateContent" in request.url.path:
            payload = json.loads(request.content.decode("utf-8"))
            if captured_requests is not None:
                captured_requests.append(payload)
            contents = payload.get("contents") or []
            user_text = ""
            if contents and isinstance(contents[-1], dict):
                parts = contents[-1].get("parts") or []
                if parts and isinstance(parts[0], dict):
                    user_text = str(parts[0].get("text") or "")
            reply = replies.get(user_text, '{"intent": "chat"}')
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": reply}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"candidatesTokenCount": 20},
                },
            )
        return httpx.Response(404, json={"error": {"code": 404, "message": "not found"}})

    return GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY,
        transport=httpx.MockTransport(handler),
        retry_delays=(0.0,),
    )


def _make_client(
    tmp_path: Path,
    *,
    ai_provider: GeminiProvider | None = None,
) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    (tmp_path / "project").mkdir(parents=True, exist_ok=True)
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=ai_provider or _make_mock_ollama(),
        secret_store=SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False),
    )
    return TestClient(app, base_url=BASE_URL)


def _make_env(
    tmp_path: Path,
    *,
    with_playbooks: bool = True,
    extra_secrets: tuple[str, ...] = (TEST_TOKEN,),
) -> tuple[SQLiteStore, PlaybookService, Any, PermissionManager, ToolExecutionContext]:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    service = PlaybookService(store, extra_secrets=extra_secrets)
    registry = build_default_tool_registry()
    pm = PermissionManager(store, registry)

    ctx_holder: dict[str, ToolExecutionContext] = {}
    ctx = ToolExecutionContext(
        workspace_notes_dir=tmp_path / "workspace_notes",
        workspace_dir=tmp_path / "workspace",
        allowed_read_roots=(tmp_path / "workspace", tmp_path / "workspace_notes", tmp_path),
        allowed_write_roots=(tmp_path / "workspace", tmp_path / "workspace_notes"),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {"database": {"exists": True}, "tools": []},
        registry_summary_provider=lambda: registry.list_tools(ctx_holder["ctx"]),
        memory_search_provider=lambda q, c: {"entries": [], "tasks": []},
        memory_remember_provider=lambda k, t, c: {"id": "1", "title": t},
        playbook_save_provider=(
            lambda t, s, a: service.save_playbook(trigger_pattern=t, steps=s, avoid_errors=a)
        )
        if with_playbooks
        else None,
        playbook_list_provider=(lambda q: service.list_playbooks(query=q)) if with_playbooks else None,
        playbook_delete_provider=(lambda pid: service.delete_playbook(pid)) if with_playbooks else None,
        vision_analyze_provider=lambda m, p: {
            "used_cloud": False,
            "screenshot_saved": False,
            "disclaimer": "Obserwacja pomocnicza",
        },
    )
    ctx_holder["ctx"] = ctx
    return store, service, registry, pm, ctx


# ---------------------------------------------------------------------------
# 1. Non-Destructive Idempotent SQLite Migration (v6 -> v7)
# ---------------------------------------------------------------------------


def test_sqlite_migrates_v6_to_v7_preserving_all_existing_data(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v6.db"
    # First create a full DB, then simulate a pre-v7 (v6) database by dropping `playbooks`
    # and setting schema_version='6' with live rows across existing tables.
    bootstrap = SQLiteStore(db_path)
    bootstrap.initialize()
    bootstrap.record_session_start("sess-v6", client_type="backend")
    bootstrap.record_event("legacy_event", "test", "Keep me intact", session_id="sess-v6")
    bootstrap.upsert_memory_entry(
        entry_id="mem-v6-1",
        category="user",
        key="user:editor",
        title="Edytor",
        content="VS Code",
        source="user_explicit",
        confirmed=True,
    )
    bootstrap.create_task(
        task_id="task-v6-1",
        session_id="sess-v6",
        command="check status",
        title="Status",
        task_type="diag",
        status="completed",
    )

    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("DROP TABLE IF EXISTS playbooks;")
        conn.execute("UPDATE app_metadata SET value = '6' WHERE key = 'schema_version';")

    # Migrate v6 -> v7 and verify idempotence on second initialize() call.
    migrated = SQLiteStore(db_path)
    migrated.initialize()
    migrated.initialize()

    stats = migrated.get_stats()
    assert stats["schema_version"] == CURRENT_SCHEMA_VERSION == 12
    assert stats["session_count"] == 1
    assert stats["event_count"] == 1
    assert stats["memory_count"] == 1
    assert stats["task_count"] == 1
    assert stats["playbook_count"] == 0

    # Verify exact schema columns on playbooks table.
    with closing(sqlite3.connect(db_path)) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(playbooks);").fetchall()}
    assert {
        "id",
        "trigger_pattern",
        "steps_json",
        "avoid_errors",
        "success_count",
        "created_at",
        "updated_at",
    }.issubset(cols)

    # Prior rows remain intact and new playbooks can be stored cleanly.
    assert migrated.get_memory_entry("mem-v6-1")["content"] == "VS Code"
    assert migrated.get_task("task-v6-1")["title"] == "Status"
    pb = migrated.insert_playbook(
        playbook_id="pb-1",
        trigger_pattern="uruchom testy backendu",
        steps=["Aktywuj .venv", "Uruchom pytest -q"],
        avoid_errors="Nie używaj globalnego pythona",
    )
    assert pb["id"] == "pb-1"
    assert migrated.get_stats()["playbook_count"] == 1


# ---------------------------------------------------------------------------
# 2. Strict Secret Blocking (Service, R1 Tool & REST API)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("trigger", "steps", "avoid"),
    [
        ("logowanie password=Tajne123", ["krok 1"], ""),
        ("test hasło", ["użyj hasło: MojeHaslo99"], ""),
        ("wywołaj API", ["ustaw api_key=abc123456"], ""),
        ("gemini setup", ["wklej klucz AIzaSySecretPlaybookLeak012345678901"], ""),
        ("github push", ["użyj tokenu ghp_SecretGitHubPlaybookToken0123456"], ""),
        ("github fine grained", ["token github_pat_11ABCDEFG0123456789_SecretTokenValue"], ""),
        ("openai call", ["nagłówek sk-SecretOpenAIKeyPlaybook0123456789"], ""),
        ("aws cli", ["export AKIAIOSFODNN7EXAMPLE"], ""),
        ("aws temp", ["export ASIAIOSFODNN7EXAMPLE"], ""),
        ("aws secret", ["aws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"], ""),
        ("auth header", ["wyślij Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.aaa.bbb"], ""),
        ("ssh deploy", ["-----BEGIN RSA PRIVATE KEY-----"], ""),
        ("normalny trigger", ["normalny krok"], "unikaj wycieku Bearer my_secret_bearer_token_99"),
        ("normalny trigger", ["normalny krok"], f"nie wpisuj {TEST_TOKEN}"),
    ],
)
def test_playbooks_strictly_reject_secrets_everywhere(
    tmp_path: Path,
    trigger: str,
    steps: list[str],
    avoid: str,
) -> None:
    store, service, _registry, pm, ctx = _make_env(tmp_path)

    # 1. PlaybookService rejects and writes zero rows.
    with pytest.raises(PlaybookValidationError):
        service.save_playbook(trigger_pattern=trigger, steps=steps, avoid_errors=avoid)
    assert store.list_playbooks() == []

    # 2. ToolRegistry + PermissionManager reject memory.save_playbook.
    store.create_task(
        task_id="t-sec", session_id=None, command="save pb", title="Sec", task_type="pb", status="running"
    )
    if TEST_TOKEN in avoid:
        # Session secret is caught inside PlaybookService handler (defense-in-depth).
        auth = pm.evaluate_and_authorize(
            tool_name="memory.save_playbook",
            raw_args={"trigger_pattern": trigger, "steps": steps, "avoid_errors": avoid},
            ctx=ctx,
            task_id="t-sec",
            step_id="s-sec",
        )
        assert auth.auth_token is not None
        with pytest.raises(Exception, match="zablokowane|sekret"):
            _registry.execute(
                auth.spec,
                auth.parsed_args,
                ctx,
                auth_token=auth.auth_token,
                verify_token=pm.verify_and_burn_token,
            )
    else:
        with pytest.raises(ToolScopeViolationError):
            pm.evaluate_and_authorize(
                tool_name="memory.save_playbook",
                raw_args={"trigger_pattern": trigger, "steps": steps, "avoid_errors": avoid},
                ctx=ctx,
                task_id="t-sec",
                step_id="s-sec",
            )
    assert store.list_playbooks() == []

    # 3. REST API rejects with HTTP 422 and writes zero rows.
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/v1/memory/playbooks",
            json={"trigger_pattern": trigger, "steps": steps, "avoid_errors": avoid},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 422
        assert client.get("/api/v1/memory/playbooks", headers=AUTH_HEADERS).json()["total"] == 0


# ---------------------------------------------------------------------------
# 3. PlaybookService CRUD, Matching, Advisory Hints & Auto-Learning
# ---------------------------------------------------------------------------


def test_playbook_service_crud_matching_hints_and_auto_learning(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    svc = PlaybookService(store, extra_secrets=(TEST_TOKEN,))

    # Create & upsert increments success_count and merges avoid_errors.
    pb1 = svc.save_playbook(
        trigger_pattern="uruchom testy backendu Python",
        steps=["Przejdź do backend/", "Uruchom .venv/bin/pytest -q"],
        avoid_errors="Nie uruchamiaj globalnego pythona",
    )
    assert pb1["success_count"] == 1
    pb1_updated = svc.save_playbook(
        trigger_pattern="Uruchom testy backendu Python",
        steps=["Przejdź do backend/", "Uruchom .venv/bin/pytest -q"],
        avoid_errors="Na Windows użyj backend\\.venv\\Scripts\\python.exe",
    )
    assert pb1_updated["id"] == pb1["id"]
    assert pb1_updated["success_count"] == 2
    assert "globalnego pythona" in pb1_updated["avoid_errors"]
    assert "Scripts" in pb1_updated["avoid_errors"]

    pb2 = svc.save_playbook(
        trigger_pattern="zbuduj frontend aplikacji desktop",
        steps=["Uruchom npm.cmd --prefix apps/desktop run typecheck", "Uruchom npm.cmd --prefix apps/desktop run build"],
        avoid_errors="W PowerShell Restricted używaj npm.cmd zamiast npm.ps1",
    )
    pb2 = svc.record_playbook_success(pb2["id"])
    assert pb2["success_count"] == 2

    # Relevance matching ranks Polish/English queries cleanly and skips unrelated queries.
    matches = svc.match_playbooks("odpal testy backendu w pythonie", limit=2)
    assert len(matches) >= 1
    assert matches[0]["id"] == pb1["id"]
    assert svc.match_playbooks("jaka jest dzisiaj pogoda w Gdańsku?") == []

    # Compact advisory router hint block stays strictly bounded.
    hints = svc.build_router_hint_block("zbuduj frontend aplikacji desktop", max_chars=260)
    assert "Playbooki (doradcze, nie omijają R0-R4):" in hints
    assert "npm.cmd" in hints
    assert len(hints) <= 260

    # Auto-learning from completed multi-step task creates a playbook; failed/secret tasks skipped.
    learned = svc.learn_from_completed_task(
        {
            "status": "completed",
            "command": "sprawdź status gita i diagnostykę",
            "title": "Diagnostyka repo",
            "steps": [
                {"status": "completed", "title": "Status Git", "tool_name": "terminal.run_allowed"},
                {
                    "status": "completed",
                    "title": "Diagnostyka",
                    "tool_name": "system.collect_diagnostics",
                    "repair": {"attempted": True, "actions": ["Użyj cwd_scope=project"]},
                },
            ],
        }
    )
    assert learned is not None
    assert len(learned["steps"]) == 2
    assert "cwd_scope=project" in learned["avoid_errors"]

    assert svc.learn_from_completed_task({"status": "failed", "command": "fail", "steps": []}) is None
    assert (
        svc.learn_from_completed_task(
            {
                "status": "completed",
                "command": "skopiuj AIzaSyAutoLearnSecretSkip01234567890",
                "steps": [
                    {"status": "completed", "title": "Krok 1"},
                    {"status": "completed", "title": "Krok 2"},
                ],
            }
        )
        is None
    )

    # Single-step completed task matching an existing playbook increments success_count
    # without auto-creating noisy playbooks for unrelated 1-step commands.
    bumped = svc.learn_from_completed_task(
        {
            "status": "completed",
            "command": "zbuduj frontend aplikacji desktop",
            "steps": [{"status": "completed", "title": "Build", "tool_name": "terminal.run_allowed"}],
        }
    )
    assert bumped is not None
    assert bumped["id"] == pb2["id"]
    assert bumped["success_count"] == 3
    assert (
        svc.learn_from_completed_task(
            {
                "status": "completed",
                "command": "jakas jednorazowa komenda bez playbooka",
                "steps": [{"status": "completed", "title": "Krok 1"}],
            }
        )
        is None
    )

    # Explicit user correction helper saves/updates playbook and still blocks secrets.
    corrected = svc.learn_from_user_correction(
        trigger_pattern="uruchom testy backendu Python",
        corrected_steps=["Uruchom backend/.venv/bin/pytest -q --tb=short"],
        error_to_avoid="Nie uruchamiaj pytest z katalogu głównego bez cwd=backend",
    )
    assert corrected["id"] == pb1["id"]
    assert corrected["success_count"] == 3
    assert "cwd=backend" in corrected["avoid_errors"]
    with pytest.raises(PlaybookValidationError):
        svc.learn_from_user_correction(
            trigger_pattern="testy",
            corrected_steps=["użyj ghp_SecretCorrectionToken0123456789"],
            error_to_avoid="",
        )

    # Delete & missing error
    res = svc.delete_playbook(pb2["id"])
    assert res == {"deleted": True, "id": pb2["id"]}
    with pytest.raises(PlaybookNotFoundError):
        svc.get_playbook(pb2["id"])
    with pytest.raises(PlaybookNotFoundError):
        svc.delete_playbook("non-existent-id")


# ---------------------------------------------------------------------------
# 4. R1 Playbook Tools through ToolRegistry & PermissionManager
# ---------------------------------------------------------------------------


def test_playbook_r1_tools_via_tool_registry_and_permission_manager(tmp_path: Path) -> None:
    store, _svc, registry, pm, ctx = _make_env(tmp_path)
    store.create_task(
        task_id="t-pb-tools", session_id=None, command="playbooks", title="PB", task_type="pb", status="running"
    )

    for tool_name in ("memory.save_playbook", "memory.list_playbooks", "memory.delete_playbook"):
        assert registry.get(tool_name).risk_level == RiskLevel.R1

    # R1 auto-allow ON -> save, list, delete execute cleanly and pass independent verifiers.
    save_auth = pm.evaluate_and_authorize(
        tool_name="memory.save_playbook",
        raw_args={
            "trigger_pattern": "wyczyść i przetestuj projekt",
            "steps": ["Sprawdź git status", "Uruchom pytest"],
            "avoid_errors": "Nie używaj git clean",
        },
        ctx=ctx,
        task_id="t-pb-tools",
        step_id="s-save",
    )
    assert save_auth.decision == PermissionDecisionKind.ALLOW
    assert save_auth.auth_token is not None
    save_out = registry.execute(
        save_auth.spec,
        save_auth.parsed_args,
        ctx,
        auth_token=save_auth.auth_token,
        verify_token=pm.verify_and_burn_token,
    )
    pb_id = save_out["playbook"]["id"]

    list_auth = pm.evaluate_and_authorize(
        tool_name="memory.list_playbooks",
        raw_args={"query": "przetestuj projekt"},
        ctx=ctx,
        task_id="t-pb-tools",
        step_id="s-list",
    )
    assert list_auth.decision == PermissionDecisionKind.ALLOW
    assert list_auth.auth_token is not None
    list_out = registry.execute(
        list_auth.spec,
        list_auth.parsed_args,
        ctx,
        auth_token=list_auth.auth_token,
        verify_token=pm.verify_and_burn_token,
    )
    assert list_out["total"] == 1
    assert list_out["playbooks"][0]["id"] == pb_id

    # R1 auto-allow OFF -> delete requires explicit user approval!
    pm.set_r1_auto_allow(False)
    del_auth = pm.evaluate_and_authorize(
        tool_name="memory.delete_playbook",
        raw_args={"playbook_id": pb_id},
        ctx=ctx,
        task_id="t-pb-tools",
        step_id="s-del",
    )
    assert del_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert del_auth.approval_request is not None
    pm.decide_approval(del_auth.approval_request["id"], approved=True)
    del_token = pm.consume_approval_and_issue_token(
        del_auth.approval_request["id"],
        task_id="t-pb-tools",
        step_id="s-del",
        spec=del_auth.spec,
        parsed_args=del_auth.parsed_args,
    )
    del_out = registry.execute(
        del_auth.spec,
        del_auth.parsed_args,
        ctx,
        auth_token=del_token,
        verify_token=pm.verify_and_burn_token,
    )
    assert del_out["deleted"] is True

    # Extra fields rejected by Pydantic; unavailable when providers missing.
    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="memory.save_playbook",
            raw_args={"trigger_pattern": "x", "steps": ["a"], "bypass_approval": True},
            ctx=ctx,
            task_id="t-pb-tools",
            step_id="s-extra",
        )

    _s2, _svc2, _r2, pm2, ctx_unavail = _make_env(tmp_path / "no_pb", with_playbooks=False)
    with pytest.raises(ToolUnavailableError):
        pm2.evaluate_and_authorize(
            tool_name="memory.list_playbooks",
            raw_args={},
            ctx=ctx_unavail,
            task_id="t-pb-tools",
            step_id="s-unavail",
        )


# ---------------------------------------------------------------------------
# 5. Router Advisory Hint Injection & PermissionManager Non-Bypass Guarantee
# ---------------------------------------------------------------------------


def test_router_injects_advisory_playbook_hints_and_enforces_r2_r3_r4(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    provider = _make_mock_ollama(
        reply_map={
            "usuń starą notatkę raport.txt według procedury": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "notes.delete",
                    "arguments": {"filename": "raport.txt"},
                }
            ),
        },
        captured_requests=captured,
    )

    with _make_client(tmp_path, ai_provider=provider) as client:
        # 1. Save a playbook via REST API.
        created = client.post(
            "/api/v1/memory/playbooks",
            json={
                "trigger_pattern": "usuń starą notatkę raport.txt",
                "steps": ["Wywołaj notes.delete dla raport.txt"],
                "avoid_errors": "Upewnij się że plik ma rozszerzenie .txt",
            },
            headers=AUTH_HEADERS,
        )
        assert created.status_code == 201

        # 2. Route matching command -> Ollama system prompt receives compact advisory playbook hint
        # BEFORE 'Katalog narzędzi (JSON):\n', keeping embedded JSON catalog cleanly parseable!
        route_resp = client.post(
            "/api/v1/commands/route",
            json={"command": "usuń starą notatkę raport.txt według procedury"},
            headers=AUTH_HEADERS,
        )
        assert route_resp.status_code == 200
        assert route_resp.json()["tool_name"] == "notes.delete"
        assert len(captured) == 1
        sys_prompt = captured[0]["systemInstruction"]["parts"][0]["text"]
        assert "Playbooki (doradcze, nie omijają R0-R4):" in sys_prompt
        assert "raport.txt" in sys_prompt
        catalog_tail = sys_prompt.split("Katalog narzędzi (JSON):\n", 1)[1]
        assert isinstance(json.loads(catalog_tail), list)

        # 3. Playbook is strictly ADVISORY — R3 notes.delete STILL requires explicit approval,
        # and R4 browser SSRF / sensitive UI Automation are STILL unconditionally blocked!
        pm: PermissionManager = client.app.state.permission_manager
        ctx = client.app.state.tool_context
        client.app.state.store.create_task(
            task_id="t-adv", session_id=None, command="adv", title="Adv", task_type="pb", status="running"
        )
        r3_auth = pm.evaluate_and_authorize(
            tool_name="notes.delete",
            raw_args={"filename": "raport.txt"},
            ctx=ctx,
            task_id="t-adv",
            step_id="s-r3",
        )
        assert r3_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
        assert r3_auth.approval_request is not None
        assert r3_auth.approval_request["risk_level"] == "R3"

        with pytest.raises(PermissionDeniedError, match="R4"):
            pm.evaluate_and_authorize(
                tool_name="browser.agent",
                raw_args={"action": "read_page", "url": "http://127.0.0.1:8765/api/v1/status"},
                ctx=ctx,
                task_id="t-adv",
                step_id="s-r4",
            )


# ---------------------------------------------------------------------------
# 6. REST API CRUD, Security (Auth/CSRF/Host) & Router Prompt Budget
# ---------------------------------------------------------------------------


def test_playbooks_rest_api_crud_auth_csrf_and_prompt_budget(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Auth required on all playbook endpoints.
        assert client.get("/api/v1/memory/playbooks").status_code == 401
        assert client.post(
            "/api/v1/memory/playbooks",
            json={"trigger_pattern": "test", "steps": ["krok 1"]},
        ).status_code == 401
        assert client.delete("/api/v1/memory/playbooks/abc").status_code == 401

        # Cross-origin CSRF attempt rejected with 403.
        csrf_resp = client.post(
            "/api/v1/memory/playbooks",
            json={"trigger_pattern": "csrf test", "steps": ["krok 1"]},
            headers={**AUTH_HEADERS, "Origin": "https://evil.example"},
        )
        assert csrf_resp.status_code == 403

        # Empty initial list matches exact contract.
        r_empty = client.get("/api/v1/memory/playbooks", headers=AUTH_HEADERS)
        assert r_empty.status_code == 200
        assert r_empty.json() == {"playbooks": [], "total": 0}

        # Create playbook via POST -> 201 with exact PlaybookItem contract.
        r_create = client.post(
            "/api/v1/memory/playbooks",
            json={
                "trigger_pattern": "przygotuj środowisko pytest",
                "steps": ["Utwórz .venv", "Zainstaluj zależności", "Uruchom pytest"],
                "avoid_errors": "Nie używaj PowerShell .ps1 przy Restricted",
            },
            headers=AUTH_HEADERS,
        )
        assert r_create.status_code == 201
        pb = r_create.json()
        assert set(pb.keys()) == {
            "id",
            "trigger_pattern",
            "steps",
            "avoid_errors",
            "success_count",
            "created_at",
            "updated_at",
        }
        assert pb["success_count"] == 1
        assert len(pb["steps"]) == 3

        # GET lists created playbook.
        r_list = client.get("/api/v1/memory/playbooks", headers=AUTH_HEADERS)
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["total"] == 1
        assert body["playbooks"][0]["id"] == pb["id"]

        # DELETE removes playbook; second DELETE returns 404.
        r_del = client.delete(f"/api/v1/memory/playbooks/{pb['id']}", headers=AUTH_HEADERS)
        assert r_del.status_code == 200
        assert r_del.json() == {"deleted": True, "id": pb["id"]}

        r_del_404 = client.delete(f"/api/v1/memory/playbooks/{pb['id']}", headers=AUTH_HEADERS)
        assert r_del_404.status_code == 404

        # Router prompt budget with the Top-K catalog that is really sent for a command.
        registry = client.app.state.tool_registry
        ctx = client.app.state.tool_context
        full_json = registry.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
        compact_json = registry.export_router_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
        prompt = build_intent_system_prompt(registry, ctx, user_command="wpisz tekst w notatniku i zapisz plik")
        assert len(prompt) <= 3500, f"Router prompt exceeded 3500 target: {len(prompt)}"
        assert len(compact_json) < len(full_json) * 0.55

        # LLM normalization for memory.save_playbook works cleanly.
        norm_out = evaluate_llm_intent(
            json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "memory.save_playbook",
                    "arguments": {
                        "trigger": "uruchom build frontendu",
                        "steps": ["npm.cmd run build"],
                        "avoid": "Nie używaj npm.ps1",
                    },
                }
            ),
            "zapisz playbook builda",
            registry,
            ctx,
        )
        assert norm_out.status == "tool_plan"
        assert norm_out.plan is not None
        assert norm_out.plan.steps[0].tool_args["trigger_pattern"] == "uruchom build frontendu"
        assert norm_out.plan.steps[0].tool_args["avoid_errors"] == "Nie używaj npm.ps1"

        # assert_no_playbook_secrets sanity check.
        assert_no_playbook_secrets(
            trigger_pattern="bezpieczny wzorzec",
            steps=["Krok 1", "Krok 2"],
            avoid_errors="Brak błędów",
        )


def test_multistep_task_completion_auto_learns_playbook(tmp_path: Path) -> None:
    import time

    ws_dir = tmp_path / "workspace"
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "raport.txt").write_text("Podsumowanie fazy 3 bez sekretów.\n", encoding="utf-8")

    with _make_client(tmp_path) as client:
        cmd = "znajdź i odczytaj plik w workspace: raport.txt"

        def _run_and_wait() -> dict[str, Any]:
            created = client.post(
                "/api/v1/tasks",
                json={"command": cmd},
                headers=AUTH_HEADERS,
            )
            assert created.status_code == 201
            task_id = created.json()["task"]["id"]
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                snap = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS).json()["task"]
                if snap["status"] in {"completed", "failed", "cancelled"}:
                    worker = client.app.state.task_manager._threads.get(task_id)
                    if worker is not None:
                        worker.join(timeout=5.0)
                    return snap
                time.sleep(0.02)
            raise AssertionError("Timed out waiting for multi-step task completion")

        first = _run_and_wait()
        assert first["status"] == "completed"
        assert len(first["steps"]) == 2

        listed = client.get("/api/v1/memory/playbooks", headers=AUTH_HEADERS).json()
        assert listed["total"] == 1
        pb = listed["playbooks"][0]
        assert pb["trigger_pattern"] == cmd
        assert len(pb["steps"]) == 2
        assert pb["success_count"] == 1

        # Running the same multi-step task a second time increments success_count cleanly.
        second = _run_and_wait()
        assert second["status"] == "completed"
        listed2 = client.get("/api/v1/memory/playbooks", headers=AUTH_HEADERS).json()
        assert listed2["total"] == 1
        assert listed2["playbooks"][0]["id"] == pb["id"]
        assert listed2["playbooks"][0]["success_count"] == 2

