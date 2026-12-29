"""Beat timing for the metronome; the sound itself is synthesized in the plugin panel."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="metronome-studio",
    name="Metronom",
    description="Metronom z dźwiękiem i światłem: 30–240 BPM, metrum 2/4, 3/4, 4/4 i 6/8, akcent pierwszej miary oraz Tap Tempo. Bez plików audio.",
    author="AETHER",
    risk_level="R0",
    category="hobby",
    icon="music",
)


@plugin.tool(
    name="beat_plan",
    title="Rytm metronomu",
    short_description="Liczy odstęp między uderzeniami i akcenty dla tempa oraz metrum.",
    examples=["metronom 120"],
    tags=["metronom", "bpm", "tempo", "rytm", "metrum"],
    params={
        "bpm": Param("integer", "Tempo (30–240)", required=False, default=100, minimum=30, maximum=240),
        "meter": Param("string", "Metrum", required=False, default="4/4", enum=("2/4", "3/4", "4/4", "6/8")),
    },
)
def beat_plan(bpm: int, meter: str) -> dict[str, Any]:
    beats = int(meter[0])
    interval = 60 / bpm
    return {
        "bpm": bpm, "meter": meter, "interval_ms": round(interval * 1000, 2), "bar_seconds": round(interval * beats, 3),
        "accents": [index == 0 for index in range(beats)],
        "summary": f"{bpm} BPM, {meter}: uderzenie co {round(interval * 1000)} ms. Dźwięk włączysz w panelu metronomu.",
    }  # fmt: skip


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
