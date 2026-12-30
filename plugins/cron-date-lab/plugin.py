"""Dates, workdays, time zones and cron schedules computed offline."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="cron-date-lab",
    name="Daty i cron",
    description="Różnice dat, dni robocze z polskimi świętami, odliczanie, strefy czasowe i najbliższe uruchomienia cron. Bez sieci.",
    author="AETHER",
    risk_level="R0",
    category="dev",
    icon="calendar",
)

ALIASES = {
    "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *", "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *",
}  # fmt: skip
MONTHS = {name: number for number, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
WEEKDAYS = {name: number for number, name in enumerate("sun mon tue wed thu fri sat".split())}
FIELDS = (
    ("minuta", 0, 59, {}), ("godzina", 0, 23, {}), ("dzień miesiąca", 1, 31, {}), ("miesiąc", 1, 12, MONTHS),
    ("dzień tygodnia", 0, 7, WEEKDAYS),
)  # fmt: skip
DAY_NAMES = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")


def read_date(text: str, label: str) -> date:
    text = text.strip().lower()
    if text in {"", "dziś", "dzis", "dzisiaj", "today"}:
        return date.today()
    if match := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", text):
        text = f"{match[3]}-{int(match[2]):02}-{int(match[1]):02}"
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise ValueError(f"{label}: podaj datę jako RRRR-MM-DD lub DD.MM.RRRR.") from exc


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(f"Nie znam strefy „{name[:60]}”. Przykład: Europe/Warsaw, America/New_York, UTC.") from exc


def easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1)


def holidays(year: int) -> set[date]:
    """Polish public holidays; 24 December is a day off since 2025."""
    fixed = [(1, 1), (1, 6), (5, 1), (5, 3), (8, 15), (11, 1), (11, 11), (12, 25), (12, 26)]
    if year >= 2025:
        fixed.append((12, 24))
    sunday = easter(year)
    return {date(year, month, day) for month, day in fixed} | {sunday + timedelta(days=1), sunday + timedelta(days=60)}


def calendar_parts(start: date, end: date) -> tuple[int, int, int]:
    """Whole years, months and days between two ordered dates."""
    months = (end.year - start.year) * 12 + end.month - start.month
    while True:
        year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
        last = (date(year + month // 11, month % 12 + 1 + 1 if month < 11 else 1, 1) - timedelta(days=1)).day
        moved = date(year, month + 1, min(start.day, last))
        if moved <= end:
            return months // 12, months % 12, (end - moved).days
        months -= 1


@plugin.tool(
    name="difference",
    title="Różnica dat",
    short_description="Liczy dni, tygodnie i dni robocze między dwiema datami.",
    examples=["ile dni od 2026-01-01 do 2026-12-24"],
    tags=["data", "różnica", "dni robocze"],
    params={
        "start": Param("string", "Od (RRRR-MM-DD; puste = dziś)", required=False, default="dziś"),
        "end": Param("string", "Do (RRRR-MM-DD; puste = dziś)", required=False, default="dziś"),
        "polish_holidays": Param("boolean", "Pomiń polskie święta", required=False, default=True),
    },
    sample_args={"start": "2026-01-01", "end": "2026-12-31"},
)
def difference(start: str, end: str, polish_holidays: bool) -> dict[str, Any]:
    first, last = read_date(start, "Od"), read_date(end, "Do")
    low, high = min(first, last), max(first, last)
    days = (high - low).days
    if days > 366 * 200:
        raise ValueError("Zakres może mieć najwyżej 200 lat.")
    free = set().union(*(holidays(year) for year in range(low.year, high.year + 1))) if polish_holidays else set()
    # The first day counts and the last one does not, so neighbouring ranges add up.
    work = sum(
        1 for offset in range(days) if (day := low + timedelta(days=offset)).weekday() < 5 and day not in free
    )
    years, months, rest = calendar_parts(low, high)
    return {
        "days": (last - first).days, "weeks": days // 7, "weeks_rest_days": days % 7, "workdays": work,
        "years": years, "months": months, "rest_days": rest, "start_day": DAY_NAMES[first.weekday()],
        "end_day": DAY_NAMES[last.weekday()],
        "summary": f"{days} dni ({years} lat, {months} mies., {rest} dni), w tym {work} roboczych.",
    }  # fmt: skip


@plugin.tool(
    name="add_workdays",
    title="Dodaj dni robocze",
    short_description="Podaje datę po podanej liczbie dni roboczych.",
    tags=["dni robocze", "termin"],
    params={
        "start": Param("string", "Od (RRRR-MM-DD; puste = dziś)", required=False, default="dziś"),
        "count": Param("integer", "Dni robocze", minimum=-2000, maximum=2000),
        "polish_holidays": Param("boolean", "Pomiń polskie święta", required=False, default=True),
    },
    sample_args={"start": "2026-01-01", "count": 10},
)
def add_workdays(start: str, count: int, polish_holidays: bool) -> dict[str, Any]:
    day, left = read_date(start, "Od"), abs(count)
    step = timedelta(days=1 if count >= 0 else -1)
    while left:
        day += step
        if day.weekday() < 5 and not (polish_holidays and day in holidays(day.year)):
            left -= 1
    return {"date": day.isoformat(), "day": DAY_NAMES[day.weekday()], "summary": f"{day:%d.%m.%Y} ({DAY_NAMES[day.weekday()]})."}


@plugin.tool(
    name="convert_time",
    title="Strefy czasowe",
    short_description="Przelicza godzinę między strefami czasowymi.",
    examples=["która jest godzina w America/New_York"],
    tags=["strefa", "czas", "godzina"],
    params={
        "time": Param("string", "RRRR-MM-DD GG:MM albo GG:MM; puste = teraz", required=False, default="teraz"),
        "from_zone": Param("string", "Ze strefy", required=False, default="Europe/Warsaw"),
        "to_zone": Param("string", "Do strefy", required=False, default="UTC"),
    },
)
def convert_time(time: str, from_zone: str, to_zone: str) -> dict[str, Any]:
    source, target = zone(from_zone), zone(to_zone)
    text = time.strip().replace("T", " ")
    if text.lower() in {"", "teraz", "now"}:
        moment = datetime.now(source)
    else:
        if re.fullmatch(r"\d{1,2}:\d{2}", text):
            text = f"{datetime.now(source):%Y-%m-%d} {text.zfill(5)}"
        try:
            moment = datetime.fromisoformat(text).replace(tzinfo=source)
        except ValueError as exc:
            raise ValueError("Podaj czas jako RRRR-MM-DD GG:MM albo GG:MM.") from exc
    there = moment.astimezone(target)
    return {
        "from": moment.isoformat(timespec="minutes"), "to": there.isoformat(timespec="minutes"),
        "summary": f"{moment:%d.%m.%Y %H:%M} ({from_zone}) to {there:%d.%m.%Y %H:%M} ({to_zone}).",
    }  # fmt: skip


def cron_field(text: str, label: str, low: int, high: int, names: dict[str, int]) -> set[int]:
    def number(raw: str) -> int:
        value = names.get(raw.lower(), int(raw) if raw.isascii() and raw.isdigit() else -1)
        if not low <= value <= high:
            raise ValueError(f"Pole „{label}”: „{raw[:20]}” jest poza zakresem {low}–{high}.")
        return value

    found: set[int] = set()
    for part in text.split(","):
        body, slash, step_text = part.partition("/")
        if slash and not (step_text.isascii() and step_text.isdigit() and 0 < int(step_text) <= high):
            raise ValueError(f"Pole „{label}”: nieprawidłowy krok „{step_text[:20]}”.")
        step = int(step_text) if slash else 1
        if body == "*":
            first, last = low, high
        elif "-" in body:
            a, b = body.split("-", 1)
            first, last = number(a), number(b)
            if first > last:
                raise ValueError(f"Pole „{label}”: zakres {body} jest odwrócony.")
        else:
            first = number(body)
            last = high if slash else first
        found.update(range(first, last + 1, step))
    return found


def cron_runs(expression: str, name: str, count: int, now: datetime | None = None) -> list[datetime]:
    parts = ALIASES.get(expression.strip().lower(), expression).split()
    if len(parts) != 5:
        raise ValueError("Wyrażenie cron ma 5 pól: minuta godzina dzień miesiąc dzień_tygodnia.")
    minutes, hours, days, months, weekdays = (
        cron_field(part, label, low, high, names) for part, (label, low, high, names) in zip(parts, FIELDS)
    )
    weekdays = {value % 7 for value in weekdays}
    any_day, any_weekday = parts[2].startswith("*"), parts[4].startswith("*")
    place = zone(name)
    now = now or datetime.now(place)
    runs, day = [], now.date()
    for _ in range(366 * 9):  # a schedule for 29 February can wait eight years
        by_day, by_weekday = day.day in days, day.isoweekday() % 7 in weekdays
        # When both fields are restricted, cron runs if either of them matches.
        fits = by_day and by_weekday if any_day or any_weekday else by_day or by_weekday
        if day.month in months and fits:
            for hour in sorted(hours):
                for minute in sorted(minutes):
                    moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=place)
                    # An hour skipped by the change to summer time does not exist.
                    exists = moment.astimezone(UTC).astimezone(place).replace(tzinfo=None) == moment.replace(tzinfo=None)
                    if moment > now and exists:
                        runs.append(moment)
                        if len(runs) == count:
                            return runs
        day += timedelta(days=1)
    return runs


@plugin.tool(
    name="cron",
    title="Harmonogram cron",
    short_description="Sprawdza wyrażenie cron i podaje najbliższe uruchomienia.",
    examples=["sprawdź cron 0 9 * * 1-5"],
    tags=["cron", "harmonogram"],
    params={
        "expression": Param("string", "Wyrażenie, np. 0 9 * * 1-5"),
        "zone_name": Param("string", "Strefa czasowa", required=False, default="Europe/Warsaw"),
        "count": Param("integer", "Liczba uruchomień", required=False, default=10, minimum=1, maximum=20),
    },
    sample_args={"expression": "0 9 * * 1-5"},
)
def cron(expression: str, zone_name: str, count: int) -> dict[str, Any]:
    runs = cron_runs(expression, zone_name, count)
    if not runs:
        raise ValueError("Wyrażenie jest poprawne, ale taki dzień nigdy nie nadejdzie.")
    listed = [{"time": run.isoformat(timespec="minutes"), "day": DAY_NAMES[run.weekday()]} for run in runs]
    return {"runs": listed, "summary": f"Najbliższe uruchomienie: {runs[0]:%d.%m.%Y %H:%M} ({DAY_NAMES[runs[0].weekday()]})."}


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
