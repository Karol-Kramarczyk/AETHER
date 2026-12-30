"""Current weather and a short forecast from Open-Meteo."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="weather-openmeteo",
    name="Pogoda",
    description="Aktualna pogoda oraz prognoza na 24 godziny i 3 dni. Do Open-Meteo trafia nazwa miejscowości i jej przybliżone współrzędne.",
    author="AETHER",
    risk_level="R1",
    capabilities=["network_read"],
    network=True,
    category="network",
    icon="cloud",
    host_services=["weather.forecast"],
)


@plugin.tool(
    name="forecast",
    title="Pogoda i prognoza",
    short_description="Podaje aktualną pogodę oraz prognozę na dziś i kolejne dni dla miejscowości.",
    examples=["jaka jest pogoda?", "pogoda w Gdańsku", "czy będzie padać"],
    tags=["pogoda", "prognoza", "temperatura", "deszcz", "weather"],
    params={
        "city": Param("string", "Miejscowość; pusta = z ustawień wtyczki", required=False),
        "inflected": Param("boolean", "Nazwa jest odmieniona, np. „w Krakowie”", required=False, default=False),
    },
)
def forecast(city: str | None, inflected: bool) -> dict[str, Any]:
    return host_request("weather.forecast", city=(city or "")[:80], inflected=inflected)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
