"""Flashcards with a small SM-2 schedule."""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Literal

from aether.config.secret_scan import looks_like_secret
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

Grade = Literal["again", "hard", "good", "easy"]
MAX_CARDS = 20000
_MIN_EASE = 1.3
_MAX_DAYS = 3650
_HEADER = {"front", "przód", "przod", "pytanie", "question", "awers"}


def schedule(ease: float, interval: float, reps: int, grade: Grade) -> tuple[float, float, int]:
    """(ease, days until the next review, repetitions in a row) after one answer."""
    if grade == "again":
        return max(_MIN_EASE, ease - 0.2), 10 / 1440, 0  # ten minutes
    if grade == "hard":
        ease = max(_MIN_EASE, ease - 0.15)
        days = 1.0 if reps == 0 else max(1.0, interval * 1.2)
    elif grade == "good":
        days = 1.0 if reps == 0 else 3.0 if reps == 1 else interval * ease
    else:
        ease = min(3.5, ease + 0.15)
        days = 4.0 if reps == 0 else max(4.0, interval * ease * 1.3)
    return round(ease, 3), min(_MAX_DAYS, round(days, 3)), reps + 1


def parse_cards(text: str, kind: Literal["csv", "markdown"]) -> list[tuple[str, str]]:
    """CSV: two columns. Markdown: ``pytanie :: odpowiedź`` lines or a heading with the answer below it."""
    if kind == "csv":
        sample = next((line for line in text.splitlines() if line.strip()), "")
        delimiter = max(";\t,", key=sample.count)
        rows = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if len(row) >= 2]
        if rows and rows[0][0].strip().lower() in _HEADER:
            rows = rows[1:]
        pairs = [(row[0], row[1]) for row in rows]
    else:
        pairs, heading, body = [], None, []
        for line in [*text.splitlines(), "# "]:
            if match := re.match(r"^#{1,6}\s*(.*)$", line):
                if heading and "\n".join(body).strip():
                    pairs.append((heading, "\n".join(body)))
                heading, body = match[1], []
            elif "::" in line:
                front, back = line.split("::", 1)
                pairs.append((re.sub(r"^\s*[-*]\s+", "", front), back))
            else:
                body.append(line)
    return [(front.strip()[:2000], back.strip()[:2000]) for front, back in pairs if front.strip() and back.strip()]


def _deck(name: str) -> str:
    return " ".join(name.split())[:60] or "Ogólna"


