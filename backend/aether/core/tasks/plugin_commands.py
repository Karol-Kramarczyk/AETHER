"""Polish phrases for the built-in plugins and the short report. A phrase works only while its plugin is on."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.core.tasks.computer_commands import single_step_plan
from aether.core.tasks.models import TaskPlan
from aether.core.tasks.reminder_commands import _DURATION, _aligned, parse_duration
from aether.plugins.host.notes import REFUSED_CONTENT

_BRIEF = re.compile(
    r"^(?:zrob |daj |przeczytaj |pokaz )?(?:mi )?(?:szybki raport|raport dnia|raport sesji|brief|podsumowanie dnia)$"
)
_WEATHER = re.compile(
    r"^(?:(?:jaka|jaki) (?:jest |bedzie )?|pokaz |sprawdz |podaj )?(?:dzisiejsza |aktualna )?"
    r"(?:pogoda|pogode|prognoza|prognoze)(?: pogody)?(?: (?:na )?(?:dzis|dzisiaj|jutro|teraz|weekend))?"
    r"(?: (?:w|we|dla|na) (?P<city>[^\d]{3,60}?))?(?: (?:dzis|dzisiaj|jutro|teraz))?$"
)
_RAIN = re.compile(r"^czy (?:dzis |jutro )?bedzie (?:padac|padalo|deszcz|snieg)(?: (?:dzis|jutro))?(?: (?:w|we) (?P<city>[^\d]{3,60}))?$")
_PORT = re.compile(r"^(?:sprawdz |co (?:zajmuje|dziala na|blokuje|slucha na) |kto zajmuje |pokaz )?port(?:cie|u)? (?P<port>\d{1,5})$")
_PORTS = re.compile(r"^(?:pokaz |sprawdz |jakie |lista )?(?:sa )?(?:zajete |otwarte )?port(?:y|ow)(?: (?:sa )?zajete)?$")
_FREE_PORT = re.compile(r"^(?:zwolnij port|(?:ubij|zabij|zakoncz) (?:proces|program) na porcie) (?P<port>\d{1,5})$")
_REPOS = re.compile(
    r"^(?:(?:sprawdz|pokaz) (?:moje |stan )?(?:repozytoria|repozytoriow|repo)|stan (?:moich )?(?:repozytoriow|repo)|"
    r"co (?:slychac|nowego) w (?:repo|repozytoriach)|git pulse)$"
)
_JSON = re.compile(r"^(?:sformatuj|popraw|sprawdz) (?:ten |tego |moj )?json(?:a)?(?: ze schowka)?\s*:?\s*(?P<text>[\[{].*)?$", re.DOTALL)
_BASE64 = re.compile(r"^(?P<how>zakoduj|zdekoduj|odkoduj) (?:w |z |do )?base64\s*:?\s+(?P<text>\S.*)$", re.DOTALL)
_SCRAMBLE = re.compile(
    r"^(?:(?:daj|wylosuj|nowy|nowe|pokaz) )?(?:mi )?(?:scramble|mieszanie|wymieszaj)(?: (?:na |dla )?(?:kostke |kostki )?"
    r"(?P<event>2x2|3x3|pyraminx|megaminx|2 na 2|3 na 3))?$"
)
_UNIT_NAME = (
    r"(?:mm|cm|m|km|in|ft|yd|mi|cal|cale|cali|metr\w*|mil[ei]?|mg|g|dag|kg|t|oz|lb|funt\w*|kilogram\w*|m/s|km/h|mph|kn|"
    r"b|kb|mb|gb|tb|kib|mib|gib|tib|°?[cfk]|celsjusza|fahrenheita)"
)
_UNITS = re.compile(
    rf"^(?:ile to(?: jest)? |przelicz |zamien )?(?P<value>-?\d+(?:[.,]\d+)?)\s*(?:stopni )?(?P<a>{_UNIT_NAME})\s+"
    rf"(?:na|w|do|to ile) (?:stopnie |stopniach )?(?P<b>{_UNIT_NAME})$"
)
_COLOR = re.compile(r"^(?:zamien |przelicz |jaki to )?(?:kolor )?(?P<color>#(?:[0-9a-f]{6}|[0-9a-f]{3}))(?: na (?:rgb|hsl|hex))?$")
_CALCULATE = re.compile(r"^(?:policz|oblicz|ile to(?: jest)?)\s*:?\s*(?P<text>[\d(\-.][\d\s+\-*/^().,%z×÷·−]*)$")
_NOTE = re.compile(r"^zanotuj\s*[:,]?\s+(?P<text>\S.*)$", re.DOTALL)
_NOTES = re.compile(r"^(?:pokaz|wyswietl)(?: moje)? notatki$")
_FIND_NOTE = re.compile(r"^(?:znajdz|poszukaj|szukaj)(?: w)? notat\w+\s*(?:o |z |:)?\s*(?P<text>\S.*)$")
_FOCUS = re.compile(
    rf"^(?:zacznij|rozpocznij|wlacz|uruchom) (?:sesje |tryb )?(?:skupienie|skupienia|pomodoro)(?: na (?P<span>{_DURATION}))?$"
)
_FOCUS_STOP = re.compile(r"^(?:zakoncz|przerwij|wylacz|zatrzymaj) (?:sesje |tryb )?(?:skupienie|skupienia|pomodoro)$")
_FOCUS_STATS = re.compile(r"^(?:ile (?:sie )?(?:dzis|dzisiaj) (?:sie )?(?:skupial\w+|pracowal\w+)|statystyki skupienia|moja passa)$")
_PRINTER = re.compile(
    r"^(?:jak idzie (?:wydruk|druk|drukowanie)|(?:sprawdz |pokaz )?(?:stan|status) (?:drukarki(?: 3d)?|wydruku)|"
    r"ile (?:zostalo|jeszcze) (?:do konca )?(?:wydruku|druku)|sprawdz (?:drukarke|wydruk))$"
)
_RSS = re.compile(r"^(?:co nowego w rss|(?:pokaz|sprawdz|odswiez) (?:moje )?(?:rss|kanaly(?: rss)?)|(?:przeglad|wiadomosci) rss)$")
_RSS_SUMMARY = re.compile(r"^(?:stresc|podsumuj) (?:moje )?(?:rss|kanaly(?: rss)?|wiadomosci rss)$")
_SYSTEM = re.compile(r"^(?:co obciaza (?:komputer|system|procesor|pamiec)|(?:pokaz |sprawdz )?(?:obciazenie|stan) (?:komputera|systemu))$")
_METRONOME = re.compile(r"^(?:wlacz |uruchom |ustaw )?metronom(?: na)? (?P<bpm>\d{2,3})(?: bpm)?$")
_NETWORK = re.compile(r"^(?:jaki mam (?:adres )?ip|(?:sprawdz|pokaz) (?:siec|polaczenie|internet)|moj adres ip)$")
_PING = re.compile(r"^(?:zmierz |sprawdz )(?:ping|opoznienie|opoznienia)$")
_STUDY = re.compile(r"^(?:ucz mnie(?: z)? fiszek|(?:zacznij |rozpocznij )?(?:nauke|powtorke|nauka|powtorka) fiszek|przepytaj mnie)$")
_CARDS = re.compile(r"^(?:ile mam fiszek(?: do powtorki)?|(?:pokaz )?(?:moje )?(?:fiszki|talie))$")
_HABITS = re.compile(r"^(?:pokaz )?(?:moje )?nawyki$")
_HABIT_DONE = re.compile(r"^odhacz(?: nawyk)?\s*:?\s+(?P<name>\S.{0,59})$")
_HABIT_ADD = re.compile(r"^dodaj nawyk\s*:?\s+(?P<name>\S.{0,59})$")
_QR = re.compile(r"^(?:zrob|utworz|stworz|wygeneruj) (?:kod )?qr (?:z |dla |do )?(?P<text>\S.*)$", re.DOTALL)
_CHORD = re.compile(r"^(?:pokaz |zagraj )?akord (?P<root>[a-h](?:#|is)?)[ -]?(?P<kind>dur|mol|7|maj7|sus2|sus4|dim|aug)?$")
_CRON = re.compile(r"^(?:sprawdz |kiedy ruszy )?cron(?:a)?\s+(?P<text>@\w+|\S+(?: \S+){4})$")
_DAYS_UNTIL = re.compile(r"^ile dni (?:zostalo )?do (?P<date>\d{4}-\d\d-\d\d|\d{1,2}\.\d{1,2}\.\d{4})$")
_GCODE = re.compile(r"^(?:pokaz )?(?:moje )?pliki g-?code$")
_EVENTS = {"2 na 2": "2x2", "3 na 3": "3x3", "pyraminx": "Pyraminx", "megaminx": "Megaminx"}


class PluginCommands:
    def __init__(
        self, enabled: Callable[[str], bool], read_clipboard: Callable[[], str], port_holder: Callable[[int], int | None]
    ) -> None:
        self._enabled = enabled
        self._read_clipboard = read_clipboard
        self._port_holder = port_holder

    def plan(self, command: str) -> TaskPlan | None:
        raw = command.strip().rstrip("?!").rstrip()
        text = _aligned(raw)
        plain = text.rstrip(".")
        if _BRIEF.match(plain):
            return single_step_plan("Szybki raport", "system.brief", {}, mutates=False)

        def original(match: re.Match[str], group: str) -> str:
            """The same fragment with the user's own letters."""
            start, end = match.span(group)
            return raw[start:end].strip()

        def step(plugin: str, tool: str, title: str, args: dict[str, Any] | None = None, *, mutates: bool = False) -> Any:
            if not self._enabled(plugin):
                return None
            return single_step_plan(title, f"plugin.{plugin}.{tool}", args or {}, mutates=mutates)

        if match := _WEATHER.match(plain) or _RAIN.match(plain):
            args = {"city": original(match, "city"), "inflected": True} if match["city"] else {}
            return step("weather-openmeteo", "forecast", "Pogoda", args)
        if match := _PORT.match(plain):
            return step("dev-ports", "list_ports", f"Port {match['port']}", {"port": int(match["port"])})
        if _PORTS.match(plain):
            return step("dev-ports", "list_ports", "Zajęte porty")
        if match := _FREE_PORT.match(plain):
            port = int(match["port"])
            pid = self._port_holder(port) if self._enabled("dev-ports") else None
            if pid is None:
                return step("dev-ports", "list_ports", f"Port {port}", {"port": port})
            return step("dev-ports", "kill_process", f"Zwolnienie portu {port}", {"port": port, "pid": pid}, mutates=True)
        if _REPOS.match(plain):
            return step("git-pulse", "pulse", "Repozytoria")
        if match := _JSON.match(text):
            if not self._enabled("text-dev-toolkit"):
                return None
            body = original(match, "text") if match["text"] else self._read_clipboard().strip()
            if body[:1] not in {"{", "["} or looks_like_secret(body):
                return None
            return step("text-dev-toolkit", "format_json", "Formatowanie JSON", {"text": body})
        if match := _BASE64.match(text):
            operation = "base64_encode" if match["how"] == "zakoduj" else "base64_decode"
            return step("text-dev-toolkit", "convert", "Base64", {"text": original(match, "text"), "operation": operation})
        if match := _SCRAMBLE.match(plain):
            event = match["event"] or "3x3"
            return step("speed-scramble", "scramble", "Scramble", {"event": _EVENTS.get(event, event)})
        if match := _UNITS.match(plain):
            value = float(match["value"].replace(",", "."))
            args = {"value": value, "from_unit": original(match, "a"), "to_unit": original(match, "b")}
            return step("unit-color-calc", "convert_unit", "Przeliczenie jednostek", args)
        if match := _COLOR.match(plain):
            return step("unit-color-calc", "convert_color", "Kolor", {"color": match["color"]})
        if (match := _CALCULATE.match(plain)) and re.search(r"[+\-*/^%×÷·−]", match["text"]):
            return step("unit-color-calc", "calculate", "Kalkulator", {"expression": match["text"].strip()})
        if match := _NOTE.match(text):
            content = original(match, "text")
            # A secret must not even reach the task history.
            content = REFUSED_CONTENT if looks_like_secret(content) else content
            return step("notes-quickpad", "save", "Notatka", {"content": content}, mutates=True)
        if _NOTES.match(plain):
            return step("notes-quickpad", "search", "Notatki")
        if match := _FIND_NOTE.match(plain):
            return step("notes-quickpad", "search", "Notatki", {"query": original(match, "text")})
        if match := _FOCUS.match(plain):
            seconds = parse_duration(match["span"]) if match["span"] else None
            args = {"minutes": max(1, min(240, round(seconds / 60)))} if seconds else {}
            return step("focus-tracker", "start", "Skupienie", args, mutates=True)
        if _FOCUS_STOP.match(plain):
            return step("focus-tracker", "stop", "Koniec skupienia", mutates=True)
        if _FOCUS_STATS.match(plain):
            return step("focus-tracker", "stats", "Statystyki skupienia")
        if _PRINTER.match(plain):
            return step("klipper-monitor", "status", "Drukarka 3D")
        if _RSS.match(plain):
            return step("rss-digest", "latest", "Kanały RSS")
        if _RSS_SUMMARY.match(plain):
            return step("rss-digest", "summarize", "Streszczenie RSS")
        if _SYSTEM.match(plain):
            return step("system-sentinel", "snapshot", "Stan systemu")
        if match := _METRONOME.match(plain):
            return step("metronome-studio", "beat_plan", "Metronom", {"bpm": int(match["bpm"])})
        if _NETWORK.match(plain):
            return step("net-pulse", "status", "Połączenie sieciowe")
        if _PING.match(plain):
            return step("net-pulse", "measure", "Opóźnienie sieci")
        if _STUDY.match(plain):
            return step("flashcard-deck", "study", "Fiszki")
        if _CARDS.match(plain):
            return step("flashcard-deck", "overview", "Fiszki")
        if _HABITS.match(plain):
            return step("habit-streak", "overview", "Nawyki")
        if match := _HABIT_DONE.match(plain):
            return step("habit-streak", "check", "Nawyk", {"name": original(match, "name")}, mutates=True)
        if match := _HABIT_ADD.match(plain):
            name = original(match, "name")
            return None if looks_like_secret(name) else step("habit-streak", "add", "Nowy nawyk", {"name": name}, mutates=True)
        if match := _QR.match(text):
            content = original(match, "text")
            return None if looks_like_secret(content) else step("qr-barcode-lab", "encode", "Kod QR", {"content": content})
        if match := _CHORD.match(plain):
            root = match["root"].replace("is", "#").upper()
            root = {"H": "B", "H#": "C", "B#": "C", "E#": "F"}.get(root, root)
            return step("music-chord-lab", "chord", "Akord", {"root": root, "quality": match["kind"] or "dur"})
        if match := _CRON.match(plain):
            return step("cron-date-lab", "cron", "Cron", {"expression": match["text"]})
        if match := _DAYS_UNTIL.match(plain):
            return step("cron-date-lab", "difference", "Różnica dat", {"end": match["date"]})
        if _GCODE.match(plain):
            return step("gcode-inspector", "files", "Pliki G-code")
        return None
