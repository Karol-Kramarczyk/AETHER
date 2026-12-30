"""Local watchers: load of the computer, the end of a chosen process and breaks from work.

Everything is off until the user turns it on. While nothing is watched the thread sleeps without waking up.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from aether.core.tasks.computer_commands import fold
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)

logger = logging.getLogger("aether.watchers")

SETTING_WATCHERS = "watchers.config"
RESOURCE_COOLDOWN_SECONDS = 10 * 60
PROCESS_SECONDS, RESOURCE_SECONDS, BREAK_SECONDS, SLOW_SECONDS = 2.0, 5.0, 30.0, 60.0
# A pause of this length counts as a break that has already been taken.
AWAY_SECONDS = 5 * 60
MAX_WATCHED = 5
MAX_ALERTS = 5


class WatcherConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resources: bool = False
    cpu_percent: int = Field(default=90, ge=50, le=100)
    cpu_seconds: int = Field(default=60, ge=10, le=3600)
    ram_percent: int = Field(default=90, ge=50, le=99)
    gpu_temperature_c: int = Field(default=82, ge=50, le=110)
    disk_free_gb: int = Field(default=15, ge=1, le=1000)
    breaks: bool = False
    break_minutes: int = Field(default=60, ge=10, le=240)


@dataclass(frozen=True, slots=True)
class Load:
    cpu: float
    ram: float
    gpu_temperature: int | None
    disk_free_gb: float | None


class Readings(Protocol):
    """Everything the watchers learn about the computer; tests give their own."""

    def load(self, slow: bool) -> Load: ...

    def idle_seconds(self) -> float: ...

    def processes(self, wanted: str) -> list[Any]: ...


class LocalReadings:
    def __init__(self) -> None:
        self._gpu: int | None = None
        self._disk: float | None = None

    def load(self, slow: bool) -> Load:
        import os

        import psutil

        from aether.tools.deep_windows import _query_nvidia_smi

        if slow:
            self._gpu = next((row["temperature_c"] for row in _query_nvidia_smi() or []), None)
            try:
                self._disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free / 1024**3
            except OSError:
                self._disk = None
        return Load(psutil.cpu_percent(None), psutil.virtual_memory().percent, self._gpu, self._disk)

    def idle_seconds(self) -> float:
        import win32api

        # Both counters are 32-bit and start again after 49 days.
        return ((win32api.GetTickCount() - win32api.GetLastInputInfo()) & 0xFFFFFFFF) / 1000

    def processes(self, wanted: str) -> list[Any]:
        """By PID or by the name of the program, with or without ".exe"."""
        import psutil

        if wanted.isdecimal():
            try:
                return [psutil.Process(int(wanted))]
            except (psutil.Error, OverflowError):
                return []
        name = fold(wanted.lower().removesuffix(".exe"))
        return [
            process for process in psutil.process_iter(["name"])
            if fold((process.info["name"] or "").lower().removesuffix(".exe")) == name
        ]  # fmt: skip


@dataclass(slots=True)
class _Watched:
    id: str
    name: str
    processes: list[Any]
    since: float


def _span(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 1:
        text = f"{int(seconds)} s"
    else:
        text = f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
    return text


class Watchers:
    def __init__(
        self,
        store: SQLiteStore,
        *,
        quiet: Callable[[], bool],
        notify: Callable[[str], object],
        speak: Callable[[str], object],
        language: Callable[[], str] = lambda: "pl",
        readings: Readings | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._quiet = quiet
        self._notify = notify
        self._speak = speak
        self._language = language
        self._readings = readings or LocalReadings()
        self._clock = clock
        self._lock = threading.RLock()
        self._alerts: deque[dict[str, Any]] = deque(maxlen=MAX_ALERTS)
        self._watched: dict[str, _Watched] = {}
        self._busy_since: float | None = None
        self._reported_at = float("-inf")
        self._slow_at = float("-inf")
        self._resources_at = float("-inf")
        self._working_since: float | None = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- settings ----------------------------------------------------------------------------

    def config(self) -> WatcherConfig:
        try:
            return WatcherConfig.model_validate_json(self._store.get_setting(SETTING_WATCHERS) or "{}")
        except ValueError:
            return WatcherConfig()

    def save(self, config: WatcherConfig) -> None:
        self._store.set_setting(SETTING_WATCHERS, json.dumps(config.model_dump()))
        with self._lock:
            self._busy_since = self._working_since = None
        self._wake.set()

    # -- reports -----------------------------------------------------------------------------

    def report(self, kind: str, polish: str, english: str) -> None:
        """Always an entry in the Activity Center; a bubble and the voice only outside "Do not disturb"."""
        self._notify(polish)
        if self._quiet():
            return
        with self._lock:
            bar = {"orbital_widget": {"kind": "telemetry"}} if kind == "resources" else {}
            self._alerts.append({"id": uuid.uuid4().hex, "kind": kind, "text": polish, "at": time.time(), **bar})
        self._speak(english if self._language() == "en" else polish)

    def alerts(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._alerts)

    def dismiss(self, alert_id: str) -> None:
        with self._lock:
            self._alerts = deque((item for item in self._alerts if item["id"] != alert_id), maxlen=MAX_ALERTS)

    # -- watched processes -------------------------------------------------------------------

    def watch(self, wanted: str) -> dict[str, Any]:
        wanted = " ".join(wanted.split())
        found = self._readings.processes(wanted)
        if not found:
            raise ToolExecutionError(f"Nie ma teraz procesu „{wanted}”.")
        name = wanted
        if wanted.isdecimal():
            try:
                name = f"{found[0].name()} ({wanted})"
            except Exception:
                name = f"PID {wanted}"
        with self._lock:
            same = next((item for item in self._watched.values() if fold(item.name) == fold(name)), None)
            if same is None and len(self._watched) >= MAX_WATCHED:
                raise ToolExecutionError("Obserwuję już 5 procesów. Zatrzymaj którąś obserwację.")
            item = _Watched(same.id if same else uuid.uuid4().hex, name, found, self._clock())
            self._watched[item.id] = item
        self._wake.set()
        return {"id": item.id, "name": name, "count": len(found)}

    def watched(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"id": item.id, "name": item.name, "seconds": round(self._clock() - item.since)}
                for item in self._watched.values()
            ]

    def unwatch(self, watch_id: str | None = None) -> int:
        with self._lock:
            chosen = [key for key in self._watched if watch_id in (None, key)]
            for key in chosen:
                del self._watched[key]
        return len(chosen)

    def _check_processes(self) -> None:
        with self._lock:
            items = list(self._watched.values())
        for item in items:
            # psutil compares the start time too, so a new process with the same PID is not taken for the old one.
            item.processes = [process for process in item.processes if process.is_running() and not _zombie(process)]
            if item.processes:
                continue
            with self._lock:
                if self._watched.pop(item.id, None) is None:
                    continue
            span = _span(self._clock() - item.since)
            self.report(
                "process",
                f"Proces zakończony: {item.name}. Czas obserwacji: {span}.",
                f"Process finished: {item.name}. Watched for {span}.",
            )

    # -- load of the computer ----------------------------------------------------------------

    def _check_resources(self, config: WatcherConfig) -> None:
        now = self._clock()
        slow = now - self._slow_at >= SLOW_SECONDS
        if slow:
            self._slow_at = now
        load = self._readings.load(slow)
        if load.cpu > config.cpu_percent:
            self._busy_since = now if self._busy_since is None else self._busy_since
        else:
            self._busy_since = None
        found: list[tuple[str, str]] = []
        if self._busy_since is not None and now - self._busy_since >= config.cpu_seconds:
            found.append((f"Procesor: {load.cpu:.0f}%.", f"Processor: {load.cpu:.0f}%."))
        if load.ram > config.ram_percent:
            found.append((f"Pamięć: {load.ram:.0f}%.", f"Memory: {load.ram:.0f}%."))
        if load.gpu_temperature is not None and load.gpu_temperature > config.gpu_temperature_c:
            found.append((f"Karta graficzna: {load.gpu_temperature}°C.", f"Graphics card: {load.gpu_temperature}°C."))
        if load.disk_free_gb is not None and load.disk_free_gb < config.disk_free_gb:
            found.append((f"Wolne na dysku C: {load.disk_free_gb:.1f} GB.", f"Free on drive C: {load.disk_free_gb:.1f} GB."))
        if not found or now - self._reported_at < RESOURCE_COOLDOWN_SECONDS:
            return
        self._reported_at = now
        self.report(
            "resources",
            "Przekroczono próg zasobów. " + " ".join(item[0] for item in found),
            "Resource threshold exceeded. " + " ".join(item[1] for item in found),
        )

    # -- breaks ------------------------------------------------------------------------------

    def _check_break(self, config: WatcherConfig) -> None:
        now = self._clock()
        if self._readings.idle_seconds() >= AWAY_SECONDS:
            self._working_since = None
            return
        if self._working_since is None:
            self._working_since = now
        if now - self._working_since >= config.break_minutes * 60:
            self._working_since = now
            self.report(
                "break",
                f"Czas pracy bez przerwy: {config.break_minutes} min. Zalecana przerwa.",
                f"Working without a break for {config.break_minutes} min. A break is recommended.",
            )

    # -- background thread -------------------------------------------------------------------

    def check(self) -> None:
        """One look at everything that is turned on."""
        config = self.config()
        if self._watched:
            self._check_processes()
        if config.resources and self._clock() - self._resources_at >= RESOURCE_SECONDS - 0.5:
            self._resources_at = self._clock()
            self._check_resources(config)
        if config.breaks:
            self._check_break(config)

    def _pause(self) -> float | None:
        config = self.config()
        waits: Iterable[float] = [
            *([PROCESS_SECONDS] if self._watched else []), *([RESOURCE_SECONDS] if config.resources else []),
            *([BREAK_SECONDS] if config.breaks else []),
        ]  # fmt: skip
        return min(waits, default=None)

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="aether-watchers", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self._pause())
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.check()
            except Exception as exc:
                logger.warning("Watchers could not check the computer: %s", type(exc).__name__)
                self._stop.wait(RESOURCE_SECONDS)


def _zombie(process: Any) -> bool:
    try:
        return process.status() == "zombie"
    except Exception:
        return False  # access denied to a running process, or it has just ended


# -- the tool ------------------------------------------------------------------------------------------


class WatchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["start", "list", "stop"] = Field(..., description="Obserwuj, pokaż obserwowane albo przestań.")
    process: str | None = Field(default=None, min_length=1, max_length=120, description="Nazwa programu albo PID.")


def _scope(args: Any, _ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "start" and not args.process:
        return ScopeAssessment(False, "processes", (), "Zablokowano.", denial_reason="Podaj nazwę programu albo PID.")
    effects = {
        "start": "Odczyt, czy proces jeszcze działa, i meldunek po jego zakończeniu.",
        "list": "Odczyt listy obserwowanych procesów.", "stop": "Koniec obserwacji procesów.",
    }  # fmt: skip
    return ScopeAssessment(True, "processes", (args.process or "procesy",), effects[args.action])


def _run(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
    watchers: Watchers = ctx.watchers
    if args.action == "start":
        found = watchers.watch(args.process)
        return {"done": True, "summary": f"Obserwacja procesu rozpoczęta: {found['name']}. Zamelduję po zakończeniu.", **found}
    if args.action == "stop":
        return {"done": True, "summary": f"Zakończono obserwacje: {watchers.unwatch()}."}
    names = [item["name"] for item in watchers.watched()]
    return {
        "done": True, "summary": f"Obserwowane procesy: {len(names)}.", **({"content": "\n".join(names)} if names else {}),
    }  # fmt: skip


def build_watch_tool() -> ToolSpec:
    return ToolSpec(
        name="system.watch_process",
        title="Obserwacja procesu",
        description="Sprawdza, czy wskazany proces jeszcze działa, i melduje jego zakończenie (R0). Niczego nie zamyka.",
        short_description="Meldunek po zakończeniu procesu",
        examples=("obserwuj proces node i zamelduj po zakończeniu", "watch process ffmpeg and tell me when it ends"),
        tags=("obserwuj proces", "zamelduj po zakończeniu", "watch process"),
        risk_level=RiskLevel.R0,
        args_model=WatchArgs,
        required_capabilities=frozenset({"watchers"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=10.0,
        scope_validator=_scope,
        handler=_run,
        verifier=lambda _args, output, _ctx: VerificationOutcome(output.get("done") is True, "Zakończono."),
        availability_check=lambda ctx: (ctx.watchers is not None, None),
    )
