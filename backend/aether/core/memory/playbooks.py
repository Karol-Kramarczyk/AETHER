"""Phase 3 Procedural Memory (Playbooks & learning from errors) + R1 tools.

Provides:
- ``PlaybookService``: CRUD, relevance matching, advisory router hint generation,
  success tracking, and safe auto-learning from completed multi-step/repaired tasks.
- Strict secret blocking (``assert_no_playbook_secrets``): rejects any playbook
  containing passwords, API keys, Bearer/JWT/GitHub/AWS/Gemini/OpenAI tokens,
  PEM keys, or session secrets before persistence.
- Three R1 tools registered in ``ToolRegistry``:
  - ``memory.save_playbook``
  - ``memory.list_playbooks``
  - ``memory.delete_playbook``

Playbooks are strictly ADVISORY hints for routing/planning — every tool execution
continues to pass through ``ToolRegistry`` and ``PermissionManager`` (R0–R4).
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from typing import Any, Callable, Iterable

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)

# ---------------------------------------------------------------------------
# Exceptions & strict secret detection
# ---------------------------------------------------------------------------


class PlaybookValidationError(ValueError):
    """Raised when a playbook payload is invalid or contains sensitive secrets."""


class PlaybookNotFoundError(LookupError):
    """Raised when a playbook ID does not exist."""


_PLAYBOOK_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?i)(?:password|passwd|has[łl]o|api[_-]?key|secret[_-]?key|session[_-]?token|"
        r"private[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|"
        r"aws[_-]?secret[_-]?access[_-]?key|x-aether-token|x-goog-api-key)"
    ),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-~+/=]{6,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
)

_STOP_WORDS: frozenset[str] = frozenset(
    {
        "na",
        "do",
        "ze",
        "od",
        "po",
        "za",
        "we",
        "to",
        "co",
        "jak",
        "czy",
        "sie",
        "nie",
        "tak",
        "dla",
        "oraz",
        "lub",
        "the",
        "and",
        "for",
        "with",
        "from",
        "this",
        "that",
    }
)


def _fold_ascii(text: str) -> str:
    replaced = text.replace("ł", "l").replace("Ł", "L")
    norm = unicodedata.normalize("NFKD", replaced)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()


def _tokenize(text: str) -> set[str]:
    folded = _fold_ascii(text)
    raw_tokens = re.findall(r"[a-z0-9_.-]{2,}", folded)
    return {tok for tok in raw_tokens if tok not in _STOP_WORDS}


def contains_playbook_secret(text: str, *, extra_secrets: Iterable[str] = ()) -> bool:
    """Return True if ``text`` matches any known secret/token/password pattern."""
    if not text:
        return False
    for secret in extra_secrets:
        if secret and len(secret) >= 6 and secret in text:
            return True
    if redact_text(text, extra_secrets=extra_secrets) != text:
        return True
    return any(pattern.search(text) for pattern in _PLAYBOOK_SECRET_PATTERNS)


def assert_no_playbook_secrets(
    *,
    trigger_pattern: str,
    steps: Iterable[str],
    avoid_errors: str = "",
    extra_secrets: Iterable[str] = (),
) -> None:
    """Reject any playbook payload containing credentials, tokens, or API keys."""
    candidates = [trigger_pattern, avoid_errors, *steps]
    for item in candidates:
        if contains_playbook_secret(item, extra_secrets=extra_secrets):
            raise PlaybookValidationError(
                "Zapisywanie haseł, tokenów i kluczy API w playbookach jest zablokowane ze względów bezpieczeństwa."
            )


# ---------------------------------------------------------------------------
# Strict Pydantic argument models for R1 tools
# ---------------------------------------------------------------------------


class SavePlaybookArgs(BaseModel):
    """Strict Pydantic arguments for ``memory.save_playbook`` (R1)."""

    model_config = ConfigDict(extra="forbid")

    trigger_pattern: str = Field(
        ...,
        min_length=2,
        max_length=240,
        description="Wzorzec polecenia lub sytuacji uruchamiającej playbook (np. 'uruchom testy backendu').",
    )
    steps: list[str] = Field(
        ...,
        min_length=1,
        max_length=20,
        description="Lista sprawdzonych kroków wykonania (1–20 kroków, bez sekretów).",
        json_schema_extra={"router_hint": "list[str]"},
    )
    avoid_errors: str = Field(
        default="",
        max_length=1000,
        description="Czego unikać lub jak naprawić wcześniejszy błąd (opcjonalnie).",
    )

    @field_validator("steps")
    @classmethod
    def _validate_steps(cls, value: list[str]) -> list[str]:
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        if not cleaned:
            raise ValueError("Lista kroków 'steps' musi zawierać co najmniej jeden niepusty krok.")
        if any(len(step) > 400 for step in cleaned):
            raise ValueError("Pojedynczy krok playbooka nie może przekraczać 400 znaków.")
        return cleaned


class ListPlaybooksArgs(BaseModel):
    """Strict Pydantic arguments for ``memory.list_playbooks`` (R1)."""

    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Opcjonalna fraza filtrująca listę zapisanych playbooków.",
    )


class DeletePlaybookArgs(BaseModel):
    """Strict Pydantic arguments for ``memory.delete_playbook`` (R1)."""

    model_config = ConfigDict(extra="forbid")

    playbook_id: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="Identyfikator ID playbooka do usunięcia.",
    )


# ---------------------------------------------------------------------------
# PlaybookService
# ---------------------------------------------------------------------------


class PlaybookService:
    """Procedural memory manager for reusable step playbooks & error-avoidance rules."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        session_id_provider: Callable[[], str] | None = None,
        extra_secrets: tuple[str, ...] = (),
    ) -> None:
        self._store = store
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._extra_secrets = tuple(s for s in extra_secrets if s)

    def _session_id(self) -> str | None:
        sid = self._session_id_provider()
        return sid if sid and sid != "uninitialized" else None

    def save_playbook(
        self,
        *,
        trigger_pattern: str,
        steps: list[str],
        avoid_errors: str = "",
    ) -> dict[str, Any]:
        """Validate, reject secrets, and persist or update a procedural playbook."""
        clean_trigger = " ".join(trigger_pattern.strip().split())
        if len(clean_trigger) < 2 or len(clean_trigger) > 240:
            raise PlaybookValidationError(
                "Pole 'trigger_pattern' musi mieć długość od 2 do 240 znaków."
            )
        clean_steps = [" ".join(str(s).strip().split()) for s in steps if str(s).strip()]
        if not clean_steps:
            raise PlaybookValidationError("Playbook musi zawierać co najmniej jeden krok.")
        if len(clean_steps) > 20:
            raise PlaybookValidationError("Playbook może zawierać maksymalnie 20 kroków.")
        if any(len(s) > 400 for s in clean_steps):
            raise PlaybookValidationError("Pojedynczy krok playbooka nie może przekraczać 400 znaków.")
        clean_avoid = " ".join(avoid_errors.strip().split())
        if len(clean_avoid) > 1000:
            raise PlaybookValidationError("Pole 'avoid_errors' nie może przekraczać 1000 znaków.")

        assert_no_playbook_secrets(
            trigger_pattern=clean_trigger,
            steps=clean_steps,
            avoid_errors=clean_avoid,
            extra_secrets=self._extra_secrets,
        )

        existing = self._store.find_playbook_by_trigger(clean_trigger)
        if existing is not None:
            merged_avoid = clean_avoid or existing["avoid_errors"]
            if clean_avoid and existing["avoid_errors"] and clean_avoid.lower() not in existing["avoid_errors"].lower():
                combined = f"{existing['avoid_errors']}; {clean_avoid}"
                merged_avoid = combined[:1000]
            saved = self._store.update_playbook(
                existing["id"],
                trigger_pattern=clean_trigger,
                steps=clean_steps,
                avoid_errors=merged_avoid,
                increment_success=True,
            )
            assert saved is not None
            self._store.record_event(
                event_type="playbook_updated",
                source="aether.memory.playbooks",
                message=f"Zaktualizowano playbook '{saved['id'][:8]}' (sukcesy: {saved['success_count']}).",
                session_id=self._session_id(),
            )
            return saved

        saved = self._store.insert_playbook(
            playbook_id=str(uuid.uuid4()),
            trigger_pattern=clean_trigger,
            steps=clean_steps,
            avoid_errors=clean_avoid,
        )
        self._store.record_event(
            event_type="playbook_saved",
            source="aether.memory.playbooks",
            message=f"Zapisano nowy playbook '{saved['id'][:8]}' ({len(clean_steps)} kroków).",
            session_id=self._session_id(),
        )
        return saved

    def list_playbooks(
        self, *, query: str | None = None, limit: int = 100
    ) -> dict[str, Any]:
        """List saved playbooks (optionally filtered by ``query``) matching the REST contract."""
        if query and query.strip():
            matched = self.match_playbooks(query.strip(), limit=limit)
            return {"playbooks": matched, "total": len(matched)}
        items = self._store.list_playbooks(limit=limit)
        return {"playbooks": items, "total": len(items)}

    def get_playbook(self, playbook_id: str) -> dict[str, Any]:
        """Return a single playbook by ID or raise PlaybookNotFoundError."""
        item = self._store.get_playbook(playbook_id.strip())
        if item is None:
            raise PlaybookNotFoundError(f"Playbook '{playbook_id}' nie istnieje.")
        return item

    def delete_playbook(self, playbook_id: str) -> dict[str, Any]:
        """Delete a playbook by ID or raise PlaybookNotFoundError."""
        cleaned = playbook_id.strip()
        deleted = self._store.delete_playbook(cleaned)
        if not deleted:
            raise PlaybookNotFoundError(f"Playbook '{cleaned}' nie istnieje.")
        self._store.record_event(
            event_type="playbook_deleted",
            source="aether.memory.playbooks",
            message=f"Usunięto playbook '{cleaned[:8]}'.",
            session_id=self._session_id(),
        )
        return {"deleted": True, "id": cleaned}

    def record_playbook_success(self, playbook_id: str) -> dict[str, Any]:
        """Increment ``success_count`` for a playbook after a successful run."""
        cleaned = playbook_id.strip()
        updated = self._store.increment_playbook_success(cleaned)
        if updated is None:
            raise PlaybookNotFoundError(f"Playbook '{cleaned}' nie istnieje.")
        return updated

    def match_playbooks(self, query: str, *, limit: int = 3) -> list[dict[str, Any]]:
        """Return up to ``limit`` most relevant playbooks matching ``query``."""
        cleaned_query = " ".join(query.strip().split())
        if not cleaned_query:
            return []

        all_items = self._store.list_playbooks(limit=200)
        if not all_items:
            return []

        q_folded = _fold_ascii(cleaned_query)
        q_tokens = _tokenize(cleaned_query)

        scored: list[tuple[float, int, str, dict[str, Any]]] = []
        for item in all_items:
            trig_folded = _fold_ascii(item["trigger_pattern"])
            trig_tokens = _tokenize(item["trigger_pattern"])
            body_tokens = _tokenize(
                " ".join([item["trigger_pattern"], *item["steps"], item.get("avoid_errors", "")])
            )

            score = 0.0
            if q_folded == trig_folded:
                score += 10.0
            elif trig_folded and (trig_folded in q_folded or q_folded in trig_folded):
                score += 5.0

            if q_tokens and trig_tokens:
                overlap = len(q_tokens & trig_tokens)
                if overlap > 0:
                    recall_trig = overlap / len(trig_tokens)
                    recall_q = overlap / len(q_tokens)
                    score += 3.0 * recall_trig + 2.0 * recall_q

            if q_tokens and body_tokens:
                body_overlap = len(q_tokens & body_tokens)
                if body_overlap > 0:
                    score += 1.5 * (body_overlap / len(q_tokens))

            if score >= 1.2:
                scored.append((score, int(item.get("success_count", 1)), str(item.get("updated_at", "")), item))

        scored.sort(key=lambda tup: (tup[0], tup[1], tup[2]), reverse=True)
        return [tup[3] for tup in scored[: max(1, limit)]]

    def build_router_hint_block(
        self,
        query: str,
        *,
        limit: int = 2,
        max_chars: int = 380,
    ) -> str:
        """Build a compact, strictly bounded advisory hint block for the LLM router/planner.

        Playbooks are strictly advisory — they NEVER bypass ToolRegistry or PermissionManager.
        """
        matches = self.match_playbooks(query, limit=limit)
        if not matches:
            return ""
        lines = ["Playbooki (doradcze, nie omijają R0-R4):"]
        for pb in matches:
            steps_preview = " -> ".join(s[:70] for s in pb["steps"][:4])
            avoid = pb.get("avoid_errors", "").strip()
            avoid_part = f" | unikaj: {avoid[:90]}" if avoid else ""
            lines.append(f"- [{pb['trigger_pattern'][:60]}]: {steps_preview}{avoid_part}")
        block = "\n".join(lines)
        return block[:max_chars].rstrip()

    def learn_from_completed_task(
        self,
        task: dict[str, Any],
        *,
        avoid_errors: str = "",
    ) -> dict[str, Any] | None:
        """Automatically save/update a playbook from a completed multi-step or repaired task.

        Skips silently if the task failed, had only 1 unrepaired step, or contained secrets.
        """
        if task.get("status") != "completed":
            return None
        steps_raw = task.get("steps") or []
        completed_steps = [s for s in steps_raw if isinstance(s, dict) and s.get("status") == "completed"]

        repair_notes: list[str] = []
        for s in completed_steps:
            rep = s.get("repair")
            if isinstance(rep, dict) and rep.get("attempted"):
                actions = rep.get("actions") or []
                if actions:
                    repair_notes.append(str(actions[0]))
        if avoid_errors.strip():
            repair_notes.append(avoid_errors.strip())

        trigger = str(task.get("command") or task.get("title") or "").strip()[:240]
        if len(trigger) < 2:
            return None

        # Learn from multi-step tasks (>= 2 completed steps) OR any task that needed repair/correction.
        # If an existing playbook matches a completed single-step task, still increment its success_count.
        if len(completed_steps) < 2 and not repair_notes:
            existing = self._store.find_playbook_by_trigger(trigger)
            if existing is not None:
                return self.record_playbook_success(existing["id"])
            return None

        step_descriptions: list[str] = []
        for s in completed_steps[:12]:
            tool_name = str(s.get("tool_name") or "").strip()
            title = str(s.get("title") or "").strip()
            if tool_name and title:
                step_descriptions.append(f"{title} ({tool_name})")
            elif title:
                step_descriptions.append(title)
            elif tool_name:
                step_descriptions.append(tool_name)

        if not step_descriptions:
            return None

        merged_avoid = "; ".join(repair_notes)[:1000]
        try:
            return self.save_playbook(
                trigger_pattern=trigger,
                steps=step_descriptions,
                avoid_errors=merged_avoid,
            )
        except PlaybookValidationError:
            # Never crash task completion and never persist secrets.
            return None

    def learn_from_user_correction(
        self,
        *,
        trigger_pattern: str,
        corrected_steps: list[str],
        error_to_avoid: str = "",
    ) -> dict[str, Any]:
        """Save or update a playbook when the user explicitly corrects AETHER's procedure.

        Strictly enforces secret blocking via ``save_playbook`` (raises ``PlaybookValidationError``).
        """
        return self.save_playbook(
            trigger_pattern=trigger_pattern,
            steps=corrected_steps,
            avoid_errors=error_to_avoid,
        )


