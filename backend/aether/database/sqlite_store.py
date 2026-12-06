"""SQLite persistence layer for sessions, events, tasks, conversations, and settings."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURRENT_SCHEMA_VERSION = 5
_UNSET = object()
_INTERRUPTED_TASK_STATUSES = ("pending", "planning", "running", "waiting_for_approval")
_CURRENT_TASK_STATUSES = ("pending", "planning", "running", "waiting_for_approval", "paused")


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
            if version < 4:
                self._migrate_to_v4(conn)
            if version < 5:
                self._migrate_to_v5(conn)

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
            VALUES ('schema_version', '3', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v4(self, conn: sqlite3.Connection) -> None:
        """Safely extend v3 schema with approvals, trusted sessions, security events, and tool step columns."""
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(task_steps);").fetchall()
        }
        if "tool_name" not in existing_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN tool_name TEXT;")
        if "tool_args_json" not in existing_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN tool_args_json TEXT;")

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS approval_requests (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                step_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                operation_summary TEXT NOT NULL,
                target_resources_json TEXT NOT NULL,
                expected_effect TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                reversible INTEGER NOT NULL,
                sends_data_externally INTEGER NOT NULL,
                arguments_json TEXT NOT NULL,
                arguments_sha256 TEXT NOT NULL,
                status TEXT NOT NULL,
                decision_reason TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                consumed_at TEXT,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_approvals_task_status
            ON approval_requests(task_id, status);

            CREATE TABLE IF NOT EXISTS trusted_sessions (
                id TEXT PRIMARY KEY,
                scope_path TEXT NOT NULL,
                allowed_tools_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT,
                revoke_reason TEXT
            );

            CREATE TABLE IF NOT EXISTS security_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                task_id TEXT,
                step_id TEXT,
                tool_name TEXT,
                risk_level TEXT,
                decision TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_security_events_created
            ON security_events(created_at);
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', '4', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v5(self, conn: sqlite3.Connection) -> None:
        """Safely extend v4 schema with Stage 6 Agent Engine columns (pause/resume, verification, repair)."""
        task_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tasks);").fetchall()
        }
        if "execution_context_json" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN execution_context_json TEXT;")
        if "error_report_json" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN error_report_json TEXT;")
        if "paused_at" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN paused_at TEXT;")

        step_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(task_steps);").fetchall()
        }
        if "intent" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN intent TEXT;")
        if "success_condition" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN success_condition TEXT;")
        if "depends_on_json" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN depends_on_json TEXT;")
        if "mutates_state" not in step_cols:
            conn.execute(
                "ALTER TABLE task_steps ADD COLUMN mutates_state INTEGER NOT NULL DEFAULT 0;"
            )
        if "output_key" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN output_key TEXT;")
        if "condition_type" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN condition_type TEXT;")
        if "verification_json" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN verification_json TEXT;")
        if "repair_json" not in step_cols:
            conn.execute("ALTER TABLE task_steps ADD COLUMN repair_json TEXT;")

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
                    id, task_id, step_index, title, description, action_type,
                    tool_name, tool_args_json, status,
                    intent, success_condition, depends_on_json,
                    mutates_state, output_key, condition_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        step["id"],
                        task_id,
                        step["step_index"],
                        step["title"],
                        step["description"],
                        step["action_type"],
                        step.get("tool_name"),
                        json.dumps(step.get("tool_args", {}), ensure_ascii=False)
                        if step.get("tool_name")
                        else None,
                        step["status"],
                        step.get("intent") or step["description"],
                        step.get("success_condition")
                        or "Operacja zakończona i niezależnie zweryfikowana.",
                        json.dumps(list(step.get("depends_on", ())), ensure_ascii=False),
                        1 if step.get("mutates_state") else 0,
                        step.get("output_key"),
                        step.get("condition_type") or "tool_verified",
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
        paused_at: str | None | object = _UNSET,
        result: dict[str, Any] | None | object = _UNSET,
        error: str | None | object = _UNSET,
        error_report: dict[str, Any] | None | object = _UNSET,
        execution_context: dict[str, Any] | None | object = _UNSET,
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
        if paused_at is not _UNSET:
            assignments.append("paused_at = ?")
            values.append(paused_at)
        if result is not _UNSET:
            assignments.append("result_json = ?")
            values.append(json.dumps(result, ensure_ascii=False) if result is not None else None)
        if error is not _UNSET:
            assignments.append("error = ?")
            values.append(error)
        if error_report is not _UNSET:
            assignments.append("error_report_json = ?")
            values.append(
                json.dumps(error_report, ensure_ascii=False) if error_report is not None else None
            )
        if execution_context is not _UNSET:
            assignments.append("execution_context_json = ?")
            values.append(
                json.dumps(execution_context, ensure_ascii=False)
                if execution_context is not None
                else None
            )

        if assignments:
            values.append(task_id)
            sql = f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?;"
            with closing(self._connect()) as conn, conn:
                conn.execute(sql, values)
        return self.get_task(task_id)

    def get_task_execution_context(self, task_id: str) -> dict[str, Any]:
        """Load the persisted execution context dictionary for safe task resume."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT execution_context_json FROM tasks WHERE id = ?;", (task_id,)
            ).fetchone()
        if row is None:
            return {}
        return _parse_json_field(row["execution_context_json"]) or {}

    def update_task_step(
        self,
        step_id: str,
        *,
        status: str | object = _UNSET,
        tool_args: dict[str, Any] | None | object = _UNSET,
        result: dict[str, Any] | None | object = _UNSET,
        error: str | None | object = _UNSET,
        verification: dict[str, Any] | None | object = _UNSET,
        repair: dict[str, Any] | None | object = _UNSET,
        started_at: str | None | object = _UNSET,
        completed_at: str | None | object = _UNSET,
    ) -> None:
        """Update selected fields on a task_steps row."""
        assignments: list[str] = []
        values: list[Any] = []
        if status is not _UNSET:
            assignments.append("status = ?")
            values.append(status)
        if tool_args is not _UNSET:
            assignments.append("tool_args_json = ?")
            values.append(
                json.dumps(tool_args, ensure_ascii=False) if tool_args is not None else None
            )
        if result is not _UNSET:
            assignments.append("result_json = ?")
            values.append(json.dumps(result, ensure_ascii=False) if result is not None else None)
        if error is not _UNSET:
            assignments.append("error = ?")
            values.append(error)
        if verification is not _UNSET:
            assignments.append("verification_json = ?")
            values.append(
                json.dumps(verification, ensure_ascii=False) if verification is not None else None
            )
        if repair is not _UNSET:
            assignments.append("repair_json = ?")
            values.append(json.dumps(repair, ensure_ascii=False) if repair is not None else None)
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

    def _format_approval_row(
        self, row: sqlite3.Row, *, include_digest: bool = False
    ) -> dict[str, Any]:
        resources: list[str] = []
        try:
            parsed_res = json.loads(row["target_resources_json"])
            if isinstance(parsed_res, list):
                resources = [str(item) for item in parsed_res]
        except json.JSONDecodeError:
            resources = []

        record: dict[str, Any] = {
            "id": row["id"],
            "task_id": row["task_id"],
            "step_id": row["step_id"],
            "tool_name": row["tool_name"],
            "operation_summary": row["operation_summary"],
            "target_resources": resources,
            "expected_effect": row["expected_effect"],
            "risk_level": row["risk_level"],
            "reversible": bool(row["reversible"]),
            "sends_data_externally": bool(row["sends_data_externally"]),
            "arguments": _parse_json_field(row["arguments_json"]) or {},
            "status": row["status"],
            "decision_reason": row["decision_reason"],
            "created_at": row["created_at"],
            "decided_at": row["decided_at"],
            "consumed_at": row["consumed_at"],
        }
        if include_digest:
            record["arguments_sha256"] = row["arguments_sha256"]
        return record

    def _hydrate_task(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        step_rows = conn.execute(
            """
            SELECT id, task_id, step_index, title, description, action_type,
                   tool_name, tool_args_json, status, result_json, error,
                   started_at, completed_at,
                   intent, success_condition, depends_on_json, mutates_state,
                   output_key, condition_type, verification_json, repair_json
            FROM task_steps
            WHERE task_id = ?
            ORDER BY step_index ASC;
            """,
            (row["id"],),
        ).fetchall()

        steps: list[dict[str, Any]] = []
        for s in step_rows:
            depends_on: list[int] = []
            if s["depends_on_json"]:
                try:
                    parsed_deps = json.loads(s["depends_on_json"])
                    if isinstance(parsed_deps, list):
                        depends_on = [int(idx) for idx in parsed_deps]
                except (json.JSONDecodeError, TypeError, ValueError):
                    depends_on = []
            steps.append(
                {
                    "id": s["id"],
                    "task_id": s["task_id"],
                    "step_index": int(s["step_index"]),
                    "title": s["title"],
                    "description": s["description"],
                    "intent": s["intent"] or s["description"],
                    "success_condition": s["success_condition"]
                    or "Operacja zakończona i niezależnie zweryfikowana.",
                    "depends_on": depends_on,
                    "mutates_state": bool(s["mutates_state"]),
                    "output_key": s["output_key"],
                    "condition_type": s["condition_type"] or "tool_verified",
                    "action_type": s["action_type"],
                    "tool_name": s["tool_name"],
                    "tool_args": _parse_json_field(s["tool_args_json"]) or {},
                    "status": s["status"],
                    "result": _parse_json_field(s["result_json"]),
                    "verification": _parse_json_field(s["verification_json"]),
                    "repair": _parse_json_field(s["repair_json"]),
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

        approval_row = conn.execute(
            """
            SELECT * FROM approval_requests
            WHERE task_id = ? AND status = 'pending'
            ORDER BY rowid DESC
            LIMIT 1;
            """,
            (row["id"],),
        ).fetchone()
        pending_approval = (
            self._format_approval_row(approval_row, include_digest=False)
            if approval_row is not None
            else None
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
            "pending_approval": pending_approval,
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "paused_at": row["paused_at"],
            "completed_at": row["completed_at"],
            "result": _parse_json_field(row["result_json"]),
            "error": row["error"],
            "error_report": _parse_json_field(row["error_report_json"]),
        }

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        """Return a single task with its steps, or None."""
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?;", (task_id,)).fetchone()
            if row is None:
                return None
            return self._hydrate_task(conn, row)

    def get_current_task(self) -> dict[str, Any] | None:
        """Return the active or paused task if any, otherwise the most recent task."""
        placeholders = ",".join("?" for _ in _CURRENT_TASK_STATUSES)
        with closing(self._connect()) as conn:
            active = conn.execute(
                f"""
                SELECT * FROM tasks
                WHERE status IN ({placeholders})
                ORDER BY rowid DESC
                LIMIT 1;
                """,
                _CURRENT_TASK_STATUSES,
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
        """Mark any leftover running/pending tasks from an interrupted run as failed (preserving paused tasks)."""
        now = _utc_now_iso()
        placeholders = ",".join("?" for _ in _INTERRUPTED_TASK_STATUSES)
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                f"SELECT id FROM tasks WHERE status IN ({placeholders});",
                _INTERRUPTED_TASK_STATUSES,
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
            conn.execute(
                f"""
                UPDATE approval_requests
                SET status = 'cancelled', decided_at = ?, decision_reason = ?
                WHERE task_id IN ({task_placeholders})
                  AND status IN ('pending', 'approved');
                """,
                [now, reason, *task_ids],
            )
            return len(task_ids)

    def create_approval_request(
        self,
        *,
        approval_id: str,
        task_id: str,
        step_id: str,
        tool_name: str,
        operation_summary: str,
        target_resources: list[str],
        expected_effect: str,
        risk_level: str,
        reversible: bool,
        sends_data_externally: bool,
        arguments: dict[str, Any],
        arguments_sha256: str,
    ) -> dict[str, Any]:
        """Persist a new pending approval request."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO approval_requests (
                    id, task_id, step_id, tool_name, operation_summary,
                    target_resources_json, expected_effect, risk_level,
                    reversible, sends_data_externally, arguments_json,
                    arguments_sha256, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?);
                """,
                (
                    approval_id,
                    task_id,
                    step_id,
                    tool_name,
                    operation_summary,
                    json.dumps(target_resources, ensure_ascii=False),
                    expected_effect,
                    risk_level,
                    1 if reversible else 0,
                    1 if sends_data_externally else 0,
                    json.dumps(arguments, ensure_ascii=False),
                    arguments_sha256,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE id = ?;", (approval_id,)
            ).fetchone()
        assert row is not None
        return self._format_approval_row(row, include_digest=False)

    def get_approval_request(
        self, approval_id: str, *, include_digest: bool = False
    ) -> dict[str, Any] | None:
        """Retrieve an approval request by id."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE id = ?;", (approval_id,)
            ).fetchone()
        if row is None:
            return None
        return self._format_approval_row(row, include_digest=include_digest)

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        """List all currently pending approval requests."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM approval_requests WHERE status = 'pending' ORDER BY rowid DESC;"
            ).fetchall()
        return [self._format_approval_row(r, include_digest=False) for r in rows]

    def decide_approval_request(
        self,
        approval_id: str,
        *,
        approved: bool,
        reason: str | None = None,
    ) -> dict[str, Any] | None:
        """Record user approval or denial for a pending request."""
        now = _utc_now_iso()
        next_status = "approved" if approved else "denied"
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """
                UPDATE approval_requests
                SET status = ?, decided_at = ?, decision_reason = ?
                WHERE id = ? AND status = 'pending';
                """,
                (next_status, now, reason, approval_id),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE id = ?;", (approval_id,)
            ).fetchone()
        return self._format_approval_row(row, include_digest=False) if row else None

    def consume_approval_request(self, approval_id: str) -> dict[str, Any] | None:
        """Atomically consume an approved request so it can never be replayed."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """
                UPDATE approval_requests
                SET status = 'consumed', consumed_at = ?
                WHERE id = ? AND status = 'approved' AND consumed_at IS NULL;
                """,
                (now, approval_id),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE id = ?;", (approval_id,)
            ).fetchone()
        return self._format_approval_row(row, include_digest=True) if row else None

    def cancel_pending_approvals_for_task(self, task_id: str, reason: str) -> int:
        """Cancel any pending or unconsumed approvals for a cancelled task."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """
                UPDATE approval_requests
                SET status = 'cancelled', decided_at = ?, decision_reason = ?
                WHERE task_id = ? AND status IN ('pending', 'approved');
                """,
                (now, reason, task_id),
            )
            return int(cursor.rowcount)

    def create_trusted_session(
        self,
        *,
        session_record_id: str,
        scope_path: str,
        allowed_tools: list[str],
        expires_at: str,
    ) -> dict[str, Any]:
        """Start a new time-limited trusted session, revoking any previous active one."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                UPDATE trusted_sessions
                SET revoked_at = ?, revoke_reason = 'Zastąpiona nową sesją zaufaną'
                WHERE revoked_at IS NULL AND expires_at > ?;
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO trusted_sessions (
                    id, scope_path, allowed_tools_json, created_at, expires_at
                )
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    session_record_id,
                    scope_path,
                    json.dumps(allowed_tools, ensure_ascii=False),
                    now,
                    expires_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM trusted_sessions WHERE id = ?;", (session_record_id,)
            ).fetchone()
        assert row is not None
        return {
            "id": row["id"],
            "scope_path": row["scope_path"],
            "allowed_tools": json.loads(row["allowed_tools_json"]),
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "revoked_at": row["revoked_at"],
        }

    def get_active_trusted_session(self, now_iso: str | None = None) -> dict[str, Any] | None:
        """Return the currently active non-expired trusted session, or None."""
        check_time = now_iso or _utc_now_iso()
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT * FROM trusted_sessions
                WHERE revoked_at IS NULL AND expires_at > ?
                ORDER BY rowid DESC
                LIMIT 1;
                """,
                (check_time,),
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "scope_path": row["scope_path"],
            "allowed_tools": json.loads(row["allowed_tools_json"]),
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "revoked_at": row["revoked_at"],
        }

    def revoke_active_trusted_session(
        self, reason: str = "Zakończona ręcznie przez użytkownika"
    ) -> bool:
        """Immediately revoke any active trusted session."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """
                UPDATE trusted_sessions
                SET revoked_at = ?, revoke_reason = ?
                WHERE revoked_at IS NULL AND expires_at > ?;
                """,
                (now, reason, now),
            )
            return cursor.rowcount > 0

    def record_security_event(
        self,
        *,
        decision: str,
        reason: str,
        session_id: str | None = None,
        task_id: str | None = None,
        step_id: str | None = None,
        tool_name: str | None = None,
        risk_level: str | None = None,
    ) -> int:
        """Persist a security/permission audit decision."""
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """
                INSERT INTO security_events (
                    session_id, task_id, step_id, tool_name, risk_level,
                    decision, reason, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (session_id, task_id, step_id, tool_name, risk_level, decision, reason, now),
            )
            return int(cursor.lastrowid or 0)

    def list_security_events(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent security/permission audit decisions ordered newest first."""
        safe_limit = max(1, min(limit, 100))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, task_id, step_id, tool_name, risk_level,
                       decision, reason, created_at
                FROM security_events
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
                "schema_version": CURRENT_SCHEMA_VERSION,
                "session_count": 0,
                "event_count": 0,
                "task_count": 0,
                "message_count": 0,
                "security_event_count": 0,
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
            sec_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='security_events';"
            ).fetchone()
            security_event_count = (
                conn.execute("SELECT COUNT(*) FROM security_events;").fetchone()[0]
                if sec_table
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
            "security_event_count": int(security_event_count),
        }
