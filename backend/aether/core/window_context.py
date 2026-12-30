"""Do Not Disturb, rules that follow the active window, and the quiet reminder during a focus session.

The watcher only reads the name and title of the active window (R0). A sensitive window (R4) is treated as if there
was no window: its title is neither compared nor kept, and nothing here is ever written down.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aether.ai.prompts.system import ResponseStyle
from aether.computer.backend import ComputerBackend, Window
from aether.computer.safety import is_own
from aether.core.tasks.computer_commands import fold
from aether.database.sqlite_store import SQLiteStore
from aether.tools.ui_automation import classify_sensitive_window

logger = logging.getLogger("aether.window_context")

SETTING_DND = "notifications.dnd"
SETTING_RULES = "notifications.context_rules"
SETTING_AUTO_DND_FULLSCREEN = "desktop.auto_dnd_fullscreen"
_DESKTOP_SHELL_PROCESSES = frozenset({"explorer.exe", "shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe"})
POLL_SECONDS = 2.0
GUARD_AFTER_SECONDS = 6.0
GUARD_COOLDOWN_SECONDS = 120.0


class ContextRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    process: str = Field(default="", max_length=80)
    title: str = Field(default="", max_length=80)
    fullscreen: bool = False
    dnd: bool = True
    response_style: ResponseStyle | None = None

    @field_validator("process")
    @classmethod
    def _process(cls, value: str) -> str:
        value = value.strip().strip('"').replace("/", "\\").rsplit("\\", 1)[-1].lower()
        return value if not value or value.endswith(".exe") else f"{value}.exe"

    def describe(self) -> str:
        parts = [self.process, f"„{self.title}”" if self.title else "", "pełny ekran" if self.fullscreen else ""]
        return ", ".join(part for part in parts if part)


class ContextRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[ContextRule] = Field(..., max_length=20)

    @field_validator("rules")
    @classmethod
    def _check(cls, value: list[ContextRule]) -> list[ContextRule]:
        for number, rule in enumerate(value, start=1):
            if not (rule.process or rule.title.strip() or rule.fullscreen):
                raise ValueError(f"Reguła {number}: podaj program, fragment tytułu albo pełny ekran.")
            if not rule.dnd and rule.response_style is None:
                raise ValueError(f"Reguła {number}: wybierz, co ma się zmienić.")
        return value


def matches_phrase(window: Window, phrase: str) -> bool:
    """A distractor is a program name (``steam.exe``) or a part of the window title."""
    wanted = fold(phrase.removesuffix(".exe"))
    return bool(wanted) and (
        fold(window.process_name.lower().removesuffix(".exe")) == wanted
        or (not phrase.lower().endswith(".exe") and wanted in fold(window.title))
    )


class WindowContext:
    def __init__(
        self,
        store: SQLiteStore,
        backend: ComputerBackend | None,
        *,
        focus_label: Callable[[], str | None] = lambda: None,
        distractors: Callable[[], list[str]] = list,
        notify: Callable[[str], object] = lambda _text: None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._backend = backend
        self._focus_label = focus_label
        self._distractors = distractors
        self._notify = notify
        self._clock = clock
        self._active: ContextRule | None = None
        self._auto_fullscreen_active: bool = False
        self._distracted_since: float | None = None
        self._reminded_at = float("-inf")
        self._alert: dict[str, Any] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- Do Not Disturb ----------------------------------------------------------------------

    def set_manual(self, enabled: bool) -> None:
        self._store.set_setting(SETTING_DND, "true" if enabled else "false")

    def dnd(self) -> dict[str, Any]:
        manual = self._store.get_setting(SETTING_DND, "false") == "true"
        rule = self._active
        by_rule = rule.describe() if rule is not None and rule.dnd else None
        auto_fs = self._auto_fullscreen_active and self._auto_dnd_fullscreen_enabled()
        effective_rule = by_rule or ("pełny ekran (auto-DND)" if auto_fs else None)
        return {
            "active": manual or by_rule is not None or auto_fs,
            "manual": manual,
            "rule": effective_rule,
            "auto_fullscreen": auto_fs,
        }

    def _auto_dnd_fullscreen_enabled(self) -> bool:
        return (self._store.get_setting(SETTING_AUTO_DND_FULLSCREEN, "true") or "true").strip().lower() == "true"

    def quiet(self) -> bool:
        return self.dnd()["active"]

    def response_style(self) -> ResponseStyle | None:
        rule = self._active
        return rule.response_style if rule else None

    # -- rules -------------------------------------------------------------------------------

    def rules(self) -> list[ContextRule]:
        try:
            return ContextRules.model_validate_json(self._store.get_setting(SETTING_RULES) or '{"rules": []}').rules
        except ValueError:
            return []

    def save_rules(self, rules: ContextRules) -> None:
        self._store.set_setting(SETTING_RULES, json.dumps(rules.model_dump(), ensure_ascii=False))
        self._active = None

    def _fullscreen(self, window: Window) -> bool:
        left, top, right, bottom = window.rect
        return any(
            left <= x1 and top <= y1 and right >= x2 and bottom >= y2 for x1, y1, x2, y2 in self._backend.monitors()
        )

    def _applies(self, rule: ContextRule, window: Window) -> bool:
        return (
            (not rule.process or rule.process == window.process_name.lower())
            and (not rule.title.strip() or fold(rule.title) in fold(window.title))
            and (not rule.fullscreen or self._fullscreen(window))
        )

    def poll(self) -> None:
        """One look at the active window."""
        rules = self.rules()
        label = self._focus_label()
        distractors = self._distractors() if label is not None else []
        auto_fs_enabled = self._auto_dnd_fullscreen_enabled()
        if self._backend is None or not (rules or distractors or auto_fs_enabled):
            self._active = None
            self._auto_fullscreen_active = False
            return
        window = self._backend.user_window()
        if window is not None and classify_sensitive_window(
            window_title=window.title, process_name=window.process_name
        ).blocked:
            window = None
        self._active = next((rule for rule in rules if window and self._applies(rule, window)), None)
        self._auto_fullscreen_active = bool(
            auto_fs_enabled
            and window is not None
            and not is_own(window)
            and window.process_name.lower() not in _DESKTOP_SHELL_PROCESSES
            and self._fullscreen(window)
        )
        self._guard(window, label, distractors)

    # -- focus guard -------------------------------------------------------------------------

    def _guard(self, window: Window | None, label: str | None, distractors: list[str]) -> None:
        distracted = window is not None and not is_own(window) and any(matches_phrase(window, item) for item in distractors)
        now = self._clock()
        if not distracted:
            self._distracted_since = None
            return
        if self._distracted_since is None:
            self._distracted_since = now
        if now - self._distracted_since < GUARD_AFTER_SECONDS or now - self._reminded_at < GUARD_COOLDOWN_SECONDS:
            return
        self._reminded_at = now
        text = f"Trwa skupienie: {label}. Wracasz do zadania?" if label else "Trwa sesja skupienia. Wracasz do zadania?"
        self._alert = {"id": uuid.uuid4().hex, "kind": "focus", "text": text, "at": time.time()}
        self._notify(text)

    def alerts(self) -> list[dict[str, Any]]:
        if self._alert is not None and self._focus_label() is None:
            self._alert = None
        return [self._alert] if self._alert else []

    def dismiss(self, alert_id: str) -> None:
        if self._alert is not None and self._alert["id"] == alert_id:
            self._alert = None

    # -- background thread -------------------------------------------------------------------

    def start(self) -> None:
        if self._backend is None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="aether-window-context", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.wait(POLL_SECONDS):
            try:
                self.poll()
            except Exception as exc:
                logger.warning("Active window could not be read: %s", type(exc).__name__)
