"""Study cards: Markdown to one A4 page."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="study-pdf",
    name="Karta powtórek PDF",
    description="Zamienia tekst lub Markdown w jedną stronę A4 w dwóch kolumnach, z polskimi znakami. Podgląd bez zapisu, zapis jako nowy plik.",
    author="AETHER",
    risk_level="R0",
    capabilities=["local_storage"],
    category="productivity",
    icon="page",
    host_services=["card.sources", "card.load", "card.preview", "card.save", "card.open"],
)
_TITLE = Param("string", "Tytuł karty", required=False, default="")
_TEXT = Param("string", "Tekst lub Markdown")


@plugin.tool(
    name="sources",
    title="Dokumenty do wyboru",
    short_description="Pokazuje dokumenty Studia Markdown i notatki robocze.",
    tags=["karta", "dokumenty"],
)
def sources() -> dict[str, Any]:
    return host_request("card.sources")


@plugin.tool(
    name="load",
    title="Wczytaj dokument",
    short_description="Wczytuje treść dokumentu lub notatki.",
    tags=["karta", "wczytaj"],
    params={
        "source": Param("string", "Identyfikator z listy"),
    },
    sample_args={"source": "doc:1"},
)
def load(source: str) -> dict[str, Any]:
    return host_request("card.load", source=source)


@plugin.tool(
    name="preview",
    title="Podgląd karty",
    short_description="Składa stronę i pokazuje ją bez zapisywania.",
    tags=["karta", "podgląd"],
    params={"title": _TITLE, "text": _TEXT},
    sample_args={"text": "# Przykład"},
)
def preview(title: str, text: str) -> dict[str, Any]:
    return host_request("card.preview", title=title, text=text)


@plugin.tool(
    name="save",
    title="Zapisz kartę",
    short_description="Zapisuje kartę jako nowy plik w wybranym folderze.",
    tags=["karta", "pdf", "zapisz"],
    params={
        "title": _TITLE,
        "text": _TEXT,
        "name": Param("string", "Nazwa pliku", required=False, default=""),
    },
    sample_args={"text": "# Przykład"},
    risk_level="R1",
)
def save(title: str, text: str, name: str) -> dict[str, Any]:
    return host_request("card.save", title=title, text=text, name=name)


@plugin.tool(
    name="open",
    title="Otwórz kartę",
    short_description="Otwiera zapisaną kartę albo jej folder w Windows.",
    tags=["karta", "otwórz"],
    params={
        "ref": Param("string", "Identyfikator zapisanej karty"),
        "folder": Param("boolean", "Otwórz folder", required=False, default=False),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
    risk_level="R1",
)
def open_card(ref: str, folder: bool) -> dict[str, Any]:
    return host_request("card.open", ref=ref, folder=folder)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