class FlashcardService:
    def __init__(self, store: SQLiteStore, *, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._clock = clock

    def _today(self) -> date:
        return datetime.fromtimestamp(self._clock()).date()

    def overview(self) -> dict[str, Any]:
        now, today = self._clock(), self._today()
        with self._store.transaction() as conn:
            decks = [
                dict(row)
                for row in conn.execute(
                    "SELECT deck AS name, COUNT(*) AS cards, SUM(due_at <= ?) AS due, SUM(reps = 0) AS new, "
                    "SUM(interval_days >= 21) AS mature FROM flashcards GROUP BY deck ORDER BY deck;",
                    (now,),
                )
            ]
            days = {row["day"]: row for row in conn.execute("SELECT * FROM flashcard_days ORDER BY day DESC LIMIT 400;")}
        streak, day = 0, today if today.isoformat() in days else today - timedelta(days=1)
        while day.isoformat() in days:
            streak, day = streak + 1, day - timedelta(days=1)
        week = [today - timedelta(days=back) for back in range(6, -1, -1)]
        done = [days[when.isoformat()]["reviews"] if when.isoformat() in days else 0 for when in week]
        kept = sum(days[when.isoformat()]["remembered"] for when in week if when.isoformat() in days)
        due = sum(deck["due"] for deck in decks)
        return {
            "decks": decks, "due": due, "cards": sum(deck["cards"] for deck in decks), "streak_days": streak,
            "today": done[-1], "week": done, "remembered_percent": round(100 * kept / sum(done)) if sum(done) else None,
            "summary": f"Do powtórki: {due}. Dziś powtórzono: {done[-1]}." if decks else "Nie masz jeszcze fiszek.",
        }  # fmt: skip

    def study(self, deck: str = "") -> dict[str, Any]:
        """The next due card with the interval each answer would give."""
        now = self._clock()
        where, values = ("deck = ? AND ", (_deck(deck),)) if deck.strip() else ("", ())
        with self._store.transaction() as conn:
            row = conn.execute(
                f"SELECT * FROM flashcards WHERE {where}due_at <= ? ORDER BY due_at, id LIMIT 1;", (*values, now)
            ).fetchone()
            left = conn.execute(f"SELECT COUNT(*) FROM flashcards WHERE {where}due_at <= ?;", (*values, now)).fetchone()[0]
        if row is None:
            return {"card": None, "left": 0, "summary": "Na teraz to wszystko, brak fiszek do powtórki."}
        next_days = {grade: schedule(row["ease"], row["interval_days"], row["reps"], grade)[1] for grade in ("again", "hard", "good", "easy")}
        card = {key: row[key] for key in ("id", "deck", "front", "back")}
        return {"card": card | {"next_days": next_days}, "left": left, "summary": f"Pytanie: {row['front']}"}

    def review(self, card_id: int, grade: Grade) -> dict[str, Any]:
        now, today = self._clock(), self._today().isoformat()
        with self._store.transaction() as conn:
            row = conn.execute("SELECT * FROM flashcards WHERE id = ?;", (card_id,)).fetchone()
            if row is None:
                raise ToolExecutionError("Nie ma takiej fiszki.")
            ease, days, reps = schedule(row["ease"], row["interval_days"], row["reps"], grade)
            conn.execute(
                "UPDATE flashcards SET ease = ?, interval_days = ?, reps = ?, due_at = ? WHERE id = ?;",
                (ease, days, reps, now + days * 86400, card_id),
            )
            conn.execute(
                "INSERT INTO flashcard_days (day, reviews, remembered) VALUES (?, 1, ?) ON CONFLICT(day) DO UPDATE SET "
                "reviews = reviews + 1, remembered = remembered + excluded.remembered;",
                (today, int(grade != "again")),
            )
        when = "za 10 minut" if grade == "again" else f"za {round(days)} dni"
        return {"card_id": card_id, "interval_days": days, "summary": f"Następna powtórka {when}."}

    @staticmethod
    def _check(*texts: str) -> None:
        if any(looks_like_secret(text) for text in texts):
            raise ToolExecutionError("Fiszka wygląda na zawierającą hasło, klucz lub token, więc jej nie zapisano.")

    def save(self, deck: str, front: str, back: str, card_id: int | None = None) -> dict[str, Any]:
        front, back = front.strip(), back.strip()
        if not front or not back:
            raise ToolExecutionError("Podaj pytanie i odpowiedź.")
        self._check(front, back, deck)
        try:
            with self._store.transaction() as conn:
                if card_id is None:
                    if conn.execute("SELECT COUNT(*) FROM flashcards;").fetchone()[0] >= MAX_CARDS:
                        raise ToolExecutionError(f"Osiągnięto limit {MAX_CARDS} fiszek.")
                    card_id = conn.execute(
                        "INSERT INTO flashcards (deck, front, back) VALUES (?, ?, ?);", (_deck(deck), front, back)
                    ).lastrowid
                elif not conn.execute(
                    "UPDATE flashcards SET deck = ?, front = ?, back = ? WHERE id = ?;", (_deck(deck), front, back, card_id)
                ).rowcount:
                    raise ToolExecutionError("Nie ma takiej fiszki.")
        except sqlite3.IntegrityError as exc:
            raise ToolExecutionError("W tej talii jest już takie pytanie.") from exc
        return {"card_id": card_id, "summary": "Zapisano fiszkę."}

    def remove(self, card_id: int) -> dict[str, Any]:
        with self._store.transaction() as conn:
            row = conn.execute("SELECT * FROM flashcards WHERE id = ?;", (card_id,)).fetchone()
            if row is None:
                raise ToolExecutionError("Nie ma takiej fiszki.")
            conn.execute("DELETE FROM flashcards WHERE id = ?;", (card_id,))
        return {"removed": {key: row[key] for key in ("deck", "front", "back")}, "summary": "Usunięto fiszkę."}

    def search(self, query: str = "", deck: str = "", limit: int = 100) -> dict[str, Any]:
        pattern = "%" + re.sub(r"([%_\\])", r"\\\1", query.strip()) + "%"
        with self._store.transaction() as conn:
            rows = conn.execute(
                "SELECT id, deck, front, back FROM flashcards WHERE (front LIKE ? ESCAPE '\\' OR back LIKE ? ESCAPE '\\') "
                "AND (? = '' OR deck = ?) ORDER BY id DESC LIMIT ?;",
                (pattern, pattern, deck, deck, limit),
            ).fetchall()
        return {"cards": [dict(row) for row in rows], "summary": f"Znalezione fiszki: {len(rows)}."}

    def import_cards(self, deck: str, text: str, kind: Literal["csv", "markdown"]) -> dict[str, Any]:
        pairs = parse_cards(text, kind)
        if not pairs:
            raise ToolExecutionError("Nie znalazłem fiszek. CSV: pytanie;odpowiedź. Markdown: pytanie :: odpowiedź.")
        safe = [pair for pair in pairs if not looks_like_secret(f"{pair[0]}\n{pair[1]}")]
        added = self.restore([{"deck": _deck(deck), "front": front, "back": back} for front, back in safe])
        skipped = len(pairs) - added
        text = f"Dodano {added} fiszek." + (f" Pominięto {skipped} powtórzonych lub z możliwym sekretem." if skipped else "")
        return {"added": added, "skipped": skipped, "summary": text}

    def restore(self, cards: list[dict[str, Any]]) -> int:
        """Add cards that are not there yet; the caller checks them for secrets."""
        added = 0
        with self._store.transaction() as conn:
            room = MAX_CARDS - conn.execute("SELECT COUNT(*) FROM flashcards;").fetchone()[0]
            for card in cards[: max(0, room)]:
                added += conn.execute(
                    "INSERT OR IGNORE INTO flashcards (deck, front, back, ease, interval_days, due_at, reps) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?);",
                    (card["deck"], card["front"], card["back"], card.get("ease", 2.5), card.get("interval_days", 0),
                     card.get("due_at", 0), card.get("reps", 0)),
                ).rowcount  # fmt: skip
        return added
