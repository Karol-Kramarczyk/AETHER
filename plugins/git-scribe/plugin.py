"""Describes staged changes and proposes commit messages."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="git-scribe",
    name="Git Scribe",
    description="Streszcza przygotowane zmiany i proponuje komunikaty commitów. Domyślnie lokalnie (Ollama lub reguły). Tylko czyta: bez commit i push.",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_files"],
    category="dev",
    icon="quill",
    network=True,
    host_services=["scribe.status", "scribe.describe", "scribe.result", "scribe.cloud"],
)


@plugin.tool(
    name="status",
    title="Stan zmian",
    short_description="Pokazuje przygotowane i pozostałe zmiany repozytorium.",
    tags=["git", "zmiany"],
    params={
        "repository": Param("string", "Repozytorium z ustawień", required=False, default=""),
    },
)
def status(repository: str) -> dict[str, Any]:
    return host_request("scribe.status", repository=repository)


@plugin.tool(
    name="describe",
    title="Opisz zmiany na tym komputerze",
    short_description="Streszcza przygotowane zmiany i podaje komunikaty commita. Nic nie opuszcza komputera.",
    tags=["git", "commit", "opis"],
    params={
        "repository": Param("string", "Repozytorium z ustawień"),
    },
    sample_args={"repository": "C:/repo"},
)
def describe(repository: str) -> dict[str, Any]:
    return host_request("scribe.describe", repository=repository)


@plugin.tool(
    name="result",
    title="Odbierz opis",
    short_description="Zwraca opis przygotowany przez lokalny model, gdy jest gotowy.",
    tags=["git", "opis"],
    params={
        "ref": Param("string", "Identyfikator opisu"),
    },
    sample_args={"ref": "00000000000000000000000000000000"},
)
def result(ref: str) -> dict[str, Any]:
    return host_request("scribe.result", ref=ref)


@plugin.tool(
    name="describe_cloud",
    title="Opisz zmiany przez Gemini",
    short_description="Wysyła zamaskowane zmiany do Google Gemini. Za każdym razem wymaga zgody.",
    tags=["git", "commit", "gemini"],
    params={
        "repository": Param("string", "Repozytorium z ustawień"),
    },
    sample_args={"repository": "C:/repo"},
    risk_level="R2",
)
def describe_cloud(repository: str) -> dict[str, Any]:
    return host_request("scribe.cloud", repository=repository)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
