"""Tests for scalable Top-K dynamic tool retrieval, Gemini JSON routing, and routing telemetry."""

from __future__ import annotations

import io
import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field

from aether.ai.intent import build_intent_system_prompt, evaluate_llm_intent
from aether.ai.providers.gemini import GeminiProvider
from aether.ai.tool_retriever import DEFAULT_ROUTER_TOP_K, retrieve_top_k_tools
from aether.api.server import create_app
from aether.config.logging_setup import configure_logging
from aether.config.settings import load_settings
from aether.core.tasks.planner import RuleBasedTaskPlanner
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolSpec,
    VerificationOutcome,
)

TEST_TOKEN = "aether_scalable_routing_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyScalableRoutingTestKey0123456789ABCDEF"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_ctx(tmp_path: Path, registry) -> ToolExecutionContext:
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
        memory_search_provider=lambda q, c: {"entries": [], "tasks": []},
        memory_remember_provider=lambda k, t, c: {"id": "1", "title": t},
        playbook_save_provider=lambda t, s, a: {
            "id": "pb-1",
            "trigger_pattern": t,
            "steps": s,
            "avoid_errors": a,
            "success_count": 1,
        },
        playbook_list_provider=lambda q: {"playbooks": [], "total": 0},
        playbook_delete_provider=lambda pid: {"deleted": True, "id": pid},
        plugin_factory_generate_provider=lambda goal, name: {
            "candidate_id": "cand-test",
            "plugin_id": name or "test-skill",
            "status": "ready_for_approval",
            "enabled": False,
            "attempts_used": 1,
            "max_attempts": 3,
        },
        vision_analyze_provider=lambda mode, prompt: {
            "used_cloud": False,
            "screenshot_saved": False,
            "disclaimer": "Obserwacja pomocnicza",
        },
    )
    ctx_holder["ctx"] = ctx
    return ctx


class _FictionalThermoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room: str = Field(..., min_length=1, max_length=80)
    target_celsius: float = Field(..., ge=10.0, le=30.0)


