"""Network interfaces, a DNS test and connect times to hosts from the settings."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="net-pulse",
    name="Puls sieci",
    description="Aktywny interfejs, lokalne adresy, test DNS i czas odpowiedzi hostów z ustawień. Bez skanowania portów.",
    author="AETHER",
    risk_level="R0",
    capabilities=["system_info", "network"],
    network=True,
    category="network",
    icon="globe",
    host_services=["net.status", "net.measure"],
)


@plugin.tool(
    name="status",
    title="Połączenie sieciowe",
    short_description="Pokazuje aktywny interfejs i adresy tego komputera.",
    examples=["jaki mam adres ip"],
    tags=["sieć", "ip", "interfejs"],
)
def status() -> dict[str, Any]:
    return host_request("net.status")


@plugin.tool(
    name="measure",
    title="Zmierz opóźnienie",
    short_description="Sprawdza DNS i czas połączenia z hostami z ustawień.",
    examples=["zmierz ping"],
    tags=["ping", "opóźnienie", "dns"],
    risk_level="R1",
)
def measure() -> dict[str, Any]:
    return host_request("net.measure")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
