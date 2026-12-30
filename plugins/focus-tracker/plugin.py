"""Focus sessions tied to AETHER timers, with a streak and totals."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="focus-tracker",
    name="Dziennik skupienia",
    description="Sesje skupienia z timerem przy Orbie, passa dni oraz podsumowanie dnia i tygodnia. Historia zostaje w lokalnej bazie.",
    author="AETHER",
    risk_level="R0",
    capabilities=["local_storage"],
    category="productivity",
    icon="target",
    host_services=["focus.start", "focus.stop", "focus.stats"],
)


@plugin.tool(
    name="start",
    title="Zacznij skupienie",
    short_description="Rozpoczyna sesję skupienia i ustawia timer.",
    examples=["zacznij skupienie na 25 minut"],
    tags=["skupienie", "focus", "pomodoro", "start"],
    params={
        "minutes": Param("integer", "Długość w minutach; pusta = z ustawień", required=False, minimum=1, maximum=240),
        "label": Param("string", "Nad czym pracujesz", required=False, default=""),
    },
    risk_level="R1",
)
def start(minutes: int | None, label: str) -> dict[str, Any]:
    return host_request("focus.start", minutes=minutes, label=label[:80])


@plugin.tool(
    name="stop",
    title="Zakończ skupienie",
    short_description="Kończy trwającą sesję skupienia przed czasem.",
    examples=["zakończ skupienie"],
    tags=["skupienie", "focus", "koniec", "stop"],
    risk_level="R1",
)
def stop() -> dict[str, Any]:
    return host_request("focus.stop")


@plugin.tool(
    name="stats",
    title="Statystyki skupienia",
    short_description="Pokazuje dzisiejsze i tygodniowe minuty skupienia, passę dni oraz ostatnie sesje.",
    examples=["ile się dziś skupiałem", "statystyki skupienia"],
    tags=["skupienie", "statystyki", "passa", "focus"],
)
def stats() -> dict[str, Any]:
    return host_request("focus.stats")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
