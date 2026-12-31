"""Windows tools on a fake computer: risk levels, hard R4 stops, file safety, plans shown before consent."""

from __future__ import annotations

import ast
import json
import os
import re
import stat
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aether.computer.backend import AppWindow, Clipboard, Win32Backend, Window
from aether.computer.control import ComputerControl
from aether.core.clipboard_history import ClipboardHistory
from aether.core.permissions.manager import PermissionDecisionKind, PermissionDeniedError, PermissionManager
from aether.core.tasks.computer_commands import plan_computer_command
from aether.core.tasks.pc_commands import PcCommands
from aether.core.tasks.planner import RuleBasedTaskPlanner
from aether.core.workspaces import WorkspaceService
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import dev_ports
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import ToolExecutionContext, ToolExecutionError, ToolScopeViolationError, ToolValidationError, ToolVerificationError
from aether.tools.pc import build_pc_tools, controls, files, hardware, media, storage, system
from aether.tools.pc.catalog import AppCatalog, block_reason, match_score
from aether.tools.pc.common import PLAN_SECONDS, PcServices
from aether.tools.pc.peripherals import SETTINGS_PAGES
from aether.tools.pc.system import Monitor, PcSystem, PowerPlan, RawApp
from aether.tools.pc.windows import carry_over, snap_rect

SECRET = "AIzaSyClipboardWriteFakeKey012345678901"
MAIN = Monitor(11, "Lewy", (0, 0, 1920, 1080), (0, 0, 1920, 1040), True, 100)
SIDE = Monitor(12, "Prawy", (1920, 0, 4480, 1440), (1920, 0, 4480, 1400), False, 60)
PLANS = {"balanced": "381b4222-f694-41f0-9685-ff5bb260df2e", "high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"}


def app(name: str, target: str, **changes: Any) -> RawApp:
    return RawApp(name, target, changes.pop("arguments", ""), "", changes.pop("as_admin", False))


