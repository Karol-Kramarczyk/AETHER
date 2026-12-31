"""Workspace presets: which programs are open, where their windows are, volume, reply style and voice.

Only program names and positions are stored, never window titles. Sensitive (R4) and AETHER's own windows are neither
saved nor moved, and nothing is ever closed.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from aether.computer.backend import AppWindow, ComputerBackend, Rect
from aether.computer.safety import is_own
from aether.core.tasks.computer_commands import fold, tool_step
from aether.core.tasks.models import TaskPlan
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)
from aether.tools.ui_automation import classify_sensitive_window
from aether.tools.windows_control import APPROVED_WINDOWS_APPS

MAX_WORKSPACES = 20
MAX_WINDOWS = 24
_LAUNCH_WAIT_SECONDS = 8.0
# Programs AETHER may open by itself, recognized by the process of their window.
_APPS_BY_PROCESS = {
    "notepad.exe": "notepad", "code.exe": "code", "windowsterminal.exe": "wt", "explorer.exe": "explorer",
    "chrome.exe": "browser", "firefox.exe": "browser", "msedge.exe": "browser",
}  # fmt: skip
# Store apps share one process, so their (fixed) title tells them apart.
_STORE_HOST = "applicationframehost.exe"
_STORE_APPS = {"kalkulator": "calc", "calculator": "calc"}


class WorkspaceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=60)
    volume: bool = True
    preferences: bool = True


class WorkspaceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(..., pattern=r"^[0-9a-f]{32}$")


class WorkspaceError(ValueError):
    """The preset cannot be saved; the message is shown to the user."""


def _allowed(window: AppWindow) -> bool:
    info = window.window
    sensitive = classify_sensitive_window(window_title=info.title, process_name=info.process_name).blocked
    return bool(info.process_name) and not (is_own(info) or info.elevated or sensitive)


def _key(window: AppWindow) -> str | None:
    process = window.window.process_name.lower()
    if process != _STORE_HOST:
        return process
    app = _STORE_APPS.get(fold(window.window.title))
    return f"store:{app}" if app else None


def _app(key: str) -> str | None:
    return key.removeprefix("store:") if key.startswith("store:") else _APPS_BY_PROCESS.get(key)


def fit_rect(rect: Rect, monitors: list[Rect]) -> Rect:
    """Keep a window reachable when the monitor it was saved on is gone."""
    left, top, right, bottom = rect
    for x1, y1, x2, y2 in monitors:
        if min(right, x2) - max(left, x1) >= 100 and min(bottom, y2) - max(top, y1) >= 60:
            return rect
    if not monitors:
        return rect
    x1, y1, x2, y2 = next((item for item in monitors if item[:2] == (0, 0)), monitors[0])
    width, height = min(right - left, x2 - x1), min(bottom - top, y2 - y1)
    x, y = x1 + (x2 - x1 - width) // 2, y1 + (y2 - y1 - height) // 2
    return x, y, x + width, y + height


class WorkspaceService:
    def __init__(
        self,
        store: SQLiteStore,
        backend: ComputerBackend | None,
        *,
        read_volume: Callable[[], int | None],
        read_preferences: Callable[[], dict[str, Any]],
        apply_preferences: Callable[[dict[str, Any]], None],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._store = store
        self._backend = backend
        self._read_volume = read_volume
        self._read_preferences = read_preferences
        self._apply_preferences = apply_preferences
        self._sleep = sleep
        # Where the windows were before the last change by AETHER; in memory only, without titles.
        self._before: list[tuple[int, str, Rect, str]] = []

    def _load(self) -> list[dict[str, Any]]:
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT * FROM workspaces ORDER BY created_at, rowid;").fetchall()
        return [{"id": row["id"], "name": row["name"], **json.loads(row["layout_json"])} for row in rows]

    def list(self) -> list[dict[str, Any]]:
        return [
            {"id": item["id"], "name": item["name"], "volume": item["volume"], "preferences": item["preferences"],
             "programs": list(dict.fromkeys(self._label(window["key"]) for window in item["windows"])),
             "window_count": len(item["windows"])}
            for item in self._load()
        ]  # fmt: skip

    @staticmethod
    def _label(key: str) -> str:
        app = _app(key)
        if app and app != "browser":
            return str(APPROVED_WINDOWS_APPS[app]["display_name"]).split(" (")[0]
        return key.removesuffix(".exe")

    def save(self, payload: WorkspaceInput, workspace_id: str | None = None) -> None:
        """Remember how the desktop looks right now, as a new preset or over an existing one."""
        if self._backend is None:
            raise WorkspaceError("Układy okien działają tylko w Windows.")
        saved = self._load()
        if workspace_id is not None and workspace_id not in {item["id"] for item in saved}:
            raise KeyError(workspace_id)
        name = " ".join(payload.name.split())
        others = [item for item in saved if item["id"] != workspace_id]
        if not fold(name) or any(fold(item["name"]) == fold(name) for item in others):
            raise WorkspaceError("Podaj nazwę, której nie ma inny układ.")
        if len(others) >= MAX_WORKSPACES:
            raise WorkspaceError(f"Osiągnięto limit {MAX_WORKSPACES} układów.")
        windows = [
            {"key": key, "rect": list(item.window.rect), "state": item.state}
            for item in self._backend.app_windows() if _allowed(item) and (key := _key(item))
        ][:MAX_WINDOWS]  # fmt: skip
        if not windows:
            raise WorkspaceError("Nie ma otwartych okien, które można zapisać.")
        layout = {
            "windows": windows, "volume": self._read_volume() if payload.volume else None,
            "preferences": self._read_preferences() if payload.preferences else None,
        }  # fmt: skip
        with self._store.transaction() as conn:
            conn.execute(
                "INSERT INTO workspaces (id, name, layout_json, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, layout_json = excluded.layout_json;",
                (workspace_id or uuid.uuid4().hex, name, json.dumps(layout), datetime.now(UTC).isoformat()),
            )

    def delete(self, workspace_id: str) -> bool:
        with self._store.transaction() as conn:
            return conn.execute("DELETE FROM workspaces WHERE id = ?;", (workspace_id,)).rowcount > 0

    def _find(self, workspace_id: str) -> dict[str, Any] | None:
        return next((item for item in self._load() if item["id"] == workspace_id), None)

    # -- undoing -----------------------------------------------------------------------------

    @staticmethod
    def _parse_layout_snapshot(payload: dict[str, Any]) -> list[tuple[int, str, tuple[int, int, int, int], str]]:
        raw = payload.get("windows")
        if not isinstance(raw, list):
            return []
        parsed: list[tuple[int, str, tuple[int, int, int, int], str]] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            hwnd, key, rect, state = entry.get("hwnd"), entry.get("key"), entry.get("rect"), entry.get("state")
            if (
                isinstance(hwnd, int)
                and not isinstance(hwnd, bool)
                and isinstance(key, str)
                and key
                and isinstance(rect, list)
                and len(rect) == 4
                and all(isinstance(v, int) and not isinstance(v, bool) for v in rect)
                and state in {"normal", "minimized", "maximized"}
            ):
                parsed.append((hwnd, key, (rect[0], rect[1], rect[2], rect[3]), state))
        return parsed

    def remember(self) -> None:
        """Called right before AETHER moves windows, so that the change can be undone even after restart."""
        self._before = [
            (item.window.hwnd, key, tuple(item.window.rect), item.state)
            for key, items in self._open_windows().items()
            for item in items
        ]
        if self._before:
            self._store.push_undo_entry(
                "layout",
                str(len(self._before)),
                {
                    "windows": [
                        {"hwnd": hwnd, "key": key, "rect": list(rect), "state": state}
                        for hwnd, key, rect, state in self._before
                    ]
                },
            )

    def can_undo(self) -> int:
        if self._before:
            return len(self._before)
        entry = self._store.latest_undo_entry("layout")
        if entry is None:
            return 0
        return len(self._parse_layout_snapshot(entry["payload"]))

    def undo(self) -> dict[str, Any]:
        """Put back the windows that are still open; a handle taken over by another program is left alone."""
        persisted = self._store.latest_undo_entry("layout")
        snapshot = list(self._before) if self._before else (
            self._parse_layout_snapshot(persisted["payload"]) if persisted is not None else []
        )
        if self._backend is None or not snapshot:
            raise ToolExecutionError("Nie ma zmiany układu okien, którą można cofnąć.")
        opened = {(item.window.hwnd, key) for key, items in self._open_windows().items() for item in items}
        placed = 0
        for hwnd, key, rect, state in snapshot:
            if (hwnd, key) in opened:
                self._backend.place(hwnd, rect, state)
                placed += 1
        self._before = []
        if persisted is not None:
            self._store.delete_undo_entry(persisted["id"])
        return {"placed": placed}

    # -- restoring ---------------------------------------------------------------------------

    def _open_windows(self) -> dict[str, list[AppWindow]]:
        found: dict[str, list[AppWindow]] = {}
        if self._backend is not None:
            for item in self._backend.app_windows():
                if _allowed(item) and (key := _key(item)):
                    found.setdefault(key, []).append(item)
        return found

    def plan(self, workspace_id: str) -> TaskPlan | None:
        """Open missing programs from the allowlist, set the volume, then arrange the windows."""
        item = self._find(workspace_id)
        if item is None:
            return None
        opened = self._open_windows()
        apps = dict.fromkeys(
            app for window in item["windows"] if window["key"] not in opened and (app := _app(window["key"]))
        )
        steps = [tool_step(f"Uruchomienie: {app}", "windows.launch_app", {"app_id": app}) for app in apps]
        if item["volume"] is not None:
            steps.append(
                tool_step(f"Głośność {item['volume']}%", "windows.audio", {"action": "set", "volume": item["volume"]})
            )
        steps.append(tool_step("Ułożenie okien", "workspace.restore", {"workspace_id": workspace_id}))
        return TaskPlan(title=f"Układ: {item['name']}", task_type="scene", supported=True, steps=tuple(steps))

    def plan_command(self, command: str) -> TaskPlan | None:
        """Planner extension for "przywróć układ X"."""
        words = fold(command).split()
        if len(words) < 3 or words[0] not in {"przywroc", "wlacz", "uruchom", "odtworz"} or words[1] != "uklad":
            return None
        wanted = " ".join(words[2:]).removeprefix("okien ")
        return next((self.plan(item["id"]) for item in self._load() if fold(item["name"]) == wanted), None)

    def restore(self, workspace_id: str, *, wait: bool = True) -> dict[str, Any]:
        """``wait`` gives programs started a moment ago time to show their windows."""
        item = self._find(workspace_id)
        if item is None or self._backend is None:
            raise ToolExecutionError("Nie ma takiego układu.")
        wanted: dict[str, list[dict[str, Any]]] = {}
        for window in item["windows"]:
            wanted.setdefault(window["key"], []).append(window)
        opened = self._open_windows()
        waited = 0.0
        # Programs that were just started need a moment to show their window.
        while wait and waited < _LAUNCH_WAIT_SECONDS and any(_app(key) and key not in opened for key in wanted):
            self._sleep(0.4)
            waited += 0.4
            opened = self._open_windows()
        self.remember()
        monitors, placed, missing = self._backend.monitors(), 0, []
        for key, targets in wanted.items():
            windows = opened.get(key, [])
            if len(windows) < len(targets):
                missing.append(self._label(key))
            for target, found in zip(targets, windows, strict=False):
                self._backend.place(found.window.hwnd, fit_rect(tuple(target["rect"]), monitors), target["state"])
                placed += 1
        if item["preferences"]:
            self._apply_preferences(item["preferences"])
        skipped = f" Bez okna: {', '.join(missing)} (otwórz ten program i powtórz)." if missing else ""
        return {"done": True, "placed": placed, "missing": missing, "summary": f"Ułożono okna: {placed}.{skipped}"}


def _scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, WorkspaceArgs)
    effect = "Ustawienie okien, stylu odpowiedzi i głosu według układu. Nic nie zostanie zamknięte."
    return ScopeAssessment(True, "windows:workspace", ("okna programów",), effect)


def build_workspace_tool() -> ToolSpec:
    return ToolSpec(
        name="workspace.restore",
        title="Układ okien",
        description="Przywraca zapisane położenie okien, styl odpowiedzi i głos. Nie zamyka ani nie rusza okien wrażliwych.",
        short_description="Przywraca zapisany układ okien (z listy)",
        examples=("przywróć układ Praca", "włącz układ Kodowanie"),
        tags=(),
        risk_level=RiskLevel.R1,
        args_model=WorkspaceArgs,
        required_capabilities=frozenset({"window_layout"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=20.0,
        scope_validator=_scope,
        handler=lambda args, ctx: ctx.workspaces.restore(args.workspace_id),
        verifier=lambda _args, output, _ctx: VerificationOutcome(output.get("done") is True, "Zakończono."),
        availability_check=lambda ctx: (ctx.workspaces is not None, None),
    )
