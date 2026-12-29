"""Short report on the computer, timers, enabled plugins and recent problems."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel

from aether.core.reminders import ReminderService
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import HostServices, sentinel
from aether.tools.daily import NoArgs
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolError,
    ToolExecutionContext,
    ToolSpec,
    VerificationOutcome,
)

_PROBLEM_DECISIONS = ("blocked", "denied", "rejected", "plugin_test_failed")


class BriefService:
    def __init__(
        self, store: SQLiteStore, reminders: ReminderService, host: HostServices, plugin_enabled: Callable[[str], bool]
    ) -> None:
        self._store = store
        self._reminders = reminders
        self._host = host
        self._enabled = plugin_enabled

    def uses_network(self) -> bool:
        return self._enabled("weather-openmeteo")

    def _computer(self) -> str:
        return sentinel.snapshot()["summary"]

    def _timers(self) -> str:
        active = self._reminders.active()
        if not active:
            return "Brak aktywnych timerów i przypomnień."
        nearest = active[0]
        when = datetime.fromtimestamp(nearest["due_at"])
        day = "" if when.date() == datetime.now().date() else when.strftime("%d.%m o ")
        rest = f" Razem aktywnych: {len(active)}." if len(active) > 1 else ""
        return f"Najbliższe: {nearest['text']}, {day}{when:%H:%M}.{rest}"

    def _problems(self) -> str | None:
        since = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        blocked = [
            event for event in self._store.list_security_events(limit=100)
            if event["created_at"] >= since and str(event["decision"]).startswith(_PROBLEM_DECISIONS)
        ]  # fmt: skip
        failed = [
            task for task in self._store.list_tasks(limit=50) if task["status"] == "failed" and task["created_at"] >= since
        ]
        parts = []
        if blocked:
            parts.append(f"Zablokowane działania: {len(blocked)}, ostatnie: {str(blocked[0]['reason'])[:140].rstrip('.')}.")
        if failed:
            parts.append(f"Nieudane zadania: {len(failed)}.")
        return " ".join(parts) or None

    def build(self) -> dict[str, Any]:
        """Every part works on its own: one that fails is named instead of spoiling the report."""
        jobs: list[tuple[str, Callable[[], str | None]]] = [("Komputer", self._computer), ("Timery", self._timers)]
        if self._enabled("weather-openmeteo"):
            jobs.append(
                ("Pogoda", lambda: self._host.call("weather-openmeteo", "weather.forecast", {}, RiskLevel.R1)["summary"])
            )
        if self._enabled("git-pulse"):
            jobs.append(("Repozytoria", lambda: self._host.call("git-pulse", "git.pulse", {}, RiskLevel.R0)["summary"]))
        if self._enabled("focus-tracker"):
            jobs.append(("Skupienie", lambda: self._host.focus.stats()["summary"]))
        jobs.append(("Zdarzenia", self._problems))

        def run(job: tuple[str, Callable[[], str | None]]) -> dict[str, str] | None:
            try:
                text = job[1]()
            except ToolError as exc:
                text = str(exc)
            return {"title": job[0], "text": text} if text else None

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            sections = [section for section in pool.map(run, jobs) if section]
        return {
            "sections": sections, "summary": " ".join(section["text"] for section in sections),
            "content": "\n\n".join(f"**{section['title']}:** {section['text']}" for section in sections),
        }  # fmt: skip


def _scope(_args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    network = ctx.brief is not None and ctx.brief.uses_network()
    return ScopeAssessment(
        allowed=True,
        scope_path="system:brief",
        target_resources=("system", "Open-Meteo") if network else ("system",),
        expected_effect="Odczyt stanu komputera, timerów i włączonych wtyczek.",
        effective_risk_level=RiskLevel.R1 if network else None,
        sends_data_externally_override=network,
    )


def build_brief_tool() -> ToolSpec:
    return ToolSpec(
        name="system.brief",
        title="Szybki raport",
        description="Krótki raport: obciążenie komputera, timery, pogoda i repozytoria z włączonych wtyczek, ostatnie problemy.",
        short_description="Raport dnia: komputer, timery, pogoda, repozytoria",
        examples=("zrób szybki raport", "raport dnia"),
        tags=("raport", "brief", "podsumowanie dnia"),
        risk_level=RiskLevel.R0,
        args_model=NoArgs,
        required_capabilities=frozenset({"brief"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=30.0,
        scope_validator=_scope,
        handler=lambda _args, ctx: ctx.brief.build(),
        verifier=lambda _args, output, _ctx: VerificationOutcome(bool(output.get("sections")), "Raport gotowy."),
        availability_check=lambda ctx: (ctx.brief is not None, None),
    )
