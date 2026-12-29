"""Host services: the backend side of the built-in plugins (see ``aether.plugins.host_api``)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from aether.browser.ssrf import default_dns_resolver
from aether.core.reminders import ReminderService
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import dev_ports, git_pulse, klipper, rss, sentinel
from aether.plugins.host.cube import CubeService
from aether.plugins.host.focus import FocusService
from aether.plugins.host.netguard import client, fetch_public, lan_address_problem, public_url_problem
from aether.plugins.host.notes import NotesService
from aether.plugins.host.weather import WeatherService
from aether.plugins.host_api import HOST_SERVICES
from aether.tools.models import RISK_LEVEL_ORDER, RiskLevel, ToolExecutionError

_CONFIG_PREFIX = "plugins.config."
CubeEvent = Literal["2x2", "3x3", "Pyraminx", "Megaminx"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# -- settings the user edits in the Plugin Hub ---------------------------------------------------


class GitPulseConfig(_Strict):
    repositories: list[str] = Field(default=[], max_length=10, title="Repozytoria (pełna ścieżka, jedna w wierszu)")

    @field_validator("repositories")
    @classmethod
    def _check(cls, value: list[str]) -> list[str]:
        paths = list(dict.fromkeys(item.strip().strip('"') for item in value if item.strip()))
        for path in paths:
            if problem := git_pulse.repository_problem(path):
                raise ValueError(f"{path[:120]}: {problem}")
        return paths


class WeatherConfig(_Strict):
    city: str = Field(default="", max_length=80, title="Miejscowość")


class SentinelConfig(_Strict):
    monitor: bool = Field(default=True, title="Ostrzegaj dymkiem przy Orbie")
    ram_percent: int = Field(default=90, ge=50, le=99, title="RAM powyżej (%)")
    ram_seconds: int = Field(default=15, ge=5, le=600, title="… przez (s)")
    cpu_percent: int = Field(default=95, ge=50, le=100, title="Procesor powyżej (%)")
    cpu_seconds: int = Field(default=120, ge=10, le=3600, title="… przez (s)")
    disk_free_gb: int = Field(default=10, ge=1, le=1000, title="Wolny dysk poniżej (GB)")
    gpu_temperature_c: int = Field(default=87, ge=60, le=110, title="Karta graficzna powyżej (°C)")


class FocusConfig(_Strict):
    minutes: int = Field(default=25, ge=1, le=240, title="Domyślna długość (min)")
    break_minutes: int = Field(default=5, ge=0, le=60, title="Przerwa po sesji (min, 0 = bez)")
    mute_notifications: bool = Field(default=False, title="Podczas skupienia nie pokazuj ostrzeżeń o systemie")


class KlipperConfig(_Strict):
    address: str = Field(default="", max_length=15, title="Adres IP drukarki w sieci domowej")
    port: int = Field(default=7125, ge=1, le=65535, title="Port Moonrakera")

    @field_validator("address")
    @classmethod
    def _check(cls, value: str) -> str:
        value = value.strip()
        if value and (problem := lan_address_problem(value)):
            raise ValueError(problem)
        return value


class MetronomeConfig(_Strict):
    bpm: int = Field(default=100, ge=30, le=240, title="Tempo (BPM)")
    meter: Literal["2/4", "3/4", "4/4", "6/8"] = Field(default="4/4", title="Metrum")


class RssConfig(_Strict):
    feeds: list[str] = Field(default=[], max_length=20, title="Adresy kanałów RSS/Atom (jeden w wierszu)")

    @field_validator("feeds")
    @classmethod
    def _check(cls, value: list[str]) -> list[str]:
        urls = list(dict.fromkeys(item.strip() for item in value if item.strip()))
        for url in urls:
            if problem := public_url_problem(url):
                raise ValueError(f"{url[:120]}: {problem}")
        return urls


CONFIG_MODELS: dict[str, type[_Strict]] = {
    "git-pulse": GitPulseConfig, "weather-openmeteo": WeatherConfig, "system-sentinel": SentinelConfig,
    "focus-tracker": FocusConfig, "klipper-monitor": KlipperConfig, "metronome-studio": MetronomeConfig,
    "rss-digest": RssConfig,
}  # fmt: skip


# -- arguments of the services -------------------------------------------------------------------


class _None(_Strict):
    pass


class _PortFilter(_Strict):
    port: int | None = Field(default=None, ge=1, le=65535)


class _PortHolder(_Strict):
    port: int = Field(..., ge=1, le=65535)
    pid: int = Field(..., ge=1)


class _City(_Strict):
    city: str = Field(default="", max_length=80)
    inflected: bool = False


class _NoteSearch(_Strict):
    query: str = Field(default="", max_length=200)
    tag: str = Field(default="", max_length=30)
    trash: bool = False


class _NoteSave(_Strict):
    content: str = Field(..., max_length=20000)
    tags: str = Field(default="", max_length=200)
    note_id: int | None = Field(default=None, ge=1)


class _NotePin(_Strict):
    note_id: int = Field(..., ge=1)
    pinned: bool = True


class _NoteTrash(_Strict):
    note_id: int = Field(..., ge=1)
    restore: bool = False


class _FocusStart(_Strict):
    minutes: int | None = Field(default=None, ge=1, le=240)
    label: str = Field(default="", max_length=80)


class _CubeSession(_Strict):
    event: CubeEvent = "3x3"


class _CubeSave(_CubeSession):
    seconds: float = Field(..., gt=0, lt=36000, allow_inf_nan=False)
    penalty: Literal["none", "+2", "dnf"] = "none"
    scramble: str = Field(default="", max_length=600)


class _CubeUndo(_CubeSession):
    whole_session: bool = False


class HostServices:
    """Runs a declared service with validated arguments and keeps the settings of the built-in plugins."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        reminders: ReminderService,
        export_dir: Path,
        generate_text: Callable[[str, str], tuple[str, str]],
        transport: httpx.BaseTransport | None = None,
        dns_resolver: Callable[[str], list[str]] | None = None,
        sentinel_enabled: Callable[[], bool] = lambda: False,
    ) -> None:
        self._store = store
        self._generate = generate_text
        self._resolver = dns_resolver or default_dns_resolver
        self._lock = threading.Lock()
        self.http = lambda: client(transport)
        self.weather = WeatherService(self.http)
        self.notes = NotesService(store, export_dir)
        self.focus = FocusService(store, reminders)
        self.cube = CubeService(store)

        def monitor_config() -> BaseModel | None:
            config = self.config("system-sentinel") if sentinel_enabled() else None
            return config if config is not None and config.monitor else None

        def muted() -> bool:
            return self.config("focus-tracker").mute_notifications and self.focus.running()

        self.monitor = sentinel.SentinelMonitor(monitor_config, muted=muted)
        self._services: dict[str, tuple[type[_Strict], Callable[[Any], dict[str, Any]]]] = {
            "git.pulse": (_None, lambda _a: git_pulse.pulse(self.config("git-pulse").repositories)),
            "ports.list": (_PortFilter, lambda a: dev_ports.list_ports(a.port)),
            "ports.kill": (_PortHolder, lambda a: dev_ports.end_process(a.port, a.pid)),
            "weather.forecast": (_City, self._forecast),
            "system.snapshot": (_None, lambda _a: sentinel.snapshot()),
            "notes.search": (_NoteSearch, lambda a: self.notes.search(a.query, a.tag, a.trash)),
            "notes.save": (_NoteSave, lambda a: self.notes.save(a.content, a.tags, a.note_id)),
            "notes.pin": (_NotePin, lambda a: self.notes.pin(a.note_id, a.pinned)),
            "notes.trash": (_NoteTrash, lambda a: self.notes.trash(a.note_id, a.restore)),
            "notes.export": (_None, lambda _a: self.notes.export()),
            "focus.start": (_FocusStart, self._start_focus),
            "focus.stop": (_None, lambda _a: self.focus.stop()),
            "focus.stats": (_None, lambda _a: self.focus.stats()),
            "klipper.status": (_None, self._printer),
            "cube.save": (_CubeSave, lambda a: self.cube.save(a.event, a.seconds, a.penalty, a.scramble)),
            "cube.undo": (_CubeUndo, lambda a: self.cube.undo(a.event, a.whole_session)),
            "cube.session": (_CubeSession, lambda a: self.cube.session(a.event)),
            "rss.fetch": (_None, lambda _a: self._feeds()),
            "rss.summary": (_None, self._feed_summary),
        }

    def call(self, plugin_id: str, name: str, params: dict[str, Any], granted: RiskLevel) -> dict[str, Any]:
        """Run a service for the plugin that owns it; ``granted`` is the risk level the user agreed to."""
        service = HOST_SERVICES.get(name)
        if service is None or service.owner != plugin_id or name not in self._services:
            raise ToolExecutionError(f"Plugin '{plugin_id}' nie ma dostępu do usługi '{name}'.")
        if RISK_LEVEL_ORDER[RiskLevel(service.risk)] > RISK_LEVEL_ORDER[granted]:
            raise ToolExecutionError(f"Usługa '{name}' wymaga poziomu {service.risk}, a narzędzie ma {granted.value}.")
        model, run = self._services[name]
        try:
            args = model.model_validate(params)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise ToolExecutionError(f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from exc
        return run(args)

    # -- settings ----------------------------------------------------------------------------

    def config(self, plugin_id: str) -> Any:
        """Saved settings over the defaults.

        Checked only when they are saved: a repository that was moved since then stays on the list and shows its own
        error, and addresses are checked again by the service right before every connection.
        """
        model = CONFIG_MODELS[plugin_id]
        raw = self._store.get_setting(f"{_CONFIG_PREFIX}{plugin_id}")
        try:
            saved = json.loads(raw) if raw else {}
        except ValueError:
            saved = {}
        known = {key: value for key, value in saved.items() if key in model.model_fields}
        return model.model_construct(**(model().model_dump() | known))

    def save_config(self, plugin_id: str, values: dict[str, Any]) -> Any:
        config = CONFIG_MODELS[plugin_id].model_validate(values)
        with self._lock:
            self._store.set_setting(f"{_CONFIG_PREFIX}{plugin_id}", config.model_dump_json())
        return config

    # -- services that combine settings and arguments ----------------------------------------

    def _forecast(self, args: _City) -> dict[str, Any]:
        return self.weather.forecast(args.city or self.config("weather-openmeteo").city, inflected=args.inflected)

    def _start_focus(self, args: _FocusStart) -> dict[str, Any]:
        config = self.config("focus-tracker")
        return self.focus.start(args.minutes or config.minutes, args.label, config.break_minutes)

    def _printer(self, _args: _None) -> dict[str, Any]:
        config = self.config("klipper-monitor")
        with self.http() as http:
            return klipper.printer_status(http, config.address, config.port)

    def _feeds(self) -> dict[str, Any]:
        with self.http() as http:
            return rss.digest(
                self.config("rss-digest").feeds, lambda url: fetch_public(http, url, resolver=self._resolver)
            )

    def _feed_summary(self, _args: _None) -> dict[str, Any]:
        items = self._feeds()["items"]
        if not items:
            raise ToolExecutionError("Kanały nie mają wpisów do streszczenia.")
        text, model = self._generate(rss.SUMMARY_PROMPT, rss.as_prompt(items))
        return {"content": text, "model": model, "item_count": len(items), "summary": text}

    # -- consent texts -----------------------------------------------------------------------

    def consent(self, plugin_id: str, tool: str, args: dict[str, Any]) -> tuple[str, str | None]:
        """What the user is asked about for an R2 tool, and the reason when it must be refused (R4)."""
        if (plugin_id, tool) == ("dev-ports", "kill_process"):
            row = dev_ports.holder(args["port"], args["pid"])
            effect = f"Zakończenie programu {row['process']} (PID {row['pid']}), który zajmuje port {row['port']}."
            return effect, row["protected"] and f"Zablokowano (R4): {row['process']} to {row['protected']}."
        if (plugin_id, tool) == ("rss-digest", "summarize"):
            count = len(self.config("rss-digest").feeds)
            return f"Pobranie wpisów z {count} kanałów i wysłanie tytułów oraz skrótów do Google Gemini.", None
        return "", None
