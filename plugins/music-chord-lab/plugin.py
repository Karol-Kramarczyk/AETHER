"""Chords, scales and simple progressions as note names and MIDI numbers; the panel plays and draws them."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="music-chord-lab",
    name="Akordy i skale",
    description="Akordy, skale i progresje na klawiaturze dwóch oktaw z kołem kwintowym i dźwiękiem. Działa bez sieci.",
    author="AETHER",
    risk_level="R0",
    category="hobby",
    icon="music",
)

NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
CHORDS = {
    "dur": ((0, 4, 7), ""), "mol": ((0, 3, 7), "m"), "7": ((0, 4, 7, 10), "7"), "maj7": ((0, 4, 7, 11), "maj7"),
    "sus2": ((0, 2, 7), "sus2"), "sus4": ((0, 5, 7), "sus4"), "dim": ((0, 3, 6), "dim"), "aug": ((0, 4, 8), "aug"),
}  # fmt: skip
SCALES = {
    "durowa": (0, 2, 4, 5, 7, 9, 11), "molowa naturalna": (0, 2, 3, 5, 7, 8, 10), "molowa harmoniczna": (0, 2, 3, 5, 7, 8, 11),
    "pentatonika durowa": (0, 2, 4, 7, 9), "pentatonika molowa": (0, 3, 5, 7, 10), "bluesowa": (0, 3, 5, 6, 7, 10),
    "dorycka": (0, 2, 3, 5, 7, 9, 10), "miksolidyjska": (0, 2, 4, 5, 7, 9, 10),
}  # fmt: skip
PROGRESSIONS = {
    "I–V–vi–IV": (("dur", 0), ("dur", 7), ("mol", 9), ("dur", 5)),
    "I–IV–V–I": (("dur", 0), ("dur", 5), ("dur", 7), ("dur", 0)),
    "ii–V–I": (("mol", 2), ("7", 7), ("maj7", 0)),
    "vi–IV–I–V": (("mol", 9), ("dur", 5), ("dur", 0), ("dur", 7)),
    "i–VI–III–VII": (("mol", 0), ("dur", 8), ("dur", 3), ("dur", 10)),
}
FIRST = 60  # C4, the lowest key of the two-octave keyboard
ROOT = Param("string", "Dźwięk podstawowy", required=False, default="C", enum=NOTES)


def chord_of(root: int, quality: str) -> dict[str, Any]:
    steps, suffix = CHORDS[quality]
    base = FIRST + root % 12
    return {
        "name": NOTES[root % 12] + suffix, "midi": [base + step for step in steps],
        "notes": [NOTES[(root + step) % 12] for step in steps],
    }  # fmt: skip


@plugin.tool(
    name="chord",
    title="Akord",
    short_description="Podaje dźwięki akordu durowego, molowego, septymowego, zawieszonego, zmniejszonego lub zwiększonego.",
    examples=["pokaż akord C dur"],
    tags=["akord", "muzyka", "pianino"],
    params={"root": ROOT, "quality": Param("string", "Rodzaj", required=False, default="dur", enum=tuple(CHORDS))},
)
def chord(root: str, quality: str) -> dict[str, Any]:
    result = chord_of(NOTES.index(root), quality)
    return result | {"summary": f"Akord {result['name']}: {', '.join(result['notes'])}."}


@plugin.tool(
    name="scale",
    title="Skala",
    short_description="Podaje dźwięki skali od wybranego dźwięku.",
    examples=["pokaż skalę A molową naturalną"],
    tags=["skala", "gama", "muzyka"],
    params={"root": ROOT, "name": Param("string", "Skala", required=False, default="durowa", enum=tuple(SCALES))},
)
def scale(root: str, name: str) -> dict[str, Any]:
    first = NOTES.index(root)
    steps = SCALES[name]
    notes = [NOTES[(first + step) % 12] for step in steps]
    return {
        "name": f"{root} {name}", "notes": notes, "midi": [FIRST + first + step for step in (*steps, 12)],
        "summary": f"Skala {root} {name}: {', '.join(notes)}.",
    }  # fmt: skip


@plugin.tool(
    name="progression",
    title="Progresja",
    short_description="Podaje akordy popularnej progresji w wybranej tonacji.",
    tags=["progresja", "akordy", "tonacja"],
    params={
        "root": ROOT,
        "pattern": Param("string", "Progresja", required=False, default="I–V–vi–IV", enum=tuple(PROGRESSIONS)),
    },
)
def progression(root: str, pattern: str) -> dict[str, Any]:
    first = NOTES.index(root)
    chords = [chord_of(first + step, quality) for quality, step in PROGRESSIONS[pattern]]
    names = [item["name"] for item in chords]
    return {"chords": chords, "summary": f"{pattern} od {root}: {' – '.join(names)}."}


@plugin.tool(
    name="circle",
    title="Koło kwintowe",
    short_description="Tonacje durowe z równoległymi molowymi i liczbą znaków.",
    tags=["koło kwintowe", "tonacje"],
)
def circle() -> dict[str, Any]:
    keys = []
    for step in range(12):
        root = step * 7 % 12
        signs = step if step <= 6 else step - 12  # sharps above zero, flats below
        keys.append({"major": NOTES[root], "minor": f"{NOTES[(root + 9) % 12]}m", "signs": signs})
    return {"keys": keys, "summary": "Koło kwintowe: kolejne tonacje różnią się o kwintę i jeden znak."}


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
