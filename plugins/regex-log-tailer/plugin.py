"""Reads the end of a chosen log file."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="regex-log-tailer",
    name="Podgląd logów",
    description="Końcówka pliku z ustawień z kolorami poziomów, filtrem tekstowym lub regex i licznikiem błędów. Sekrety są ukryte.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_files"],
    category="dev",
    icon="scroll",
    host_services=["log.tail"],
)


@plugin.tool(
    name="tail",
    title="Końcówka logu",
    short_description="Pokazuje ostatnie wiersze, które pasują do filtra.",
    examples=["pokaż błędy z logu"],
    tags=["log", "błędy", "regex"],
    params={
        "file": Param("string", "Plik z ustawień", required=False, default=""),
        "text": Param("string", "Szukany tekst lub wzorzec", required=False, default=""),
        "regex": Param("boolean", "To wyrażenie regularne", required=False, default=False),
        "level": Param("string", "Tylko poziom", required=False, default="", enum=("", "DEBUG", "INFO", "WARN", "ERROR")),
        "lines": Param("integer", "Liczba wierszy", required=False, default=200, minimum=10, maximum=500),
        "minutes": Param("integer", "Okno licznika błędów (min)", required=False, default=60, minimum=1, maximum=10080),
    },
)
def tail(file: str, text: str, regex: bool, level: str, lines: int, minutes: int) -> dict[str, Any]:
    return host_request("log.tail", file=file, text=text, regex=regex, level=level, lines=lines, minutes=minutes)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
