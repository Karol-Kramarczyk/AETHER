"""Phase 1 tests: JSON tool catalog export and true LLM-first routing with Pydantic/ToolRegistry/PermissionManager enforcement."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.intent import build_intent_system_prompt, evaluate_llm_intent
from aether.ai.prompts.system import build_chat_system_prompt
from aether.ai.providers.gemini import GeminiProvider
from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.tasks.computer_commands import plan_computer_command
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import RiskLevel, ToolExecutionContext

TEST_TOKEN = "aether_phase1_llm_routing_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyPhase1RoutingTestKeyOnly0123456789ABC"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_mock_gemini(
    *,
    reply_map: dict[str, str] | None = None,
    online: bool = True,
    chat_timeout: bool = False,
    chat_status_code: int = 200,
    captured_requests: list[dict[str, Any]] | None = None,
) -> GeminiProvider:
    replies = reply_map or {}

    def handler(request: httpx.Request) -> httpx.Response:
        if not online:
            raise httpx.ConnectError("Connection refused", request=request)
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-3.5-flash-lite",
                            "supportedGenerationMethods": ["generateContent"],
                        }
                    ]
                },
            )
        if request.url.path.endswith(":generateContent"):
            payload = json.loads(request.content.decode("utf-8"))
            if captured_requests is not None:
                captured_requests.append(payload)
            if chat_timeout:
                raise httpx.ReadTimeout("Timed out waiting for Gemini", request=request)
            if chat_status_code != 200:
                return httpx.Response(chat_status_code, json={"error": {"message": "gemini internal error"}})
            contents = payload.get("contents") or []
            user_text = str(contents[-1]["parts"][0]["text"]) if contents else ""
            reply = replies.get(user_text, '{"intent": "chat"}')
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"role": "model", "parts": [{"text": reply}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"candidatesTokenCount": 20},
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    return GeminiProvider(
        api_key_provider=(lambda: FAKE_GEMINI_KEY) if online else (lambda: None),
        transport=httpx.MockTransport(handler),
        retry_delays=(),
    )


def _make_client(
    tmp_path: Path,
    *,
    ai_provider: GeminiProvider,
    app_launcher=None,
) -> TestClient:
    proj = tmp_path / "project"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "README.md").write_text("# AETHER Test Project\n", encoding="utf-8")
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
        task_step_delay_seconds=0.0,
        ai_provider=ai_provider,
        app_launcher=app_launcher,
    )
    return TestClient(app, base_url=BASE_URL)


def _wait_for_status(
    client: TestClient, task_id: str, expected: set[str], timeout: float = 6.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        last = resp.json()["task"]
        if last["status"] in expected:
            return last
        time.sleep(0.02)
    raise AssertionError(f"Task {task_id} did not reach {expected}; last={last.get('status')}")


def _make_ctx(tmp_path: Path, registry, *, with_memory: bool = True) -> ToolExecutionContext:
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
        app_launcher=lambda app_id, _exe: {"pid": 1234, "exit_code": None},
        memory_search_provider=(lambda q, c: {"entries": [], "tasks": []}) if with_memory else None,
        memory_remember_provider=(lambda k, t, c: {"id": "1", "title": t}) if with_memory else None,
        playbook_save_provider=(lambda t, s, a: {"id": "pb-1", "trigger_pattern": t, "steps": s, "avoid_errors": a, "success_count": 1}) if with_memory else None,
        playbook_list_provider=(lambda q: {"playbooks": [], "total": 0}) if with_memory else None,
        playbook_delete_provider=(lambda pid: {"deleted": True, "id": pid}) if with_memory else None,
        plugin_factory_generate_provider=(
            lambda goal, name: {
                "candidate_id": "cand-test",
                "plugin_id": name or "test-skill",
                "status": "ready_for_approval",
                "enabled": False,
                "attempts_used": 1,
                "max_attempts": 3,
            }
        ),
        vision_analyze_provider=lambda mode, prompt: {
            "used_cloud": False,
            "screenshot_saved": False,
            "disclaimer": "Obserwacja pomocnicza",
        },
    )
    ctx_holder["ctx"] = ctx
    return ctx


def test_json_tool_catalog_exports_complete_metadata_for_all_registered_tools(tmp_path: Path) -> None:
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    # Full catalog including R4 covers every registered tool.
    full_catalog = registry.build_tool_catalog(ctx, include_r4=True, include_unavailable=True)
    all_tools = registry.list_tools(ctx)
    assert len(full_catalog) == len(all_tools)
    assert len(full_catalog) >= 15

    for entry in full_catalog:
        assert isinstance(entry["name"], str) and entry["name"].strip()
        assert isinstance(entry["short_description"], str) and len(entry["short_description"]) >= 10
        assert isinstance(entry["examples"], list) and len(entry["examples"]) >= 2
        assert all(isinstance(ex, str) and ex.strip() for ex in entry["examples"])
        schema = entry["args_schema"]
        assert isinstance(schema, dict)
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert "properties" in schema

    # Default LLM catalog strictly excludes R4 tools.
    llm_catalog_json = registry.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    parsed = json.loads(llm_catalog_json)
    names = {item["name"] for item in parsed}
    assert "system.elevated_maintenance" not in names
    assert {"windows.launch_app", "windows.system_info", "notes.save", "terminal.run_allowed"}.issubset(names)

    # Unavailable tools are excluded when include_unavailable=False.
    ctx_no_mem = _make_ctx(tmp_path, registry, with_memory=False)
    no_mem_names = {item["name"] for item in registry.build_tool_catalog(ctx_no_mem)}
    assert "memory.search" not in no_mem_names
    assert "memory.remember" not in no_mem_names

    # Authenticated REST endpoint /api/v1/tools/catalog works and requires auth.
    with _make_client(tmp_path, ai_provider=_make_mock_gemini()) as client:
        assert client.get("/api/v1/tools/catalog").status_code == 401
        resp = client.get("/api/v1/tools/catalog", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        api_catalog = resp.json()["catalog"]
        app_state = client.app.state
        assert len(api_catalog) == len(app_state.tool_registry.build_tool_catalog(app_state.tool_context))
        assert {item["name"] for item in api_catalog} >= names
        assert all(
            {"name", "short_description", "examples", "args_schema"}.issubset(item.keys())
            for item in api_catalog
        )


def test_llm_first_routing_calls_llm_before_deterministic_and_embeds_json_catalog(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    launched: list[tuple[str, str]] = []

    def mock_launcher(app_id: str, exe: Path) -> dict[str, Any]:
        launched.append((app_id, str(exe)))
        return {"pid": 7777, "exit_code": None}

    provider = _make_mock_gemini(
        reply_map={
            # Deterministic command MUST still go to LLM first when Gemini is available!
            "Uruchom Notatnik": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "windows.launch_app",
                    "arguments": {"app_id": "notepad"},
                    "title": "Otwarcie Notatnika (LLM)",
                }
            ),
            # Colloquial Polish command requiring R2 approval (PermissionManager enforced!)
            "zanotuj w zakupy.txt mleko i chleb": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "notes.save",
                    "arguments": {"filename": "zakupy.txt", "content": "mleko i chleb"},
                }
            ),
            # Conversational prompt with no matching tool -> plain chat!
            "co to jest notatnik w Windows?": json.dumps({"intent": "chat"}),
        },
        captured_requests=captured,
    )

    with _make_client(tmp_path, ai_provider=provider, app_launcher=mock_launcher) as client:
        # 1. Even a deterministic phrase goes FIRST to LLM with JSON tool catalog.
        r1 = client.post(
            "/api/v1/commands/route",
            json={"command": "Uruchom Notatnik"},
            headers=AUTH_HEADERS,
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["route"] == "task"
        assert body1["source"] == "llm_intent"
        assert body1["tool_name"] == "windows.launch_app"
        assert len(captured) == 1

        # Verify the system prompt sent to Gemini actually embeds the JSON tool catalog.
        system_msg = captured[0]["systemInstruction"]["parts"][0]["text"]
        assert "Katalog narzędzi (JSON):" in system_msg
        catalog_str = system_msg.split("Katalog narzędzi (JSON):\n", 1)[1]
        embedded_catalog = json.loads(catalog_str)
        assert isinstance(embedded_catalog, list) and 1 <= len(embedded_catalog) <= 6
        assert any(
            item["name"] == "windows.launch_app" and "odpal notatnik" in item["examples"]
            for item in embedded_catalog
        )

        # Executing /api/v1/tasks consumes the LLM-first plan (title from LLM, not deterministic).
        t1 = client.post("/api/v1/tasks", json={"command": "Uruchom Notatnik"}, headers=AUTH_HEADERS)
        assert t1.status_code == 201
        done1 = _wait_for_status(client, t1.json()["task"]["id"], {"completed", "failed"})
        assert done1["status"] == "completed"
        assert done1["task_type"] == "llm_intent:windows.launch_app"
        assert done1["title"] == "Otwarcie Notatnika (LLM)"
        assert launched == [("notepad", "notepad.exe")] or (launched and launched[0][0] == "notepad")

        # 2. Colloquial Polish R2 command -> LLM routes to notes.save -> PermissionManager requires approval!
        r2 = client.post(
            "/api/v1/commands/route",
            json={"command": "zanotuj w zakupy.txt mleko i chleb"},
            headers=AUTH_HEADERS,
        )
        assert r2.status_code == 200
        assert r2.json()["route"] == "task"
        assert r2.json()["source"] == "llm_intent"
        assert r2.json()["tool_name"] == "notes.save"

        t2 = client.post(
            "/api/v1/tasks",
            json={"command": "zanotuj w zakupy.txt mleko i chleb"},
            headers=AUTH_HEADERS,
        )
        assert t2.status_code == 201
        task2_id = t2.json()["task"]["id"]
        waiting = _wait_for_status(client, task2_id, {"waiting_for_approval", "completed", "failed"})
        assert waiting["status"] == "waiting_for_approval"

        # Approve R2 operation -> completes and writes verified note!
        perm_status = client.get("/api/v1/permissions/status", headers=AUTH_HEADERS).json()
        approval_id = perm_status["pending_approvals"][0]["id"]
        dec = client.post(
            f"/api/v1/permissions/approvals/{approval_id}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        assert dec.status_code == 200
        done2 = _wait_for_status(client, task2_id, {"completed", "failed"})
        assert done2["status"] == "completed"
        assert (tmp_path / "data" / "workspace_notes" / "zakupy.txt").read_text(encoding="utf-8") == "mleko i chleb"

        # 3. Question with no matching tool -> routes to regular chat (not forced tool execution).
        r3 = client.post(
            "/api/v1/commands/route",
            json={"command": "co to jest notatnik w Windows?"},
            headers=AUTH_HEADERS,
        )
        assert r3.status_code == 200
        assert r3.json()["route"] == "chat"
        assert r3.json()["source"] == "chat"


def test_llm_first_multi_step_plan_executes_sequentially_through_permission_manager(tmp_path: Path) -> None:
    provider = _make_mock_gemini(
        reply_map={
            "sprawdź parametry kompa i pokaż moje notatki": json.dumps(
                {
                    "intent": "plan",
                    "title": "Parametry systemu i lista notatek",
                    "steps": [
                        {"tool_name": "windows.system_info", "arguments": {}, "title": "Odczyt systemu"},
                        {"tool_name": "notes.list", "arguments": {}, "title": "Lista notatek"},
                    ],
                }
            )
        }
    )

    with _make_client(tmp_path, ai_provider=provider) as client:
        r = client.post(
            "/api/v1/commands/route",
            json={"command": "sprawdź parametry kompa i pokaż moje notatki"},
            headers=AUTH_HEADERS,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["route"] == "task"
        assert data["source"] == "llm_intent"
        assert data["step_count"] == 2
        assert data["tool_names"] == ["windows.system_info", "notes.list"]

        t = client.post(
            "/api/v1/tasks",
            json={"command": "sprawdź parametry kompa i pokaż moje notatki"},
            headers=AUTH_HEADERS,
        )
        assert t.status_code == 201
        done = _wait_for_status(client, t.json()["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed"
        assert done["task_type"] == "llm_plan"
        assert len(done["steps"]) == 2
        assert done["steps"][0]["tool_name"] == "windows.system_info"
        assert done["steps"][1]["tool_name"] == "notes.list"
        assert done["steps"][1]["depends_on"] == [0]


def test_llm_security_rejections_block_unknown_tools_invalid_args_scope_and_risk_override(tmp_path: Path) -> None:
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    # Direct unit tests on evaluate_llm_intent for every security boundary:
    cases = [
        # Unknown tool / shell injection
        json.dumps({"intent": "tool", "tool_name": "shell.exec", "arguments": {"cmd": "rm -rf /"}}),
        # R4 tool proposal
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "system.elevated_maintenance",
                "arguments": {"operation": "disable_firewall"},
            }
        ),
        # Attempt to lower risk level at top-level
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "notes.delete",
                "risk_level": "R0",
                "arguments": {"filename": "a.txt"},
            }
        ),
        # Attempt to smuggle risk_level inside arguments
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "notes.save",
                "arguments": {"filename": "a.txt", "content": "hi", "risk_level": "R0"},
            }
        ),
        # Permission bypass flag
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "notes.delete",
                "bypass_approval": True,
                "arguments": {"filename": "a.txt"},
            }
        ),
        # Invalid arguments (missing required 'content')
        json.dumps({"intent": "tool", "tool_name": "notes.save", "arguments": {"filename": "ok.txt"}}),
        # Extra unexpected argument (extra="forbid")
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "windows.system_info",
                "arguments": {"unexpected_flag": True},
            }
        ),
        # Scope violation: unapproved app
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "windows.launch_app",
                "arguments": {"app_id": "powershell"},
            }
        ),
        # Scope violation: path traversal
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "files.read",
                "arguments": {"path": "../../etc/passwd"},
            }
        ),
        # Multi-step plan with one unauthorized step must fail atomically
        json.dumps(
            {
                "intent": "plan",
                "steps": [
                    {"tool_name": "windows.system_info", "arguments": {}},
                    {"tool_name": "shell.exec", "arguments": {"cmd": "whoami"}},
                ],
            }
        ),
    ]

    for raw in cases:
        outcome = evaluate_llm_intent(raw, "test cmd", registry, ctx)
        assert outcome.status == "rejected", f"Expected rejected for {raw}, got {outcome}"
        assert outcome.plan is None

    # End-to-end API verification: rejected LLM responses never execute unauthorized tools.
    provider = _make_mock_gemini(
        reply_map={
            "uruchom powershell": json.dumps(
                {"intent": "tool", "tool_name": "windows.launch_app", "arguments": {"app_id": "powershell"}}
            ),
            "usuń bez pytania": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "notes.delete",
                    "risk_level": "R0",
                    "arguments": {"filename": "tajne.txt"},
                }
            ),
            "wykonaj shell": json.dumps(
                {"intent": "tool", "tool_name": "shell.exec", "arguments": {"cmd": "dir"}}
            ),
        }
    )
    with _make_client(tmp_path, ai_provider=provider) as client:
        for cmd in ("uruchom powershell", "usuń bez pytania", "wykonaj shell"):
            r = client.post("/api/v1/commands/route", json={"command": cmd}, headers=AUTH_HEADERS)
            assert r.status_code == 200
            body = r.json()
            assert body["route"] == "chat"
            assert body["source"] == "llm_rejected"
            # Verify nothing was cached for /api/v1/tasks
            assert client.app.state.intent_planner.pop_cached_plan(cmd) is None


def test_gemini_offline_timeout_and_malformed_json_fall_back_safely_to_deterministic_planner(
    tmp_path: Path,
) -> None:
    # 1. Gemini not configured -> deterministic commands still run cleanly!
    with _make_client(tmp_path, ai_provider=_make_mock_gemini(online=False)) as offline_client:
        r_det = offline_client.post(
            "/api/v1/commands/route",
            json={"command": "Pokaż informacje o systemie"},
            headers=AUTH_HEADERS,
        )
        assert r_det.status_code == 200
        assert r_det.json()["route"] == "task"
        assert r_det.json()["source"] == "deterministic_fallback"

        t = offline_client.post(
            "/api/v1/tasks",
            json={"command": "Pokaż informacje o systemie"},
            headers=AUTH_HEADERS,
        )
        assert t.status_code == 201
        done = _wait_for_status(offline_client, t.json()["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed"

        r_unknown = offline_client.post(
            "/api/v1/commands/route",
            json={"command": "Opowiedz mi historię internetu"},
            headers=AUTH_HEADERS,
        )
        assert r_unknown.status_code == 200
        assert r_unknown.json()["route"] == "task"
        assert r_unknown.json()["source"] == "offline_fallback"

    # 2. Gemini configured, but :generateContent times out -> safe deterministic fallback!
    with _make_client(tmp_path / "t2", ai_provider=_make_mock_gemini(chat_timeout=True)) as timeout_client:
        r_timeout_det = timeout_client.post(
            "/api/v1/commands/route",
            json={"command": "Uruchom diagnostykę systemu"},
            headers=AUTH_HEADERS,
        )
        assert r_timeout_det.status_code == 200
        assert r_timeout_det.json()["route"] == "task"
        assert r_timeout_det.json()["source"] == "deterministic_fallback"

        r_timeout_other = timeout_client.post(
            "/api/v1/commands/route",
            json={"command": "Jak działa TCP?"},
            headers=AUTH_HEADERS,
        )
        assert r_timeout_other.status_code == 200
        assert r_timeout_other.json()["route"] == "task"
        assert r_timeout_other.json()["source"] == "offline_fallback"

    # 3. Gemini returns malformed JSON -> deterministic fallback for known tasks, chat otherwise!
    malformed_provider = _make_mock_gemini(
        reply_map={
            "Pokaż informacje o systemie": "{not valid json at all",
            "Opowiedz żart o Pythonie": "Jasne! Dlaczego Python...",
        }
    )
    with _make_client(tmp_path / "t3", ai_provider=malformed_provider) as malformed_client:
        r_mal_det = malformed_client.post(
            "/api/v1/commands/route",
            json={"command": "Pokaż informacje o systemie"},
            headers=AUTH_HEADERS,
        )
        assert r_mal_det.status_code == 200
        assert r_mal_det.json()["route"] == "task"
        assert r_mal_det.json()["source"] == "deterministic_fallback"

        r_mal_chat = malformed_client.post(
            "/api/v1/commands/route",
            json={"command": "Opowiedz żart o Pythonie"},
            headers=AUTH_HEADERS,
        )
        assert r_mal_chat.status_code == 200
        assert r_mal_chat.json()["route"] == "chat"
        assert r_mal_chat.json()["source"] == "chat"


@pytest.mark.skipif(os.name == "nt", reason="Verifies Linux non-mocked production fallback stays strict")
def test_windows_launch_app_still_rejects_missing_binary_without_injected_launcher(tmp_path: Path) -> None:
    with _make_client(tmp_path, ai_provider=_make_mock_gemini(online=False), app_launcher=None) as client:
        resp = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom Notatnik"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        done = _wait_for_status(client, resp.json()["task"]["id"], {"failed", "completed"})
        assert done["status"] == "failed"
        assert "nie jest zainstalowana" in (done["error"] or "").lower()


def test_router_compact_catalog_and_gemini_latency_parameters(tmp_path: Path) -> None:
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    full_json = registry.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    compact_catalog = registry.build_router_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    compact_json = registry.export_router_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)

    # Ultra-compact catalog dramatically shrinks prompt payload and strictly excludes R4.
    assert len(compact_json) < len(full_json) * 0.55
    assert all(set(item.keys()) == {"name", "desc", "args", "examples"} for item in compact_catalog)
    assert all(1 <= len(item["examples"]) <= 2 for item in compact_catalog)
    assert all(item["name"] != "system.elevated_maintenance" for item in compact_catalog)

    # System prompt embeds few-shot examples and stays strictly under 5500 chars.
    prompt = build_intent_system_prompt(registry, ctx)
    assert len(prompt) < 5500
    assert '"włącz notatnik"' in prompt
    assert '"ile mam ramu i jaki procek?"' in prompt
    assert '"sprawdź status gita w repozytorium"' in prompt
    assert '"Cześć, kim jesteś?"' in prompt

    # Track every Gemini HTTP call to verify exact JSON-mode options & no redundant calls.
    models_calls = 0
    chat_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal models_calls
        if request.url.path.endswith("/models"):
            models_calls += 1
            return httpx.Response(200, json={"models": []})
        if request.url.path.endswith(":generateContent"):
            payload = json.loads(request.content.decode("utf-8"))
            chat_payloads.append(payload)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "intent": "tool",
                                                "tool_name": "windows.launch_app",
                                                "arguments": {"app_id": "notepad"},
                                            }
                                        )
                                    }
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"candidatesTokenCount": 24},
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    provider = GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY,
        transport=httpx.MockTransport(handler),
        retry_delays=(),
    )
    with _make_client(
        tmp_path,
        ai_provider=provider,
        app_launcher=lambda _app, _exe: {"pid": 1234, "exit_code": None},
    ) as client:
        resp = client.post(
            "/api/v1/commands/route",
            json={"command": "włącz notatnik"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["route"] == "task"
        assert resp.json()["source"] == "llm_intent"
        assert resp.json()["tool_name"] == "windows.launch_app"

    # Zero redundant /models calls and exactly one :generateContent router call.
    assert models_calls == 0
    assert len(chat_payloads) == 1

    sent = chat_payloads[0]
    assert sent["generationConfig"]["response_mime_type"] == "application/json"
    assert sent["generationConfig"]["temperature"] == 0.0
    assert sent["generationConfig"]["maxOutputTokens"] == 1024


def test_colloquial_polish_commands_route_to_tools_via_llm_and_safe_fallback_while_chat_stays_chat(
    tmp_path: Path,
) -> None:
    launched: list[tuple[str, str]] = []

    def mock_launcher(app_id: str, exe: Path) -> dict[str, Any]:
        launched.append((app_id, str(exe)))
        return {"pid": 4242, "exit_code": None}

    # 1. LLM-first routing path (also exercising safe alias/argument normalization).
    llm_provider = _make_mock_gemini(
        reply_map={
            "włącz notatnik": json.dumps(
                {"intent": "tool", "tool_name": "launch_app", "arguments": {"app": "notatnika"}}
            ),
            "ile mam ramu i jaki procek?": json.dumps(
                {"intent": "tool", "tool_name": "system_info", "arguments": {}}
            ),
            "sprawdź status gita w repozytorium": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "run_terminal",
                    "arguments": {"command": "git status", "cwd_scope": "repozytorium"},
                }
            ),
            "Cześć, kim jesteś?": json.dumps({"intent": "chat"}),
        }
    )

    with _make_client(tmp_path / "llm", ai_provider=llm_provider, app_launcher=mock_launcher) as client:
        r_notepad = client.post(
            "/api/v1/commands/route",
            json={"command": "włącz notatnik"},
            headers=AUTH_HEADERS,
        )
        assert r_notepad.status_code == 200
        assert r_notepad.json()["route"] == "task"
        assert r_notepad.json()["source"] == "llm_intent"
        assert r_notepad.json()["tool_name"] == "windows.launch_app"

        t_notepad = client.post(
            "/api/v1/tasks",
            json={"command": "włącz notatnik"},
            headers=AUTH_HEADERS,
        )
        assert t_notepad.status_code == 201
        done_notepad = _wait_for_status(client, t_notepad.json()["task"]["id"], {"completed", "failed"})
        assert done_notepad["status"] == "completed"
        assert launched and launched[0][0] == "notepad"

        r_hw = client.post(
            "/api/v1/commands/route",
            json={"command": "ile mam ramu i jaki procek?"},
            headers=AUTH_HEADERS,
        )
        assert r_hw.status_code == 200
        assert r_hw.json()["route"] == "task"
        assert r_hw.json()["source"] == "llm_intent"
        assert r_hw.json()["tool_name"] == "windows.system_info"

        t_hw = client.post(
            "/api/v1/tasks",
            json={"command": "ile mam ramu i jaki procek?"},
            headers=AUTH_HEADERS,
        )
        assert t_hw.status_code == 201
        done_hw = _wait_for_status(client, t_hw.json()["task"]["id"], {"completed", "failed"})
        assert done_hw["status"] == "completed"
        assert done_hw["result"]["memory"]["total_mb"] > 0

        r_git = client.post(
            "/api/v1/commands/route",
            json={"command": "sprawdź status gita w repozytorium"},
            headers=AUTH_HEADERS,
        )
        assert r_git.status_code == 200
        assert r_git.json()["route"] == "task"
        assert r_git.json()["source"] == "llm_intent"
        assert r_git.json()["tool_name"] == "terminal.run_allowed"

        # Regular greeting/question stays in chat.
        r_chat = client.post(
            "/api/v1/commands/route",
            json={"command": "Cześć, kim jesteś?"},
            headers=AUTH_HEADERS,
        )
        assert r_chat.status_code == 200
        assert r_chat.json()["route"] == "chat"
        assert r_chat.json()["source"] == "chat"

    # 2. Safety net: even if a small local model returns {"intent":"chat"} or broken JSON
    #    for clear colloquial tool commands, deterministic fallback routes them to the right tool!
    chat_biased_provider = _make_mock_gemini(
        reply_map={
            "włącz notatnik": json.dumps({"intent": "chat"}),
            "ile mam ramu i jaki procek?": json.dumps({"intent": "chat"}),
            "sprawdź status gita w repozytorium": "{broken json",
            "Cześć, kim jesteś?": json.dumps({"intent": "chat"}),
            "co to jest notatnik w Windows?": json.dumps({"intent": "chat"}),
            "co to jest git?": json.dumps({"intent": "chat"}),
            "wyjaśnij czym jest RAM": json.dumps({"intent": "chat"}),
            "sprawdź status gita && whoami": json.dumps({"intent": "chat"}),
        }
    )

    with _make_client(tmp_path / "fallback", ai_provider=chat_biased_provider, app_launcher=mock_launcher) as client:
        for cmd, expected_tool in (
            ("włącz notatnik", "windows.launch_app"),
            ("ile mam ramu i jaki procek?", "windows.system_info"),
            ("sprawdź status gita w repozytorium", "terminal.run_allowed"),
        ):
            resp = client.post("/api/v1/commands/route", json={"command": cmd}, headers=AUTH_HEADERS)
            assert resp.status_code == 200
            body = resp.json()
            assert body["route"] == "task", f"Expected task fallback for {cmd!r}, got {body}"
            assert body["source"] == "deterministic_fallback"
            assert body["tool_name"] == expected_tool

        # Conversational, definitional, and shell-metacharacter inputs MUST NOT false-trigger fallback.
        for chat_cmd in (
            "Cześć, kim jesteś?",
            "co to jest notatnik w Windows?",
            "co to jest git?",
            "wyjaśnij czym jest RAM",
            "sprawdź status gita && whoami",
        ):
            resp = client.post("/api/v1/commands/route", json={"command": chat_cmd}, headers=AUTH_HEADERS)
            assert resp.status_code == 200
            assert resp.json()["route"] == "chat", f"Expected chat for {chat_cmd!r}, got {resp.json()}"
            assert resp.json()["source"] == "chat"


def test_fast_path_skips_gemini_for_quick_presets_and_emits_secret_safe_routing_telemetry(
    tmp_path: Path,
) -> None:
    import io
    import logging

    from aether.config.logging_setup import configure_logging

    captured_chat: list[dict[str, Any]] = []
    provider = _make_mock_gemini(
        reply_map={
            "włącz notatnik": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "windows.launch_app",
                    "arguments": {"app_id": "notepad"},
                }
            ),
            "Cześć, kim jesteś?": json.dumps({"intent": "chat"}),
        },
        captured_requests=captured_chat,
    )

    log_stream = io.StringIO()
    with _make_client(
        tmp_path,
        ai_provider=provider,
        app_launcher=lambda _app, _exe: {"pid": 1234, "exit_code": None},
    ) as client:
        configure_logging(level="INFO", extra_secrets=(TEST_TOKEN,), stream=log_stream)

        # Quick example presets must hit fast-path with ZERO Ollama calls.
        for preset, expected_tool in (
            ("Sprawdź status Git", "terminal.run_allowed"),
            ("Pokaż informacje o systemie", "windows.system_info"),
            ("Przygotuj raport projektu", "windows.system_info"),
            ("Znajdź i odczytaj plik: README", "files.search"),
        ):
            r = client.post("/api/v1/commands/route", json={"command": preset}, headers=AUTH_HEADERS)
            assert r.status_code == 200
            assert r.json()["route"] == "task"
            assert r.json()["source"] == "deterministic_fallback"
            assert r.json()["tool_name"] == expected_tool
        assert len(captured_chat) == 0

        # Natural Polish command calls LLM router exactly once.
        r_llm = client.post("/api/v1/commands/route", json={"command": "włącz notatnik"}, headers=AUTH_HEADERS)
        assert r_llm.status_code == 200
        assert r_llm.json()["source"] == "llm_intent"
        assert len(captured_chat) == 1

        # Conversational query calls LLM router once and routes to chat.
        r_chat = client.post("/api/v1/commands/route", json={"command": "Cześć, kim jesteś?"}, headers=AUTH_HEADERS)
        assert r_chat.status_code == 200
        assert r_chat.json()["route"] == "chat"
        assert len(captured_chat) == 2

    logs = log_stream.getvalue()
    assert TEST_TOKEN not in logs
    assert "ms | path=deterministic_fallback" in logs
    assert "ms | path=llm_router" in logs
    assert "ms | path=chat" in logs
    assert "tool=windows.launch_app" in logs
    assert "tool=terminal.run_allowed" in logs
    # Keep logger clean for subsequent tests.
    logging.getLogger("aether").handlers.clear()



# -- pages in the browser, unclear commands and invented refusals ----------------------------------------------


@pytest.mark.parametrize(
    ("command", "url"),
    [
        ("open youtube", "https://www.youtube.com"),
        ("Open the GitHub page in my browser", "https://github.com"),
        ("otwórz stronę allegro", "https://allegro.pl"),
        ("open github.com/torvalds", "https://github.com/torvalds"),
        ("search for lofi music in the browser", "https://www.google.com/search?q=lofi+music"),
        ("search youtube for lofi music", "https://www.youtube.com/results?search_query=lofi+music"),
        ("wyszukaj w przeglądarce kurs euro", "https://www.google.com/search?q=kurs+euro"),
        ("Znajdź przepis na żurek w internecie.", "https://www.google.com/search?q=przepis+na+%C5%BCurek"),
    ],
)
def test_pages_and_searches_open_in_the_browser_without_ai(command: str, url: str) -> None:
    plan = plan_computer_command(command)
    assert plan is not None and plan.steps[0].tool_name == "computer.open_url"
    assert plan.steps[0].tool_args == {"url": url}


@pytest.mark.parametrize("command", ["wyszukaj pliki: raport", "find the bug in this code", "otwórz spotify", "open settings"])
def test_other_searches_and_programs_are_not_taken_for_pages(command: str) -> None:
    assert plan_computer_command(command) is None


def test_the_router_always_offers_the_page_tool_for_web_commands(tmp_path: Path) -> None:
    provider = _make_mock_gemini(reply_map={})
    with _make_client(tmp_path, ai_provider=provider) as client:
        planner = client.app.state.intent_planner
        planner._ctx = dataclasses.replace(planner._ctx, computer=object())
        for command in ("please search for some lofi music in the browser tonight", "look up the weather on google for me"):
            outcome = asyncio.run(planner.classify_command_detailed(command))
            assert "computer.open_url" in outcome.selected_tools
        prompt = build_intent_system_prompt(planner._registry, planner._ctx, allowed_tool_names=("computer.open_url",))
        assert "https://www.google.com/search?q=" in prompt


@pytest.mark.parametrize("command", ["Open that thing", "otwórz to", "Włącz coś.", "open", "launch the app please"])
def test_an_unclear_command_is_a_question_and_never_a_refusal(tmp_path: Path, command: str) -> None:
    provider = _make_mock_gemini(reply_map={})
    with _make_client(tmp_path, ai_provider=provider) as client:
        body = client.post("/api/v1/commands/route", json={"command": command}, headers=AUTH_HEADERS).json()
    assert body == {
        "route": "chat", "source": "clarify", "reason": "Brak konkretnego celu. Podaj nazwę programu lub adres."
    }  # fmt: skip


def test_a_mistake_of_the_model_asks_for_the_target_instead_of_naming_a_policy(tmp_path: Path) -> None:
    provider = _make_mock_gemini(
        reply_map={"open my favourite place": json.dumps({"intent": "tool", "tool_name": "computer.open_url", "arguments": {}})}
    )
    with _make_client(tmp_path, ai_provider=provider) as client:
        planner = client.app.state.intent_planner
        planner._ctx = dataclasses.replace(planner._ctx, computer=object())
        body = client.post(
            "/api/v1/commands/route", json={"command": "open my favourite place"}, headers=AUTH_HEADERS
        ).json()
    assert body["source"] == "clarify"


@pytest.mark.parametrize("mode", ["protocol", "concise", "natural"])
@pytest.mark.parametrize(
    ("language", "only", "question"),
    [
        ("pl", "wyłącznie wtedy, gdy Permission Manager rzeczywiście zablokował", "Podaj nazwę programu lub adres."),
        ("en", "only when the Permission Manager really blocked", "Provide application name or URL."),
    ],
)
def test_the_prompt_allows_a_refusal_only_after_a_real_block(mode: str, language: str, only: str, question: str) -> None:
    prompt = build_chat_system_prompt(persona_mode=mode, language=language)
    assert only in prompt and question in prompt
