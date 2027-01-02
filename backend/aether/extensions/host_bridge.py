"""What an installed extension may ask AETHER to do. It names an action; AETHER decides how it is done.

Every action must be declared in the manifest (``host_services``). System steps never run here: they become an
ordinary task, so the Tool Registry and the Permission Manager check and, where needed, ask about each one.
"""

from __future__ import annotations

import time
from functools import cached_property
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from aether.core.knowledge_graph import MAX_NOTES, build_graph
from aether.core.tasks.computer_commands import tool_step
from aether.core.tasks.models import TaskPlan
from aether.extensions.cfop_trainer import CameraArgs, CfopTrainerService, TrainerArgs, TrainerCamera, TrainerError
from aether.extensions.manager import CAMERA_CONSENT_PREFIX, ExtensionManager, ExtensionPolicyError
from aether.extensions.page_watcher import PageWatcherArgs, PageWatcherError, R2_PAGE_WATCHER_OPS
from aether.extensions.room_sentinel import SentinelArgs, SentinelError, StartOp
from aether.tools.deep_windows import _query_nvidia_smi
from aether.tools.models import RiskLevel, ToolError, max_risk_level
from aether.tools.windows_control import APPROVED_WINDOWS_APPS

OrbSkin = Literal["default", "obsidian-eclipse", "cryo-prism", "solar-ember", "ghost-violet"]
OrbEyeStyle = Literal["classic", "round", "narrow", "soft"]
SETTING_ORB_SKIN = "desktop.orb_skin"
SETTING_ORB_EYE_STYLE = "desktop.orb_eye_style"
ORB_EXTENSION = "ultra-orb-forge"

MAX_STEPS = 10
GPU_SECONDS = 4.0  # nvidia-smi is a separate program, so it is asked less often than the rest


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrbStyleArgs(_Model):
    skin: OrbSkin
    eyes: OrbEyeStyle


class AppStep(_Model):
    kind: Literal["app"]
    app: str = Field(..., pattern=r"^[a-z]{2,20}$")


class UrlStep(_Model):
    kind: Literal["url"]
    url: str = Field(..., pattern=r"^https?://\S+$", max_length=500)


class VolumeStep(_Model):
    kind: Literal["volume"]
    volume: int = Field(..., ge=0, le=100)


class TimerStep(_Model):
    kind: Literal["timer"]
    minutes: int = Field(..., ge=1, le=600)
    text: str = Field(default="", max_length=120)


class BriefStep(_Model):
    kind: Literal["brief"]


class CloseStep(_Model):
    kind: Literal["close"]
    process: str = Field(..., pattern=r"^[\w .+-]{1,80}$")


class DndStep(_Model):
    kind: Literal["dnd"]
    enabled: bool


class FocusStep(_Model):
    kind: Literal["focus"]
    minutes: int = Field(..., ge=5, le=180)


class SoundStep(_Model):
    kind: Literal["sound"]
    preset: Literal["rain", "brown", "pink", "drone", "stop"]


Step = Annotated[
    AppStep | UrlStep | VolumeStep | TimerStep | BriefStep | CloseStep | DndStep | FocusStep | SoundStep,
    Field(discriminator="kind"),
]


class RunStepsArgs(_Model):
    title: str = Field(..., min_length=1, max_length=60)
    steps: list[Step] = Field(..., min_length=1, max_length=MAX_STEPS)


class NoArgs(_Model):
    pass


# action → model of its arguments and the consent it always needs
ACTIONS: dict[str, tuple[type[BaseModel], RiskLevel]] = {
    "metrics": (NoArgs, RiskLevel.R0),
    "orb_style": (OrbStyleArgs, RiskLevel.R0),
    "knowledge_graph": (NoArgs, RiskLevel.R2),
    "run_steps": (RunStepsArgs, RiskLevel.R2),
    "cfop_data": (TrainerArgs, RiskLevel.R0),  # its own times and scrambles only
    "camera": (CameraArgs, RiskLevel.R2),  # asked once, see _camera_allowed
    "room_sentinel": (SentinelArgs, RiskLevel.R2),  # asked at every start of the watch
    "page_watcher": (PageWatcherArgs, RiskLevel.R2),  # asked on add / start / resume / probe
}
_SOUNDS = {"rain": "deszcz", "brown": "szum brązowy", "pink": "szum różowy", "drone": "ciepły ton"}


