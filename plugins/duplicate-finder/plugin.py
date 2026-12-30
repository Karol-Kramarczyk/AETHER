"""Finds identical files and moves picked copies to quarantine."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="duplicate-finder",
    name="Wyszukiwarka duplikatów",
    description="Znajduje identyczne pliki w wybranym folderze (rozmiar, skrót początku i końca, SHA-256). Zaznaczone kopie przenosi do kwarantanny po zgodzie, nigdy nie usuwa.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_files", "move_files"],
    category="productivity",
    icon="copies",
    host_services=["duplicates.scan", "duplicates.quarantine", "duplicates.undo"],
)


@plugin.tool(
    name="scan",
    title="Szukaj duplikatów",
    short_description="Pokazuje grupy identycznych plików i miejsce do odzyskania. Niczego nie zmienia.",
    examples=["znajdź duplikaty plików"],
    tags=["duplikaty", "kopie", "pliki", "miejsce"],
    params={
        "folder": Param("string", "Folder z ustawień", required=False, default=""),
    },
)
def scan(folder: str) -> dict[str, Any]:
    return host_request("duplicates.scan", folder=folder)


@plugin.tool(
    name="quarantine",
    title="Przenieś kopie do kwarantanny",
    short_description="Przenosi zaznaczone kopie do podfolderu. Wymaga zgody.",
    tags=["kwarantanna", "duplikaty"],
    params={
        "ref": Param("string", "Identyfikator wyszukiwania"),
        "picked": Param("string", "Numery plików oddzielone przecinkami"),
    },
    sample_args={"ref": "00000000000000000000000000000000", "picked": "2"},
    risk_level="R2",
)
def quarantine(ref: str, picked: str) -> dict[str, Any]:
    return host_request("duplicates.quarantine", ref=ref, picked=picked)


@plugin.tool(
    name="undo",
    title="Przywróć z kwarantanny",
    short_description="Przenosi ostatnio odłożone kopie z powrotem. Wymaga zgody.",
    tags=["cofnij", "kwarantanna"],
    params={
        "ref": Param("string", "Identyfikator przeniesienia"),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
    risk_level="R2",
)
def undo(ref: str) -> dict[str, Any]:
    return host_request("duplicates.undo", ref=ref)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
