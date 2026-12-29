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
