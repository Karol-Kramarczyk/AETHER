"""Host services: the backend side of the built-in plugins (see ``aether.plugins.host_api``)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator

from aether.browser.ssrf import default_dns_resolver
from aether.core.reminders import ReminderService
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import dev_ports, git_pulse, klipper, net_pulse, qr_files, rss, sentinel
from aether.plugins.host.cube import CubeService
from aether.plugins.host.duplicates import SKIPPED_FOLDERS, DuplicateFinder
from aether.plugins.host.file_organizer import FileOrganizer
from aether.plugins.host.flashcards import FlashcardService
from aether.plugins.host.focus import FocusService
from aether.plugins.host.gcode import GcodeInspector
from aether.plugins.host.git_scribe import GitScribe
from aether.plugins.host.habits import HabitService
from aether.plugins.host.http_scratchpad import HttpScratchpad
from aether.plugins.host.log_tailer import SUFFIXES as LOG_SUFFIXES
from aether.plugins.host.log_tailer import LogTailer
from aether.plugins.host.markdown_docs import MarkdownService
from aether.plugins.host.netguard import client, fetch_public, lan_address_problem, public_url_problem
from aether.plugins.host.notes import NotesService
from aether.plugins.host.sqlite_inspector import SUFFIXES as SQLITE_SUFFIXES
from aether.plugins.host.sqlite_inspector import SqliteInspector
from aether.plugins.host.study_pdf import StudyPdf
from aether.plugins.host.weather import WeatherService
from aether.plugins.host_api import HOST_SERVICES
from aether.tools.models import RISK_LEVEL_ORDER, RiskLevel, ToolExecutionError
from aether.tools.user_paths import file_problem, folder_problem, resolve_local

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
    distractors: list[str] = Field(
        default=[], max_length=30, title="Rozpraszacze: programy (steam.exe) lub słowa z tytułu okna (jeden w wierszu)"
    )

    @field_validator("distractors")
    @classmethod
    def _check(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(item.strip()[:80] for item in value if item.strip()))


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


def _paths(value: list[str], problem: Callable[[str], str | None]) -> list[str]:
    """Checked and written the way Windows spells them."""
    found: list[str] = []
    for raw in value:
        if not raw.strip():
            continue
        if reason := problem(raw):
            raise ValueError(f"{raw[:160]}: {reason}")
        path = str(resolve_local(raw))
        if path not in found:
            found.append(path)
    return found


def _protected(info: ValidationInfo) -> tuple[Path, ...]:
    return (info.context or {}).get("protected", ())


class NetPulseConfig(_Strict):
    hosts: list[str] = Field(
        default=["one.one.one.one:443", "dns.google:443"], max_length=10, title="Hosty (nazwa:port; porty 443, 80 lub 53)"
    )

    @field_validator("hosts")
    @classmethod
    def _check(cls, value: list[str]) -> list[str]:
        found = []
        for item in value:
            if not item.strip():
                continue
            try:
                host, port = net_pulse.parse_host(item)
            except ValueError as exc:
                raise ValueError(f"{item[:80]}: {exc}") from exc
            # One port for each host, so that the list cannot become a port scan.
            if host in {entry.rsplit(":", 1)[0] for entry in found}:
                raise ValueError(f"{host}: ten host już jest na liście")
            found.append(f"{host}:{port}")
        return found


class SqliteConfig(_Strict):
    databases: list[str] = Field(default=[], max_length=10, title="Pliki baz SQLite (pełna ścieżka, jeden w wierszu)")

    @field_validator("databases")
    @classmethod
    def _check(cls, value: list[str], info: ValidationInfo) -> list[str]:
        return _paths(value, lambda raw: file_problem(raw, SQLITE_SUFFIXES, _protected(info)))


class OrganizerConfig(_Strict):
    folders: list[str] = Field(default=[], max_length=10, title="Foldery do porządkowania (pełna ścieżka, jeden w wierszu)")

    @field_validator("folders")
    @classmethod
    def _check(cls, value: list[str], info: ValidationInfo) -> list[str]:
        return _paths(value, lambda raw: folder_problem(raw, _protected(info)))


class DuplicatesConfig(_Strict):
    folders: list[str] = Field(default=[], max_length=10, title="Foldery do przeszukania (pełna ścieżka, jeden w wierszu)")

    @field_validator("folders")
    @classmethod
    def _check(cls, value: list[str], info: ValidationInfo) -> list[str]:
        found = _paths(value, lambda raw: folder_problem(raw, _protected(info)))
        for path in found:
            if SKIPPED_FOLDERS.intersection(part.lower() for part in Path(path).parts):
                raise ValueError(f"{path[:160]}: to folder programu, środowiska albo kwarantanny")
        return found


class StudyPdfConfig(_Strict):
    folder: str = Field(default="", max_length=300, title="Folder na karty (puste = folder roboczy AETHER-a)")

    @field_validator("folder")
    @classmethod
    def _check(cls, value: str, info: ValidationInfo) -> str:
        return next(iter(_paths([value], lambda raw: folder_problem(raw, _protected(info)))), "")


class GcodeConfig(_Strict):
    folder: str = Field(default="", max_length=300, title="Folder z plikami G-code")
    bed_x: int = Field(default=220, ge=50, le=1000, title="Stół X (mm)")
    bed_y: int = Field(default=220, ge=50, le=1000, title="Stół Y (mm)")
    height: int = Field(default=250, ge=50, le=1000, title="Wysokość Z (mm)")
    clip_margin: int = Field(default=10, ge=0, le=60, title="Strefa klipsów przy Y_max (mm, 0 = bez)")

    @field_validator("folder")
    @classmethod
    def _check(cls, value: str, info: ValidationInfo) -> str:
        return next(iter(_paths([value], lambda raw: folder_problem(raw, _protected(info)))), "")


class HttpConfig(_Strict):
    allow_local: bool = Field(default=False, title="Pozwól na adresy tego komputera i sieci domowej (poza portami AETHER-a)")


class LogConfig(_Strict):
    files: list[str] = Field(default=[], max_length=10, title="Pliki .log lub .txt (pełna ścieżka, jeden w wierszu)")

    @field_validator("files")
    @classmethod
    def _check(cls, value: list[str], info: ValidationInfo) -> list[str]:
        return _paths(value, lambda raw: file_problem(raw, LOG_SUFFIXES, _protected(info)))


class EventsConfig(_Strict):
    events: list[str] = Field(default=[], max_length=20, title="Odliczanie: data i nazwa (2027-06-25 Wakacje, jedno w wierszu)")

    @field_validator("events")
    @classmethod
    def _check(cls, value: list[str]) -> list[str]:
        found = []
        for item in value:
            if not item.strip():
                continue
            day, _, name = item.strip().partition(" ")
            try:
                found.append(f"{date.fromisoformat(day).isoformat()} {' '.join(name.split())[:60] or 'Wydarzenie'}")
            except ValueError as exc:
                raise ValueError(f"{item[:80]}: zacznij od daty RRRR-MM-DD") from exc
        return found


CONFIG_MODELS: dict[str, type[_Strict]] = {
    "duplicate-finder": DuplicatesConfig, "study-pdf": StudyPdfConfig, "git-scribe": GitPulseConfig,
    "git-pulse": GitPulseConfig, "weather-openmeteo": WeatherConfig, "system-sentinel": SentinelConfig,
    "focus-tracker": FocusConfig, "klipper-monitor": KlipperConfig, "metronome-studio": MetronomeConfig,
    "rss-digest": RssConfig, "net-pulse": NetPulseConfig, "sqlite-inspector": SqliteConfig,
    "file-organizer": OrganizerConfig, "gcode-inspector": GcodeConfig, "http-scratchpad": HttpConfig,
    "regex-log-tailer": LogConfig, "cron-date-lab": EventsConfig,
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


class _Database(_Strict):
    database: str = Field(default="", max_length=400)


class _Query(_Strict):
    database: str = Field(..., max_length=400)
    sql: str = Field(..., min_length=1, max_length=4000)


class _Preview(_Strict):
    folder: str = Field(default="", max_length=400)
    by: Literal["type", "date"] = "type"
    collect_duplicates: bool = False


class _Ref(_Strict):
    ref: str = Field(..., pattern=r"^[0-9a-f]{32}$")


class _Picked(_Ref):
    picked: str = Field(..., min_length=1, max_length=20000, pattern=r"^[0-9]{1,6}(,[0-9]{1,6})*$")


class _Folder(_Strict):
    folder: str = Field(default="", max_length=400)


class _Repository(_Strict):
    repository: str = Field(default="", max_length=400)


class _Card(_Strict):
    title: str = Field(default="", max_length=200)
    text: str = Field(..., max_length=20000)


class _CardFile(_Card):
    name: str = Field(default="", max_length=120)


class _CardSource(_Strict):
    source: str = Field(..., min_length=1, max_length=300)


class _CardOpen(_Ref):
    folder: bool = False


class _Code(_Strict):
    rows: list[str] = Field(..., min_length=1, max_length=200)


class _GcodeFile(_Strict):
    name: str = Field(..., min_length=1, max_length=255)


class _GcodeLayer(_GcodeFile):
    number: int = Field(..., ge=1, le=100000)


class _Deck(_Strict):
    deck: str = Field(default="", max_length=60)


class _CardSearch(_Deck):
    query: str = Field(default="", max_length=200)


class _CardReview(_Strict):
    card_id: int = Field(..., ge=1)
    grade: Literal["again", "hard", "good", "easy"]


class _CardSave(_Deck):
    front: str = Field(..., max_length=2000)
    back: str = Field(..., max_length=2000)
    card_id: int | None = Field(default=None, ge=1)


class _CardId(_Strict):
    card_id: int = Field(..., ge=1)


class _CardImport(_Deck):
    text: str = Field(..., max_length=40000)
    format: Literal["csv", "markdown"] = "csv"


class _Request(_Strict):
    method: Literal["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str = Field(..., min_length=1, max_length=2000)
    headers: str = Field(default="", max_length=8000)
    body: str = Field(default="", max_length=20000)


class _HabitName(_Strict):
    name: str = Field(..., min_length=1, max_length=60)


class _HabitCheck(_Strict):
    habit_id: int | None = Field(default=None, ge=1)
    name: str = Field(default="", max_length=60)
    day: date | None = None
    done: bool = True


class _HabitArchive(_Strict):
    habit_id: int = Field(..., ge=1)
    restore: bool = False


class _Log(_Strict):
    file: str = Field(default="", max_length=400)
    text: str = Field(default="", max_length=200)
    regex: bool = False
    level: Literal["", "DEBUG", "INFO", "WARN", "ERROR"] = ""
    lines: int = Field(default=200, ge=10, le=500)
    minutes: int = Field(default=60, ge=1, le=10080)


class _Trash(_Strict):
    trash: bool = False


class _DocId(_Strict):
    doc_id: int = Field(..., ge=1)


class _DocTrash(_DocId):
    restore: bool = False


class _DocSave(_Strict):
    title: str = Field(default="", max_length=200)
    content: str = Field(..., max_length=40000)
    doc_id: int | None = Field(default=None, ge=1)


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
        protected: tuple[Path, ...] = (),
        own_ports: Callable[[], set[int]] = set,
        describe_locally: Callable[[str, str], tuple[str, str] | None] = lambda _system, _text: None,
        notes_dir: Path | None = None,
        count: Callable[[str], None] = lambda _kind: None,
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
        self.protected = tuple(path.resolve() for path in protected)
        self.net = net_pulse.NetPulse(self._resolver)
        self.sqlite = SqliteInspector(self.protected)
        self.files = FileOrganizer(self.protected)
        self.duplicates = DuplicateFinder(store, self.protected, lambda: count("tidy"))
        self.scribe = GitScribe(describe_locally, generate_text, lambda: count("scribe"))
        self.gcode = GcodeInspector(self.protected)
        self.cards = FlashcardService(store)
        self.requests = HttpScratchpad(self.http, self._resolver, own_ports)
        self.habits = HabitService(store)
        self.logs = LogTailer(self.protected)
        self.markdown = MarkdownService(store, export_dir)
        self.study = StudyPdf(self.markdown, notes_dir, export_dir / "karty", self.protected)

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
            "net.status": (_None, lambda _a: net_pulse.interfaces()),
            "net.measure": (_None, lambda _a: self.net.measure(self.config("net-pulse").hosts)),
            "sqlite.tables": (_Database, lambda a: self.sqlite.tables(self.config("sqlite-inspector").databases, a.database)),
            "sqlite.query": (
                _Query, lambda a: self.sqlite.query(self.config("sqlite-inspector").databases, a.database, a.sql)
            ),
            "files.preview": (
                _Preview,
                lambda a: self.files.preview(self.config("file-organizer").folders, a.folder, a.by, a.collect_duplicates),
            ),
            "files.move": (_Ref, lambda a: self.files.move(a.ref)),
            "files.undo": (_Ref, lambda a: self.files.undo(a.ref)),
            "duplicates.scan": (
                _Folder, lambda a: self.duplicates.scan(self.config("duplicate-finder").folders, a.folder)
            ),
            "duplicates.quarantine": (_Picked, lambda a: self.duplicates.quarantine(a.ref, a.picked)),
            "duplicates.undo": (_Ref, lambda a: self.duplicates.undo(a.ref)),
            "scribe.status": (
                _Repository, lambda a: self.scribe.status(self.config("git-scribe").repositories, a.repository)
            ),
            "scribe.describe": (
                _Repository, lambda a: self.scribe.describe(self.config("git-scribe").repositories, a.repository)
            ),
            "scribe.result": (_Ref, lambda a: self.scribe.result(a.ref)),
            "scribe.cloud": (
                _Repository, lambda a: self.scribe.describe_in_cloud(self.config("git-scribe").repositories, a.repository)
            ),
            "card.sources": (_None, lambda _a: self.study.sources(self.config("study-pdf").folder)),
            "card.load": (_CardSource, lambda a: self.study.load(a.source)),
            "card.preview": (_Card, lambda a: self.study.preview(a.title, a.text)),
            "card.save": (_CardFile, lambda a: self.study.save(self.config("study-pdf").folder, a.title, a.text, a.name)),
            "card.open": (_CardOpen, lambda a: self.study.open(a.ref, a.folder)),
            "qr.save": (_Code, lambda a: qr_files.save(export_dir / "kody", a.rows)),
            "gcode.files": (_None, lambda _a: self.gcode.files(self.config("gcode-inspector").folder)),
            "gcode.inspect": (_GcodeFile, self._gcode),
            "gcode.layer": (_GcodeLayer, lambda a: self.gcode.layer(self.config("gcode-inspector").folder, a.name, a.number)),
            "cards.overview": (_None, lambda _a: self.cards.overview()),
            "cards.study": (_Deck, lambda a: self.cards.study(a.deck)),
            "cards.search": (_CardSearch, lambda a: self.cards.search(a.query, a.deck)),
            "cards.review": (_CardReview, lambda a: self.cards.review(a.card_id, a.grade)),
            "cards.save": (_CardSave, lambda a: self.cards.save(a.deck, a.front, a.back, a.card_id)),
            "cards.remove": (_CardId, lambda a: self.cards.remove(a.card_id)),
            "cards.import": (_CardImport, lambda a: self.cards.import_cards(a.deck, a.text, a.format)),
            "http.prepare": (
                _Request,
                lambda a: self.requests.prepare(a.method, a.url, a.headers, a.body, self.config("http-scratchpad").allow_local),
            ),
            "http.fetch": (_Ref, lambda a: self._request(a.ref, changes_data=False)),
            "http.send": (_Ref, lambda a: self._request(a.ref, changes_data=True)),
            "habits.overview": (_None, lambda _a: self.habits.overview()),
            "habits.add": (_HabitName, lambda a: self.habits.add(a.name)),
            "habits.check": (_HabitCheck, lambda a: self.habits.check(a.habit_id, a.name, a.day, a.done)),
            "habits.archive": (_HabitArchive, lambda a: self.habits.archive(a.habit_id, a.restore)),
            "log.tail": (
                _Log,
                lambda a: self.logs.tail(
                    self.config("regex-log-tailer").files, a.file, a.text, a.regex, a.level, a.lines, a.minutes
                ),
            ),
            "markdown.list": (_Trash, lambda a: self.markdown.list(a.trash)),
            "markdown.open": (_DocId, lambda a: self.markdown.open(a.doc_id)),
            "markdown.save": (_DocSave, lambda a: self.markdown.save(a.title, a.content, a.doc_id)),
            "markdown.trash": (_DocTrash, lambda a: self.markdown.trash(a.doc_id, a.restore)),
            "markdown.export": (_DocId, lambda a: self.markdown.export(a.doc_id)),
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
        config = CONFIG_MODELS[plugin_id].model_validate(values, context={"protected": self.protected})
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

    def _gcode(self, args: _GcodeFile) -> dict[str, Any]:
        config = self.config("gcode-inspector")
        return self.gcode.inspect(
            config.folder, args.name, bed_x=config.bed_x, bed_y=config.bed_y, height=config.height,
            clip_margin=config.clip_margin,
        )  # fmt: skip

    def _request(self, ref: str, *, changes_data: bool) -> dict[str, Any]:
        return self.requests.run(ref, self.config("http-scratchpad").allow_local, changes_data=changes_data)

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
        if (plugin_id, tool) == ("git-scribe", "describe_cloud"):
            effect = (
                f"Wysłanie do Google Gemini przygotowanych zmian (git diff --staged) z repozytorium {args['repository']}. "
                "Pliki .env są pomijane, a wiersze wyglądające na sekrety zamaskowane."
            )
            return effect, None
        if (plugin_id, tool) == ("duplicate-finder", "quarantine"):
            return self.duplicates.describe(args["ref"], args["picked"]), None
        describe = {
            ("duplicate-finder", "undo"): self.duplicates.describe_undo,
            ("file-organizer", "move"): self.files.describe, ("file-organizer", "undo"): self.files.describe_undo,
            ("http-scratchpad", "send"): self.requests.describe,
        }.get((plugin_id, tool))  # fmt: skip
        if describe is not None:
            return describe(args["ref"]), None
        return "", None
