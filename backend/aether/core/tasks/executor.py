"""Step execution and independent verification for Stage 2 tasks."""

from __future__ import annotations

from typing import Any

from aether import __version__
from aether.core.diagnostics import collect_diagnostics
from aether.core.tasks.models import StepExecutionResult
from aether.database.sqlite_store import SQLiteStore


def execute_task_step(
    action_type: str,
    *,
    store: SQLiteStore,
    host: str,
    port: int,
    context: dict[str, Any],
) -> StepExecutionResult:
    """Execute a concrete, explicitly registered Stage 2 step action."""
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
            )
        tools = diagnostics.get("tools")
        db_info = diagnostics.get("database", {})
        if not isinstance(tools, list) or not tools:
            return StepExecutionResult(
                success=False,
                error="Weryfikacja nie powiodła się: lista narzędzi diagnostycznych jest pusta.",
            )
        python_entry = next((t for t in tools if t.get("name") == "python"), None)
        if not python_entry or not python_entry.get("available"):
            return StepExecutionResult(
                success=False,
                error="Weryfikacja nie powiodła się: nie potwierdzono aktywnego interpretera Python.",
            )
        if not db_info.get("exists"):
            return StepExecutionResult(
                success=False,
                error="Weryfikacja nie powiodła się: baza SQLite nie jest dostępna.",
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
    )
