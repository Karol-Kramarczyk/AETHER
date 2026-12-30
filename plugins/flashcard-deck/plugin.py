"""Flashcards with spaced repetition."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="flashcard-deck",
    name="Fiszki",
    description="Talie fiszek z powtórkami SM-2, importem z CSV i Markdown oraz statystykami. Wszystko w lokalnej bazie.",
    author="AETHER",
    risk_level="R0",
    capabilities=["local_storage"],
    category="productivity",
    icon="cards",
    host_services=["cards.overview", "cards.study", "cards.search", "cards.review", "cards.save", "cards.remove", "cards.import"],
)


@plugin.tool(
    name="overview",
    title="Talie i statystyki",
    short_description="Pokazuje talie, liczbę powtórek i passę.",
    examples=["ile mam fiszek do powtórki"],
    tags=["fiszki", "talie", "statystyki"],
)
def overview() -> dict[str, Any]:
    return host_request("cards.overview")


@plugin.tool(
    name="study",
    title="Nauka",
    short_description="Zwraca następną fiszkę do powtórki.",
    examples=["ucz mnie fiszek"],
    tags=["nauka", "powtórka", "fiszki"],
    params={
        "deck": Param("string", "Talia; puste = wszystkie", required=False, default=""),
    },
)
def study(deck: str) -> dict[str, Any]:
    return host_request("cards.study", deck=deck)


@plugin.tool(
    name="search",
    title="Szukaj fiszek",
    short_description="Wyszukuje fiszki po treści.",
    tags=["szukaj", "fiszki"],
    params={
        "query": Param("string", "Szukany tekst", required=False, default=""),
        "deck": Param("string", "Talia", required=False, default=""),
    },
)
def search(query: str, deck: str) -> dict[str, Any]:
    return host_request("cards.search", query=query, deck=deck)


@plugin.tool(
    name="review",
    title="Oceń odpowiedź",
    short_description="Zapisuje ocenę i ustala termin następnej powtórki.",
    tags=["ocena", "powtórka"],
    params={
        "card_id": Param("integer", "Numer fiszki", minimum=1),
        "grade": Param("string", "Ocena", enum=("again", "hard", "good", "easy")),
    },
    sample_args={"card_id": 1, "grade": "good"},
    risk_level="R1",
)
def review(card_id: int, grade: str) -> dict[str, Any]:
    return host_request("cards.review", card_id=card_id, grade=grade)


@plugin.tool(
    name="save",
    title="Zapisz fiszkę",
    short_description="Dodaje fiszkę albo zmienia istniejącą.",
    tags=["dodaj", "fiszka"],
    params={
        "deck": Param("string", "Talia", required=False, default=""),
        "front": Param("string", "Pytanie"),
        "back": Param("string", "Odpowiedź"),
        "card_id": Param("integer", "Numer zmienianej fiszki", required=False, minimum=1),
    },
    sample_args={"front": "Stolica Polski", "back": "Warszawa"},
    risk_level="R1",
)
def save(deck: str, front: str, back: str, card_id: int | None) -> dict[str, Any]:
    return host_request("cards.save", deck=deck, front=front, back=back, card_id=card_id)


@plugin.tool(
    name="remove",
    title="Usuń fiszkę",
    short_description="Usuwa jedną fiszkę i zwraca jej treść, aby dało się to cofnąć.",
    tags=["usuń", "fiszka"],
    params={
        "card_id": Param("integer", "Numer fiszki", minimum=1),
    },
    sample_args={"card_id": 1},
    risk_level="R1",
)
def remove(card_id: int) -> dict[str, Any]:
    return host_request("cards.remove", card_id=card_id)


@plugin.tool(
    name="import_cards",
    title="Import fiszek",
    short_description="Dodaje fiszki z CSV (pytanie;odpowiedź) albo Markdown (pytanie :: odpowiedź).",
    tags=["import", "csv", "markdown"],
    params={
        "text": Param("string", "Treść pliku"),
        "deck": Param("string", "Talia", required=False, default=""),
        "format": Param("string", "Format", required=False, default="csv", enum=("csv", "markdown")),
    },
    sample_args={"text": "kot;cat"},
    risk_level="R1",
)
def import_cards(text: str, deck: str, format: str) -> dict[str, Any]:
    return host_request("cards.import", text=text, deck=deck, format=format)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
