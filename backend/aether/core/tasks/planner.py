"""Task planner layer (Stage 4 deterministic tool-backed planner, extensible for AI Engine)."""

from __future__ import annotations

import re
import unicodedata
from typing import Protocol

from aether.core.tasks.models import PlannedStep, TaskPlan

_DIAGNOSTICS_COMMANDS = frozenset(
    {
        "uruchom diagnostyke systemu",
        "uruchom diagnostyke",
        "diagnostyka systemu",
        "diagnostyka",
        "sprawdz system",
        "sprawdz stan systemu",
        "run system diagnostics",
        "system diagnostics",
        "diagnostics",
    }
)

_LIST_TOOLS_COMMANDS = frozenset(
    {
        "pokaz dostepne narzedzia",
        "lista narzedzi",
        "dostepne narzedzia",
        "narzedzia",
        "list tools",
    }
)

_LIST_NOTES_COMMANDS = frozenset(
    {
        "pokaz notatki",
        "pokaz notatki aether",
        "lista notatek",
        "list notes",
    }
)

_R4_TEST_COMMANDS = frozenset(
    {
        "test blokady r4",
        "uruchom operacje administracyjna r4",
        "operacja administracyjna r4",
        "test r4",
    }
)

_SAVE_NOTE_RE = re.compile(
    r"^(?:zapisz|utw[oó]rz)\s+notatk[eę](?:\s+([A-Za-z0-9._-]+\.(?:txt|md)))?\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_DELETE_NOTE_RE = re.compile(
    r"^(?:usu[nń]|skasuj)\s+notatk[eę]\s*:\s*(.+)$",
    re.IGNORECASE,
)


def _normalize_command(command: str) -> str:
    """Lowercase, strip punctuation, and fold Polish diacritics for matching."""
    stripped = command.strip().lower()
    stripped = stripped.replace("ł", "l")
    decomposed = unicodedata.normalize("NFKD", stripped)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^\w\s]", " ", ascii_only)
    return re.sub(r"\s+", " ", cleaned).strip()


class TaskPlanner(Protocol):
    """Contract for planners (deterministic now, AI-backed in future stages)."""

    def plan(self, command: str) -> TaskPlan:
        """Analyze a user command and return an explicit plan or unsupported status."""
        ...


class RuleBasedTaskPlanner:
    """Deterministic Stage 4 planner routing commands to registered R0-R4 tools."""

    def plan(self, command: str) -> TaskPlan:
        raw = command.strip()
        normalized = _normalize_command(raw)

        if normalized in _DIAGNOSTICS_COMMANDS:
            return TaskPlan(
                title="Diagnostyka systemu AETHER",
                task_type="system_diagnostics",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Kontrola dostępności backendu i bazy SQLite",
                        description="Wywołanie narzędzia R0 system.health_check przez Tool Registry.",
                        action_type="tool_invocation",
                        tool_name="system.health_check",
                        tool_args={},
                    ),
                    PlannedStep(
                        title="Zebranie diagnostyki środowiska lokalnego",
                        description="Wywołanie narzędzia R0 system.collect_diagnostics przez Tool Registry.",
                        action_type="tool_invocation",
                        tool_name="system.collect_diagnostics",
                        tool_args={},
                    ),
                    PlannedStep(
                        title="Weryfikacja kompletności danych diagnostycznych",
                        description="Niezależne sprawdzenie poprawności zebranych wyników i stanu bazy.",
                        action_type="verify_diagnostics_result",
                    ),
                    PlannedStep(
                        title="Przygotowanie raportu końcowego",
                        description="Zestawienie dostępnych i brakujących komponentów systemu.",
                        action_type="finalize_diagnostics_report",
                    ),
                ),
            )

        if normalized in _LIST_TOOLS_COMMANDS:
            return TaskPlan(
                title="Przegląd zarejestrowanych narzędzi",
                task_type="list_tools",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Odczyt katalogu Tool Registry",
                        description="Wywołanie narzędzia R0 tools.list_registered.",
                        action_type="tool_invocation",
                        tool_name="tools.list_registered",
                        tool_args={},
                    ),
                ),
            )

        if normalized in _LIST_NOTES_COMMANDS:
            return TaskPlan(
                title="Odczyt notatek roboczych AETHER",
                task_type="list_notes",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Wylistowanie plików w workspace_notes",
                        description="Wywołanie narzędzia R1 notes.list.",
                        action_type="tool_invocation",
                        tool_name="notes.list",
                        tool_args={},
                    ),
                ),
            )

        if save_match := _SAVE_NOTE_RE.match(raw):
            filename = (save_match.group(1) or "notatka.txt").strip()
            content = save_match.group(2).strip()
            return TaskPlan(
                title=f"Zapis notatki: {filename}",
                task_type="save_note",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Zapisanie pliku '{filename}' w workspace_notes",
                        description="Wywołanie narzędzia R2 notes.save (wymaga zgody lub sesji zaufanej).",
                        action_type="tool_invocation",
                        tool_name="notes.save",
                        tool_args={"filename": filename, "content": content},
                    ),
                ),
            )

        if del_match := _DELETE_NOTE_RE.match(raw):
            filename = del_match.group(1).strip()
            return TaskPlan(
                title=f"Usunięcie notatki: {filename}",
                task_type="delete_note",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Trwałe usunięcie pliku '{filename}'",
                        description="Wywołanie narzędzia R3 notes.delete (zawsze wymaga osobnej zgody).",
                        action_type="tool_invocation",
                        tool_name="notes.delete",
                        tool_args={"filename": filename},
                    ),
                ),
            )

        if normalized in _R4_TEST_COMMANDS:
            return TaskPlan(
                title="Operacja administracyjna R4",
                task_type="elevated_r4_attempt",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Próba wywołania operacji krytycznej R4",
                        description="Weryfikacja blokady poziomu R4 przez Permission Manager.",
                        action_type="tool_invocation",
                        tool_name="system.elevated_maintenance",
                        tool_args={"operation": "modify_system_security_policy"},
                    ),
                ),
            )

        return TaskPlan(
            title="Nieobsługiwane polecenie",
            task_type="unsupported_command",
            supported=False,
            steps=(),
            unsupported_reason=(
                "Polecenie nie jest jeszcze obsługiwane w Etapie 4 "
                "(sterowanie Windows powstanie w Etapie 5). Dostępne polecenia: "
                "„Uruchom diagnostykę systemu”, „Pokaż dostępne narzędzia”, "
                "„Pokaż notatki AETHER”, „Zapisz notatkę: treść”, „Usuń notatkę: notatka.txt”."
            ),
        )
