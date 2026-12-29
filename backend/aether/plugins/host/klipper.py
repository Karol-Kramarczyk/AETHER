"""Read-only status of a 3D printer (Klipper with Moonraker) in the home network."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import httpx

from aether.plugins.host.netguard import lan_address_problem
from aether.tools.models import ToolExecutionError

# The only address this module ever asks for, always with GET.
STATUS_PATH = "/printer/objects/query"
STATUS_QUERY = "print_stats&virtual_sdcard&display_status&extruder&heater_bed"
_STATES = {
    "standby": "bezczynna", "printing": "drukuje", "paused": "wstrzymana", "complete": "wydruk zakończony",
    "cancelled": "wydruk anulowany", "error": "błąd",
}  # fmt: skip


def _minutes(seconds: float) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def printer_status(http: httpx.Client, address: str, port: int, *, now: datetime | None = None) -> dict[str, Any]:
    if not address:
        raise ToolExecutionError("Podaj adres IP drukarki w ustawieniach wtyczki.")
    if problem := lan_address_problem(address):
        raise ToolExecutionError(f"Zablokowano adres (ochrona SSRF): {problem}")
    try:
        response = http.get(f"http://{address}:{port}{STATUS_PATH}?{STATUS_QUERY}")
        if response.status_code != 200:
            raise ToolExecutionError(f"Drukarka odpowiedziała kodem {response.status_code}.")
        status = response.json()["result"]["status"]
        stats = status.get("print_stats") or {}
        progress = float(
            (status.get("virtual_sdcard") or {}).get("progress") or (status.get("display_status") or {}).get("progress") or 0
        )
        elapsed = float(stats.get("print_duration") or 0)
        nozzle, bed = status.get("extruder") or {}, status.get("heater_bed") or {}
        state = str(stats.get("state") or "standby")
        filename = str(stats.get("filename") or "")[:200]
        temperatures = {
            "nozzle_c": round(float(nozzle.get("temperature") or 0), 1), "nozzle_target_c": float(nozzle.get("target") or 0),
            "bed_c": round(float(bed.get("temperature") or 0), 1), "bed_target_c": float(bed.get("target") or 0),
        }  # fmt: skip
    except httpx.HTTPError as exc:
        raise ToolExecutionError("Drukarka nie odpowiada. Sprawdź, czy jest włączona, oraz jej adres IP.") from exc
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ToolExecutionError("Pod tym adresem nie działa Moonraker.") from exc
    result: dict[str, Any] = {
        "state": _STATES.get(state, state[:40]), "file": filename or None, "progress_percent": round(progress * 100, 1),
        "elapsed": _minutes(elapsed) if elapsed else None, "remaining": None, "eta": None, "temperatures": temperatures,
    }  # fmt: skip
    summary = f"Drukarka: {result['state']}, głowica {temperatures['nozzle_c']:.0f}°C, stół {temperatures['bed_c']:.0f}°C."
    if state in {"printing", "paused"}:
        summary = f"Drukarka {result['state']} {filename or 'plik'}: {result['progress_percent']:.0f}%."
        if state == "printing" and progress > 0.01 and elapsed > 0:
            left = elapsed / progress - elapsed
            result["remaining"] = _minutes(left)
            result["eta"] = ((now or datetime.now()) + timedelta(seconds=left)).strftime("%H:%M")
            summary += f" Zostało około {result['remaining']}, koniec około {result['eta']}."
    return result | {"summary": summary}
