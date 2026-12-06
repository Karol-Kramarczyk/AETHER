"""Bounded self-repair policy and §18.4 structured error reporting for Agent Engine."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aether.config.logging_setup import redact_text
from aether.core.tasks.models import TaskErrorReport

MAX_REPAIR_ATTEMPTS_PER_STEP = 1

NON_REPAIRABLE_ERROR_KINDS = frozenset(
    {
        "permission_denied",
        "approval_denied",
        "approval_replay",
        "scope_violation",
        "validation_error",
        "unknown_tool",
        "dependency_error",
    }
)


@dataclass(frozen=True, slots=True)
class SafeRepairPlan:
    """A single bounded, non-destructive repair action with strictly modified conditions."""

    description: str
    strategy: str  # "reinvoke_tool" | "search_project_then_read"
    target_tool: str
    repaired_args: dict[str, Any]
    lookup_query: str | None = None


def is_non_repairable(error_kind: str | None) -> bool:
    """Return True if an error class must NEVER trigger self-repair (security/policy/validation)."""
    return bool(error_kind and error_kind in NON_REPAIRABLE_ERROR_KINDS)


def propose_safe_repair(
    *,
    tool_name: str | None,
    original_args: dict[str, Any],
    error_message: str,
    error_kind: str | None,
    condition_type: str = "tool_verified",
) -> SafeRepairPlan | None:
    """Propose at most one safe, non-destructive repair with modified conditions (README.md §18).

    Returns ``None`` whenever no safe repair exists or when repaired arguments would be identical
    to the failed invocation (§18.3).
    """
    if not tool_name or is_non_repairable(error_kind):
        return None

    lowered = error_message.lower()

    # Strategy 1: files.read failed because a relative filename was not in workspace -> search project root.
    if tool_name == "files.read" and (
        "plik nie istnieje" in lowered or "not found" in lowered
    ):
        raw_path = str(original_args.get("path", "")).strip()
        if (
            raw_path
            and ".." not in raw_path
            and not raw_path.startswith("\\\\")
            and not Path(raw_path).is_absolute()
        ):
            basename = Path(raw_path).name
            if basename:
                return SafeRepairPlan(
                    description=(
                        f"Wyszukanie pliku '{basename}' w dozwolonym katalogu projektu (R0) "
                        "i ponowny odczyt spod odnalezionej ścieżki."
                    ),
                    strategy="search_project_then_read",
                    target_tool="files.read",
                    repaired_args=dict(original_args),
                    lookup_query=basename,
                )

    # Strategy 2: files.search in workspace returned 0 matches for a required-match step -> search project.
    if (
        tool_name == "files.search"
        and condition_type == "non_empty_search_matches"
        and original_args.get("scope", "workspace") == "workspace"
    ):
        repaired_args = {**original_args, "scope": "project"}
        if repaired_args != original_args:
            return SafeRepairPlan(
                description=(
                    "Brak dopasowań w katalogu roboczym workspace — jednorazowe rozszerzenie "
                    "wyszukiwania R0 na dozwolony katalog projektu."
                ),
                strategy="reinvoke_tool",
                target_tool="files.search",
                repaired_args=repaired_args,
            )

    # Strategy 3: terminal.run_allowed git_* failed in workspace (not a git repo) -> try project root.
    if (
        tool_name == "terminal.run_allowed"
        and str(original_args.get("command_id", "")).startswith("git_")
        and original_args.get("cwd_scope") == "workspace"
    ):
        repaired_args = {**original_args, "cwd_scope": "project"}
        if repaired_args != original_args:
            return SafeRepairPlan(
                description=(
                    "Polecenie Git nie powiodło się w workspace — jednorazowa próba "
                    "w katalogu projektu (z pełną kontrolą uprawnień R2)."
                ),
                strategy="reinvoke_tool",
                target_tool="terminal.run_allowed",
                repaired_args=repaired_args,
            )

    return None


def build_task_error_report(
    *,
    step_index: int,
    step_title: str,
    tool_name: str | None,
    action_type: str,
    error_message: str,
    error_kind: str | None,
    repair_attempts: list[str],
    reverification_result: str | None,
    system_state_changed: bool,
) -> TaskErrorReport:
    """Build a structured §18.4 error report with redacted excerpt, causes, and next steps."""
    safe_excerpt = redact_text(error_message.strip())[:500]
    possible_causes: list[str] = []
    suggested_solutions: list[str] = []

    if error_kind in {"permission_denied", "approval_denied"}:
        possible_causes.append("Operacja została odrzucona przez użytkownika lub zablokowana polityką R0–R4.")
        suggested_solutions.append("Zatwierdź operację przy ponownym uruchomieniu lub dostosuj zakres zadania.")
    elif error_kind == "scope_violation":
        possible_causes.append("Wskazany zasób, ścieżka lub polecenie wykracza poza dozwoloną allowlistę/zakres.")
        suggested_solutions.append("Użyj ścieżki w katalogu roboczym AETHER / projekcie lub polecenia z allowlisty.")
    elif error_kind == "validation_error":
        possible_causes.append("Argumenty przekazane do narzędzia nie spełniają ścisłego kontraktu typów.")
        suggested_solutions.append("Sprawdź składnię polecenia i spróbuj ponownie z poprawnymi parametrami.")
    elif error_kind == "verification_failed":
        possible_causes.append("Operacja wykonała się, ale niezależna weryfikacja warunku sukcesu nie została spełniona.")
        suggested_solutions.append("Sprawdź rzeczywisty stan pliku/narzędzia i popraw warunki wejściowe przed ponowieniem.")
    else:
        possible_causes.append("Zasób docelowy nie istnieje, jest niedostępny lub narzędzie zwróciło błąd wykonania.")
        suggested_solutions.append("Zweryfikuj nazwę pliku/zasobu oraz dostępność wymaganych narzędzi w zakładce Settings.")

    if repair_attempts:
        suggested_solutions.append(
            "Automatyczna samonaprawa osiągnęła limit 1 próby — wymagana jest decyzja użytkownika."
        )

    return TaskErrorReport(
        step_index=step_index,
        step_title=step_title,
        tool_name=tool_name,
        action_type=action_type,
        error_excerpt=safe_excerpt,
        repair_attempts=list(repair_attempts),
        reverification_result=reverification_result,
        possible_causes=possible_causes,
        suggested_solutions=suggested_solutions,
        system_state_changed=system_state_changed,
    )
