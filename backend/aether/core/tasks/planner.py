"""Task planner layer (Stage 2 deterministic planner, extensible for AI Engine)."""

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


def _normalize_command(command: str) -> str:
    """Lowercase, strip punctuation, and fold Polish diacritics for matching."""
    stripped = command.strip().lower()
    # Replace Polish ł explicitly because NFKD does not decompose it.
    stripped = stripped.replace("ł", "l")
    decomposed = unicodedata.normalize("NFKD", stripped)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^\w\s]", " ", ascii_only)
    return re.sub(r"\s+", " ", cleaned).strip()


class TaskPlanner(Protocol):
    """Contract for planners (deterministic now, AI-backed in Stage 3+)."""

    def plan(self, command: str) -> TaskPlan:
        """Analyze a user command and return an explicit plan or unsupported status."""
        ...


class RuleBasedTaskPlanner:
    """Deterministic Stage 2 planner supporting real system diagnostics."""

    def plan(self, command: str) -> TaskPlan:
        normalized = _normalize_command(command)
        if normalized in _DIAGNOSTICS_COMMANDS:
            return TaskPlan(
                title="Diagnostyka systemu AETHER",
                task_type="system_diagnostics",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Kontrola dostępności backendu i bazy SQLite",
                        description="Sprawdzenie stanu lokalnego backendu oraz połączenia z bazą danych.",
                        action_type="backend_health_check",
                    ),
                    PlannedStep(
                        title="Zebranie diagnostyki środowiska lokalnego",
                        description="Wykrycie wersji Pythona, Git, Node.js, GPU, WebView2 oraz dostępności Ollamy.",
                        action_type="environment_diagnostics",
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

        return TaskPlan(
            title="Nieobsługiwane polecenie",
            task_type="unsupported_command",
            supported=False,
            steps=(),
            unsupported_reason=(
                "Polecenie nie jest jeszcze obsługiwane w Etapie 2 "
                "(brak podłączonego AI Engine oraz narzędzi sterowania systemem). "
                "Obecnie możesz uruchomić rzeczywiste zadanie: „Uruchom diagnostykę systemu”."
            ),
        )
