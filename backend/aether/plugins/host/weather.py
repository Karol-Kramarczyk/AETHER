"""Weather from Open-Meteo (free, no key). Only the city name and rounded coordinates are sent."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

from aether.core.tasks.computer_commands import fold
from aether.tools.models import ToolExecutionError

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 15 * 60
PRIVACY_NOTE = "Do Open-Meteo wysłano nazwę miejscowości i jej przybliżone współrzędne."
_CODES = (
    ({0}, "bezchmurnie"), ({1, 2}, "częściowe zachmurzenie"), ({3}, "pochmurno"), ({45, 48}, "mgła"),
    ({51, 53, 55}, "mżawka"), ({56, 57, 66, 67}, "marznący deszcz"), ({61, 63, 80, 81}, "deszcz"),
    ({65, 82}, "ulewny deszcz"), ({71, 73, 77, 85}, "śnieg"), ({75, 86}, "intensywny śnieg"),
    ({95, 96, 99}, "burza"),
)  # fmt: skip
_ENDINGS = (
    ("ymstoku", "ystok"), ("owie", "ów"), ("odzi", "ódź"), ("ach", "e"), ("ach", "y"), ("niu", "ń"), ("iu", ""),
    ("olu", "ole"), ("em", "e"), ("ni", "nia"), ("szczy", "szcz"), ("rze", "ra"), ("cie", "ta"), ("wie", "wa"),
    ("nie", "n"), ("nie", "na"), ("ie", "a"), ("u", ""), ("i", ""),
)  # fmt: skip


def describe_code(code: Any) -> str:
    return next((text for codes, text in _CODES if code in codes), "brak opisu")


def base_forms(city: str) -> list[str]:
    """Guesses for a Polish locative ("w Krakowie" → "Kraków"), then the name as typed."""
    guesses = [city[: -len(end)] + base for end, base in _ENDINGS if city.lower().endswith(end)]
    return list(dict.fromkeys([*(name for name in guesses if len(name) >= 3)][:3] + [city]))


class WeatherService:
    def __init__(self, http: Callable[[], httpx.Client], *, clock: Callable[[], float] = time.monotonic) -> None:
        self._http = http
        self._clock = clock
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def forecast(self, city: str, *, inflected: bool = False) -> dict[str, Any]:
        city = " ".join(city.split())
        if not city:
            raise ToolExecutionError("Podaj miejscowość w ustawieniach wtyczki Pogoda albo w poleceniu.")
        key = fold(city)
        with self._lock:
            cached = self._cache.get(key)
        if cached and self._clock() - cached[0] < CACHE_SECONDS:
            return cached[1] | {"from_cache": True}
        try:
            with self._http() as http:
                place = self._find(http, base_forms(city) if inflected else [city])
                data = self._get(
                    http, FORECAST_URL,
                    {
                        "latitude": round(place["latitude"], 2), "longitude": round(place["longitude"], 2),
                        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                        "hourly": "temperature_2m,precipitation_probability,weather_code",
                        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                        "timezone": "auto", "forecast_days": 3, "forecast_hours": 24,
                    },
                )  # fmt: skip
            result = self._shape(place, data)
        except httpx.HTTPError as exc:
            raise ToolExecutionError("Open-Meteo nie odpowiada. Sprawdź połączenie z internetem.") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ToolExecutionError("Open-Meteo zwróciło nieoczekiwaną odpowiedź.") from exc
        with self._lock:
            if len(self._cache) > 20:
                self._cache.clear()
            self._cache[key] = (self._clock(), result)
        return result | {"from_cache": False}

    @staticmethod
    def _get(http: httpx.Client, url: str, params: dict[str, Any]) -> dict[str, Any]:
        response = http.get(url, params=params)
        response.raise_for_status()
        return response.json()

    def _find(self, http: httpx.Client, names: list[str]) -> dict[str, Any]:
        for name in names:
            found = self._get(http, GEOCODING_URL, {"name": name, "count": 1, "language": "pl", "format": "json"})
            if found.get("results"):
                return found["results"][0]
        raise ToolExecutionError(f"Nie znaleziono miejscowości „{names[0]}”.")

    @staticmethod
    def _shape(place: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
        now, hourly, daily = data["current"], data["hourly"], data["daily"]
        name = ", ".join(str(part) for part in (place["name"], place.get("country")) if part)
        current = {
            "temperature_c": now["temperature_2m"], "feels_like_c": now["apparent_temperature"],
            "humidity_percent": now["relative_humidity_2m"], "wind_kmh": now["wind_speed_10m"],
            "description": describe_code(now["weather_code"]),
        }  # fmt: skip
        hours = [
            {"time": when[-5:], "temperature_c": temp, "rain_percent": rain, "description": describe_code(code)}
            for when, temp, rain, code in zip(
                hourly["time"], hourly["temperature_2m"], hourly["precipitation_probability"], hourly["weather_code"],
                strict=True,
            )
        ]  # fmt: skip
        days = [
            {"date": day, "min_c": low, "max_c": high, "rain_percent": rain, "description": describe_code(code)}
            for day, low, high, rain, code in zip(
                daily["time"], daily["temperature_2m_min"], daily["temperature_2m_max"],
                daily["precipitation_probability_max"], daily["weather_code"], strict=True,
            )
        ]  # fmt: skip
        summary = (
            f"{place['name']}: {round(current['temperature_c'])}°C, {current['description']}, "
            f"odczuwalna {round(current['feels_like_c'])}°C, wiatr {round(current['wind_kmh'])} km/h. "
            f"Dziś od {round(days[0]['min_c'])} do {round(days[0]['max_c'])}°C, "
            f"szansa opadów {days[0]['rain_percent'] or 0}%."
        )
        return {
            "place": name, "current": current, "days": days, "next_24h": hours, "privacy_note": PRIVACY_NOTE,
            "summary": summary,
        }  # fmt: skip
