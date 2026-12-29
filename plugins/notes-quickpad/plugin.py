"""Quick local notes with tags, pinning and full-text search."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="notes-quickpad",
    name="Szybkie notatki",
    description="Notatki z tagami, przypinaniem, wyszukiwaniem i eksportem do Markdown. Zostają w lokalnej bazie; treści wyglądające na hasła nie są zapisywane.",
    author="AETHER",
    risk_level="R0",
    capabilities=["local_storage"],
    category="productivity",
    icon="note",
    host_services=["notes.search", "notes.save", "notes.pin", "notes.trash", "notes.export"],
)

NOTE_ID = Param("integer", "Numer notatki", minimum=1)


@plugin.tool(
    name="search",
    title="Szukaj notatek",
    short_description="Wyszukuje notatki po treści i tagach; bez zapytania pokazuje najnowsze.",
    examples=["pokaż moje notatki", "znajdź notatkę o drukarce"],
    tags=["notatka", "notatki", "szukaj"],
    params={
        "query": Param("string", "Szukane słowa", required=False, default=""),
        "tag": Param("string", "Tylko z tym tagiem", required=False, default=""),
        "trash": Param("boolean", "Pokaż kosz", required=False, default=False),
    },
)
def search(query: str, tag: str, trash: bool) -> dict[str, Any]:
    return host_request("notes.search", query=query[:200], tag=tag[:30], trash=trash)


@plugin.tool(
    name="save",
    title="Zapisz notatkę",
    short_description="Zapisuje nową notatkę albo zmienia istniejącą.",
    examples=["zanotuj: kupić filament"],
    tags=["zanotuj", "zapisz", "notatka"],
    params={
        "content": Param("string", "Treść notatki"),
        "tags": Param("string", "Tagi po przecinku", required=False, default=""),
        "note_id": Param("integer", "Numer zmienianej notatki; pusty = nowa", required=False, minimum=1),
    },
    sample_args={"content": "Przykład"},
    risk_level="R1",
)
def save(content: str, tags: str, note_id: int | None) -> dict[str, Any]:
    if len(content) > 20000:
        raise ValueError("Notatka może mieć najwyżej 20 000 znaków.")
    return host_request("notes.save", content=content, tags=tags[:200], note_id=note_id)


@plugin.tool(
    name="pin",
    title="Przypnij notatkę",
    short_description="Przypina notatkę na górze listy albo ją odpina.",
    tags=["przypnij", "notatka"],
    params={"note_id": NOTE_ID, "pinned": Param("boolean", "Przypięta", required=False, default=True)},
    sample_args={"note_id": 1},
    risk_level="R1",
)
def pin(note_id: int, pinned: bool) -> dict[str, Any]:
    return host_request("notes.pin", note_id=note_id, pinned=pinned)


@plugin.tool(
    name="trash",
    title="Kosz notatek",
    short_description="Przenosi notatkę do kosza na 30 dni albo ją przywraca.",
    tags=["usuń", "kosz", "notatka"],
    params={"note_id": NOTE_ID, "restore": Param("boolean", "Przywróć z kosza", required=False, default=False)},
    sample_args={"note_id": 1},
    risk_level="R1",
)
def trash(note_id: int, restore: bool) -> dict[str, Any]:
    return host_request("notes.trash", note_id=note_id, restore=restore)


@plugin.tool(
    name="export",
    title="Eksport notatek",
    short_description="Zapisuje wszystkie notatki do nowego pliku .md w folderze roboczym AETHER-a.",
    examples=["wyeksportuj notatki"],
    tags=["eksport", "markdown", "notatki"],
    risk_level="R1",
)
def export() -> dict[str, Any]:
    return host_request("notes.export")


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
