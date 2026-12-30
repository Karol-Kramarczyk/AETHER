"""Polish and English phrases for timers, reminders and Pomodoro, typed or dictated."""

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
    "poltora": 1.5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
}  # fmt: skip
_UNITS = {"s": 1, "sek": 1, "sekund": 1, "m": 60, "min": 60, "minut": 60, "h": 3600, "godz": 3600, "godzin": 3600,
          "dzien": 86400, "dni": 86400, "second": 1, "minute": 60, "hour": 3600, "day": 86400}  # fmt: skip
_NUMBER = rf"(?:\d+(?:[.,]\d+)?|(?:{'|'.join(_NUMBERS)})(?:\s+(?:{'|'.join(_NUMBERS)}))?)"
_UNIT = r"(?:sekund\w*|seconds?|sek|minut\w*|min|godzin\w*|godz|hours?|dni|dzien|days?|[smh])(?![a-z])"
_PART = rf"(?:{_NUMBER}\s*{_UNIT}|kwadrans|godzin[ae]|minut[ae]|an? (?:hour|minute))"
_DURATION = rf"{_PART}(?:\s*(?:i\s+|and\s+)?{_PART})*"
_LINK = r"(?:\s*,?\s*(?:zebym|zebys|zeby|ze|o tym zeby|o|aby|bym)\b|\s*[:,]|\s)\s*"
_WHEN = rf"(?:za\s+(?P<span>{_DURATION})|(?P<day>dzis|dzisiaj|jutro)?\s*o\s+(?:godzinie\s+)?(?P<hour>\d{{1,2}})(?:[:.](?P<minute>\d{{2}}))?)"
_START = r"^(?:prosze\s+)?przypomnij(?:\s+mi)?\s+"
_TIME_FIRST = re.compile(rf"{_START}{_WHEN}(?:{_LINK}(?P<text>\S.*))?$", re.DOTALL)
_TEXT_FIRST = re.compile(rf"{_START}(?:zebym|zeby|ze|o|aby)\s+(?P<text>\S.*?)\s+{_WHEN}$", re.DOTALL)
_TIMER_NAME = r"(?:\s*[:,]?\s*(?:o nazwie\s+|called\s+|named\s+|for\s+|na\s+)?(?P<text>\S.{0,80}))?"
_TIMERS = (
    re.compile(
        rf"^(?:ustaw|wlacz|uruchom|nastaw)(?:\s+mi)?\s+(?:timer|minutnik|stoper)(?:\s+na)?\s+(?P<span>{_DURATION}){_TIMER_NAME}$",
        re.DOTALL,
    ),
    re.compile(rf"^(?:ustaw|wlacz|uruchom|odlicz|nastaw)(?:\s+mi)?(?:\s+na)?\s+(?P<span>{_DURATION})(?P<text>)$"),
    re.compile(rf"^(?:set|start)(?:\s+an?|\s+the)?\s+timer(?:\s+for)?\s+(?P<span>{_DURATION}){_TIMER_NAME}$", re.DOTALL),
)
_REMIND_EN = (
    re.compile(rf"^remind me (?:in\s+(?P<span>{_DURATION})|at\s+(?P<hour>\d{{1,2}})(?::(?P<minute>\d{{2}}))?)\s+(?:to|about|that)\s+(?P<text>\S.*)$", re.DOTALL),
    re.compile(rf"^remind me (?:to|about|that)\s+(?P<text>\S.*?)\s+(?:in\s+(?P<span>{_DURATION})|at\s+(?P<hour>\d{{1,2}})(?::(?P<minute>\d{{2}}))?)$", re.DOTALL),
)
_LIST = re.compile(
    r"^(?:(?:pokaz|jakie mam|wyswietl)\s+(?:aktywne\s+)?(?:timery|przypomnienia|minutniki)|ile (?:jeszcze )?(?:zostalo|pozostalo) czasu"
    r"|ile (?:zostalo|pozostalo)(?: czasu)? (?:do konca|na timerze|na minutniku)|(?:show|list) (?:my |active )?(?:timers|reminders)"
    r"|how much time is left|how long is left)\??$"
)
_CANCEL = re.compile(
    r"^(?:anuluj|usun|skasuj|wylacz|cancel|stop)\s+(?:wszystkie\s+|all\s+|the\s+)?"
    r"(?:timery?|przypomnieni[ae]|minutniki?|timers?|reminders?|pomodoro)$"
)
_CANCEL_ONE = re.compile(r"^(?:anuluj|cancel)\s+(?:the\s+)?(?:timer|minutnik|przypomnienie|reminder)\s+(?P<text>\S.{0,80})$")
_PAUSE = re.compile(r"^(?P<how>wstrzymaj|zapauzuj|pause|wznow|resume)\s+(?:the\s+)?(?:timer|minutnik|pomodoro)$")
_POMODORO = re.compile(
    r"^(?:(?:wlacz|uruchom|ustaw|zacznij|rozpocznij|start|begin)\s+)?(?:tryb\s+|a\s+)?pomodoro"
    r"(?:\s+(?P<work>\d{1,3})\s*(?:/|na|x)\s*(?P<rest>\d{1,2}))?(?P<dnd>\s+(?:bez powiadomien|z dnd|dnd|with dnd))?$"
)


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
        text = re.sub(r"^an? ", "", text)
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
        size = next((_UNITS[key] for key in ("sekund", "second", "minut", "godzin", "hour", "day") if unit.startswith(key)), _UNITS.get(unit))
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
    if match := _PAUSE.match(text):
        resume = match["how"] in {"wznow", "resume"}
        title = "Wznowienie timera" if resume else "Wstrzymanie timera"
        return single_step_plan(title, "reminders.manage", {"action": "resume" if resume else "pause"})
    if match := _POMODORO.match(text):
        args: dict[str, Any] = {"action": "pomodoro"}
        if match["work"]:
            args |= {"work_minutes": int(match["work"]), "break_minutes": int(match["rest"])}
            if not (1 <= args["work_minutes"] <= 180 and 1 <= args["break_minutes"] <= 60):
                return None
        if match["dnd"]:
            args["dnd"] = True
        return single_step_plan("Pomodoro", "reminders.manage", args)
    if match := next((found for pattern in _TIMERS if (found := pattern.match(text))), None):
        seconds = parse_duration(match["span"])
        if seconds is None:
            return None
        args = {"action": "set_timer", "in_seconds": seconds}
        if match["text"]:
            args["text"] = raw[slice(*match.span("text"))].strip()
        return single_step_plan("Ustawienie timera", "reminders.manage", args)
    if match := _CANCEL_ONE.match(text):
        args = {"action": "cancel", "text": raw[slice(*match.span("text"))].strip()}
        return single_step_plan("Anulowanie timera", "reminders.manage", args)
    match = _TIME_FIRST.match(text) or _TEXT_FIRST.match(text)
    match = match or next((found for pattern in _REMIND_EN if (found := pattern.match(text))), None)
    if match is None:
        return None
    args = {"action": "create"}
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
        if match.groupdict().get("day") == "jutro":
            args["tomorrow"] = True
    return single_step_plan("Ustawienie przypomnienia", "reminders.manage", args)