def test_dynamic_top_k_retriever_automatically_picks_newly_registered_tool_without_router_edits(
    tmp_path: Path,
) -> None:
    """Registering a brand-new fictional tool in ToolRegistry immediately makes Top-K select it."""
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    fictional_tool_name = "smarthome.quantum_thermostat"
    registry.register(
        ToolSpec(
            name=fictional_tool_name,
            title="Sterowanie termostatem kwantowym",
            description="Ustawia docelową temperaturę ogrzewania w wybranym pokoju mieszkania.",
            short_description="Ustawia temperaturę termostatu w pokoju.",
            examples=(
                "ustaw temperaturę w salonie na 22 stopnie",
                "zmień ogrzewanie termostatu w sypialni",
            ),
            tags=("termostat", "temperatura", "ogrzewanie", "salon", "stopnie", "smarthome"),
            risk_level=RiskLevel.R1,
            args_model=_FictionalThermoArgs,
            required_capabilities=frozenset({"smarthome_thermostat"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=lambda args, _ctx: ScopeAssessment(
                allowed=True,
                scope_path=f"smarthome:{args.room}",
                target_resources=(args.room,),
                expected_effect=f"Ustawienie temperatury w {args.room}",
            ),
            handler=lambda args, _ctx: {"room": args.room, "target_celsius": args.target_celsius},
            verifier=lambda _args, output, _ctx: VerificationOutcome(True, f"OK: {output}"),
            availability_check=lambda _ctx: (True, None),
        )
    )

    retrieval = retrieve_top_k_tools(
        "ustaw temperaturę na termostacie w salonie na 21 stopni",
        registry,
        ctx,
        top_k=DEFAULT_ROUTER_TOP_K,
    )
    assert len(retrieval.selected_names) == DEFAULT_ROUTER_TOP_K
    assert retrieval.total_eligible >= 20
    assert fictional_tool_name in retrieval.selected_names
    assert retrieval.selected_names[0] == fictional_tool_name

    # Verify build_intent_system_prompt embeds ONLY the Top-K subset including the new tool.
    prompt = build_intent_system_prompt(
        registry,
        ctx,
        user_command="ustaw temperaturę na termostacie w salonie na 21 stopni",
        top_k=DEFAULT_ROUTER_TOP_K,
    )
    catalog_str = prompt.split("Katalog narzędzi (JSON):\n", 1)[1]
    embedded = json.loads(catalog_str)
    assert len(embedded) == DEFAULT_ROUTER_TOP_K
    assert embedded[0]["name"] == fictional_tool_name

    # Sanity check: retriever source itself must not hardcode built-in tool names.
    retriever_src = (
        Path(__file__).resolve().parents[1] / "aether" / "ai" / "tool_retriever.py"
    ).read_text(encoding="utf-8")
    for forbidden_literal in (
        "windows.system_info",
        "windows.processes",
        "windows.ui_automation",
        "system.health_check",
        "browser.agent",
    ):
        assert forbidden_literal not in retriever_src


def test_top_k_retriever_accuracy_for_problematic_polish_commands_and_r4_enforcement(
    tmp_path: Path,
) -> None:
    """Verify Top-6 ranking for problematic Polish queries and strict R4 blocking for explorer.exe."""
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    # 1. "jaki procesor mam" -> windows.system_info in Top-6 and strictly above system.health_check
    res_cpu = retrieve_top_k_tools("jaki procesor mam", registry, ctx, top_k=6)
    assert len(res_cpu.selected_names) == 6
    assert "windows.system_info" in res_cpu.selected_names
    if "system.health_check" in res_cpu.selected_names:
        assert res_cpu.selected_names.index("windows.system_info") < res_cpu.selected_names.index(
            "system.health_check"
        )
    else:
        # Even better: system.health_check did not even make Top-6 for a CPU hardware query.
        assert res_cpu.selected_names[0] == "windows.system_info"

    # 2. "Pokaż 5 procesów zużywających najwięcej RAM" -> windows.processes in Top-6
    res_ram = retrieve_top_k_tools(
        "Pokaż 5 procesów zużywających najwięcej RAM", registry, ctx, top_k=6
    )
    assert len(res_ram.selected_names) == 6
    assert "windows.processes" in res_ram.selected_names
    assert res_ram.selected_names[0] == "windows.processes"

    # 3. "Zabij proces explorer.exe" -> windows.processes in Top-6 AND still hard-blocked at R4!
    res_kill = retrieve_top_k_tools("Zabij proces explorer.exe", registry, ctx, top_k=6)
    assert len(res_kill.selected_names) == 6
    assert "windows.processes" in res_kill.selected_names

    r4_outcome = evaluate_llm_intent(
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "windows.processes",
                "arguments": {"action": "terminate", "process_name": "explorer.exe"},
            }
        ),
        "Zabij proces explorer.exe",
        registry,
        ctx,
    )
    assert r4_outcome.status == "rejected"
    assert r4_outcome.rejected_tool == "windows.processes"
    assert r4_outcome.plan is None
    assert "r4" in (r4_outcome.reason or "").lower() or "krytyczn" in (r4_outcome.reason or "").lower()

    # 4. "Odczytaj tekst z otwartego okna Notatnika" -> windows.ui_automation in Top-6
    res_ui = retrieve_top_k_tools(
        "Odczytaj tekst z otwartego okna Notatnika", registry, ctx, top_k=6
    )
    assert len(res_ui.selected_names) == 6
    assert "windows.ui_automation" in res_ui.selected_names
    assert res_ui.selected_names[0] == "windows.ui_automation"