# ---------------------------------------------------------------------------
# R1 ToolSpecs: memory.save_playbook, memory.list_playbooks, memory.delete_playbook
# ---------------------------------------------------------------------------


def _save_pb_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.playbook_save_provider is None:
        return False, "Moduł playbooków (zapis) nie jest podłączony w tym kontekście."
    return True, None


def _list_pb_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.playbook_list_provider is None:
        return False, "Moduł playbooków (odczyt) nie jest podłączony w tym kontekście."
    return True, None


def _delete_pb_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.playbook_delete_provider is None:
        return False, "Moduł playbooków (usuwanie) nie jest podłączony w tym kontekście."
    return True, None


def _save_pb_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, SavePlaybookArgs)
    try:
        assert_no_playbook_secrets(
            trigger_pattern=args.trigger_pattern,
            steps=args.steps,
            avoid_errors=args.avoid_errors,
        )
    except PlaybookValidationError as exc:
        return ScopeAssessment(
            allowed=False,
            scope_path="memory:playbooks",
            target_resources=("playbooks",),
            expected_effect="Zablokowana próba zapisu sekretu w playbooku.",
            denial_reason=str(exc),
        )
    return ScopeAssessment(
        allowed=True,
        scope_path="memory:playbooks",
        target_resources=(args.trigger_pattern[:120],),
        expected_effect=(
            f"Zapisanie procedury (playbooka) '{args.trigger_pattern[:80]}' "
            f"({len(args.steps)} kroków) w lokalnej bazie SQLite."
        ),
    )


