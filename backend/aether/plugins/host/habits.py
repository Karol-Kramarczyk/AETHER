"""Daily habits with streaks and a year-style heatmap."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

MAX_HABITS = 50
HEATMAP_WEEKS = 18


def streaks(days: Iterable[date], today: date) -> tuple[int, int]:
    """(current, longest). Today not being done yet does not break the current streak."""
    done = sorted(set(days))
    longest = run = 0
    previous: date | None = None
    for day in done:
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        longest, previous = max(longest, run), day
    known, current = set(done), 0
    day = today if today in known else today - timedelta(days=1)
    while day in known:
        current, day = current + 1, day - timedelta(days=1)
    return current, longest


class HabitService:
    def __init__(self, store: SQLiteStore, *, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._clock = clock

    def _today(self) -> date:
        return datetime.fromtimestamp(self._clock()).date()

    def overview(self) -> dict[str, Any]:
        today = self._today()
        # Whole weeks, Monday first, ending with the current one.
        start = today - timedelta(days=today.weekday() + 7 * (HEATMAP_WEEKS - 1))
        with self._store.transaction() as conn:
            habits = conn.execute("SELECT * FROM habits WHERE archived = 0 ORDER BY id;").fetchall()
            rows = conn.execute("SELECT * FROM habit_days;").fetchall()
        days: dict[int, set[date]] = {}
        for row in rows:
            days.setdefault(row["habit_id"], set()).add(date.fromisoformat(row["day"]))
        listed = []
        for habit in habits:
            done = days.get(habit["id"], set())
            current, longest = streaks(done, today)
            listed.append(
                {"id": habit["id"], "name": habit["name"], "done_today": today in done, "current_streak": current,
                 "longest_streak": longest, "total": len(done), "days": sorted(day.isoformat() for day in done if day >= start)}
            )  # fmt: skip
        ready = sum(item["done_today"] for item in listed)
        text = f"Dziś odhaczono {ready} z {len(listed)} nawyków." if listed else "Nie masz jeszcze nawyków."
        return {"habits": listed, "start": start.isoformat(), "today": today.isoformat(), "weeks": HEATMAP_WEEKS, "summary": text}

    def add(self, name: str) -> dict[str, Any]:
        name = " ".join(name.split())
        if not name:
            raise ToolExecutionError("Podaj nazwę nawyku.")
        if looks_like_secret(name):
            raise ToolExecutionError("Nazwa wygląda na sekret, więc jej nie zapisano.")
        with self._store.transaction() as conn:
            names = [row["name"].lower() for row in conn.execute("SELECT name FROM habits WHERE archived = 0;")]
            if name.lower() in names:
                raise ToolExecutionError("Masz już taki nawyk.")
            if len(names) >= MAX_HABITS:
                raise ToolExecutionError(f"Możesz mieć najwyżej {MAX_HABITS} nawyków.")
            conn.execute("INSERT INTO habits (name, created_at) VALUES (?, ?);", (name, self._clock()))
        return self.overview() | {"summary": f"Dodano nawyk: {name}."}

    def find(self, name: str) -> int:
        """Number of the habit the user named in a sentence."""
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT id, name FROM habits WHERE archived = 0;").fetchall()
        wanted = " ".join(name.lower().split())
        exact = [row["id"] for row in rows if row["name"].lower() == wanted]
        partial = [row["id"] for row in rows if wanted and wanted in row["name"].lower()]
        for matches in (exact, partial):
            if len(matches) == 1:
                return matches[0]
        raise ToolExecutionError(f"Nie wiem, który nawyk masz na myśli: „{name[:60]}”.")

    def check(self, habit_id: int | None, name: str, day: date | None, done: bool) -> dict[str, Any]:
        habit_id = habit_id if habit_id is not None else self.find(name)
        day = day or self._today()
        if day > self._today():
            raise ToolExecutionError("Nie można odhaczyć dnia, który jeszcze nie nadszedł.")
        with self._store.transaction() as conn:
            row = conn.execute("SELECT name FROM habits WHERE id = ? AND archived = 0;", (habit_id,)).fetchone()
            if row is None:
                raise ToolExecutionError("Nie ma takiego nawyku.")
            if done:
                conn.execute("INSERT OR IGNORE INTO habit_days (habit_id, day) VALUES (?, ?);", (habit_id, day.isoformat()))
            else:
                conn.execute("DELETE FROM habit_days WHERE habit_id = ? AND day = ?;", (habit_id, day.isoformat()))
        view = self.overview()
        streak = next(item["current_streak"] for item in view["habits"] if item["id"] == habit_id)
        text = f"{row['name']}: odhaczone, passa {streak} dni." if done else f"{row['name']}: cofnięto odhaczenie."
        return view | {"summary": text}

    def archive(self, habit_id: int, restore: bool) -> dict[str, Any]:
        """Hide a habit together with its history, or bring it back."""
        with self._store.transaction() as conn:
            if not conn.execute("UPDATE habits SET archived = ? WHERE id = ?;", (int(not restore), habit_id)).rowcount:
                raise ToolExecutionError("Nie ma takiego nawyku.")
        return self.overview() | {"summary": "Przywrócono nawyk." if restore else "Ukryto nawyk. Historia została."}

    def restore(self, name: str, days: list[date]) -> bool:
        """Backup import: add the missing habit or the missing days of one with the same name; False when nothing is new."""
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT id, name FROM habits WHERE archived = 0;").fetchall()
            known = next((row["id"] for row in rows if row["name"].lower() == name.lower()), None)
            if known is None:
                if len(rows) >= MAX_HABITS:
                    return False
                habit_id = conn.execute("INSERT INTO habits (name, created_at) VALUES (?, ?);", (name, self._clock())).lastrowid
            else:
                habit_id = known
            added = conn.executemany(
                "INSERT OR IGNORE INTO habit_days (habit_id, day) VALUES (?, ?);", [(habit_id, day.isoformat()) for day in days]
            ).rowcount
        return known is None or added > 0
