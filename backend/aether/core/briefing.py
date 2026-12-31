"""system.briefing: a short report on the computer, timers, microphone, ports and the repository. Everything is read (R0)."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait as wait_for
from typing import Any

from pydantic import BaseModel, ConfigDict

from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolSpec, VerificationOutcome

WAIT_SECONDS = 8.0


class Briefing:
    """Every reader is asked at the same time; one that fails or is late is named as missing instead of guessed."""

    def __init__(
        self,
        *,
        load: Callable[[], dict[str, Any]],
        timers: Callable[[], list[dict[str, Any]]],
        microphone: Callable[[], dict[str, Any]],
        ports: Callable[[], list[dict[str, Any]]],
        git: Callable[[], dict[str, Any]],
        language: Callable[[], str] = lambda: "pl",
        wait_seconds: float = WAIT_SECONDS,
    ) -> None:
        self._readers: dict[str, Callable[[], Any]] = {
            "load": load, "timers": timers, "microphone": microphone, "ports": ports, "git": git,
        }  # fmt: skip
        self._language = language
        self._wait_seconds = wait_seconds

    def _read(self) -> dict[str, Any]:
        pool = ThreadPoolExecutor(max_workers=len(self._readers), thread_name_prefix="aether-briefing")
        jobs = {name: pool.submit(reader) for name, reader in self._readers.items()}
        wait_for(jobs.values(), timeout=self._wait_seconds)
        pool.shutdown(wait=False, cancel_futures=True)
        return {
            name: job.result() if job.done() and not job.cancelled() and job.exception() is None else None
            for name, job in jobs.items()
        }

    def build(self) -> dict[str, Any]:
        english, found = self._language() == "en", self._read()

        def say(polish: str, english_text: str) -> str:
            return english_text if english else polish

        missing = say("brak danych", "no data")
        load, timers = found["load"], found["timers"]
        if load is None:
            system = disk = missing
        else:
            gpu = load.get("gpu_temperature_c")
            system = say(
                f"procesor {load['cpu_percent']:.0f}%, pamięć {load['ram_percent']:.0f}%",
                f"processor {load['cpu_percent']:.0f}%, memory {load['ram_percent']:.0f}%",
            ) + ("" if gpu is None else f", GPU {gpu}°C")
            free = load.get("disk_free_gb")
            disk = missing if free is None else say(f"wolne {free:.0f} GB", f"{free:.0f} GB free")
        ports, mic, git = found["ports"], found["microphone"], found["git"]
        sections = [
            ("System", system),
            (say("Dysk systemowy", "System drive"), disk),
            (say("Timery i przypomnienia", "Timers and reminders"),
             missing if timers is None else _timers(timers) or say("brak", "none")),
            (say("Mikrofon", "Microphone"),
             missing if mic is None else say("wyciszony", "muted") if mic["muted"] else say("aktywny", "active")),
            (say("Porty programistyczne", "Development ports"),
             missing if ports is None else ", ".join(f"{row['port']} {row['process']}" for row in ports[:6]) or say("brak", "none")),
            (say("Repozytorium", "Repository"),
             missing if git is None else say(
                 f"gałąź {git['branch']}, zmienione pliki: {git['changes']}", f"branch {git['branch']}, changed files: {git['changes']}")),
        ]  # fmt: skip
        first = (
            say("Brak danych o obciążeniu.", "No load data.") if load is None
            else say(f"Status systemu: {system}.", f"System status: {system}.")
        )  # fmt: skip
        count = None if timers is None else len(timers)
        second = say(
            f"Aktywne timery: {missing if count is None else count}, wolne miejsce: {disk.removeprefix('wolne ')}.",
            f"Active timers: {missing if count is None else count}, disk: {disk}.",
        )
        return {
            "done": True, "summary": f"{first} {second}", "spoken": f"{first} {second}",
            "sections": [{"title": title, "text": text} for title, text in sections],
            "content": "\n".join(f"- **{title}:** {text}" for title, text in sections),
            "telemetry": None if load is None else {
                key: load.get(key) for key in ("cpu_percent", "ram_percent", "gpu_temperature_c")
            },
        }  # fmt: skip


def _timers(items: list[dict[str, Any]]) -> str:
    return ", ".join(
        f"{'Timer' if item['text'] == 'Czas minął' else item['text']} {max(0, round(item['remaining'])) // 60} min"
        for item in items[:5]
    )


class BriefingArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def build_briefing_tool() -> ToolSpec:
    return ToolSpec(
        name="system.briefing",
        title="Briefing",
        description=(
            "Zwięzły meldunek: obciążenie komputera, wolne miejsce, timery, mikrofon, porty programistyczne i stan "
            "repozytorium. Tylko odczyt."
        ),
        short_description="Meldunek: komputer, timery, mikrofon, porty, git",
        examples=("zrób briefing", "meldunek dnia", "give me a briefing"),
        tags=("briefing", "meldunek", "status"),
        risk_level=RiskLevel.R0,
        args_model=BriefingArgs,
        required_capabilities=frozenset({"briefing"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=15.0,
        scope_validator=lambda _args, _ctx: ScopeAssessment(
            True, "system:briefing", ("ten komputer",), "Odczyt stanu komputera, timerów, mikrofonu, portów i repozytorium."
        ),
        handler=lambda _args, ctx: ctx.briefing.build(),
        verifier=lambda _args, output, _ctx: VerificationOutcome(bool(output.get("sections")), "Meldunek gotowy."),
        availability_check=lambda ctx: (ctx.briefing is not None, None),
    )