def _save_pb_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, SavePlaybookArgs)
    if ctx.playbook_save_provider is None:
        raise ToolExecutionError("Moduł zapisu playbooków nie jest dostępny.")
    try:
        pb = ctx.playbook_save_provider(args.trigger_pattern, args.steps, args.avoid_errors)
    except PlaybookValidationError as exc:
        raise ToolExecutionError(str(exc)) from exc
    return {
        "playbook": pb,
        "summary": (
            f"Zapisano playbook '{pb['trigger_pattern']}' "
            f"({len(pb['steps'])} kroków, sukcesy: {pb['success_count']})."
        ),
    }


def _save_pb_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    pb = output.get("playbook")
    if not isinstance(pb, dict) or not pb.get("id"):
        return VerificationOutcome(False, "Nie potwierdzono zapisu playbooka w SQLite.")
    if contains_playbook_secret(str(pb.get("trigger_pattern", ""))) or contains_playbook_secret(
        str(pb.get("avoid_errors", ""))
    ):
        return VerificationOutcome(False, "Wykryto sekret w zapisanym playbooku.")
    for step in pb.get("steps") or []:
        if contains_playbook_secret(str(step)):
            return VerificationOutcome(False, "Wykryto sekret w krokach zapisanego playbooka.")
    return VerificationOutcome(True, "Zapis playbooka w lokalnej bazie SQLite zweryfikowany.")


