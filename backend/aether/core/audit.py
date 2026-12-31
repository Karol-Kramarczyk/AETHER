"""Audit Center: what the tools did, what was blocked and what can still be undone."""

from __future__ import annotations

from typing import Any, Literal

from aether.config.logging_setup import REDACTED, redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionContext

MAX_EVENTS = 200
Risk = Literal["R0", "R1", "R2", "R3", "R4"]
UndoId = Literal["files", "layout"]
# Undoing is an ordinary tool run: the Permission Manager checks it again.
UNDO_TOOLS: dict[str, tuple[str, dict[str, Any]]] = {
    "files": ("files.batch_ops", {"action": "organize_undo", "path": "Pobrane"}),
    "layout": ("windows.workspaces", {"action": "undo_layout"}),
}
# Texts where a masked secret leaves a mark.
_MASKED_IN = (("messages", "content"), ("tasks", "command"), ("task_steps", "result_json"), ("vault_notes", "content"),
              ("security_events", "reason"), ("events", "message"))  # fmt: skip


def events(store: SQLiteStore, risk: Risk | None = None, limit: int = 100) -> list[dict[str, Any]]:
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT id, tool_name, risk_level, decision, reason, created_at FROM security_events "
            "WHERE ? IS NULL OR risk_level = ? ORDER BY id DESC LIMIT ?;",
            (risk, risk, min(limit, MAX_EVENTS)),
        ).fetchall()
    return [{**dict(row), "reason": redact_text(row["reason"])} for row in rows]


def counts(store: SQLiteStore) -> dict[str, Any]:
    """How many times each level appeared, how many R4 attempts were stopped and how many secrets were masked."""
    masked = 0
    with store.transaction() as conn:
        levels = {
            row["risk_level"]: row["number"]
            for row in conn.execute(
                "SELECT risk_level, COUNT(*) AS number FROM security_events WHERE risk_level IS NOT NULL GROUP BY risk_level;"
            )
        }
        blocked = conn.execute("SELECT COUNT(*) FROM security_events WHERE decision = 'blocked_r4';").fetchone()[0]
        for table, column in _MASKED_IN:
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table});")}
            if column in columns:
                masked += conn.execute(
                    f"SELECT COALESCE(SUM((LENGTH({column}) - LENGTH(REPLACE({column}, ?, ''))) / LENGTH(?)), 0) FROM {table};",
                    (REDACTED, REDACTED),
                ).fetchone()[0]
    return {
        "levels": {level: levels.get(level, 0) for level in ("R0", "R1", "R2", "R3", "R4")}, "blocked_r4": blocked,
        "masked_secrets": masked,
    }  # fmt: skip


def undoable(ctx: ToolExecutionContext) -> list[dict[str, str]]:
    """Persisted in SQLite (survives restarts) with fallback to in-memory undo state."""
    found = []
    if ctx.pc is not None:
        persisted = ctx.pc.latest_files_undo() if hasattr(ctx.pc, "latest_files_undo") else None
        if persisted is not None:
            target = redact_text(str(persisted["target"]).replace("\\", "/").rsplit("/", 1)[-1])
            found.append({"id": "files", "risk": "R2", "target": target})
        elif held := ctx.pc.held("undo", ""):
            found.append({"id": "files", "risk": "R2", "target": redact_text(str(held[0]).replace("\\", "/").rsplit("/", 1)[-1])})
    if ctx.workspaces is not None and (count := ctx.workspaces.can_undo()):
        found.append({"id": "layout", "risk": "R1", "target": str(count)})
    return found
