"""Polish phrases for timers and reminders, typed or dictated."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from aether.core.tasks.computer_commands import single_step_plan
from aether.core.tasks.models import TaskPlan

_NUMBERS = {
    "jeden": 1, "jedna": 1, "jedno": 1, "dwa": 2, "dwie": 2, "trzy": 3, "cztery": 4, "piec": 5, "szesc": 6,
    "siedem": 7, "osiem": 8, "dziewiec": 9, "dziesiec": 10, "jedenascie": 11, "dwanascie": 12, "pietnascie": 15,
    "dwadziescia": 20, "trzydziesci": 30, "czterdziesci": 40, "piecdziesiat": 50, "pol": 0.5, "poltorej": 1.5,
    "poltora": 1.5,
}  # fmt: skip
_UNITS = {"s": 1, "sek": 1, "sekund": 1, "m": 60, "min": 60, "minut": 60, "h": 3600, "godz": 3600, "godzin": 3600,
          "dzien": 86400, "dni": 86400}  # fmt: skip
_NUMBER = rf"(?:\d+(?:[.,]\d+)?|(?:{'|'.join(_NUMBERS)})(?:\s+(?:{'|'.join(_NUMBERS)}))?)"
_UNIT = r"(?:sekund\w*|sek|minut\w*|min|godzin\w*|godz|dni|dzien|[smh])\b"
_PART = rf"(?:{_NUMBER}\s*{_UNIT}|kwadrans|godzin[ae]|minut[ae])"
_DURATION = rf"{_PART}(?:\s*(?:i\s+)?{_PART})*"
_LINK = r"(?:\s*,?\s*(?:zebym|zebys|zeby|ze|o tym zeby|o|aby|bym)\b|\s*[:,]|\s)\s*"
_WHEN = rf"(?:za\s+(?P<span>{_DURATION})|(?P<day>dzis|dzisiaj|jutro)?\s*o\s+(?:godzinie\s+)?(?P<hour>\d{{1,2}})(?:[:.](?P<minute>\d{{2}}))?)"
_START = r"^(?:prosze\s+)?przypomnij(?:\s+mi)?\s+"
_TIME_FIRST = re.compile(rf"{_START}{_WHEN}(?:{_LINK}(?P<text>\S.*))?$", re.DOTALL)
_TEXT_FIRST = re.compile(rf"{_START}(?:zebym|zeby|ze|o|aby)\s+(?P<text>\S.*?)\s+{_WHEN}$", re.DOTALL)
_TIMER = re.compile(rf"^(?:ustaw|wlacz|uruchom|odlicz|nastaw)(?:\s+mi)?(?:\s+(?:timer|minutnik|stoper))?(?:\s+na)?\s+(?P<span>{_DURATION})$")
_LIST = re.compile(r"^(?:pokaz|jakie mam|wyswietl)\s+(?:aktywne\s+)?(?:timery|przypomnienia|minutniki)$")
_CANCEL = re.compile(r"^(?:anuluj|usun|skasuj|wylacz)\s+(?:wszystkie\s+)?(?:timery?|przypomnieni[ae]|minutniki?)$")


def _aligned(text: str) -> str:
    """Lowercase without diacritics, keeping every character at its original index."""
    folded = []
    for char in text:
        base = unicodedata.normalize("NFKD", char.lower().replace("ł", "l"))[:1]
        folded.append(base or char)
    return "".join(folded)


def parse_duration(folded: str) -> int | None:
    """Seconds in e.g. "1 godzine i 30 minut", "pol godziny" or "dwadziescia piec minut"."""
    total = 0.0
    for part in re.finditer(_PART, folded):
        text = part.group()
        if text == "kwadrans":
            total += 900
            continue
        match = re.match(rf"(?:(?P<number>{_NUMBER})\s*)?(?P<unit>[a-z]+)$", text)
        if match is None:
            return None
        raw = match["number"]
        if raw is None:
            number = 1.0
        elif raw[0].isdigit():
            number = float(raw.replace(",", "."))
        else:
            number = sum(_NUMBERS[word] for word in raw.split())
        unit = match["unit"]
        size = next((_UNITS[key] for key in ("sekund", "minut", "godzin") if unit.startswith(key)), _UNITS.get(unit))
        if size is None:
            return None
        total += number * size
    return round(total) or None


def plan_reminder_command(raw: str) -> TaskPlan | None:
    raw = raw.strip().rstrip(".!")
    text = _aligned(raw)
    if _LIST.match(text):
        return single_step_plan("Aktywne przypomnienia", "reminders.manage", {"action": "list"}, mutates=False)
    if _CANCEL.match(text):
        return single_step_plan("Anulowanie przypomnień", "reminders.manage", {"action": "cancel"})
    if match := _TIMER.match(text):
        seconds = parse_duration(match["span"])
        if seconds is None:
            return None
        return single_step_plan("Ustawienie timera", "reminders.manage", {"action": "create", "in_seconds": seconds})
    match = _TIME_FIRST.match(text) or _TEXT_FIRST.match(text)
    if match is None:
        return None
    args: dict[str, Any] = {"action": "create"}
    if match["text"]:
        start, end = match.span("text")
        # "o herbacie" reads naturally after "Przypomnienie:", "herbacie" alone does not.
        about = "o " if re.search(r"\bo\s+$", text[:start]) else ""
        args["text"] = (about + raw[start:end].strip())[:300]
    else:
        args["text"] = "Przypomnienie"
    if match["span"]:
        seconds = parse_duration(match["span"])
        if seconds is None:
            return None
        args["in_seconds"] = seconds
    else:
        hour, minute = int(match["hour"]), int(match["minute"] or 0)
        if hour > 23 or minute > 59:
            return None
        args["at"] = f"{hour:02d}:{minute:02d}"
        if match["day"] == "jutro":
            args["tomorrow"] = True
    return single_step_plan("Ustawienie przypomnienia", "reminders.manage", args)
