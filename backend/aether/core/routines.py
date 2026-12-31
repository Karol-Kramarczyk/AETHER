"""Small routines that run by themselves at a chosen time: a brief, a nudge or a check of the computer.

A routine is one of four fixed actions, so nothing a model wrote can ever be scheduled. Each one is an ordinary
registered tool of level R0 or R1. During Do Not Disturb a routine still runs, but it neither speaks nor shows a pill.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolError

logger = logging.getLogger("aether.routines")

SETTING_ITEMS = "routines.items"
SETTING_GREETING = "routines.greeting"
SETTING_GREETED = "routines.greeted_on"
MAX_ROUTINES = 20
MAX_CONTENT = 6000
_MAX_WAIT_SECONDS = 20.0

RoutineAction = Literal["daily_brief", "habit_reminder", "flashcard_nudge", "system_health"]
ACTIONS: dict[str, tuple[str, dict[str, Any], str, str | None]] = {
    # action: tool, arguments, title, plugin it needs
    "daily_brief": ("system.brief", {}, "Twój Dzień", None),
    "habit_reminder": ("plugin.habit-streak.overview", {}, "Przypomnienie o nawykach", "habit-streak"),
    "flashcard_nudge": ("plugin.flashcard-deck.overview", {}, "Zachęta do fiszek", "flashcard-deck"),
    "system_health": ("system.brief", {"part": "system"}, "Stan systemu", None),
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClockSchedule(_Strict):
    """Every day, or only on ``days`` (0 = Monday)."""

    kind: Literal["daily", "weekly"]
    time: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(default=[], max_length=7)

    @field_validator("days")
    @classmethod
    def _days(cls, value: list[int]) -> list[int]:
        return sorted(set(value))


class IntervalSchedule(_Strict):
    kind: Literal["interval"]
    hours: int = Field(..., ge=1, le=168)


Schedule = Annotated[ClockSchedule | IntervalSchedule, Field(discriminator="kind")]


class RoutineInput(_Strict):
    name: str = Field(..., min_length=1, max_length=60)
    schedule: Schedule
    action: RoutineAction
    speak: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Podaj nazwę rutyny.")
        return value

    @field_validator("schedule")
    @classmethod
    def _schedule(cls, value: Any) -> Any:
        if value.kind == "weekly" and not value.days:
            raise ValueError("Wybierz co najmniej jeden dzień tygodnia.")
        return value


class RoutinePatch(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    schedule: Schedule | None = None
    action: RoutineAction | None = None
    speak: bool | None = None


class RoutineError(ValueError):
    """The change cannot be made; the message is shown to the user."""


def next_run(schedule: ClockSchedule | IntervalSchedule, after: datetime) -> datetime:
    if isinstance(schedule, IntervalSchedule):
        return after + timedelta(hours=schedule.hours)
    hour, minute = map(int, schedule.time.split(":"))
    days = schedule.days if schedule.kind == "weekly" else range(7)
    at = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    while at <= after or at.weekday() not in days:
        at += timedelta(days=1)
    return at


def headline(action: str, result: dict[str, Any]) -> str | None:
    """The text of the pill; None when there is nothing to remind about."""
    if action == "habit_reminder":
        left = [item["name"] for item in result["habits"] if not item["done_today"]]
        return f"Nawyki na dziś: {', '.join(left[:3])}{'…' if len(left) > 3 else ''}" if left else None
    if action == "flashcard_nudge":
        return f"Fiszki do powtórki: {result['due']}" if result["due"] else None
    return "Twój Dzień gotowy" if action == "daily_brief" else "Stan systemu sprawdzony"


class RoutineService:
    def __init__(
        self,
        store: SQLiteStore,
        *,
        run_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
        quiet: Callable[[], bool] = lambda: False,
        notify: Callable[[str], object] = lambda _text: None,
        speak: Callable[[str], object] = lambda _text: None,
        language: Callable[[], str] = lambda: "pl",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._run_tool = run_tool
        self._quiet = quiet
        self._notify = notify
        self._speak = speak
        self._language = language
        self._clock = clock
        self._lock = threading.RLock()
        self._running: set[str] = set()
        self._alerts: dict[str, dict[str, Any]] = {}
        self._removed: tuple[int, dict[str, Any]] | None = None
        self._changed = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    # -- storage -----------------------------------------------------------------------------

    def list(self) -> list[dict[str, Any]]:
        try:
            items = json.loads(self._store.get_setting(SETTING_ITEMS, "[]") or "[]")
            for item in items:
                RoutineInput.model_validate({key: item[key] for key in RoutineInput.model_fields})
        except (ValueError, KeyError, TypeError):
            logger.warning("Saved routines are damaged and were skipped")
            return []
        return items

    def _save(self, items: list[dict[str, Any]]) -> None:
        self._store.set_setting(SETTING_ITEMS, json.dumps(items, ensure_ascii=False))
        self._changed.set()

    def get(self, routine_id: str) -> dict[str, Any]:
        found = next((item for item in self.list() if item["id"] == routine_id), None)
        if found is None:
            raise RoutineError("Nie ma takiej rutyny.")
        return found

    def _update(self, routine_id: str, **changes: Any) -> dict[str, Any]:
        with self._lock:
            items = self.list()
            for item in items:
                if item["id"] == routine_id:
                    item.update(changes)
                    self._save(items)
                    return item
        raise RoutineError("Nie ma takiej rutyny.")

    def _next(self, schedule: dict[str, Any]) -> float:
        parsed = RoutineInput.model_validate({"name": "x", "action": "daily_brief", "schedule": schedule}).schedule
        return next_run(parsed, datetime.fromtimestamp(self._clock())).timestamp()

    def create(self, payload: RoutineInput) -> dict[str, Any]:
        with self._lock:
            items = self.list()
            if len(items) >= MAX_ROUTINES:
                raise RoutineError(f"Możesz mieć najwyżej {MAX_ROUTINES} rutyn.")
            values = payload.model_dump()
            item = {
                "id": uuid.uuid4().hex, **values, "enabled": True, "next_run_at": self._next(values["schedule"]),
                "last_run_at": None, "last_result": None,
            }  # fmt: skip
            self._save([*items, item])
        return item

    def update(self, routine_id: str, patch: RoutinePatch) -> dict[str, Any]:
        with self._lock:
            item = self.get(routine_id)
            merged = {key: item[key] for key in RoutineInput.model_fields} | patch.model_dump(exclude_none=True)
            values = RoutineInput.model_validate(merged).model_dump()
            changes = dict(values)
            if values["schedule"] != item["schedule"]:
                changes["next_run_at"] = self._next(values["schedule"])
            return self._update(routine_id, **changes)

    def delete(self, routine_id: str) -> None:
        with self._lock:
            items = self.list()
            removed = self.get(routine_id)
            self._removed = (items.index(removed), removed)
            self._save([item for item in items if item["id"] != routine_id])
            self._alerts.pop(routine_id, None)

    def restore(self, routine_id: str) -> None:
        """Undo the latest deletion."""
        with self._lock:
            if self._removed is None or self._removed[1]["id"] != routine_id:
                raise RoutineError("Tej rutyny nie da się już przywrócić.")
            index, item = self._removed
            items = self.list()
            if len(items) >= MAX_ROUTINES:
                raise RoutineError(f"Możesz mieć najwyżej {MAX_ROUTINES} rutyn.")
            self._removed = None
            # A run missed while it was deleted is not caught up.
            items.insert(index, {**item, "next_run_at": self._next(item["schedule"])})
            self._save(items)

    def pause(self, routine_id: str) -> dict[str, Any]:
        return self._update(routine_id, enabled=False)

    def resume(self, routine_id: str) -> dict[str, Any]:
        with self._lock:
            return self._update(routine_id, enabled=True, next_run_at=self._next(self.get(routine_id)["schedule"]))

    # -- running -----------------------------------------------------------------------------

    def run(self, routine_id: str, *, manual: bool = True) -> dict[str, Any]:
        with self._lock:
            item = self.get(routine_id)
            if routine_id in self._running:
                raise RoutineError("Ta rutyna właśnie trwa.")
            self._running.add(routine_id)
        action = item["action"]
        tool, args, title, plugin = ACTIONS[action]
        try:
            try:
                result = self._run_tool(tool, args)
                text = headline(action, result)
                outcome = {
                    "ok": True, "title": title, "content": str(result.get("content") or result["summary"])[:MAX_CONTENT],
                    "spoken": str(result.get("spoken") or result["summary"])[:MAX_CONTENT],
                }  # fmt: skip
            except ToolError as exc:
                hint = f" Włącz wtyczkę {plugin}." if plugin else ""
                outcome = {"ok": False, "title": title, "content": f"{exc}{hint}", "spoken": ""}
                text = f"{item['name']}: nie udało się wykonać"
            now = self._clock()
            changes: dict[str, Any] = {"last_run_at": now, "last_result": outcome}
            if not manual or item["schedule"]["kind"] == "interval":
                changes["next_run_at"] = self._next(item["schedule"])
            try:
                item = self._update(routine_id, **changes)
            except RoutineError:
                return item | changes  # deleted in the meantime
        finally:
            with self._lock:
                self._running.discard(routine_id)
        if not manual and text:
            self._notify(text)
            with self._lock:
                self._alerts[routine_id] = {"id": f"routine-{routine_id}", "kind": "routine", "text": text, "at": now}
            if item["speak"] and outcome["ok"] and not self._quiet():
                # Results are written in Polish; an English voice only says that they are ready.
                self._speak(f"Your routine “{item['name']}” is ready." if self._language() == "en" else outcome["spoken"])
        return item

    def run_due(self) -> None:
        now = self._clock()
        for item in self.list():
            if not item["enabled"] or item["next_run_at"] > now:
                continue
            planned = datetime.fromtimestamp(item["next_run_at"]).date()
            if item["schedule"]["kind"] != "interval" and planned != datetime.fromtimestamp(now).date():
                # The computer was off that day; yesterday's brief is of no use today.
                self._update(item["id"], next_run_at=self._next(item["schedule"]))
                continue
            self.run(item["id"], manual=False)

    # -- pills by the Orb --------------------------------------------------------------------

    def alerts(self) -> list[dict[str, Any]]:
        with self._lock:
            return sorted(self._alerts.values(), key=lambda alert: alert["at"])

    def dismiss(self, alert_id: str) -> None:
        with self._lock:
            self._alerts.pop(alert_id.removeprefix("routine-"), None)

    # -- greeting ----------------------------------------------------------------------------

    def greeting_enabled(self) -> bool:
        return self._store.get_setting(SETTING_GREETING, "false") == "true"

    def set_greeting(self, enabled: bool) -> None:
        self._store.set_setting(SETTING_GREETING, "true" if enabled else "false")

    def greet(self, details: Callable[[], str]) -> str | None:
        """Said once a day, the first time AETHER is opened; never during Do Not Disturb."""
        now = datetime.fromtimestamp(self._clock())
        with self._lock:
            if not self.greeting_enabled() or self._quiet():
                return None
            if self._store.get_setting(SETTING_GREETED) == now.date().isoformat():
                return None
            self._store.set_setting(SETTING_GREETED, now.date().isoformat())
        day = 4 <= now.hour < 18
        if self._language() == "en":
            text = f"{'Hello' if day else 'Good evening'}. Good to see you."
        else:
            text = f"{'Dzień dobry' if day else 'Dobry wieczór'}. {details()}".strip()
        self._speak(text)
        return text

    # -- background thread -------------------------------------------------------------------

    def start(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(target=self._loop, name="aether-routines", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._changed.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stopping.is_set():
            self._changed.clear()
            wait = _MAX_WAIT_SECONDS
            try:
                self.run_due()
                due = [item["next_run_at"] for item in self.list() if item["enabled"]]
                if due:
                    wait = min(wait, max(0.05, min(due) - self._clock()))
            except Exception:
                logger.exception("Routine check failed")
            self._changed.wait(wait)
