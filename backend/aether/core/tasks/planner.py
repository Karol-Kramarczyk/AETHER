"""Task planner layer (Stage 5 deterministic tool-backed planner, extensible for AI Engine)."""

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

_SYSTEM_INFO_COMMANDS = frozenset(
    {
        "pokaz informacje o systemie",
        "informacje o systemie",
        "parametry systemu",
        "zasoby systemu",
        "system info",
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

_LAUNCH_APP_ALIASES: dict[str, str] = {
    "uruchom notatnik": "notepad",
    "otworz notatnik": "notepad",
    "uruchom notepad": "notepad",
    "otworz notepad": "notepad",
    "uruchom kalkulator": "calc",
    "otworz kalkulator": "calc",
    "uruchom calc": "calc",
    "otworz calc": "calc",
    "uruchom eksplorator": "explorer",
    "otworz eksplorator": "explorer",
    "otworz eksplorator plikow": "explorer",
    "uruchom eksplorator plikow": "explorer",
    "uruchom vs code": "code",
    "otworz vs code": "code",
    "uruchom vscode": "code",
    "uruchom windows terminal": "wt",
    "otworz windows terminal": "wt",
}

_TERMINAL_SHORTCUTS: dict[str, str] = {
    "sprawdz status git": "git_status",
    "status git": "git_status",
    "terminal git status": "git_status",
    "pokaz ostatnie commity git": "git_log",
    "historia git": "git_log",
    "terminal git log": "git_log",
    "sprawdz galaz git": "git_branch",
    "galaz git": "git_branch",
    "terminal git branch": "git_branch",
    "terminal git diff": "git_diff_stat",
    "sprawdz wersje pythona": "python_version",
    "terminal python version": "python_version",
    "sprawdz wersje node": "node_version",
    "terminal node version": "node_version",
}

_SAVE_NOTE_RE = re.compile(
    r"^(?:zapisz|utw[oó]rz)\s+notatk[eę](?:\s+([A-Za-z0-9._-]+\.(?:txt|md)))?\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_DELETE_NOTE_RE = re.compile(
    r"^(?:usu[nń]|skasuj)\s+notatk[eę]\s*:\s*(.+)$",
    re.IGNORECASE,
)

_LAUNCH_GENERIC_APP_RE = re.compile(
    r"^(?:uruchom|otw[oó]rz)\s+aplikacj[eę]\s*:\s*(.+)$",
    re.IGNORECASE,
)

_SEARCH_FILES_RE = re.compile(
    r"^(?:wyszukaj|znajd[zź]|szukaj)\s+plik(?:i|[oó]w)(?:\s+w\s+(projekcie|workspace))?\s*:\s*(.+)$",
    re.IGNORECASE,
)

_READ_FILE_RE = re.compile(
    r"^(?:odczytaj|przeczytaj|poka[zż])\s+plik\s*:\s*(.+)$",
    re.IGNORECASE,
)

_WRITE_FILE_RE = re.compile(
    r"^(?:zapisz|utw[oó]rz)\s+plik\s+([^:]+?)\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_APPEND_FILE_RE = re.compile(
    r"^dopisz\s+do\s+pliku\s+([^:]+?)\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_TERMINAL_GENERIC_RE = re.compile(
    r"^terminal\s*:\s*(.+)$",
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
    """Deterministic Stage 5 planner routing commands to registered R0-R4 tools."""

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

        if normalized in _SYSTEM_INFO_COMMANDS:
            return TaskPlan(
                title="Informacje o systemie Windows",
                task_type="windows_system_info",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Odczyt parametrów systemu i zasobów",
                        description="Wywołanie narzędzia R0 windows.system_info.",
                        action_type="tool_invocation",
                        tool_name="windows.system_info",
                        tool_args={},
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

        if normalized in _LAUNCH_APP_ALIASES:
            app_id = _LAUNCH_APP_ALIASES[normalized]
            return TaskPlan(
                title=f"Uruchomienie aplikacji: {app_id}",
                task_type="windows_launch_app",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Uruchomienie zatwierdzonej aplikacji '{app_id}'",
                        description="Wywołanie narzędzia R1 windows.launch_app.",
                        action_type="tool_invocation",
                        tool_name="windows.launch_app",
                        tool_args={"app_id": app_id},
                    ),
                ),
            )

        if generic_app := _LAUNCH_GENERIC_APP_RE.match(raw):
            requested_app = generic_app.group(1).strip()
            return TaskPlan(
                title=f"Uruchomienie aplikacji: {requested_app}",
                task_type="windows_launch_app",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Weryfikacja i uruchomienie aplikacji '{requested_app}'",
                        description="Wywołanie narzędzia R1 windows.launch_app z kontrolą allowlisty.",
                        action_type="tool_invocation",
                        tool_name="windows.launch_app",
                        tool_args={"app_id": requested_app},
                    ),
                ),
            )

        if search_match := _SEARCH_FILES_RE.match(raw):
            scope_word = (search_match.group(1) or "workspace").strip().lower()
            scope = "project" if scope_word == "projekcie" else "workspace"
            query = search_match.group(2).strip()
            return TaskPlan(
                title=f"Wyszukiwanie plików: {query}",
                task_type="files_search",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Przeszukanie katalogu ({scope}) dla '{query}'",
                        description="Wywołanie narzędzia R0 files.search.",
                        action_type="tool_invocation",
                        tool_name="files.search",
                        tool_args={"query": query, "scope": scope},
                    ),
                ),
            )

        if read_match := _READ_FILE_RE.match(raw):
            target_path = read_match.group(1).strip()
            return TaskPlan(
                title=f"Odczyt pliku: {target_path}",
                task_type="files_read",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Odczyt pliku '{target_path}'",
                        description="Wywołanie narzędzia R0 files.read z kontrolą zakresu.",
                        action_type="tool_invocation",
                        tool_name="files.read",
                        tool_args={"path": target_path},
                    ),
                ),
            )

        if write_match := _WRITE_FILE_RE.match(raw):
            target_path = write_match.group(1).strip()
            content = write_match.group(2).strip()
            return TaskPlan(
                title=f"Zapis pliku: {target_path}",
                task_type="files_write",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Zapisanie pliku '{target_path}' w workspace",
                        description="Wywołanie narzędzia R2 files.write (zgoda lub sesja zaufana).",
                        action_type="tool_invocation",
                        tool_name="files.write",
                        tool_args={"path": target_path, "content": content, "mode": "overwrite"},
                    ),
                ),
            )

        if append_match := _APPEND_FILE_RE.match(raw):
            target_path = append_match.group(1).strip()
            content = append_match.group(2).strip()
            return TaskPlan(
                title=f"Dopisanie do pliku: {target_path}",
                task_type="files_write",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Dopisanie treści do pliku '{target_path}'",
                        description="Wywołanie narzędzia R2 files.write w trybie append.",
                        action_type="tool_invocation",
                        tool_name="files.write",
                        tool_args={"path": target_path, "content": content, "mode": "append"},
                    ),
                ),
            )

        if normalized in _TERMINAL_SHORTCUTS:
            cmd_id = _TERMINAL_SHORTCUTS[normalized]
            return TaskPlan(
                title=f"Terminal: {cmd_id}",
                task_type="terminal_run",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Wykonanie kontrolowanego polecenia '{cmd_id}'",
                        description="Wywołanie narzędzia R2 terminal.run_allowed bez powłoki shell.",
                        action_type="tool_invocation",
                        tool_name="terminal.run_allowed",
                        tool_args={"command_id": cmd_id},
                    ),
                ),
            )

        if term_match := _TERMINAL_GENERIC_RE.match(raw):
            raw_cmd = term_match.group(1).strip()
            mapped = _TERMINAL_SHORTCUTS.get(f"terminal {_normalize_command(raw_cmd)}", raw_cmd)
            return TaskPlan(
                title=f"Terminal: {raw_cmd}",
                task_type="terminal_run",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Weryfikacja i wykonanie polecenia '{raw_cmd}'",
                        description="Wywołanie narzędzia R2 terminal.run_allowed z kontrolą allowlisty.",
                        action_type="tool_invocation",
                        tool_name="terminal.run_allowed",
                        tool_args={"command_id": mapped},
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
                "Polecenie nie jest jeszcze obsługiwane w Etapie 5. Dostępne przykłady: "
                "„Uruchom diagnostykę systemu”, „Pokaż informacje o systemie”, "
                "„Uruchom Notatnik”, „Wyszukaj pliki w projekcie: README”, "
                "„Odczytaj plik: ...”, „Zapisz plik raport.txt: treść”, „Sprawdź status Git”."
            ),
        )
