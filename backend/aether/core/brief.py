"""Short report on the computer, timers, enabled plugins and recent problems."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from aether.ai.local_model import LocalModel
from aether.config.secret_scan import looks_like_secret
from aether.core.reminders import ReminderService
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import HostServices, sentinel
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolError,
    ToolExecutionContext,
    ToolSpec,
    VerificationOutcome,
)
from aether.voice.xtts_local import XttsLocalTTS

_PROBLEM_DECISIONS = ("blocked", "denied", "rejected", "plugin_test_failed")
_NOTE_SUFFIXES = {".txt", ".md"}
# Read aloud: what concerns the day, without numbers about the computer.
_SPOKEN = ("Timery", "Skupienie", "Nawyki", "Fiszki", "Pogoda", "Notatka")


class BriefArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part: Literal["day", "system"] = "day"


class BriefService:
    def __init__(
        self,
        store: SQLiteStore,
        reminders: ReminderService,
        host: HostServices,
        plugin_enabled: Callable[[str], bool],
        *,
        xtts: XttsLocalTTS | None = None,
        ollama: LocalModel | None = None,
        notes_dir: Path | None = None,
    ) -> None:
        self._xtts = xtts
        self._ollama = ollama
        self._notes_dir = notes_dir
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

    def _focus(self) -> str:
        stats = self._host.focus.stats()
        active = stats["active"]
        if active is None:
            return stats["summary"]
        name = f" „{active['label']}”" if active["label"] else ""
        return f"Trwa sesja{name} do {datetime.fromtimestamp(active['ends_at']):%H:%M}. {stats['summary']}"

    def _habits(self) -> str | None:
        view = self._host.habits.overview()
        left = [item["name"] for item in view["habits"] if not item["done_today"]]
        if not view["habits"]:
            return None
        return f"{view['summary']} Zostało: {', '.join(left[:5])}." if left else "Wszystkie nawyki na dziś odhaczone."

    def _cards(self) -> str | None:
        view = self._host.cards.overview()
        return view["summary"] if view["cards"] else None

    def _engines(self) -> str:
        parts = []
        if self._xtts is not None:
            state = self._xtts.status()
            ready = "" if state["model_loaded"] else ", model jeszcze niezaładowany"
            parts.append(f"XTTS: działa ({state['device'] or '?'}{ready})." if state["online"] else "XTTS: wyłączony.")
        if self._ollama is not None:
            models = self._ollama.models()
            parts.append(f"Ollama: działa, modele: {len(models)}." if models else "Ollama: wyłączona lub bez modeli.")
        return " ".join(parts)

    def _note(self) -> str | None:
        """First line of the newest file with notes; nothing is sent anywhere to shorten it."""
        try:
            files = [
                (path.stat().st_mtime, path) for path in self._notes_dir.iterdir()
                if path.suffix.lower() in _NOTE_SUFFIXES and path.is_file() and not path.is_symlink()
            ] if self._notes_dir else []  # fmt: skip
            if not files:
                return None
            path = max(files)[1]
            with path.open(encoding="utf-8", errors="replace") as file:
                text = file.read(4000)
        except OSError:
            return None
        line = next((line.strip(" #*->\t") for line in text.splitlines() if line.strip(" #*->\t")), "")
        if not line or looks_like_secret(text):
            return None
        return f"Ostatnia: {path.stem}. {line[:120]}{'…' if len(line) > 120 else ''}"

    def greeting_details(self) -> str:
        """Two short facts for the greeting."""
        parts = []
        if active := self._reminders.active():
            parts.append(f"Aktywne timery i przypomnienia: {len(active)}.")
        if self._enabled("flashcard-deck") and (due := self._host.cards.overview()["due"]):
            parts.append(f"Fiszki do powtórki: {due}.")
        return " ".join(parts) or "Dobrze Cię widzieć."

    def build(self, part: Literal["day", "system"] = "day") -> dict[str, Any]:
        """Every section works on its own: one that fails is named instead of spoiling the report."""
        jobs: list[tuple[str, Callable[[], str | None]]] = [] if part == "system" else self._day()
        jobs += [("Komputer", self._computer), ("Głos i modele lokalne", self._engines), ("Zdarzenia", self._problems)]

        def run(job: tuple[str, Callable[[], str | None]]) -> dict[str, str] | None:
            try:
                text = job[1]()
            except ToolError as exc:
                text = str(exc)
            return {"title": job[0], "text": text} if text else None

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            sections = [section for section in pool.map(run, jobs) if section]
        summary = " ".join(section["text"] for section in sections)
        return {
            "sections": sections, "summary": summary,
            "spoken": " ".join(item["text"] for item in sections if item["title"] in _SPOKEN) or summary,
            "content": "\n\n".join(f"**{section['title']}:** {section['text']}" for section in sections),
        }  # fmt: skip

    def _day(self) -> list[tuple[str, Callable[[], str | None]]]:
        jobs: list[tuple[str, Callable[[], str | None]]] = [("Timery", self._timers)]
        if self._enabled("focus-tracker"):
            jobs.append(("Skupienie", self._focus))
        if self._enabled("habit-streak"):
            jobs.append(("Nawyki", self._habits))
        if self._enabled("flashcard-deck"):
            jobs.append(("Fiszki", self._cards))
        if self._enabled("weather-openmeteo"):
            jobs.append(
                ("Pogoda", lambda: self._host.call("weather-openmeteo", "weather.forecast", {}, RiskLevel.R1)["summary"])
            )
        if self._enabled("git-pulse"):
            jobs.append(("Repozytoria", lambda: self._host.call("git-pulse", "git.pulse", {}, RiskLevel.R0)["summary"]))
        jobs.append(("Notatka", self._note))
        return jobs


def _scope(args: BriefArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    network = args.part == "day" and ctx.brief is not None and ctx.brief.uses_network()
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
        description="Krótki raport: timery, nawyki, fiszki, pogoda i repozytoria z włączonych wtyczek, stan komputera i lokalnych modeli, ostatnie problemy.",
        short_description="Raport dnia: komputer, timery, pogoda, repozytoria",
        examples=("zrób szybki raport", "raport dnia"),
        tags=("raport", "brief", "podsumowanie dnia"),
        risk_level=RiskLevel.R0,
        args_model=BriefArgs,
        required_capabilities=frozenset({"brief"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=30.0,
        scope_validator=_scope,
        handler=lambda args, ctx: ctx.brief.build(args.part),
        verifier=lambda _args, output, _ctx: VerificationOutcome(bool(output.get("sections")), "Raport gotowy."),
        availability_check=lambda ctx: (ctx.brief is not None, None),
    )
