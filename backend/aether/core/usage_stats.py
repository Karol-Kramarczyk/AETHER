"""Daily counters: requests and tokens of Gemini, and how often each tool ran. Numbers and names only."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from aether.database.sqlite_store import SQLiteStore

logger = logging.getLogger("aether.usage")

KEEP_DAYS = 400


class UsageStats:
    def __init__(self, store: SQLiteStore) -> None:
        self._store = store

    def _add(self, kind: str, name: str, count: int, prompt: int = 0, output: int = 0) -> None:
        today = date.today()
        try:
            with self._store.transaction() as conn:
                conn.execute(
                    "INSERT INTO usage_daily (day, kind, name, count, prompt_tokens, output_tokens) VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(day, kind, name) DO UPDATE SET count = count + excluded.count, "
                    "prompt_tokens = prompt_tokens + excluded.prompt_tokens, "
                    "output_tokens = output_tokens + excluded.output_tokens;",
                    (today.isoformat(), kind, name, count, prompt, output),
                )
                conn.execute("DELETE FROM usage_daily WHERE day < ?;", ((today - timedelta(days=KEEP_DAYS)).isoformat(),))
        except Exception as exc:
            logger.warning("Usage was not counted: %s", type(exc).__name__)  # never spoils the action itself

    def gemini_request(self) -> None:
        self._add("gemini", "", 1)

    def gemini_tokens(self, prompt: int, output: int) -> None:
        self._add("gemini", "", 0, prompt, output)

    def tool(self, name: str) -> None:
        """A plugin counts as a whole, whichever of its tools was used."""
        parts = name.split(".")
        self._add("tool", ".".join(parts[:2]) if parts[0] == "plugin" else name, 1)

    def report(self, days: int = 14) -> dict[str, Any]:
        today = date.today()
        listed = [today - timedelta(days=back) for back in range(days - 1, -1, -1)]
        since = listed[0].isoformat()
        with self._store.transaction() as conn:
            gemini = {
                row["day"]: row for row in conn.execute("SELECT * FROM usage_daily WHERE kind = 'gemini' AND day >= ?;", (since,))
            }
            top = conn.execute(
                "SELECT name, SUM(count) AS uses FROM usage_daily WHERE kind = 'tool' AND day >= ? "
                "GROUP BY name ORDER BY uses DESC, name LIMIT 5;",
                (since,),
            ).fetchall()
            sessions = conn.execute(
                "SELECT started_at, ended_at FROM focus_sessions WHERE status != 'running' AND started_at >= ?;",
                (datetime.combine(listed[0], datetime.min.time()).timestamp(),),
            ).fetchall()
        focus: dict[str, float] = {}
        for row in sessions:
            day = datetime.fromtimestamp(row["started_at"]).date().isoformat()
            focus[day] = focus.get(day, 0) + max(0, (row["ended_at"] or row["started_at"]) - row["started_at"])
        return {
            "days": [
                {
                    "day": day.isoformat(),
                    "requests": gemini[day.isoformat()]["count"] if day.isoformat() in gemini else 0,
                    "tokens": (gemini[day.isoformat()]["prompt_tokens"] + gemini[day.isoformat()]["output_tokens"])
                    if day.isoformat() in gemini else 0,
                    "focus_minutes": round(focus.get(day.isoformat(), 0) / 60),
                }
                for day in listed
            ],
            "top": [{"name": row["name"], "uses": row["uses"]} for row in top],
        }  # fmt: skip