def _tool(step: Any) -> tuple[str, str, dict[str, Any]] | None:
    """Title, tool and arguments of a step done by a registered tool; None for the ones AETHER does itself."""
    match step:
        case AppStep():
            app = APPROVED_WINDOWS_APPS.get(step.app)
            return f"Otwórz: {app['display_name'] if app else step.app}", "windows.launch_app", {"app_id": step.app}
        case UrlStep():
            return f"Otwórz stronę: {step.url}", "computer.open_url", {"url": step.url}
        case VolumeStep():
            return f"Głośność: {step.volume}%", "windows.audio", {"action": "set", "volume": step.volume}
        case TimerStep():
            text = " ".join(step.text.split()) or "Minął ustawiony czas"
            args = {"action": "create", "text": text, "in_seconds": step.minutes * 60}
            return f"Stoper: {step.minutes} min", "reminders.manage", args
        case BriefStep():
            return "Szybki raport dnia", "system.brief", {}
        case CloseStep():
            args = {"action": "terminate", "process_name": step.process}
            return f"Zamknij program: {step.process}", "windows.processes", args
    return None


def _own_title(step: Any) -> str:
    match step:
        case DndStep():
            return "Włącz „Nie przeszkadzać”" if step.enabled else "Wyłącz „Nie przeszkadzać”"
        case FocusStep():
            return f"Sesja skupienia: {step.minutes} min"
        case _:
            return "Zatrzymaj dźwięk skupienia" if step.preset == "stop" else f"Dźwięk skupienia: {_SOUNDS[step.preset]}"


