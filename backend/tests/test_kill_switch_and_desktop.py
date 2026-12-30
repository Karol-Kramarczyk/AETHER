"""Tests for Module 1 & 2 backend: Global Kill-Switch, Desktop/Tray settings, and Clipboard Quick Actions."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.providers.gemini import GeminiProvider
from aether.api.server import create_app
from aether.browser.adapter import BrowserAdapter
from aether.browser.models import BrowserAgentArgs
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.core.autostart import AutostartService, MemoryRunRegistry
from aether.sandbox.runner import execute_ephemeral_script

TEST_TOKEN = "aether_kill_switch_test_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyKillSwitchClipboardTestKey0123456789AB"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


class _SpyBrowserAdapter(BrowserAdapter):
    def __init__(self) -> None:
        self.abort_calls = 0

    def execute(self, args: BrowserAgentArgs, *, allowed_private_hosts=(), dns_resolver=None) -> dict[str, Any]:
        return {"supported": True, "url": args.url}

    def abort_active_sessions(self) -> int:
        self.abort_calls += 1
        return 1


def _make_mock_gemini(captured_bodies: list[dict[str, Any]]) -> GeminiProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(":generateContent"):
            body = json.loads(request.content.decode("utf-8"))
            captured_bodies.append(body)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [{"text": "Poprawiony i zwięzły tekst wynikowy."}],
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"models": []})

    return GeminiProvider(
        api_key_provider=lambda: FAKE_GEMINI_KEY,
        transport=httpx.MockTransport(handler),
        retry_delays=(),
    )


def test_global_kill_switch_cancels_tasks_kills_sandbox_aborts_browser_and_stops_voice(
    tmp_path: Path,
) -> None:
    spy_browser = _SpyBrowserAdapter()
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
        task_step_delay_seconds=0.4,
        browser_adapter=spy_browser,
    )

    with TestClient(app, base_url=BASE_URL) as client:
        # Unauthenticated Kill-Switch must be rejected (401).
        assert client.post("/api/v1/system/kill-switch").status_code == 401

        # 1. Start a slow task + active voice session + real sleeping sandbox python -I subprocess.
        t_resp = client.post(
            "/api/v1/tasks",
            json={"command": "Uruchom diagnostykę systemu"},
            headers=AUTH_HEADERS,
        )
        assert t_resp.status_code == 201
        task_id = t_resp.json()["task"]["id"]

        v_resp = client.post("/api/v1/voice/session/start", headers=AUTH_HEADERS)
        assert v_resp.status_code == 200
        assert v_resp.json()["session_active"] is True

        sandbox_result_holder: list[Any] = []

        def _run_slow_sandbox() -> None:
            res = execute_ephemeral_script(
                "import time\ntime.sleep(8)\nprint('should-be-killed')\n",
                allowed_root=tmp_path / "workspace",
                allow_write=False,
                timeout_seconds=12,
            )
            sandbox_result_holder.append(res)

        sb_thread = threading.Thread(target=_run_slow_sandbox, daemon=True)
        sb_thread.start()
        time.sleep(0.25)

        # 2. Trigger Global Kill-Switch (Ctrl+Alt+F9).
        ks = client.post("/api/v1/system/kill-switch", headers=AUTH_HEADERS)
        assert ks.status_code == 200
        body = ks.json()
        assert body["triggered"] is True
        assert body["orb_state"] == "idle"
        assert task_id in body["cancelled_tasks"]
        assert body["killed_sandbox_processes"] >= 1
        assert body["aborted_browser_sessions"] >= 1
        assert body["voice_stopped"] is True
        assert spy_browser.abort_calls == 1

        sb_thread.join(timeout=4.0)
        assert sandbox_result_holder
        assert sandbox_result_holder[0].ok is False

        # Voice session is stopped and Orb status returns to idle.
        assert client.get("/api/v1/voice/status", headers=AUTH_HEADERS).json()["session_active"] is False
        assert client.get("/api/v1/status", headers=AUTH_HEADERS).json()["orb_state"] == "idle"

        # Audit event recorded.
        sec_events = client.get("/api/v1/permissions/events", headers=AUTH_HEADERS).json()["events"]
        assert any(ev["decision"] == "kill_switch_triggered" for ev in sec_events)


def test_desktop_settings_and_clipboard_quick_actions_privacy_invariant(tmp_path: Path) -> None:
    captured_gemini: list[dict[str, Any]] = []
    clipboard_holder = {"text": f"Popraw ten tekst bez sekretu ghp_ClipboardSecretToken0123456789 oraz {TEST_TOKEN}"}

    secret_store = SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False)
    secret_store.set_secret(GEMINI_API_KEY_SECRET, FAKE_GEMINI_KEY)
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
        ai_provider=_make_mock_gemini(captured_gemini),
        secret_store=secret_store,
        clipboard_reader=lambda: clipboard_holder["text"],
        autostart=AutostartService(MemoryRunRegistry(), executable=sys.executable),
    )

    with TestClient(app, base_url=BASE_URL) as client:
        # 1. Defaults: autostart OFF, clipboard quick actions OFF, always-on-top ON.
        ds0 = client.get("/api/v1/system/desktop-settings", headers=AUTH_HEADERS).json()
        assert ds0["autostart_enabled"] is False
        assert ds0["clipboard_quick_actions_enabled"] is False
        assert ds0["floating_orb_always_on_top"] is True

        # Monitor when disabled returns enabled=False and makes ZERO Gemini calls.
        m0 = client.get("/api/v1/system/clipboard/monitor", headers=AUTH_HEADERS).json()
        assert m0["enabled"] is False
        assert m0["has_text"] is False
        assert captured_gemini == []

        # 2. Enable clipboard quick actions & autostart.
        ds1 = client.post(
            "/api/v1/system/desktop-settings",
            json={"autostart_enabled": True, "clipboard_quick_actions_enabled": True},
            headers=AUTH_HEADERS,
        ).json()
        assert ds1["autostart_enabled"] is True
        assert ds1["clipboard_quick_actions_enabled"] is True

        # Monitor when enabled computes hash + redacted preview and STILL makes ZERO Gemini calls!
        m1 = client.get("/api/v1/system/clipboard/monitor", headers=AUTH_HEADERS).json()
        assert m1["enabled"] is True
        assert m1["has_text"] is True
        assert m1["sequence_hash"]
        assert "ghp_ClipboardSecretToken0123456789" not in (m1["preview"] or "")
        assert TEST_TOKEN not in (m1["preview"] or "")
        assert captured_gemini == []

        # 3. A click on 'fix' only asks; the masked text leaves the computer after consent on the TaskTile.
        qa = client.post(
            "/api/v1/system/clipboard/quick-action",
            json={"action": "fix"},
            headers=AUTH_HEADERS,
        )
        assert qa.status_code == 201
        task_id = qa.json()["task"]["id"]
        deadline = time.monotonic() + 5
        while not (pending := app.state.store.list_pending_approvals()) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert pending[0]["risk_level"] == "R2"
        assert pending[0]["sends_data_externally"] is True
        assert "[REDACTED]" in pending[0]["expected_effect"]
        assert "ghp_ClipboardSecretToken0123456789" not in json.dumps(pending[0])
        assert captured_gemini == []
        decide = f"/api/v1/permissions/approvals/{pending[0]['id']}/decide"
        client.post(decide, json={"approved": True}, headers=AUTH_HEADERS)
        while (task := app.state.task_manager.get_task(task_id))["status"] not in {"completed", "failed"}:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert task["result"]["content"] == "Poprawiony i zwięzły tekst wynikowy."
        assert len(captured_gemini) == 1

        sent_payload = json.dumps(captured_gemini[0])
        assert "ghp_ClipboardSecretToken0123456789" not in sent_payload
        assert TEST_TOKEN not in sent_payload
        assert "[REDACTED]" in sent_payload
