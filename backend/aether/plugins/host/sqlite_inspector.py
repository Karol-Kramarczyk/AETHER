"""Read-only look into SQLite files chosen in the settings.

Three independent locks: the file is opened with ``mode=ro``, an authorizer allows nothing but reading, and the text
must be one SELECT. Time, rows and value sizes are limited.
"""

from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.tools.models import ToolExecutionError
from aether.tools.user_paths import file_problem, resolve_local

SUFFIXES = frozenset({".db", ".db3", ".sqlite", ".sqlite3"})
MAX_ROWS = 200
MAX_TABLES = 200
TIMEOUT_SECONDS = 5.0
_CELL = 300
_ALLOWED = frozenset({sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE})
_FORBIDDEN_FUNCTIONS = frozenset({"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"})
_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)


def _authorize(action: int, _first: str | None, second: str | None, _db: str | None, _source: str | None) -> int:
    if action not in _ALLOWED:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (second or "").lower() in _FORBIDDEN_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, float):
        return value
    if isinstance(value, int):
        return value if abs(value) < 2**53 else str(value)  # JavaScript numbers lose digits above that
    if isinstance(value, bytes):
        return f"[dane binarne, {len(value)} B]"
    text = str(value)
    if looks_like_secret(text):
        return "[ukryto: możliwy sekret]"
    return text if len(text) <= _CELL else f"{text[:_CELL]}…"


class SqliteInspector:
    def __init__(self, protected: tuple[Path, ...]) -> None:
        self._protected = protected

    def problem(self, raw: str) -> str | None:
        return file_problem(raw, SUFFIXES, self._protected)

    def _open(self, configured: list[str], database: str) -> sqlite3.Connection:
        if database not in configured:
            raise ToolExecutionError("Najpierw dodaj tę bazę w ustawieniach wtyczki.")
        if problem := self.problem(database):  # it could have been replaced by a link since then
            raise ToolExecutionError(f"Nie otworzono bazy: {problem}.")
        path = resolve_local(database)
        assert path is not None
        try:
            conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=1.0)
        except sqlite3.Error as exc:
            raise ToolExecutionError("Nie udało się otworzyć bazy tylko do odczytu.") from exc
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * 1024 * 1024)
        conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        deadline = time.monotonic() + TIMEOUT_SECONDS
        conn.set_progress_handler(lambda: time.monotonic() > deadline, 5000)
        return conn

    def tables(self, configured: list[str], database: str) -> dict[str, Any]:
        if not database:
            count = len(configured)
            text = f"Bazy w ustawieniach: {count}." if count else "Najpierw dodaj plik bazy w ustawieniach wtyczki."
            return {"databases": configured, "tables": [], "summary": text}
        with closing(self._open(configured, database)) as conn:
            try:
                rows = conn.execute(
                    "SELECT name, type, sql FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
                    "ORDER BY type, name LIMIT ?;",
                    (MAX_TABLES,),
                ).fetchall()
                found = [
                    {
                        "name": name, "kind": "widok" if kind == "view" else "tabela", "sql": (sql or "")[:4000],
                        "columns": [
                            {"name": column, "type": declared, "key": bool(key)}
                            for column, declared, key in conn.execute("SELECT name, type, pk FROM pragma_table_info(?);", (name,))
                        ],
                    }
                    for name, kind, sql in rows
                ]  # fmt: skip
            except sqlite3.Error as exc:
                raise ToolExecutionError(f"Tego pliku nie da się odczytać jako bazy SQLite ({exc}).") from exc
        return {"databases": configured, "tables": found, "summary": f"{Path(database).name}: {len(found)} tabel i widoków."}

    def query(self, configured: list[str], database: str, sql: str) -> dict[str, Any]:
        words = _COMMENTS.sub(" ", sql).split(None, 1)
        if not words or words[0].upper() not in {"SELECT", "WITH", "VALUES"}:
            raise ToolExecutionError("Dozwolone jest tylko jedno zapytanie SELECT.")
        with closing(self._open(configured, database)) as conn:
            conn.set_authorizer(_authorize)
            started = time.perf_counter()
            try:
                cursor = conn.execute(sql)
                rows = cursor.fetchmany(MAX_ROWS + 1)
            except sqlite3.OperationalError as exc:
                if "interrupted" in str(exc):
                    raise ToolExecutionError(f"Zapytanie przerwano po {TIMEOUT_SECONDS:.0f} s.") from exc
                raise ToolExecutionError(f"SQLite: {exc}") from exc
            except sqlite3.Error as exc:
                if "not authorized" in str(exc) or "prohibited" in str(exc):
                    raise ToolExecutionError("Zablokowano: wtyczka tylko odczytuje dane.") from exc
                raise ToolExecutionError(f"SQLite: {exc}") from exc
            columns = [item[0] for item in cursor.description or ()]
        return {
            "columns": columns, "rows": [[_cell(value) for value in row] for row in rows[:MAX_ROWS]],
            "truncated": len(rows) > MAX_ROWS, "ms": round((time.perf_counter() - started) * 1000, 1),
            "summary": f"Wierszy: {min(len(rows), MAX_ROWS)}{' (pierwsze)' if len(rows) > MAX_ROWS else ''}.",
        }  # fmt: skip
