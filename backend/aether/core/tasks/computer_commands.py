"""Deterministic Polish and English phrases for Computer Control (no AI needed)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from typing import Any
from urllib.parse import quote_plus

from aether.core.tasks.models import PlannedStep, TaskPlan

ACTIVE_WINDOW = "aktywne okno"
_APP_WINDOWS = {
    "notepad": "Notatnik", "calc": "Kalkulator", "explorer": "Eksplorator plików", "code": "Visual Studio Code",
    "wt": "Windows Terminal",
}  # fmt: skip
# Typing is only ever passed on to programs that treat it as text.
_TYPING_TOOLS = frozenset({"computer.type_text", "computer.hotkey"})

_TYPE = re.compile(
    r"^wpisz(?:\s+tekst)?(?:\s+w(?:e)?\s+(?:oknie\s+|programie\s+)?(?P<window>[^:\"„”]{2,60}?))?\s*"
    r"(?::\s*(?P<text>.+)|[\"„](?P<quoted>.+)[\"”])$",
    re.IGNORECASE | re.DOTALL,
)
_URL = re.compile(r"^(?:otw[oó]rz|w[lł][aą]cz|open|go to|visit)\s+(?P<url>https?://\S+|(?:[a-z0-9-]+\.)+[a-z]{2,10}(?:/\S*)?)$", re.IGNORECASE)
_WEB_PLACE = r"(?P<place>przegl[aą]darce|internecie|sieci|google|googlu|youtube|browser|internet|web)"
_WEB_SEARCH = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"^(?:wyszukaj|poszukaj|szukaj|znajd[zź])\s+(?:mi\s+)?(?:w|na)\s+{_WEB_PLACE}\s*:?\s+(?P<query>\S.*)$",
        rf"^(?:wyszukaj|poszukaj|szukaj|znajd[zź])\s+(?:mi\s+)?(?P<query>\S.*?)\s+(?:w|na)\s+{_WEB_PLACE}$",
        rf"^search\s+(?:the\s+|my\s+)?{_WEB_PLACE}\s+for\s+(?P<query>\S.*)$",
        rf"^(?:search\s+for|search|look\s+up|find)\s+(?P<query>\S.*?)\s+(?:in|on)\s+(?:the\s+|my\s+)?{_WEB_PLACE}$",
        r"^(?:wygoogluj|google)\s+(?P<query>\S.*)$",
    )
)
_SITE = re.compile(
    r"^(?:otworz|wlacz|odpal|uruchom|wejdz na|open|go to|visit)(?: mi)?(?: strone| the)? (?P<site>\w+?(?: \w+?)??)"
    r"(?: page| website)?(?: (?:w|in)(?: the| my)? (?:przegladarce|browser))?$"
)
# Only names that mean a page, not a program that may be installed (Spotify, Discord, Steam).
_SITES = {
    "youtube": "www.youtube.com", "google": "www.google.com", "gmail": "mail.google.com", "github": "github.com",
    "facebook": "www.facebook.com", "instagram": "www.instagram.com", "allegro": "allegro.pl", "onet": "www.onet.pl",
    "wikipedia": "www.wikipedia.org", "wikipedie": "www.wikipedia.org", "reddit": "www.reddit.com",
    "twitch": "www.twitch.tv", "netflix": "www.netflix.com", "linkedin": "www.linkedin.com",
    "stack overflow": "stackoverflow.com", "mapy google": "maps.google.com", "google maps": "maps.google.com",
    "dysk google": "drive.google.com", "google drive": "drive.google.com",
}  # fmt: skip
_FILE_SUFFIXES = frozenset({"txt", "md", "py", "js", "ts", "json", "csv", "pdf", "docx", "xlsx", "html", "exe", "log", "zip"})
_KEYS = re.compile(r"^(?:naci[sś]nij|wci[sś]nij)\s+(?:klawisze?\s+|skr[oó]t\s+)?(?P<keys>[\w+ ]{1,40})$", re.IGNORECASE)
_CLICK = re.compile(
    r"^kliknij\s+(?P<how>dwukrotnie\s+|dwa razy\s+|prawym(?: przyciskiem)?\s+)?(?:w\s+)?(?:punkt\w*\s+)?"
    r"\(?(?P<x>-?\d{1,5})\s*[,; x]\s*(?P<y>-?\d{1,5})\)?$",
    re.IGNORECASE,
)
_SNAP = re.compile(
    r"^(?:przyciagnij|przypnij|dosun|ustaw|daj)(?: okno)?(?P<window>(?: \w+){0,5}?) (?:do|po|na|w) "
    r"(?:strone |strony )?(?P<side>lewej|lewa|lewo|prawej|prawa|prawo)(?: stronie| strone| strony)?$"
)
_WINDOW = re.compile(
    r"^(?P<verb>zminimalizuj|minimalizuj|schowaj|zmaksymalizuj|maksymalizuj|powieksz|aktywuj|przelacz(?: sie)?(?: na| do)?)"
    r" okno(?P<window>(?: \w+){0,5})$"
)
_SWITCH = re.compile(r"^przelacz(?: sie)? (?:na|do) (?P<window>\w+(?: \w+){0,4})$")
# The main volume in English. "The", "my" and "my computer's" never name a program: see `pc_commands` for those.
_SOUND = (
    r"(?:(?:the|my) )?(?:(?:main|master|system|windows|computer|pc)(?: s)? )?(?:volume|sound|audio)"
    r"(?: (?:of|on|for) (?:(?:the|my) )?(?:system|computer|pc))?"
)
_VOLUME = re.compile(
    r"^(?:ustaw )?glosnosc(?: na)? (?P<pl>\d{1,3})(?: procent)?$|"
    rf"^(?:(?:set|change|put) )?{_SOUND}(?: to| at)? (?P<en>\d{{1,3}})(?: percent)?$|"
    # Without "to" these would mean a change by so much, which is left to the AI.
    rf"^(?:turn|bring|raise|increase|lower|reduce|decrease)(?: up| down)? {_SOUND}(?: up| down)? to (?P<to>\d{{1,3}})(?: percent)?$"
)
_MEDIA = {
    "play_pause": ("pauza", "zatrzymaj muzyke", "wstrzymaj muzyke", "wznow muzyke", "pusc muzyke", "wlacz muzyke",
                   "odtwarzaj muzyke", "zapauzuj muzyke"),
    "next": ("nastepny utwor", "nastepna piosenka", "nastepny kawalek", "wlacz nastepny utwor"),
    "previous": ("poprzedni utwor", "poprzednia piosenka", "poprzedni kawalek", "wlacz poprzedni utwor"),
    "volume_up": ("glosniej", "podglosnij", "zrob glosniej"),
    "volume_down": ("ciszej", "scisz", "przycisz", "zrob ciszej"),
}  # fmt: skip
_MEDIA_BY_PHRASE = {phrase: action for action, phrases in _MEDIA.items() for phrase in phrases}
_SPEAKERS = rf"(?:{_SOUND}|(?:(?:the|my) )?(?:system|computer|pc|speakers?))"
_ENGLISH_SOUND = tuple(
    (action, re.compile(f"^(?:{phrases})$"))
    for action, phrases in (
        ("volume_up", rf"(?:turn|bring) up {_SOUND}|(?:(?:turn|bring) )?{_SOUND} up|(?:raise|increase) {_SOUND}"),
        ("volume_down", rf"(?:turn|bring) down {_SOUND}|(?:(?:turn|bring) )?{_SOUND} down|(?:lower|reduce|decrease) {_SOUND}"),
        ("mute", rf"mute {_SPEAKERS}|turn off {_SOUND}|(?:turn )?{_SOUND} off"),
        ("unmute", rf"unmute {_SPEAKERS}|turn on {_SOUND}|(?:turn )?{_SOUND}(?: back)? on"),
    )
)


def fold(text: str) -> str:
    """Lowercase without Polish diacritics and punctuation."""
    decomposed = unicodedata.normalize("NFKD", text.strip().lower().replace("ł", "l"))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^\w\s]", " ", plain).split())


def tool_step(title: str, tool: str, args: dict[str, Any], *, mutates: bool = True) -> PlannedStep:
    return PlannedStep(
        title=title,
        description=f"{title} (narzędzie {tool}).",
        action_type="tool_invocation",
        tool_name=tool,
        tool_args=args,
        intent=title,
        success_condition="Narzędzie potwierdziło wykonanie.",
        depends_on=(),
        mutates_state=mutates,
        output_key=None,
        condition_type="tool_verified",
    )


def single_step_plan(title: str, tool: str, args: dict[str, Any], *, mutates: bool = True) -> TaskPlan:
    return TaskPlan(
        title=title, task_type="computer_control", supported=True, steps=(tool_step(title, tool, args, mutates=mutates),)
    )


def _plan_web(raw: str) -> TaskPlan | None:
    """A known page or a search in the user's own browser (R1), without AI."""
    if "://" in raw:
        return None
    text = raw.strip().rstrip(".!?")
    for pattern in _WEB_SEARCH:
        if match := pattern.match(text):
            query = match["query"].strip(" \"'„”“")
            if not query:
                return None
            video = "youtube" in (match.groupdict().get("place") or "").lower()
            base = "https://www.youtube.com/results?search_query=" if video else "https://www.google.com/search?q="
            return single_step_plan(f"Wyszukiwanie: {query[:80]}", "computer.open_url", {"url": base + quote_plus(query)})
    match = _SITE.match(fold(text))
    if match and (host := _SITES.get(match["site"])):
        return single_step_plan(f"Otwarcie strony {host}", "computer.open_url", {"url": f"https://{host}"})
    return None


