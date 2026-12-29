"""Markdown documents with a live preview."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="markdown-studio",
    name="Studio Markdown",
    description="Edytor Markdown z podglądem, spisem treści i licznikiem słów. Dokumenty są w lokalnej bazie, eksport do .md.",
    author="AETHER",
    risk_level="R0",
    capabilities=["local_storage"],
    category="productivity",
    icon="markdown",
    host_services=["markdown.list", "markdown.open", "markdown.save", "markdown.trash", "markdown.export"],
)


@plugin.tool(
    name="list",
    title="Dokumenty",
    short_description="Pokazuje zapisane dokumenty.",
    examples=["pokaż dokumenty markdown"],
    tags=["markdown", "dokumenty"],
    params={
        "trash": Param("boolean", "Pokaż kosz", required=False, default=False),
    },
)
def list_documents(trash: bool) -> dict[str, Any]:
    return host_request("markdown.list", trash=trash)


@plugin.tool(
    name="open",
    title="Otwórz dokument",
    short_description="Zwraca treść dokumentu.",
    tags=["markdown", "otwórz"],
    params={
        "doc_id": Param("integer", "Numer dokumentu", minimum=1),
    },
    sample_args={"doc_id": 1},
)
def open_document(doc_id: int) -> dict[str, Any]:
    return host_request("markdown.open", doc_id=doc_id)


@plugin.tool(
    name="save",
    title="Zapisz dokument",
    short_description="Zapisuje nowy albo zmieniony dokument.",
    tags=["markdown", "zapisz"],
    params={
        "title": Param("string", "Tytuł", required=False, default=""),
        "content": Param("string", "Treść"),
        "doc_id": Param("integer", "Numer zmienianego dokumentu", required=False, minimum=1),
    },
    sample_args={"content": "# Przykład"},
    risk_level="R1",
)
def save(title: str, content: str, doc_id: int | None) -> dict[str, Any]:
    return host_request("markdown.save", title=title, content=content, doc_id=doc_id)


@plugin.tool(
    name="trash",
    title="Kosz",
    short_description="Przenosi dokument do kosza albo go przywraca.",
    tags=["markdown", "usuń"],
    params={
        "doc_id": Param("integer", "Numer dokumentu", minimum=1),
        "restore": Param("boolean", "Przywróć", required=False, default=False),
    },
    sample_args={"doc_id": 1},
    risk_level="R1",
)
def trash(doc_id: int, restore: bool) -> dict[str, Any]:
    return host_request("markdown.trash", doc_id=doc_id, restore=restore)


@plugin.tool(
    name="export",
    title="Eksport do .md",
    short_description="Zapisuje dokument jako nowy plik w folderze roboczym AETHER-a.",
    tags=["markdown", "eksport"],
    params={
        "doc_id": Param("integer", "Numer dokumentu", minimum=1),
    },
    sample_args={"doc_id": 1},
    risk_level="R1",
)
def export(doc_id: int) -> dict[str, Any]:
    return host_request("markdown.export", doc_id=doc_id)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
