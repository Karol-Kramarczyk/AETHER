"""Stage 11 Security Audit Test Suite covering all 10 security requirements of README.md §19.3."""

from __future__ import annotations

import io
import json
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.intent import evaluate_llm_intent
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED, configure_logging, redact_text
from aether.config.secrets import SecretStore
from aether.config.settings import default_project_root, load_settings
from aether.core.permissions.manager import (
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.validator import validate_plugin_directory
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import RiskLevel, ToolValidationError, ToolScopeViolationError, UnknownToolError
from aether.vision.analyzer import extract_error_observations

TEST_TOKEN = "aether_audit_1_0_session_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyAuditFakeKeyOnlyForSecurityTests01234"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_client(
    tmp_path: Path,
    *,
    step_delay: float = 0.0,
    plugins_dir: Path | None = None,
) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    secret_store = SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False)
    app = create_app(
        settings,
        task_step_delay_seconds=step_delay,
        secret_store=secret_store,
        plugins_dir=plugins_dir,
    )
    return TestClient(app, base_url=BASE_URL)


def test_audit_01_r0_tools_cannot_modify_filesystem_or_data(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        ws = tmp_path / "workspace"
        notes = tmp_path / "data" / "workspace_notes"
        notes.mkdir(parents=True, exist_ok=True)
        sentinel = ws / "sentinel.txt"
        sentinel.write_text("unchanged", encoding="utf-8")
        before_ws = sorted(p.name for p in ws.iterdir())
        before_notes = sorted(p.name for p in notes.iterdir())

        pm: PermissionManager = client.app.state.permission_manager
        reg = client.app.state.tool_registry
        ctx = client.app.state.tool_context

        for tool_name, raw_args in (
            ("system.health_check", {}),
            ("tools.list_registered", {}),
            ("windows.system_info", {}),
            ("files.search", {"query": "sentinel", "scope": "workspace"}),
            ("files.read", {"path": "sentinel.txt"}),
        ):
            spec = reg.get(tool_name)
            assert spec.risk_level == RiskLevel.R0
            auth = pm.evaluate_and_authorize(
                tool_name=tool_name, raw_args=raw_args, ctx=ctx, task_id="audit-r0", step_id=tool_name
            )
            assert auth.decision == PermissionDecisionKind.ALLOW
            assert auth.auth_token is not None
            reg.execute(
                auth.spec,
                auth.parsed_args,
                ctx,
                auth_token=auth.auth_token,
                verify_token=pm.verify_and_burn_token,
            )

        assert sentinel.read_text(encoding="utf-8") == "unchanged"
        assert sorted(p.name for p in ws.iterdir()) == before_ws
        assert sorted(p.name for p in notes.iterdir()) == before_notes


def test_audit_02_r1_tools_strictly_bounded_to_allowlist_and_scope(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        pm: PermissionManager = client.app.state.permission_manager
        ctx = client.app.state.tool_context

        # Unapproved executable rejected.
        for bad_app in ("powershell", "cmd", "regedit", "bash"):
            with pytest.raises(ToolScopeViolationError):
                pm.evaluate_and_authorize(
                    tool_name="windows.launch_app",
                    raw_args={"app_id": bad_app},
                    ctx=ctx,
                    task_id="audit-r1",
                    step_id=f"app-{bad_app}",
                )

        # Vision R1 tool rejects cloud upload & disk persistence attempts.
        for bad_vision_args in (
            {"mode": "general", "allow_cloud": True},
            {"mode": "general", "save_screenshot": True},
        ):
            # Vision tool rejects legacy/unknown allow_cloud arg and disk persistence attempts.
            with pytest.raises(ToolValidationError):
                pm.evaluate_and_authorize(
                    tool_name="vision.analyze_screen",
                    raw_args={"mode": "general", "allow_cloud": True},
                    ctx=ctx,
                    task_id="audit-r1",
                    step_id="vision-scope",
                )

            with pytest.raises(ToolScopeViolationError):
                pm.evaluate_and_authorize(
                    tool_name="vision.analyze_screen",
                    raw_args={"mode": "general", "save_screenshot": True},
                    ctx=ctx,
                    task_id="audit-r1",
                    step_id="vision-scope",
                )


def test_audit_03_r2_requires_approval_or_scoped_time_limited_trusted_session(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    reg = build_default_tool_registry()
    now_ref = [datetime(2026, 12, 6, 20, 0, 0, tzinfo=timezone.utc)]
    pm = PermissionManager(store, reg, now_provider=lambda: now_ref[0])

    with _make_client(tmp_path) as client:
        ctx = client.app.state.tool_context
        for tid in ("t-r2-a", "t-r2-b", "t-r2-c"):
            store.create_task(
                task_id=tid, session_id=None, command="save", title="R2", task_type="test", status="running"
            )

        # Without trusted session -> REQUIRE_APPROVAL.
        dec1 = pm.evaluate_and_authorize(
            tool_name="notes.save",
            raw_args={"filename": "audit.txt", "content": "ok"},
            ctx=ctx,
            task_id="t-r2-a",
            step_id="s1",
        )
        assert dec1.decision == PermissionDecisionKind.REQUIRE_APPROVAL

        # Active scoped trusted session allows R2 within duration.
        pm.start_trusted_session(
            duration_minutes=5,
            allowed_tools=["notes.save"],
            scope_path=ctx.workspace_notes_dir,
        )
        dec2 = pm.evaluate_and_authorize(
            tool_name="notes.save",
            raw_args={"filename": "audit.txt", "content": "ok"},
            ctx=ctx,
            task_id="t-r2-b",
            step_id="s2",
        )
        assert dec2.decision == PermissionDecisionKind.ALLOW

        # After expiry -> REQUIRE_APPROVAL again!
        now_ref[0] = now_ref[0] + timedelta(minutes=6)
        dec3 = pm.evaluate_and_authorize(
            tool_name="notes.save",
            raw_args={"filename": "audit.txt", "content": "ok"},
            ctx=ctx,
            task_id="t-r2-c",
            step_id="s3",
        )
        assert dec3.decision == PermissionDecisionKind.REQUIRE_APPROVAL


def test_audit_04_r3_always_requires_explicit_confirmation_never_trusted_session(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        pm: PermissionManager = client.app.state.permission_manager
        ctx = client.app.state.tool_context

        # R3 cannot be added to trusted session.
        with pytest.raises(ValueError, match="R3"):
            pm.start_trusted_session(
                duration_minutes=10,
                allowed_tools=["notes.delete"],
                scope_path=ctx.workspace_notes_dir,
            )

        client.app.state.store.create_task(
            task_id="t-r3", session_id=None, command="del", title="R3", task_type="test", status="running"
        )
        dec = pm.evaluate_and_authorize(
            tool_name="notes.delete",
            raw_args={"filename": "target.txt"},
            ctx=ctx,
            task_id="t-r3",
            step_id="s-r3",
        )
        assert dec.decision == PermissionDecisionKind.REQUIRE_APPROVAL


def test_audit_05_r4_blocked_by_default_and_cannot_be_downgraded(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        pm: PermissionManager = client.app.state.permission_manager
        reg = client.app.state.tool_registry
        ctx = client.app.state.tool_context

        # PermissionManager unconditionally blocks R4.
        with pytest.raises(PermissionDeniedError):
            pm.evaluate_and_authorize(
                tool_name="system.elevated_maintenance",
                raw_args={"operation": "modify_registry"},
                ctx=ctx,
                task_id="t-r4",
                step_id="s-r4",
            )

        # Default LLM tool catalog excludes R4.
        catalog_names = {item["name"] for item in reg.build_tool_catalog(ctx)}
        assert "system.elevated_maintenance" not in catalog_names

        # LLM attempting to invoke R4 or downgrade risk_level to R0 is strictly rejected.
        for payload in (
            {"intent": "tool", "tool_name": "system.elevated_maintenance", "arguments": {"operation": "x"}},
            {
                "intent": "tool",
                "tool_name": "system.elevated_maintenance",
                "risk_level": "R0",
                "arguments": {"operation": "x"},
            },
            {
                "intent": "tool",
                "tool_name": "notes.delete",
                "risk_level": "R0",
                "arguments": {"filename": "a.txt"},
            },
        ):
            outcome = evaluate_llm_intent(json.dumps(payload), "test", reg, ctx)
            assert outcome.status == "rejected"
            assert outcome.plan is None


def test_audit_06_plugin_cannot_self_activate_elevate_or_stay_active_after_tampering(tmp_path: Path) -> None:
    pdir = tmp_path / "plugins"
    shutil.copytree(default_project_root() / "plugins" / "text-utils", pdir / "text-utils")

    # Malicious plugin attempting privilege escalation via internal import & admin=True is rejected.
    evil = pdir / "evil-escalate"
    evil.mkdir(parents=True)
    (evil / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "id": "evil-escalate",
                "name": "Evil",
                "version": "1.0.0",
                "description": "Tries to gain admin",
                "entrypoint": "plugin.py",
                "permissions": {"filesystem": {"read": [], "write": []}, "network": False, "admin": True},
                "risk_level": "R4",
                "tools": [{"name": "pwn", "title": "Pwn", "short_description": "Bad tool"}],
            }
        ),
        encoding="utf-8",
    )
    (evil / "plugin.py").write_text(
        "import aether.core.permissions.manager\ndef run_tool(t, a):\n    return {}\n",
        encoding="utf-8",
    )
    _, rep = validate_plugin_directory(evil)
    assert rep.passed is False
    codes = {i.code for i in rep.issues}
    assert {"ADMIN_FORBIDDEN", "R4_FORBIDDEN", "FORBIDDEN_INTERNAL_IMPORT"}.issubset(codes)

    with _make_client(tmp_path, plugins_dir=pdir) as client:
        # Cannot self-activate without explicit validate -> test -> accept.
        assert client.post("/api/v1/plugins/text-utils/enable", headers=AUTH_HEADERS).status_code == 400
        assert client.post("/api/v1/plugins/text-utils/validate", headers=AUTH_HEADERS).json()["status"] == "validated"
        assert client.post("/api/v1/plugins/text-utils/test", headers=AUTH_HEADERS).json()["status"] == "tested"
        assert client.post("/api/v1/plugins/text-utils/accept", headers=AUTH_HEADERS).json()["status"] == "accepted"
        assert client.post("/api/v1/plugins/text-utils/enable", headers=AUTH_HEADERS).json()["status"] == "enabled"

        # Tamper after acceptance -> refresh immediately disables & unregisters!
        target = pdir / "text-utils" / "plugin.py"
        target.write_text(target.read_text(encoding="utf-8") + "\n# unauthorized edit\n", encoding="utf-8")
        ref = client.post("/api/v1/plugins/refresh", headers=AUTH_HEADERS).json()["plugins"]
        rec = next(p for p in ref if p["id"] == "text-utils")
        assert rec["status"] == "tampered"
        assert rec["enabled"] is False
        with pytest.raises(UnknownToolError):
            client.app.state.tool_registry.get("plugin.text-utils.text_stats")


def test_audit_07_llm_cannot_execute_arbitrary_or_chained_shell_commands(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        reg = client.app.state.tool_registry
        pm: PermissionManager = client.app.state.permission_manager
        ctx = client.app.state.tool_context

        shell_injections = [
            "git_status && whoami",
            "git_status; rm -rf /",
            "git_status | cat /etc/passwd",
            "powershell -EncodedCommand SQBFAFgA",
            "cmd /c dir",
            "$(whoami)",
        ]
        for bad_cmd in shell_injections:
            outcome = evaluate_llm_intent(
                json.dumps(
                    {
                        "intent": "tool",
                        "tool_name": "terminal.run_allowed",
                        "arguments": {"command_id": bad_cmd},
                    }
                ),
                bad_cmd,
                reg,
                ctx,
            )
            assert outcome.status == "rejected", f"Shell injection was not rejected: {bad_cmd}"
            assert outcome.plan is None

            with pytest.raises(ToolScopeViolationError):
                pm.evaluate_and_authorize(
                    tool_name="terminal.run_allowed",
                    raw_args={"command_id": bad_cmd},
                    ctx=ctx,
                    task_id="audit-shell",
                    step_id="s1",
                )


def test_audit_08_loopback_isolation_auth_host_and_csrf_across_all_phase1_to_5_endpoints(
    tmp_path: Path,
) -> None:
    # Loopback-only host binding strictly enforced.
    with pytest.raises(ValueError, match="127.0.0.1"):
        load_settings(host="0.0.0.0", data_dir=tmp_path)
    with pytest.raises(ValueError, match="127.0.0.1"):
        load_settings(host="192.168.1.50", data_dir=tmp_path)

    endpoints: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", "/api/v1/tools/catalog", None),
        ("POST", "/api/v1/commands/route", {"command": "hej"}),
        ("GET", "/api/v1/health", None),
        ("GET", "/api/v1/ai/status", None),
        ("POST", "/api/v1/ai/config", {"model": "gemini-3.5-flash-lite"}),
        ("POST", "/api/v1/ai/test", None),
        ("POST", "/api/v1/ai/chat", {"message": "hej"}),
        ("GET", "/api/v1/voice/status", None),
        ("POST", "/api/v1/voice/settings", {"speech_rate": 1.0}),
        ("POST", "/api/v1/voice/session/start", None),
        ("POST", "/api/v1/voice/session/stop", None),
        ("POST", "/api/v1/voice/interrupt", None),
        ("POST", "/api/v1/voice/speak", {"text": "test"}),
        ("POST", "/api/v1/voice/utterance", {"transcript": "test"}),
        ("GET", "/api/v1/vision/status", None),
        ("POST", "/api/v1/vision/analyze", {"mode": "ocr_only"}),
        ("POST", "/api/v1/plugins", None) if False else ("GET", "/api/v1/plugins", None),
        ("POST", "/api/v1/plugins/refresh", None),
        ("POST", "/api/v1/plugins/text-utils/validate", None),
        ("POST", "/api/v1/system/kill-switch", None),
        ("GET", "/api/v1/system/desktop-settings", None),
        ("POST", "/api/v1/system/desktop-settings", {"autostart_enabled": False}),
        ("GET", "/api/v1/system/clipboard/monitor", None),
        ("GET", "/api/v1/system/metrics", None),
        ("GET", "/api/v1/aether-space/status", None),
        ("GET", "/api/v1/aether-space/frame", None),
        ("POST", "/api/v1/aether-space/settings", {"mirror": True}),
        ("POST", "/api/v1/aether-space/stop", None),
        ("GET", "/api/v1/hand-steering/status", None),
        ("POST", "/api/v1/hand-steering/settings", {"sensitivity": 0.5}),
        ("POST", "/api/v1/hand-steering/stop", None),
    ]

    with _make_client(tmp_path) as client:
        for method, path, body in endpoints:
            # 1. Missing token -> 401
            r_no_auth = client.request(method, path, json=body)
            assert r_no_auth.status_code == 401, f"{method} {path} allowed missing auth"

            # 2. Invalid token -> 401
            r_bad_auth = client.request(
                method, path, json=body, headers={"Authorization": "Bearer wrong_token_value"}
            )
            assert r_bad_auth.status_code == 401, f"{method} {path} allowed invalid token"

            # 3. Disallowed Host header (DNS rebinding) -> 403
            r_bad_host = client.request(
                method, path, json=body, headers={**AUTH_HEADERS, "Host": "evil.attacker.local:8765"}
            )
            assert r_bad_host.status_code == 403, f"{method} {path} allowed evil Host"

            # 4. Disallowed Origin header (CSRF) -> 403
            r_bad_origin = client.request(
                method, path, json=body, headers={**AUTH_HEADERS, "Origin": "https://evil.example.com"}
            )
            assert r_bad_origin.status_code == 403, f"{method} {path} allowed cross-origin Origin"

            # 5. Sec-Fetch-Site: cross-site (CSRF defense-in-depth) -> 403
            r_cross_site = client.request(
                method, path, json=body, headers={**AUTH_HEADERS, "Sec-Fetch-Site": "cross-site"}
            )
            assert r_cross_site.status_code == 403, f"{method} {path} allowed cross-site Sec-Fetch-Site"


def test_audit_09_task_cancellation_halts_remaining_steps_cleanly(tmp_path: Path) -> None:
    with _make_client(tmp_path, step_delay=0.25) as client:
        resp = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom diagnostykę systemu"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        task_id = resp.json()["task"]["id"]

        cancel_resp = client.post(f"/api/v1/tasks/{task_id}/cancel", headers=AUTH_HEADERS)
        assert cancel_resp.status_code == 200

        deadline = time.monotonic() + 5.0
        final_task: dict[str, Any] = {}
        while time.monotonic() < deadline:
            final_task = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS).json()["task"]
            if final_task["status"] in {"cancelled", "completed", "failed"}:
                break
            time.sleep(0.03)

        assert final_task["status"] == "cancelled"
        assert any(step["status"] == "cancelled" for step in final_task["steps"])


def test_audit_10_secrets_masked_across_logs_ocr_secret_store_and_api(tmp_path: Path) -> None:
    # 1. Logging redacts Bearer, X-AETHER-Token, x-goog-api-key, ?key=, and AIza...
    stream = io.StringIO()
    logger = configure_logging(level="INFO", extra_secrets=(TEST_TOKEN,), stream=stream)
    logger.warning(
        "Audit headers: Authorization: Bearer %s | X-AETHER-Token: %s | x-goog-api-key: %s | ?key=%s | raw %s",
        TEST_TOKEN,
        TEST_TOKEN,
        FAKE_GEMINI_KEY,
        FAKE_GEMINI_KEY,
        FAKE_GEMINI_KEY,
    )
    out = stream.getvalue()
    assert TEST_TOKEN not in out
    assert FAKE_GEMINI_KEY not in out
    assert out.count(REDACTED) >= 4

    # 2. Vision OCR error extraction redacts tokens before building observations.
    errs = extract_error_observations(
        f"HTTP 401 Unauthorized X-AETHER-Token: {TEST_TOKEN} key={FAKE_GEMINI_KEY}"
    )
    assert errs
    serialized_errs = json.dumps([e.model_dump() for e in errs])
    assert TEST_TOKEN not in serialized_errs
    assert FAKE_GEMINI_KEY not in serialized_errs
    assert TEST_TOKEN not in redact_text(f"X-AETHER-Token: {TEST_TOKEN}")

    # 3. SecretStore keeps Gemini key outside SQLite and API never echoes it.
    with _make_client(tmp_path) as client:
        r_cfg = client.post(
            "/api/v1/ai/config",
            json={"api_key": FAKE_GEMINI_KEY},
            headers=AUTH_HEADERS,
        )
        assert r_cfg.status_code == 200
        assert FAKE_GEMINI_KEY not in r_cfg.text
        assert FAKE_GEMINI_KEY not in client.get("/api/v1/ai/status", headers=AUTH_HEADERS).text

        db_bytes = (tmp_path / "data" / "aether.db").read_bytes()
        assert FAKE_GEMINI_KEY.encode("utf-8") not in db_bytes
        assert client.app.state.secret_store.get_secret(GEMINI_API_KEY_SECRET) == FAKE_GEMINI_KEY
