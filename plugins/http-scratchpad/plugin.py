"""Manual HTTP requests behind the SSRF guard."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="http-scratchpad",
    name="Brudnopis HTTP",
    description="Wysyła pojedyncze żądania HTTP i pokazuje status, nagłówki, czas i JSON. Metody zmieniające dane wymagają zgody.",
    author="AETHER",
    risk_level="R0",
    capabilities=["network"],
    network=True,
    category="dev",
    icon="send",
    host_services=["http.prepare", "http.fetch", "http.send"],
)


@plugin.tool(
    name="prepare",
    title="Przygotuj żądanie",
    short_description="Sprawdza żądanie i trzyma je w pamięci. Niczego nie wysyła.",
    tags=["http", "api", "żądanie"],
    params={
        "method": Param("string", "Metoda", required=False, default="GET", enum=("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE")),
        "url": Param("string", "Adres"),
        "headers": Param("string", "Nagłówki, po jednym w wierszu", required=False, default=""),
        "body": Param("string", "Treść", required=False, default=""),
    },
    sample_args={"url": "https://example.com"},
)
def prepare(method: str, url: str, headers: str, body: str) -> dict[str, Any]:
    return host_request("http.prepare", method=method, url=url, headers=headers, body=body)


@plugin.tool(
    name="fetch",
    title="Pobierz",
    short_description="Wysyła przygotowane żądanie GET, HEAD lub OPTIONS.",
    tags=["http", "get"],
    params={
        "ref": Param("string", "Identyfikator żądania"),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
    risk_level="R1",
)
def fetch(ref: str) -> dict[str, Any]:
    return host_request("http.fetch", ref=ref)


@plugin.tool(
    name="send",
    title="Wyślij dane",
    short_description="Wysyła przygotowane żądanie POST, PUT, PATCH lub DELETE. Wymaga zgody.",
    tags=["http", "post"],
    params={
        "ref": Param("string", "Identyfikator żądania"),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
    risk_level="R2",
)
def send(ref: str) -> dict[str, Any]:
    return host_request("http.send", ref=ref)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
