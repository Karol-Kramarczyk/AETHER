"""Tests for the SQLite persistence layer."""

from __future__ import annotations

from pathlib import Path

from aether.database.sqlite_store import SQLiteStore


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
    assert stats["session_count"] == 1
    assert stats["event_count"] == 1
