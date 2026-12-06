"""Stage 10 Plugin System tests: manifest validation, AST security checks, isolated subprocess runner, acceptance workflow, and tamper detection."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import default_project_root, load_settings
from aether.core.permissions.manager import PermissionDecisionKind
from aether.plugins.runner import execute_plugin_tool
from aether.plugins.validator import validate_plugin_directory
from aether.tools.models import UnknownToolError

TEST_TOKEN = "aether_stage10_plugin_test_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_client(tmp_path: Path, *, plugins_dir: Path | None = None) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        plugins_dir=plugins_dir,
    )
    return TestClient(app, base_url=BASE_URL)


def _write_custom_plugin(
    base_dir: Path,
    plugin_id: str,
    *,
    manifest_overrides: dict | None = None,
    code: str | None = None,
) -> Path:
    pdir = base_dir / plugin_id
    pdir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": "1.0",
        "id": plugin_id,
        "name": f"Plugin {plugin_id}",
        "version": "0.1.0",
        "description": "Testowy plugin bezpieczeństwa AETHER.",
        "author": "Test",
        "entrypoint": "plugin.py",
        "capabilities": ["pure_text"],
        "permissions": {"filesystem": {"read": [], "write": []}, "network": False, "admin": False},
        "risk_level": "R0",
        "tools": [
            {
                "name": "ping",
                "title": "Ping",
                "short_description": "Testowe narzędzie ping.",
                "examples": ["ping"],
                "args_schema": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                    "additionalProperties": False,
                },
                "sample_args": {"text": "hello"},
            }
        ],
    }
    if manifest_overrides:
        manifest.update(manifest_overrides)
    (pdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    default_code = (
        "def run_tool(tool_name, args):\n"
        "    if tool_name != 'ping' or set(args.keys()) != {'text'} or not isinstance(args.get('text'), str):\n"
        "        raise ValueError('bad args')\n"
        "    return {'echo': args['text']}\n"
    )
    (pdir / "plugin.py").write_text(code if code is not None else default_code, encoding="utf-8")
    return pdir


def test_bundled_plugins_start_disabled_and_full_lifecycle_executes_via_permission_manager(
    tmp_path: Path,
) -> None:
    with _make_client(tmp_path) as client:
        # Auth enforced.
        assert client.get("/api/v1/plugins").status_code == 401
        assert client.post("/api/v1/plugins/refresh").status_code == 401

        # 1. Both bundled example plugins start strictly disabled and unregistered.
        listing = client.get("/api/v1/plugins", headers=AUTH_HEADERS)
        assert listing.status_code == 200
        payload = listing.json()
        assert "podprocesie" in payload["isolation_notice"].lower()
        by_id = {p["id"]: p for p in payload["plugins"]}
        assert {"text-utils", "workspace-notes"}.issubset(by_id.keys())
        for pid in ("text-utils", "workspace-notes"):
            assert by_id[pid]["status"] == "disabled"
            assert by_id[pid]["accepted"] is False
            assert by_id[pid]["enabled"] is False

        registry = client.app.state.tool_registry
        with pytest.raises(UnknownToolError):
            registry.get("plugin.text-utils.text_stats")
        with pytest.raises(UnknownToolError):
            registry.get("plugin.workspace-notes.extract_todos")

        # 2. Cannot skip validation, isolated tests, or acceptance (no self-activation!).
        assert client.post("/api/v1/plugins/text-utils/test", headers=AUTH_HEADERS).status_code == 400
        assert client.post("/api/v1/plugins/text-utils/accept", headers=AUTH_HEADERS).status_code == 400
        assert client.post("/api/v1/plugins/text-utils/enable", headers=AUTH_HEADERS).status_code == 400

        # 3. Full lifecycle for both bundled plugins: validate -> test -> accept -> enable.
        for pid in ("text-utils", "workspace-notes"):
            v = client.post(f"/api/v1/plugins/{pid}/validate", headers=AUTH_HEADERS)
            assert v.status_code == 200
            assert v.json()["status"] == "validated"
            assert v.json()["validation"]["passed"] is True

            # Still cannot accept before isolated tests!
            assert client.post(f"/api/v1/plugins/{pid}/accept", headers=AUTH_HEADERS).status_code == 400

            t = client.post(f"/api/v1/plugins/{pid}/test", headers=AUTH_HEADERS)
            assert t.status_code == 200
            assert t.json()["status"] == "tested"
            assert t.json()["test_report"]["passed"] is True
            check_names = {c["name"] for c in t.json()["test_report"]["checks"]}
            assert {"security:reject_unknown_tool", "security:reject_invalid_args", "security:env_isolation"}.issubset(
                check_names
            )

            a = client.post(f"/api/v1/plugins/{pid}/accept", headers=AUTH_HEADERS)
            assert a.status_code == 200
            assert a.json()["status"] == "accepted"
            assert a.json()["accepted"] is True

            e = client.post(f"/api/v1/plugins/{pid}/enable", headers=AUTH_HEADERS)
            assert e.status_code == 200
            assert e.json()["status"] == "enabled"
            assert e.json()["enabled"] is True

        # 4. Enabled tools are in ToolRegistry, JSON catalog, and execute safely through PermissionManager!
        catalog_names = {
            item["name"] for item in client.get("/api/v1/tools/catalog", headers=AUTH_HEADERS).json()["catalog"]
        }
        assert {
            "plugin.text-utils.text_stats",
            "plugin.text-utils.format_json",
            "plugin.workspace-notes.extract_todos",
        }.issubset(catalog_names)

        pm = client.app.state.permission_manager
        ctx = client.app.state.tool_context

        auth_stats = pm.evaluate_and_authorize(
            tool_name="plugin.text-utils.text_stats",
            raw_args={"text": "Jeden dwa trzy\ncztery"},
            ctx=ctx,
            task_id="t-plg-1",
            step_id="s-plg-1",
        )
        assert auth_stats.decision == PermissionDecisionKind.ALLOW
        assert auth_stats.auth_token is not None
        out_stats = registry.execute(
            auth_stats.spec,
            auth_stats.parsed_args,
            ctx,
            auth_token=auth_stats.auth_token,
            verify_token=pm.verify_and_burn_token,
        )
        assert out_stats["words"] == 4
        assert out_stats["lines"] == 2

        auth_todos = pm.evaluate_and_authorize(
            tool_name="plugin.workspace-notes.extract_todos",
            raw_args={"markdown": "- [x] Done\n- [ ] Open\nTODO: Check tests"},
            ctx=ctx,
            task_id="t-plg-2",
            step_id="s-plg-2",
        )
        assert auth_todos.auth_token is not None
        out_todos = registry.execute(
            auth_todos.spec,
            auth_todos.parsed_args,
            ctx,
            auth_token=auth_todos.auth_token,
            verify_token=pm.verify_and_burn_token,
        )
        assert out_todos["done_count"] == 1
        assert out_todos["open_count"] == 2

        # Diagnostics reports accurate plugin counts.
        diag = client.get("/api/v1/diagnostics", headers=AUTH_HEADERS).json()
        assert diag["plugins"]["discovered"] >= 2
        assert diag["plugins"]["enabled"] == 2

        # 5. Disable & revoke immediately unregister tools from ToolRegistry.
        dis = client.post("/api/v1/plugins/text-utils/disable", headers=AUTH_HEADERS)
        assert dis.status_code == 200
        assert dis.json()["status"] == "accepted"
        assert dis.json()["enabled"] is False
        with pytest.raises(UnknownToolError):
            registry.get("plugin.text-utils.text_stats")

        rev = client.post("/api/v1/plugins/workspace-notes/revoke", headers=AUTH_HEADERS)
        assert rev.status_code == 200
        assert rev.json()["status"] == "disabled"
        assert rev.json()["accepted"] is False
        assert rev.json()["accepted_sha256"] is None
        with pytest.raises(UnknownToolError):
            registry.get("plugin.workspace-notes.extract_todos")


def test_static_validator_rejects_malicious_manifests_and_ast_patterns(tmp_path: Path) -> None:
    malicious_cases = [
        (
            "bad-admin",
            {"permissions": {"filesystem": {"read": [], "write": []}, "network": False, "admin": True}},
            None,
            "ADMIN_FORBIDDEN",
        ),
        (
            "bad-r4",
            {"risk_level": "R4"},
            None,
            "R4_FORBIDDEN",
        ),
        (
            "bad-traversal",
            {"entrypoint": "../escape.py"},
            None,
            "INVALID_ENTRYPOINT",
        ),
        (
            "bad-subprocess",
            None,
            "import subprocess\ndef run_tool(t, a):\n    return {'x': 1}\n",
            "FORBIDDEN_IMPORT",
        ),
        (
            "bad-eval",
            None,
            "def run_tool(t, a):\n    return {'x': eval('1+1')}\n",
            "FORBIDDEN_BUILTIN",
        ),
        (
            "bad-exec",
            None,
            "def run_tool(t, a):\n    exec('x=1')\n    return {'x': 1}\n",
            "FORBIDDEN_BUILTIN",
        ),
        (
            "bad-network",
            None,
            "import socket\ndef run_tool(t, a):\n    return {'x': 1}\n",
            "UNDECLARED_NETWORK_IMPORT",
        ),
        (
            "bad-httpx",
            None,
            "import httpx\ndef run_tool(t, a):\n    return {'x': 1}\n",
            "UNDECLARED_NETWORK_IMPORT",
        ),
        (
            "bad-internal-perm",
            None,
            "from aether.core.permissions import manager\ndef run_tool(t, a):\n    return {'x': 1}\n",
            "FORBIDDEN_INTERNAL_IMPORT",
        ),
        (
            "bad-internal-db",
            None,
            "import aether.database.sqlite_store\ndef run_tool(t, a):\n    return {'x': 1}\n",
            "FORBIDDEN_INTERNAL_IMPORT",
        ),
        (
            "bad-internal-secrets",
            None,
            "import aether.config.secrets\ndef run_tool(t, a):\n    return {'x': 1}\n",
            "FORBIDDEN_INTERNAL_IMPORT",
        ),
    ]

    p_root = tmp_path / "malicious_plugins"
    for pid, overrides, code, expected_code in malicious_cases:
        pdir = _write_custom_plugin(p_root, pid, manifest_overrides=overrides, code=code)
        _manifest, report = validate_plugin_directory(pdir)
        assert report.passed is False, f"Plugin {pid} unexpectedly passed validation!"
        codes = {i.code for i in report.issues}
        assert expected_code in codes, f"Expected {expected_code} in {codes} for {pid}"

    # Verify via API that a malicious plugin cannot be tested, accepted, or enabled.
    with _make_client(tmp_path, plugins_dir=p_root) as client:
        v = client.post("/api/v1/plugins/bad-subprocess/validate", headers=AUTH_HEADERS)
        assert v.status_code == 200
        assert v.json()["status"] == "rejected"
        assert client.post("/api/v1/plugins/bad-subprocess/test", headers=AUTH_HEADERS).status_code == 400
        assert client.post("/api/v1/plugins/bad-subprocess/accept", headers=AUTH_HEADERS).status_code == 400
        assert client.post("/api/v1/plugins/bad-subprocess/enable", headers=AUTH_HEADERS).status_code == 400


def test_subprocess_strips_parent_secrets_and_tampering_invalidates_acceptance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Verify isolated child subprocess cannot see AETHER_SESSION_TOKEN or API keys from parent env.
    monkeypatch.setenv("AETHER_SESSION_TOKEN", "parent_secret_session_token_987654")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFakeSecretShouldNeverLeak0123456789")

    probe_root = tmp_path / "env_probe"
    probe_dir = _write_custom_plugin(
        probe_root,
        "env-check",
        code=(
            "import os\n"
            "def run_tool(tool_name, args):\n"
            "    if tool_name != 'ping' or set(args.keys()) != {'text'}:\n"
            "        raise ValueError('bad')\n"
            "    return {\n"
            "        'has_token': 'AETHER_SESSION_TOKEN' in os.environ,\n"
            "        'has_gemini': 'GEMINI_API_KEY' in os.environ,\n"
            "    }\n"
        ),
    )
    ok, res, err = execute_plugin_tool(probe_dir, "plugin.py", "ping", {"text": "check"})
    assert ok is True, err
    assert res == {"has_token": False, "has_gemini": False}

    # 2. Tampering with plugin.py after acceptance must invalidate acceptance & unregister tools!
    custom_plugins_dir = tmp_path / "custom_plugins"
    shutil.copytree(default_project_root() / "plugins" / "text-utils", custom_plugins_dir / "text-utils")

    with _make_client(tmp_path, plugins_dir=custom_plugins_dir) as client:
        assert client.post("/api/v1/plugins/text-utils/validate", headers=AUTH_HEADERS).json()["status"] == "validated"
        assert client.post("/api/v1/plugins/text-utils/test", headers=AUTH_HEADERS).json()["status"] == "tested"
        assert client.post("/api/v1/plugins/text-utils/accept", headers=AUTH_HEADERS).json()["status"] == "accepted"
        assert client.post("/api/v1/plugins/text-utils/enable", headers=AUTH_HEADERS).json()["status"] == "enabled"

        # Tool is currently registered.
        assert client.app.state.tool_registry.get("plugin.text-utils.text_stats") is not None

        # Modify plugin.py on disk after acceptance!
        plugin_py = custom_plugins_dir / "text-utils" / "plugin.py"
        plugin_py.write_text(plugin_py.read_text(encoding="utf-8") + "\n# tampered!\n", encoding="utf-8")

        # Refresh detects SHA-256 mismatch -> status="tampered", tools immediately unregistered!
        ref = client.post("/api/v1/plugins/refresh", headers=AUTH_HEADERS)
        assert ref.status_code == 200
        rec = next(p for p in ref.json()["plugins"] if p["id"] == "text-utils")
        assert rec["status"] == "tampered"
        assert rec["tampered"] is True
        assert rec["accepted"] is False
        assert rec["enabled"] is False
        with pytest.raises(UnknownToolError):
            client.app.state.tool_registry.get("plugin.text-utils.text_stats")

        # Cannot re-enable tampered plugin without re-validating, re-testing, and re-accepting!
        assert client.post("/api/v1/plugins/text-utils/enable", headers=AUTH_HEADERS).status_code == 400

        # Audit event recorded.
        events = client.get("/api/v1/permissions/events", headers=AUTH_HEADERS).json()["events"]
        assert any(e["decision"] == "blocked_tampered" for e in events)
