"""aether.environment: AETHER's own "Do not disturb" and focus sounds, so that scenes can switch them."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolSpec, VerificationOutcome


class Environment:
    """The sounds are made in the window (Web Audio), so the wish is numbered and the interface carries it out."""

    def __init__(self, set_dnd: Callable[[bool], None], dnd: Callable[[], bool]) -> None:
        self._set_dnd = set_dnd
        self.dnd = dnd
        self._lock = threading.Lock()
        self._ambience = {"seq": 0, "playing": False}

    def set_dnd(self, enabled: bool) -> None:
        self._set_dnd(enabled)

    def set_ambience(self, playing: bool) -> None:
        with self._lock:
            self._ambience = {"seq": self._ambience["seq"] + 1, "playing": playing}

    def ambience(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._ambience)


class EnvironmentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["dnd_on", "dnd_off", "ambience_start", "ambience_stop"] = Field(..., description="Akcja.")


_EFFECTS = {
    "dnd_on": "Włączenie trybu „Nie przeszkadzać” w AETHER-ze.",
    "dnd_off": "Wyłączenie trybu „Nie przeszkadzać” w AETHER-ze.",
    "ambience_start": "Ciche dźwięki skupienia z okna AETHER-a.",
    "ambience_stop": "Wyłączenie dźwięków skupienia.",
}
_DONE = {
    "dnd_on": "Tryb „Nie przeszkadzać” włączony.", "dnd_off": "Tryb „Nie przeszkadzać” wyłączony.",
    "ambience_start": "Włączono dźwięki skupienia.", "ambience_stop": "Wyłączono dźwięki skupienia.",
}  # fmt: skip


def _scope(args: Any, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return ScopeAssessment(True, "aether", ("AETHER",), _EFFECTS[args.action])


def _run(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
    environment: Environment = ctx.environment
    if args.action.startswith("dnd"):
        environment.set_dnd(args.action == "dnd_on")
    else:
        environment.set_ambience(args.action == "ambience_start")
    return {"done": True, "summary": _DONE[args.action]}


def _check(args: Any, output: dict[str, Any], ctx: ToolExecutionContext) -> VerificationOutcome:
    # A rule or a full-screen window may keep "Do not disturb" on after it was switched off by hand.
    ok = output.get("done") is True and (args.action != "dnd_on" or ctx.environment.dnd())
    return VerificationOutcome(ok, "Wynik zweryfikowany." if ok else "Nie potwierdzono wykonania.")


def build_environment_tool() -> ToolSpec:
    return ToolSpec(
        name="aether.environment",
        title="Nie przeszkadzać i dźwięki skupienia",
        description="Włącza i wyłącza tryb „Nie przeszkadzać” AETHER-a oraz ciche dźwięki skupienia (R1).",
        short_description="Tryb „Nie przeszkadzać” i dźwięki skupienia",
        examples=("włącz nie przeszkadzać", "włącz dźwięki skupienia", "turn on do not disturb"),
        tags=("nie przeszkadzać", "dnd", "skupienie", "do not disturb", "focus sounds"),
        risk_level=RiskLevel.R1,
        args_model=EnvironmentArgs,
        required_capabilities=frozenset({"environment"}),
        reversible=True,
        sends_data_externally=False,
        timeout_seconds=5.0,
        scope_validator=_scope,
        handler=_run,
        verifier=_check,
        availability_check=lambda ctx: (ctx.environment is not None, None),
    )
