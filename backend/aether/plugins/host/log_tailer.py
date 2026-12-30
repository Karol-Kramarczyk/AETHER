"""The end of a chosen log file with levels, filters and secrets hidden before anything is searched or shown."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aether.config.logging_setup import REDACTED, redact_text
from aether.config.secret_scan import looks_like_secret
from aether.tools.models import ToolExecutionError
from aether.tools.user_paths import file_problem, resolve_local

SUFFIXES = frozenset({".log", ".txt"})
MAX_PATTERN = 200
MAX_LINES = 500
REGEX_SECONDS = 2.0
_TAIL_BYTES = 1024 * 1024
_LINE_CHARS = 1000
_LEVELS = (
    ("ERROR", re.compile(r"\b(?:ERROR|FATAL|CRITICAL|EMERG|ALERT|SEVERE|ERR)\b|\[E\]|\bException\b|\bTraceback\b", re.IGNORECASE)),
    ("WARN", re.compile(r"\b(?:WARN|WARNING)\b|\[W\]", re.IGNORECASE)),
    ("INFO", re.compile(r"\b(?:INFO|NOTICE)\b|\[I\]", re.IGNORECASE)),
    ("DEBUG", re.compile(r"\b(?:DEBUG|TRACE|VERBOSE)\b|\[D\]", re.IGNORECASE)),
)
_REPLACED = re.compile(r"\S*\s*[:=]?\s*" + re.escape(REDACTED))
_TIMESTAMP = re.compile(r"(\d{4})[-/.](\d\d)[-/.](\d\d)[T ](\d\d):(\d\d):(\d\d)")
# A pattern with catastrophic backtracking blocks only this separate process, which is ended after the time limit.
_SEARCH = """
import json, re, sys
request = json.load(sys.stdin)
pattern = re.compile(request["pattern"], re.IGNORECASE)
print(json.dumps([number for number, line in enumerate(request["lines"]) if pattern.search(line)]))
"""


def regex_lines(pattern: str, lines: list[str], *, seconds: float = REGEX_SECONDS) -> set[int]:
    """Numbers of matching lines."""
    if len(pattern) > MAX_PATTERN:
        raise ToolExecutionError(f"Wzorzec może mieć najwyżej {MAX_PATTERN} znaków.")
    try:
        re.compile(pattern)
    except (re.error, OverflowError, RecursionError) as exc:
        raise ToolExecutionError(f"Nieprawidłowe wyrażenie regularne: {exc}.") from exc
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-c", _SEARCH],
            input=json.dumps({"pattern": pattern, "lines": lines}), capture_output=True, text=True, encoding="utf-8",
            timeout=seconds, shell=False, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
    except subprocess.TimeoutExpired as exc:
        raise ToolExecutionError("To wyrażenie działa zbyt długo na tym pliku. Uprość wzorzec.") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ToolExecutionError("Nie udało się przeszukać pliku.") from exc
    return set(json.loads(done.stdout))


def _level(line: str) -> str | None:
    return next((name for name, pattern in _LEVELS if pattern.search(line)), None)


def _when(line: str) -> datetime | None:
    match = _TIMESTAMP.search(line[:80])
    try:
        return datetime(*map(int, match.groups())) if match else None
    except ValueError:
        return None


def _clean(line: str) -> str:
    line = redact_text(line[:_LINE_CHARS])
    # What was already replaced ("token=[REDACTED]") is safe; anything else suspicious hides the whole line.
    rest = _REPLACED.sub(" ", line)
    return "[ukryto: możliwy sekret]" if looks_like_secret(rest) else line


class LogTailer:
    def __init__(self, protected: tuple[Path, ...], now: Callable[[], datetime] = datetime.now) -> None:
        self._protected = protected
        self._now = now

    def problem(self, raw: str) -> str | None:
        return file_problem(raw, SUFFIXES, self._protected)

    def tail(
        self, configured: list[str], file: str, text: str, regex: bool, level: str, lines: int, minutes: int
    ) -> dict[str, Any]:
        if not file:
            summary = f"Pliki w ustawieniach: {len(configured)}." if configured else "Najpierw dodaj plik w ustawieniach wtyczki."
            return {"files": configured, "lines": [], "summary": summary}
        if file not in configured:
            raise ToolExecutionError("Najpierw dodaj ten plik w ustawieniach wtyczki.")
        if problem := self.problem(file):
            raise ToolExecutionError(f"Nie otworzono pliku: {problem}.")
        path = resolve_local(file)
        assert path is not None
        try:
            with path.open("rb") as stream:
                size = stream.seek(0, 2)
                stream.seek(max(0, size - _TAIL_BYTES))
                raw = stream.read(_TAIL_BYTES)
        except OSError as exc:
            raise ToolExecutionError("Nie udało się odczytać pliku.") from exc
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            content = raw.decode("utf-16", errors="replace")
        else:
            content = raw.decode("utf-8", errors="replace")
        read = content.splitlines()[1 if size > _TAIL_BYTES else 0 :][-5000:]
        rows, current = [], None
        for line in read:
            # Lines of a traceback belong to the error above them.
            current = _level(line) or (current if line[:1] in {" ", "\t"} else None)
            rows.append((current, _clean(line), _when(line)))
        since = self._now() - timedelta(minutes=minutes)
        stamped = [when for _level_name, _text, when in rows if when is not None]
        recent = Counter(name for name, _text, when in rows if when is not None and when >= since and name)
        chosen = [row for row in rows if not level or row[0] == level]
        if text and regex:
            hits = regex_lines(text, [row[1] for row in chosen])
            chosen = [row for number, row in enumerate(chosen) if number in hits]
        elif text:
            chosen = [row for row in chosen if text.lower() in row[1].lower()]
        errors = recent["ERROR"] if stamped else sum(row[0] == "ERROR" for row in rows)
        where = f"w ostatnich {minutes} min" if stamped else "w odczytanej części (plik nie ma dat)"
        return {
            "files": configured, "lines": [{"level": name, "text": line} for name, line, _when_ in chosen[-lines:]],
            "matched": len(chosen), "read": len(rows), "size": size, "errors_in_window": errors,
            "warnings_in_window": recent["WARN"] if stamped else sum(row[0] == "WARN" for row in rows),
            "window_from_dates": bool(stamped),
            "summary": f"{path.name}: błędy {where}: {errors}, pasujących wierszy: {len(chosen)}.",
        }  # fmt: skip
