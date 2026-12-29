"""Checks a G-code file before printing."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="gcode-inspector",
    name="Inspektor G-code",
    description="Wymiary, warstwy, czas, filament i temperatury z pliku G-code oraz ostrzeżenie, gdy wydruk wychodzi poza stół.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_files"],
    category="hobby",
    icon="layers",
    host_services=["gcode.files", "gcode.inspect", "gcode.layer"],
)


@plugin.tool(
    name="files",
    title="Pliki G-code",
    short_description="Pokazuje pliki z folderu w ustawieniach.",
    examples=["pokaż pliki gcode"],
    tags=["gcode", "druk 3d"],
)
def files() -> dict[str, Any]:
    return host_request("gcode.files")


@plugin.tool(
    name="inspect",
    title="Sprawdź plik",
    short_description="Analizuje wybrany plik i porównuje go z obszarem roboczym.",
    tags=["gcode", "wydruk", "warstwy"],
    params={
        "name": Param("string", "Nazwa pliku"),
    },
    sample_args={"name": "przyklad.gcode"},
)
def inspect(name: str) -> dict[str, Any]:
    return host_request("gcode.inspect", name=name)


@plugin.tool(
    name="layer",
    title="Podgląd warstwy",
    short_description="Zwraca ścieżki jednej warstwy do narysowania.",
    tags=["warstwa", "podgląd"],
    params={
        "name": Param("string", "Nazwa pliku"),
        "number": Param("integer", "Numer warstwy", minimum=1),
    },
    sample_args={"name": "przyklad.gcode", "number": 1},
)
def layer(name: str, number: int) -> dict[str, Any]:
    return host_request("gcode.layer", name=name, number=number)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
