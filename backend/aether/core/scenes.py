"""Scenes (macros): named lists of safe steps the user starts with one click or phrase."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from aether.core.tasks.computer_commands import fold, tool_step
from aether.core.tasks.models import TaskPlan
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import RiskLevel, ToolError, ToolExecutionContext, max_risk_level
from aether.tools.registry import ToolRegistry

SETTING_SEEDED = "scenes.seeded"
MAX_SCENES = 30
MAX_STEPS = 10
# Only R0/R1 tools that need no consent; clicking, typing and files stay out of scenes.
SCENE_TOOLS = frozenset(
    {"windows.launch_app", "windows.audio", "windows.windows", "computer.media", "computer.open_url",
     "voice.pause_listening", "reminders.manage"}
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
        except ToolError as exc:
            raise SceneError(f"Krok {number}: {exc}") from exc
        if max_risk_level(spec.risk_level, scope.effective_risk_level) not in {RiskLevel.R0, RiskLevel.R1}:
            raise SceneError(f"Krok {number}: ta akcja wymaga osobnej zgody, więc nie może być w scenie.")
        return step.model_dump()

    def delete(self, scene_id: str) -> bool:
        return self._store.delete_scene(scene_id)

    def plan(self, scene_id: str) -> TaskPlan | None:
        scene = next((item for item in self.list() if item["id"] == scene_id), None)
        return self._plan(scene) if scene else None

    def plan_command(self, command: str) -> TaskPlan | None:
        """Planner extension for "uruchom scenę X" and "włącz tryb kodowania"."""
        words = fold(command).split()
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
            title = self._registry.get(step["tool"]).title
            planned = tool_step(title, step["tool"], dict(step["args"]))
            steps.append(planned)
        return TaskPlan(title=f"Scena: {scene['name']}", task_type="scene", supported=bool(steps), steps=tuple(steps))
