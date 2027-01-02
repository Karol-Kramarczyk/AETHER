"""SQLite persistence layer for sessions, events, tasks, conversations, and settings."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURRENT_SCHEMA_VERSION = 16
MAX_UNDO_ENTRIES = 20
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
        self.on_r4_block: Callable[[str], object] | None = None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """One committed (or rolled back) unit of work for services that keep their own tables."""
        with closing(self._connect()) as conn, conn:
            yield conn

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
            if version < 6:
                self._migrate_to_v6(conn)
            if version < 7:
                self._migrate_to_v7(conn)
            if version < 8:
                self._migrate_to_v8(conn)
            if version < 9:
                self._migrate_to_v9(conn)
            if version < 10:
                self._migrate_to_v10(conn)
            if version < 11:
                self._migrate_to_v11(conn)
            if version < 12:
                self._migrate_to_v12(conn)
            if version < 13:
                self._migrate_to_v13(conn)
            if version < 14:
                self._migrate_to_v14(conn)
            if version < 15:
                self._migrate_to_v15(conn)
            if version < 16:
                self._migrate_to_v16(conn)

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
            VALUES ('schema_version', '5', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v6(self, conn: sqlite3.Connection) -> None:
        """Safely extend v5 schema with memory_entries table and startup recovery_pending flag."""
        task_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tasks);").fetchall()
        }
        if "recovery_pending" not in task_cols:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN recovery_pending INTEGER NOT NULL DEFAULT 0;"
            )

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memory_entries (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                key TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata_json TEXT,
                source TEXT NOT NULL,
                confirmed INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                verified_at TEXT
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_memory_cat_key
            ON memory_entries(category, key);

            CREATE INDEX IF NOT EXISTS idx_memory_category
            ON memory_entries(category, updated_at);
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', '6', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v7(self, conn: sqlite3.Connection) -> None:
        """Safely extend v6 schema with procedural memory playbooks table."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS playbooks (
                id TEXT PRIMARY KEY,
                trigger_pattern TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                avoid_errors TEXT NOT NULL DEFAULT '',
                success_count INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_playbooks_updated
            ON playbooks(updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_playbooks_success
            ON playbooks(success_count DESC, updated_at DESC);
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', '7', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v8(self, conn: sqlite3.Connection) -> None:
        """Add reminders/timers and user-defined scenes."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at REAL NOT NULL,
                due_at REAL NOT NULL,
                status TEXT NOT NULL,
                late INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_reminders_status ON reminders(status, due_at);

            CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', '8', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v9(self, conn: sqlite3.Connection) -> None:
        """Add workspace presets and the data of built-in plugins: notes, focus sessions, cube times."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                layout_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS plugin_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                pinned INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                deleted_at REAL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS plugin_notes_fts USING fts5(words, tokenize = 'unicode61');
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT NOT NULL,
                planned_seconds INTEGER NOT NULL,
                break_seconds INTEGER NOT NULL DEFAULT 0,
                started_at REAL NOT NULL,
                ended_at REAL,
                status TEXT NOT NULL,
                reminder_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_focus_started ON focus_sessions(started_at);
            CREATE TABLE IF NOT EXISTS cube_solves (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event TEXT NOT NULL,
                centiseconds INTEGER NOT NULL,
                penalty TEXT NOT NULL,
                scramble TEXT NOT NULL,
                solved_at REAL NOT NULL,
                in_session INTEGER NOT NULL DEFAULT 1
            );
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', '9', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (_utc_now_iso(),),
        )

    def _migrate_to_v10(self, conn: sqlite3.Connection) -> None:
        """Add the document index, notifications, daily counters, flashcards, habits and Markdown documents."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS kb_files (
                id INTEGER PRIMARY KEY,
                path TEXT NOT NULL UNIQUE,
                mtime_ns INTEGER NOT NULL,
                size INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS kb_chunks (
                id INTEGER PRIMARY KEY,
                file_id INTEGER NOT NULL,
                line INTEGER NOT NULL,
                text TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_kb_chunks_file ON kb_chunks(file_id);
            CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(words, tokenize = 'unicode61');
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at REAL NOT NULL,
                read INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS usage_daily (
                day TEXT NOT NULL,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (day, kind, name)
            );
            CREATE TABLE IF NOT EXISTS flashcards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck TEXT NOT NULL,
                front TEXT NOT NULL,
                back TEXT NOT NULL,
                ease REAL NOT NULL DEFAULT 2.5,
                interval_days REAL NOT NULL DEFAULT 0,
                due_at REAL NOT NULL DEFAULT 0,
                reps INTEGER NOT NULL DEFAULT 0,
                UNIQUE (deck, front)
            );
            CREATE INDEX IF NOT EXISTS idx_flashcards_due ON flashcards(deck, due_at);
            CREATE TABLE IF NOT EXISTS flashcard_days (
                day TEXT PRIMARY KEY,
                reviews INTEGER NOT NULL DEFAULT 0,
                remembered INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS habits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_at REAL NOT NULL,
                archived INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS habit_days (
                habit_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                PRIMARY KEY (habit_id, day)
            );
            CREATE TABLE IF NOT EXISTS markdown_docs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at REAL NOT NULL,
                deleted_at REAL
            );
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
            ("10", _utc_now_iso()),
        )

    def _migrate_to_v11(self, conn: sqlite3.Connection) -> None:
        """Conversations can be pinned to the top of the history."""
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(conversations);")}
        if "pinned" not in columns:
            conn.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;")
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('schema_version', ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            ("11", _utc_now_iso()),
        )

    def _migrate_to_v12(self, conn: sqlite3.Connection) -> None:
        """Add installed_extensions and extension_sources tables for the Extension Store."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS installed_extensions (
                id TEXT PRIMARY KEY,
                version TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('enabled', 'disabled')),
                installed_at TEXT NOT NULL,
                source TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                install_path TEXT NOT NULL,
                granted_permissions TEXT NOT NULL DEFAULT '[]',
                venv_path TEXT,
                error_message TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_installed_extensions_status
                ON installed_extensions(status);
            CREATE TABLE IF NOT EXISTS extension_sources (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('local', 'https')),
                url TEXT NOT NULL UNIQUE,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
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

    def _migrate_to_v13(self, conn: sqlite3.Connection) -> None:
        """Pausing and Pomodoro rounds for timers; the vault of notes with full-text search."""
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(reminders);")}
        for column, kind in (("total_seconds", "REAL"), ("paused_left", "REAL"), ("cycle_json", "TEXT")):
            if column not in existing:
                conn.execute(f"ALTER TABLE reminders ADD COLUMN {column} {kind};")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS vault_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL CHECK(kind IN ('note', 'checklist', 'snippet')),
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                pinned INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS vault_notes_fts USING fts5(
                title, content, tags, tokenize = 'unicode61'
            );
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

    def _migrate_to_v14(self, conn: sqlite3.Connection) -> None:
        """Persistent undo metadata for Audit Center (file moves and window layouts, max 20 entries)."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS undo_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL CHECK(kind IN ('files', 'layout')),
                target TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_undo_entries_kind_id ON undo_entries(kind, id DESC);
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

    def _migrate_to_v15(self, conn: sqlite3.Connection) -> None:
        """Times and last layer scrambles of the CFOP trainer extension."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS trainer_solves (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mode TEXT NOT NULL CHECK(mode IN ('ll', 'full')),
                centiseconds INTEGER NOT NULL,
                penalty TEXT NOT NULL CHECK(penalty IN ('none', '+2', 'dnf')),
                scramble TEXT NOT NULL,
                splits TEXT NOT NULL DEFAULT '[]',
                solved_at REAL NOT NULL,
                in_session INTEGER NOT NULL DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS idx_trainer_solves_mode ON trainer_solves(mode, in_session, id);
            CREATE TABLE IF NOT EXISTS trainer_scrambles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scramble TEXT NOT NULL UNIQUE,
                starred INTEGER NOT NULL DEFAULT 0,
                used INTEGER NOT NULL DEFAULT 0,
                is_current INTEGER NOT NULL DEFAULT 0
            );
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

    def _migrate_to_v16(self, conn: sqlite3.Connection) -> None:
        """Watched product/page rules and last check statuses for the Page Watcher extension."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS page_watcher_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL CHECK(mode IN ('auto', 'text_appeared', 'text_disappeared', 'price_below')),
                match_text TEXT NOT NULL DEFAULT '',
                max_price REAL,
                interval_minutes INTEGER NOT NULL DEFAULT 5,
                tts_phrase TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'in_stock', 'out_of_stock', 'triggered', 'paused', 'blocked', 'error')),
                detected_title TEXT NOT NULL DEFAULT '',
                detected_variant TEXT NOT NULL DEFAULT '',
                detected_price TEXT NOT NULL DEFAULT '',
                consecutive_blocks INTEGER NOT NULL DEFAULT 0,
                last_checked_at REAL,
                last_triggered_at REAL,
                last_error TEXT,
                backoff_until REAL,
                next_due_at REAL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_page_watcher_enabled ON page_watcher_rules(enabled, status);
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

    # -- persistent undo entries (Audit Center) ----------------------------------------------

    def push_undo_entry(self, kind: str, target: str, payload: dict[str, Any]) -> int:
        if kind not in {"files", "layout"}:
            raise ValueError(f"Unsupported undo kind: {kind}")
        serialized = json.dumps(payload, ensure_ascii=False)
        now = _utc_now_iso()
        with self.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO undo_entries (kind, target, payload_json, created_at) VALUES (?, ?, ?, ?);",
                (kind, str(target), serialized, now),
            )
            entry_id = int(cursor.lastrowid)
            conn.execute(
                "DELETE FROM undo_entries WHERE id NOT IN (SELECT id FROM undo_entries ORDER BY id DESC LIMIT ?);",
                (MAX_UNDO_ENTRIES,),
            )
        return entry_id

    def latest_undo_entry(self, kind: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT id, kind, target, payload_json, created_at FROM undo_entries WHERE kind = ? ORDER BY id DESC LIMIT 1;",
                (kind,),
            ).fetchone()
        if row is None:
            return None
        parsed = _parse_json_field(row["payload_json"])
        if parsed is None:
            self.delete_undo_entry(int(row["id"]))
            return None
        return {
            "id": int(row["id"]),
            "kind": str(row["kind"]),
            "target": str(row["target"]),
            "payload": parsed,
            "created_at": str(row["created_at"]),
        }

    def delete_undo_entry(self, entry_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM undo_entries WHERE id = ?;", (int(entry_id),))

    def list_undo_entries(self, limit: int = MAX_UNDO_ENTRIES) -> list[dict[str, Any]]:
        capped = max(1, min(int(limit), MAX_UNDO_ENTRIES))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, kind, target, payload_json, created_at FROM undo_entries ORDER BY id DESC LIMIT ?;",
                (capped,),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            parsed = _parse_json_field(row["payload_json"])
            if parsed is not None:
                items.append({
                    "id": int(row["id"]),
                    "kind": str(row["kind"]),
                    "target": str(row["target"]),
                    "payload": parsed,
                    "created_at": str(row["created_at"]),
                })
        return items

    # -- installed extensions & catalog sources ----------------------------------------------

    def list_installed_extensions(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM installed_extensions ORDER BY id;"
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                perms = json.loads(item.get("granted_permissions") or "[]")
                item["granted_permissions"] = perms if isinstance(perms, list) else []
            except json.JSONDecodeError:
                item["granted_permissions"] = []
            result.append(item)
        return result

    def get_installed_extension(self, extension_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM installed_extensions WHERE id = ?;",
                (extension_id,),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        try:
            perms = json.loads(item.get("granted_permissions") or "[]")
            item["granted_permissions"] = perms if isinstance(perms, list) else []
        except json.JSONDecodeError:
            item["granted_permissions"] = []
        return item

    def upsert_installed_extension(
        self,
        *,
        extension_id: str,
        version: str,
        status: str,
        source: str,
        sha256: str,
        install_path: str,
        granted_permissions: list[str],
        venv_path: str | None = None,
        error_message: str | None = None,
        installed_at: str | None = None,
    ) -> dict[str, Any]:
        ts = installed_at or _utc_now_iso()
        perms_json = json.dumps(list(granted_permissions), ensure_ascii=False)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO installed_extensions (
                    id, version, status, installed_at, source, sha256,
                    install_path, granted_permissions, venv_path, error_message
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    version = excluded.version,
                    status = excluded.status,
                    installed_at = excluded.installed_at,
                    source = excluded.source,
                    sha256 = excluded.sha256,
                    install_path = excluded.install_path,
                    granted_permissions = excluded.granted_permissions,
                    venv_path = excluded.venv_path,
                    error_message = excluded.error_message;
                """,
                (
                    extension_id,
                    version,
                    status,
                    ts,
                    source,
                    sha256,
                    install_path,
                    perms_json,
                    venv_path,
                    error_message,
                ),
            )
        record = self.get_installed_extension(extension_id)
        assert record is not None
        return record

    def update_installed_extension_status(
        self,
        extension_id: str,
        *,
        status: str,
        error_message: str | None = None,
    ) -> dict[str, Any] | None:
        with closing(self._connect()) as conn, conn:
            changed = conn.execute(
                """
                UPDATE installed_extensions
                SET status = ?, error_message = ?
                WHERE id = ?;
                """,
                (status, error_message, extension_id),
            ).rowcount
        if changed == 0:
            return None
        return self.get_installed_extension(extension_id)

    def delete_installed_extension(self, extension_id: str) -> bool:
        with closing(self._connect()) as conn, conn:
            changed = conn.execute(
                "DELETE FROM installed_extensions WHERE id = ?;",
                (extension_id,),
            ).rowcount
        return changed > 0

    def list_extension_sources(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM extension_sources ORDER BY created_at, id;"
            ).fetchall()
        return [{**dict(row), "enabled": bool(row["enabled"])} for row in rows]

    def upsert_extension_source(
        self,
        *,
        source_id: str,
        name: str,
        kind: str,
        url: str,
        enabled: bool = True,
    ) -> dict[str, Any]:
        ts = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO extension_sources (id, name, kind, url, enabled, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    kind = excluded.kind,
                    url = excluded.url,
                    enabled = excluded.enabled;
                """,
                (source_id, name, kind, url, int(enabled), ts),
            )
            row = conn.execute(
                "SELECT * FROM extension_sources WHERE id = ?;",
                (source_id,),
            ).fetchone()
        assert row is not None
        return {**dict(row), "enabled": bool(row["enabled"])}

    def delete_extension_source(self, source_id: str) -> bool:
        with closing(self._connect()) as conn, conn:
            changed = conn.execute(
                "DELETE FROM extension_sources WHERE id = ?;",
                (source_id,),
            ).rowcount
        return changed > 0

    # -- reminders and timers ----------------------------------------------------------------

    def insert_reminder(
        self, *, reminder_id: str, kind: str, text: str, created_at: float, due_at: float,
        cycle: dict[str, Any] | None = None,
    ) -> None:  # fmt: skip
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO reminders (id, kind, text, created_at, due_at, status, total_seconds, cycle_json) "
                "VALUES (?, ?, ?, ?, ?, 'active', ?, ?);",
                (reminder_id, kind, text, created_at, due_at, round(due_at - created_at, 1), json.dumps(cycle) if cycle else None),
            )

    def list_reminders(self, status: str) -> list[dict[str, Any]]:
        """Reminders with status 'active', 'paused', 'due' (waiting to be dismissed) or 'done', nearest first."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status = ? ORDER BY due_at LIMIT 200;", (status,)
            ).fetchall()
        return [
            {**{key: row[key] for key in row.keys() if key != "cycle_json"}, "late": bool(row["late"]),
             "cycle": _parse_json_field(row["cycle_json"])}
            for row in rows
        ]  # fmt: skip

    def pause_reminder(self, reminder_id: str, now: float) -> bool:
        """Keep only the time that is left; a paused timer has no due time that could fire."""
        with closing(self._connect()) as conn, conn:
            return conn.execute(
                "UPDATE reminders SET status = 'paused', paused_left = due_at - ? "
                "WHERE id = ? AND status = 'active' AND due_at > ?;",
                (now, reminder_id, now),
            ).rowcount > 0

    def resume_reminder(self, reminder_id: str, now: float) -> bool:
        with closing(self._connect()) as conn, conn:
            return conn.execute(
                "UPDATE reminders SET status = 'active', due_at = ? + paused_left, paused_left = NULL "
                "WHERE id = ? AND status = 'paused';",
                (now, reminder_id),
            ).rowcount > 0

    def move_reminder(self, reminder_id: str, *, from_status: str, to_status: str, late: bool = False) -> bool:
        """Change the status once; False when it was already changed elsewhere."""
        with closing(self._connect()) as conn, conn:
            changed = conn.execute(
                "UPDATE reminders SET status = ?, late = MAX(late, ?) WHERE id = ? AND status = ?;",
                (to_status, int(late), reminder_id, from_status),
            ).rowcount
            conn.execute(
                "DELETE FROM reminders WHERE status = 'done' AND id NOT IN "
                "(SELECT id FROM reminders WHERE status = 'done' ORDER BY due_at DESC LIMIT 50);"
            )
        return changed > 0

    # -- scenes ------------------------------------------------------------------------------

    def list_scenes(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM scenes ORDER BY created_at, rowid;").fetchall()
        return [{"id": row["id"], "name": row["name"], "steps": json.loads(row["steps_json"])} for row in rows]

    def save_scene(self, scene_id: str, name: str, steps: list[dict[str, Any]]) -> None:
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO scenes (id, name, steps_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name, steps_json = excluded.steps_json, updated_at = excluded.updated_at;
                """,
                (scene_id, name, json.dumps(steps, ensure_ascii=False), now, now),
            )

    def delete_scene(self, scene_id: str) -> bool:
        with closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM scenes WHERE id = ?;", (scene_id,)).rowcount > 0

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

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?;", (conversation_id,)
            ).fetchone()
        return dict(row) if row else None

    def rename_conversation(self, conversation_id: str, title: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE conversations SET title = ? WHERE id = ?;", (title, conversation_id))

    def list_conversations(self, query: str = "", *, limit: int = 100) -> list[dict[str, Any]]:
        """Non-empty conversations, pinned and then newest first, whose title or messages contain ``query``."""
        with closing(self._connect()) as conn:
            # SQLite ignores letter case only in ASCII; Polish letters need Python.
            conn.create_function("folded", 1, lambda text: str(text or "").casefold(), deterministic=True)
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at, c.pinned,
                       (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
                FROM conversations c
                WHERE EXISTS (
                    SELECT 1 FROM messages m WHERE m.conversation_id = c.id
                    AND (? = '' OR instr(folded(m.content), ?) > 0 OR instr(folded(c.title), ?) > 0)
                )
                ORDER BY c.pinned DESC, c.updated_at DESC, c.rowid DESC LIMIT ?;
                """,
                (*[query.strip().casefold()] * 3, max(1, min(limit, 500))),
            ).fetchall()
        return [{**dict(row), "pinned": bool(row["pinned"])} for row in rows]

    def pin_conversation(self, conversation_id: str, pinned: bool) -> bool:
        with closing(self._connect()) as conn, conn:
            changed = conn.execute(
                "UPDATE conversations SET pinned = ? WHERE id = ?;", (int(pinned), conversation_id)
            ).rowcount
        return changed > 0

    def all_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        """The whole conversation, for export."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT role, content, model, created_at FROM messages WHERE conversation_id = ? ORDER BY rowid;",
                (conversation_id,),
            ).fetchall()
        return [dict(row) for row in rows]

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

    def delete_conversation(self, conversation_id: str) -> dict[str, list[dict[str, Any]]]:
        """Delete a conversation and its messages; the removed rows are returned for ``restore_conversation``."""
        with closing(self._connect()) as conn, conn:
            removed = {
                table: [dict(row) for row in conn.execute(
                    f"SELECT rowid AS rowid, * FROM {table} WHERE {column} = ? ORDER BY rowid;", (conversation_id,)
                )]
                for table, column in (("conversations", "id"), ("messages", "conversation_id"))
            }  # fmt: skip
            conn.execute("DELETE FROM conversations WHERE id = ?;", (conversation_id,))
        return removed

    def restore_conversation(self, removed: dict[str, list[dict[str, Any]]]) -> None:
        """Put back what ``delete_conversation`` returned. A row number taken in the meantime is not reused."""
        with closing(self._connect()) as conn, conn:
            for table in ("conversations", "messages"):
                for row in removed[table]:
                    values = dict(row)
                    if conn.execute(f"SELECT 1 FROM {table} WHERE rowid = ?;", (row["rowid"],)).fetchone():
                        del values["rowid"]
                    conn.execute(
                        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))});",
                        tuple(values.values()),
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
            "recovery_pending": bool(row["recovery_pending"]),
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

    def prepare_startup_session_recovery(self, reason: str) -> int:
        """Convert interrupted prior-session tasks with steps into resumable paused state.

        Ensures strictly at most ONE newest unfinished task has ``recovery_pending = 1``
        (README.md §8.5). Tasks interrupted before planning steps (0 steps) are marked failed.
        """
        now = _utc_now_iso()
        placeholders = ",".join("?" for _ in _INTERRUPTED_TASK_STATUSES)
        recovered_count = 0
        with closing(self._connect()) as conn, conn:
            interrupted_rows = conn.execute(
                f"SELECT id FROM tasks WHERE status IN ({placeholders}) ORDER BY rowid ASC;",
                _INTERRUPTED_TASK_STATUSES,
            ).fetchall()

            for row in interrupted_rows:
                task_id = row["id"]
                steps = conn.execute(
                    "SELECT id, step_index, status FROM task_steps WHERE task_id = ? ORDER BY step_index ASC;",
                    (task_id,),
                ).fetchall()
                conn.execute(
                    """
                    UPDATE approval_requests
                    SET status = 'cancelled', decided_at = ?, decision_reason = ?
                    WHERE task_id = ? AND status IN ('pending', 'approved');
                    """,
                    (now, reason, task_id),
                )
                has_resumable = any(
                    s["status"] in ("pending", "ready", "running", "waiting_for_approval")
                    for s in steps
                )
                if not steps or not has_resumable:
                    conn.execute(
                        """
                        UPDATE tasks
                        SET status = 'failed', completed_at = ?, error = ?, recovery_pending = 0
                        WHERE id = ?;
                        """,
                        (now, reason, task_id),
                    )
                    continue

                conn.execute(
                    """
                    UPDATE task_steps
                    SET status = 'ready', started_at = NULL
                    WHERE task_id = ? AND status IN ('running', 'waiting_for_approval');
                    """,
                    (task_id,),
                )
                next_row = conn.execute(
                    """
                    SELECT step_index FROM task_steps
                    WHERE task_id = ? AND status IN ('ready', 'pending')
                    ORDER BY step_index ASC LIMIT 1;
                    """,
                    (task_id,),
                ).fetchone()
                next_idx = int(next_row["step_index"]) if next_row else None
                conn.execute(
                    """
                    UPDATE tasks
                    SET status = 'paused', paused_at = ?, current_step_index = ?, recovery_pending = 0
                    WHERE id = ?;
                    """,
                    (now, next_idx, task_id),
                )
                recovered_count += 1

            # Mark ONLY the single newest paused task as recovery_pending = 1.
            paused_rows = conn.execute(
                "SELECT id FROM tasks WHERE status = 'paused' ORDER BY rowid DESC;"
            ).fetchall()
            if paused_rows:
                newest_id = paused_rows[0]["id"]
                conn.execute(
                    "UPDATE tasks SET recovery_pending = 1 WHERE id = ?;",
                    (newest_id,),
                )
                for older in paused_rows[1:]:
                    older_id = older["id"]
                    conn.execute(
                        """
                        UPDATE task_steps
                        SET status = 'cancelled', completed_at = ?
                        WHERE task_id = ? AND status IN ('pending', 'ready', 'running', 'waiting_for_approval');
                        """,
                        (now, older_id),
                    )
                    conn.execute(
                        """
                        UPDATE tasks
                        SET status = 'cancelled', completed_at = ?, paused_at = NULL,
                            current_step_index = NULL, recovery_pending = 0,
                            error = 'Zastąpione nowszym zadaniem sesji.'
                        WHERE id = ?;
                        """,
                        (now, older_id),
                    )
        return recovered_count

    def get_recoverable_task(self) -> dict[str, Any] | None:
        """Return strictly at most ONE newest paused task awaiting startup session recovery."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = 'paused' AND recovery_pending = 1
                ORDER BY rowid DESC
                LIMIT 1;
                """
            ).fetchone()
            if row is None:
                return None
            return self._hydrate_task(conn, row)

    def clear_task_recovery_pending(self, task_id: str) -> None:
        """Clear the startup recovery prompt flag for a task."""
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "UPDATE tasks SET recovery_pending = 0 WHERE id = ?;",
                (task_id,),
            )

    def search_tasks(self, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Search historical tasks by title, command, type, result, error, or date."""
        cleaned = query.strip()
        safe_limit = max(1, min(limit, 50))
        with closing(self._connect()) as conn:
            if not cleaned:
                rows = conn.execute(
                    "SELECT * FROM tasks ORDER BY rowid DESC LIMIT ?;",
                    (safe_limit,),
                ).fetchall()
            else:
                pattern = f"%{cleaned}%"
                rows = conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE title LIKE ? COLLATE NOCASE
                       OR command LIKE ? COLLATE NOCASE
                       OR task_type LIKE ? COLLATE NOCASE
                       OR COALESCE(result_json, '') LIKE ? COLLATE NOCASE
                       OR COALESCE(error, '') LIKE ? COLLATE NOCASE
                       OR created_at LIKE ? COLLATE NOCASE
                    ORDER BY rowid DESC
                    LIMIT ?;
                    """,
                    (pattern, pattern, pattern, pattern, pattern, pattern, safe_limit),
                ).fetchall()
            return [self._hydrate_task(conn, r) for r in rows]

    def _format_memory_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "category": row["category"],
            "key": row["key"],
            "title": row["title"],
            "content": row["content"],
            "metadata": _parse_json_field(row["metadata_json"]) or {},
            "source": row["source"],
            "confirmed": bool(row["confirmed"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "verified_at": row["verified_at"],
        }

    def upsert_memory_entry(
        self,
        *,
        entry_id: str,
        category: str,
        key: str,
        title: str,
        content: str,
        source: str,
        confirmed: bool = True,
        metadata: dict[str, Any] | None = None,
        verified_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a memory entry identified by (category, key)."""
        now = _utc_now_iso()
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO memory_entries (
                    id, category, key, title, content, metadata_json,
                    source, confirmed, created_at, updated_at, verified_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(category, key) DO UPDATE SET
                    title = excluded.title,
                    content = excluded.content,
                    metadata_json = excluded.metadata_json,
                    source = excluded.source,
                    confirmed = excluded.confirmed,
                    updated_at = excluded.updated_at,
                    verified_at = COALESCE(excluded.verified_at, memory_entries.verified_at);
                """,
                (
                    entry_id,
                    category,
                    key,
                    title,
                    content,
                    meta_json,
                    source,
                    1 if confirmed else 0,
                    now,
                    now,
                    verified_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM memory_entries WHERE category = ? AND key = ?;",
                (category, key),
            ).fetchone()
        assert row is not None
        return self._format_memory_row(row)

    def get_memory_entry(self, entry_id: str) -> dict[str, Any] | None:
        """Fetch a single memory entry by ID."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM memory_entries WHERE id = ?;", (entry_id,)
            ).fetchone()
        return self._format_memory_row(row) if row else None

    def update_memory_entry(
        self,
        entry_id: str,
        *,
        title: str | object = _UNSET,
        content: str | object = _UNSET,
        confirmed: bool | object = _UNSET,
        verified_at: str | None | object = _UNSET,
        metadata: dict[str, Any] | object = _UNSET,
    ) -> dict[str, Any] | None:
        """Update editable fields of an existing memory entry."""
        assignments: list[str] = ["updated_at = ?"]
        values: list[Any] = [_utc_now_iso()]
        if title is not _UNSET:
            assignments.append("title = ?")
            values.append(title)
        if content is not _UNSET:
            assignments.append("content = ?")
            values.append(content)
        if confirmed is not _UNSET:
            assignments.append("confirmed = ?")
            values.append(1 if confirmed else 0)
        if verified_at is not _UNSET:
            assignments.append("verified_at = ?")
            values.append(verified_at)
        if metadata is not _UNSET:
            assignments.append("metadata_json = ?")
            values.append(json.dumps(metadata, ensure_ascii=False))
        values.append(entry_id)
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                f"UPDATE memory_entries SET {', '.join(assignments)} WHERE id = ?;",
                values,
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM memory_entries WHERE id = ?;", (entry_id,)
            ).fetchone()
        return self._format_memory_row(row) if row else None

    def list_memory_entries(
        self,
        *,
        category: str | None = None,
        query: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List persisted memory entries filtered by category and/or search query."""
        safe_limit = max(1, min(limit, 200))
        clauses: list[str] = []
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category)
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            clauses.append(
                "(title LIKE ? COLLATE NOCASE OR content LIKE ? COLLATE NOCASE "
                "OR key LIKE ? COLLATE NOCASE OR COALESCE(metadata_json, '') LIKE ? COLLATE NOCASE)"
            )
            params.extend([pattern, pattern, pattern, pattern])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(safe_limit)
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"SELECT * FROM memory_entries {where_sql} ORDER BY updated_at DESC, rowid DESC LIMIT ?;",
                params,
            ).fetchall()
        return [self._format_memory_row(r) for r in rows]

    def delete_memory_entry(self, entry_id: str) -> bool:
        """Delete a single memory entry by ID."""
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute("DELETE FROM memory_entries WHERE id = ?;", (entry_id,))
            return cursor.rowcount > 0

    def delete_memory_category(self, category: str) -> int:
        """Delete all memory entries belonging to a specific category."""
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "DELETE FROM memory_entries WHERE category = ?;", (category,)
            )
            return int(cursor.rowcount)

    def count_memory_by_category(self) -> dict[str, int]:
        """Return entry counts per memory category."""
        counts = {"user": 0, "project": 0, "system": 0}
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT category, COUNT(*) AS cnt FROM memory_entries GROUP BY category;"
            ).fetchall()
        for r in rows:
            cat = str(r["category"])
            if cat in counts:
                counts[cat] = int(r["cnt"])
        return counts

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
            event_id = int(cursor.lastrowid or 0)
        if decision == "blocked_r4" and self.on_r4_block is not None:
            self.on_r4_block(reason)
        return event_id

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

    @staticmethod
    def _serialize_playbook_row(row: sqlite3.Row) -> dict[str, Any]:
        try:
            raw_steps = json.loads(row["steps_json"])
            steps = [str(s) for s in raw_steps] if isinstance(raw_steps, list) else []
        except json.JSONDecodeError:
            steps = []
        return {
            "id": str(row["id"]),
            "trigger_pattern": str(row["trigger_pattern"]),
            "steps": steps,
            "avoid_errors": str(row["avoid_errors"] or ""),
            "success_count": int(row["success_count"] or 1),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def insert_playbook(
        self,
        *,
        playbook_id: str,
        trigger_pattern: str,
        steps: list[str],
        avoid_errors: str = "",
        success_count: int = 1,
    ) -> dict[str, Any]:
        """Insert a new procedural memory playbook."""
        now = _utc_now_iso()
        steps_json = json.dumps(steps, ensure_ascii=False)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO playbooks (
                    id, trigger_pattern, steps_json, avoid_errors,
                    success_count, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    playbook_id,
                    trigger_pattern,
                    steps_json,
                    avoid_errors,
                    max(1, int(success_count)),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT id, trigger_pattern, steps_json, avoid_errors,
                       success_count, created_at, updated_at
                FROM playbooks
                WHERE id = ?;
                """,
                (playbook_id,),
            ).fetchone()
        assert row is not None
        return self._serialize_playbook_row(row)

    def get_playbook(self, playbook_id: str) -> dict[str, Any] | None:
        """Fetch a single playbook by ID."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT id, trigger_pattern, steps_json, avoid_errors,
                       success_count, created_at, updated_at
                FROM playbooks
                WHERE id = ?;
                """,
                (playbook_id,),
            ).fetchone()
        return self._serialize_playbook_row(row) if row else None

    def find_playbook_by_trigger(self, trigger_pattern: str) -> dict[str, Any] | None:
        """Find a playbook matching ``trigger_pattern`` (case-insensitive exact match)."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT id, trigger_pattern, steps_json, avoid_errors,
                       success_count, created_at, updated_at
                FROM playbooks
                WHERE LOWER(TRIM(trigger_pattern)) = LOWER(TRIM(?))
                ORDER BY updated_at DESC
                LIMIT 1;
                """,
                (trigger_pattern,),
            ).fetchone()
        return self._serialize_playbook_row(row) if row else None

    def list_playbooks(self, limit: int = 100) -> list[dict[str, Any]]:
        """List stored playbooks ordered by success_count DESC, updated_at DESC."""
        safe_limit = max(1, min(limit, 250))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT id, trigger_pattern, steps_json, avoid_errors,
                       success_count, created_at, updated_at
                FROM playbooks
                ORDER BY success_count DESC, updated_at DESC, rowid DESC
                LIMIT ?;
                """,
                (safe_limit,),
            ).fetchall()
        return [self._serialize_playbook_row(row) for row in rows]

    def update_playbook(
        self,
        playbook_id: str,
        *,
        trigger_pattern: str | None = None,
        steps: list[str] | None = None,
        avoid_errors: str | None = None,
        increment_success: bool = False,
    ) -> dict[str, Any] | None:
        """Update fields of an existing playbook and optionally increment success_count."""
        existing = self.get_playbook(playbook_id)
        if existing is None:
            return None
        next_trigger = existing["trigger_pattern"] if trigger_pattern is None else trigger_pattern
        next_steps = existing["steps"] if steps is None else steps
        next_avoid = existing["avoid_errors"] if avoid_errors is None else avoid_errors
        next_count = existing["success_count"] + (1 if increment_success else 0)
        now = _utc_now_iso()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                UPDATE playbooks
                SET trigger_pattern = ?,
                    steps_json = ?,
                    avoid_errors = ?,
                    success_count = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    next_trigger,
                    json.dumps(next_steps, ensure_ascii=False),
                    next_avoid,
                    next_count,
                    now,
                    playbook_id,
                ),
            )
            row = conn.execute(
                """
                SELECT id, trigger_pattern, steps_json, avoid_errors,
                       success_count, created_at, updated_at
                FROM playbooks
                WHERE id = ?;
                """,
                (playbook_id,),
            ).fetchone()
        return self._serialize_playbook_row(row) if row else None

    def increment_playbook_success(self, playbook_id: str) -> dict[str, Any] | None:
        """Increment success_count and updated_at for an existing playbook."""
        return self.update_playbook(playbook_id, increment_success=True)

    def delete_playbook(self, playbook_id: str) -> bool:
        """Delete a playbook by ID; return True if a row was removed."""
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute("DELETE FROM playbooks WHERE id = ?;", (playbook_id,))
            return cursor.rowcount > 0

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
                "memory_count": 0,
                "playbook_count": 0,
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
            mem_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_entries';"
            ).fetchone()
            memory_count = (
                conn.execute("SELECT COUNT(*) FROM memory_entries;").fetchone()[0]
                if mem_table
                else 0
            )
            pb_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='playbooks';"
            ).fetchone()
            playbook_count = (
                conn.execute("SELECT COUNT(*) FROM playbooks;").fetchone()[0]
                if pb_table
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
            "memory_count": int(memory_count),
            "playbook_count": int(playbook_count),
        }