_VAGUE = re.compile(
    r"^(?:otworz|wlacz|uruchom|odpal|wejdz na|open|launch|start|run|go to)"
    r"(?: (?:mi|prosze|please|me|up))*(?: (?:to|tamto|cos|to cos|te rzecz|tamta rzecz|strone|program|aplikacje|"
    r"it|that|this|something|the page|a page|the app|an app|(?:that|this|the) (?:thing|one|page|app)))?(?: prosze| please)?$"
)
_WEB_WORDS = re.compile(
    r"\b(?:przegladar\w*|browser|internec\w*|internet|stron[aey]|web|website|webpage|page|google|googlu|youtube|url|www|"
    r"wejdz na|go to|look up|wyszukaj|search)\b"
)
UNCLEAR_TARGET = "Brak konkretnego celu. Podaj nazwę programu lub adres."


def names_no_target(raw: str) -> bool:
    """"Open that thing": there is nothing to open, so AETHER asks instead of guessing."""
    return bool(_VAGUE.match(fold(raw)))


def wants_browser(raw: str) -> bool:
    """The sentence speaks about a page or a search on the web."""
    return bool(_WEB_WORDS.search(fold(raw)))


def plan_computer_command(raw: str) -> TaskPlan | None:
    """Return a one-step plan for a recognized phrase; chains are composed by the main planner."""
    raw = raw.strip()
    if match := _TYPE.match(raw):
        window = (match["window"] or "").strip() or None
        args: dict[str, Any] = {"text": (match["text"] or match["quoted"]).strip()}
        if window:
            args["window"] = window
        return single_step_plan(f"Wpisanie tekstu{f' ({window})' if window else ''}", "computer.type_text", args)
    if match := _URL.match(raw):
        url = match["url"]
        if "://" not in url:
            if url.split("/")[0].rsplit(".", 1)[-1].lower() in _FILE_SUFFIXES:
                return None
            url = f"https://{url}"
        return single_step_plan(f"Otwarcie strony {url[:80]}", "computer.open_url", {"url": url})
    if (plan := _plan_web(raw)) is not None:
        return plan
    if match := _KEYS.match(raw):
        keys = match["keys"].strip().lower()
        return single_step_plan(f"Naciśnięcie {keys}", "computer.hotkey", {"keys": keys})
    if match := _CLICK.match(raw):
        how = fold(match["how"] or "")
        action = "right_click" if how.startswith("prawym") else "double_click" if how else "click"
        x, y = int(match["x"]), int(match["y"])
        return single_step_plan(f"Kliknięcie w punkcie ({x}, {y})", "computer.mouse", {"action": action, "x": x, "y": y})

    text = fold(raw)
    action = _MEDIA_BY_PHRASE.get(text) or next((name for name, phrases in _ENGLISH_SOUND if phrases.match(text)), None)
    if action in {"mute", "unmute"}:
        title = "Wyciszenie dźwięku" if action == "mute" else "Włączenie dźwięku"
        return single_step_plan(title, "windows.audio", {"action": action})
    if action:
        times = 5 if action.startswith("volume") else 1
        return single_step_plan(raw.capitalize(), "computer.media", {"action": action, "times": times})
    if (match := _VOLUME.match(text)) and (level := int(match["pl"] or match["en"] or match["to"])) <= 100:
        return single_step_plan(f"Głośność {level}%", "windows.audio", {"action": "set", "volume": level})
    if text in {"pokaz pulpit", "zminimalizuj wszystko"}:
        return single_step_plan("Pokazanie pulpitu", "computer.hotkey", {"keys": "win+d"})
    if text in {"przewin w dol", "przewin w gore", "przewin nizej", "przewin wyzej"}:
        up = text.endswith(("gore", "wyzej"))
        return single_step_plan(raw.capitalize(), "computer.mouse", {"action": "scroll", "amount": 5 if up else -5})
    if text in {"jakie okno jest aktywne", "aktywne okno", "pokaz aktywne okno"}:
        return single_step_plan("Aktywne okno", "windows.windows", {"action": "active"}, mutates=False)
    if match := _SNAP.match(text):
        window = match["window"].strip() or ACTIVE_WINDOW
        left = match["side"].startswith("lew")
        return single_step_plan(
            f"Ustawienie okna po {'lewej' if left else 'prawej'} ({window})",
            "windows.windows",
            {"action": "snap", "title": window, "snap_position": "left" if left else "right"},
        )
    match = _WINDOW.match(text)
    if match or (match := _SWITCH.match(text)):
        verb = match.groupdict().get("verb") or "aktywuj"
        window = match["window"].strip() or ACTIVE_WINDOW
        if verb.startswith(("zmaks", "maks", "pow")):
            args = {"action": "snap", "title": window, "snap_position": "maximize"}
            return single_step_plan(f"Maksymalizacja okna ({window})", "windows.windows", args)
        if verb.startswith(("zmin", "min", "schowaj")):
            return single_step_plan(f"Minimalizacja okna ({window})", "windows.windows", {"action": "minimize", "title": window})
        if window != ACTIVE_WINDOW:
            return single_step_plan(f"Przejście do okna ({window})", "windows.windows", {"action": "focus", "title": window})
    return None


def bind_launched_app(steps: list[PlannedStep]) -> list[PlannedStep]:
    """In "open Notepad → type → snap right" the later steps act on the app opened earlier."""
    app: str | None = None
    bound: list[PlannedStep] = []
    for step in steps:
        args = dict(step.tool_args)
        if step.tool_name == "windows.launch_app":
            app = _APP_WINDOWS.get(str(args.get("app_id")))
        elif app and step.tool_name in _TYPING_TOOLS:
            args["window"] = args.get("window") or app
        elif app and step.tool_name == "windows.windows" and args.get("title") == ACTIVE_WINDOW:
            args["title"] = app
        bound.append(replace(step, tool_args=args))
    return bound
