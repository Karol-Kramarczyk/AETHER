"""Lightweight local XP and daily streak tracker persisted in SQLite app_metadata (schema v12 compatible)."""

from __future__ import annotations

import json
import threading
from datetime import date, timedelta
from typing import Any, Literal

from aether.database.sqlite_store import SQLiteStore

SETTING_XP_STATE = "assistant.xp_state"
XPSource = Literal["task", "routine", "focus", "blitz", "mode"]

_SOURCE_POINTS: dict[XPSource, int] = {
    "task": 15,
    "routine": 20,
    "focus": 25,
    "blitz": 20,
    "mode": 10,
}


def _default_state() -> dict[str, Any]:
    return {
        "xp": 0,
        "streak_days": 0,
        "last_active_day": None,
        "counts": {
            "task": 0,
            "routine": 0,
            "focus": 0,
            "blitz": 0,
            "mode": 0,
        },
    }


class XPService:
    """Discreet local XP & daily streak counter without telemetry or noisy popups."""

    def __init__(self, store: SQLiteStore) -> None:
        self._store = store
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        raw = self._store.get_setting(SETTING_XP_STATE, "")
        base = _default_state()
        if not raw:
            return base
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return base
        if not isinstance(parsed, dict):
            return base
        xp = max(0, int(parsed.get("xp", 0)))
        streak_days = max(0, int(parsed.get("streak_days", 0)))
        last_active = parsed.get("last_active_day")
        if not isinstance(last_active, str) or len(last_active) != 10:
            last_active = None
        raw_counts = parsed.get("counts") if isinstance(parsed.get("counts"), dict) else {}
        counts = {k: max(0, int(raw_counts.get(k, 0))) for k in base["counts"]}
        return {
            "xp": xp,
            "streak_days": streak_days,
            "last_active_day": last_active,
            "counts": counts,
        }

    @staticmethod
    def _decorate(state: dict[str, Any]) -> dict[str, Any]:
        xp = int(state["xp"])
        level = xp // 100 + 1
        next_level_xp = level * 100
        return {
            **state,
            "level": level,
            "next_level_xp": next_level_xp,
            "level_progress": xp % 100,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._decorate(self._load())

    def award(self, source: XPSource, *, points: int | None = None, today: date | None = None) -> dict[str, Any]:
        gain = _SOURCE_POINTS[source] if points is None else max(1, min(100, int(points)))
        current_day = today or date.today()
        day_iso = current_day.isoformat()
        yesterday_iso = (current_day - timedelta(days=1)).isoformat()

        with self._lock:
            state = self._load()
            state["xp"] = int(state["xp"]) + gain
            state["counts"][source] = int(state["counts"].get(source, 0)) + 1
            last = state.get("last_active_day")
            if last == day_iso:
                pass
            elif last == yesterday_iso:
                state["streak_days"] = int(state["streak_days"]) + 1
                state["last_active_day"] = day_iso
            else:
                state["streak_days"] = 1
                state["last_active_day"] = day_iso
            self._store.set_setting(SETTING_XP_STATE, json.dumps(state, ensure_ascii=False))
            return self._decorate(state)
