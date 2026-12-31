"""Scenes (macros): named lists of steps the user starts with one click, phrase or global shortcut.

A scene with an R2 or R3 step asks once, before the first step, and the consent card lists all of them.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from aether.core.tasks.computer_commands import fold, tool_step
from aether.core.tasks.models import TaskPlan
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import RiskLevel, ToolError, ToolExecutionContext, ToolScopeViolationError, max_risk_level
from aether.tools.registry import ToolRegistry

SETTING_SEEDED = "scenes.seeded"
SETTING_SEEDED_OPERATIONS = "scenes.seeded_operations"
SETTING_SHORTCUT_SCENE = "scenes.shortcut_scene"
MAX_SCENES = 30
MAX_STEPS = 10
# Clicking, typing, files and processes stay out of scenes.
SCENE_TOOLS = frozenset(
    {"windows.launch_app", "windows.audio", "windows.windows", "computer.media", "computer.open_url",
     "voice.pause_listening", "reminders.manage", "windows.workspaces", "windows.audio_mixer", "windows.audio_routing",
     "windows.system_controls", "aether.environment"}
)  # fmt: skip

DEFAULT_SCENES: tuple[tuple[str, tuple[dict[str, Any], ...]], ...] = (
    ("Tryb kodowania", (
        {"tool": "windows.launch_app", "args": {"app_id": "code"}},
        {"tool": "windows.audio", "args": {"action": "set", "volume": 25}},
        {"tool": "voice.pause_listening", "args": {}},
    )),
    ("Tryb nauki", (
        {"tool": "computer.media", "args": {"action": "stop"}},
        {"tool": "windows.audio", "args": {"action": "set", "volume": 20}},
        {"tool": "reminders.manage", "args": {"action": "create", "text": "Czas na przerwę", "in_seconds": 1500}},
    )),
    ("Cisza", (
        {"tool": "computer.media", "args": {"action": "stop"}},
        {"tool": "windows.audio", "args": {"action": "mute"}},
        {"tool": "voice.pause_listening", "args": {}},
    )),
)  # fmt: skip


# Added once also to databases that already have the scenes above.
OPERATION_SCENES: tuple[tuple[str, tuple[dict[str, Any], ...]], ...] = (
    ("Tryb Programowania", (
        {"tool": "windows.workspaces", "args": {"action": "restore_layout", "name": "Programowanie"}},
        {"tool": "windows.launch_app", "args": {"app_id": "code"}},
        {"tool": "windows.audio_mixer", "args": {"action": "set_app_volume", "app": "przeglądarka", "percent": 20}},
        {"tool": "aether.environment", "args": {"action": "ambience_start"}},
    )),
    ("Tryb Gry", (
        {"tool": "windows.system_controls", "args": {"action": "power_plan", "plan": "high_performance"}},
        {"tool": "aether.environment", "args": {"action": "dnd_on"}},
        {"tool": "windows.audio_mixer", "args": {"action": "mute_background"}},
        {"tool": "windows.audio_routing", "args": {"action": "set_default_output", "device": "słuchawki"}},
    )),
    ("Tryb Nocny", (
        {"tool": "computer.media", "args": {"action": "stop"}},
        {"tool": "aether.environment", "args": {"action": "ambience_stop"}},
        {"tool": "windows.audio_routing", "args": {"action": "mic_mute"}},
        {"tool": "windows.audio", "args": {"action": "mute"}},
        {"tool": "windows.system_controls", "args": {"action": "display_off", "delay_seconds": 1}},
    )),
    ("Powrót do normy", (
        {"tool": "windows.system_controls", "args": {"action": "power_plan", "plan": "balanced"}},
        {"tool": "aether.environment", "args": {"action": "dnd_off"}},
        {"tool": "windows.audio", "args": {"action": "unmute"}},
        {"tool": "windows.audio_mixer", "args": {"action": "unmute_background"}},
        {"tool": "windows.audio_routing", "args": {"action": "mic_unmute"}},
    )),
)  # fmt: skip


class SceneStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(..., max_length=80)
    args: dict[str, Any] = Field(default_factory=dict)


class SceneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=60)
    steps: list[SceneStep] = Field(..., min_length=1, max_length=MAX_STEPS)


class SceneError(ValueError):
    """The scene contains something that is not allowed; the message is shown to the user."""


def _step_title(tool: str, args: dict[str, Any]) -> str | None:
    """What the step really does; a consent card with "Ekran, motyw i zasilanie" would say too little."""
    action = args.get("action")
    titles = {
        ("windows.workspaces", "restore_layout"): f"Układ okien: {args.get('name')}",
        ("windows.audio_mixer", "set_app_volume"): f"Głośność programu {args.get('app')}: {args.get('percent')}%",
        ("windows.audio_mixer", "mute_background"): "Wyciszenie programów w tle",
        ("windows.audio_mixer", "unmute_background"): "Dźwięk programów w tle",
        ("windows.audio_routing", "set_default_output"): f"Wyjście dźwięku: {args.get('device')}",
        ("windows.audio_routing", "mic_mute"): "Wyciszenie mikrofonu",
        ("windows.audio_routing", "mic_unmute"): "Włączenie mikrofonu",
        ("windows.audio", "mute"): "Wyciszenie dźwięku",
        ("windows.audio", "unmute"): "Włączenie dźwięku",
        ("windows.audio", "set"): f"Głośność: {args.get('volume')}%",
        ("windows.system_controls", "display_off"): "Wygaszenie ekranu",
        ("windows.system_controls", "lock_workstation"): "Blokada komputera",
        ("windows.system_controls", "power_plan"): {
            "balanced": "Plan zasilania: zrównoważony", "high_performance": "Plan zasilania: wydajność",
            "power_saver": "Plan zasilania: oszczędzanie",
        }.get(str(args.get("plan"))),
        ("windows.system_controls", "power_action"): {
            "sleep": "Uśpienie komputera", "shutdown": "Wyłączenie komputera", "restart": "Ponowne uruchomienie komputera",
        }.get(str(args.get("power"))),
        ("windows.system_controls", "set_windows_theme"): {
            "dark": "Ciemny motyw Windows", "light": "Jasny motyw Windows",
        }.get(str(args.get("theme"))),
        ("computer.media", "stop"): "Zatrzymanie multimediów",
        ("aether.environment", "dnd_on"): "Włączenie „Nie przeszkadzać”",
        ("aether.environment", "dnd_off"): "Wyłączenie „Nie przeszkadzać”",
        ("aether.environment", "ambience_start"): "Dźwięki skupienia",
        ("aether.environment", "ambience_stop"): "Wyłączenie dźwięków skupienia",
    }  # fmt: skip
    if tool == "windows.launch_app":
        return f"Uruchomienie programu: {args.get('app_id')}"
    return titles.get((tool, str(action)))


class SceneService:
    def __init__(self, store: SQLiteStore, registry: ToolRegistry, ctx: ToolExecutionContext) -> None:
        self._store = store
        self._registry = registry
        self._ctx = ctx

    def seed(self) -> None:
        """Create the example scenes once; deleted ones never come back."""
        if self._store.get_setting(SETTING_SEEDED) is None:
            for name, steps in DEFAULT_SCENES:
                self._store.save_scene(str(uuid.uuid4()), name, list(steps))
            self._store.set_setting(SETTING_SEEDED, "true")
        if self._store.get_setting(SETTING_SEEDED_OPERATIONS) is None:
            existing = {fold(scene["name"]) for scene in self.list()}
            for name, steps in OPERATION_SCENES:
                if fold(name) not in existing and len(existing) < MAX_SCENES:
                    self._store.save_scene(str(uuid.uuid4()), name, list(steps))
                    existing.add(fold(name))
            self._store.set_setting(SETTING_SEEDED_OPERATIONS, "true")

    def list(self) -> list[dict[str, Any]]:
        return self._store.list_scenes()

    def save(self, scene: SceneInput, scene_id: str | None = None) -> dict[str, Any]:
        others = [item for item in self.list() if item["id"] != scene_id]
        if scene_id is not None and len(others) == len(self.list()):
            raise KeyError(scene_id)
        name = " ".join(scene.name.split())
        if not fold(name) or any(fold(item["name"]) == fold(name) for item in others):
            raise SceneError("Podaj nazwę, której nie ma inna scena.")
        if len(others) >= MAX_SCENES:
            raise SceneError("Osiągnięto limit 30 scen.")
        steps = [self._checked(number, step) for number, step in enumerate(scene.steps, start=1)]
        saved = {"id": scene_id or str(uuid.uuid4()), "name": name, "steps": steps}
        self._store.save_scene(saved["id"], name, steps)
        return saved

    def _checked(self, number: int, step: SceneStep) -> dict[str, Any]:
        if step.tool not in SCENE_TOOLS:
            raise SceneError(f"Krok {number}: tej akcji nie można użyć w scenie.")
        try:
            spec, _args, scope = self._registry.validate_and_assess(step.tool, step.args, self._ctx)
        except ToolScopeViolationError as exc:
            if step.tool == "windows.workspaces":
                return step.model_dump()  # the layout may be saved later; until then the step is skipped
            raise SceneError(f"Krok {number}: {exc}") from exc
        except ToolError as exc:
            raise SceneError(f"Krok {number}: {exc}") from exc
        if max_risk_level(spec.risk_level, scope.effective_risk_level) is RiskLevel.R4:
            raise SceneError(f"Krok {number}: ta akcja jest zablokowana (R4), więc nie może być w scenie.")
        return step.model_dump()

    def delete(self, scene_id: str) -> bool:
        return self._store.delete_scene(scene_id)

    def shortcut_scene(self) -> str | None:
        """Id of the scene started by the global shortcut, if it still exists."""
        chosen = self._store.get_setting(SETTING_SHORTCUT_SCENE, "")
        return chosen if any(scene["id"] == chosen for scene in self.list()) else None

    def set_shortcut_scene(self, scene_id: str | None) -> None:
        if scene_id and not any(scene["id"] == scene_id for scene in self.list()):
            raise KeyError(scene_id)
        self._store.set_setting(SETTING_SHORTCUT_SCENE, scene_id or "")

    def plan(self, scene_id: str) -> TaskPlan | None:
        scene = next((item for item in self.list() if item["id"] == scene_id), None)
        return self._plan(scene) if scene else None

    def plan_command(self, command: str) -> TaskPlan | None:
        """Planner extension for "uruchom scenę X" and "włącz tryb kodowania"."""
        words = fold(command).split()
        if len(words) > 1:  # the full name alone is enough: "powrót do normy"
            exact = next((scene for scene in self.list() if fold(scene["name"]).split() == words), None)
            if exact:
                return self._plan(exact)
        if len(words) < 2 or words[0] not in {"uruchom", "wlacz", "odpal", "aktywuj", "wykonaj"}:
            return None
        if words[1] in {"scene", "makro", "automatyzacje"}:
            words = words[1:]
        wanted = " ".join(words[1:])
        return next((self._plan(scene) for scene in self.list() if fold(scene["name"]) == wanted), None)

    def _plan(self, scene: dict[str, Any]) -> TaskPlan:
        steps = []
        for step in scene["steps"]:
            if step["tool"] not in SCENE_TOOLS:
                continue
            title = _step_title(step["tool"], step["args"]) or self._registry.get(step["tool"]).title
            planned = tool_step(title, step["tool"], dict(step["args"]))
            steps.append(planned)
        return TaskPlan(title=f"Scena: {scene['name']}", task_type="scene", supported=bool(steps), steps=tuple(steps))
