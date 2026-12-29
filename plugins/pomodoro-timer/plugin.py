"""Sample AETHER 1.0 plugin authored with aether_plugin_sdk: Pomodoro Focus Planner (R0)."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="pomodoro-timer",
    name="Pomodoro Focus Planner",
    version="1.0.0",
    description="Bezpieczny planer sesji skupienia Pomodoro (R0, brak dostępu do plików i sieci).",
    author="AETHER",
    risk_level="R0",
    capabilities=("pure_computation", "productivity"),
)


@plugin.tool(
    name="plan_session",
    title="Planer sesji Pomodoro",
    short_description="Tworzy plan bloków skupienia i przerw Pomodoro dla wybranego zadania.",
    examples=[
        "zaplanuj sesję pomodoro na 4 cykle",
        "rozpisz bloki pomodoro dla nauki Pythona",
    ],
    tags=["pomodoro", "timer", "skupienie", "focus", "przerwa", "cykle", "sesja"],
    params={
        "goal": Param("string", "Cel lub nazwa zadania do wykonania.", required=True),
        "cycles": Param("integer", "Liczba cykli Pomodoro (1-12).", required=False, default=4, minimum=1, maximum=12),
        "focus_minutes": Param("integer", "Czas jednego bloku skupienia w minutach (10-90).", required=False, default=25, minimum=10, maximum=90),
        "short_break_minutes": Param("integer", "Krótka przerwa w minutach (3-20).", required=False, default=5, minimum=3, maximum=20),
        "long_break_minutes": Param("integer", "Długa przerwa po 4 cyklach w minutach (10-45).", required=False, default=15, minimum=10, maximum=45),
    },
    sample_args={"goal": "Refaktoryzacja modułu", "cycles": 3, "focus_minutes": 25},
)
def plan_session(
    goal: str,
    cycles: int = 4,
    focus_minutes: int = 25,
    short_break_minutes: int = 5,
    long_break_minutes: int = 15,
) -> dict[str, Any]:
    cleaned_goal = goal.strip()
    if not cleaned_goal:
        raise ValueError("Parametr 'goal' nie może być pusty.")

    blocks: list[dict[str, Any]] = []
    elapsed = 0
    total_focus = 0
    total_break = 0

    for idx in range(1, cycles + 1):
        blocks.append(
            {
                "cycle": idx,
                "kind": "focus",
                "duration_minutes": focus_minutes,
                "start_offset_min": elapsed,
                "end_offset_min": elapsed + focus_minutes,
            }
        )
        elapsed += focus_minutes
        total_focus += focus_minutes

        if idx < cycles:
            brk = long_break_minutes if idx % 4 == 0 else short_break_minutes
            blocks.append(
                {
                    "cycle": idx,
                    "kind": "long_break" if idx % 4 == 0 else "short_break",
                    "duration_minutes": brk,
                    "start_offset_min": elapsed,
                    "end_offset_min": elapsed + brk,
                }
            )
            elapsed += brk
            total_break += brk

    return {
        "goal": cleaned_goal,
        "cycles": cycles,
        "total_focus_minutes": total_focus,
        "total_break_minutes": total_break,
        "total_duration_minutes": elapsed,
        "blocks": blocks,
        "summary": (
            f"Zaplanowano sesję Pomodoro dla '{cleaned_goal}': {cycles} cykli "
            f"({total_focus} min skupienia + {total_break} min przerw = {elapsed} min łącznie)."
        ),
    }


@plugin.tool(
    name="estimate_cycles",
    title="Kalkulator cykli Pomodoro",
    short_description="Oblicza ile cykli Pomodoro zmieści się w podanym budżecie czasu.",
    examples=[
        "ile cykli pomodoro zmieści się w 120 minutach",
        "policz cykle pomodoro dla 90 minut pracy",
    ],
    tags=["pomodoro", "cykle", "czas", "kalkulator", "skupienie"],
    params={
        "available_minutes": Param("integer", "Dostępny czas w minutach (15-600).", required=True, minimum=15, maximum=600),
        "focus_minutes": Param("integer", "Długość bloku skupienia (10-90).", required=False, default=25, minimum=10, maximum=90),
        "break_minutes": Param("integer", "Długość przerwy (3-20).", required=False, default=5, minimum=3, maximum=20),
    },
    sample_args={"available_minutes": 90, "focus_minutes": 25, "break_minutes": 5},
)
def estimate_cycles(
    available_minutes: int,
    focus_minutes: int = 25,
    break_minutes: int = 5,
) -> dict[str, Any]:
    unit = focus_minutes + break_minutes
    full_cycles = max(1, (available_minutes + break_minutes) // unit)
    used_minutes = full_cycles * focus_minutes + max(0, full_cycles - 1) * break_minutes
    remainder = max(0, available_minutes - used_minutes)
    return {
        "available_minutes": available_minutes,
        "recommended_cycles": full_cycles,
        "used_minutes": used_minutes,
        "remaining_minutes": remainder,
        "summary": (
            f"W {available_minutes} minutach zmieścisz {full_cycles} cykli Pomodoro "
            f"(zajmie {used_minutes} min, zapas {remainder} min)."
        ),
    }


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Isolated plugin entrypoint invoked by AETHER PluginRunner."""
    return plugin.run(tool_name, args)