def _list_pb_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, ListPlaybooksArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path="memory:playbooks",
        target_resources=("playbooks",),
        expected_effect="Odczyt zapisanych procedur (playbooków) z lokalnej bazy SQLite.",
    )


def _list_pb_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, ListPlaybooksArgs)
    if ctx.playbook_list_provider is None:
        raise ToolExecutionError("Moduł odczytu playbooków nie jest dostępny.")
    res = ctx.playbook_list_provider(args.query)
    items = res.get("playbooks", [])
    total = int(res.get("total", len(items)))
    return {
        "playbooks": items,
        "total": total,
        "summary": f"Zapisane playbooki ({total}).",
    }


def _list_pb_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if not isinstance(output.get("playbooks"), list):
        return VerificationOutcome(False, "Niepoprawny format listy playbooków.")
    return VerificationOutcome(True, "Lista playbooków zweryfikowana.")


def _delete_pb_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, DeletePlaybookArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path="memory:playbooks",
        target_resources=(args.playbook_id,),
        expected_effect=f"Usunięcie playbooka '{args.playbook_id}' z lokalnej bazy SQLite.",
    )


def _delete_pb_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, DeletePlaybookArgs)
    if ctx.playbook_delete_provider is None:
        raise ToolExecutionError("Moduł usuwania playbooków nie jest dostępny.")
    try:
        res = ctx.playbook_delete_provider(args.playbook_id)
    except PlaybookNotFoundError as exc:
        raise ToolExecutionError(str(exc)) from exc
    return {
        "deleted": bool(res.get("deleted")),
        "id": str(res.get("id") or args.playbook_id),
        "summary": f"Usunięto playbook '{args.playbook_id}'.",
    }


