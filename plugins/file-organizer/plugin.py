"""Groups files of one folder by type or date and finds identical copies."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="file-organizer",
    name="Porządki w plikach",
    description="Podgląd porządków w wybranym folderze: grupy według typu lub daty i identyczne kopie. Przenosi dopiero po zgodzie, nigdy nie usuwa.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_files", "move_files"],
    category="productivity",
    icon="folder",
    host_services=["files.preview", "files.move", "files.undo"],
)


@plugin.tool(
    name="preview",
    title="Podgląd porządków",
    short_description="Pokazuje, co gdzie by trafiło. Niczego nie zmienia.",
    examples=["uporządkuj folder"],
    tags=["porządek", "duplikaty", "pliki"],
    params={
        "folder": Param("string", "Folder z ustawień", required=False, default=""),
        "by": Param("string", "Grupowanie", required=False, default="type", enum=("type", "date")),
        "collect_duplicates": Param("boolean", "Kopie do folderu Duplikaty", required=False, default=False),
    },
)
def preview(folder: str, by: str, collect_duplicates: bool) -> dict[str, Any]:
    return host_request("files.preview", folder=folder, by=by, collect_duplicates=collect_duplicates)


@plugin.tool(
    name="move",
    title="Przenieś według podglądu",
    short_description="Przenosi pliki dokładnie tak, jak w podglądzie. Wymaga zgody.",
    tags=["przenieś", "pliki"],
    params={
        "ref": Param("string", "Identyfikator podglądu"),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
    risk_level="R2",
)
def move(ref: str) -> dict[str, Any]:
    return host_request("files.move", ref=ref)


@plugin.tool(
    name="undo",
    title="Cofnij przeniesienie",
    short_description="Przenosi pliki z ostatnich porządków z powrotem. Wymaga zgody.",
    tags=["cofnij", "pliki"],
    params={
        "ref": Param("string", "Identyfikator przeniesienia"),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
    risk_level="R2",
)
def undo(ref: str) -> dict[str, Any]:
    return host_request("files.undo", ref=ref)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
