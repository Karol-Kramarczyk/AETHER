"""windows.system_controls: screen, lock, theme, power plan and switching the computer off."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import Field

from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolExecutionError, ToolSpec
from aether.tools.pc.common import Action, Args, allow, deny, pc_tool, report, services

_PLANS = {
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e", "high_performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "power_saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
}  # fmt: skip
DEFAULT_DELAY_SECONDS = 30
MAX_DISPLAY_DELAY_SECONDS = 10


class ControlsArgs(Args):
    action: Literal[
        "display_off", "lock_workstation", "set_windows_theme", "power_plan", "power_action", "cancel_shutdown"
    ] = Field(..., description="Akcja systemowa.")
    theme: Literal["dark", "light"] | None = Field(None, description="Motyw Windows.")
    plan: Literal["balanced", "high_performance", "power_saver"] | None = Field(None, description="Plan zasilania; puste = odczyt.")
    power: Literal["sleep", "shutdown", "restart"] | None = Field(None, description="Dla 'power_action'.")
    delay_seconds: int | None = Field(None, ge=0, le=86_400, description="Opóźnienie w sekundach (domyślnie 30).")


def _plan(args: ControlsArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "display_off":
        if (args.delay_seconds or 0) > MAX_DISPLAY_DELAY_SECONDS:
            return deny("Wygaszenie ekranu można opóźnić najwyżej o 10 sekund.", "ekrany")
        return allow("Wygaszenie ekranów bez usypiania komputera.", "ekrany")
    if args.action == "lock_workstation":
        return allow("Blokada komputera. Odblokowanie wymaga hasła lub PIN-u Windows.", "sesja Windows")
    if args.action == "set_windows_theme":
        if args.theme is None:
            return deny("Podaj motyw: ciemny albo jasny.")
        name = "ciemny" if args.theme == "dark" else "jasny"
        return allow("Zmiana motywu Windows i programów.", name)
    if args.action == "power_plan":
        if args.plan is None:
            return allow("Odczyt planu zasilania.", "plan zasilania")
        return allow("Zmiana planu zasilania.", args.plan, effective_risk_level=RiskLevel.R2)
    if args.action == "cancel_shutdown":
        return allow("Anulowanie zaplanowanego uśpienia, wyłączenia lub ponownego uruchomienia.", "zasilanie")
    if args.power is None:
        return deny("Podaj operację: uśpienie, wyłączenie albo ponowne uruchomienie.")
    if services(ctx).power_timer is not None:
        return deny("Operacja zasilania jest już zaplanowana. Najpierw ją anuluj.")
    effects = {
        "sleep": f"Uśpienie komputera za {_delay(args)} s.",
        "shutdown": f"Wyłączenie komputera za {_delay(args)} s. Program z niezapisanymi zmianami może je wstrzymać.",
        "restart": f"Ponowne uruchomienie komputera za {_delay(args)} s. Program z niezapisanymi zmianami może je wstrzymać.",
    }
    return allow(effects[args.power], "ten komputer", reversible_override=False)


def _delay(args: ControlsArgs) -> int:
    return DEFAULT_DELAY_SECONDS if args.delay_seconds is None else args.delay_seconds


def _display(args: ControlsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    if args.delay_seconds:
        time.sleep(args.delay_seconds)  # letting go of the shortcut would wake the screens up again
    if not services(ctx).system.display_off():
        raise ToolExecutionError("Windows odrzucił wygaszenie ekranu.")
    return report("Ekrany wygaszone. Ruch myszy je włączy.")


def _lock(_args: ControlsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    if not services(ctx).system.lock():
        raise ToolExecutionError("Windows odrzucił blokadę komputera.")
    return report("Komputer zablokowany.")


def _theme(args: ControlsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    services(ctx).system.set_theme(str(args.theme))
    return report("Motyw Windows: ciemny." if args.theme == "dark" else "Motyw Windows: jasny.")


def _check_theme(args: ControlsArgs, _output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    return None if services(ctx).system.theme() == args.theme else "Windows nie zmienił motywu."


def _power_plan(args: ControlsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    system = services(ctx).system
    plans = system.power_plans()
    if args.plan is not None:
        if _PLANS[args.plan] not in {item.guid for item in plans}:
            raise ToolExecutionError("Ten plan zasilania nie jest dostępny na tym komputerze.")
        system.set_power_plan(_PLANS[args.plan])
        plans = system.power_plans()
    active = next((item.name for item in plans if item.active), "?")
    lines = [f"{'▸ ' if item.active else ''}{item.name}" for item in plans]
    return report(f"Plan zasilania: {active}.", lines, active=active)


def _check_plan(args: ControlsArgs, _output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    if args.plan is None:
        return None
    active = next((item.guid for item in services(ctx).system.power_plans() if item.active), None)
    return None if active == _PLANS[args.plan] else "Windows nie zmienił planu zasilania."


def _power(args: ControlsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    """AETHER counts the time itself: the delay of shutdown.exe would close programs by force."""
    pc, delay, action = services(ctx), _delay(args), str(args.power)
    if pc.power_timer is not None:
        raise ToolExecutionError("Operacja zasilania jest już zaplanowana. Najpierw ją anuluj.")

    def carry_out() -> None:
        pc.power_timer = None
        pc.system.power(action)

    # Even without a delay the answer has to reach the screen first.
    pc.power_timer = threading.Timer(max(1, delay), carry_out)
    pc.power_timer.daemon = True
    pc.power_timer.start()
    at = f"{datetime.now() + timedelta(seconds=delay):%H:%M:%S}"
    done = {
        "sleep": f"Uśpienie zaplanowane na {at}.", "shutdown": f"Wyłączenie zaplanowane na {at}.",
        "restart": f"Ponowne uruchomienie zaplanowane na {at}.",
    }  # fmt: skip
    return report(f"{done[action]} Można je anulować do tego czasu.", at=at)


def _cancel(_args: ControlsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    timer, pc.power_timer = pc.power_timer, None
    if timer is not None:
        timer.cancel()
    windows = pc.system.abort_shutdown()
    return report("Anulowano zaplanowaną operację zasilania." if timer or windows else "Nie było zaplanowanej operacji zasilania.")


def _check_cancel(_args: ControlsArgs, _output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    return None if services(ctx).power_timer is None else "Operacja zasilania nadal jest zaplanowana."


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {
                "display_off": Action(RiskLevel.R1, _plan, _display),
                "lock_workstation": Action(RiskLevel.R2, _plan, _lock),
                "set_windows_theme": Action(RiskLevel.R2, _plan, _theme, _check_theme),
                "power_plan": Action(RiskLevel.R0, _plan, _power_plan, _check_plan),
                "power_action": Action(RiskLevel.R3, _plan, _power),
                "cancel_shutdown": Action(RiskLevel.R1, _plan, _cancel, _check_cancel),
            },
            args_model=ControlsArgs,
            name="windows.system_controls",
            title="Ekran, motyw i zasilanie",
            description=(
                "Odczyt planu zasilania (R0); wygaszenie ekranu i anulowanie wyłączenia (R1); blokada komputera, motyw i plan "
                "zasilania (R2); uśpienie, wyłączenie i ponowne uruchomienie zawsze po osobnej zgodzie (R3)."
            ),
            short_description="Ekran, blokada, motyw Windows, plan zasilania, wyłączenie komputera",
            examples=("wyłącz ekran", "zablokuj komputer", "wyłącz komputer za 10 minut", "switch windows to dark mode"),
            tags=("zasilanie", "uśpij", "restart", "motyw windows", "blokada", "shutdown", "lock", "power plan"),
        ),
    )
