"""Notification center: a short local history of what AETHER wanted to tell the user, without any secrets."""

from __future__ import annotations

import threading
import time
from typing import Any, Literal

from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore

NotificationKind = Literal["system", "timer", "voice", "security", "focus", "routine"]
KEEP = 200


class NotificationCenter:
    def __init__(self, store: SQLiteStore) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._recent: dict[tuple[str, str], float] = {}

    def add(self, kind: NotificationKind, text: str, *, quiet_seconds: float = 60.0) -> bool:
        """Keep one entry; the same text again within ``quiet_seconds`` is skipped."""
        text = redact_text(" ".join(text.split()))[:300]
        now = time.time()
        with self._lock:
            self._recent = {key: at for key, at in self._recent.items() if now - at < 3600}
            if now - self._recent.get((kind, text), 0) < quiet_seconds:
                return False
            self._recent[(kind, text)] = now
        with self._store.transaction() as conn:
            conn.execute("INSERT INTO notifications (kind, text, created_at) VALUES (?, ?, ?);", (kind, text, now))
            conn.execute(
                "DELETE FROM notifications WHERE id <= (SELECT MAX(id) FROM notifications) - ?;", (KEEP,)
            )
        return True

    def list(self) -> list[dict[str, Any]]:
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT ?;", (KEEP,)).fetchall()
        return [{**dict(row), "read": bool(row["read"])} for row in rows]

    def unread(self) -> int:
        with self._store.transaction() as conn:
            return conn.execute("SELECT COUNT(*) FROM notifications WHERE read = 0;").fetchone()[0]

    def mark_read(self) -> None:
        with self._store.transaction() as conn:
            conn.execute("UPDATE notifications SET read = 1 WHERE read = 0;")

    def clear(self) -> None:
        with self._store.transaction() as conn:
            conn.execute("DELETE FROM notifications;")
