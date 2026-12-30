"""Live system load; the backend also uses this plugin's limits for warnings next to the Orb."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, host_request

plugin = AetherPlugin(
    id="system-sentinel",
    name="Strażnik systemu",
    description="Procesor, pamięć, dyski, sieć i najcięższe programy oraz dyskretne ostrzeżenia przy Orbie po przekroczeniu progów.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_only"],
    category="system",
    icon="activity",
    host_services=["system.snapshot"],
)


@plugin.tool(
    name="snapshot",
    title="Stan systemu",
    short_description="Mierzy procesor, RAM, dyski, sieć, czas pracy oraz 5 programów z największym użyciem RAM i procesora.",
    examples=["stan systemu", "co obciąża komputer"],
    tags=["cpu", "ram", "procesor", "pamięć", "dysk", "obciążenie", "system"],
)
def snapshot() -> dict[str, Any]:
    return host_request("system.snapshot")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
