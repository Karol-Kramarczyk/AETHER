"""Read-only status of a Klipper printer (Moonraker) in the home network."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, host_request

plugin = AetherPlugin(
    id="klipper-monitor",
    name="Drukarka 3D (Klipper)",
    description="Postęp wydruku, temperatury i czas do końca z Moonrakera w sieci domowej. Wyłącznie odczyt: bez pauzy, zatrzymania i grzania.",
    author="AETHER",
    risk_level="R1",
    capabilities=["network_read"],
    network=True,
    category="hobby",
    icon="printer",
    host_services=["klipper.status"],
)


@plugin.tool(
    name="status",
    title="Stan drukarki",
    short_description="Odczytuje postęp wydruku, temperatury głowicy i stołu, nazwę pliku oraz przewidywany koniec.",
    examples=["jak idzie wydruk", "stan drukarki 3D"],
    tags=["drukarka", "druk", "wydruk", "klipper", "moonraker", "filament"],
)
def status() -> dict[str, Any]:
    return host_request("klipper.status")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
