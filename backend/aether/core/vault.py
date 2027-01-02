"""The local vault of notes, checklists and code snippets: SQLite with FTS5, nothing leaves the computer.

Every text is checked for keys, tokens and passwords before it is written down; what is found is masked.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.config.secret_scan import mask_secrets
from aether.core.tasks.computer_commands import fold, single_step_plan
from aether.core.tasks.models import TaskPlan
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolSpec,
    VerificationOutcome,
)

MAX_NOTES = 5000
MAX_CONTENT = 50_000
NoteKind = Literal["note", "checklist", "snippet"]
_CHECKBOX = re.compile(r"^\s*(?:[-*]\s*)?\[[ xX]\]\s+\S", re.MULTILINE)
_CODE = re.compile(r"^\s*(?:def |class |import |from \w+ import|function |const |let |SELECT |#include|\{|<\w+)", re.MULTILINE)


def _tags(raw: str) -> str:
    names = dict.fromkeys(re.sub(r"[^\w-]", "", part).lower()[:30] for part in re.split(r"[\s,]+", raw))
    return " ".join(name for name in names if name)[:200]


def guess_kind(content: str) -> NoteKind:
    if _CHECKBOX.search(content):
        return "checklist"
    return "snippet" if content.lstrip().startswith("```") or ("\n" in content and _CODE.search(content)) else "note"


def _view(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "kind": row["kind"], "title": row["title"], "content": row["content"],
        "tags": row["tags"].split(), "pinned": bool(row["pinned"]), "updated_at": row["updated_at"],
    }  # fmt: skip


class Vault:
    def __init__(self, store: SQLiteStore, extra_secrets: Callable[[], tuple[str, ...]] = lambda: ()) -> None:
        self._store = store
        self._extra_secrets = extra_secrets

    def mask(self, text: str) -> tuple[str, int]:
        return mask_secrets(text, extra_secrets=self._extra_secrets())

    def save(
        self, content: str, title: str = "", tags: str = "", kind: NoteKind | None = None, pinned: bool | None = None,
        note_id: int | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """Returns the saved note and how many secrets were masked in it."""
        content, in_content = self.mask(content.strip())
        title, in_title = self.mask(" ".join(title.split()))
        labels, in_tags = self.mask(tags)
        if not content:
            raise ToolExecutionError("Notatka jest pusta.")
        if not title:
            title = next(line for raw in [*content.splitlines(), "Notatka"] if (line := raw.strip("#*`-[] \t")))
            title += "]" * (title.endswith("[REDACTED"))
        title = title[:120]
        labels, now = "" if in_tags else _tags(labels), time.time()
        with self._store.transaction() as conn:
            known = conn.execute("SELECT * FROM vault_notes WHERE id = ?;", (note_id,)).fetchone() if note_id else None
            if note_id and known is None:
                raise ToolExecutionError("Nie ma takiej notatki.")
            chosen = kind or (known["kind"] if known else guess_kind(content))
            pin = int(pinned if pinned is not None else bool(known and known["pinned"]))
            if known:
                conn.execute(
                    "UPDATE vault_notes SET kind = ?, title = ?, content = ?, tags = ?, pinned = ?, updated_at = ? WHERE id = ?;",
                    (chosen, title, content, labels, pin, now, note_id),
                )
                conn.execute("DELETE FROM vault_notes_fts WHERE rowid = ?;", (note_id,))
            else:
                if conn.execute("SELECT COUNT(*) FROM vault_notes;").fetchone()[0] >= MAX_NOTES:
                    raise ToolExecutionError(f"Osiągnięto limit {MAX_NOTES} notatek.")
                note_id = conn.execute(
                    "INSERT INTO vault_notes (kind, title, content, tags, pinned, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?);",
                    (chosen, title, content, labels, pin, now, now),
                ).lastrowid
            conn.execute(
                "INSERT INTO vault_notes_fts (rowid, title, content, tags) VALUES (?, ?, ?, ?);",
                (note_id, fold(title), fold(content), fold(labels)),
            )
            row = conn.execute("SELECT * FROM vault_notes WHERE id = ?;", (note_id,)).fetchone()
        return {"note": _view(row), "masked": in_content + in_title + in_tags}

    def get(self, note_id: int) -> dict[str, Any] | None:
        with self._store.transaction() as conn:
            row = conn.execute("SELECT * FROM vault_notes WHERE id = ?;", (note_id,)).fetchone()
        return _view(row) if row else None

    def list(self, tag: str = "", kind: NoteKind | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Pinned notes first, then the most recently changed."""
        with self._store.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM vault_notes WHERE (? = '' OR (' ' || tags || ' ') LIKE ?) AND (? IS NULL OR kind = ?) "
                "ORDER BY pinned DESC, updated_at DESC LIMIT ?;",
                (tag.strip(), f"% {_tags(tag)} %", kind, kind, limit),
            ).fetchall()
        return [_view(row) for row in rows]

    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """All words must be there, also as the beginning of a longer word; the title and tags weigh the most."""
        words = fold(query).split()[:10]
        if not words:
            return []
        with self._store.transaction() as conn:
            rows = conn.execute(
                "SELECT vault_notes.* FROM vault_notes_fts JOIN vault_notes ON vault_notes.id = vault_notes_fts.rowid "
                "WHERE vault_notes_fts MATCH ? ORDER BY bm25(vault_notes_fts, 6.0, 1.0, 4.0), pinned DESC, updated_at DESC LIMIT ?;",
                (" ".join(f'"{word}"*' for word in words), limit),
            ).fetchall()
        return [_view(row) for row in rows]

    def delete(self, note_id: int) -> bool:
        with self._store.transaction() as conn:
            conn.execute("DELETE FROM vault_notes_fts WHERE rowid = ?;", (note_id,))
            return conn.execute("DELETE FROM vault_notes WHERE id = ?;", (note_id,)).rowcount > 0

    def markdown(self) -> tuple[str, int]:
        notes, lines = self.list(limit=MAX_NOTES), ["# AETHER", ""]
        for note in notes:
            changed = datetime.fromtimestamp(note["updated_at"]).strftime("%Y-%m-%d %H:%M")
            tags = " ".join(f"#{tag}" for tag in note["tags"])
            body = note["content"]
            if note["kind"] == "snippet" and not body.startswith("```"):
                fence = "`" * max(3, 1 + max((len(run) for run in re.findall(r"`+", body)), default=0))
                body = f"{fence}\n{body}\n{fence}"
            lines += [f"## {note['title']}", "", " · ".join(part for part in (changed, tags) if part), "", body, ""]
        return "\n".join(lines), len(notes)


