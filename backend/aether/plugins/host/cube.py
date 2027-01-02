"""Speedcubing session times: single, best, Ao5 and Ao12 counted by WCA rules."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

DNF = float("inf")


def show(centiseconds: float | None) -> str | None:
    if centiseconds is None:
        return None
    if centiseconds == DNF:
        return "DNF"
    minutes, rest = divmod(round(centiseconds), 6000)
    return f"{minutes}:{rest / 100:05.2f}" if minutes else f"{rest / 100:.2f}"


def average(times: list[float], count: int) -> float | None:
    """Mean of the last ``count`` solves without the best and worst 5% (one each up to 20); more DNFs than that make a DNF."""
    if len(times) < count:
        return None
    cut = -(-count // 20)
    middle = sorted(times[-count:])[cut:-cut]
    return DNF if DNF in middle else sum(middle) / len(middle)


def best_average(times: list[float], count: int) -> float | None:
    values = [average(times[:end], count) for end in range(count, len(times) + 1)]
    return min((value for value in values if value is not None), default=None)


class CubeService:
    def __init__(self, store: SQLiteStore, *, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._clock = clock

    def session(self, event: str) -> dict[str, Any]:
        with self._store.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM cube_solves WHERE event = ? AND in_session = 1 ORDER BY id DESC LIMIT 1000;", (event,)
            ).fetchall()[::-1]
        times = [DNF if row["penalty"] == "dnf" else row["centiseconds"] + 200 * (row["penalty"] == "+2") for row in rows]
        stats = {
            "single": show(times[-1] if times else None), "best": show(min(times, default=None)),
            "ao5": show(average(times, 5)), "ao12": show(average(times, 12)),
            "best_ao5": show(best_average(times, 5)), "best_ao12": show(best_average(times, 12)),
        }  # fmt: skip
        solves = [
            {"number": number, "time": show(value), "penalty": row["penalty"], "scramble": row["scramble"]}
            for number, (row, value) in enumerate(zip(rows, times, strict=True), start=1)
        ]
        summary = (
            f"{event}: {len(times)} ułożeń, ostatnie {stats['single']}, najlepsze {stats['best']}"
            + "".join(f", {name} {stats[key]}" for name, key in (("Ao5", "ao5"), ("Ao12", "ao12")) if stats[key]) + "."
            if times else f"{event}: brak czasów w tej sesji."
        )  # fmt: skip
        return {"event": event, "count": len(times), **stats, "solves": solves[::-1][:50], "summary": summary}

    def save(self, event: str, seconds: float, penalty: str, scramble: str) -> dict[str, Any]:
        with self._store.transaction() as conn:
            conn.execute(
                "INSERT INTO cube_solves (event, centiseconds, penalty, scramble, solved_at) VALUES (?, ?, ?, ?, ?);",
                (event, int(seconds * 100 + 1e-6), penalty, scramble, self._clock()),
            )
        return self.session(event)

    def undo(self, event: str, whole_session: bool) -> dict[str, Any]:
        """Remove the last time, or start a new session (older times stay in the database)."""
        with self._store.transaction() as conn:
            if whole_session:
                conn.execute("UPDATE cube_solves SET in_session = 0 WHERE event = ?;", (event,))
            elif not conn.execute(
                "DELETE FROM cube_solves WHERE id = "
                "(SELECT MAX(id) FROM cube_solves WHERE event = ? AND in_session = 1);",
                (event,),
            ).rowcount:
                raise ToolExecutionError("W tej sesji nie ma czasów.")
        return self.session(event)
