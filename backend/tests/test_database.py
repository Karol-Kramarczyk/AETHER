"""Tests for the SQLite persistence layer and schema migrations (v1->v2->v3)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from aether.database.sqlite_store import CURRENT_SCHEMA_VERSION, SQLiteStore


def test_sqlite_initializes_and_persists_sessions_and_events(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "aether.db"
    store = SQLiteStore(db_path)

    pre_stats = store.get_stats()
    assert pre_stats["exists"] is False

    store.initialize()
    assert db_path.exists()

    session = store.record_session_start("sess-1", client_type="test")
    assert session["id"] == "sess-1"
    assert session["status"] == "active"

    event_id = store.record_event(
        "unit_test",
        "pytest",
        "Database write verified",
        session_id="sess-1",
    )
    assert event_id > 0

    events = store.list_recent_events(limit=5)
    assert len(events) == 1
    assert events[0]["event_type"] == "unit_test"
    assert events[0]["message"] == "Database write verified"

    stats = store.get_stats()
    assert stats["exists"] is True
    assert stats["schema_version"] == CURRENT_SCHEMA_VERSION
    assert stats["session_count"] == 1
    assert stats["event_count"] == 1
    assert stats["task_count"] == 0
    assert stats["message_count"] == 0


def test_sqlite_migrates_v1_through_v3_without_losing_existing_data(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v1.db"
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                status TEXT NOT NULL,
                client_type TEXT NOT NULL
            );
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                event_type TEXT NOT NULL,
                source TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO sessions VALUES ('old-sess', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', 'active', 'backend');
            INSERT INTO events (session_id, event_type, source, message, created_at)
            VALUES ('old-sess', 'legacy_event', 'test', 'Preserved row', '2026-01-01T00:00:00Z');
            INSERT INTO app_metadata VALUES ('schema_version', '1', '2026-01-01T00:00:00Z');
            """
        )

    store = SQLiteStore(db_path)
    store.initialize()

    stats = store.get_stats()
    assert stats["schema_version"] == CURRENT_SCHEMA_VERSION
    assert stats["schema_version"] == 10
    assert stats["memory_count"] == 0
    assert stats["playbook_count"] == 0
    assert stats["session_count"] == 1
    assert stats["event_count"] == 1
    assert stats["task_count"] == 0
    assert stats["message_count"] == 0
    assert stats["security_event_count"] == 0

    events = store.list_recent_events(limit=5)
    assert events[0]["message"] == "Preserved row"