# -- tools ---------------------------------------------------------------------------------------------


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SaveArgs(_Args):
    content: str = Field(..., min_length=1, max_length=MAX_CONTENT, description="Treść notatki, checklisty lub kodu.")
    title: str = Field("", max_length=120, description="Tytuł; pusty = pierwszy wiersz treści.")
    tags: str = Field("", max_length=200, description="Tagi oddzielone spacją.")
    kind: NoteKind | None = Field(None, description="Rodzaj; pusty = rozpoznany z treści.")
    pinned: bool | None = Field(None, description="Przypięta na górze listy.")
    note_id: int | None = Field(None, ge=1, description="Numer notatki do zmiany; pusty = nowa.")


class SearchArgs(_Args):
    query: str = Field(..., min_length=1, max_length=200, description="Szukane słowa.")
    limit: int = Field(10, ge=1, le=50)


class ListArgs(_Args):
    tag: str = Field("", max_length=30)
    kind: NoteKind | None = None
    limit: int = Field(50, ge=1, le=200)


class DeleteArgs(_Args):
    note_id: int = Field(..., ge=1, description="Numer notatki.")


class ExportArgs(_Args):
    folder: Literal["Dokumenty", "Pulpit", "Pobrane"] = Field("Dokumenty", description="Folder na nowy plik Markdown.")


def _found(notes: list[dict[str, Any]], empty: str) -> dict[str, Any]:
    lines = [f"#{note['id']} **{note['title']}** — {' '.join(note['content'].split())[:200]}" for note in notes]
    summary = f"Notatki: {len(notes)}. {notes[0]['title']}." if notes else empty
    return {"done": True, "summary": summary, "notes": notes, **({"content": "\n".join(lines)} if lines else {})}