APPS = [
    app("Visual Studio Code", r"C:\Apps\VSCode\Code.exe"),
    app("Discord", r"C:\Apps\Discord\Update.exe", arguments="--processStart Discord.exe"),
    app("Spotify", r"C:\Apps\Spotify\Spotify.exe"),
    app("Windows PowerShell", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
    app("Edytor rejestru", r"C:\Windows\regedit.exe"),
    app("Panel administratora", r"C:\Apps\Panel\panel.exe", as_admin=True),
    app("Program z sieci", r"\\serwer\udzial\program.exe"),
    app("Odinstaluj Spotify", r"C:\Apps\Spotify\uninstall.exe"),
]


class FakePc(PcSystem):
    """A computer that only remembers what it was asked to do."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.did, self.screens = folder, [], [MAIN, SIDE]
        self.reads = 0
        self.sessions = [
            {"app": "Spotify.exe", "pid": 5, "active": True, "volume": 80, "muted": False},
            {"app": "Discord.exe", "pid": 6, "active": False, "volume": 50, "muted": False},
        ]
        self.outputs = [
            {"id": "a", "name": "Głośniki (Realtek)", "kind": "output", "default": True},
            {"id": "b", "name": "Słuchawki (HyperX)", "kind": "output", "default": False},
            {"id": "c", "name": "Mikrofon (HyperX)", "kind": "input", "default": True},
        ]
        self.mic = {"name": "Mikrofon (HyperX)", "volume": 90, "muted": False}
        self.look, self.plan = "dark", PLANS["balanced"]
        self.desktop = (0, 2)
        self.bin = (3, 5 * 1024**2)
        self.stubborn = False
        self.backend: Any = None

    def start_menu(self) -> list[RawApp]:
        self.reads += 1
        return list(APPS)

    def app_paths(self) -> list[RawApp]:
        return [app("notepad++", r"C:\Apps\npp\notepad++.exe")]

    def start_program(self, app: RawApp) -> int:
        self.did.append(("start", app.name))
        return 77

    def exit_code(self, pid: int, wait: float) -> int | None:
        return None

    def monitors(self) -> list[Monitor]:
        return self.screens

    def monitor_of(self, hwnd: int) -> int:
        left = next(item.window.rect[0] for item in self.backend.shown if item.window.hwnd == hwnd)
        return next((item.handle for item in self.screens if item.rect[0] - 10 <= left < item.rect[2] - 10), 11)

    def frame_margins(self, hwnd: int) -> tuple[int, int, int, int]:
        return (7, 0, 7, 7)

    def restore_window(self, hwnd: int) -> None:
        self.backend.change(hwnd, state="normal")

    def virtual_desktops(self) -> tuple[int, int]:
        return self.desktop

    def switch_desktop(self, action: str) -> None:
        self.did.append(("desktop", action))
        if not self.stubborn:
            now, count = self.desktop
            self.desktop = (count, count + 1) if action == "new" else (now + (1 if action == "next" else -1), count)

    def capture_window(self, hwnd: int) -> bytes:
        self.did.append(("capture", hwnd))
        return b"png"

    def audio_sessions(self) -> list[dict[str, Any]]:
        return self.sessions

    def audio_devices(self) -> list[dict[str, Any]]:
        return self.outputs

    def set_default_output(self, device_id: str) -> None:
        self.did.append(("output", device_id))
        if not self.stubborn:
            for item in self.outputs[:2]:
                item["default"] = item["id"] == device_id

    def microphone(self, muted: bool | None = None) -> dict[str, Any]:
        if muted is not None:
            self.mic["muted"] = muted
        return dict(self.mic)

    def display_off(self) -> bool:
        self.did.append("display_off")
        return True

    def lock(self) -> bool:
        self.did.append("lock")
        return True

    def theme(self) -> str:
        return self.look

    def set_theme(self, theme: str) -> None:
        if not self.stubborn:
            self.look = theme

    def power_plans(self) -> list[PowerPlan]:
        names = {"balanced": "Zrównoważony", "high": "Wysoka wydajność"}
        return [PowerPlan(guid, names[key], guid == self.plan) for key, guid in PLANS.items()]

    def set_power_plan(self, guid: str) -> None:
        self.plan = guid

    def power(self, action: str) -> None:
        self.did.append(("power", action))

    def abort_shutdown(self) -> bool:
        return False

    def user_folders(self) -> dict[str, Path]:
        return {"downloads": self.folder / "Pobrane", "desktop": self.folder / "Pulpit"}

    def reveal(self, path: Path) -> int:
        self.did.append(("reveal", path.name))
        return 9

    def partitions(self) -> list[dict[str, Any]]:
        return [{"drive": "C:\\", "filesystem": "NTFS", "removable": False, "total": 100 * 1024**3, "free": 25 * 1024**3}]

    def recycle_bin(self) -> tuple[int, int]:
        return self.bin

    def empty_recycle_bin(self) -> None:
        self.did.append("empty_bin")
        self.bin = (0, 0)

    def processes(self, sample_seconds: float = 0.6) -> list[dict[str, Any]]:
        return [
            {"pid": 1, "name": "chrome.exe", "cpu": 12.0, "ram_mb": 900.0},
            {"pid": 2, "name": "game.exe", "cpu": 70.0, "ram_mb": 400.0},
        ]

    def load(self) -> tuple[float, float]:
        return 11.0, 54.0

    def gateway(self) -> str:
        return "192.168.0.1"

    def internet(self) -> bool:
        return True

    def ping(self, address: str) -> int:
        self.did.append(("ping", address))
        return 2

    def services(self, names: tuple[str, ...], prefixes: tuple[str, ...]) -> list[dict[str, str]]:
        return [{"name": "Audiosrv", "label": "Windows Audio", "status": "running"}]

    def devices(self) -> list[dict[str, Any]]:
        return [{"name": "Xbox Controller", "kind": "bluetooth", "connected": True, "battery": 80}]

    def open_settings(self, uri: str) -> None:
        self.did.append(("settings", uri))


class FakeWindows:
    def __init__(self) -> None:
        self.shown = [
            AppWindow(Window(1, "main.py - Visual Studio Code", "Code.exe", rect=(100, 100, 900, 700), pid=101)),
            AppWindow(Window(2, "Spotify Premium", "Spotify.exe", rect=(2000, 50, 3200, 900), pid=102), "maximized"),
            AppWindow(Window(3, f"klucz {SECRET}", "notepad.exe", rect=(0, 0, 500, 500), pid=103)),
            AppWindow(Window(4, "Hasła - KeePass", "KeePass.exe", rect=(0, 0, 500, 500), pid=104)),
        ]
        self.active_hwnd = 1
        self.board, self.sequence = Clipboard(""), 1

    def change(self, hwnd: int, *, state: str | None = None, rect: Any = None) -> None:
        self.shown = [
            item if item.window.hwnd != hwnd
            else AppWindow(replace(item.window, rect=rect or item.window.rect), state or item.state)  # type: ignore[arg-type]
            for item in self.shown
        ]  # fmt: skip

    def app_windows(self) -> list[AppWindow]:
        return self.shown

    def windows(self) -> list[Window]:
        return [item.window for item in self.shown]

    def active_window(self) -> Window | None:
        return next((item.window for item in self.shown if item.window.hwnd == self.active_hwnd), None)

    user_window = active_window

    def monitors(self) -> list[Any]:
        return [MAIN.rect, SIDE.rect]

    def focus(self, hwnd: int) -> None:
        self.active_hwnd = hwnd

    def minimize(self, hwnd: int) -> bool:
        self.change(hwnd, state="minimized")
        return True

    def place(self, hwnd: int, rect: Any, state: str) -> None:
        self.change(hwnd, state=state, rect=tuple(rect))

    def clipboard(self) -> Clipboard:
        return self.board

    def clipboard_sequence(self) -> int:
        return self.sequence

    def clipboard_owner(self) -> Window | None:
        return None

    def clipboard_private(self) -> bool:
        return False


class FakeAdapter:
    platform_name = "windows"

    def __init__(self, pc: FakePc) -> None:
        self.pc, self.text = pc, ""

    def audio_control(self, *, action: str, volume: int | None = None, app_name: str | None = None) -> dict[str, Any]:
        assert app_name, "the main volume must stay as it is"
        row = next(item for item in self.pc.sessions if item["app"] == app_name)
        if action == "set":
            row["volume"] = volume
        elif action != "get":
            row["muted"] = action == "mute"
        return {"supported": True, "volume": row["volume"], "muted": row["muted"]}

    def write_clipboard(self, text: str) -> dict[str, Any]:
        self.text = text
        return {"written": True}


class Bench:
    """Runs a tool the way a task does: Permission Manager, consent, one-time token, verification."""

    def __init__(self, folder: Path) -> None:
        for name in ("Pobrane", "Pulpit", "projekt", "aether"):
            (folder / name).mkdir()
        self.folder, self.downloads = folder, folder / "Pobrane"
        self.now, self.language = 1000.0, "pl"
        self.store = SQLiteStore(folder / "aether" / "aether.db")
        self.store.initialize()
        self.registry = build_default_tool_registry()
        self.permissions = PermissionManager(self.store, self.registry)
        self.pc, self.windows = FakePc(folder), FakeWindows()
        self.pc.backend = self.windows
        self.history = ClipboardHistory(self.windows)  # type: ignore[arg-type]
        self.services = PcServices(
            self.pc, protected=(folder / "aether",), clipboard_history=self.history, language=lambda: self.language,
            clock=lambda: self.now,
        )  # fmt: skip
        self.adapter = FakeAdapter(self.pc)
        self.ctx = ToolExecutionContext(
            workspace_notes_dir=folder / "projekt", workspace_dir=folder / "projekt", host="127.0.0.1", port=8765,
            allowed_read_roots=(folder / "projekt",), allowed_write_roots=(folder / "projekt",),
            diagnostics_provider=dict, registry_summary_provider=list, deep_windows_adapter=self.adapter,
            computer=ComputerControl(self.windows), pc=self.services,  # type: ignore[arg-type]
            workspaces=WorkspaceService(
                self.store, self.windows, read_volume=lambda: None, read_preferences=dict,  # type: ignore[arg-type]
                apply_preferences=lambda _values: None,
            ),
        )  # fmt: skip
        self.store.create_task(task_id="t", session_id=None, command="t", title="t", task_type="test", status="running")
        self.steps = 0

    def ask(self, tool: str, **args: Any) -> Any:
        self.steps += 1
        return self.permissions.evaluate_and_authorize(
            tool_name=tool, raw_args=args, ctx=self.ctx, task_id="t", step_id=f"s{self.steps}"
        )

    def finish(self, auth: Any) -> dict[str, Any]:
        token = auth.auth_token
        if auth.approval_request:
            approval = auth.approval_request["id"]
            self.permissions.decide_approval(approval, approved=True, reason="OK")
            token = self.permissions.consume_approval_and_issue_token(
                approval, task_id="t", step_id=f"s{self.steps}", spec=auth.spec, parsed_args=auth.parsed_args
            )
        return self.registry.execute(
            auth.spec, auth.parsed_args, self.ctx, auth_token=token, verify_token=self.permissions.verify_and_burn_token
        )

    def run(self, tool: str, **args: Any) -> dict[str, Any]:
        return self.finish(self.ask(tool, **args))

    def level(self, tool: str, **args: Any) -> str:
        auth = self.ask(tool, **args)
        risk = auth.approval_request["risk_level"] if auth.approval_request else (
            auth.assessment.effective_risk_level or auth.spec.risk_level
        ).value
        asked = auth.decision is PermissionDecisionKind.REQUIRE_APPROVAL
        assert asked is (risk in {"R2", "R3"})
        return risk

    def file(self, name: str, data: bytes = b"dane", *, hours_old: float = 0) -> Path:
        path = self.downloads / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if hours_old:
            os.utime(path, (time.time() - hours_old * 3600,) * 2)
        return path


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = Bench(tmp_path)
    yield made
    if made.services.power_timer:
        made.services.power_timer.cancel()


@pytest.fixture
def ports(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    rows = [
        {"port": 3000, "process": "node.exe", "pid": 500, "addresses": "127.0.0.1", "protected": None},
        {"port": 445, "process": "System", "pid": 4, "addresses": "0.0.0.0", "protected": "proces systemowy"},
        {"port": 8765, "process": "aether.exe", "pid": 600, "addresses": "127.0.0.1", "protected": "część AETHER-a"},
        {"port": 5000, "process": "svchost.exe", "pid": 700, "addresses": "0.0.0.0", "protected": None},
    ]
    monkeypatch.setattr(dev_ports, "list_ports", lambda port=None: {"ports": [r for r in rows if port in (None, r["port"])]})
    monkeypatch.setattr(dev_ports, "end_process", lambda port, pid: rows.remove(next(r for r in rows if r["pid"] == pid)))
    return rows


# -- risk levels -----------------------------------------------------------------------------

LEVELS: list[tuple[str, str, dict[str, Any]]] = [
    ("R0", "windows.app_discovery", {"action": "list"}),
    ("R0", "windows.app_discovery", {"action": "refresh"}),
    ("R1", "windows.launch_app", {"app_id": "spotify"}),
    ("R0", "windows.window_manager", {"action": "list"}),
    ("R1", "windows.window_manager", {"action": "focus", "window": "spotify"}),
    ("R1", "windows.window_manager", {"action": "minimize"}),
    ("R1", "windows.window_manager", {"action": "maximize"}),
    ("R1", "windows.window_manager", {"action": "restore"}),
    ("R1", "windows.window_manager", {"action": "snap", "position": "left"}),
    ("R1", "windows.workspaces", {"action": "save_layout", "name": "Praca"}),
    ("R0", "windows.workspaces", {"action": "list_layouts"}),
    ("R1", "windows.workspaces", {"action": "virtual_desktop", "desktop": "next"}),
    ("R0", "windows.audio_mixer", {"action": "list_sessions"}),
    ("R1", "windows.audio_mixer", {"action": "set_app_volume", "app": "spotify", "percent": 40}),
    ("R1", "windows.audio_mixer", {"action": "mute_app", "app": "spotify"}),
    ("R1", "windows.audio_mixer", {"action": "unmute_app", "app": "spotify"}),
    ("R0", "windows.audio_routing", {"action": "list_devices"}),
    ("R1", "windows.audio_routing", {"action": "set_default_output", "device": "słuchawki"}),
    ("R0", "windows.audio_routing", {"action": "mic_status"}),
    ("R1", "windows.audio_mixer", {"action": "mute_background"}),
    ("R1", "windows.audio_mixer", {"action": "unmute_background"}),
    ("R1", "windows.audio_routing", {"action": "mic_mute"}),
    ("R1", "windows.audio_routing", {"action": "mic_unmute"}),
    ("R0", "windows.media_capture", {"action": "media_now_playing"}),
    ("R1", "windows.media_capture", {"action": "media_control", "command": "next"}),
    ("R1", "windows.media_capture", {"action": "capture_window_text"}),
    ("R1", "windows.system_controls", {"action": "display_off"}),
    ("R2", "windows.system_controls", {"action": "lock_workstation"}),
    ("R2", "windows.system_controls", {"action": "set_windows_theme", "theme": "light"}),
    ("R0", "windows.system_controls", {"action": "power_plan"}),
    ("R2", "windows.system_controls", {"action": "power_plan", "plan": "high_performance"}),
    ("R3", "windows.system_controls", {"action": "power_action", "power": "sleep"}),
    ("R3", "windows.system_controls", {"action": "power_action", "power": "shutdown"}),
    ("R3", "windows.system_controls", {"action": "power_action", "power": "restart"}),
    ("R1", "windows.system_controls", {"action": "cancel_shutdown"}),
    ("R1", "windows.clipboard", {"action": "read"}),
    ("R1", "windows.clipboard", {"action": "write", "text": "abc"}),
    ("R0", "windows.clipboard", {"action": "clipboard_history_session"}),
    ("R0", "files.locate", {"action": "search_fast", "pattern": "raport"}),
    ("R1", "files.locate", {"action": "reveal_in_explorer", "path": "Pobrane/raport.pdf"}),
    ("R2", "files.batch_ops", {"action": "zip_create", "path": "Pobrane/raport.pdf"}),
    ("R2", "files.batch_ops", {"action": "zip_extract", "path": "Pobrane/paczka.zip"}),
    ("R0", "files.batch_ops", {"action": "organize_preview", "path": "Pobrane"}),
    ("R2", "files.batch_ops", {"action": "organize_execute", "path": "Pobrane"}),
    ("R0", "windows.storage_audit", {"action": "storage_overview"}),
    ("R0", "windows.storage_audit", {"action": "largest_items", "folder": "Pobrane"}),
    ("R0", "windows.storage_audit", {"action": "clean_temp_preview"}),
    ("R3", "windows.storage_audit", {"action": "clean_temp_execute", "place": "recycle_bin"}),
    ("R0", "windows.hardware_net", {"action": "top_processes"}),
    ("R0", "windows.hardware_net", {"action": "gpu_status"}),
    ("R0", "windows.hardware_net", {"action": "network_status"}),
    ("R0", "windows.dev_ops", {"action": "inspect_port", "port": 3000}),
    ("R2", "windows.dev_ops", {"action": "free_port", "port": 3000}),
    ("R0", "windows.dev_ops", {"action": "service_status"}),
    ("R0", "windows.peripherals", {"action": "list_peripherals"}),
    ("R1", "windows.peripherals", {"action": "open_windows_settings", "page": "ms-settings:sound"}),
]


def test_every_action_has_its_documented_risk_level(bench: Bench, ports: list[dict[str, Any]]) -> None:
    bench.file("raport.pdf")
    with zipfile.ZipFile(bench.downloads / "paczka.zip", "w") as archive:
        archive.writestr("a.txt", "a")
    wrong = [(tool, args, got) for want, tool, args in LEVELS if (got := bench.level(tool, **args)) != want]
    assert wrong == []
    named = {(tool, args.get("action")) for _level, tool, args in LEVELS}
    actions = {
        (spec.name, action)
        for spec in build_pc_tools()
        for action in spec.args_model.model_json_schema()["properties"]["action"]["enum"]
    }
    # These two need something saved before; their levels are checked in the tests below.
    assert actions - named == {("windows.workspaces", "restore_layout"), ("windows.workspaces", "undo_layout"), ("files.batch_ops", "organize_undo")}


def test_arguments_outside_of_the_schema_are_refused(bench: Bench) -> None:
    for tool, args in [
        ("windows.window_manager", {"action": "close"}),
        ("windows.audio_mixer", {"action": "set_app_volume", "app": "spotify", "percent": 101}),
        ("windows.system_controls", {"action": "power_action", "power": "hibernate"}),
        ("windows.system_controls", {"action": "power_action", "power": "shutdown", "delay_seconds": -1}),
        ("windows.dev_ops", {"action": "inspect_port", "port": 70_000}),
        ("windows.storage_audit", {"action": "clean_temp_execute", "place": "C:\\Users"}),
        ("files.batch_ops", {"action": "delete", "path": "Pobrane"}),
        ("windows.app_discovery", {"action": "list", "command": "cmd /c dir"}),
    ]:
        with pytest.raises(ToolValidationError):
            bench.ask(tool, **args)


def test_missing_details_are_named_instead_of_guessed(bench: Bench) -> None:
    for tool, args in [
        ("windows.window_manager", {"action": "snap"}),
        ("windows.window_manager", {"action": "focus"}),
        ("windows.audio_mixer", {"action": "mute_app"}),
        ("windows.audio_mixer", {"action": "set_app_volume", "app": "spotify"}),
        ("windows.audio_routing", {"action": "set_default_output"}),
        ("windows.system_controls", {"action": "set_windows_theme"}),
        ("windows.system_controls", {"action": "power_action"}),
        ("windows.media_capture", {"action": "media_control"}),
        ("windows.workspaces", {"action": "virtual_desktop"}),
        ("windows.workspaces", {"action": "restore_layout", "name": "Nieznany"}),
        ("windows.workspaces", {"action": "undo_layout"}),
        ("windows.storage_audit", {"action": "largest_items"}),
        ("windows.dev_ops", {"action": "free_port"}),
        ("windows.peripherals", {"action": "open_windows_settings"}),
        ("files.locate", {"action": "search_fast"}),
        ("files.batch_ops", {"action": "organize_undo", "path": "Pobrane"}),
    ]:
        with pytest.raises(ToolScopeViolationError):
            bench.ask(tool, **args)


# -- programs --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("asked", "found"),
    [("vs code", "Visual Studio Code"), ("vscode", "Visual Studio Code"), ("discorda", "Discord"), ("spotify", "Spotify"),
     ("spotfy", "Spotify"), ("notepad++", "notepad++")],
)  # fmt: skip
def test_programs_are_found_by_the_names_people_use(bench: Bench, asked: str, found: str) -> None:
    match = bench.services.catalog.find(asked)
    assert match and match[0].name == found


def test_the_list_of_programs_is_read_once_until_refreshed(bench: Bench) -> None:
    listed = bench.run("windows.app_discovery", action="list")
    bench.run("windows.app_discovery", action="list", query="code")
    assert bench.pc.reads == 1
    bench.run("windows.app_discovery", action="refresh")
    assert bench.pc.reads == 2
    assert listed["apps"] == ["Discord", "notepad++", "Spotify", "Visual Studio Code"]


def test_a_found_program_is_started_and_dangerous_ones_never(bench: Bench) -> None:
    result = bench.run("windows.launch_app", app_id="vs code")
    assert result["pid"] == 77 or result["app_id"] == "code"
    bench.run("windows.launch_app", app_id="discord")
    assert ("start", "Discord") in bench.pc.did
    before = list(bench.pc.did)
    for name in ["windows powershell", "powershell", "cmd", "regedit", "edytor rejestru", "panel administratora",
                 "program z sieci", "lsass", "wscript", "odinstaluj spotify"]:  # fmt: skip
        with pytest.raises(ToolScopeViolationError):
            bench.ask("windows.launch_app", app_id=name)
    assert bench.pc.did == before


def test_system_programs_are_blocked_by_place_and_by_name() -> None:
    assert block_reason(app("x", r"C:\Windows\System32\whoami.exe"))
    assert block_reason(app("x", r"C:\Tools\pwsh.exe"))
    assert block_reason(app("x", r"C:\Tools\skrypt.bat"))
    assert block_reason(app("Notatnik", r"C:\Windows\System32\notepad.exe")) is None
    assert match_score("kalkulator", "Discord") == 0


# -- windows, layouts, virtual desktops ------------------------------------------------------


def test_windows_are_listed_with_monitors_and_without_secrets(bench: Bench) -> None:
    result = bench.run("windows.window_manager", action="list")
    rows = {row["process"]: row for row in result["windows"]}
    assert rows["Code.exe"] | {"title": ""} == {
        "title": "", "process": "Code.exe", "pid": 101, "state": "normal", "monitor": 1, "active": True,
    }  # fmt: skip
    assert rows["Spotify.exe"]["monitor"] == 2 and rows["Spotify.exe"]["state"] == "maximized"
    assert SECRET not in json.dumps(result)
    assert "monitor 2 · pełny ekran" in result["content"]
    bench.language = "en"
    assert "maximized" in bench.run("windows.window_manager", action="list")["content"]


def test_a_window_is_placed_on_either_monitor(bench: Bench) -> None:
    def rect(hwnd: int) -> Any:
        return next(item.window.rect for item in bench.windows.shown if item.window.hwnd == hwnd)

    bench.run("windows.window_manager", action="snap", position="right", window="visual studio code")
    assert rect(1) == (953, 0, 1927, 1047)  # half of the work area plus the invisible borders
    bench.run("windows.window_manager", action="snap", position="left", monitor=2, window="visual studio code")
    assert rect(1)[0] == 1920 - 7
    assert bench.run("windows.window_manager", action="snap", position="move_next_monitor", window="visual studio code")["monitor"] == 1
    # A maximized window stays maximized on the other monitor.
    bench.run("windows.window_manager", action="snap", position="move_next_monitor", window="spotify")
    assert rect(2) == MAIN.work and bench.windows.shown[1].state == "maximized"
    with pytest.raises(ToolExecutionError, match="monitora 5"):
        bench.run("windows.window_manager", action="snap", position="left", monitor=5)
    bench.pc.screens = [MAIN]
    with pytest.raises(ToolExecutionError, match="jeden monitor"):
        bench.run("windows.window_manager", action="snap", position="move_next_monitor")


def test_places_are_computed_inside_the_work_area() -> None:
    work = (100, 0, 1100, 600)
    assert snap_rect("top", work, (0, 0)) == (100, 0, 1100, 300)
    assert snap_rect("bottom", work, (0, 0)) == (100, 300, 1100, 600)
    assert snap_rect("center", work, (400, 200)) == (400, 200, 800, 400)
    assert snap_rect("center", work, (5000, 5000)) == work
    assert carry_over((0, 0, 1920, 1040), MAIN.work, (0, 0, 800, 600)) == (0, 0, 800, 600)


def test_state_changes_are_confirmed_and_sensitive_windows_refused(bench: Bench) -> None:
    for action, state in [("minimize", "minimized"), ("restore", "normal"), ("maximize", "maximized")]:
        bench.run("windows.window_manager", action=action, window="visual studio code")
        assert bench.windows.shown[0].state == state
    bench.run("windows.window_manager", action="focus", window="spotify")
    assert bench.windows.active_hwnd == 2
    with pytest.raises((ToolScopeViolationError, ToolExecutionError)):
        bench.run("windows.window_manager", action="focus", window="keepass")
    bench.windows.place = lambda *_args: None  # type: ignore[method-assign]  # a program that ignores Windows
    bench.windows.change(1, state="normal", rect=(100, 100, 900, 700))
    with pytest.raises(ToolVerificationError):
        bench.run("windows.window_manager", action="snap", position="left", window="visual studio code")


def test_a_layout_is_saved_listed_and_restored(bench: Bench) -> None:
    bench.run("windows.workspaces", action="save_layout", name="Programowanie")
    assert "Programowanie" in bench.run("windows.workspaces", action="list_layouts")["content"]
    bench.windows.change(1, rect=(400, 400, 700, 700))
    assert bench.level("windows.workspaces", action="restore_layout", name="programowanie") == "R1"
    bench.run("windows.workspaces", action="restore_layout", name="programowanie")
    assert bench.windows.shown[0].window.rect == (100, 100, 900, 700)
    # Replacing a saved layout cannot be undone, so it needs consent.
    assert bench.level("windows.workspaces", action="save_layout", name="Programowanie") == "R2"


def test_virtual_desktops_move_only_when_there_is_one(bench: Bench) -> None:
    assert bench.run("windows.workspaces", action="virtual_desktop", desktop="next")["summary"] == "Pulpit wirtualny 2 z 2."
    with pytest.raises(ToolExecutionError):
        bench.run("windows.workspaces", action="virtual_desktop", desktop="next")
    bench.run("windows.workspaces", action="virtual_desktop", desktop="new")
    assert bench.pc.desktop == (2, 3)
    # A remote desktop would take the shortcut for itself, so nothing is pressed.
    bench.windows.shown.append(AppWindow(Window(8, "Serwer", "mstsc.exe")))
    bench.windows.active_hwnd, before = 8, list(bench.pc.did)
    with pytest.raises(ToolExecutionError, match="pulpit zdalny"):
        bench.run("windows.workspaces", action="virtual_desktop", desktop="prev")
    assert bench.pc.did == before


def test_the_desktop_shortcut_is_one_batch_of_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    user32 = SimpleNamespace(GetAsyncKeyState=lambda _code: 0)
    monkeypatch.setattr(PcSystem, "_user32", staticmethod(lambda: user32))
    monkeypatch.setattr(Win32Backend, "_send", lambda _self, *events: sent.append(events))
    PcSystem().switch_desktop("next")
    assert len(sent) == 1 and len(sent[0]) == 6  # three keys down and up again in a single call
    assert [event[1] for event in sent[0][:3]] == [event[1] for event in reversed(sent[0][3:])]
    user32.GetAsyncKeyState = lambda _code: 0x8000
    with pytest.raises(ToolExecutionError, match="Puść klawisze"):
        PcSystem().switch_desktop("next")
    assert len(sent) == 1


# -- sound, media, text from a window --------------------------------------------------------


def test_one_program_changes_its_volume_and_nothing_else(bench: Bench) -> None:
    result = bench.run("windows.audio_mixer", action="set_app_volume", app="discorda", percent=40)
    assert result["summary"] == "Głośność programu Discord.exe: 40%."
    assert [row["volume"] for row in bench.pc.sessions] == [80, 40]
    bench.run("windows.audio_mixer", action="mute_app", app="spotify")
    assert bench.pc.sessions[0]["muted"] is True
    assert "wyciszony" in bench.run("windows.audio_mixer", action="list_sessions")["content"]
    with pytest.raises(ToolExecutionError, match="nie używa teraz dźwięku"):
        bench.run("windows.audio_mixer", action="mute_app", app="firefox")


def test_the_output_is_switched_by_name_and_checked(bench: Bench) -> None:
    result = bench.run("windows.audio_routing", action="set_default_output", device="słuchawki")
    assert result["device"] == "Słuchawki (HyperX)" and ("output", "b") in bench.pc.did
    with pytest.raises(ToolExecutionError, match="Dostępne"):
        bench.run("windows.audio_routing", action="set_default_output", device="telewizor")
    bench.pc.stubborn = True
    with pytest.raises(ToolVerificationError, match="nie zmienił"):
        bench.run("windows.audio_routing", action="set_default_output", device="głośniki")


def test_the_microphone_is_muted_in_the_system(bench: Bench) -> None:
    assert "włączony" in bench.run("windows.audio_routing", action="mic_status")["summary"]
    assert "wyciszony" in bench.run("windows.audio_routing", action="mic_mute")["summary"]
    assert bench.run("windows.audio_routing", action="mic_unmute")["muted"] is False


def test_driver_errors_become_readable(monkeypatch: pytest.MonkeyPatch) -> None:
    @contextmanager
    def broken() -> Iterator[Any]:
        raise ToolExecutionError("Sterownik dźwięku odrzucił operację albo urządzenie zostało odłączone.")
        yield

    monkeypatch.setattr(PcSystem, "_audio", staticmethod(broken))
    with pytest.raises(ToolExecutionError, match="Sterownik dźwięku"):
        PcSystem().audio_devices()


def test_the_player_is_read_and_controlled(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    state = {"title": "Utwór", "artist": "Zespół", "status": "playing", "source": "Spotify"}
    monkeypatch.setattr(media.media_info, "details", lambda: state)
    monkeypatch.setattr(media.media_info, "control", lambda command: command == "next")
    playing = bench.run("windows.media_capture", action="media_now_playing")
    assert playing["summary"] == "Odtwarzacz: Zespół — Utwór." and "odtwarzanie · Spotify" in playing["content"]
    assert bench.run("windows.media_capture", action="media_control", command="next")["confirmed"] is True
    with pytest.raises(ToolExecutionError, match="odrzucił"):
        bench.run("windows.media_capture", action="media_control", command="stop")
    monkeypatch.setattr(media.media_info, "details", lambda: None)
    assert bench.run("windows.media_capture", action="media_now_playing")["summary"] == "Brak aktywnego odtwarzacza."


class FakeOcr:
    text = f"Faktura 12\nklucz {SECRET}"

    def is_available(self) -> bool:
        return True

    def extract_text(self, _png: bytes) -> Any:
        return SimpleNamespace(text=self.text)


def test_text_from_a_window_is_local_masked_and_never_saved(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(media, "LocalOCREngine", FakeOcr)
    before = {path for path in bench.folder.rglob("*") if path.parent.name != "aether"}
    result = bench.run("windows.media_capture", action="capture_window_text", copy_text=True)
    assert "Faktura 12" in result["content"] and SECRET not in json.dumps(result)
    assert SECRET not in bench.adapter.text and "Faktura 12" in bench.adapter.text
    assert "zamaskowano" in result["summary"]
    assert {path for path in bench.folder.rglob("*") if path.parent.name != "aether"} == before


def test_password_windows_are_a_hard_r4_stop_for_reading(bench: Bench) -> None:
    with pytest.raises(PermissionDeniedError, match="R4"):
        bench.ask("windows.media_capture", action="capture_window_text", window="keepass")
    assert not bench.pc.did


# -- screen, lock, theme, power --------------------------------------------------------------


def test_screen_lock_theme_and_plan(bench: Bench) -> None:
    bench.run("windows.system_controls", action="display_off")
    bench.run("windows.system_controls", action="lock_workstation")
    assert bench.pc.did == ["display_off", "lock"]
    assert bench.run("windows.system_controls", action="set_windows_theme", theme="light")["summary"] == "Motyw Windows: jasny."
    bench.run("windows.system_controls", action="power_plan", plan="high_performance")
    assert bench.pc.plan == PLANS["high"]
    with pytest.raises(ToolExecutionError, match="nie jest dostępny"):
        bench.run("windows.system_controls", action="power_plan", plan="power_saver")
    bench.pc.stubborn = True
    with pytest.raises(ToolVerificationError):
        bench.run("windows.system_controls", action="set_windows_theme", theme="dark")


def test_shutdown_waits_and_can_be_canceled(bench: Bench) -> None:
    auth = bench.ask("windows.system_controls", action="power_action", power="shutdown", delay_seconds=600)
    assert auth.approval_request["risk_level"] == "R3" and "600 s" in auth.approval_request["expected_effect"]
    bench.finish(auth)
    assert bench.services.power_timer is not None and bench.pc.did == []
    with pytest.raises(ToolScopeViolationError, match="już zaplanowana"):
        bench.ask("windows.system_controls", action="power_action", power="restart")
    assert "Anulowano" in bench.run("windows.system_controls", action="cancel_shutdown")["summary"]
    assert bench.services.power_timer is None and bench.pc.did == []
    assert "Nie było" in bench.run("windows.system_controls", action="cancel_shutdown")["summary"]


def test_the_delay_ends_with_one_order(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    timers: list[Any] = []

    def timer(seconds: float, work: Any) -> Any:
        timers.append((seconds, work))
        return SimpleNamespace(start=lambda: None, cancel=lambda: None, daemon=False)

    monkeypatch.setattr(controls.threading, "Timer", timer)
    bench.run("windows.system_controls", action="power_action", power="restart")
    assert timers[0][0] == controls.DEFAULT_DELAY_SECONDS
    timers[0][1]()
    assert bench.pc.did == [("power", "restart")] and bench.services.power_timer is None


def test_system_programs_get_fixed_arguments_without_force(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def run(argv: list[str], timeout: float = 10.0) -> Any:
        calls.append(argv)
        listing = f"GUID: {PLANS['balanced']}  (Zrównoważony) *\nGUID: {PLANS['high']}  (Wysoka wydajność)\n"
        return SimpleNamespace(returncode=0, stdout=listing)

    monkeypatch.setattr(PcSystem, "_run", staticmethod(run))
    pc = PcSystem()
    pc.power("shutdown")
    pc.power("restart")
    assert [call[1:] for call in calls] == [["/s", "/t", "0"], ["/r", "/t", "0"]]
    assert [(plan.name, plan.active) for plan in pc.power_plans()] == [("Zrównoważony", True), ("Wysoka wydajność", False)]
    with pytest.raises(ValueError):
        pc.set_power_plan("381b4222 & calc")


# -- clipboard history -----------------------------------------------------------------------


def test_the_clipboard_history_stays_in_memory_without_secrets(bench: Bench) -> None:
    off = bench.run("windows.clipboard", action="clipboard_history_session")
    assert off["entries"] == [] and "wyłączona" in off["summary"]
    bench.history._thread = SimpleNamespace(join=lambda timeout: None)  # type: ignore[assignment]  # on, polled by hand
    bench.history.poll()
    for text in ["pierwszy tekst prywatny", SECRET, "Xk9#mQ2$vL7!", *(f"tekst numer {number}" for number in range(12))]:
        bench.windows.sequence += 1
        bench.windows.board = Clipboard(text)
        bench.history.poll()
    held = json.dumps(bench.history.entries())
    assert SECRET not in held and "Xk9#" not in held
    result = bench.run("windows.clipboard", action="clipboard_history_session")
    assert len(result["entries"]) == 10
    assert "tekst numer" not in json.dumps(result), "results are saved in the database, so they carry no texts"
    saved = b"".join(path.read_bytes() for path in (bench.folder / "aether").iterdir())
    assert "tekst numer".encode() not in saved and SECRET.encode() not in saved
    bench.history._thread = None


# -- files -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [r"C:\Windows\System32\config", r"C:\Program Files\App", "Pobrane/../aether/aether.db", "../poza.txt", r"\\serwer\udzial",
     "Pobrane/plik.txt:strumien", "Pobrane/NUL", "Pobrane/.ssh/id_rsa", "Pobrane/.env"],
)  # fmt: skip
def test_paths_outside_of_the_scope_are_refused(bench: Bench, path: str) -> None:
    for tool, args in [
        ("files.locate", {"action": "reveal_in_explorer", "path": path}),
        ("files.locate", {"action": "search_fast", "pattern": "a", "folder": path}),
        ("files.batch_ops", {"action": "zip_create", "path": path}),
        ("files.batch_ops", {"action": "zip_extract", "path": path}),
        ("files.batch_ops", {"action": "organize_execute", "path": path}),
        ("windows.storage_audit", {"action": "largest_items", "folder": path}),
    ]:
        with pytest.raises(ToolScopeViolationError):
            bench.ask(tool, **args)


def test_files_are_found_by_name_extension_and_age(bench: Bench) -> None:
    bench.file("Umowa najmu.pdf")
    bench.file("stare/umowa.pdf", hours_old=24 * 30)
    bench.file("umowa.docx")
    bench.file("node_modules/umowa.pdf")
    bench.file("umowa.env")
    names = lambda result: sorted(Path(item).name for item in result["files"])  # noqa: E731
    assert names(bench.run("files.locate", action="search_fast", pattern="umowa", extension="pdf")) == ["Umowa najmu.pdf", "umowa.pdf"]
    recent = bench.run("files.locate", action="search_fast", extension=".pdf", modified_days=7, folder="Pobrane")
    assert names(recent) == ["Umowa najmu.pdf"]
    assert names(bench.run("files.locate", action="search_fast", pattern="*.docx")) == ["umowa.docx"]
    bench.run("files.locate", action="reveal_in_explorer", path="Pobrane/umowa.docx")
    assert bench.pc.did == [("reveal", "umowa.docx")]


def test_a_folder_is_packed_and_unpacked_without_overwriting(bench: Bench) -> None:
    bench.file("projekt/a.txt", b"A")
    bench.file("projekt/pod/b.txt", b"B")
    bench.file("projekt/.env", b"HASLO=1")
    auth = bench.ask("files.batch_ops", action="zip_create", path="Pobrane/projekt")
    assert "Pliki: 2" in auth.approval_request["expected_effect"]
    assert "Pominięte pliki z hasłami lub kluczami: 1." in auth.approval_request["expected_effect"]
    bench.finish(auth)
    with zipfile.ZipFile(bench.downloads / "projekt.zip") as archive:
        assert sorted(archive.namelist()) == ["projekt/a.txt", "projekt/pod/b.txt"]
    assert bench.run("files.batch_ops", action="zip_create", path="Pobrane/projekt")["path"].endswith("projekt (2).zip")
    auth = bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/projekt.zip")
    assert "projekt/pod/b.txt" in auth.approval_request["target_resources"]
    bench.finish(auth)
    assert (bench.downloads / "projekt (2)" / "projekt" / "a.txt").read_bytes() == b"A"
    assert (bench.downloads / "projekt" / "a.txt").exists()


def make_zip(bench: Bench, *names: str, data: bytes = b"x", mode: int = 0) -> None:
    with zipfile.ZipFile(bench.downloads / "zly.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            info = zipfile.ZipInfo("x")
            info.filename = name  # as written, also with characters Python would correct
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = mode << 16
            archive.writestr(info, data)


@pytest.mark.parametrize("name", ["../poza.txt", "a/../../poza.txt", "/etc/plik", "C:/plik.txt", "..\\poza.txt", "plik.txt:ads", "a/NUL"])
def test_zip_slip_refuses_the_whole_archive(bench: Bench, name: str) -> None:
    make_zip(bench, "dobry.txt", name)
    before = sorted(bench.folder.rglob("*"))
    with pytest.raises(ToolScopeViolationError, match="Zip Slip"):
        bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/zly.zip")
    assert sorted(bench.folder.rglob("*")) == before


def test_links_in_an_archive_are_refused(bench: Bench) -> None:
    make_zip(bench, "link", data=b"C:\\Windows", mode=stat.S_IFLNK | 0o777)
    with pytest.raises(ToolScopeViolationError, match="niebezpieczne"):
        bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/zly.zip")


def test_zip_bombs_are_refused(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    make_zip(bench, "zera.bin", data=bytes(60 * 1024 * 1024))
    with pytest.raises(ToolScopeViolationError, match="zip bomb"):
        bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/zly.zip")
    monkeypatch.setattr(files, "ZIP_MAX_FILES", 3)
    make_zip(bench, "a", "b", "c", "d")
    with pytest.raises(ToolScopeViolationError, match="5000"):
        bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/zly.zip")


def test_an_archive_that_lies_about_its_size_leaves_nothing_behind(bench: Bench) -> None:
    make_zip(bench, "a.txt", data=b"x" * 5000)
    auth = bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/zly.zip")
    held = bench.services.held("zip_extract", str(bench.downloads / "zly.zip"))
    small = replace(held, size=10)
    original = files.unpacking
    files.unpacking = lambda source: small  # type: ignore[assignment]
    try:
        with pytest.raises(ToolExecutionError, match="zip bomb"):
            bench.finish(auth)
    finally:
        files.unpacking = original  # type: ignore[assignment]
    assert [path.name for path in bench.downloads.iterdir()] == ["zly.zip"]


def test_an_archive_changed_after_consent_is_not_unpacked(bench: Bench) -> None:
    make_zip(bench, "a.txt")
    auth = bench.ask("files.batch_ops", action="zip_extract", path="Pobrane/zly.zip")
    make_zip(bench, "a.txt", "inny.exe")
    with pytest.raises(ToolExecutionError, match="zmieniło się"):
        bench.finish(auth)
    assert not (bench.downloads / "zly").exists()


def test_the_exact_plan_of_tidying_is_shown_and_can_be_undone(bench: Bench) -> None:
    for name in ("raport.pdf", "zdjecie.jpg", "paczka.zip", "setup.exe", "skrypt.py", "dziwny.xyz", "skrot.lnk"):
        bench.file(name)
    before = sorted(path.name for path in bench.downloads.iterdir())
    preview = bench.run("files.batch_ops", action="organize_preview", path="Pobrane")
    assert preview["count"] == 6 and sorted(path.name for path in bench.downloads.iterdir()) == before

    auth = bench.ask("files.batch_ops", action="organize_execute", path="Pobrane")
    shown = auth.approval_request["target_resources"]
    assert len(shown) == 6 and any("raport.pdf → " in line and "Dokumenty" in line for line in shown)
    bench.file("po-zgodzie.pdf")  # appeared later, so it was not agreed to
    bench.finish(auth)
    assert (bench.downloads / "Dokumenty" / "raport.pdf").exists()
    assert (bench.downloads / "Instalatory" / "setup.exe").exists()
    assert (bench.downloads / "po-zgodzie.pdf").exists() and (bench.downloads / "skrot.lnk").exists()

    assert bench.level("files.batch_ops", action="organize_undo", path="Pobrane") == "R2"
    bench.run("files.batch_ops", action="organize_undo", path="Pobrane")
    assert (bench.downloads / "raport.pdf").exists()


def test_tidying_never_overwrites(bench: Bench) -> None:
    bench.file("Dokumenty/raport.pdf", b"stary")
    bench.file("raport.pdf", b"nowy")
    bench.run("files.batch_ops", action="organize_execute", path="Pobrane")
    assert (bench.downloads / "Dokumenty" / "raport.pdf").read_bytes() == b"stary"
    assert sorted(path.read_bytes() for path in (bench.downloads / "Dokumenty").iterdir()) == [b"nowy", b"stary"]


def test_a_plan_expires(bench: Bench) -> None:
    bench.file("raport.pdf")
    auth = bench.ask("files.batch_ops", action="organize_execute", path="Pobrane")
    bench.now += PLAN_SECONDS + 1
    with pytest.raises(ToolExecutionError, match="wygasł"):
        bench.finish(auth)
    assert (bench.downloads / "raport.pdf").exists()


# -- disks and cleaning ----------------------------------------------------------------------


def test_disks_and_the_largest_items(bench: Bench) -> None:
    assert "25.0 GB" in bench.run("windows.storage_audit", action="storage_overview")["summary"]
    for number in range(12):
        bench.file(f"plik{number}.bin", b"x" * (number + 1) * 1000)
    bench.file("folder/duzy.bin", b"x" * 50_000)
    items = bench.run("windows.storage_audit", action="largest_items", folder="Pobrane")["items"]
    assert len(items) == 10 and items[0] == {"name": "folder", "bytes": 50_000, "folder": True}


def test_only_old_temporary_files_are_deleted_after_consent(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    temp = bench.folder / "Temp"
    temp.mkdir()
    monkeypatch.setattr(storage, "temp_folder", lambda: temp)
    now = time.time()
    monkeypatch.setattr(storage.time, "time", lambda: now + 48 * 3600)  # everything made now is two days old
    old, changed, fresh = temp / "stary.tmp", temp / "zmieniony.tmp", temp / "nowy.tmp"
    old.write_bytes(b"x" * 2048)
    changed.write_bytes(b"y")
    fresh.write_bytes(b"z")
    os.utime(fresh, (now + 47 * 3600,) * 2)
    preview = bench.run("windows.storage_audit", action="clean_temp_preview")
    assert preview["count"] == 2 and old.exists()
    auth = bench.ask("windows.storage_audit", action="clean_temp_execute")
    assert auth.approval_request["risk_level"] == "R3"
    assert "Pliki: 2, 2 KB" in auth.approval_request["expected_effect"]
    changed.write_bytes(b"nowa tresc")
    late = temp / "pozniej.tmp"
    late.write_bytes(b"a")
    result = bench.finish(auth)
    assert result["removed"] == 1 and not old.exists()
    assert changed.exists() and fresh.exists() and late.exists()


def test_the_temporary_folder_has_to_be_a_temporary_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for wrong in (Path.home(), Path(Path.home().anchor), Path.home() / "Documents"):
        monkeypatch.setattr(storage.tempfile, "gettempdir", lambda wrong=wrong: str(wrong))
        with pytest.raises(ToolExecutionError):
            storage.temp_folder()


def test_the_recycle_bin_is_emptied_only_as_it_was_shown(bench: Bench) -> None:
    auth = bench.ask("windows.storage_audit", action="clean_temp_execute", place="recycle_bin")
    assert "Elementy: 3, 5.0 MB" in auth.approval_request["expected_effect"]
    bench.pc.bin = (4, 6 * 1024**2)
    with pytest.raises(ToolExecutionError, match="zmieniła się"):
        bench.finish(auth)
    assert bench.pc.did == []
    bench.run("windows.storage_audit", action="clean_temp_execute", place="recycle_bin")
    assert bench.pc.did == ["empty_bin"]
    with pytest.raises(ToolScopeViolationError, match="Nie ma czego"):
        bench.ask("windows.storage_audit", action="clean_temp_execute", place="recycle_bin")


# -- load, network, ports --------------------------------------------------------------------


def test_the_system_report_is_short_and_factual(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    result = bench.run("windows.hardware_net", action="top_processes")
    assert result["summary"] == "Procesor: 11%. Pamięć: 54%. Brak anomalii."
    assert result["processes"][0]["name"] == "chrome.exe"
    assert bench.run("windows.hardware_net", action="top_processes", by="cpu")["processes"][0]["name"] == "game.exe"
    card = {"name": "GTX 1650 SUPER", "temperature_c": 41, "utilization_percent": 3, "vram_used_mb": 700, "vram_total_mb": 4096}
    monkeypatch.setattr(hardware, "_query_nvidia_smi", lambda: [card])
    assert "Temperatura: 41°C" in bench.run("windows.hardware_net", action="gpu_status")["summary"]
    monkeypatch.setattr(hardware, "_query_nvidia_smi", list)
    monkeypatch.setattr(hardware, "_query_win32_display_devices", list)
    assert "Nie wykryto" in bench.run("windows.hardware_net", action="gpu_status")["summary"]


def test_the_network_report_asks_only_the_router(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    online = {"online": True, "interfaces": [{"name": "Ethernet", "ips": ["192.168.0.5"], "speed_mbps": 1000}]}
    monkeypatch.setattr(hardware, "interfaces", lambda: online)
    summary = bench.run("windows.hardware_net", action="network_status")["summary"]
    assert "Internet: dostępny." in summary and "Router: 2 ms." in summary
    assert bench.pc.did == [("ping", "192.168.0.1")]


def test_a_port_is_freed_only_after_consent_with_name_and_pid(bench: Bench, ports: list[dict[str, Any]]) -> None:
    assert bench.run("windows.dev_ops", action="inspect_port", port=3000)["summary"] == "Port 3000: node.exe, PID 500."
    auth = bench.ask("windows.dev_ops", action="free_port", port=3000)
    assert auth.approval_request["target_resources"] == ["node.exe (PID 500)"]
    bench.finish(auth)
    assert all(row["port"] != 3000 for row in ports)
    with pytest.raises(ToolScopeViolationError, match="wolny"):
        bench.ask("windows.dev_ops", action="free_port", port=3000)


@pytest.mark.parametrize("port", [445, 5000, 8765])
def test_system_processes_and_aether_are_a_hard_r4_stop(bench: Bench, ports: list[dict[str, Any]], port: int) -> None:
    before = list(ports)
    with pytest.raises(PermissionDeniedError, match="R4"):
        bench.ask("windows.dev_ops", action="free_port", port=port)
    assert ports == before


@pytest.mark.parametrize("name", ["lsass.exe", "csrss.exe", "wininit.exe", "smss.exe", "services.exe", "svchost.exe", "System"])
def test_critical_processes_hold_their_ports(bench: Bench, ports: list[dict[str, Any]], name: str) -> None:
    ports.append({"port": 9999, "process": name, "pid": 900, "addresses": "0.0.0.0", "protected": None})
    with pytest.raises(PermissionDeniedError, match="R4"):
        bench.ask("windows.dev_ops", action="free_port", port=9999)
    assert dev_ports.protection(900, name) == "proces systemowy"


def test_the_port_changed_hands_after_consent(bench: Bench, ports: list[dict[str, Any]]) -> None:
    auth = bench.ask("windows.dev_ops", action="free_port", port=3000)
    ports[0] = {**ports[0], "pid": 501, "process": "inny.exe"}
    with pytest.raises(ToolExecutionError):
        bench.finish(auth)
    assert ports[0]["pid"] == 501


# -- devices and settings --------------------------------------------------------------------


def test_devices_are_listed_with_battery(bench: Bench) -> None:
    content = bench.run("windows.peripherals", action="list_peripherals")["content"]
    assert "Lewy · 1920×1080 · 100 Hz · główny" in content and "Xbox Controller · Bluetooth · połączone · 80%" in content


def test_only_pages_from_the_list_are_opened(bench: Bench) -> None:
    assert {page.removeprefix("ms-settings:") for page in SETTINGS_PAGES} == {
        "sound", "bluetooth", "display", "network", "powersleep", "windowsupdate", "privacy-microphone", "appsfeatures",
    }  # fmt: skip
    bench.run("windows.peripherals", action="open_windows_settings", page="bluetooth")
    assert bench.pc.did == [("settings", "ms-settings:bluetooth")]
    for page in ["ms-settings:recovery", "ms-settings:sound?x=1", "https://example.com", "file:///C:/", "calc.exe", "MS-SETTINGS:sound"]:
        with pytest.raises(ToolValidationError):
            bench.ask("windows.peripherals", action="open_windows_settings", page=page)
    assert len(bench.pc.did) == 1


# -- phrases without AI ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "tool", "args"),
    [
        ("Raport systemu", "windows.hardware_net", {"action": "top_processes"}),
        ("system report", "windows.hardware_net", {"action": "top_processes"}),
        ("odpal discorda", "windows.launch_app", {"app_id": "discord"}),
        ("open spotify", "windows.launch_app", {"app_id": "spotify"}),
        ("ustaw głośność discorda na 40", "windows.audio_mixer", {"action": "set_app_volume", "app": "discorda", "percent": 40}),
        ("set Spotify volume to 40", "windows.audio_mixer", {"action": "set_app_volume", "app": "spotify", "percent": 40}),
        ("Set the Spotify volume to 40%", "windows.audio_mixer", {"action": "set_app_volume", "app": "spotify", "percent": 40}),
        ("przełącz dźwięk na słuchawki", "windows.audio_routing", {"action": "set_default_output", "device": "sluchawki"}),
        ("wyłącz komputer za 10 minut", "windows.system_controls",
         {"action": "power_action", "power": "shutdown", "delay_seconds": 600}),
        ("lock the computer", "windows.system_controls", {"action": "lock_workstation"}),
        ("uporządkuj pobrane", "files.batch_ops", {"action": "organize_execute", "path": "pobrane"}),
        ("zwolnij port 3000", "windows.dev_ops", {"action": "free_port", "port": 3000}),
        ("otwórz ustawienia bluetooth", "windows.peripherals", {"action": "open_windows_settings", "page": "ms-settings:bluetooth"}),
        ("open sound settings", "windows.peripherals", {"action": "open_windows_settings", "page": "ms-settings:sound"}),
        ("przenieś okno na drugi monitor", "windows.window_manager", {"action": "snap", "position": "move_next_monitor"}),
        ("zapisz układ Programowanie", "windows.workspaces", {"action": "save_layout", "name": "Programowanie"}),
        ("wyczyść pliki tymczasowe", "windows.storage_audit", {"action": "clean_temp_execute"}),
    ],
)  # fmt: skip
def test_everyday_phrases_need_no_ai(bench: Bench, command: str, tool: str, args: dict[str, Any]) -> None:
    plan = PcCommands(bench.services).plan(command)
    assert plan is not None
    step = plan.steps[0]
    assert (step.tool_name, step.tool_args) == (tool, args)
    parsed = bench.registry.get(tool).args_model.model_validate(args)
    assert parsed is not None


@pytest.mark.parametrize(
    "command", ["jak wyłączyć komputer?", "opowiedz o porcie w Gdyni", "uruchom powershell https://x.pl", "otwórz nieznany program", ""]
)
def test_other_sentences_are_left_alone(bench: Bench, command: str) -> None:
    assert PcCommands(bench.services).plan(command) is None


@pytest.mark.parametrize(
    ("command", "args"),
    [
        ("Set the volume to 40 percent", {"action": "set", "volume": 40}),
        ("change the volume to 40%", {"action": "set", "volume": 40}),
        ("Set the system volume to 40", {"action": "set", "volume": 40}),
        ("set my computer's volume to 40", {"action": "set", "volume": 40}),
        ("Mute the volume", {"action": "mute"}),
        ("unmute the volume", {"action": "unmute"}),
    ],
)
def test_an_article_before_the_volume_is_not_a_program(bench: Bench, command: str, args: dict[str, Any]) -> None:
    """"Set the volume to 40 percent" once looked for a program called "the"."""
    programs = PcCommands(bench.services).plan
    assert programs(command) is None
    # The same order of the two parsers as in the app.
    step = RuleBasedTaskPlanner((plan_computer_command, programs)).plan(command).steps[0]
    assert (step.tool_name, step.tool_args) == ("windows.audio", args)


# -- English ---------------------------------------------------------------------------------

BACKEND = Path(__file__).parents[1] / "aether"
_TECHNICAL = re.compile(
    r"^(?:Shell\.Application$|SystemRoot|System32|ProgramData|Software|Microsoft|AppsUse|SystemUses|ImmersiveColorSet|Device$|Flags$|Monitor$|Work$|"
    r"VirtualDesktopIDs|CurrentVirtualDesktop|Audio|Dhcp|Dnscache|WlanSvc|Bluetooth$|\{0\}\.zip|\{0\}:Zone|\{0\}\{1\} ·)"
)


def _texts(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in {"say", "Field", "compile"}:
        return
    if isinstance(node, ast.keyword) and node.arg in {"tags", "examples"}:
        return
    if isinstance(node, ast.JoinedStr):
        values = iter(range(10))
        yield "".join(part.value if isinstance(part, ast.Constant) else f"{{{next(values)}}}" for part in node.values)
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                yield from _texts(part.value)
        return
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            yield node.value
        return
    body = getattr(node, "body", None)
    skipped = body[0] if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(node) else None
    for child in ast.iter_child_nodes(node):
        if child is not skipped:
            yield from _texts(child)


_MORE_TEXTS = (
    "core/scenes.py", "core/tasks/operator_commands.py", "core/watchers.py", "core/dev_operator.py",
    "core/environment.py", "core/quick_context.py", "ai/custom_prompt.py", "voice/microphone.py",
)  # fmt: skip


def test_every_text_of_the_tools_has_an_english_version() -> None:
    english = json.loads((BACKEND.parents[1] / "apps/desktop/src/i18n/en.json").read_text("utf-8"))
    shown = {
        text.strip()
        for path in [*sorted((BACKEND / "tools/pc").glob("*.py")), BACKEND / "core/tasks/pc_commands.py"]
        for text in _texts(ast.parse(path.read_text("utf-8")))
    }
    sentence = re.compile(r"^(?:[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]|\{0\})")
    letters = re.compile(r"[a-ząćęłńóśźż]{3}")
    missing = [text for text in shown if sentence.match(text) and letters.search(text) and not _TECHNICAL.match(text)
               and text not in english]  # fmt: skip
    # Reports have both languages in the code, so here only a text with Polish letters is surely Polish.
    for name in _MORE_TEXTS:
        for text in map(str.strip, _texts(ast.parse((BACKEND / name).read_text("utf-8")))):
            if sentence.match(text) and re.search(r"[ąćęłńóśźż]", text) and text not in english:
                missing.append(text)
    for spec in build_pc_tools():
        missing += [text for text in (spec.title, spec.short_description, spec.description) if text and text not in english]
    assert sorted(missing) == []


def test_without_windows_the_tools_say_so(bench: Bench) -> None:
    bench.ctx = replace(bench.ctx, pc=None, computer=None)
    for spec in build_pc_tools():
        assert spec.availability_check(bench.ctx)[0] is False


def test_guards_of_the_tests_hold() -> None:
    for call in (lambda: system.PcSystem._run([]), lambda: PcSystem().lock(), lambda: PcSystem().user_folders()):
        with pytest.raises(AssertionError):
            call()
    assert AppCatalog(PcSystem()).apps() == []
