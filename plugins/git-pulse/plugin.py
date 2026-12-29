"""Read-only status of the Git repositories chosen in the plugin settings."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, host_request

plugin = AetherPlugin(
    id="git-pulse",
    name="Git Pulse",
    description="Gałąź, niezapisane zmiany, różnica względem serwera i 3 ostatnie commity wskazanych repozytoriów. Tylko odczyt.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_only"],
    category="dev",
    icon="git",
    host_services=["git.pulse"],
)


@plugin.tool(
    name="pulse",
    title="Stan repozytoriów",
    short_description="Pokazuje gałąź, zmiany, commity do wypchnięcia i ostatnie commity wskazanych repozytoriów.",
    examples=["sprawdź moje repozytoria", "co słychać w repo"],
    tags=["git", "repozytorium", "repozytoria", "commit", "branch", "gałąź"],
)
def pulse() -> dict[str, Any]:
    return host_request("git.pulse")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
