"""Timers and reminders kept in SQLite; a small thread fires them, also after a restart."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any, Literal

from aether.database.sqlite_store import SQLiteStore

logger = logging.getLogger("aether.reminders")

MAX_SECONDS = 366 * 24 * 3600
MAX_ACTIVE = 100
_LATE_AFTER_SECONDS = 60
# Waking up now and then keeps timers right after sleep or a clock change.
_MAX_WAIT_SECONDS = 20.0

ReminderKind = Literal["timer", "reminder", "pomodoro"]


class ReminderService:
    def __init__(self, store: SQLiteStore, *, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._clock = clock
        self._changed = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self.on_due: Callable[[dict[str, Any]], None] = lambda _reminder: None

    def start(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(target=self._loop, name="aether-reminders", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._changed.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def create(
        self, kind: ReminderKind, text: str, due_at: float, *, cycle: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        now = self._clock()
        if not (0 < due_at - now <= MAX_SECONDS):
            raise ValueError("Czas musi być w przyszłości, najdalej za rok.")
        if len(self._store.list_reminders("active")) >= MAX_ACTIVE:
            raise ValueError("Osiągnięto limit 100 aktywnych przypomnień.")
        reminder = {
            "reminder_id": str(uuid.uuid4()), "kind": kind, "text": text.strip(), "created_at": now, "due_at": due_at
        }  # fmt: skip
        self._store.insert_reminder(**reminder, cycle=cycle)
        self._changed.set()
        return reminder

    def active(self) -> list[dict[str, Any]]:
        return self._store.list_reminders("active")

    def due(self) -> list[dict[str, Any]]:
        """Fired reminders the user has not dismissed yet."""
        return self._store.list_reminders("due")

    def cancel(self, reminder_id: str | None = None) -> int:
        """Cancel one active reminder, or all of them."""
        ids = [reminder_id] if reminder_id else [item["id"] for item in self.active()]
        return sum(self._store.move_reminder(item, from_status="active", to_status="done") for item in ids)

    def dismiss(self, reminder_id: str) -> bool:
        return self._store.move_reminder(reminder_id, from_status="due", to_status="done")

    def fire_due(self) -> list[dict[str, Any]]:
        now, fired = self._clock(), []
        for item in self.active():
            if item["due_at"] > now:
                break
            late = now - item["due_at"] > _LATE_AFTER_SECONDS
            if self._store.move_reminder(item["id"], from_status="active", to_status="due", late=late):
                fired.append({**item, "status": "due", "late": late})
        return fired

    def deliver(self, fired: list[dict[str, Any]]) -> None:
        for item in fired:
            self.on_due(item)

    def _loop(self) -> None:
        while not self._stopping.is_set():
            self._changed.clear()
            wait = _MAX_WAIT_SECONDS
            try:
                self.deliver(self.fire_due())
                nearest = self.active()[:1]
                if nearest:
                    wait = min(wait, max(0.05, nearest[0]["due_at"] - self._clock()))
            except Exception:
                logger.exception("Reminder check failed")
            self._changed.wait(wait)
