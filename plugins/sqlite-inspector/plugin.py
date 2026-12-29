"""Read-only browser of SQLite files."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="sqlite-inspector",
    name="Podgląd SQLite",
    description="Tabele, schematy i zapytania SELECT na bazach z ustawień. Plik jest zawsze otwierany tylko do odczytu.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_files"],
    category="dev",
    icon="database",
    host_services=["sqlite.tables", "sqlite.query"],
)


@plugin.tool(
    name="tables",
    title="Tabele",
    short_description="Pokazuje tabele i kolumny wybranej bazy.",
    examples=["pokaż tabele bazy"],
    tags=["sqlite", "baza", "tabele"],
    params={
        "database": Param("string", "Ścieżka bazy z ustawień", required=False, default=""),
    },
)
def tables(database: str) -> dict[str, Any]:
    return host_request("sqlite.tables", database=database)


@plugin.tool(
    name="query",
    title="Zapytanie SELECT",
    short_description="Wykonuje jedno zapytanie SELECT i zwraca najwyżej 200 wierszy.",
    tags=["sql", "select", "zapytanie"],
    params={
        "database": Param("string", "Ścieżka bazy z ustawień"),
        "sql": Param("string", "Zapytanie SELECT"),
    },
    sample_args={"database": "C:\\przyklad.db", "sql": "SELECT 1"},
)
def query(database: str, sql: str) -> dict[str, Any]:
    return host_request("sqlite.query", database=database, sql=sql)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
