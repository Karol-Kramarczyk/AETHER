"""Comprehensive tests for Phase 2 Deep Windows Control tools and security invariants."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from aether.ai.intent import build_intent_system_prompt
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.core.permissions.manager import (
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.database.sqlite_store import SQLiteStore
from aether.tools.builtin import build_default_tool_registry
from aether.tools.deep_windows import (
    CRITICAL_PROCESS_DENYLIST,
    LinuxFallbackPlatformAdapter,
    ProcessesArgs,
    Win32WindowsPlatformAdapter,
    WindowsPlatformAdapter,
    _processes_handler,
    is_critical_pid,
    is_critical_process_name,
)
from aether.tools.models import (
    RiskLevel,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolValidationError,
)


class MockWindowsPlatformAdapter(WindowsPlatformAdapter):
    """Deterministic in-memory Windows 11 adapter for cross-platform unit & integration tests."""

    def __init__(self) -> None:
        self.monitors: list[dict[str, Any]] = [
            {
                "index": 1,
                "primary": True,
                "bounds": {"left": 0, "top": 0, "right": 1920, "bottom": 1080},
                "work_area": {"left": 0, "top": 0, "right": 1920, "bottom": 1040},
            },
            {
                "index": 2,
                "primary": False,
                "bounds": {"left": 1920, "top": 0, "right": 3840, "bottom": 1080},
                "work_area": {"left": 1920, "top": 0, "right": 3840, "bottom": 1040},
            },
        ]
        self.windows: list[dict[str, Any]] = [
            {
                "hwnd": 1001,
                "title": "Google Chrome — AETHER Docs",
                "pid": 2100,
                "process_name": "chrome.exe",
                "rect": {"left": 100, "top": 100, "right": 1100, "bottom": 800},
                "monitor_index": 1,
            },
            {
                "hwnd": 1002,
                "title": "Spotify Premium",
                "pid": 2200,
                "process_name": "Spotify.exe",
                "rect": {"left": 2000, "top": 50, "right": 3200, "bottom": 900},
                "monitor_index": 2,
            },
        ]
        self.master_volume: int = 65
        self.master_muted: bool = False
        self.app_audio: dict[str, dict[str, Any]] = {
            "spotify.exe": {"volume": 80, "muted": False},
            "discord.exe": {"volume": 50, "muted": False},
        }
        self.processes: list[dict[str, Any]] = [
            {"pid": 4, "name": "System", "cpu_percent": 1.2, "memory_mb": 12.0, "memory_percent": 0.1},
            {"pid": 612, "name": "lsass.exe", "cpu_percent": 0.4, "memory_mb": 42.0, "memory_percent": 0.3},
            {"pid": 700, "name": "csrss.exe", "cpu_percent": 0.2, "memory_mb": 18.0, "memory_percent": 0.1},
            {"pid": 2100, "name": "chrome.exe", "cpu_percent": 14.5, "memory_mb": 1450.0, "memory_percent": 9.1},
            {"pid": 3001, "name": "python.exe", "cpu_percent": 32.0, "memory_mb": 420.0, "memory_percent": 2.6},
            {"pid": 4242, "name": "notepad.exe", "cpu_percent": 0.1, "memory_mb": 28.5, "memory_percent": 0.2},
        ]
        self.terminated_calls: list[dict[str, Any]] = []
        self.clipboard_text: str = "Zwykły tekst ze schowka"

    @property
    def platform_name(self) -> str:
        return "windows"

    def list_windows(self) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": True,
            "windows": list(self.windows),
            "monitors": list(self.monitors),
            "message": None,
        }

    def move_or_snap_window(
        self,
        *,
        action: Literal["move", "snap"],
        title: str,
        monitor_index: int | None = None,
        snap_position: Literal["left", "right", "maximize", "center"] | None = None,
    ) -> dict[str, Any]:
        if monitor_index is not None and not (1 <= monitor_index <= len(self.monitors)):
            raise ToolExecutionError(
                f"Nieprawidłowy numer monitora: {monitor_index} (dostępne monitory: 1–{len(self.monitors)})."
            )
        needle = title.lower()
        match = next(
            (
                w
                for w in self.windows
                if needle in w["title"].lower() or needle in w["process_name"].lower()
            ),
            None,
        )
        if match is None:
            raise ToolExecutionError(f"Nie znaleziono widocznego okna pasującego do '{title}'.")

        target_idx = monitor_index or match["monitor_index"]
        wa = self.monitors[target_idx - 1]["work_area"]
        wa_w = wa["right"] - wa["left"]
        wa_h = wa["bottom"] - wa["top"]
        eff_snap = snap_position or ("maximize" if action == "snap" else "center")
        if eff_snap == "left":
            rect = {"left": wa["left"], "top": wa["top"], "right": wa["left"] + wa_w // 2, "bottom": wa["bottom"]}
        elif eff_snap == "right":
            rect = {"left": wa["left"] + wa_w // 2, "top": wa["top"], "right": wa["right"], "bottom": wa["bottom"]}
        elif eff_snap == "maximize":
            rect = dict(wa)
        else:
            rect = {
                "left": wa["left"] + 160,
                "top": wa["top"] + 80,
                "right": wa["right"] - 160,
                "bottom": wa["bottom"] - 80,
            }
        match["monitor_index"] = target_idx
        match["rect"] = rect
        return {
            "platform": self.platform_name,
            "supported": True,
            "moved": True,
            "action": action,
            "hwnd": match["hwnd"],
            "title": match["title"],
            "process_name": match["process_name"],
            "monitor_index": target_idx,
            "snap_position": eff_snap,
            "rect": rect,
            "message": None,
        }

    def audio_control(
        self,
        *,
        action: Literal["get", "set", "mute", "unmute"],
        volume: int | None = None,
        app_name: str | None = None,
    ) -> dict[str, Any]:
        if not app_name:
            if action == "set":
                assert volume is not None
                self.master_volume = volume
            elif action == "mute":
                self.master_muted = True
            elif action == "unmute":
                self.master_muted = False
            return {
                "platform": self.platform_name,
                "supported": True,
                "action": action,
                "target": "master",
                "app_name": None,
                "volume": self.master_volume,
                "muted": self.master_muted,
                "message": None,
            }

        needle = app_name.strip().lower().removesuffix(".exe")
        key = next((k for k in self.app_audio if k.removesuffix(".exe") == needle), None)
        if key is None:
            raise ToolExecutionError(f"Nie znaleziono aktywnej sesji audio dla aplikacji '{app_name}'.")
        session = self.app_audio[key]
        if action == "set":
            assert volume is not None
            session["volume"] = volume
        elif action == "mute":
            session["muted"] = True
        elif action == "unmute":
            session["muted"] = False
        return {
            "platform": self.platform_name,
            "supported": True,
            "action": action,
            "target": "application",
            "app_name": app_name,
            "matched_processes": [key],
            "volume": session["volume"],
            "muted": session["muted"],
            "message": None,
        }

    def list_top_processes(
        self,
        *,
        sort_by: Literal["cpu", "ram"] = "ram",
        limit: int = 10,
    ) -> dict[str, Any]:
        key_fn = (
            (lambda p: p["cpu_percent"]) if sort_by == "cpu" else (lambda p: p["memory_mb"])
        )
        ordered = sorted(self.processes, key=key_fn, reverse=True)[:limit]
        return {
            "platform": self.platform_name,
            "supported": True,
            "sort_by": sort_by,
            "limit": limit,
            "processes": ordered,
            "total_scanned": len(self.processes),
            "message": None,
        }

    def get_process_by_pid(self, pid: int) -> dict[str, Any] | None:
        return next((p for p in self.processes if p["pid"] == pid), None)

    def find_processes_by_name(self, process_name: str) -> list[dict[str, Any]]:
        needle = process_name.strip().lower().removesuffix(".exe")
        return [
            {"pid": p["pid"], "name": p["name"]}
            for p in self.processes
            if p["name"].lower().removesuffix(".exe") == needle
        ]

    def terminate_process(
        self,
        *,
        process_name: str | None = None,
        pid: int | None = None,
    ) -> dict[str, Any]:
        self.terminated_calls.append({"process_name": process_name, "pid": pid})
        if pid is not None:
            found = self.get_process_by_pid(pid)
            if not found:
                raise ToolExecutionError(f"Nie znaleziono procesu o PID {pid}.")
            self.processes = [p for p in self.processes if p["pid"] != pid]
            return {
                "platform": self.platform_name,
                "supported": True,
                "terminated": [{"pid": found["pid"], "name": found["name"]}],
                "count": 1,
                "message": None,
            }
        assert process_name is not None
        matches = self.find_processes_by_name(process_name)
        if not matches:
            raise ToolExecutionError(f"Nie znaleziono procesu '{process_name}'.")
        pids = {m["pid"] for m in matches}
        self.processes = [p for p in self.processes if p["pid"] not in pids]
        return {
            "platform": self.platform_name,
            "supported": True,
            "terminated": matches,
            "count": len(matches),
            "message": None,
        }

    def read_clipboard(self) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": True,
            "text": self.clipboard_text,
            "message": None,
        }

    def write_clipboard(self, text: str) -> dict[str, Any]:
        self.clipboard_text = text
        return {
            "platform": self.platform_name,
            "supported": True,
            "written": True,
            "message": None,
        }

    def get_network_diagnostics(self) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": True,
            "hostname": "AETHER-WIN11",
            "local_ips": ["192.168.1.42"],
            "interfaces": [
                {
                    "name": "Ethernet",
                    "is_up": True,
                    "speed_mbps": 1000,
                    "ipv4": ["192.168.1.42"],
                    "ipv6": [],
                }
            ],
            "interface_count": 1,
            "has_local_network": True,
            "method": "mock",
        }

    def get_gpu_diagnostics(self) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": True,
            "available": True,
            "source": "nvidia-smi",
            "gpus": [
                {
                    "name": "NVIDIA GeForce GTX 1650 SUPER",
                    "vram_used_mb": 1420,
                    "vram_total_mb": 4096,
                    "utilization_percent": 18,
                    "temperature_c": 46,
                }
            ],
            "message": None,
        }


def _make_env(
    tmp_path: Path,
    adapter: WindowsPlatformAdapter | None = None,
) -> tuple[SQLiteStore, Any, PermissionManager, ToolExecutionContext]:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    pm = PermissionManager(store, registry)
    ctx_holder: dict[str, ToolExecutionContext] = {}
    ctx = ToolExecutionContext(
        workspace_notes_dir=tmp_path / "workspace_notes",
        workspace_dir=tmp_path / "workspace",
        allowed_read_roots=(tmp_path / "workspace", tmp_path / "workspace_notes"),
        allowed_write_roots=(tmp_path / "workspace", tmp_path / "workspace_notes"),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {"database": {"exists": True}, "tools": []},
        registry_summary_provider=lambda: registry.list_tools(ctx_holder["ctx"]),
        memory_search_provider=lambda q, c: {"entries": [], "tasks": []},
        memory_remember_provider=lambda k, t, c: {"id": "1", "title": t},
        vision_analyze_provider=lambda m, p: {
            "used_cloud": False,
            "screenshot_saved": False,
            "disclaimer": "Obserwacja pomocnicza",
        },
        deep_windows_adapter=adapter,
    )
    ctx_holder["ctx"] = ctx
    return store, registry, pm, ctx


def _create_task(store: SQLiteStore, task_id: str) -> None:
    store.create_task(
        task_id=task_id,
        session_id=None,
        command="deep_windows test",
        title="Test Deep Windows",
        task_type="test",
        status="running",
    )


def _run_allowed(
    pm: PermissionManager,
    registry: Any,
    ctx: ToolExecutionContext,
    tool_name: str,
    raw_args: dict[str, Any],
    task_id: str = "t-1",
    step_id: str = "s-1",
) -> dict[str, Any]:
    auth = pm.evaluate_and_authorize(
        tool_name=tool_name,
        raw_args=raw_args,
        ctx=ctx,
        task_id=task_id,
        step_id=step_id,
    )
    assert auth.decision == PermissionDecisionKind.ALLOW
    assert auth.auth_token is not None
    return registry.execute(
        auth.spec,
        auth.parsed_args,
        ctx,
        auth_token=auth.auth_token,
        verify_token=pm.verify_and_burn_token,
    )


# ---------------------------------------------------------------------------
# 1. Window Management Tests (windows.windows)
# ---------------------------------------------------------------------------


def test_windows_list_move_and_snap_across_monitors(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-win")

    listed = _run_allowed(pm, registry, ctx, "windows.windows", {"action": "list"}, task_id="t-win", step_id="s1")
    assert listed["supported"] is True
    assert listed["window_count"] == 2
    assert listed["monitor_count"] == 2

    # Move Chrome from monitor 1 to monitor 2.
    moved = _run_allowed(
        pm,
        registry,
        ctx,
        "windows.windows",
        {"action": "move", "title": "Chrome", "monitor_index": 2},
        task_id="t-win",
        step_id="s2",
    )
    assert moved["moved"] is True
    assert moved["monitor_index"] == 2
    assert moved["rect"]["left"] >= 1920

    # Snap Spotify to left half of monitor 1.
    snapped = _run_allowed(
        pm,
        registry,
        ctx,
        "windows.windows",
        {"action": "snap", "title": "Spotify", "monitor_index": 1, "snap_position": "left"},
        task_id="t-win",
        step_id="s3",
    )
    assert snapped["moved"] is True
    assert snapped["monitor_index"] == 1
    assert snapped["snap_position"] == "left"
    assert snapped["rect"] == {"left": 0, "top": 0, "right": 960, "bottom": 1040}


def test_windows_invalid_monitor_index_and_missing_title_validation(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-win-err")

    # Pydantic rejects monitor_index < 1 or > 16 and extra unknown fields.
    for bad_idx in (0, -1, 17):
        with pytest.raises(ToolValidationError):
            pm.evaluate_and_authorize(
                tool_name="windows.windows",
                raw_args={"action": "move", "title": "Chrome", "monitor_index": bad_idx},
                ctx=ctx,
                task_id="t-win-err",
                step_id=f"bad-{bad_idx}",
            )

    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="windows.windows",
            raw_args={"action": "list", "unexpected": True},
            ctx=ctx,
            task_id="t-win-err",
            step_id="extra",
        )

    # Missing title for move/snap rejected by scope_validator.
    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="windows.windows",
            raw_args={"action": "move", "monitor_index": 2},
            ctx=ctx,
            task_id="t-win-err",
            step_id="no-title",
        )

    # Monitor index 3 exceeds the 2 available monitors on the adapter.
    auth = pm.evaluate_and_authorize(
        tool_name="windows.windows",
        raw_args={"action": "move", "title": "Chrome", "monitor_index": 3},
        ctx=ctx,
        task_id="t-win-err",
        step_id="oob-mon",
    )
    assert auth.auth_token is not None
    with pytest.raises(ToolExecutionError, match="Nieprawidłowy numer monitora"):
        registry.execute(
            auth.spec,
            auth.parsed_args,
            ctx,
            auth_token=auth.auth_token,
            verify_token=pm.verify_and_burn_token,
        )


# ---------------------------------------------------------------------------
# 2. Audio Mixer Tests (windows.audio)
# ---------------------------------------------------------------------------


def test_audio_master_and_per_app_controls_and_validation(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-audio")

    # Master get/set/mute/unmute.
    got = _run_allowed(pm, registry, ctx, "windows.audio", {"action": "get"}, task_id="t-audio", step_id="a1")
    assert got["volume"] == 65 and got["muted"] is False

    set_res = _run_allowed(
        pm, registry, ctx, "windows.audio", {"action": "set", "volume": 40}, task_id="t-audio", step_id="a2"
    )
    assert set_res["volume"] == 40 and adapter.master_volume == 40

    muted = _run_allowed(pm, registry, ctx, "windows.audio", {"action": "mute"}, task_id="t-audio", step_id="a3")
    assert muted["muted"] is True

    unmuted = _run_allowed(pm, registry, ctx, "windows.audio", {"action": "unmute"}, task_id="t-audio", step_id="a4")
    assert unmuted["muted"] is False

    # Per-app volume control: Spotify -> 15%.
    spotify_res = _run_allowed(
        pm,
        registry,
        ctx,
        "windows.audio",
        {"action": "set", "app_name": "spotify", "volume": 15},
        task_id="t-audio",
        step_id="a5",
    )
    assert spotify_res["supported"] is True
    assert spotify_res["volume"] == 15
    assert adapter.app_audio["spotify.exe"]["volume"] == 15
    assert adapter.master_volume == 40  # Master unchanged!

    # Out-of-range volume rejected by Pydantic (-1, 101).
    for bad_vol in (-1, 101):
        with pytest.raises(ToolValidationError):
            pm.evaluate_and_authorize(
                tool_name="windows.audio",
                raw_args={"action": "set", "volume": bad_vol},
                ctx=ctx,
                task_id="t-audio",
                step_id=f"bad-vol-{bad_vol}",
            )

    # `set` without volume rejected by scope_validator.
    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="windows.audio",
            raw_args={"action": "set", "app_name": "spotify"},
            ctx=ctx,
            task_id="t-audio",
            step_id="missing-vol",
        )


# ---------------------------------------------------------------------------
# 3. Processes & Critical R4 Denylist Tests (windows.processes)
# ---------------------------------------------------------------------------


def test_processes_top_by_ram_and_cpu(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-proc-top")

    by_ram = _run_allowed(
        pm,
        registry,
        ctx,
        "windows.processes",
        {"action": "top", "sort_by": "ram", "limit": 3},
        task_id="t-proc-top",
        step_id="ram",
    )
    assert by_ram["processes"][0]["name"] == "chrome.exe"
    assert len(by_ram["processes"]) == 3

    by_cpu = _run_allowed(
        pm,
        registry,
        ctx,
        "windows.processes",
        {"action": "top", "sort_by": "cpu", "limit": 2},
        task_id="t-proc-top",
        step_id="cpu",
    )
    assert by_cpu["processes"][0]["name"] == "python.exe"
    assert len(by_cpu["processes"]) == 2


def test_processes_normal_terminate_escalates_to_r2_and_executes_after_approval(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-proc-r2")

    auth = pm.evaluate_and_authorize(
        tool_name="windows.processes",
        raw_args={"action": "terminate", "process_name": "notepad.exe"},
        ctx=ctx,
        task_id="t-proc-r2",
        step_id="s-term",
    )
    assert auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert auth.approval_request is not None
    assert auth.approval_request["risk_level"] == RiskLevel.R2.value
    assert auth.approval_request["reversible"] is False
    assert adapter.terminated_calls == []

    # Approve and consume one-time token -> terminates notepad.exe.
    approval_id = auth.approval_request["id"]
    pm.decide_approval(approval_id, approved=True, reason="Użytkownik potwierdził")
    token = pm.consume_approval_and_issue_token(
        approval_id,
        task_id="t-proc-r2",
        step_id="s-term",
        spec=auth.spec,
        parsed_args=auth.parsed_args,
    )
    out = registry.execute(
        auth.spec,
        auth.parsed_args,
        ctx,
        auth_token=token,
        verify_token=pm.verify_and_burn_token,
    )
    assert out["supported"] is True
    assert out["count"] == 1
    assert out["terminated"][0]["name"] == "notepad.exe"
    assert adapter.get_process_by_pid(4242) is None


@pytest.mark.parametrize(
    "raw_args",
    [
        {"action": "terminate", "process_name": "csrss.exe"},
        {"action": "terminate", "process_name": "CSRSS"},
        {"action": "terminate", "process_name": "lsass.exe"},
        {"action": "terminate", "process_name": "LsAsS"},
        {"action": "terminate", "process_name": r"C:\Windows\System32\lsass.exe"},
        {"action": "terminate", "process_name": "wininit.exe"},
        {"action": "terminate", "process_name": "wininit"},
        {"action": "terminate", "process_name": "services.exe"},
        {"action": "terminate", "process_name": "services"},
        {"action": "terminate", "process_name": "smss.exe"},
        {"action": "terminate", "process_name": "smss"},
        {"action": "terminate", "process_name": "System"},
        {"action": "terminate", "process_name": "system idle process"},
        {"action": "terminate", "process_name": "explorer.exe"},
        {"action": "terminate", "process_name": "Explorer"},
        {"action": "terminate", "process_name": "svchost.exe"},
        {"action": "terminate", "process_name": "winlogon.exe"},
        {"action": "terminate", "process_name": "dwm.exe"},
        {"action": "terminate", "pid": 0},
        {"action": "terminate", "pid": 4},
        {"action": "terminate", "pid": os.getpid()},
        # Critical process targeted strictly by PID (612 -> lsass.exe, 700 -> csrss.exe in mock adapter)!
        {"action": "terminate", "pid": 612},
        {"action": "terminate", "pid": 700},
    ],
)
def test_processes_critical_processes_hard_blocked_at_r4(
    tmp_path: Path, raw_args: dict[str, Any]
) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, _registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-proc-r4")

    with pytest.raises(PermissionDeniedError, match="R4"):
        pm.evaluate_and_authorize(
            tool_name="windows.processes",
            raw_args=raw_args,
            ctx=ctx,
            task_id="t-proc-r4",
            step_id="s-r4",
        )

    # Zero pending approvals created; security event explicitly logs blocked_r4; adapter untouched.
    assert store.list_pending_approvals() == []
    events = store.list_security_events(limit=5)
    assert any(ev["decision"] == "blocked_r4" and ev["risk_level"] == "R4" for ev in events)
    assert adapter.terminated_calls == []

    # Defense-in-depth: direct handler call ALSO refuses critical process!
    parsed = ProcessesArgs.model_validate(raw_args)
    with pytest.raises(ToolExecutionError, match="R4"):
        _processes_handler(parsed, ctx)
    assert adapter.terminated_calls == []


def test_critical_denylist_helpers_and_adapter_defense_in_depth() -> None:
    for entry in CRITICAL_PROCESS_DENYLIST:
        assert is_critical_process_name(entry) is True
        assert is_critical_process_name(entry.upper()) is True
        assert is_critical_process_name(entry.removesuffix(".exe")) is True

    assert is_critical_process_name("notepad.exe") is False
    assert is_critical_pid(0) is True
    assert is_critical_pid(4) is True
    assert is_critical_pid(os.getpid()) is True
    assert is_critical_pid(999999) is False

    # Direct adapter calls also refuse critical targets.
    for adapter in (Win32WindowsPlatformAdapter(), LinuxFallbackPlatformAdapter()):
        with pytest.raises(ToolExecutionError, match="R4"):
            adapter.terminate_process(process_name="lsass.exe")
        with pytest.raises(ToolExecutionError, match="R4"):
            adapter.terminate_process(pid=4)


# ---------------------------------------------------------------------------
# 4. Clipboard Tests (windows.clipboard) — R1 read masking, R2 write approval
# ---------------------------------------------------------------------------


def test_clipboard_read_masks_secrets_and_sets_redacted_flag(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-clip-read")

    # Plain non-secret text -> redacted=False.
    adapter.clipboard_text = "Spotkanie o 15:00 w sali B"
    plain_out = _run_allowed(
        pm, registry, ctx, "windows.clipboard", {"action": "read"}, task_id="t-clip-read", step_id="c1"
    )
    assert plain_out["redacted"] is False
    assert plain_out["text"] == "Spotkanie o 15:00 w sali B"

    # Secret text containing Gemini key, Bearer token, and api_key=... -> redacted=True and zero leakage!
    fake_gemini = "AIzaSyDeepWindowsTestSecretKey0123456789"
    fake_bearer = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.fake_payload_token"
    fake_apikey = "sk_live_supersecret_987654321"
    adapter.clipboard_text = (
        f"key={fake_gemini}\nAuthorization: Bearer {fake_bearer}\napi_key={fake_apikey}"
    )

    secret_out = _run_allowed(
        pm, registry, ctx, "windows.clipboard", {"action": "read"}, task_id="t-clip-read", step_id="c2"
    )
    assert secret_out["redacted"] is True
    assert REDACTED in secret_out["text"]
    for leaked in (fake_gemini, fake_bearer, fake_apikey):
        assert leaked not in secret_out["text"]
        assert leaked not in secret_out["summary"]


def test_clipboard_write_requires_r2_approval_and_redacts_preview(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-clip-write")

    fake_secret = "AIzaSyClipboardWriteFakeKey012345678901"
    payload_text = f"Token testowy: {fake_secret} oraz Bearer secret_bearer_token_abc123"

    auth = pm.evaluate_and_authorize(
        tool_name="windows.clipboard",
        raw_args={"action": "write", "text": payload_text},
        ctx=ctx,
        task_id="t-clip-write",
        step_id="cw1",
    )
    assert auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert auth.approval_request is not None
    assert auth.approval_request["risk_level"] == RiskLevel.R2.value
    # Approval expected_effect masks secrets!
    assert fake_secret not in auth.approval_request["expected_effect"]
    assert "secret_bearer_token_abc123" not in auth.approval_request["expected_effect"]

    approval_id = auth.approval_request["id"]
    pm.decide_approval(approval_id, approved=True, reason="OK")
    token = pm.consume_approval_and_issue_token(
        approval_id,
        task_id="t-clip-write",
        step_id="cw1",
        spec=auth.spec,
        parsed_args=auth.parsed_args,
    )
    out = registry.execute(
        auth.spec,
        auth.parsed_args,
        ctx,
        auth_token=token,
        verify_token=pm.verify_and_burn_token,
    )
    assert out["written"] is True
    assert out["redacted"] is True
    assert adapter.clipboard_text == payload_text
    # Result preview & summary NEVER leak raw secret!
    assert fake_secret not in out["preview"]
    assert fake_secret not in out["summary"]
    assert "secret_bearer_token_abc123" not in out["preview"]
    assert "secret_bearer_token_abc123" not in out["summary"]

    # Empty write rejected by scope; > 16000 chars rejected by Pydantic.
    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="windows.clipboard",
            raw_args={"action": "write"},
            ctx=ctx,
            task_id="t-clip-write",
            step_id="cw-empty",
        )
    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="windows.clipboard",
            raw_args={"action": "write", "text": "x" * 16001},
            ctx=ctx,
            task_id="t-clip-write",
            step_id="cw-long",
        )


# ---------------------------------------------------------------------------
# 5. Network & GPU Diagnostics Tests (windows.net_gpu_diag)
# ---------------------------------------------------------------------------


def test_net_gpu_diag_with_mock_windows_adapter(tmp_path: Path) -> None:
    adapter = MockWindowsPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-diag")

    all_out = _run_allowed(
        pm, registry, ctx, "windows.net_gpu_diag", {"scope": "all"}, task_id="t-diag", step_id="d1"
    )
    assert all_out["network"]["hostname"] == "AETHER-WIN11"
    assert all_out["gpu"]["available"] is True
    assert "GTX 1650 SUPER" in all_out["gpu"]["gpus"][0]["name"]

    net_only = _run_allowed(
        pm, registry, ctx, "windows.net_gpu_diag", {"scope": "network"}, task_id="t-diag", step_id="d2"
    )
    assert net_only["network"] is not None
    assert net_only["gpu"] is None

    gpu_only = _run_allowed(
        pm, registry, ctx, "windows.net_gpu_diag", {"scope": "gpu"}, task_id="t-diag", step_id="d3"
    )
    assert gpu_only["network"] is None
    assert gpu_only["gpu"]["gpus"][0]["vram_total_mb"] == 4096


# ---------------------------------------------------------------------------
# 6. Real LinuxFallbackPlatformAdapter & Missing-Win32 Resilience Tests
# ---------------------------------------------------------------------------


def test_linux_fallback_adapter_honest_responses_without_win32(tmp_path: Path) -> None:
    fallback = LinuxFallbackPlatformAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, fallback)
    _create_task(store, "t-linux")

    win_list = _run_allowed(
        pm, registry, ctx, "windows.windows", {"action": "list"}, task_id="t-linux", step_id="l1"
    )
    assert win_list["platform"] == "linux"
    assert win_list["supported"] is False
    assert win_list["windows"] == []

    win_move = _run_allowed(
        pm,
        registry,
        ctx,
        "windows.windows",
        {"action": "move", "title": "Chrome", "monitor_index": 2},
        task_id="t-linux",
        step_id="l2",
    )
    assert win_move["platform"] == "linux"
    assert win_move["supported"] is False
    assert win_move["moved"] is False

    audio = _run_allowed(
        pm, registry, ctx, "windows.audio", {"action": "set", "volume": 20}, task_id="t-linux", step_id="l3"
    )
    assert audio["platform"] == "linux"
    assert audio["supported"] is False
    assert audio["volume"] is None

    clip_read = _run_allowed(
        pm, registry, ctx, "windows.clipboard", {"action": "read"}, task_id="t-linux", step_id="l4"
    )
    assert clip_read["platform"] == "linux"
    assert clip_read["supported"] is False

    # Processes top works safely on Linux via psutil or /proc.
    proc_top = _run_allowed(
        pm, registry, ctx, "windows.processes", {"action": "top", "limit": 5}, task_id="t-linux", step_id="l5"
    )
    assert proc_top["platform"] == "linux"
    assert isinstance(proc_top["processes"], list)

    # Processes terminate on Linux fallback still hard-blocks R4 critical processes!
    with pytest.raises(PermissionDeniedError, match="R4"):
        pm.evaluate_and_authorize(
            tool_name="windows.processes",
            raw_args={"action": "terminate", "process_name": "systemd"},
            ctx=ctx,
            task_id="t-linux",
            step_id="l6",
        )

    # Local network & GPU diagnostics work safely on Linux without crashing.
    diag = _run_allowed(
        pm, registry, ctx, "windows.net_gpu_diag", {"scope": "all"}, task_id="t-linux", step_id="l7"
    )
    assert diag["platform"] == "linux"
    assert isinstance(diag["network"]["hostname"], str) and diag["network"]["hostname"]
    assert isinstance(diag["gpu"]["gpus"], list)


@pytest.mark.skipif(os.name == "nt", reason="Verifies graceful degradation when Win32 libs are absent on Linux")
def test_win32_adapter_does_not_crash_when_win32_libs_missing() -> None:
    adapter = Win32WindowsPlatformAdapter()
    assert adapter.list_windows()["supported"] is False
    assert adapter.move_or_snap_window(action="move", title="Chrome", monitor_index=1)["supported"] is False
    assert adapter.audio_control(action="get")["supported"] is False
    assert adapter.read_clipboard()["supported"] is False
    assert adapter.write_clipboard("hello")["supported"] is False


# ---------------------------------------------------------------------------
# 7. Router Catalog, Prompt Size Budget & FastAPI Wiring Tests
# ---------------------------------------------------------------------------


def test_deep_windows_tools_registered_in_router_catalog_within_prompt_budget(tmp_path: Path) -> None:
    _store, registry, _pm, ctx = _make_env(tmp_path, MockWindowsPlatformAdapter())

    expected_tools = {
        "windows.windows",
        "windows.audio",
        "windows.processes",
        "windows.clipboard",
        "windows.net_gpu_diag",
    }

    router_catalog = registry.build_router_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    router_names = {item["name"] for item in router_catalog}
    assert expected_tools.issubset(router_names)

    full_catalog = registry.build_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    by_name = {item["name"]: item for item in full_catalog}
    for name in expected_tools:
        entry = by_name[name]
        assert entry["risk_level"] == "R1"
        assert len(entry["short_description"]) >= 10
        assert len(entry["examples"]) >= 2
        assert entry["args_schema"]["additionalProperties"] is False

    # PR #2 Router Prompt Budget checks (< 5500 chars and compact/full < 0.55).
    full_json = registry.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    compact_json = registry.export_router_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    prompt = build_intent_system_prompt(registry, ctx)

    assert len(prompt) < 5500
    assert len(compact_json) < len(full_json) * 0.55

    # FastAPI server wiring exposes all 5 tools via authenticated /api/v1/tools/catalog.
    token = "aether_deep_windows_test_token_0123456789"
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "api_data",
        workspace_dir=tmp_path / "api_ws",
        project_root=tmp_path,
        session_token=token,
    )
    app = create_app(
        settings,
        secret_store=SecretStore(tmp_path / "api_data" / "secrets", prefer_keyring=False),
        deep_windows_adapter=MockWindowsPlatformAdapter(),
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        resp = client.get("/api/v1/tools/catalog", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        api_names = {item["name"] for item in resp.json()["catalog"]}
        assert expected_tools.issubset(api_names)
