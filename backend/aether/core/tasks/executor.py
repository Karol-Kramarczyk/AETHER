"""Step execution, dependency argument binding, and independent condition verification."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aether import __version__
from aether.core.diagnostics import collect_diagnostics
from aether.core.tasks.models import StepExecutionResult, StepVerificationRecord
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionContext


class StepDependencyError(Exception):
    """Raised when a dependent step cannot resolve required verified outputs from upstream steps."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _render_project_audit_markdown(context: dict[str, Any]) -> str:
    """Deterministically format verified outputs of a project audit into Markdown."""
    sysinfo = context.get("sysinfo") if isinstance(context.get("sysinfo"), dict) else {}
    git_status = context.get("git_status") if isinstance(context.get("git_status"), dict) else {}
    project_docs = context.get("project_docs") if isinstance(context.get("project_docs"), dict) else {}

    os_info = sysinfo.get("os") if isinstance(sysinfo.get("os"), dict) else {}
    mem_info = sysinfo.get("memory") if isinstance(sysinfo.get("memory"), dict) else {}
    disk_info = sysinfo.get("disk") if isinstance(sysinfo.get("disk"), dict) else {}

    matches = project_docs.get("matches") if isinstance(project_docs.get("matches"), list) else []
    docs_lines = [
        f"- `{m.get('relative_path') or m.get('path')}`"
        for m in matches[:10]
        if isinstance(m, dict)
    ] or ["- (brak dopasowań)"]

    git_stdout = str(git_status.get("stdout") or "(brak zmian lub brak wyjścia)").strip()
    lines = [
        "# Raport stanu projektu i systemu AETHER",
        "",
        f"Wygenerowano (UTC): `{_utc_now_iso()}`",
        "",
        "## 1. System i zasoby",
        f"- OS: `{os_info.get('system', '?')} {os_info.get('release', '')} ({os_info.get('machine', '?')})`",
        f"- CPU (wątki logiczne): `{sysinfo.get('cpu_logical_cores', '?')}`",
        f"- RAM: `{mem_info.get('available_mb', '?')} / {mem_info.get('total_mb', '?')} MB` wolne",
        f"- Dysk: `{disk_info.get('free_gb', '?')} / {disk_info.get('total_gb', '?')} GB` wolne",
        "",
        "## 2. Status Git",
        "```text",
        git_stdout,
        "```",
        "",
        "## 3. Znaleziona dokumentacja projektu",
        *docs_lines,
        "",
    ]
    return "\n".join(lines)


def resolve_step_tool_args(
    raw_args: dict[str, Any], context: dict[str, Any]
) -> dict[str, Any]:
    """Resolve declarative upstream references before PermissionManager authorization.

    Ensures PermissionManager validates, hashes, and displays concrete final arguments.
    """
    if raw_args.get("$template") == "project_audit_markdown":
        target_path = str(raw_args.get("path") or "raport_projektu.md").strip()
        if "sysinfo" not in context or "git_status" not in context or "project_docs" not in context:
            raise StepDependencyError(
                "Brakuje zweryfikowanych danych z poprzednich kroków do wygenerowania raportu projektu."
            )
        return {
            "path": target_path,
            "content": _render_project_audit_markdown(context),
            "mode": "overwrite",
        }

    resolved: dict[str, Any] = {}
    for key, value in raw_args.items():
        if isinstance(value, dict) and "$ref" in value:
            ref_expr = str(value["$ref"])
            parts = ref_expr.split(".", 1)
            if len(parts) != 2:
                raise StepDependencyError(f"Nieprawidłowe odwołanie między krokami: '{ref_expr}'.")
            source_key, attr = parts
            source_data = context.get(source_key)
            if not isinstance(source_data, dict):
                raise StepDependencyError(
                    f"Brak zweryfikowanego wyniku kroku źródłowego '{source_key}'."
                )
            if attr == "first_match_path":
                matches = source_data.get("matches")
                if not isinstance(matches, list) or not matches:
                    raise StepDependencyError(
                        "Poprzedni krok wyszukiwania nie zwrócił żadnego pasującego pliku."
                    )
                first = matches[0]
                if not isinstance(first, dict) or not first.get("path"):
                    raise StepDependencyError("Niepoprawny format dopasowania pliku z kroku wyszukiwania.")
                resolved[key] = str(first["path"])
            elif attr in source_data:
                resolved[key] = source_data[attr]
            else:
                raise StepDependencyError(
                    f"Krok źródłowy '{source_key}' nie zawiera wymaganego pola '{attr}'."
                )
        else:
            resolved[key] = value
    return resolved


