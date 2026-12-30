"""Catalog of host services: fixed backend code a built-in plugin may ask for by name.

The sandbox stays closed for plugin code (no processes, no database, no backend imports). A plugin that needs
such data returns ``{"host_request": {"service": ..., "params": {...}}}`` and the backend runs its own reviewed
implementation. Every service belongs to exactly one plugin id, must be declared in the manifest the user
accepted, and never runs with a lower risk level than the one listed here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

HOST_REQUEST_KEY = "host_request"


@dataclass(frozen=True, slots=True)
class HostService:
    owner: str
    risk: str = "R0"
    network: bool = False


HOST_SERVICES: dict[str, HostService] = {
    "git.pulse": HostService("git-pulse"),
    "ports.list": HostService("dev-ports"),
    "ports.kill": HostService("dev-ports", "R2"),
    "weather.forecast": HostService("weather-openmeteo", "R1", network=True),
    "system.snapshot": HostService("system-sentinel"),
    "notes.search": HostService("notes-quickpad"),
    "notes.save": HostService("notes-quickpad", "R1"),
    "notes.pin": HostService("notes-quickpad", "R1"),
    "notes.trash": HostService("notes-quickpad", "R1"),
    "notes.export": HostService("notes-quickpad", "R1"),
    "focus.start": HostService("focus-tracker", "R1"),
    "focus.stop": HostService("focus-tracker", "R1"),
    "focus.stats": HostService("focus-tracker"),
    "klipper.status": HostService("klipper-monitor", "R1", network=True),
    "cube.save": HostService("speed-scramble", "R1"),
    "cube.undo": HostService("speed-scramble", "R1"),
    "cube.session": HostService("speed-scramble"),
    "rss.fetch": HostService("rss-digest", "R1", network=True),
    "rss.summary": HostService("rss-digest", "R2", network=True),
    "net.status": HostService("net-pulse"),
    "net.measure": HostService("net-pulse", "R1", network=True),
    "sqlite.tables": HostService("sqlite-inspector"),
    "sqlite.query": HostService("sqlite-inspector"),
    "files.preview": HostService("file-organizer"),
    "files.move": HostService("file-organizer", "R2"),
    "files.undo": HostService("file-organizer", "R2"),
    "duplicates.scan": HostService("duplicate-finder"),
    "duplicates.quarantine": HostService("duplicate-finder", "R2"),
    "duplicates.undo": HostService("duplicate-finder", "R2"),
    "scribe.status": HostService("git-scribe"),
    "scribe.describe": HostService("git-scribe"),
    "scribe.result": HostService("git-scribe"),
    "scribe.cloud": HostService("git-scribe", "R2", network=True),
    "card.sources": HostService("study-pdf"),
    "card.load": HostService("study-pdf"),
    "card.preview": HostService("study-pdf"),
    "card.save": HostService("study-pdf", "R1"),
    "card.open": HostService("study-pdf", "R1"),
    "qr.save": HostService("qr-barcode-lab", "R1"),
    "gcode.files": HostService("gcode-inspector"),
    "gcode.inspect": HostService("gcode-inspector"),
    "gcode.layer": HostService("gcode-inspector"),
    "cards.overview": HostService("flashcard-deck"),
    "cards.study": HostService("flashcard-deck"),
    "cards.search": HostService("flashcard-deck"),
    "cards.review": HostService("flashcard-deck", "R1"),
    "cards.save": HostService("flashcard-deck", "R1"),
    "cards.remove": HostService("flashcard-deck", "R1"),
    "cards.import": HostService("flashcard-deck", "R1"),
    "http.prepare": HostService("http-scratchpad"),
    "http.fetch": HostService("http-scratchpad", "R1", network=True),
    "http.send": HostService("http-scratchpad", "R2", network=True),
    "habits.overview": HostService("habit-streak"),
    "habits.add": HostService("habit-streak", "R1"),
    "habits.check": HostService("habit-streak", "R1"),
    "habits.archive": HostService("habit-streak", "R1"),
    "log.tail": HostService("regex-log-tailer"),
    "markdown.list": HostService("markdown-studio"),
    "markdown.open": HostService("markdown-studio"),
    "markdown.save": HostService("markdown-studio", "R1"),
    "markdown.trash": HostService("markdown-studio", "R1"),
    "markdown.export": HostService("markdown-studio", "R1"),
}


def host_request_of(result: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """Return (service, params) when a plugin result is a host request; raise ValueError when malformed."""
    if HOST_REQUEST_KEY not in result:
        return None
    request = result[HOST_REQUEST_KEY]
    if (
        len(result) != 1
        or not isinstance(request, dict)
        or set(request) != {"service", "params"}
        or not isinstance(request["service"], str)
        or not isinstance(request["params"], dict)
    ):
        raise ValueError("Nieprawidłowe żądanie usługi hosta.")
    return request["service"], request["params"]
