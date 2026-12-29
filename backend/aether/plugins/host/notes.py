"""Quick notes with tags, pinning, full-text search and a trash that can be undone."""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.core.tasks.computer_commands import fold
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

MAX_NOTES = 2000
TRASH_SECONDS = 30 * 86400
# Stands in for a dictated or typed secret, which must not be kept in the task history either.
REFUSED_CONTENT = "[treść wyglądała na sekret]"


def _tags(raw: str) -> str:
    names = dict.fromkeys(re.sub(r"[^\w-]", "", part).lower() for part in re.split(r"[\s,]+", raw))
    return " ".join(name[:30] for name in names if name)[:200]


def _view(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "content": row["content"], "tags": row["tags"].split(), "pinned": bool(row["pinned"]),
        "updated": datetime.fromtimestamp(row["updated_at"]).isoformat(timespec="minutes"),
        "in_trash": row["deleted_at"] is not None,
    }  # fmt: skip


class NotesService:
    def __init__(self, store: SQLiteStore, export_dir: Path) -> None:
        self._store = store
        self._export_dir = export_dir

    def save(self, content: str, tags: str = "", note_id: int | None = None) -> dict[str, Any]:
        content = content.strip()
        if not content:
            raise ToolExecutionError("Notatka jest pusta.")
        if content == REFUSED_CONTENT or looks_like_secret(content) or looks_like_secret(tags):
            raise ToolExecutionError("Notatka wygląda na zawierającą hasło, klucz lub token, więc jej nie zapisano.")
        now = time.time()
        with self._store.transaction() as conn:
            if note_id is None:
                if conn.execute("SELECT COUNT(*) FROM plugin_notes WHERE deleted_at IS NULL;").fetchone()[0] >= MAX_NOTES:
                    raise ToolExecutionError(f"Osiągnięto limit {MAX_NOTES} notatek.")
                note_id = conn.execute(
                    "INSERT INTO plugin_notes (content, tags, created_at, updated_at) VALUES (?, ?, ?, ?);",
                    (content, _tags(tags), now, now),
                ).lastrowid
            elif not conn.execute(
                "UPDATE plugin_notes SET content = ?, tags = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL;",
                (content, _tags(tags), now, note_id),
            ).rowcount:
                raise ToolExecutionError("Nie ma takiej notatki.")
            conn.execute("DELETE FROM plugin_notes_fts WHERE rowid = ?;", (note_id,))
            conn.execute(
                "INSERT INTO plugin_notes_fts (rowid, words) VALUES (?, ?);", (note_id, fold(f"{content} {_tags(tags)}"))
            )
            expired = [
                row["id"]
                for row in conn.execute("SELECT id FROM plugin_notes WHERE deleted_at < ?;", (now - TRASH_SECONDS,))
            ]
            for old in expired:
                conn.execute("DELETE FROM plugin_notes_fts WHERE rowid = ?;", (old,))
                conn.execute("DELETE FROM plugin_notes WHERE id = ?;", (old,))
            row = conn.execute("SELECT * FROM plugin_notes WHERE id = ?;", (note_id,)).fetchone()
        return {"note": _view(row), "summary": "Zapisano notatkę."}

    def search(self, query: str = "", tag: str = "", trash: bool = False, limit: int = 50) -> dict[str, Any]:
        where, values = ["deleted_at IS NOT NULL" if trash else "deleted_at IS NULL"], []
        words = fold(query).split()[:10]
        if query.strip() and not words:
            return {"notes": [], "summary": "Nie znaleziono notatek."}
        if words:
            where.append("id IN (SELECT rowid FROM plugin_notes_fts WHERE plugin_notes_fts MATCH ?)")
            values.append(" ".join(f'"{word}"*' for word in words))
        if tag.strip():
            where.append("(' ' || tags || ' ') LIKE ?")
            values.append(f"% {_tags(tag) or '?'} %")
        with self._store.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM plugin_notes WHERE {' AND '.join(where)} ORDER BY pinned DESC, updated_at DESC LIMIT ?;",
                (*values, limit),
            ).fetchall()
        notes = [_view(row) for row in rows]
        first = "; ".join(note["content"].splitlines()[0][:80] for note in notes[:3])
        return {"notes": notes, "summary": f"Notatki ({len(notes)}): {first}" if notes else "Nie znaleziono notatek."}

    def _change(self, note_id: int, assignment: str, value: Any) -> None:
        with self._store.transaction() as conn:
            if not conn.execute(f"UPDATE plugin_notes SET {assignment} WHERE id = ?;", (value, note_id)).rowcount:
                raise ToolExecutionError("Nie ma takiej notatki.")

    def pin(self, note_id: int, pinned: bool) -> dict[str, Any]:
        self._change(note_id, "pinned = ?", int(pinned))
        return {"id": note_id, "pinned": pinned, "summary": "Przypięto notatkę." if pinned else "Odpięto notatkę."}

    def trash(self, note_id: int, restore: bool) -> dict[str, Any]:
        self._change(note_id, "deleted_at = ?", None if restore else time.time())
        text = "Przywrócono notatkę." if restore else "Przeniesiono notatkę do kosza (zniknie po 30 dniach)."
        return {"id": note_id, "in_trash": not restore, "summary": text}

    def export(self) -> dict[str, Any]:
        notes = self.search(limit=MAX_NOTES)["notes"]
        if not notes:
            raise ToolExecutionError("Nie ma notatek do zapisania.")
        lines = ["# Notatki AETHER", ""]
        for note in notes:
            tags = " ".join(f"#{tag}" for tag in note["tags"])
            lines += [f"## {note['updated'].replace('T', ' ')}{' · przypięta' if note['pinned'] else ''}", ""]
            lines += [note["content"], "", *([tags, ""] if tags else [])]
        self._export_dir.mkdir(parents=True, exist_ok=True)
        path = self._export_dir / f"notatki-{datetime.now():%Y-%m-%d-%H%M%S}.md"
        try:
            with path.open("x", encoding="utf-8") as file:
                file.write("\n".join(lines))
        except OSError as exc:
            raise ToolExecutionError("Nie udało się zapisać pliku z notatkami.") from exc
        return {"path": str(path), "count": len(notes), "summary": f"Zapisano {len(notes)} notatek w {path.name}."}
