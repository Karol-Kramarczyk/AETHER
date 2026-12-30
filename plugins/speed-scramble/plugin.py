"""Scrambles and session times for speedcubing."""

from __future__ import annotations

import random
from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="speed-scramble",
    name="Speedcubing",
    description="Losowe mieszania 2x2, 3x3, Pyraminx i Megaminx oraz stoper sesji: ostatni, najlepszy, Ao5 i Ao12. Czasy zostają w lokalnej bazie.",
    author="AETHER",
    risk_level="R0",
    capabilities=["pure_computation", "local_storage"],
    category="hobby",
    icon="cube",
    host_services=["cube.save", "cube.undo", "cube.session"],
)

EVENTS = ("2x2", "3x3", "Pyraminx", "Megaminx")
EVENT = Param("string", "Układanka", required=False, default="3x3", enum=EVENTS)
AXIS = {"U": 0, "D": 0, "R": 1, "L": 1, "F": 2, "B": 2}


def face_turns(faces: str, length: int) -> list[str]:
    """Random turns in which no turn cancels or repeats an earlier one (also not across an opposite face)."""
    moves: list[str] = []
    while len(moves) < length:
        face = random.choice(faces)
        same_axis = []
        for move in reversed(moves):
            if AXIS[move[0]] != AXIS[face]:
                break
            same_axis.append(move[0])
        if face not in same_axis:
            moves.append(face + random.choice(("", "'", "2")))
    return moves


def pyraminx() -> str:
    moves: list[str] = []
    while len(moves) < 10:
        face = random.choice("ULRB")
        if not moves or moves[-1][0] != face:
            moves.append(face + random.choice(("", "'")))
    tips = [tip + random.choice(("", "'")) for tip in "lrbu" if random.random() < 2 / 3]
    return " ".join(moves + tips)


def megaminx() -> str:
    lines = []
    for _ in range(7):
        turns = [face + random.choice(("++", "--")) for face in "RDRDRDRDRD"]
        lines.append(" ".join([*turns, random.choice(("U", "U'"))]))
    return "\n".join(lines)


@plugin.tool(
    name="scramble",
    title="Nowe mieszanie",
    short_description="Losuje mieszanie dla 2x2, 3x3, Pyraminx albo Megaminx.",
    examples=["daj scramble 3x3", "wymieszaj pyraminx"],
    tags=["scramble", "kostka", "rubik", "mieszanie", "cube"],
    params={"event": EVENT},
)
def scramble(event: str) -> dict[str, Any]:
    if event == "Pyraminx":
        text = pyraminx()
    elif event == "Megaminx":
        text = megaminx()
    else:
        text = " ".join(face_turns("URF", 10) if event == "2x2" else face_turns("UDRLFB", 20))
    return {"event": event, "scramble": text, "summary": f"{event}: {text}"}


@plugin.tool(
    name="save_time",
    title="Zapisz czas",
    short_description="Dodaje czas ułożenia do bieżącej sesji.",
    tags=["czas", "stoper", "kostka"],
    params={
        "event": EVENT,
        "seconds": Param("number", "Czas w sekundach", minimum=0.01, maximum=35999),
        "penalty": Param("string", "Kara", required=False, default="none", enum=("none", "+2", "dnf")),
        "scramble": Param("string", "Użyte mieszanie", required=False, default=""),
    },
    sample_args={"seconds": 12.34},
    risk_level="R1",
)
def save_time(event: str, seconds: float, penalty: str, scramble: str) -> dict[str, Any]:
    return host_request("cube.save", event=event, seconds=seconds, penalty=penalty, scramble=scramble[:600])


@plugin.tool(
    name="undo",
    title="Usuń czas lub zacznij sesję",
    short_description="Usuwa ostatni czas albo zaczyna nową sesję.",
    tags=["cofnij", "sesja", "kostka"],
    params={"event": EVENT, "whole_session": Param("boolean", "Zacznij nową sesję", required=False, default=False)},
    risk_level="R1",
)
def undo(event: str, whole_session: bool) -> dict[str, Any]:
    return host_request("cube.undo", event=event, whole_session=whole_session)


@plugin.tool(
    name="session",
    title="Statystyki sesji",
    short_description="Pokazuje czasy sesji: ostatni, najlepszy, Ao5 i Ao12.",
    examples=["moje czasy 3x3"],
    tags=["ao5", "ao12", "czasy", "sesja", "kostka"],
    params={"event": EVENT},
)
def session(event: str) -> dict[str, Any]:
    return host_request("cube.session", event=event)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
