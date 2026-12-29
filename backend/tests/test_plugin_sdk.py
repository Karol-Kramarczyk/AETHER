"""Tests for Module 5: aether_plugin_sdk, plugins/pomodoro-timer, python -I execution, and Top-K auto-discovery."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from aether_plugin_sdk import AetherPlugin, Param
from fastapi.testclient import TestClient

from aether.ai.tool_retriever import DEFAULT_ROUTER_TOP_K, retrieve_top_k_tools
from aether.api.server import create_app
from aether.config.settings import default_project_root, load_settings
from aether.plugins.validator import validate_plugin_directory

TEST_TOKEN = "aether_plugin_sdk_test_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def test_plugin_sdk_manifest_generation_and_strict_runtime_validation(tmp_path: Path) -> None:
    sdk = AetherPlugin(
        id="unit-conv",
        name="Unit Converter",
        description="Konwertuje jednostki długości (R0).",
        risk_level="R0",
    )

    @sdk.tool(
        name="km_to_miles",
        title="Kilometry na mile",
        short_description="Przelicza kilometry na mile.",
        examples=["przelicz 10 km na mile"],
        tags=["km", "mile", "konwerter"],
        params={"km": Param("number", "Kilometry", required=True, minimum=0)},
        sample_args={"km": 10},
    )
    def km_to_miles(km: float) -> dict:
        return {"miles": round(km * 0.621371, 3), "summary": f"{km} km"}

    manifest = sdk.build_manifest()
    assert manifest["schema_version"] == "1.0"
    assert manifest["permissions"]["admin"] is False
    assert manifest["tools"][0]["args_schema"]["additionalProperties"] is False
    assert manifest["tools"][0]["tags"] == ["km", "mile", "konwerter"]

    assert sdk.run("km_to_miles", {"km": 10})["miles"] == 6.214

    with pytest.raises(ValueError, match="Nieznane narzędzie"):
        sdk.run("unknown_tool", {})
    with pytest.raises(ValueError, match="Nieznane argumenty"):
        sdk.run("km_to_miles", {"km": 10, "extra": True})
    with pytest.raises(ValueError, match=">= 0"):
        sdk.run("km_to_miles", {"km": -5})
    with pytest.raises(ValueError, match="liczbą"):
        sdk.run("km_to_miles", {"km": True})

    out_path = sdk.write_manifest(tmp_path)
    assert out_path.is_file()


def test_pomodoro_sdk_plugin_passes_ast_isolated_python_I_and_top_k_discovery(
    tmp_path: Path,
) -> None:
    src_plugin = default_project_root() / "plugins" / "pomodoro-timer"
    assert (src_plugin / "manifest.json").is_file()
    assert (src_plugin / "plugin.py").is_file()

    # 1. Static AST + manifest v1.0 validation passes cleanly.
    manifest, report = validate_plugin_directory(src_plugin)
    assert report.passed is True, f"Validation issues: {report.issues}"
    assert manifest is not None
    assert manifest.id == "pomodoro-timer"

    # 2. Copy to isolated test plugins dir and walk full validate -> test -> accept -> enable lifecycle.
    pdir = tmp_path / "plugins"
    shutil.copytree(src_plugin, pdir / "pomodoro-timer")

    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(settings, plugins_dir=pdir)

    with TestClient(app, base_url=BASE_URL) as client:
        assert client.post("/api/v1/plugins/pomodoro-timer/validate", headers=AUTH_HEADERS).json()["status"] == "validated"
        test_res = client.post("/api/v1/plugins/pomodoro-timer/test", headers=AUTH_HEADERS).json()
        assert test_res["status"] == "tested", f"Isolated test failed: {test_res}"
        assert test_res["test_report"]["passed"] is True
        assert client.post("/api/v1/plugins/pomodoro-timer/accept", headers=AUTH_HEADERS).json()["status"] == "accepted"
        assert client.post("/api/v1/plugins/pomodoro-timer/enable", headers=AUTH_HEADERS).json()["status"] == "enabled"

        # 3. Automatically discovered by dynamic Top-K retriever with ZERO core router edits!
        reg = client.app.state.tool_registry
        ctx = client.app.state.tool_context
        retrieval = retrieve_top_k_tools(
            "zaplanuj sesję pomodoro na 4 cykle skupienia",
            reg,
            ctx,
            top_k=DEFAULT_ROUTER_TOP_K,
        )
        assert "plugin.pomodoro-timer.plan_session" in retrieval.selected_names

        # 4. Execute through ToolRegistry + PermissionManager (R0) in isolated python -I subprocess!
        pm = client.app.state.permission_manager
        client.app.state.store.create_task(
            task_id="t-pomo", session_id=None, command="pomodoro", title="Pomodoro", task_type="p", status="running"
        )
        auth = pm.evaluate_and_authorize(
            tool_name="plugin.pomodoro-timer.plan_session",
            raw_args={"goal": "Dokumentacja AETHER", "cycles": 3, "focus_minutes": 25},
            ctx=ctx,
            task_id="t-pomo",
            step_id="s-pomo",
        )
        out = reg.execute(
            auth.spec,
            auth.parsed_args,
            ctx,
            auth_token=auth.auth_token,
            verify_token=pm.verify_and_burn_token,
        )
        assert out["cycles"] == 3
        assert out["total_focus_minutes"] == 75
        assert out["total_break_minutes"] == 10
        assert len(out["blocks"]) == 5
