"""Daily habits with streaks."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="habit-streak",
    name="Nawyki",
    description="Codzienne nawyki z mapą aktywności, bieżącą i najdłuższą passą. Wszystko w lokalnej bazie.",
    author="AETHER",
    risk_level="R0",
    capabilities=["local_storage"],
    category="productivity",
    icon="flame",
    host_services=["habits.overview", "habits.add", "habits.check", "habits.archive"],
)


@plugin.tool(
    name="overview",
    title="Moje nawyki",
    short_description="Pokazuje nawyki, passy i mapę aktywności.",
    examples=["pokaż nawyki"],
    tags=["nawyki", "passa"],
)
def overview() -> dict[str, Any]:
    return host_request("habits.overview")


@plugin.tool(
    name="add",
    title="Dodaj nawyk",
    short_description="Dodaje codzienny nawyk.",
    examples=["dodaj nawyk czytanie"],
    tags=["nawyk", "dodaj"],
    params={
        "name": Param("string", "Nazwa"),
    },
    sample_args={"name": "Czytanie"},
    risk_level="R1",
)
def add(name: str) -> dict[str, Any]:
    return host_request("habits.add", name=name)


@plugin.tool(
    name="check",
    title="Odhacz nawyk",
    short_description="Odhacza nawyk na dziś albo na podany dzień.",
    examples=["odhacz nawyk czytanie"],
    tags=["nawyk", "odhacz"],
    params={
        "habit_id": Param("integer", "Numer nawyku", required=False, minimum=1),
        "name": Param("string", "Nazwa, gdy nie podano numeru", required=False, default=""),
        "day": Param("string", "Dzień RRRR-MM-DD; pusty = dziś", required=False),
        "done": Param("boolean", "Zrobione", required=False, default=True),
    },
    sample_args={"name": "Czytanie"},
    risk_level="R1",
)
def check(habit_id: int | None, name: str, day: str | None, done: bool) -> dict[str, Any]:
    return host_request("habits.check", habit_id=habit_id, name=name, day=day, done=done)


@plugin.tool(
    name="archive",
    title="Ukryj nawyk",
    short_description="Ukrywa nawyk z zachowaniem historii albo go przywraca.",
    tags=["nawyk", "ukryj"],
    params={
        "habit_id": Param("integer", "Numer nawyku", minimum=1),
        "restore": Param("boolean", "Przywróć", required=False, default=False),
    },
    sample_args={"habit_id": 1},
    risk_level="R1",
)
def archive(habit_id: int, restore: bool) -> dict[str, Any]:
    return host_request("habits.archive", habit_id=habit_id, restore=restore)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