class HostBridge:
    def __init__(self, state: Any, manager: ExtensionManager) -> None:
        self._state = state
        self._manager = manager
        self._gpu: tuple[float, dict[str, Any] | None] = (float("-inf"), None)
        self._disk: tuple[float, int, int] | None = None

    @cached_property
    def _trainer(self) -> CfopTrainerService:
        return CfopTrainerService(self._state.store)

    @cached_property
    def _trainer_camera(self) -> TrainerCamera:
        return TrainerCamera(self._state.camera_pipeline)

    def _camera_allowed(self, extension_id: str) -> bool:
        """Consent given at the first use. Switching the extension off or removing it takes the consent back."""
        return bool(self._state.store.get_setting(CAMERA_CONSENT_PREFIX + extension_id, ""))

    def run(
        self, extension_id: str, action: str, args: dict[str, Any], *, confirmed_risk: str | None, preview: bool = False
    ) -> dict[str, Any]:
        self._manager.require_host_service(extension_id, action)
        if action not in ACTIONS:
            raise ExtensionPolicyError("AETHER nie zna tej akcji.")
        model, risk = ACTIONS[action]
        try:
            parsed = TypeAdapter(model).validate_python(args)
        except ValidationError as exc:
            raise ExtensionPolicyError("Rozszerzenie podało nieprawidłowe dane akcji.") from exc

        steps = self._assess(extension_id, parsed) if isinstance(parsed, RunStepsArgs) else []
        if any(step["risk"] == "R3" for step in steps):
            risk = RiskLevel.R3
        if isinstance(parsed, CameraArgs) and (parsed.op != "start" or self._camera_allowed(extension_id)):
            risk = RiskLevel.R0
        if isinstance(parsed, SentinelArgs):
            if isinstance(parsed.request, StartOp):
                try:
                    self._state.room_sentinel.check_start(parsed.request.camera)
                except SentinelError as exc:
                    raise ExtensionPolicyError(str(exc)) from exc
                steps = [{"title": f"Połącz z kamerą {parsed.request.camera}", "risk": "R2"}]
            else:
                risk = RiskLevel.R0
        if isinstance(parsed, PageWatcherArgs):
            if parsed.request.op in R2_PAGE_WATCHER_OPS:
                try:
                    title = self._state.page_watcher.describe_r2_request(parsed.request)
                except PageWatcherError as exc:
                    raise ExtensionPolicyError(str(exc)) from exc
                steps = [{"title": title, "risk": "R2"}]
            else:
                risk = RiskLevel.R0
        if preview:
            return {"action": action, "risk": risk.value, "steps": steps}
        if risk is RiskLevel.R3 and confirmed_risk != "R3" or risk is RiskLevel.R2 and confirmed_risk not in {"R2", "R3"}:
            raise ExtensionPolicyError(f"Ta akcja wymaga jawnego potwierdzenia {risk.value}.")
        if risk is not RiskLevel.R0:
            self._manager.audit_host_action(extension_id, risk.value, f"Akcja '{action}' po potwierdzeniu {confirmed_risk}.")

        if isinstance(parsed, CameraArgs):
            if risk is not RiskLevel.R0:
                self._state.store.set_setting(CAMERA_CONSENT_PREFIX + extension_id, "R2")
            return {"action": action, "result": self._trainer_camera.handle(parsed)}
        if isinstance(parsed, TrainerArgs):
            try:
                return {"action": action, "result": self._trainer.handle(parsed)}
            except TrainerError as exc:
                raise ExtensionPolicyError(str(exc)) from exc
        if isinstance(parsed, SentinelArgs):
            try:
                return {"action": action, "result": self._state.room_sentinel.handle(parsed)}
            except SentinelError as exc:
                raise ExtensionPolicyError(str(exc)) from exc
        if isinstance(parsed, PageWatcherArgs):
            try:
                return {"action": action, "result": self._state.page_watcher.handle(parsed)}
            except PageWatcherError as exc:
                raise ExtensionPolicyError(str(exc)) from exc
        if action == "metrics":
            return {"action": action, "result": self._metrics()}
        if isinstance(parsed, OrbStyleArgs):
            self._state.store.set_setting(SETTING_ORB_SKIN, parsed.skin)
            self._state.store.set_setting(SETTING_ORB_EYE_STYLE, parsed.eyes)
            return {"action": action, "result": parsed.model_dump()}
        if action == "knowledge_graph":
            notes = self._state.host_services.notes.search(limit=MAX_NOTES)["notes"]
            return {"action": action, "result": build_graph(self._state.store, notes)}
        assert isinstance(parsed, RunStepsArgs)
        return {"action": action, **self._run_steps(parsed)}

    def _assess(self, extension_id: str, plan: RunStepsArgs) -> list[dict[str, Any]]:
        """What each step would do, said by AETHER and not by the extension; refuses the whole plan if one is blocked."""
        described = []
        for number, step in enumerate(plan.steps, start=1):
            call = _tool(step)
            if call is None:
                described.append({"title": _own_title(step), "risk": "R1"})
                continue
            title, tool, args = call
            try:
                spec, _args, scope = self._state.tool_registry.validate_and_assess(tool, args, self._state.tool_context)
            except ToolError as exc:
                raise ExtensionPolicyError(f"Krok {number}: {exc}") from exc
            risk = max_risk_level(spec.risk_level, scope.effective_risk_level)
            if not scope.allowed:
                raise ExtensionPolicyError(f"Krok {number}: {scope.denial_reason}")
            if risk is RiskLevel.R4:
                self._manager.audit_host_action(extension_id, "R4", f"Zablokowano (R4): {title}.", decision="blocked")
                raise ExtensionPolicyError(f"Zablokowano (R4), krok {number}: {title}. Ten proces jest chroniony.")
            # Closing a program can lose unsaved work, so from an extension it always needs the stronger consent.
            described.append({"title": title, "risk": "R3" if isinstance(step, CloseStep) else risk.value})
        return described

    def _run_steps(self, plan: RunStepsArgs) -> dict[str, Any]:
        sound = None
        focus = None
        for step in plan.steps:
            if isinstance(step, DndStep):
                self._state.window_context.set_manual(step.enabled)
            elif isinstance(step, SoundStep):
                sound = step.preset  # played by the window
            elif isinstance(step, FocusStep):
                service = self._state.host_services.focus
                focus = "running" if service.running() else service.start(step.minutes, plan.title)["summary"]
        calls = [call for step in plan.steps if (call := _tool(step))]
        task = None
        if calls:
            title = f"Makro: {plan.title}"
            steps = tuple(tool_step(name, tool, args) for name, tool, args in calls)
            resolved = TaskPlan(title=title, task_type="scene", supported=True, steps=steps)
            task = self._state.task_manager.submit_command(title, resolved_plan=resolved)
        return {"result": {"sound": sound, "focus": focus}, "task": task}

    def _metrics(self) -> dict[str, Any]:
        import psutil

        now = time.monotonic()
        memory = psutil.virtual_memory()
        reading: dict[str, Any] = {
            "cpu_percent": psutil.cpu_percent(interval=0.15),
            "ram_percent": memory.percent,
            "ram_used_gb": round((memory.total - memory.available) / 1024**3, 1),
            "ram_total_gb": round(memory.total / 1024**3, 1),
            "disk_mb_s": None,
        }
        if counters := psutil.disk_io_counters():
            if self._disk and now > self._disk[0]:
                moved = counters.read_bytes + counters.write_bytes - self._disk[1] - self._disk[2]
                reading["disk_mb_s"] = round(max(0, moved) / (now - self._disk[0]) / 1024**2, 1)
            self._disk = (now, counters.read_bytes, counters.write_bytes)
        if now - self._gpu[0] >= GPU_SECONDS:
            self._gpu = (now, (_query_nvidia_smi() or [None])[0])
        return reading | {"gpu": self._gpu[1]}
