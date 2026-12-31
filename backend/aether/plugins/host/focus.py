"""Focus sessions tied to ordinary AETHER timers, with a streak and daily and weekly totals."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from aether.core.reminders import ReminderService
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

# Shorter attempts are kept in the history but do not count towards the streak.
STREAK_SECONDS = 10 * 60
_DAYS = ("pn", "wt", "śr", "cz", "pt", "sb", "nd")


class FocusService:
    def __init__(
        self, store: SQLiteStore, reminders: ReminderService, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._store = store
        self._reminders = reminders
        self._clock = clock

    def _settle(self) -> dict[str, Any] | None:
        """Close a session whose time is up or whose timer was cancelled; return the one still running."""
        with self._store.transaction() as conn:
            row = conn.execute("SELECT * FROM focus_sessions WHERE status = 'running' ORDER BY id DESC LIMIT 1;").fetchone()
        if row is None:
            return None
        now, end = self._clock(), row["started_at"] + row["planned_seconds"]
        if now >= end:
            self._finish(row["id"], end, "completed")
            return None
        if row["reminder_id"] not in {item["id"] for item in self._reminders.active()}:
            self._finish(row["id"], now, "stopped")
            return None
        return dict(row)

    def _finish(self, session_id: int, ended_at: float, status: str) -> None:
        with self._store.transaction() as conn:
            conn.execute(
                "UPDATE focus_sessions SET status = ?, ended_at = ? WHERE id = ? AND status = 'running';",
                (status, ended_at, session_id),
            )

    def running(self) -> bool:
        return self._settle() is not None

    def active_label(self) -> str | None:
        """Label of the running session (possibly empty); None when no session is running."""
        row = self._settle()
        return row["label"] if row else None

    def start(self, minutes: int, label: str = "", break_minutes: int = 0) -> dict[str, Any]:
        if self._settle() is not None:
            raise ToolExecutionError("Sesja skupienia już trwa.")
        now = self._clock()
        label = " ".join(label.split())[:80]
        try:
            timer = self._reminders.create("timer", f"Skupienie: {label}" if label else "Skupienie", now + minutes * 60)
        except ValueError as exc:
            raise ToolExecutionError(str(exc)) from exc
        with self._store.transaction() as conn:
            conn.execute(
                "INSERT INTO focus_sessions (label, planned_seconds, break_seconds, started_at, status, reminder_id) "
                "VALUES (?, ?, ?, ?, 'running', ?);",
                (label, minutes * 60, break_minutes * 60, now, timer["reminder_id"]),
            )
        rest = f", potem {break_minutes} min przerwy" if break_minutes else ""
        return self.stats() | {"summary": f"Skupienie na {minutes} min{rest}."}

    def stop(self) -> dict[str, Any]:
        row = self._settle()
        if row is None:
            raise ToolExecutionError("Nie trwa żadna sesja skupienia.")
        now = self._clock()
        self._finish(row["id"], now, "stopped")
        self._reminders.cancel(row["reminder_id"])
        return self.stats() | {"summary": f"Zakończono skupienie po {round((now - row['started_at']) / 60)} min."}

    def on_timer(self, reminder: dict[str, Any]) -> bool:
        """Called when any timer fires: closes the session and starts the break; True when a session was completed."""
        with self._store.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM focus_sessions WHERE reminder_id = ?;", (reminder["id"],)
            ).fetchone()
        if row is None:
            return False
        self._finish(row["id"], row["started_at"] + row["planned_seconds"], "completed")
        if row["break_seconds"] and not reminder.get("late"):
            self._reminders.create("reminder", "Koniec przerwy", self._clock() + row["break_seconds"])
        return True

    def stats(self) -> dict[str, Any]:
        active = self._settle()
        today = datetime.fromtimestamp(self._clock()).date()
        with self._store.transaction() as conn:
            rows = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM focus_sessions WHERE status != 'running' ORDER BY id DESC LIMIT 5000;"
                )
            ]
        totals: dict[date, float] = {}
        counts: dict[date, int] = {}
        for row in rows:
            day = datetime.fromtimestamp(row["started_at"]).date()
            totals[day] = totals.get(day, 0) + max(0, row["ended_at"] - row["started_at"])
            counts[day] = counts.get(day, 0) + 1
        # Today still counts as unbroken before the first session of the day.
        day = today if totals.get(today, 0) >= STREAK_SECONDS else today - timedelta(days=1)
        streak = 0
        while totals.get(day, 0) >= STREAK_SECONDS:
            streak += 1
            day -= timedelta(days=1)
        week = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
        minutes = {when: round(totals.get(when, 0) / 60) for when in week}
        return {
            "active": active and {
                "label": active["label"], "started_at": active["started_at"],
                "ends_at": active["started_at"] + active["planned_seconds"],
            },
            "today_minutes": minutes[today], "today_sessions": counts.get(today, 0), "streak_days": streak,
            "week_minutes": sum(minutes.values()),
            "week": [{"day": _DAYS[when.weekday()], "date": when.isoformat(), "minutes": minutes[when]} for when in week],
            "recent": [
                {"label": row["label"] or "Skupienie", "minutes": round((row["ended_at"] - row["started_at"]) / 60),
                 "started": datetime.fromtimestamp(row["started_at"]).isoformat(timespec="minutes"),
                 "completed": row["status"] == "completed"}
                for row in rows[:10]
            ],
            "summary": (
                f"Dziś {minutes[today]} min skupienia ({counts.get(today, 0)} sesji), "
                f"w tym tygodniu {sum(minutes.values())} min, passa: {streak} dni."
            ),
        }  # fmt: skip
