"""One JSON file with the user's settings and notes. Built from an allowlist, so a secret has no way in.

Never exported: API keys, the session token, conversations, consent and security logs, enabled plugins, permission
settings, folders AETHER may use and anything else that could widen its rights when the file is imported.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from aether.ai.custom_prompt import MAX_INSTRUCTIONS
from aether.config.secret_scan import looks_like_secret
from aether.core.memory.playbooks import PlaybookService, PlaybookValidationError
from aether.core.scenes import SceneError, SceneInput, SceneService
from aether.core.tasks.computer_commands import fold
from aether.core.watchers import WatcherConfig
from aether.core.window_context import ContextRule, ContextRules, WindowContext
from aether.core.workspaces import MAX_WINDOWS, MAX_WORKSPACES
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import HostServices
from aether.tools.models import ToolExecutionError
from aether.voice.dsp import VOICE_EFFECTS
from aether.voice.text_normalizer import checked_pronunciations

VERSION = 1
# Appearance and comfort only; each value is checked again when it is imported.
_BOOL = frozenset({"true", "false"})
# The same list as in the desktop settings and in the shell; importing it from the API would be circular.
_SHORTCUTS = frozenset(
    {"Ctrl+Shift+M", "Ctrl+Alt+M", "Ctrl+Alt+N", "Ctrl+Alt+E", "Ctrl+Alt+G", "Ctrl+Alt+Q", "Ctrl+Shift+E", "Ctrl+Alt+F8", "F8",
     "disabled"}
)  # fmt: skip
_SETTINGS: dict[str, Callable[[str], bool]] = {
    "ai.response_style": lambda v: v in {"short", "normal", "detailed"},
    "ai.persona": lambda v: v in {"konkret", "nauczyciel", "senior_dev", "minimal"},
    "ai.persona_mode": lambda v: v in {"protocol", "concise", "natural"},
    "ai.custom_instructions": lambda v: len(v) <= MAX_INSTRUCTIONS and _safe(v),
    # The last two come from older versions and load as the default theme.
    "desktop.theme": lambda v: v in {"obsidian-glass", "obsidian-matte", "legacy-slate", "blueprint-midnight"},
    "desktop.accent": lambda v: v in {"theme", "violet", "ice", "emerald", "graphite"},
    "desktop.floating_orb_always_on_top": _BOOL.__contains__,
    "desktop.minimize_to_tray": _BOOL.__contains__,
    "desktop.orb_widget_enabled": _BOOL.__contains__,
    "desktop.orb_eyes_enabled": _BOOL.__contains__,
    "desktop.orb_context_bars_enabled": _BOOL.__contains__,
    "desktop.orb_live_captions_enabled": _BOOL.__contains__,
    "desktop.ui_sounds_enabled": _BOOL.__contains__,
    "desktop.auto_dnd_fullscreen": _BOOL.__contains__,
    "desktop.orb_panel_side": lambda v: v in {"right", "left"},
    "desktop.command_bar_shortcut": lambda v: v in {"Alt+P", "Ctrl+Alt+P", "Ctrl+Alt+A", "Ctrl+Alt+Space", "disabled"},
    "voice.speech_rate": lambda v: _number(v, 0.5, 2.0),
    "voice.volume": lambda v: _number(v, 0.0, 1.0),
    "voice.effect": VOICE_EFFECTS.__contains__,
    "voice.wake_alias_enabled": _BOOL.__contains__,
    "voice.mic_sounds": _BOOL.__contains__,
    "voice.stt_language": ("app", "pl", "en", "auto").__contains__,
    "voice.fast_wake_stt": _BOOL.__contains__,
    "voice.normalize_speech": _BOOL.__contains__,
    "voice.pronunciation_map": lambda v: _pronunciation_map(v),
    "watchers.config": lambda v: _watchers(v),
    "desktop.mic_shortcut": _SHORTCUTS.__contains__,
    "desktop.scene_shortcut": _SHORTCUTS.__contains__,
    "desktop.context_shortcut": _SHORTCUTS.__contains__,
}


def _pronunciation_map(value: str) -> bool:
    try:
        return _safe(value) and checked_pronunciations(json.loads(value)) is not None
    except (ValueError, AttributeError):
        return False


def _watchers(value: str) -> bool:
    try:
        return WatcherConfig.model_validate_json(value) is not None
    except ValueError:
        return False


def _number(value: str, low: float, high: float) -> bool:
    try:
        return low <= float(value) <= high
    except ValueError:
        return False


class BackupError(ValueError):
    """The file cannot be used; the message is shown to the user."""


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoteItem(_Item):
    content: str = Field(..., min_length=1, max_length=20000)
    tags: str = Field(default="", max_length=200)
    pinned: bool = False


class CardItem(_Item):
    deck: str = Field(..., min_length=1, max_length=60)
    front: str = Field(..., min_length=1, max_length=2000)
    back: str = Field(..., min_length=1, max_length=2000)
    ease: float = Field(default=2.5, ge=1.3, le=3.5)
    interval_days: float = Field(default=0, ge=0, le=3650)
    due_at: float = Field(default=0, ge=0, le=1e11)
    reps: int = Field(default=0, ge=0, le=100000)


class HabitItem(_Item):
    name: str = Field(..., min_length=1, max_length=60)
    days: list[date] = Field(default=[], max_length=5000)


class DocumentItem(_Item):
    title: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., max_length=40000)


class PlaybookItem(_Item):
    trigger_pattern: str = Field(..., min_length=2, max_length=240)
    steps: list[str] = Field(..., min_length=1, max_length=20)
    avoid_errors: str = Field(default="", max_length=1000)


class WindowItem(_Item):
    key: str = Field(..., min_length=1, max_length=120)
    rect: tuple[int, int, int, int]
    state: Literal["normal", "maximized", "minimized"]


class WorkspaceItem(_Item):
    name: str = Field(..., min_length=2, max_length=60)
    windows: list[WindowItem] = Field(..., min_length=1, max_length=MAX_WINDOWS)
    volume: int | None = Field(default=None, ge=0, le=100)


class ExtensionBackupItem(_Item):
    id: str = Field(..., min_length=2, max_length=60)
    version: str = Field(..., min_length=1, max_length=40)
    source: str = Field(default="local", max_length=200)
    settings: dict[str, Any] = Field(default_factory=dict)


class Backup(_Item):
    format: Literal["aether-backup"]
    version: Literal[1]
    created_at: str = Field(default="", max_length=40)
    settings: dict[str, str] = Field(default={}, max_length=50)
    notes: list[NoteItem] = Field(default=[], max_length=2000)
    flashcards: list[CardItem] = Field(default=[], max_length=20000)
    habits: list[HabitItem] = Field(default=[], max_length=200)
    documents: list[DocumentItem] = Field(default=[], max_length=500)
    playbooks: list[PlaybookItem] = Field(default=[], max_length=500)
    scenes: list[SceneInput] = Field(default=[], max_length=30)
    workspaces: list[WorkspaceItem] = Field(default=[], max_length=MAX_WORKSPACES)
    context_rules: list[ContextRule] = Field(default=[], max_length=20)
    extensions: list[ExtensionBackupItem] = Field(default=[], max_length=200)

    @field_validator("settings")
    @classmethod
    def _known(cls, value: dict[str, str]) -> dict[str, str]:
        for key, setting in value.items():
            if key not in _SETTINGS or not _SETTINGS[key](setting):
                raise ValueError(f"niedozwolone ustawienie „{key[:60]}”")
        return value


def _safe(*texts: str) -> bool:
    return not any(looks_like_secret(text) for text in texts)


class BackupService:
    def __init__(
        self,
        store: SQLiteStore,
        host: HostServices,
        *,
        scenes: SceneService,
        playbooks: PlaybookService,
        context: WindowContext,
        directory: Path,
        on_imported: Callable[[dict[str, str]], None] = lambda _settings: None,
    ) -> None:
        self._store = store
        self._host = host
        self._scenes = scenes
        self._playbooks = playbooks
        self._context = context
        self._directory = directory
        self._on_imported = on_imported

    def build(self) -> Backup:
        """Entries that look like secrets are left out even if they got into the database some other way."""
        with self._store.transaction() as conn:
            notes = conn.execute("SELECT * FROM plugin_notes WHERE deleted_at IS NULL ORDER BY id;").fetchall()
            cards = conn.execute("SELECT * FROM flashcards ORDER BY id;").fetchall()
            habits = conn.execute("SELECT * FROM habits WHERE archived = 0 ORDER BY id;").fetchall()
            days = conn.execute("SELECT * FROM habit_days ORDER BY day;").fetchall()
            documents = conn.execute("SELECT * FROM markdown_docs WHERE deleted_at IS NULL ORDER BY id;").fetchall()
            layouts = conn.execute("SELECT * FROM workspaces ORDER BY created_at, rowid;").fetchall()
            ext_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='installed_extensions';"
            ).fetchone()
            extensions_rows = (
                conn.execute("SELECT id, version, source FROM installed_extensions ORDER BY id;").fetchall()
                if ext_table
                else []
            )
        saved = {key: self._store.get_setting(key) for key in _SETTINGS}
        scenes = [SceneInput(name=item["name"], steps=item["steps"]) for item in self._scenes.list()]
        exported_extensions: list[ExtensionBackupItem] = []
        for row in extensions_rows:
            ext_id = str(row["id"])
            ext_source = str(row["source"])
            raw_ext_settings = self._store.get_setting(f"extensions.settings.{ext_id}")
            ext_settings: dict[str, Any] = {}
            if raw_ext_settings:
                try:
                    parsed = json.loads(raw_ext_settings)
                    if isinstance(parsed, dict):
                        ext_settings = {
                            k: v
                            for k, v in parsed.items()
                            if _safe(str(k), json.dumps(v, ensure_ascii=False))
                        }
                except json.JSONDecodeError:
                    ext_settings = {}
            if _safe(ext_id, ext_source):
                exported_extensions.append(
                    ExtensionBackupItem(
                        id=ext_id,
                        version=str(row["version"]),
                        source=ext_source,
                        settings=ext_settings,
                    )
                )
        return Backup(
            format="aether-backup",
            version=VERSION,
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
            settings={key: value for key, value in saved.items() if value is not None and _SETTINGS[key](value)},
            notes=[
                NoteItem(content=row["content"], tags=row["tags"], pinned=bool(row["pinned"]))
                for row in notes if _safe(row["content"], row["tags"])
            ],
            flashcards=[
                CardItem(**{name: row[name] for name in CardItem.model_fields})
                for row in cards if _safe(row["front"], row["back"])
            ],
            habits=[
                HabitItem(name=row["name"], days=[day["day"] for day in days if day["habit_id"] == row["id"]][-5000:])
                for row in habits if _safe(row["name"])
            ],
            documents=[
                DocumentItem(title=row["title"], content=row["content"])
                for row in documents if _safe(row["title"], row["content"])
            ],
            playbooks=[
                PlaybookItem(**{name: item[name] for name in PlaybookItem.model_fields})
                for item in self._playbooks.list_playbooks(limit=500)["playbooks"]
                if _safe(item["trigger_pattern"], *item["steps"], item["avoid_errors"])
            ],
            scenes=[scene for scene in scenes if _safe(json.dumps(scene.model_dump(), ensure_ascii=False))],
            workspaces=[
                WorkspaceItem(name=row["name"], windows=layout["windows"], volume=layout["volume"])
                for row in layouts if (layout := json.loads(row["layout_json"])) and _safe(row["name"])
            ],
            context_rules=[rule for rule in self._context.rules() if _safe(rule.title)],
            extensions=exported_extensions,
        )  # fmt: skip

    def export(self) -> dict[str, Any]:
        """Write the backup to a new file in the AETHER workspace."""
        backup = self.build()
        folder = self._directory / "kopie"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"aether-kopia-{datetime.now():%Y-%m-%d-%H%M%S}.json"
        with path.open("x", encoding="utf-8") as file:
            file.write(backup.model_dump_json(indent=2))
        return {"path": str(path), "counts": self._counts(backup)}

    @staticmethod
    def _counts(backup: Backup) -> dict[str, int]:
        return {
            name: len(getattr(backup, name))
            for name in ("settings", "notes", "flashcards", "habits", "documents", "playbooks", "scenes", "workspaces",
                         "context_rules", "extensions")
        }  # fmt: skip

    @staticmethod
    def parse(text: str) -> Backup:
        try:
            return Backup.model_validate_json(text)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"]) or "plik"
            raise BackupError(f"To nie jest poprawna kopia AETHER-a ({where}: {first['msg']}).") from exc

    def counts(self, text: str) -> dict[str, int]:
        return self._counts(self.parse(text))

    def restore(self, text: str) -> dict[str, Any]:
        """Add what is missing. Nothing is deleted, and an entry that already exists is kept as it is."""
        backup = self.parse(text)
        added: dict[str, int] = {}
        skipped = 0

        def count(name: str, done: bool) -> None:
            nonlocal skipped
            added[name] = added.get(name, 0) + int(done)
            skipped += int(not done)

        for key, value in backup.settings.items():
            self._store.set_setting(key, value)
            count("settings", True)

        with self._store.transaction() as conn:
            notes = {row["content"] for row in conn.execute("SELECT content FROM plugin_notes WHERE deleted_at IS NULL;")}
            cards = {(row["deck"], row["front"]) for row in conn.execute("SELECT deck, front FROM flashcards;")}
            documents = {
                (row["title"], row["content"])
                for row in conn.execute("SELECT title, content FROM markdown_docs WHERE deleted_at IS NULL;")
            }
            layouts = {fold(row["name"]) for row in conn.execute("SELECT name FROM workspaces;")}
        for note in backup.notes:
            if new := note.content.strip() not in notes:
                try:
                    saved = self._host.notes.save(note.content, note.tags)
                    if note.pinned:
                        self._host.notes.pin(saved["note"]["id"], True)
                except ToolExecutionError:
                    new = False
            count("notes", new)
        fresh = [card for card in backup.flashcards if (card.deck, card.front) not in cards and _safe(card.front, card.back)]
        self._host.cards.restore([card.model_dump() for card in fresh])
        added["flashcards"] = len(fresh)
        skipped += len(backup.flashcards) - len(fresh)
        for habit in backup.habits:
            count("habits", _safe(habit.name) and self._host.habits.restore(habit.name, habit.days))
        for document in backup.documents:
            if new := (document.title, document.content) not in documents:
                try:
                    self._host.markdown.save(document.title, document.content)
                except ToolExecutionError:
                    new = False
            count("documents", new)
        known = {item["trigger_pattern"].lower() for item in self._playbooks.list_playbooks(limit=500)["playbooks"]}
        for playbook in backup.playbooks:
            if new := playbook.trigger_pattern.lower() not in known:
                try:
                    self._playbooks.save_playbook(**playbook.model_dump())
                except PlaybookValidationError:
                    new = False
            count("playbooks", new)
        for scene in backup.scenes:
            try:
                self._scenes.save(scene)  # the same checks as in the editor: only R0/R1 steps from the list
                count("scenes", True)
            except SceneError:
                count("scenes", False)
        for layout in backup.workspaces:
            new = fold(layout.name) not in layouts and len(layouts) < MAX_WORKSPACES
            if new:
                layouts.add(fold(layout.name))
                body = {"windows": [item.model_dump() for item in layout.windows], "volume": layout.volume, "preferences": None}
                with self._store.transaction() as conn:
                    conn.execute(
                        "INSERT INTO workspaces (id, name, layout_json, created_at) VALUES (?, ?, ?, ?);",
                        (uuid.uuid4().hex, layout.name, json.dumps(body), datetime.now(UTC).isoformat()),
                    )
            count("workspaces", new)
        if backup.context_rules:
            rules = self._context.rules()
            wanted = [rule for rule in backup.context_rules if rule not in rules][: 20 - len(rules)]
            try:
                self._context.save_rules(ContextRules(rules=[*rules, *wanted]))
                added["context_rules"] = len(wanted)
            except ValidationError:
                added["context_rules"] = 0
            skipped += len(backup.context_rules) - added["context_rules"]
        for ext in backup.extensions:
            key = f"extensions.settings.{ext.id}"
            existing = self._store.get_setting(key)
            safe_settings = {
                k: v
                for k, v in ext.settings.items()
                if _safe(str(k), json.dumps(v, ensure_ascii=False))
            }
            if existing is None and safe_settings:
                self._store.set_setting(key, json.dumps(safe_settings, ensure_ascii=False))
                count("extensions", True)
            else:
                count("extensions", False)
        self._on_imported(backup.settings)
        self._store.record_event(
            event_type="backup_imported", source="aether.backup", message=f"Wczytano kopię ({sum(added.values())} wpisów)."
        )
        return {"added": added, "skipped": skipped, "at": time.time()}