def _save(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
    saved = ctx.vault.save(args.content, args.title, args.tags, args.kind, args.pinned, args.note_id)
    warning = f" Wykryto sekrety, zamaskowane miejsca: {saved['masked']}." if saved["masked"] else ""
    return {"done": True, "summary": f"Zapisano w skarbcu: {saved['note']['title']}.{warning}", **saved}


def _save_scope(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
    masked = ctx.vault.mask(f"{args.title}\n{args.content}\n{args.tags}")[1]
    warning = " Wykryto klucz, token lub hasło: zostanie zamaskowane." if masked else ""
    if args.note_id and ctx.vault.get(args.note_id) is None:
        return _denied("Nie ma takiej notatki.")
    return _allowed(f"Zapis {'zmiany w notatce' if args.note_id else 'notatki'} na tym komputerze.{warning}")


def _allowed(effect: str, *targets: str) -> ScopeAssessment:
    return ScopeAssessment(True, "vault", targets or ("skarbiec notatek",), effect)


def _denied(reason: str) -> ScopeAssessment:
    return ScopeAssessment(False, "vault", ("skarbiec notatek",), "Zablokowano.", denial_reason=reason)


def _delete_scope(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
    note = ctx.vault.get(args.note_id)
    return _allowed(f"Trwałe usunięcie notatki: {note['title']}.", note["title"]) if note else _denied("Nie ma takiej notatki.")


def _delete(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
    if not ctx.vault.delete(args.note_id):
        raise ToolExecutionError("Nie ma takiej notatki.")
    return {"done": True, "summary": "Usunięto notatkę ze skarbca.", "note_id": args.note_id}


def _export_folder(args: Any, ctx: ToolExecutionContext) -> Path:
    """One of three user folders, checked like every other write of the Windows file tools."""
    from aether.tools.pc.files import locate

    if ctx.pc is None:
        return ctx.effective_workspace_dir()
    return locate(args.folder, ctx, write=True)


def _export_scope(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
    try:
        folder = _export_folder(args, ctx)
    except (ToolExecutionError, ToolScopeViolationError, OSError) as exc:
        return _denied(str(exc) if not isinstance(exc, OSError) else "Ten folder jest niedostępny.")
    return _allowed("Nowy plik Markdown ze wszystkimi notatkami. Istniejące pliki bez zmian.", str(folder))


def _export(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
    text, count = ctx.vault.markdown()
    if not count:
        raise ToolExecutionError("Skarbiec jest pusty.")
    path = _export_folder(args, ctx) / f"AETHER-notatki-{datetime.now():%Y-%m-%d-%H%M%S}.md"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except OSError as exc:
        raise ToolExecutionError("Nie udało się zapisać pliku z notatkami.") from exc
    return {"done": True, "summary": f"Zapisano notatki: {count}. Plik: {path.name}.", "path": str(path), "count": count}


def _done(_args: Any, output: dict[str, Any], _ctx: ToolExecutionContext) -> VerificationOutcome:
    return VerificationOutcome(output.get("done") is True, "Wynik zweryfikowany.")


def _check_deleted(args: Any, _output: dict[str, Any], ctx: ToolExecutionContext) -> VerificationOutcome:
    gone = ctx.vault.get(args.note_id) is None
    return VerificationOutcome(gone, "Notatki nie ma w bazie." if gone else "Notatka nadal istnieje.")


def _check_export(_args: Any, output: dict[str, Any], _ctx: ToolExecutionContext) -> VerificationOutcome:
    saved = Path(output["path"]).is_file()
    return VerificationOutcome(saved, "Plik istnieje." if saved else "Nie ma pliku z notatkami.")


def build_vault_tools() -> tuple[ToolSpec, ...]:
    common: dict[str, Any] = {
        "required_capabilities": frozenset({"vault"}), "sends_data_externally": False, "timeout_seconds": 10.0,
        "availability_check": lambda ctx: (ctx.vault is not None, None),
    }  # fmt: skip
    return (
        ToolSpec(
            name="vault.save", title="Zapis w skarbcu notatek",
            description="Zapisuje notatkę, checklistę lub fragment kodu w lokalnym skarbcu. Wykryte sekrety maskuje.",
            short_description="Zapisz notatkę, checklistę lub kod w skarbcu",
            examples=("zapisz w skarbcu: hasło do routera jest w sejfie", "dodaj do skarbca fragment kodu", "save to the vault"),
            tags=("skarbiec", "notatka", "checklista", "fragment kodu", "vault", "snippet"),
            risk_level=RiskLevel.R1, args_model=SaveArgs, reversible=True, scope_validator=_save_scope, handler=_save,
            verifier=_done, **common,
        ),
        ToolSpec(
            name="vault.search", title="Szukanie w skarbcu notatek",
            description="Przeszukuje lokalny skarbiec: notatki, checklisty i fragmenty kodu zapisane przez użytkownika.",
            short_description="Znajdź w skarbcu notatek użytkownika",
            examples=("co mam w notatkach o dockerze", "szukaj w skarbcu ffmpeg", "search my vault for the regex"),
            tags=("skarbiec", "notatki", "notatkach", "vault", "snippet", "zapisane"),
            risk_level=RiskLevel.R0, args_model=SearchArgs, reversible=True,
            scope_validator=lambda _args, _ctx: _allowed("Odczyt notatek ze skarbca."),
            handler=lambda args, ctx: _found(ctx.vault.search(args.query, args.limit), "Brak pasujących notatek."),
            verifier=_done, **common,
        ),
        ToolSpec(
            name="vault.list", title="Lista notatek w skarbcu",
            description="Pokazuje notatki ze skarbca: przypięte i ostatnio zmienione na górze, opcjonalnie z jednym tagiem.",
            short_description="Pokaż notatki ze skarbca",
            examples=("pokaż skarbiec", "lista notatek w skarbcu", "show my vault"), tags=("skarbiec", "vault"),
            risk_level=RiskLevel.R0, args_model=ListArgs, reversible=True,
            scope_validator=lambda _args, _ctx: _allowed("Odczyt listy notatek ze skarbca."),
            handler=lambda args, ctx: _found(ctx.vault.list(args.tag, args.kind, args.limit), "Skarbiec jest pusty."),
            verifier=_done, **common,
        ),
        ToolSpec(
            name="vault.delete", title="Usunięcie notatki ze skarbca",
            description="Trwale usuwa jedną notatkę ze skarbca po zgodzie użytkownika.",
            short_description="Usuń notatkę ze skarbca", examples=("usuń notatkę 12 ze skarbca", "delete note 12 from my vault"), tags=("skarbiec", "vault"),
            risk_level=RiskLevel.R2, args_model=DeleteArgs, reversible=False, scope_validator=_delete_scope,
            handler=_delete, verifier=_check_deleted, **common,
        ),
        ToolSpec(
            name="vault.export_markdown", title="Eksport skarbca do Markdown",
            description="Zapisuje wszystkie notatki do nowego pliku .md w Dokumentach, na Pulpicie lub w Pobranych.",
            short_description="Eksport notatek do pliku Markdown",
            examples=("eksportuj skarbiec do markdown", "export my vault"), tags=("skarbiec", "eksport", "markdown", "vault"),
            risk_level=RiskLevel.R1, args_model=ExportArgs, reversible=True, scope_validator=_export_scope,
            handler=_export, verifier=_check_export, **common,
        ),
    )  # fmt: skip


# -- phrases without AI --------------------------------------------------------------------------------

_SAVE = re.compile(
    r"^(?:(?:zapisz|dodaj|wrzuc)(?: mi)? (?:w|do) skarbc\w*(?: notatek)?|save to (?:the |my )?vault|add to (?:the |my )?vault)\s*:?\s+(\S.*)$",
    re.DOTALL,
)
_SEARCH = re.compile(r"^(?:(?:szukaj|znajdz|wyszukaj|poszukaj) w skarbcu(?: notatek)?|search (?:the |my )?vault(?: for)?)\s*:?\s+(\S.*)$")
_SHOW = {"pokaz skarbiec", "pokaz skarbiec notatek", "show vault", "show my vault", "show the vault"}
_EXPORT = {"eksportuj skarbiec", "eksportuj skarbiec do markdown", "export vault", "export my vault", "export the vault"}


def plan_vault_command(command: str) -> TaskPlan | None:
    from aether.core.tasks.reminder_commands import _aligned

    raw = command.strip()
    text = _aligned(raw)
    if match := _SAVE.match(text):
        # The plan stays in the history of tasks, so secrets are masked before they get there.
        content = mask_secrets(raw[match.start(1):])[0][:MAX_CONTENT]
        return single_step_plan("Zapis w skarbcu", "vault.save", {"content": content})
    plain = text.rstrip(".?! ")
    if match := _SEARCH.match(plain):
        query = raw[match.start(1):match.end(1)][:200]
        return single_step_plan("Szukanie w skarbcu", "vault.search", {"query": query}, mutates=False)
    if fold(plain) in _SHOW:
        return single_step_plan("Skarbiec notatek", "vault.list", {}, mutates=False)
    if fold(plain) in _EXPORT:
        return single_step_plan("Eksport skarbca", "vault.export_markdown", {})
    return None
