"""SQLite persistence layer for sessions, events, and metadata."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteStore:
    """Lightweight SQLite repository for local AETHER state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def initialize(self) -> None:
        """Ensure the database directory and schema exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    client_type TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    event_type TEXT NOT NULL,
                    source TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS app_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT INTO app_metadata (key, value, updated_at)
                VALUES ('schema_version', '1', ?)
                ON CONFLICT(key) DO NOTHING;
                """,
                (_utc_now_iso(),),
            )

    def record_session_start(self, session_id: str, client_type: str = "backend") -> dict[str, Any]:
        """Insert or update a session record and return its stored representation."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO sessions (id, started_at, last_seen_at, status, client_type)
                VALUES (?, ?, ?, 'active', ?)
                ON CONFLICT(id) DO UPDATE SET
                    last_seen_at = excluded.last_seen_at,
                    status = 'active';
                """,
                (session_id, now, now, client_type),
            )
            row = conn.execute(
                "SELECT id, started_at, last_seen_at, status, client_type FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        return dict(row) if row else {}

    def record_event(
        self,
        event_type: str,
        source: str,
        message: str,
        *,
        session_id: str | None = None,
    ) -> int:
        """Persist an activity/system event and return its row id."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """
                INSERT INTO events (session_id, event_type, source, message, created_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (session_id, event_type, source, message, now),
            )
            return int(cursor.lastrowid or 0)

    def list_recent_events(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return the most recent persisted events."""
        safe_limit = max(1, min(limit, 100))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, event_type, source, message, created_at
                FROM events
                ORDER BY id DESC
                LIMIT ?;
                """,
                (safe_limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_stats(self) -> dict[str, Any]:
        """Return basic database statistics."""
        exists = self.db_path.exists()
        if not exists:
            return {
                "db_path": str(self.db_path),
                "exists": False,
                "sqlite_version": sqlite3.sqlite_version,
                "session_count": 0,
                "event_count": 0,
            }
        with closing(self._connect()) as conn:
            session_count = conn.execute("SELECT COUNT(*) FROM sessions;").fetchone()[0]
            event_count = conn.execute("SELECT COUNT(*) FROM events;").fetchone()[0]
        return {
            "db_path": str(self.db_path),
            "exists": True,
            "sqlite_version": sqlite3.sqlite_version,
            "session_count": int(session_count),
            "event_count": int(event_count),
        }
