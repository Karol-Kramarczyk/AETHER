"""Phrases without AI for watchers, the repository, tests, "Do not disturb" and focus sounds."""

from __future__ import annotations

import re
from typing import Any

from aether.core.tasks.computer_commands import fold, single_step_plan
from aether.core.tasks.models import TaskPlan

_AND_REPORT = (
    r"(?: (?:i|a potem) (?:zamelduj|powiadom|daj znac|powiedz)(?: mnie| mi)?.*| and (?:report|notify|tell|let).*)?$"
)
_WATCH = re.compile(rf"^(?:obserwuj|sledz|watch)(?: the)? proces\w*(?P<name>(?: [\w+-]+){{1,5}}?){_AND_REPORT}")
_GIT = re.compile(
    r"^(?:(?:podsumuj|podsumowanie) (?:git|repozytorium|repo)|git summary|summarize (?:git|repo|repository))"
    r"(?: (?:w|dla|in|for|of))? (?P<repo>[\w -]{1,60})$"
)
_CHECKS = re.compile(
    r"^(?:uruchom|odpal|run)(?: the| all| wszystkie)? (?P<what>testy|tests|pytest|vitest|typecheck|kontrole typow|cargo check|"
    r"sprawdzenia projektu|project checks)(?: projektu)?(?: (?:w|dla|in|for)(?: repozytorium)? (?P<repo>[\w -]{1,60}))?$"
)
_PROFILES = {
    "testy": "tests", "tests": "tests", "kontrole typow": "typecheck", "cargo check": "cargo_check",
    "sprawdzenia projektu": "all", "project checks": "all",
}  # fmt: skip
_PHRASES: dict[str, tuple[str, str, dict[str, Any]]] = {
    phrase: (title, tool, args)
    for title, tool, args, phrases in (
        ("Obserwowane procesy", "system.watch_process", {"action": "list"}, "jakie procesy obserwujesz|obserwowane procesy|list watched processes"),
        ("Koniec obserwacji procesów", "system.watch_process", {"action": "stop"}, "przestan obserwowac procesy|przestan obserwowac proces|stop watching processes"),
        ("Briefing", "system.briefing", {},
         "briefing|zrob briefing|zrob mi briefing|meldunek|meldunek dnia|zrob meldunek|zamelduj stan|give me a briefing|daily briefing"),
        ("Podsumowanie repozytorium", "dev.git_ops", {}, "podsumowanie git|podsumuj git|podsumuj repozytorium|git summary"),
        ("Wynik testów", "dev.run_checks", {"action": "status"}, "wynik testow|pokaz wynik testow|test results|show test results"),
        ("Przerwanie testów", "dev.run_checks", {"action": "stop"}, "przerwij testy|zatrzymaj testy|stop the tests|stop tests"),
        ("Włączenie „Nie przeszkadzać”", "aether.environment", {"action": "dnd_on"},
         "wlacz nie przeszkadzac|wlacz tryb nie przeszkadzac|turn on do not disturb"),
        ("Wyłączenie „Nie przeszkadzać”", "aether.environment", {"action": "dnd_off"},
         "wylacz nie przeszkadzac|wylacz tryb nie przeszkadzac|turn off do not disturb"),
        ("Dźwięki skupienia", "aether.environment", {"action": "ambience_start"}, "wlacz dzwieki skupienia|turn on focus sounds"),
        ("Wyłączenie dźwięków skupienia", "aether.environment", {"action": "ambience_stop"},
         "wylacz dzwieki skupienia|turn off focus sounds"),
        ("Wyciszenie programów w tle", "windows.audio_mixer", {"action": "mute_background"},
         "wycisz programy w tle|mute background apps"),
        ("Dźwięk programów w tle", "windows.audio_mixer", {"action": "unmute_background"},
         "przywroc dzwiek programow w tle|unmute background apps"),
    )
    for phrase in phrases.split("|")
}  # fmt: skip


def plan_operator_command(command: str) -> TaskPlan | None:
    text = fold(command)
    if known := _PHRASES.get(text):
        title, tool, args = known
        return single_step_plan(title, tool, dict(args), mutates=tool == "aether.environment")
    if match := _WATCH.match(text):
        # "node.exe" lost its dot together with the punctuation.
        name = re.sub(r" exe$", ".exe", match["name"].strip())
        return single_step_plan("Obserwacja procesu", "system.watch_process", {"action": "start", "process": name}, mutates=False)
    if (match := _GIT.match(text)):
        return single_step_plan("Podsumowanie repozytorium", "dev.git_ops", {"repository": match["repo"]}, mutates=False)
    if match := _CHECKS.match(text):
        args = {"action": "run_project_checks", "profile": _PROFILES.get(match["what"], match["what"])}
        if match["repo"]:
            args["repository"] = match["repo"].strip()
        return single_step_plan("Testy projektu", "dev.run_checks", args)
    return None
