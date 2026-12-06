"""SQLite persistence layer for sessions, events, tasks, conversations, and settings."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURRENT_SCHEMA_VERSION = 3
_UNSET = object()
_ACTIVE_TASK_STATUSES = ("pending", "planning", "running", "waiting_for_approval")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json_field(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        return None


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
        """Ensure the database directory, base schema, and migrations are applied."""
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
            row = conn.execute(
                "SELECT value FROM app_metadata WHERE key = 'schema_version';"
            ).fetchone()
            version = int(row["value"]) if row else 1
            if version < 2:
                self._migrate_to_v2(conn)
            if version < 3:
                self._migrate_to_v3(conn)

    def _migrate_to_v2(self, conn: sqlite3.Connection) -> None:
        """Safely extend v1 schema with tasks and task_steps tables."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                session_id TEXT,
                command TEXT NOT NULL,
                title TEXT NOT NULL,
                task_type TEXT NOT NULL,
                status TEXT NOT NULL,
                current_step_index INTEGER,
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                result_json TEXT,
                error TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS task_steps (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                step_index INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                action_type TEXT NOT NULL,
                status TEXT NOT NULL,
                result_json TEXT,
                error TEXT,
                started_at TEXT,
                completed_at TEXT,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
            CREATE INDEX IF NOT EXISTS idx_task_steps_task_id ON task_steps(task_id, step_index);
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', '2', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v3(self, conn: sqlite3.Connection) -> None:
        """Safely extend v2 schema with AI conversations and messages tables."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                model TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, created_at);
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (str(CURRENT_SCHEMA_VERSION), _utc_now_iso()),
        )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        """Read a persisted non-secret configuration value from app_metadata."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT value FROM app_metadata WHERE key = ?;",
                (key,),
            ).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        """Persist a non-secret configuration value in app_metadata."""
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO app_metadata (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at;
                """,
                (key, value, _utc_now_iso()),
            )

    def ensure_conversation(self, conversation_id: str, title: str = "Rozmowa AETHER") -> dict[str, Any]:
        """Create or fetch a conversation record."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO conversations (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING;
                """,
                (conversation_id, title, now, now),
            )
            row = conn.execute(
                "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?;",
                (conversation_id,),
            ).fetchone()
        return dict(row) if row else {}

    def get_latest_conversation(self) -> dict[str, Any] | None:
        """Return the most recently updated conversation, or None."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT id, title, created_at, updated_at FROM conversations ORDER BY rowid DESC LIMIT 1;"
            ).fetchone()
        return dict(row) if row else None

    def add_message(
        self,
        *,
        message_id: str,
        conversation_id: str,
        role: str,
        content: str,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Append a message to a conversation and update its timestamp."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, model, created_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (message_id, conversation_id, role, content, model, now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?;",
                (now, conversation_id),
            )
            row = conn.execute(
                "SELECT id, conversation_id, role, content, model, created_at FROM messages WHERE id = ?;",
                (message_id,),
            ).fetchone()
        return dict(row) if row else {}

    def list_messages(self, conversation_id: str, *, limit: int = 24) -> list[dict[str, Any]]:
        """Return the most recent messages in chronological order."""
        safe_limit = max(1, min(limit, 100))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, model, created_at
                FROM (
                    SELECT id, conversation_id, role, content, model, created_at, rowid
                    FROM messages
                    WHERE conversation_id = ?
                    ORDER BY rowid DESC
                    LIMIT ?
                )
                ORDER BY rowid ASC;
                """,
                (conversation_id, safe_limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_conversation(self, conversation_id: str) -> None:
        """Delete a conversation and its messages."""
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM conversations WHERE id = ?;", (conversation_id,))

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

    def create_task(
        self,
        *,
        task_id: str,
        session_id: str | None,
        command: str,
        title: str,
        task_type: str,
        status: str,
    ) -> dict[str, Any]:
        """Insert a new task row and return its hydrated representation."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    id, session_id, command, title, task_type, status,
                    current_step_index, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, NULL, ?);
                """,
                (task_id, session_id, command, title, task_type, status, now),
            )
        task = self.get_task(task_id)
        if task is None:
            raise RuntimeError(f"Failed to read newly created task {task_id}")
        return task

    def add_task_steps(self, task_id: str, steps: list[dict[str, Any]]) -> None:
        """Insert planned steps for a task."""
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                """
                INSERT INTO task_steps (
                    id, task_id, step_index, title, description, action_type, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        step["id"],
                        task_id,
                        step["step_index"],
                        step["title"],
                        step["description"],
                        step["action_type"],
                        step["status"],
                    )
                    for step in steps
                ],
            )

    def update_task(
        self,
        task_id: str,
        *,
        title: str | object = _UNSET,
        task_type: str | object = _UNSET,
        status: str | object = _UNSET,
        current_step_index: int | None | object = _UNSET,
        started_at: str | None | object = _UNSET,
        completed_at: str | None | object = _UNSET,
        result: dict[str, Any] | None | object = _UNSET,
        error: str | None | object = _UNSET,
    ) -> dict[str, Any] | None:
        """Update selected fields on a task row."""
        assignments: list[str] = []
        values: list[Any] = []
        if title is not _UNSET:
            assignments.append("title = ?")
            values.append(title)
        if task_type is not _UNSET:
            assignments.append("task_type = ?")
            values.append(task_type)
        if status is not _UNSET:
            assignments.append("status = ?")
            values.append(status)
        if current_step_index is not _UNSET:
            assignments.append("current_step_index = ?")
            values.append(current_step_index)
        if started_at is not _UNSET:
            assignments.append("started_at = ?")
            values.append(started_at)
        if completed_at is not _UNSET:
            assignments.append("completed_at = ?")
            values.append(completed_at)
        if result is not _UNSET:
            assignments.append("result_json = ?")
            values.append(json.dumps(result) if result is not None else None)
        if error is not _UNSET:
            assignments.append("error = ?")
            values.append(error)

        if assignments:
            values.append(task_id)
            sql = f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?;"
            with closing(self._connect()) as conn, conn:
                conn.execute(sql, values)
        return self.get_task(task_id)

    def update_task_step(
        self,
        step_id: str,
        *,
        status: str | object = _UNSET,
        result: dict[str, Any] | None | object = _UNSET,
        error: str | None | object = _UNSET,
        started_at: str | None | object = _UNSET,
        completed_at: str | None | object = _UNSET,
    ) -> None:
        """Update selected fields on a task_steps row."""
        assignments: list[str] = []
        values: list[Any] = []
        if status is not _UNSET:
            assignments.append("status = ?")
            values.append(status)
        if result is not _UNSET:
            assignments.append("result_json = ?")
            values.append(json.dumps(result) if result is not None else None)
        if error is not _UNSET:
            assignments.append("error = ?")
            values.append(error)
        if started_at is not _UNSET:
            assignments.append("started_at = ?")
            values.append(started_at)
        if completed_at is not _UNSET:
            assignments.append("completed_at = ?")
            values.append(completed_at)

        if assignments:
            values.append(step_id)
            sql = f"UPDATE task_steps SET {', '.join(assignments)} WHERE id = ?;"
            with closing(self._connect()) as conn, conn:
                conn.execute(sql, values)

    def _hydrate_task(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        step_rows = conn.execute(
            """
            SELECT id, task_id, step_index, title, description, action_type,
                   status, result_json, error, started_at, completed_at
            FROM task_steps
            WHERE task_id = ?
            ORDER BY step_index ASC;
            """,
            (row["id"],),
        ).fetchall()

        steps: list[dict[str, Any]] = []
        for s in step_rows:
            steps.append(
                {
                    "id": s["id"],
                    "task_id": s["task_id"],
                    "step_index": int(s["step_index"]),
                    "title": s["title"],
                    "description": s["description"],
                    "action_type": s["action_type"],
                    "status": s["status"],
                    "result": _parse_json_field(s["result_json"]),
                    "error": s["error"],
                    "started_at": s["started_at"],
                    "completed_at": s["completed_at"],
                }
            )

        completed_steps = sum(1 for step in steps if step["status"] == "completed")
        current_step = next(
            (step for step in steps if step["step_index"] == row["current_step_index"]),
            None,
        )

        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "command": row["command"],
            "title": row["title"],
            "task_type": row["task_type"],
            "status": row["status"],
            "current_step_index": row["current_step_index"],
            "current_step": current_step,
            "steps": steps,
            "progress": {
                "completed_steps": completed_steps,
                "total_steps": len(steps),
            },
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "result": _parse_json_field(row["result_json"]),
            "error": row["error"],
        }

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        """Return a single task with its steps, or None."""
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?;", (task_id,)).fetchone()
            if row is None:
                return None
            return self._hydrate_task(conn, row)

    def get_current_task(self) -> dict[str, Any] | None:
        """Return the active task if any, otherwise the most recent task."""
        placeholders = ",".join("?" for _ in _ACTIVE_TASK_STATUSES)
        with closing(self._connect()) as conn:
            active = conn.execute(
                f"""
                SELECT * FROM tasks
                WHERE status IN ({placeholders})
                ORDER BY rowid DESC
                LIMIT 1;
                """,
                _ACTIVE_TASK_STATUSES,
            ).fetchone()
            if active is not None:
                return self._hydrate_task(conn, active)

            latest = conn.execute(
                "SELECT * FROM tasks ORDER BY rowid DESC LIMIT 1;"
            ).fetchone()
            if latest is None:
                return None
            return self._hydrate_task(conn, latest)

    def list_tasks(
        self,
        *,
        limit: int = 30,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return persisted tasks ordered newest first."""
        safe_limit = max(1, min(limit, 100))
        with closing(self._connect()) as conn:
            if status:
                rows = conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE status = ?
                    ORDER BY rowid DESC
                    LIMIT ?;
                    """,
                    (status, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM tasks
                    ORDER BY rowid DESC
                    LIMIT ?;
                    """,
                    (safe_limit,),
                ).fetchall()
            return [self._hydrate_task(conn, row) for row in rows]

    def mark_interrupted_tasks_failed(self, reason: str) -> int:
        """Mark any leftover active tasks from an interrupted run as failed."""
        now = _utc_now_iso()
        placeholders = ",".join("?" for _ in _ACTIVE_TASK_STATUSES)
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                f"SELECT id FROM tasks WHERE status IN ({placeholders});",
                _ACTIVE_TASK_STATUSES,
            ).fetchall()
            task_ids = [r["id"] for r in rows]
            if not task_ids:
                return 0

            task_placeholders = ",".join("?" for _ in task_ids)
            conn.execute(
                f"""
                UPDATE tasks
                SET status = 'failed', completed_at = ?, error = ?
                WHERE id IN ({task_placeholders});
                """,
                [now, reason, *task_ids],
            )
            conn.execute(
                f"""
                UPDATE task_steps
                SET status = 'cancelled', completed_at = ?
                WHERE task_id IN ({task_placeholders})
                  AND status IN ('pending', 'ready', 'running', 'waiting_for_approval');
                """,
                [now, *task_ids],
            )
            return len(task_ids)

    def get_stats(self) -> dict[str, Any]:
        """Return basic database statistics."""
        exists = self.db_path.exists()
        if not exists:
            return {
                "db_path": str(self.db_path),
                "exists": False,
                "sqlite_version": sqlite3.sqlite_version,
                "schema_version": CURRENT_SCHEMA_VERSION,
                "session_count": 0,
                "event_count": 0,
                "task_count": 0,
                "message_count": 0,
            }
        with closing(self._connect()) as conn:
            session_count = conn.execute("SELECT COUNT(*) FROM sessions;").fetchone()[0]
            event_count = conn.execute("SELECT COUNT(*) FROM events;").fetchone()[0]
            task_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='tasks';"
            ).fetchone()
            task_count = (
                conn.execute("SELECT COUNT(*) FROM tasks;").fetchone()[0]
                if task_table
                else 0
            )
            msg_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='messages';"
            ).fetchone()
            message_count = (
                conn.execute("SELECT COUNT(*) FROM messages;").fetchone()[0]
                if msg_table
                else 0
            )
            ver_row = conn.execute(
                "SELECT value FROM app_metadata WHERE key = 'schema_version';"
            ).fetchone()
            schema_version = int(ver_row["value"]) if ver_row else 1
        return {
            "db_path": str(self.db_path),
            "exists": True,
            "sqlite_version": sqlite3.sqlite_version,
            "schema_version": schema_version,
            "session_count": int(session_count),
            "event_count": int(event_count),
            "task_count": int(task_count),
            "message_count": int(message_count),
        }
