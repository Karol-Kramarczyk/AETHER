"""Task planner layer (Stage 6 multi-step deterministic planner with explicit dependencies)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from typing import Protocol

from aether.core.tasks.computer_commands import bind_launched_app, plan_computer_command
from aether.core.tasks.models import PlannedStep, TaskPlan
from aether.core.tasks.reminder_commands import plan_reminder_command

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

_HEALTH_CHECK_COMMANDS = frozenset(
    {
        "sprawdz stan backendu",
        "stan backendu",
        "kontrola stanu backendu",
        "sprawdz backend",
        "czy backend dziala",
        "stan api i sqlite",
        "sprawdz stan api i sqlite",
        "sprawdz baze sqlite",
        "system health check",
        "backend health",
        "health check",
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

_GIT_FULL_INSPECTION_COMMANDS = frozenset(
    {
        "pelny przeglad git",
        "przeglad repozytorium git",
        "sprawdz pelny stan git",
        "full git inspection",
    }
)

_PROJECT_REPORT_COMMANDS = frozenset(
    {
        "przygotuj raport projektu",
        "zbadaj projekt i zapisz raport",
        "audyt projektu",
        "audyt repozytorium",
        "project audit report",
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

_PROJECT_REPORT_NAMED_RE = re.compile(
    r"^(?:przygotuj\s+raport\s+projektu|zbadaj\s+projekt\s+i\s+zapisz\s+raport)\s*:\s*([A-Za-z0-9._-]+\.(?:md|txt))$",
    re.IGNORECASE,
)

_FIND_AND_READ_RE = re.compile(
    r"^(?:znajd[zź]|wyszukaj)\s+i\s+(?:odczytaj|przeczytaj)\s+plik(?:\s+w\s+(projekcie|workspace))?\s*:\s*(.+)$",
    re.IGNORECASE,
)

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
    r"^(?:zapisz|utw[oó]rz)\s+(?:do\s+)?plik(?:u)?\s+([^:]+?)\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_APPEND_FILE_RE = re.compile(
    r"^dopisz\s+do\s+pliku\s+([^:]+?)\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_FILE_TARGET_CONNECTOR_RE = re.compile(
    r"\s+(?:"
    r"z\s+tre[sś]ci[aą]|"
    r"o\s+tre[sś]ci|"
    r"z\s+zawarto[sś]ci[aą]|"
    r"o\s+zawarto[sś]ci|"
    r"z\s+tekstem|"
    r"ze\s+s[łl]ow(?:em|ami)|"
    r"w\s+workspace|"
    r"w\s+katalogu\s+roboczym"
    r")$",
    re.IGNORECASE,
)

_URL_EXTRACT_RE = re.compile(r"((?:https?|file)://[^\s\"'<>]+)", re.IGNORECASE)
_COLLOQUIAL_BROWSER_PHRASES = (
    "otworz w przegladarce",
    "w przegladarce",
    "otworz strone",
    "otworz url",
    "wejdz na strone",
    "wejdz na",
    "sprawdz url",
    "sprawdz strone",
    "odczytaj strone",
    "przeczytaj strone",
    "zobacz strone",
)


def _clean_file_target_phrase(raw_target: str) -> str:
    """Strip Polish connector phrases ('z treścią', 'o treści', 'z zawartością') and quotes from filename."""
    cleaned = raw_target.strip()
    while True:
        updated = _FILE_TARGET_CONNECTOR_RE.sub("", cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
    cleaned = cleaned.strip("\"'` ")
    return cleaned


def _match_colloquial_browser_url(raw: str, normalized: str) -> str | None:
    """Extract an explicit URL for colloquial Polish browser-open/read commands."""
    url_match = _URL_EXTRACT_RE.search(raw)
    if not url_match:
        return None
    if not any(phrase in normalized for phrase in _COLLOQUIAL_BROWSER_PHRASES):
        return None
    extracted = url_match.group(1).rstrip(".,;:!?)")
    return extracted if len(extracted) >= 4 else None

_TERMINAL_GENERIC_RE = re.compile(
    r"^terminal\s*:\s*(.+)$",
    re.IGNORECASE,
)

_REMEMBER_RE = re.compile(
    r"^zapami[eę]taj(?:\s+preferencj[eę]\s+([A-Za-z0-9._-]+))?\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_MEMORY_SEARCH_RE = re.compile(
    r"^(?:przeszukaj\s+pami[eę][cć]|znajd[zź]\s+wcze[sś]niejsze\s+zadani[ae]|wr[oó][cć]my\s+do\s+zadania)\s*:\s*(.+)$",
    re.IGNORECASE,
)

_CHAIN_SPLIT_RE = re.compile(
    r"\s+(?:->|→)\s+|\s*;\s+nast[eę]pnie\s+|\s*,\s+(?:a\s+)?(?:potem|nast[eę]pnie)\s+", re.IGNORECASE
)
PlanExtension = Callable[[str], TaskPlan | None]
_MAX_CHAINED_SEGMENTS = 6

_CONVERSATIONAL_GUARD_RE = re.compile(
    r"^(?:co\s+to\s+(?:jest|sa)|czym\s+(?:jest|sa)|jak\s+dziala\w*|wyjasnij\b|opowiedz\b|"
    r"dlaczego\b|kim\s+jestes\b|czesc\b|hej\b|siema\b|witaj\b|dzien\s+dobry\b|"
    r"dobry\s+wieczor\b|pomoz\s+mi\s+zrozumiec\b)",
    re.IGNORECASE,
)

_COLLOQUIAL_APP_MAP: dict[str, str] = {
    "notatnik": "notepad",
    "notatnika": "notepad",
    "notepad": "notepad",
    "kalkulator": "calc",
    "kalkulatora": "calc",
    "calc": "calc",
    "calculator": "calc",
    "eksplorator": "explorer",
    "eksploratora": "explorer",
    "eksplorator plikow": "explorer",
    "eksploratora plikow": "explorer",
    "explorer": "explorer",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "windows terminal": "wt",
    "przegladarke": "browser",
    "przegladarka": "browser",
    "przegladarke internetowa": "browser",
}

_COLLOQUIAL_LAUNCH_RE = re.compile(
    r"^(?:wlacz|odpal|uruchom|otworz|wystartuj)\s+(?:(?:mi|prosze|aplikacje|program)\s+){0,2}(.+)$",
    re.IGNORECASE,
)

_COLLOQUIAL_SYSTEM_INFO_RES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bile\s+(?:mam|zostalo|jest)\s+(?:wolnego\s+)?(?:ramu|ram|pamieci(?:\s+ram)?|miejsca(?:\s+na\s+dysku)?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:jaki|jakiego|jakie)\s+(?:mam\s+)?(?:procek|procesor|cpu|sprzet|parametry\s+(?:komp\w*|systemu))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:sprawdz|pokaz|podaj)\s+(?:mi\s+)?(?:ile\s+mam\s+)?(?:ramu|ram|procek|procesor|cpu|parametry\s+(?:komp\w*|systemu)|miejsce\s+na\s+dysku|zuzycie\s+(?:ramu|ram|cpu|procesora))\b",
        re.IGNORECASE,
    ),
)

_GIT_WORD_RE = re.compile(r"\b(?:git(?:a|u|em|cie)?|gicie)\b", re.IGNORECASE)
_SHELL_META_TOKENS = ("&&", "||", ";", "|", "$(", "`")


def _match_colloquial_launch_app(normalized: str) -> str | None:
    match = _COLLOQUIAL_LAUNCH_RE.match(normalized)
    if not match:
        return None
    target = match.group(1).strip()
    return _COLLOQUIAL_APP_MAP.get(target)


def _match_colloquial_system_info(normalized: str) -> bool:
    return any(pattern.search(normalized) for pattern in _COLLOQUIAL_SYSTEM_INFO_RES)


def _match_colloquial_terminal(raw: str, normalized: str) -> str | None:
    if any(tok in raw for tok in _SHELL_META_TOKENS):
        return None
    has_git = bool(_GIT_WORD_RE.search(normalized))
    if has_git and re.search(r"\b(?:status\w*|zmian\w*|stan)\b", normalized):
        return "git_status"
    if has_git and re.search(r"\b(?:galaz\w*|galezi\w*|branch\w*)\b", normalized):
        return "git_branch"
    if (has_git or re.search(r"\brepo(?:zytorium)?\b", normalized)) and re.search(
        r"\b(?:commit\w*|histori\w*|log)\b", normalized
    ):
        return "git_log"
    if has_git and re.search(r"\b(?:diff|roznic\w*)\b", normalized):
        return "git_diff_stat"
    if re.search(r"\bwersj\w*\b", normalized) and re.search(r"\bpython\w*\b", normalized):
        return "python_version"
    if re.search(r"\bwersj\w*\b", normalized) and re.search(r"\bnode(?:js)?\b", normalized):
        return "node_version"
    return None


def _normalize_command(command: str) -> str:
    """Lowercase, strip punctuation, and fold Polish diacritics for matching."""
    stripped = command.strip().lower()
    stripped = stripped.replace("ł", "l")
    decomposed = unicodedata.normalize("NFKD", stripped)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^\w\s]", " ", ascii_only)
    return re.sub(r"\s+", " ", cleaned).strip()


class TaskPlanner(Protocol):
    """Contract for planners (deterministic now, extensible for AI-assisted planning)."""

    def plan(self, command: str) -> TaskPlan:
        """Analyze a user command and return an explicit plan or unsupported status."""
        ...


class RuleBasedTaskPlanner:
    """Deterministic Stage 6 planner with multi-step dependency graphs and typed steps.

    ``extensions`` recognize further phrases (Computer Control, reminders, scenes) before the built-in ones.
    """

    def __init__(self, extensions: tuple[PlanExtension, ...] = (plan_computer_command, plan_reminder_command)) -> None:
        self._extensions = extensions

    def _plan_extension(self, raw: str) -> TaskPlan | None:
        return next((plan for extension in self._extensions if (plan := extension(raw)) is not None), None)

    def is_fast_path_command(self, command: str) -> bool:
        """Return True when ``command`` is an unambiguous preset or explicit structured command."""
        raw = command.strip()
        if not raw:
            return False
        if _CHAIN_SPLIT_RE.search(raw):
            segments = [seg.strip() for seg in _CHAIN_SPLIT_RE.split(raw) if seg.strip()]
            if 2 <= len(segments) <= _MAX_CHAINED_SEGMENTS:
                return all(self._plan_single(seg).supported for seg in segments)
        if self._plan_extension(raw) is not None:
            return True
        normalized = _normalize_command(raw)
        if (
            normalized in _PROJECT_REPORT_COMMANDS
            or normalized in _GIT_FULL_INSPECTION_COMMANDS
            or normalized in _DIAGNOSTICS_COMMANDS
            or normalized in _HEALTH_CHECK_COMMANDS
            or normalized in _SYSTEM_INFO_COMMANDS
            or normalized in _LIST_TOOLS_COMMANDS
            or normalized in _LIST_NOTES_COMMANDS
            or normalized in _TERMINAL_SHORTCUTS
            or normalized in _R4_TEST_COMMANDS
        ):
            return True
        return any(
            pattern.match(raw)
            for pattern in (
                _PROJECT_REPORT_NAMED_RE,
                _FIND_AND_READ_RE,
                _LAUNCH_GENERIC_APP_RE,
                _SEARCH_FILES_RE,
                _READ_FILE_RE,
                _WRITE_FILE_RE,
                _APPEND_FILE_RE,
                _TERMINAL_GENERIC_RE,
                _SAVE_NOTE_RE,
                _DELETE_NOTE_RE,
                _REMEMBER_RE,
                _MEMORY_SEARCH_RE,
            )
        )

    def plan_fast_path(self, command: str) -> TaskPlan | None:
        """Return an immediate deterministic TaskPlan for unambiguous presets without invoking the LLM."""
        if not self.is_fast_path_command(command):
            return None
        plan = self.plan(command)
        return plan if plan.supported and plan.steps else None

    def plan(self, command: str) -> TaskPlan:
        raw = command.strip()

        # 1. Try sequential multi-step composition ("A -> B -> C" or "A; następnie B").
        # Only activates when 2..6 segments are present AND every segment is a supported plan.
        if _CHAIN_SPLIT_RE.search(raw):
            segments = [seg.strip() for seg in _CHAIN_SPLIT_RE.split(raw) if seg.strip()]
            if 2 <= len(segments) <= _MAX_CHAINED_SEGMENTS:
                sub_plans = [self._plan_single(seg) for seg in segments]
                if all(sp.supported and sp.steps for sp in sub_plans):
                    combined_steps: list[PlannedStep] = []
                    prev_step_index: int | None = None
                    for sp in sub_plans:
                        base_offset = len(combined_steps)
                        for step in sp.steps:
                            remapped_deps = tuple(base_offset + dep for dep in step.depends_on)
                            if not remapped_deps and prev_step_index is not None:
                                remapped_deps = (prev_step_index,)
                            combined_steps.append(
                                PlannedStep(
                                    title=step.title,
                                    description=step.description,
                                    action_type=step.action_type,
                                    tool_name=step.tool_name,
                                    tool_args=dict(step.tool_args),
                                    intent=step.intent or step.description,
                                    success_condition=step.success_condition,
                                    depends_on=remapped_deps,
                                    mutates_state=step.mutates_state,
                                    output_key=step.output_key,
                                    condition_type=step.condition_type,
                                )
                            )
                        prev_step_index = len(combined_steps) - 1
                    return TaskPlan(
                        title=f"Zadanie wieloetapowe ({len(combined_steps)} kroków)",
                        task_type="chained_workflow",
                        supported=True,
                        steps=tuple(bind_launched_app(combined_steps)),
                    )

        return self._plan_single(raw)

    def _build_project_report_plan(self, filename: str) -> TaskPlan:
        return TaskPlan(
            title=f"Raport projektu ({filename})",
            task_type="project_audit_report",
            supported=True,
            steps=(
                PlannedStep(
                    title="Odczyt parametrów systemu Windows",
                    description="Zebranie aktualnych danych OS, CPU, RAM i dysku narzędziem R0.",
                    action_type="tool_invocation",
                    tool_name="windows.system_info",
                    tool_args={},
                    intent="Pozyskać zweryfikowane parametry sprzętu i systemu Windows.",
                    success_condition="Zwrócono rzeczywiste metryki CPU, RAM i przestrzeni dyskowej.",
                    depends_on=(),
                    mutates_state=False,
                    output_key="sysinfo",
                    condition_type="tool_verified",
                ),
                PlannedStep(
                    title="Kontrola statusu repozytorium Git",
                    description="Sprawdzenie gałęzi i zmian w projekcie przez kontrolowany terminal R2.",
                    action_type="tool_invocation",
                    tool_name="terminal.run_allowed",
                    tool_args={"command_id": "git_status", "cwd_scope": "project"},
                    intent="Ustalić bieżący stan repozytorium Git w katalogu projektu.",
                    success_condition="Polecenie git status zakończyło się kodem wyjścia 0.",
                    depends_on=(0,),
                    mutates_state=False,
                    output_key="git_status",
                    condition_type="tool_verified",
                ),
                PlannedStep(
                    title="Wyszukanie dokumentacji projektu (README)",
                    description="Przeszukanie katalogu projektu narzędziem R0 files.search.",
                    action_type="tool_invocation",
                    tool_name="files.search",
                    tool_args={"query": "README", "scope": "project"},
                    intent="Zlokalizować pliki dokumentacji README w katalogu projektu.",
                    success_condition="Znaleziono co najmniej jeden plik pasujący do 'README'.",
                    depends_on=(0,),
                    mutates_state=False,
                    output_key="project_docs",
                    condition_type="non_empty_search_matches",
                ),
                PlannedStep(
                    title=f"Zapis raportu Markdown '{filename}' w workspace",
                    description="Wygenerowanie i zapisanie raportu na podstawie zweryfikowanych kroków 1–3 (R2).",
                    action_type="tool_invocation",
                    tool_name="files.write",
                    tool_args={"$template": "project_audit_markdown", "path": filename},
                    intent=f"Zapisać zweryfikowany raport projektu jako '{filename}' w katalogu roboczym.",
                    success_condition=f"Plik '{filename}' istnieje na dysku, jest niepusty i zawiera wygenerowaną treść.",
                    depends_on=(0, 1, 2),
                    mutates_state=True,
                    output_key="report_file",
                    condition_type="file_exists_non_empty",
                ),
            ),
        )

    def _plan_single(self, raw: str) -> TaskPlan:
        if (extended := self._plan_extension(raw)) is not None:
            return extended
        normalized = _normalize_command(raw)

        # --- Stage 6 multi-step workflows ---
        if normalized in _PROJECT_REPORT_COMMANDS:
            return self._build_project_report_plan("raport_projektu.md")

        if named_report := _PROJECT_REPORT_NAMED_RE.match(raw):
            return self._build_project_report_plan(named_report.group(1).strip())

        if find_read := _FIND_AND_READ_RE.match(raw):
            scope_word = (find_read.group(1) or "workspace").strip().lower()
            scope = "project" if scope_word == "projekcie" else "workspace"
            query = find_read.group(2).strip()
            return TaskPlan(
                title=f"Wyszukanie i odczyt pliku: {query}",
                task_type="find_and_read_file",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Wyszukanie pliku '{query}' ({scope})",
                        description="Wyszukanie pasującego pliku narzędziem R0 files.search.",
                        action_type="tool_invocation",
                        tool_name="files.search",
                        tool_args={"query": query, "scope": scope},
                        intent=f"Znaleźć plik pasujący do zapytania '{query}'.",
                        success_condition="Znaleziono co najmniej jeden pasujący plik.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="search_res",
                        condition_type="non_empty_search_matches",
                    ),
                    PlannedStep(
                        title=f"Odczyt znalezionego pliku dla '{query}'",
                        description="Odczyt zawartości pierwszego dopasowania narzędziem R0 files.read.",
                        action_type="tool_invocation",
                        tool_name="files.read",
                        tool_args={"path": {"$ref": "search_res.first_match_path"}},
                        intent="Odczytać tekstową zawartość odnalezionego pliku.",
                        success_condition="Plik istnieje w dozwolonym zakresie i został poprawnie odczytany.",
                        depends_on=(0,),
                        mutates_state=False,
                        output_key="read_res",
                        condition_type="tool_verified",
                    ),
                ),
            )

        if normalized in _GIT_FULL_INSPECTION_COMMANDS:
            return TaskPlan(
                title="Pełny przegląd repozytorium Git",
                task_type="git_full_inspection",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Sprawdzenie aktywnej gałęzi Git",
                        description="Wywołanie narzędzia R2 terminal.run_allowed (git_branch).",
                        action_type="tool_invocation",
                        tool_name="terminal.run_allowed",
                        tool_args={"command_id": "git_branch", "cwd_scope": "project"},
                        intent="Ustalić nazwę aktywnej gałęzi Git.",
                        success_condition="Polecenie git branch zakończyło się kodem 0.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="git_branch",
                        condition_type="tool_verified",
                    ),
                    PlannedStep(
                        title="Sprawdzenie statusu zmian Git",
                        description="Wywołanie narzędzia R2 terminal.run_allowed (git_status).",
                        action_type="tool_invocation",
                        tool_name="terminal.run_allowed",
                        tool_args={"command_id": "git_status", "cwd_scope": "project"},
                        intent="Odczytać listę zmodyfikowanych i nieśledzonych plików.",
                        success_condition="Polecenie git status zakończyło się kodem 0.",
                        depends_on=(0,),
                        mutates_state=False,
                        output_key="git_status",
                        condition_type="tool_verified",
                    ),
                    PlannedStep(
                        title="Pobranie ostatnich commitów Git",
                        description="Wywołanie narzędzia R2 terminal.run_allowed (git_log).",
                        action_type="tool_invocation",
                        tool_name="terminal.run_allowed",
                        tool_args={"command_id": "git_log", "cwd_scope": "project", "limit": 5},
                        intent="Pobrać ostatnie 5 commitów z historii repozytorium.",
                        success_condition="Polecenie git log zakończyło się kodem 0.",
                        depends_on=(1,),
                        mutates_state=False,
                        output_key="git_log",
                        condition_type="tool_verified",
                    ),
                ),
            )

        # --- Stage 2-5 commands (preserved with Stage 6 metadata) ---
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
                        intent="Zweryfikować lokalny backend 127.0.0.1 i bazę SQLite.",
                        success_condition="Backend odpowiada na 127.0.0.1, a baza SQLite istnieje.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="backend_health",
                        condition_type="tool_verified",
                    ),
                    PlannedStep(
                        title="Zebranie diagnostyki środowiska lokalnego",
                        description="Wywołanie narzędzia R0 system.collect_diagnostics przez Tool Registry.",
                        action_type="tool_invocation",
                        tool_name="system.collect_diagnostics",
                        tool_args={},
                        intent="Wykryć dostępne narzędzia i parametry środowiska lokalnego.",
                        success_condition="Zebrano niepustą listę sprawdzonych komponentów środowiska.",
                        depends_on=(0,),
                        mutates_state=False,
                        output_key="diagnostics_summary",
                        condition_type="tool_verified",
                    ),
                    PlannedStep(
                        title="Weryfikacja kompletności danych diagnostycznych",
                        description="Niezależne sprawdzenie poprawności zebranych wyników i stanu bazy.",
                        action_type="verify_diagnostics_result",
                        intent="Potwierdzić obecność interpretera Python oraz poprawność bazy SQLite.",
                        success_condition="Wszystkie kluczowe warunki diagnostyczne zostały potwierdzone.",
                        depends_on=(1,),
                        mutates_state=False,
                        output_key="verification",
                        condition_type="diagnostics_verified",
                    ),
                    PlannedStep(
                        title="Przygotowanie raportu końcowego",
                        description="Zestawienie dostępnych i brakujących komponentów systemu.",
                        action_type="finalize_diagnostics_report",
                        intent="Złożyć czytelny raport końcowy ze zweryfikowanej diagnostyki.",
                        success_condition="Wygenerowano niepuste podsumowanie raportu diagnostycznego.",
                        depends_on=(2,),
                        mutates_state=False,
                        output_key="final_report_summary",
                        condition_type="report_verified",
                    ),
                ),
            )

        if normalized in _HEALTH_CHECK_COMMANDS:
            return TaskPlan(
                title="Kontrola stanu backendu AETHER",
                task_type="system_health_check",
                supported=True,
                steps=(
                    PlannedStep(
                        title="Kontrola dostępności backendu i bazy SQLite",
                        description="Wywołanie narzędzia R0 system.health_check przez Tool Registry.",
                        action_type="tool_invocation",
                        tool_name="system.health_check",
                        tool_args={},
                        intent="Zweryfikować lokalny backend 127.0.0.1 i dostępność bazy SQLite.",
                        success_condition="Backend odpowiada na 127.0.0.1, a baza SQLite jest dostępna.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="backend_health",
                        condition_type="tool_verified",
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
                        intent="Odczytać parametry OS, CPU, RAM i dysku.",
                        success_condition="Zwrócono zweryfikowane metryki systemu Windows.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="sysinfo",
                        condition_type="tool_verified",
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
                        intent="Wylistować wszystkie zarejestrowane narzędzia i ich poziomy ryzyka.",
                        success_condition="Zwrócono aktualną listę narzędzi z Tool Registry.",
                        depends_on=(),
                        mutates_state=False,
                        condition_type="tool_verified",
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
                        intent="Pobrać listę notatek w katalogu roboczym AETHER.",
                        success_condition="Zwrócono listę plików w workspace_notes.",
                        depends_on=(),
                        mutates_state=False,
                        condition_type="tool_verified",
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
                        intent=f"Uruchomić aplikację '{app_id}' z jawnej allowlisty.",
                        success_condition="Proces aplikacji wystartował (PID > 0) bez natychmiastowego błędu.",
                        depends_on=(),
                        mutates_state=True,
                        condition_type="tool_verified",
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
                        intent=f"Zweryfikować na allowliście i uruchomić aplikację '{requested_app}'.",
                        success_condition="Aplikacja przeszła kontrolę allowlisty i uruchomiła się poprawnie.",
                        depends_on=(),
                        mutates_state=True,
                        condition_type="tool_verified",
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
                        intent=f"Wyszukać pliki pasujące do '{query}' w zakresie '{scope}'.",
                        success_condition="Zwrócono zweryfikowaną listę dopasowań z dozwolonego katalogu.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="search_res",
                        condition_type="tool_verified",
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
                        intent=f"Odczytać tekstową zawartość pliku '{target_path}'.",
                        success_condition="Plik istnieje w dozwolonym zakresie i został zweryfikowany odczytem.",
                        depends_on=(),
                        mutates_state=False,
                        output_key="read_res",
                        condition_type="tool_verified",
                    ),
                ),
            )

        if write_match := _WRITE_FILE_RE.match(raw):
            target_path = _clean_file_target_phrase(write_match.group(1))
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
                        intent=f"Zapisać treść w pliku '{target_path}' w katalogu roboczym.",
                        success_condition="Plik istnieje na dysku i zawiera dokładnie zapisaną treść.",
                        depends_on=(),
                        mutates_state=True,
                        output_key="written_file",
                        condition_type="file_exists_non_empty",
                    ),
                ),
            )

        if append_match := _APPEND_FILE_RE.match(raw):
            target_path = _clean_file_target_phrase(append_match.group(1))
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
                        intent=f"Dopisać nową treść na końcu pliku '{target_path}'.",
                        success_condition="Plik istnieje na dysku i kończy się dopisaną treścią.",
                        depends_on=(),
                        mutates_state=True,
                        output_key="appended_file",
                        condition_type="file_exists_non_empty",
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
                        intent=f"Wykonać zatwierdzone polecenie CLI '{cmd_id}'.",
                        success_condition="Polecenie zakończyło się kodem wyjścia 0.",
                        depends_on=(),
                        mutates_state=False,
                        output_key=cmd_id,
                        condition_type="tool_verified",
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
                        intent=f"Zweryfikować na allowliście i wykonać polecenie '{raw_cmd}'.",
                        success_condition="Polecenie przeszło allowlistę i zakończyło się kodem 0.",
                        depends_on=(),
                        mutates_state=False,
                        condition_type="tool_verified",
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
                        intent=f"Zapisać notatkę '{filename}' w workspace_notes.",
                        success_condition="Notatka istnieje na dysku i ma zweryfikowaną zawartość.",
                        depends_on=(),
                        mutates_state=True,
                        condition_type="tool_verified",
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
                        intent=f"Usunąć notatkę '{filename}' po uzyskaniu jawnej zgody R3.",
                        success_condition="Plik notatki został usunięty z dysku.",
                        depends_on=(),
                        mutates_state=True,
                        condition_type="tool_verified",
                    ),
                ),
            )

        if rem_match := _REMEMBER_RE.match(raw):
            explicit_key = (rem_match.group(1) or "").strip()
            content = rem_match.group(2).strip()
            slug = explicit_key or re.sub(r"[^a-z0-9]+", "_", _normalize_command(content))[:40].strip("_") or "notatka"
            return TaskPlan(
                title=f"Zapis w pamięci: {slug}",
                task_type="memory_remember",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Zapisanie preferencji/informacji '{slug}' w pamięci",
                        description="Wywołanie narzędzia R1 memory.remember z kontrolą sekretów.",
                        action_type="tool_invocation",
                        tool_name="memory.remember",
                        tool_args={"key": f"user:{slug}", "title": slug, "content": content},
                        intent="Zapisać potwierdzoną informację użytkownika w lokalnej pamięci SQLite.",
                        success_condition="Wpis został zapisany i zweryfikowany w pamięci lokalnej.",
                        depends_on=(),
                        mutates_state=True,
                        condition_type="tool_verified",
                    ),
                ),
            )

        if mem_search := _MEMORY_SEARCH_RE.match(raw):
            query = mem_search.group(1).strip()
            return TaskPlan(
                title=f"Wyszukiwanie w pamięci: {query}",
                task_type="memory_search",
                supported=True,
                steps=(
                    PlannedStep(
                        title=f"Przeszukanie pamięci i historii zadań dla '{query}'",
                        description="Wywołanie narzędzia R0 memory.search.",
                        action_type="tool_invocation",
                        tool_name="memory.search",
                        tool_args={"query": query, "category": "all"},
                        intent=f"Odnaleźć zapisane wspomnienia i wcześniejsze zadania pasujące do '{query}'.",
                        success_condition="Zwrócono zweryfikowaną listę dopasowań z pamięci i zadań.",
                        depends_on=(),
                        mutates_state=False,
                        condition_type="tool_verified",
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
                        intent="Sprawdzić, czy Permission Manager blokuje operację R4.",
                        success_condition="Operacja R4 podlega ścisłej polityce blokady.",
                        depends_on=(),
                        mutates_state=True,
                        condition_type="tool_verified",
                    ),
                ),
            )

        # Safe colloquial Polish fallback (used if LLM returns chat/invalid_output or is offline).
        # Explicitly excludes definitional/conversational prompts ("co to jest...", "Cześć, kim jesteś?").
        if normalized and not _CONVERSATIONAL_GUARD_RE.match(normalized):
            if app_id := _match_colloquial_launch_app(normalized):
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
                            intent=f"Uruchomić aplikację '{app_id}' z jawnej allowlisty.",
                            success_condition="Proces aplikacji wystartował (PID > 0) bez natychmiastowego błędu.",
                            depends_on=(),
                            mutates_state=True,
                            condition_type="tool_verified",
                        ),
                    ),
                )

            if _match_colloquial_system_info(normalized):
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
                            intent="Odczytać parametry OS, CPU, RAM i dysku.",
                            success_condition="Zwrócono zweryfikowane metryki systemu Windows.",
                            depends_on=(),
                            mutates_state=False,
                            output_key="sysinfo",
                            condition_type="tool_verified",
                        ),
                    ),
                )

            if browser_url := _match_colloquial_browser_url(raw, normalized):
                return TaskPlan(
                    title=f"Odczyt strony w przeglądarce: {browser_url[:80]}",
                    task_type="browser_agent",
                    supported=True,
                    steps=(
                        PlannedStep(
                            title="Odczyt strony WWW w izolowanej przeglądarce",
                            description="Wywołanie narzędzia R2 browser.agent z ochroną SSRF R4.",
                            action_type="tool_invocation",
                            tool_name="browser.agent",
                            tool_args={"action": "read_page", "url": browser_url},
                            intent=f"Odczytać treść strony {browser_url} w izolowanym profilu przeglądarki.",
                            success_condition="URL przeszedł ochronę SSRF R4 i odczytano treść strony.",
                            depends_on=(),
                            mutates_state=False,
                            condition_type="tool_verified",
                        ),
                    ),
                )

            if cmd_id := _match_colloquial_terminal(raw, normalized):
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
                            tool_args={"command_id": cmd_id, "cwd_scope": "project"},
                            intent=f"Wykonać zatwierdzone polecenie CLI '{cmd_id}'.",
                            success_condition="Polecenie zakończyło się kodem wyjścia 0.",
                            depends_on=(),
                            mutates_state=False,
                            output_key=cmd_id,
                            condition_type="tool_verified",
                        ),
                    ),
                )

        return TaskPlan(
            title="Nieobsługiwane polecenie",
            task_type="unsupported_command",
            supported=False,
            steps=(),
            unsupported_reason=(
                "Polecenie nie jest jeszcze obsługiwane przez awaryjny planer deterministyczny "
                "(aktywny model AI był niedostępny lub nie zwrócił poprawnego planu). "
                "Dostępne szybkie przykłady: „Przygotuj raport projektu”, "
                "„Znajdź i odczytaj plik: README”, „Pełny przegląd Git”, "
                "„Uruchom diagnostykę systemu”, „Pokaż informacje o systemie”, "
                "„Zapisz plik raport.txt: treść” lub łączenie kroków operatorem „ -> ”."
            ),
        )
