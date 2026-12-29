"""Markdown documents kept in the local database and exported to files on request."""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

MAX_DOCUMENTS = 500
MAX_CONTENT = 40000


class MarkdownService:
    def __init__(self, store: SQLiteStore, export_dir: Path) -> None:
        self._store = store
        self._export_dir = export_dir

    def list(self, trash: bool = False) -> dict[str, Any]:
        with self._store.transaction() as conn:
            rows = conn.execute(
                f"SELECT id, title, LENGTH(content) AS size, updated_at FROM markdown_docs "
                f"WHERE deleted_at IS {'NOT ' if trash else ''}NULL ORDER BY updated_at DESC;"
            ).fetchall()
        return {"documents": [dict(row) for row in rows], "summary": f"Dokumenty Markdown: {len(rows)}."}

    def open(self, doc_id: int) -> dict[str, Any]:
        with self._store.transaction() as conn:
            row = conn.execute("SELECT * FROM markdown_docs WHERE id = ? AND deleted_at IS NULL;", (doc_id,)).fetchone()
        if row is None:
            raise ToolExecutionError("Nie ma takiego dokumentu.")
        return {"id": row["id"], "title": row["title"], "content": row["content"], "summary": f"Otwarto: {row['title']}."}

    def save(self, title: str, content: str, doc_id: int | None = None) -> dict[str, Any]:
        title = " ".join(title.split())[:120] or "Bez tytułu"
        if len(content) > MAX_CONTENT:
            raise ToolExecutionError(f"Dokument może mieć najwyżej {MAX_CONTENT} znaków.")
        if looks_like_secret(content) or looks_like_secret(title):
            raise ToolExecutionError("Dokument wygląda na zawierający hasło, klucz lub token, więc go nie zapisano.")
        now = time.time()
        with self._store.transaction() as conn:
            if doc_id is None:
                count = conn.execute("SELECT COUNT(*) FROM markdown_docs WHERE deleted_at IS NULL;").fetchone()[0]
                if count >= MAX_DOCUMENTS:
                    raise ToolExecutionError(f"Osiągnięto limit {MAX_DOCUMENTS} dokumentów.")
                doc_id = conn.execute(
                    "INSERT INTO markdown_docs (title, content, updated_at) VALUES (?, ?, ?);", (title, content, now)
                ).lastrowid
            elif not conn.execute(
                "UPDATE markdown_docs SET title = ?, content = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL;",
                (title, content, now, doc_id),
            ).rowcount:
                raise ToolExecutionError("Nie ma takiego dokumentu.")
        return {"id": doc_id, "title": title, "summary": f"Zapisano: {title}."}

    def trash(self, doc_id: int, restore: bool) -> dict[str, Any]:
        with self._store.transaction() as conn:
            changed = conn.execute(
                "UPDATE markdown_docs SET deleted_at = ? WHERE id = ?;", (None if restore else time.time(), doc_id)
            ).rowcount
        if not changed:
            raise ToolExecutionError("Nie ma takiego dokumentu.")
        return {"id": doc_id, "summary": "Przywrócono dokument." if restore else "Przeniesiono dokument do kosza."}

    def export(self, doc_id: int) -> dict[str, Any]:
        document = self.open(doc_id)
        name = re.sub(r"[^\w -]", "", document["title"]).strip()[:60] or "dokument"
        path = self._export_dir / f"{name}-{datetime.now():%Y-%m-%d-%H%M%S}.md"
        try:
            self._export_dir.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as file:
                file.write(document["content"])
        except OSError as exc:
            raise ToolExecutionError("Nie udało się zapisać pliku.") from exc
        return {"path": str(path), "summary": f"Zapisano plik {path.name}."}
