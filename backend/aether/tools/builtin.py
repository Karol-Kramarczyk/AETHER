"""Built-in Stage 4 tools covering R0-R4 strictly within safe local boundaries."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether import __version__
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)
from aether.browser.tool import build_browser_tools
from aether.computer.tools import build_computer_tools
from aether.core.memory.playbooks import build_playbook_tools
from aether.plugins.factory import build_plugin_factory_tools
from aether.sandbox.tool import build_sandbox_tools
from aether.core.brief import build_brief_tool
from aether.core.briefing import build_briefing_tool
from aether.core.dev_operator import build_dev_tools
from aether.core.environment import build_environment_tool
from aether.core.knowledge import build_knowledge_tool
from aether.core.watchers import build_watch_tool
from aether.core.workspaces import build_workspace_tool
from aether.core.vault import build_vault_tools
from aether.tools.daily import build_daily_tools
from aether.tools.deep_windows import build_deep_windows_tools
from aether.tools.pc import build_pc_tools
from aether.tools.registry import ToolRegistry
from aether.tools.ui_automation import build_ui_automation_tools
from aether.tools.windows_control import build_windows_control_tools

_SAFE_NOTE_FILENAME = re.compile(r"^[A-Za-z0-9._-]{1,64}\.(txt|md)$")


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SaveNoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(
        ...,
        min_length=5,
        max_length=68,
        description="Nazwa pliku notatki (.txt lub .md) bez ścieżek, np. 'zakupy.txt'.",
    )
    content: str = Field(
        ...,
        min_length=1,
        max_length=10000,
        description="Treść notatki do zapisania.",
    )


class DeleteNoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(
        ...,
        min_length=5,
        max_length=68,
        description="Nazwa pliku notatki (.txt lub .md) do trwałego usunięcia.",
    )


class ElevatedMaintenanceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Nazwa krytycznej operacji administracyjnej (blokowana domyślnie).",
    )


class MemorySearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Fraza wyszukiwania w pamięci i historii wcześniejszych zadań.",
    )
    category: str = Field(
        default="all",
        pattern=r"^(all|user|project|system|tasks)$",
        description="Kategoria pamięci: all, user, project, system lub tasks.",
    )


class MemoryRememberArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="Krótki identyfikator wpisu pamięci, np. 'user:edytor'.",
    )
    title: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Czytelny tytuł zapamiętywanej preferencji lub informacji.",
    )
    content: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Treść preferencji lub faktu użytkownika (bez haseł i tokenów).",
    )


class VisionAnalyzeScreenArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["general", "explain_error", "ocr_only"] = Field(
        default="general",
        description="Tryb analizy ekranu: general, explain_error lub ocr_only.",
    )
    prompt: str = Field(
        default="",
        max_length=1000,
        description="Opcjonalne pytanie użytkownika dotyczące widocznej treści na ekranie.",
    )
    target: Literal["screen", "active_window"] = Field(
        default="screen",
        description="Zakres zrzutu: 'screen' (główny monitor) lub 'active_window' (aktywne okno).",
    )
    save_screenshot: bool = Field(
        default=False,
        description="Musi pozostać false dla narzędzia vision.analyze_screen (brak cichego zapisu zrzutu na dysk).",
    )
    region_ref: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{32}$", description="Obszar zaznaczony wcześniej myszą."
    )


def _always_available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return True, None


def _resolve_note_path(filename: str, notes_dir: Path) -> Path | None:
    """Resolve a filename strictly inside workspace_notes_dir, blocking traversal."""
    if not _SAFE_NOTE_FILENAME.match(filename) or ".." in filename or "/" in filename or "\\" in filename:
        return None
    root = notes_dir.resolve()
    candidate = (root / filename).resolve()
    if not candidate.is_relative_to(root):
        return None
    return candidate


# --- R0: system.health_check ---
def _health_scope(_args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    return ScopeAssessment(
        allowed=ctx.host == "127.0.0.1",
        scope_path="system:local-backend",
        target_resources=(f"{ctx.host}:{ctx.port}", "SQLite"),
        expected_effect="Odczyt stanu lokalnego backendu i bazy SQLite bez zmian w systemie.",
        denial_reason=None if ctx.host == "127.0.0.1" else f"Niedozwolony host: {ctx.host}",
    )


def _health_handler(_args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    diag = ctx.diagnostics_provider()
    db_info = diag.get("database", {})
    db_ok = bool(db_info.get("exists"))
    sqlite_ver = db_info.get("sqlite_version")
    return {
        "status": "ok" if db_ok else "degraded",
        "backend_version": __version__,
        "host": ctx.host,
        "port": ctx.port,
        "database_exists": db_ok,
        "sqlite_version": sqlite_ver,
        "summary": (
            f"Backend AETHER v{__version__} działa na {ctx.host}:{ctx.port}; "
            f"baza SQLite ({sqlite_ver or 'OK'}) jest dostępna."
            if db_ok
            else f"Backend AETHER v{__version__} działa na {ctx.host}:{ctx.port}, ale baza SQLite jest niedostępna."
        ),
    }


def _health_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if not output.get("database_exists"):
        return VerificationOutcome(False, "Lokalna baza danych SQLite nie jest dostępna.")
    if output.get("host") != "127.0.0.1":
        return VerificationOutcome(False, "Backend nie nasłuchuje na 127.0.0.1.")
    return VerificationOutcome(True, "Stan backendu i bazy SQLite zweryfikowany.")


# --- R0: system.collect_diagnostics ---
def _diag_scope(_args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return ScopeAssessment(
        allowed=True,
        scope_path="system:diagnostics",
        target_resources=("Python", "Git", "Node.js", "GPU", "WebView2"),
        expected_effect="Odczyt wersji narzędzi lokalnych i stanu sprzętu (tylko do odczytu).",
    )


def _diag_handler(_args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    return ctx.diagnostics_provider()


def _diag_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    tools = output.get("tools")
    if not isinstance(tools, list) or not tools:
        return VerificationOutcome(False, "Lista narzędzi diagnostycznych jest pusta.")
    py = next((t for t in tools if t.get("name") == "python"), None)
    if not py or not py.get("available"):
        return VerificationOutcome(False, "Nie potwierdzono aktywnego interpretera Python.")
    return VerificationOutcome(True, f"Zweryfikowano {len(tools)} pozycji diagnostycznych.")


# --- R0: tools.list_registered ---
def _list_tools_scope(_args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return ScopeAssessment(
        allowed=True,
        scope_path="aether:tool-registry",
        target_resources=("Tool Registry",),
        expected_effect="Odczyt listy zarejestrowanych narzędzi i ich poziomów ryzyka R0–R4.",
    )


def _list_tools_handler(_args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    tools = ctx.registry_summary_provider()
    names = [f"{t['name']} ({t['risk_level']})" for t in tools]
    return {
        "tools": tools,
        "count": len(tools),
        "summary": f"Zarejestrowane narzędzia ({len(tools)}): {', '.join(names)}.",
    }


def _list_tools_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if not isinstance(output.get("tools"), list) or output.get("count", 0) < 1:
        return VerificationOutcome(False, "Rejestr narzędzi zwrócił pustą listę.")
    return VerificationOutcome(True, "Lista narzędzi zweryfikowana.")


# --- R1: notes.list ---
def _notes_list_scope(_args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    root = str(ctx.workspace_notes_dir.resolve())
    return ScopeAssessment(
        allowed=True,
        scope_path=root,
        target_resources=(root,),
        expected_effect="Odczyt listy notatek w bezpiecznym katalogu roboczym AETHER (workspace_notes).",
    )


def _notes_list_handler(_args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    ctx.workspace_notes_dir.mkdir(parents=True, exist_ok=True)
    notes: list[dict[str, Any]] = []
    for path in sorted(ctx.workspace_notes_dir.iterdir()):
        if path.is_file() and _SAFE_NOTE_FILENAME.match(path.name):
            notes.append({"filename": path.name, "size_bytes": path.stat().st_size})
    names = ", ".join(n["filename"] for n in notes) if notes else "brak notatek"
    return {
        "directory": str(ctx.workspace_notes_dir.resolve()),
        "notes": notes,
        "count": len(notes),
        "summary": f"Notatki w katalogu roboczym AETHER ({len(notes)}): {names}.",
    }


def _notes_list_verifier(
    _args: BaseModel, output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    if not ctx.workspace_notes_dir.exists():
        return VerificationOutcome(False, "Katalog workspace_notes nie istnieje.")
    if not isinstance(output.get("notes"), list):
        return VerificationOutcome(False, "Niepoprawny format listy notatek.")
    return VerificationOutcome(True, "Lista notatek zweryfikowana.")


# --- R2: notes.save ---
def _notes_save_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, SaveNoteArgs)
    target = _resolve_note_path(args.filename, ctx.workspace_notes_dir)
    root = str(ctx.workspace_notes_dir.resolve())
    if target is None:
        return ScopeAssessment(
            allowed=False,
            scope_path=root,
            target_resources=(args.filename,),
            expected_effect="Zablokowana próba zapisu poza katalogiem workspace_notes.",
            denial_reason=(
                f"Nieprawidłowa nazwa pliku '{args.filename}'. "
                "Dozwolone są wyłącznie pliki .txt/.md bez ścieżek w katalogu workspace_notes."
            ),
        )
    return ScopeAssessment(
        allowed=True,
        scope_path=root,
        target_resources=(str(target),),
        expected_effect=f"Utworzenie lub nadpisanie pliku notatki '{args.filename}' w katalogu workspace_notes.",
    )


def _notes_save_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, SaveNoteArgs)
    target = _resolve_note_path(args.filename, ctx.workspace_notes_dir)
    if target is None:
        raise ToolExecutionError("Ścieżka docelowa wykracza poza katalog workspace_notes.")
    ctx.workspace_notes_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(args.content, encoding="utf-8")
    return {
        "filename": args.filename,
        "path": str(target),
        "bytes_written": len(args.content.encode("utf-8")),
        "summary": f"Zapisano notatkę '{args.filename}' w katalogu workspace_notes.",
    }


def _notes_save_verifier(
    args: BaseModel, _output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, SaveNoteArgs)
    target = _resolve_note_path(args.filename, ctx.workspace_notes_dir)
    if target is None or not target.is_file():
        return VerificationOutcome(False, f"Plik '{args.filename}' nie istnieje po zapisie.")
    actual = target.read_text(encoding="utf-8")
    if actual != args.content:
        return VerificationOutcome(False, "Zweryfikowana zawartość pliku nie zgadza się z zapisaną treścią.")
    return VerificationOutcome(True, "Zapis pliku potwierdzony odczytem z dysku.")


# --- R3: notes.delete ---
def _notes_delete_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, DeleteNoteArgs)
    target = _resolve_note_path(args.filename, ctx.workspace_notes_dir)
    root = str(ctx.workspace_notes_dir.resolve())
    if target is None:
        return ScopeAssessment(
            allowed=False,
            scope_path=root,
            target_resources=(args.filename,),
            expected_effect="Zablokowana próba usunięcia pliku poza katalogiem workspace_notes.",
            denial_reason=(
                f"Nieprawidłowa nazwa pliku '{args.filename}'. "
                "Usuwanie jest ograniczone wyłącznie do plików .txt/.md w workspace_notes."
            ),
        )
    return ScopeAssessment(
        allowed=True,
        scope_path=root,
        target_resources=(str(target),),
        expected_effect=f"Trwałe usunięcie pliku notatki '{args.filename}' z katalogu workspace_notes.",
    )


def _notes_delete_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, DeleteNoteArgs)
    target = _resolve_note_path(args.filename, ctx.workspace_notes_dir)
    if target is None:
        raise ToolExecutionError("Ścieżka docelowa wykracza poza katalog workspace_notes.")
    if not target.exists():
        raise ToolExecutionError(f"Plik notatki '{args.filename}' nie istnieje w katalogu workspace_notes.")
    target.unlink()
    return {
        "filename": args.filename,
        "path": str(target),
        "deleted": True,
        "summary": f"Usunięto notatkę '{args.filename}' z katalogu workspace_notes.",
    }


def _notes_delete_verifier(
    args: BaseModel, _output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, DeleteNoteArgs)
    target = _resolve_note_path(args.filename, ctx.workspace_notes_dir)
    if target is None:
        return VerificationOutcome(False, "Nieprawidłowa ścieżka weryfikacji.")
    if target.exists():
        return VerificationOutcome(False, f"Plik '{args.filename}' nadal istnieje na dysku po próbie usunięcia.")
    return VerificationOutcome(True, "Usunięcie pliku potwierdzone na dysku.")


# --- R4: system.elevated_maintenance (always blocked in default configuration) ---
def _r4_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, ElevatedMaintenanceArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path="system:admin",
        target_resources=(args.operation,),
        expected_effect=f"Krytyczna operacja administracyjna R4: {args.operation}",
    )


def _r4_handler(_args: BaseModel, _ctx: ToolExecutionContext) -> dict[str, Any]:
    raise RuntimeError("R4 tool handler must never execute in default configuration.")


def _r4_verifier(
    _args: BaseModel, _output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    return VerificationOutcome(False, "R4 operations are blocked by default.")


# --- R0: memory.search & R1: memory.remember ---
def _memory_search_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.memory_search_provider is None:
        return False, "Moduł pamięci AETHER nie jest podłączony w tym kontekście."
    return True, None


def _memory_remember_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.memory_remember_provider is None:
        return False, "Moduł zapisu pamięci AETHER nie jest podłączony w tym kontekście."
    return True, None


def _memory_search_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, MemorySearchArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path="memory:local",
        target_resources=(f"memory:{args.category}", args.query),
        expected_effect=f"Przeszukanie lokalnej pamięci i historii zadań dla '{args.query}'.",
    )


def _memory_search_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, MemorySearchArgs)
    if ctx.memory_search_provider is None:
        raise ToolExecutionError("Moduł pamięci nie jest dostępny.")
    return ctx.memory_search_provider(args.query, args.category)


def _memory_search_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if isinstance(output.get("entries"), list) and isinstance(output.get("tasks"), list):
        return VerificationOutcome(True, "Wyszukiwanie w pamięci i zadaniach zweryfikowane.")
    return VerificationOutcome(False, "Niepoprawna odpowiedź z wyszukiwania pamięci.")


def _memory_remember_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, MemoryRememberArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path="memory:user",
        target_resources=(args.key, args.title),
        expected_effect=f"Zapisanie preferencji/informacji użytkownika '{args.title}' w lokalnej pamięci SQLite.",
    )


def _memory_remember_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, MemoryRememberArgs)
    if ctx.memory_remember_provider is None:
        raise ToolExecutionError("Moduł zapisu pamięci nie jest dostępny.")
    try:
        entry = ctx.memory_remember_provider(args.key, args.title, args.content)
    except ValueError as exc:
        raise ToolExecutionError(str(exc)) from exc
    return {
        "entry": entry,
        "summary": f"Zapamiętano informację użytkownika '{entry['title']}' w lokalnej pamięci.",
    }


def _memory_remember_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    entry = output.get("entry")
    if isinstance(entry, dict) and entry.get("id"):
        return VerificationOutcome(True, "Zapis wpisu w pamięci SQLite potwierdzony.")
    return VerificationOutcome(False, "Nie potwierdzono zapisu wpisu w pamięci.")


# --- R2: vision.analyze_screen (on-demand Gemini Vision with hard R4 sensitive-window block) ---
def _vision_analyze_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.vision_analyze_provider is None:
        return False, "Moduł Vision AETHER nie jest podłączony w tym kontekście."
    return True, None


def _vision_analyze_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, VisionAnalyzeScreenArgs)
    if args.save_screenshot:
        return ScopeAssessment(
            allowed=False,
            scope_path="vision:disk-blocked",
            target_resources=("screen:disk",),
            expected_effect="Zablokowana próba zapisania zrzutu ekranu na dysku.",
            denial_reason=(
                "Narzędzie vision.analyze_screen nie zapisuje zrzutów ekranu na dysku "
                "bez odrębnej zgody użytkownika."
            ),
        )

    if args.region_ref is not None:
        # Every window inside the region was checked (R4) when the picture was taken; nothing new is captured.
        return ScopeAssessment(
            allowed=True,
            scope_path="vision:gemini:region",
            target_resources=("Zaznaczony obszar ekranu", "Google Gemini Vision API"),
            expected_effect="Wysłanie zaznaczonego obszaru ekranu do Google Gemini Vision API (bez zapisu na dysk).",
            effective_risk_level=RiskLevel.R2,
            sends_data_externally_override=True,
            require_explicit_approval=True,
        )

    # HARD R4 GUARD: inspect foreground window before approval or capture!
    if ctx.vision_foreground_window_provider is not None:
        try:
            fg_title, fg_proc = ctx.vision_foreground_window_provider()
        except Exception:
            fg_title, fg_proc = None, None
        from aether.tools.ui_automation import classify_sensitive_window

        match = classify_sensitive_window(window_title=fg_title, process_name=fg_proc)
        if match.blocked:
            return ScopeAssessment(
                allowed=False,
                scope_path="vision:sensitive-window-r4",
                target_resources=(fg_title or fg_proc or "active_window",),
                expected_effect="Zablokowana analiza wrażliwego okna (R4).",
                denial_reason=(
                    f"Blokada R4 (Screen Vision): aktywne okno jest wrażliwe ({match.reason}). "
                    "Zrzut ekranu został zablokowany przed wysłaniem."
                ),
                effective_risk_level=RiskLevel.R4,
            )

    return ScopeAssessment(
        allowed=True,
        scope_path=f"vision:gemini:{args.target}",
        target_resources=(f"screen:{args.target}", "Google Gemini Vision API"),
        expected_effect=(
            f"Jednorazowy zrzut ({args.target}, tryb: {args.mode}) i analiza obrazu przez Google Gemini Vision API "
            "(bez nagrywania w tle i bez zapisu na dysk)."
        ),
        effective_risk_level=RiskLevel.R2,
        sends_data_externally_override=True,
    )


def _vision_analyze_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, VisionAnalyzeScreenArgs)
    if ctx.vision_analyze_provider is None:
        raise ToolExecutionError("Moduł Vision nie jest dostępny w tym kontekście.")
    if args.region_ref is not None:
        return ctx.vision_analyze_provider(args.mode, args.prompt, f"region:{args.region_ref}")
    try:
        return ctx.vision_analyze_provider(args.mode, args.prompt, args.target)
    except TypeError:
        return ctx.vision_analyze_provider(args.mode, args.prompt)


def _vision_analyze_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if output.get("screenshot_saved") is not False:
        return VerificationOutcome(False, "Wykryto niedozwolony zapis zrzutu ekranu w narzędziu Vision.")
    if not isinstance(output.get("disclaimer"), str) or not output["disclaimer"].strip():
        return VerificationOutcome(False, "Brak wymaganego zastrzeżenia obserwacyjnego w wyniku Vision.")
    return VerificationOutcome(True, "Jednorazowa analiza Screen Vision zweryfikowana (bez zapisu na dysk).")


def build_default_tool_registry() -> ToolRegistry:
    """Create and populate the default Stage 4 ToolRegistry."""
    registry = ToolRegistry()
    specs = (
        ToolSpec(
            name="system.health_check",
            title="Kontrola stanu backendu",
            description="Sprawdza izolację lokalnego backendu (127.0.0.1), API oraz dostępność bazy SQLite.",
            short_description="Stan backendu, API i SQLite.",
            examples=(
                "sprawdź stan backendu",
                "czy backend działa",
                "stan API i SQLite",
                "skontroluj stan serwera lokalnego",
            ),
            tags=("backend", "backendu", "stan", "api", "sqlite", "serwer", "localhost", "health", "baza"),
            risk_level=RiskLevel.R0,
            args_model=EmptyArgs,
            required_capabilities=frozenset({"read_system"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_health_scope,
            handler=_health_handler,
            verifier=_health_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="system.collect_diagnostics",
            title="Diagnostyka środowiska lokalnego",
            description="Odczytuje wersje Pythona, Git, Node.js, GPU oraz WebView2 w środowisku lokalnym.",
            short_description="Diagnostyka środowiska",
            examples=(
                "diagnostyka systemu",
                "co mam zainstalowane",
                "zrób przegląd środowiska i narzędzi",
            ),
            tags=("diagnostyka", "python", "git", "node", "gpu", "webview2", "srodowisko"),
            risk_level=RiskLevel.R0,
            args_model=EmptyArgs,
            required_capabilities=frozenset({"read_system"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=10.0,
            scope_validator=_diag_scope,
            handler=_diag_handler,
            verifier=_diag_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="tools.list_registered",
            title="Lista zarejestrowanych narzędzi",
            description="Zwraca katalog narzędzi w Tool Registry wraz z poziomami ryzyka R0–R4.",
            short_description="Lista narzędzi AETHER",
            examples=(
                "jakie masz narzędzia",
                "co potrafisz",
                "pokaż listę dostępnych narzędzi",
            ),
            risk_level=RiskLevel.R0,
            args_model=EmptyArgs,
            required_capabilities=frozenset({"read_registry"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_list_tools_scope,
            handler=_list_tools_handler,
            verifier=_list_tools_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="notes.list",
            title="Lista notatek roboczych AETHER",
            description="Wyświetla listę notatek zapisanych w katalogu roboczym workspace_notes.",
            short_description="Lista notatek",
            examples=(
                "pokaż notatki",
                "lista notatek",
                "sprawdź listę notatek",
            ),
            risk_level=RiskLevel.R1,
            args_model=EmptyArgs,
            required_capabilities=frozenset({"read_workspace_notes"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_notes_list_scope,
            handler=_notes_list_handler,
            verifier=_notes_list_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="notes.save",
            title="Zapis notatki roboczej",
            description="Tworzy lub aktualizuje plik notatki (.txt/.md) w katalogu workspace_notes.",
            short_description="Zapisuje notatkę",
            examples=(
                "zapisz notatkę zakupy.txt",
                "zanotuj w pomysly.md",
                "utwórz notatkę spotkanie.txt z planem dnia",
            ),
            risk_level=RiskLevel.R2,
            args_model=SaveNoteArgs,
            required_capabilities=frozenset({"write_workspace_notes"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_notes_save_scope,
            handler=_notes_save_handler,
            verifier=_notes_save_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="notes.delete",
            title="Usunięcie notatki roboczej",
            description="Trwale usuwa wybrany plik notatki (.txt/.md) z katalogu workspace_notes.",
            short_description="Usuwa notatkę (R3)",
            examples=(
                "usuń notatkę stara.txt",
                "skasuj notatkę",
                "wywal notatkę robocza.md",
            ),
            risk_level=RiskLevel.R3,
            args_model=DeleteNoteArgs,
            required_capabilities=frozenset({"delete_workspace_notes"}),
            reversible=False,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_notes_delete_scope,
            handler=_notes_delete_handler,
            verifier=_notes_delete_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="system.elevated_maintenance",
            title="Operacja administracyjna (R4)",
            description="Operacja krytyczna poziomu R4 — zawsze blokowana w domyślnej konfiguracji.",
            short_description="Krytyczna operacja administracyjna R4 (zablokowana domyślnie).",
            examples=(
                "test blokady R4",
                "uruchom operację administracyjną R4",
            ),
            risk_level=RiskLevel.R4,
            args_model=ElevatedMaintenanceArgs,
            required_capabilities=frozenset({"admin_system"}),
            reversible=False,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_r4_scope,
            handler=_r4_handler,
            verifier=_r4_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="memory.search",
            title="Wyszukiwanie w pamięci i historii zadań",
            description="Wyszukuje zapisane preferencje, kontekst projektu/systemu oraz wcześniejsze zadania.",
            short_description="Szuka w pamięci",
            examples=(
                "wróć do projektu",
                "szukaj w pamięci",
                "znajdź moje wcześniejsze zadania o raportach",
            ),
            risk_level=RiskLevel.R0,
            args_model=MemorySearchArgs,
            required_capabilities=frozenset({"read_memory"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_memory_search_scope,
            handler=_memory_search_handler,
            verifier=_memory_search_verifier,
            availability_check=_memory_search_available,
        ),
        ToolSpec(
            name="memory.remember",
            title="Zapis w pamięci użytkownika",
            description="Zapisuje jawną preferencję lub informację użytkownika w lokalnej bazie SQLite (z blokadą sekretów).",
            short_description="Zapisuje preferencję",
            examples=(
                "zapamiętaj preferencję",
                "zapisz w pamięci",
                "zapamiętaj preferencję jezyk: polski",
            ),
            risk_level=RiskLevel.R1,
            args_model=MemoryRememberArgs,
            required_capabilities=frozenset({"write_memory"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_memory_remember_scope,
            handler=_memory_remember_handler,
            verifier=_memory_remember_verifier,
            availability_check=_memory_remember_available,
        ),
        ToolSpec(
            name="vision.analyze_screen",
            title="Screen Vision (Gemini Vision, R2)",
            description="Wykonuje jednorazowy zrzut ekranu lub aktywnego okna na żądanie i analizuje obraz przez Google Gemini Vision API (blokada R4 dla okien wrażliwych).",
            short_description="Analiza ekranu Gemini Vision (R2)",
            examples=(
                "co mam teraz na ekranie",
                "wyjaśnij ten błąd na ekranie",
                "zobacz aktywne okno",
                "zrób analizę ekranu",
            ),
            tags=("ekran", "ekranie", "screen", "vision", "zrzut", "błąd", "obraz", "okno"),
            risk_level=RiskLevel.R2,
            args_model=VisionAnalyzeScreenArgs,
            required_capabilities=frozenset({"vision_screen_capture"}),
            reversible=True,
            sends_data_externally=True,
            timeout_seconds=30.0,
            scope_validator=_vision_analyze_scope,
            handler=_vision_analyze_handler,
            verifier=_vision_analyze_verifier,
            availability_check=_vision_analyze_available,
        ),
    )
    for spec in specs:
        registry.register(spec)
    for pb_spec in build_playbook_tools():
        registry.register(pb_spec)
    for win_spec in build_windows_control_tools():
        registry.register(win_spec)
    for deep_win_spec in build_deep_windows_tools():
        registry.register(deep_win_spec)
    for operator_spec in (build_environment_tool(), build_watch_tool(), *build_dev_tools()):
        registry.register(operator_spec)
    for pc_spec in build_pc_tools():
        registry.register(pc_spec)
    for computer_spec in build_computer_tools():
        registry.register(computer_spec)
    for daily_spec in build_daily_tools():
        registry.register(daily_spec)
    registry.register(build_brief_tool())
    registry.register(build_briefing_tool())
    for vault_spec in build_vault_tools():
        registry.register(vault_spec)
    registry.register(build_workspace_tool())
    registry.register(build_knowledge_tool())
    for ui_spec in build_ui_automation_tools():
        registry.register(ui_spec)
    for browser_spec in build_browser_tools():
        registry.register(browser_spec)
    for sandbox_spec in build_sandbox_tools():
        registry.register(sandbox_spec)
    for factory_spec in build_plugin_factory_tools():
        registry.register(factory_spec)
    return registry
