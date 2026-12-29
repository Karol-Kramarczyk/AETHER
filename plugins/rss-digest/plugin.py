"""Headlines from RSS and Atom feeds chosen by the user."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, host_request

plugin = AetherPlugin(
    id="rss-digest",
    name="Przegląd RSS",
    description="Najnowsze wpisy z dodanych kanałów RSS i Atom, pobierane na żądanie. Streszczenie przez Google Gemini zawsze wymaga zgody (R2).",
    author="AETHER",
    risk_level="R1",
    capabilities=["network_read"],
    network=True,
    category="network",
    icon="rss",
    host_services=["rss.fetch", "rss.summary"],
)


@plugin.tool(
    name="latest",
    title="Najnowsze wpisy",
    short_description="Pobiera najnowsze wpisy z kanałów zapisanych w ustawieniach.",
    examples=["co nowego w RSS", "pokaż wiadomości z kanałów"],
    tags=["rss", "wiadomości", "kanały", "atom", "news"],
)
def latest() -> dict[str, Any]:
    return host_request("rss.fetch")


@plugin.tool(
    name="summarize",
    title="Streść wpisy (Gemini)",
    short_description="Po zgodzie wysyła tytuły i skróty wpisów do Google Gemini i zwraca streszczenie.",
    examples=["streść moje kanały RSS"],
    tags=["rss", "streszczenie", "podsumowanie", "gemini"],
    risk_level="R2",
)
def summarize() -> dict[str, Any]:
    return host_request("rss.summary")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
