"""Local XP: earned for finished work, spent on the Ultra shelf of the Store. Kept only in SQLite."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, Literal, NamedTuple

from aether.database.sqlite_store import SQLiteStore

SETTING_XP_STATE = "assistant.xp_state"
XPSource = Literal["task", "routine", "focus", "blitz", "mode", "brief"]
# The interface reports only these itself; tasks, routines and briefs are counted where they really happen.
ClientXPSource = Literal["focus", "blitz", "mode"]

HISTORY_LIMIT = 30
DAILY_LIMIT = 200
STREAK_BONUS = 5
STREAK_BONUS_DAYS = 7


class _Rule(NamedTuple):
    points: int
    cooldown: int  # seconds between two awards from the same source
    per_day: int


_RULES: dict[str, _Rule] = {
    "task": _Rule(15, 60, 4),
    "routine": _Rule(20, 300, 3),
    "focus": _Rule(25, 600, 4),
    "blitz": _Rule(20, 60, 3),
    "mode": _Rule(10, 60, 3),
    "brief": _Rule(10, 0, 1),
}

# The backend's own price list: a catalog file from elsewhere cannot make an Ultra extension free.
ULTRA_PRICES: dict[str, int] = {
    "ultra-orb-forge": 200,
    "ultra-command-center": 300,
    "ultra-second-brain": 400,
    "ultra-macro-studio": 500,
}


class XPError(ValueError):
    """The purchase is not possible; the message is shown to the user."""


def _count(value: object) -> int:
    return max(0, int(value)) if isinstance(value, (int, float)) else 0


class XPService:
    def __init__(
        self,
        store: SQLiteStore,
        *,
        clock: Callable[[], float] = time.time,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._store = store
        self._clock = clock
        self._today = today
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        try:
            saved = json.loads(self._store.get_setting(SETTING_XP_STATE, "") or "{}")
        except json.JSONDecodeError:
            saved = {}
        if not isinstance(saved, dict):
            saved = {}

        def table(name: str) -> dict[str, Any]:
            value = saved.get(name)
            return value if isinstance(value, dict) else {}

        last_day = saved.get("last_active_day")
        unlocked = {key: _count(value) for key, value in table("unlocked").items()}
        history = saved.get("history")
        return {
            "xp": _count(saved.get("xp")),
            "unlocked": unlocked,
            "streak_days": _count(saved.get("streak_days")),
            "last_active_day": last_day if isinstance(last_day, str) and len(last_day) == 10 else None,
            "counts": {source: _count(table("counts").get(source)) for source in _RULES},
            "last_award": {source: _count(table("last_award").get(source)) for source in _RULES},
            "daily": {
                "day": table("daily").get("day"),
                "points": _count(table("daily").get("points")),
                "counts": {s: _count((table("daily").get("counts") or {}).get(s)) for s in _RULES},
            },
            "history": [item for item in history if isinstance(item, dict)] if isinstance(history, list) else [],
        }

    def _save(self, state: dict[str, Any]) -> None:
        state["history"] = state["history"][:HISTORY_LIMIT]
        self._store.set_setting(SETTING_XP_STATE, json.dumps(state, ensure_ascii=False))

    def _view(self, state: dict[str, Any]) -> dict[str, Any]:
        total, spent = state["xp"], sum(state["unlocked"].values())
        daily = state["daily"] if state["daily"]["day"] == self._today().isoformat() else None
        return {
            "xp": total,
            "xp_total": total,
            "xp_spent": spent,
            "xp_available": max(0, total - spent),
            "unlocked": sorted(state["unlocked"]),
            "level": total // 100 + 1,
            "next_level_xp": (total // 100 + 1) * 100,
            "level_progress": total % 100,
            "streak_days": state["streak_days"],
            "last_active_day": state["last_active_day"],
            "counts": state["counts"],
            "today_points": daily["points"] if daily else 0,
            "daily_limit": DAILY_LIMIT,
            "history": state["history"],
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._view(self._load())

    def _note(self, state: dict[str, Any], kind: str, source: str, points: int) -> None:
        state["history"].insert(0, {"kind": kind, "source": source, "points": points, "at": int(self._clock())})

    def award(self, source: XPSource) -> dict[str, Any]:
        """Add the points of one source, unless it is cooling down or its daily limit is used up."""
        rule = _RULES[source]
        day, now = self._today(), int(self._clock())
        with self._lock:
            state = self._load()
            if state["daily"]["day"] != day.isoformat():
                state["daily"] = {"day": day.isoformat(), "points": 0, "counts": dict.fromkeys(_RULES, 0)}
            daily = state["daily"]
            last = state["last_award"][source]
            # A clock set back must not lock a source for good.
            if last and 0 <= now - last < rule.cooldown:
                return self._view(state) | {"awarded": 0, "reason": "cooldown"}
            if daily["counts"][source] >= rule.per_day or daily["points"] >= DAILY_LIMIT:
                return self._view(state) | {"awarded": 0, "reason": "daily_limit"}

            gained = 0

            def gain(points: int, kind: str) -> None:
                nonlocal gained
                points = min(points, DAILY_LIMIT - daily["points"])
                if points <= 0:
                    return
                gained += points
                state["xp"] += points
                daily["points"] += points
                self._note(state, "earned", kind, points)

            if state["last_active_day"] != day.isoformat():
                yesterday = (day - timedelta(days=1)).isoformat()
                state["streak_days"] = state["streak_days"] + 1 if state["last_active_day"] == yesterday else 1
                state["last_active_day"] = day.isoformat()
                if state["streak_days"] > 1:
                    gain(STREAK_BONUS * min(state["streak_days"], STREAK_BONUS_DAYS), "streak")
            gain(rule.points, source)
            state["counts"][source] += 1
            daily["counts"][source] += 1
            state["last_award"][source] = now
            self._save(state)
            return self._view(state) | {"awarded": gained, "reason": None}

    def is_unlocked(self, extension_id: str) -> bool:
        with self._lock:
            return extension_id in self._load()["unlocked"]

    def unlock(self, extension_id: str, price: int) -> dict[str, Any]:
        """Pay once; the extension stays unlocked also after it is uninstalled."""
        with self._lock:
            state = self._load()
            if extension_id not in state["unlocked"]:
                missing = price - (state["xp"] - sum(state["unlocked"].values()))
                if missing > 0:
                    raise XPError(f"Brakuje {missing} XP, aby odblokować to rozszerzenie.")
                state["unlocked"][extension_id] = price
                self._note(state, "spent", extension_id, -price)
                self._save(state)
            return self._view(state)