def verify_step_condition(
    *,
    condition_type: str,
    success_condition: str,
    output: dict[str, Any],
    ctx: ToolExecutionContext,
) -> StepVerificationRecord:
    """Independently verify that a step's output satisfies its declared success condition."""
    now = _utc_now_iso()

    if not isinstance(output, dict):
        return StepVerificationRecord(
            verified=False,
            condition=success_condition,
            details="Wynik kroku nie jest poprawnym obiektem danych.",
            verified_at=now,
        )

    if condition_type == "non_empty_search_matches":
        matches = output.get("matches")
        if isinstance(matches, list) and len(matches) >= 1:
            return StepVerificationRecord(
                verified=True,
                condition=success_condition,
                details=f"Zweryfikowano warunek sukcesu: znaleziono {len(matches)} dopasowań.",
                verified_at=now,
            )
        return StepVerificationRecord(
            verified=False,
            condition=success_condition,
            details="Warunek sukcesu nie został spełniony: wyszukiwanie zwróciło 0 pasujących plików.",
            verified_at=now,
        )

    if condition_type == "file_exists_non_empty":
        raw_path = output.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            return StepVerificationRecord(
                verified=False,
                condition=success_condition,
                details="Brak ścieżki zapisanego pliku do niezależnej weryfikacji.",
                verified_at=now,
            )
        target = Path(raw_path)
        if target.is_file() and target.stat().st_size > 0:
            return StepVerificationRecord(
                verified=True,
                condition=success_condition,
                details=f"Potwierdzono istnienie niepustego pliku na dysku ({target.stat().st_size} B).",
                verified_at=now,
            )
        return StepVerificationRecord(
            verified=False,
            condition=success_condition,
            details="Plik docelowy nie istnieje lub jest pusty po zapisie.",
            verified_at=now,
        )

    if condition_type == "diagnostics_verified":
        if output.get("verified") is True and output.get("database_verified") is True:
            return StepVerificationRecord(
                verified=True,
                condition=success_condition,
                details="Potwierdzono kompletność diagnostyki i dostępność SQLite.",
                verified_at=now,
            )
        return StepVerificationRecord(
            verified=False,
            condition=success_condition,
            details="Weryfikacja diagnostyki nie potwierdziła poprawności środowiska.",
            verified_at=now,
        )

    if condition_type == "report_verified":
        summary = output.get("summary")
        if isinstance(summary, str) and summary.strip():
            return StepVerificationRecord(
                verified=True,
                condition=success_condition,
                details="Potwierdzono wygenerowanie kompletnego raportu końcowego.",
                verified_at=now,
            )
        return StepVerificationRecord(
            verified=False,
            condition=success_condition,
            details="Raport końcowy jest pusty.",
            verified_at=now,
        )

    # Default ("tool_verified"): tool handler + ToolSpec.verifier already passed inside ToolRegistry.
    return StepVerificationRecord(
        verified=True,
        condition=success_condition,
        details="Operacja przeszła niezależną weryfikację narzędzia w Tool Registry.",
        verified_at=now,
    )