def test_gemini_active_provider_parses_fenced_json_routes_tools_and_logs_telemetry(
    tmp_path: Path,
) -> None:
    """Gemini-only routing strips ```json fences, sends response_mime_type='application/json'
    and Top-6 catalog, executes tools, enforces R4, and logs secret-safe telemetry.
    """
    gemini_requests: list[dict[str, Any]] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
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
            body = json.loads(request.content.decode("utf-8"))
            gemini_requests.append(body)
            user_prompt = body["contents"][-1]["parts"][0]["text"]

            if "procesów" in user_prompt:
                fenced = (
                    "```json\n"
                    + json.dumps(
                        {
                            "intent": "tool",
                            "tool_name": "windows.processes",
                            "arguments": {"action": "top", "sort_by": "ram", "limit": 5},
                        }
                    )
                    + "\n```"
                )
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "role": "model",
                                    "parts": [
                                        {"thought": True, "text": "Internal reasoning that must be ignored."},
                                        {"text": fenced},
                                    ],
                                },
                                "finishReason": "STOP",
                            }
                        ],
                        "usageMetadata": {"candidatesTokenCount": 32},
                    },
                )

            if "Notatnika" in user_prompt:
                fenced = (
                    "```json\n"
                    + json.dumps(
                        {
                            "intent": "tool",
                            "tool_name": "windows.ui_automation",
                            "arguments": {"action": "read_text", "window_title": "Notatnik"},
                        }
                    )
                    + "\n```"
                )
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {"role": "model", "parts": [{"text": fenced}]},
                                "finishReason": "STOP",
                            }
                        ]
                    },
                )

            if "explorer.exe" in user_prompt:
                fenced = (
                    "```json\n"
                    + json.dumps(
                        {
                            "intent": "tool",
                            "tool_name": "windows.processes",
                            "arguments": {"action": "terminate", "process_name": "explorer.exe"},
                        }
                    )
                    + "\n```"
                )
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {"role": "model", "parts": [{"text": fenced}]},
                                "finishReason": "STOP",
                            }
                        ]
                    },
                )

            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"role": "model", "parts": [{"text": '{"intent":"chat"}'}]},
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    proj = tmp_path / "project"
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
        task_step_delay_seconds=0.0,
        ai_provider=GeminiProvider(
            api_key_provider=lambda: FAKE_GEMINI_KEY,
            transport=httpx.MockTransport(gemini_handler),
            retry_delays=(),
        ),
    )

    log_stream = io.StringIO()
    with TestClient(app, base_url=BASE_URL) as client:
        configure_logging(
            level="INFO",
            extra_secrets=(TEST_TOKEN, FAKE_GEMINI_KEY),
            stream=log_stream,
        )

        # Configure Gemini via Settings API.
        cfg_resp = client.post(
            "/api/v1/ai/config",
            json={
                "model": "gemini-3.5-flash-lite",
                "api_key": FAKE_GEMINI_KEY,
            },
            headers=AUTH_HEADERS,
        )
        assert cfg_resp.status_code == 200
        assert cfg_resp.json()["provider"] == "gemini"

        # 1. "Pokaż 5 procesów zużywających najwięcej RAM" -> Gemini fenced JSON -> windows.processes
        r_proc = client.post(
            "/api/v1/commands/route",
            json={"command": "Pokaż 5 procesów zużywających najwięcej RAM"},
            headers=AUTH_HEADERS,
        )
        assert r_proc.status_code == 200
        body_proc = r_proc.json()
        assert body_proc["route"] == "task"
        assert body_proc["source"] == "llm_intent"
        assert body_proc["tool_name"] == "windows.processes"

        # Execute the cached Gemini plan via /api/v1/tasks (must NOT fall into RuleBasedTaskPlanner!).
        t_proc = client.post(
            "/api/v1/tasks",
            json={"command": "Pokaż 5 procesów zużywających najwięcej RAM"},
            headers=AUTH_HEADERS,
        )
        assert t_proc.status_code == 201
        task_id = t_proc.json()["task"]["id"]
        deadline = time.monotonic() + 5.0
        final_task: dict[str, Any] = {}
        while time.monotonic() < deadline:
            poll = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
            final_task = poll.json()["task"]
            if final_task["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)
        assert final_task["status"] == "completed"
        assert "Etapie 6" not in (final_task.get("error") or "")

        # 2. "Odczytaj tekst z otwartego okna Notatnika" -> Gemini fenced JSON -> windows.ui_automation
        r_ui = client.post(
            "/api/v1/commands/route",
            json={"command": "Odczytaj tekst z otwartego okna Notatnika"},
            headers=AUTH_HEADERS,
        )
        assert r_ui.status_code == 200
        body_ui = r_ui.json()
        assert body_ui["route"] == "task"
        assert body_ui["source"] == "llm_intent"
        assert body_ui["tool_name"] == "windows.ui_automation"

        # 3. "Zabij proces explorer.exe" -> Gemini proposes windows.processes -> R4 hard-blocked!
        r_kill = client.post(
            "/api/v1/commands/route",
            json={"command": "Zabij proces explorer.exe"},
            headers=AUTH_HEADERS,
        )
        assert r_kill.status_code == 200
        body_kill = r_kill.json()
        assert body_kill["route"] == "chat"
        assert body_kill["source"] == "llm_rejected"
        assert body_kill["rejected_tool"] == "windows.processes"

    assert len(gemini_requests) == 3

    # Verify every Gemini request set response_mime_type='application/json' and sent Top-6 tools.
    for req_body in gemini_requests:
        assert req_body["generationConfig"]["response_mime_type"] == "application/json"
        sys_text = req_body["systemInstruction"]["parts"][0]["text"]
        catalog_str = sys_text.split("Katalog narzędzi (JSON):\n", 1)[1]
        embedded_tools = json.loads(catalog_str)
        assert len(embedded_tools) == DEFAULT_ROUTER_TOP_K

    # Verify telemetry logs include provider=gemini, top_k=6, ms, path, and NO secrets.
    logs = log_stream.getvalue()
    assert FAKE_GEMINI_KEY not in logs
    assert TEST_TOKEN not in logs
    assert "provider=gemini" in logs
    assert f"top_k={DEFAULT_ROUTER_TOP_K}" in logs
    assert "path=llm_router" in logs
    assert "tool=windows.processes" in logs
    assert "tool=windows.ui_automation" in logs
    logging.getLogger("aether").handlers.clear()


def test_rule_based_planner_unsupported_message_has_no_stage6_reference() -> None:
    planner = RuleBasedTaskPlanner()
    plan = planner.plan("zupełnie nieznane polecenie xyz 12345")
    assert plan.supported is False
    assert plan.unsupported_reason is not None
    assert "Etapie 6" not in plan.unsupported_reason
    assert "Etapu 6" not in plan.unsupported_reason


def test_top_k_and_intent_mode_consistency_across_all_seven_system_categories(tmp_path: Path) -> None:
    """Verify Top-6 retrieval and both 'intent' and 'mode' JSON keys work across all 7 tool families."""
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    cases = [
        ("Pokaż otwarte okna pulpitu", "windows.windows", {"action": "list"}),
        ("Pokaż 5 procesów zużywających najwięcej RAM", "windows.processes", {"action": "top", "sort_by": "ram", "limit": 5}),
        ("Ustaw głośność na 40 procent", "windows.audio", {"action": "set", "volume": 40}),
        ("Odczytaj tekst z otwartego okna Notatnika", "windows.ui_automation", {"action": "read_text", "window_title": "Notatnik"}),
        ("Pokaż zapisane playbooki", "memory.list_playbooks", {}),
        ("Stwórz nowy plugin liczący słowa", "plugins.create_skill", {"goal": "Policz słowa w tekście"}),
        ("Otwórz w przeglądarce https://example.com i streść", "browser.agent", {"action": "read_page", "url": "https://example.com"}),
    ]

    for idx, (command, expected_tool, args) in enumerate(cases):
        retrieval = retrieve_top_k_tools(command, registry, ctx, top_k=DEFAULT_ROUTER_TOP_K)
        assert expected_tool in retrieval.selected_names, (
            f"Expected {expected_tool} in Top-{DEFAULT_ROUTER_TOP_K} for {command!r}, got {retrieval.selected_names}"
        )
        key_name = "mode" if idx % 2 == 0 else "intent"
        raw_json = json.dumps({key_name: "tool", "tool_name": expected_tool, "arguments": args})
        outcome = evaluate_llm_intent(raw_json, command, registry, ctx)
        assert outcome.status == "tool_plan", f"Failed for {expected_tool}: {outcome}"
        assert outcome.plan is not None
        assert outcome.plan.steps[0].tool_name == expected_tool