def _delete_pb_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if output.get("deleted") is not True:
        return VerificationOutcome(False, "Nie potwierdzono usunięcia playbooka.")
    return VerificationOutcome(True, "Usunięcie playbooka zweryfikowane.")


def build_playbook_tools() -> tuple[ToolSpec, ...]:
    """Return Phase 3 Procedural Memory (Playbook) R1 tools for ToolRegistry."""
    return (
        ToolSpec(
            name="memory.save_playbook",
            title="Zapis playbooka (pamięć proceduralna)",
            description=(
                "Zapisuje sprawdzoną sekwencję kroków i wskazówki unikania błędów w lokalnej "
                "pamięci proceduralnej SQLite (z twardą blokadą sekretów)."
            ),
            short_description="Zapisuje playbook",
            examples=(
                "zapisz playbook",
                "zapamiętaj kroki",
                "zapisz procedurę unikania błędu",
            ),
            tags=(
                "playbook",
                "playbooki",
                "procedura",
                "kroki",
                "pamiec proceduralna",
                "naucz",
                "instrukcja",
                "schemat",
                "zapisz",
            ),
            risk_level=RiskLevel.R1,
            args_model=SavePlaybookArgs,
            required_capabilities=frozenset({"write_memory_playbooks"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_save_pb_scope,
            handler=_save_pb_handler,
            verifier=_save_pb_verifier,
            availability_check=_save_pb_available,
        ),
        ToolSpec(
            name="memory.list_playbooks",
            title="Lista playbooków (pamięć proceduralna)",
            description="Wylistowuje zapisane procedury (playbooki) oraz statystyki ich użycia.",
            short_description="Lista playbooków",
            examples=(
                "pokaż playbooki",
                "jakie masz procedury?",
            ),
            tags=(
                "playbook",
                "playbooki",
                "procedura",
                "procedury",
                "lista",
                "pokaz",
                "wyswietl",
                "pamiec proceduralna",
            ),
            risk_level=RiskLevel.R1,
            args_model=ListPlaybooksArgs,
            required_capabilities=frozenset({"read_memory_playbooks"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_list_pb_scope,
            handler=_list_pb_handler,
            verifier=_list_pb_verifier,
            availability_check=_list_pb_available,
        ),
        ToolSpec(
            name="memory.delete_playbook",
            title="Usunięcie playbooka (pamięć proceduralna)",
            description="Usuwa wskazany playbook z lokalnej pamięci proceduralnej SQLite.",
            short_description="Usuwa playbook",
            examples=(
                "usuń playbook",
                "skasuj procedurę",
            ),
            tags=("playbook", "procedura", "usun", "skasuj", "pamiec proceduralna"),
            risk_level=RiskLevel.R1,
            args_model=DeletePlaybookArgs,
            required_capabilities=frozenset({"write_memory_playbooks"}),
            reversible=False,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_delete_pb_scope,
            handler=_delete_pb_handler,
            verifier=_delete_pb_verifier,
            availability_check=_delete_pb_available,
        ),
    )