def execute_task_step(
    action_type: str,
    *,
    store: SQLiteStore,
    host: str,
    port: int,
    context: dict[str, Any],
) -> StepExecutionResult:
    """Execute a concrete, explicitly registered internal synthesis/verification step."""
    if action_type == "backend_health_check":
        db_stats = store.get_stats()
        if not db_stats.get("exists"):
            return StepExecutionResult(
                success=False,
                error="Lokalna baza danych SQLite nie została poprawnie zainicjalizowana.",
            )
        if host != "127.0.0.1":
            return StepExecutionResult(
                success=False,
                error=f"Nieprawidłowy adres nasłuchiwania backendu: {host}",
            )
        output = {
            "backend_version": __version__,
            "host": host,
            "port": port,
            "database_exists": True,
            "sqlite_version": db_stats.get("sqlite_version"),
        }
        context["backend_health"] = output
        return StepExecutionResult(success=True, output=output)

    if action_type == "environment_diagnostics":
        diagnostics = collect_diagnostics(store)
        context["diagnostics"] = diagnostics
        tools = diagnostics.get("tools", [])
        available_names = [t["name"] for t in tools if t.get("available")]
        missing_names = [t["name"] for t in tools if not t.get("available")]
        return StepExecutionResult(
            success=True,
            output={
                "collected_at": diagnostics.get("collected_at"),
                "available_tools": available_names,
                "missing_tools": missing_names,
                "readiness": diagnostics.get("readiness", {}),
            },
        )

    if action_type == "verify_diagnostics_result":
        diagnostics = context.get("diagnostics")
        if not isinstance(diagnostics, dict):
            return StepExecutionResult(
                success=False,
                error="Brak danych diagnostycznych do weryfikacji.",
                error_kind="verification_failed",
            )
        tools = diagnostics.get("tools")
        db_info = diagnostics.get("database", {})
        if not isinstance(tools, list) or not tools:
            return StepExecutionResult(
                success=False,
                error="Weryfikacja nie powiodła się: lista narzędzi diagnostycznych jest pusta.",
                error_kind="verification_failed",
            )
        python_entry = next((t for t in tools if t.get("name") == "python"), None)
        if not python_entry or not python_entry.get("available"):
            return StepExecutionResult(
                success=False,
                error="Weryfikacja nie powiodła się: nie potwierdzono aktywnego interpretera Python.",
                error_kind="verification_failed",
            )
        if not db_info.get("exists"):
            return StepExecutionResult(
                success=False,
                error="Weryfikacja nie powiodła się: baza SQLite nie jest dostępna.",
                error_kind="verification_failed",
            )
        verification = {
            "verified": True,
            "checked_tools_count": len(tools),
            "python_version": python_entry.get("version"),
            "database_verified": True,
        }
        context["verification"] = verification
        return StepExecutionResult(success=True, output=verification)

    if action_type == "finalize_diagnostics_report":
        diagnostics = context.get("diagnostics")
        verification = context.get("verification")
        if not isinstance(diagnostics, dict) or not isinstance(verification, dict):
            return StepExecutionResult(
                success=False,
                error="Nie można przygotować raportu bez zweryfikowanych danych diagnostycznych.",
                error_kind="verification_failed",
            )
        tools = diagnostics.get("tools", [])
        available = [t["name"] for t in tools if t.get("available")]
        missing = [t["name"] for t in tools if not t.get("available")]
        report = {
            "summary": (
                f"Diagnostyka zakończona pomyślnie. Dostępne komponenty ({len(available)}): "
                f"{', '.join(available)}. Brakujące ({len(missing)}): "
                f"{', '.join(missing) if missing else 'brak'}."
            ),
            "available_tools": available,
            "missing_tools": missing,
            "readiness": diagnostics.get("readiness", {}),
            "database": diagnostics.get("database", {}),
            "diagnostics": diagnostics,
        }
        context["final_report"] = report
        return StepExecutionResult(
            success=True,
            output={"summary": report["summary"]},
        )

    return StepExecutionResult(
        success=False,
        error=f"Nieznany typ akcji kroku: {action_type}",
        error_kind="unknown_tool",
    )
