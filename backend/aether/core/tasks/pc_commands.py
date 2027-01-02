"""Polish and English phrases for the Windows tools, so that everyday commands need no AI."""

from __future__ import annotations

import re
from typing import Any

from aether.core.tasks.computer_commands import fold, single_step_plan
from aether.core.tasks.models import TaskPlan
from aether.tools.pc.catalog import STRONG_MATCH

_READ = frozenset(
    {"list", "list_layouts", "list_sessions", "list_devices", "mic_status", "media_now_playing", "top_processes", "gpu_status",
     "network_status", "storage_overview", "largest_items", "clean_temp_preview", "inspect_port", "service_status",
     "list_peripherals", "clipboard_history_session", "search_fast"}
)  # fmt: skip
# Whole phrases: (tool, title, arguments, phrases without Polish letters and punctuation).
_PHRASES: tuple[tuple[str, str, dict[str, Any], str], ...] = (
    ("windows.app_discovery", "Zainstalowane programy", {"action": "list"},
     "jakie mam programy|pokaz zainstalowane programy|lista programow|list installed apps|show installed apps"),
    ("windows.app_discovery", "Odświeżenie listy programów", {"action": "refresh"},
     "odswiez liste programow|refresh installed apps"),
    ("windows.window_manager", "Lista okien", {"action": "list"}, "jakie okna sa otwarte|list open windows|show open windows"),
    ("windows.workspaces", "Zapisane układy okien", {"action": "list_layouts"},
     "pokaz uklady okien|pokaz zapisane uklady|lista ukladow okien|list window layouts|show window layouts"),
    ("windows.workspaces", "Cofnięcie układu okien", {"action": "undo_layout"},
     "cofnij uklad okien|cofnij zmiane okien|undo window layout"),
    ("windows.workspaces", "Następny pulpit wirtualny", {"action": "virtual_desktop", "desktop": "next"},
     "nastepny pulpit|przelacz na nastepny pulpit|next desktop"),
    ("windows.workspaces", "Poprzedni pulpit wirtualny", {"action": "virtual_desktop", "desktop": "prev"},
     "poprzedni pulpit|przelacz na poprzedni pulpit|previous desktop"),
    ("windows.workspaces", "Nowy pulpit wirtualny", {"action": "virtual_desktop", "desktop": "new"},
     "nowy pulpit|utworz nowy pulpit|new desktop"),
    ("windows.audio_mixer", "Programy z dźwiękiem", {"action": "list_sessions"},
     "co uzywa dzwieku|co teraz uzywa dzwieku|pokaz mikser|show volume mixer"),
    ("windows.audio_routing", "Urządzenia dźwięku", {"action": "list_devices"},
     "urzadzenia audio|jakie mam urzadzenia audio|lista urzadzen audio|list audio devices|show audio devices"),
    ("windows.audio_routing", "Stan mikrofonu", {"action": "mic_status"},
     "stan mikrofonu|czy mikrofon jest wyciszony|microphone status"),
    ("windows.audio_routing", "Wyciszenie mikrofonu", {"action": "mic_mute"}, "wycisz mikrofon|mute microphone|mute the microphone"),
    ("windows.audio_routing", "Włączenie mikrofonu", {"action": "mic_unmute"},
     "odcisz mikrofon|wylacz wyciszenie mikrofonu|unmute microphone|unmute the microphone"),
    ("windows.media_capture", "Co teraz gra", {"action": "media_now_playing"},
     "co teraz gra|co gra|jaki to utwor|what is playing|what s playing"),
    ("windows.media_capture", "Tekst z aktywnego okna", {"action": "capture_window_text"},
     "odczytaj tekst z okna|odczytaj tekst z aktywnego okna|read text from the active window"),
    ("windows.media_capture", "Kopia tekstu z aktywnego okna", {"action": "capture_window_text", "copy_text": True},
     "skopiuj tekst z okna|skopiuj tekst z aktywnego okna|copy text from the active window"),
    ("windows.system_controls", "Wygaszenie ekranu", {"action": "display_off"},
     "wylacz ekran|wygas ekran|zgas ekran|wylacz monitor|turn off the screen|turn off the display"),
    ("windows.system_controls", "Blokada komputera", {"action": "lock_workstation"},
     "zablokuj komputer|zablokuj ekran|lock the computer|lock computer"),
    ("windows.system_controls", "Ciemny motyw Windows", {"action": "set_windows_theme", "theme": "dark"},
     "ciemny motyw windows|wlacz ciemny motyw windows|wlacz tryb ciemny windows|switch windows to dark mode"),
    ("windows.system_controls", "Jasny motyw Windows", {"action": "set_windows_theme", "theme": "light"},
     "jasny motyw windows|wlacz jasny motyw windows|wlacz tryb jasny windows|switch windows to light mode"),
    ("windows.system_controls", "Plan zasilania", {"action": "power_plan"},
     "plan zasilania|jaki mam plan zasilania|pokaz plan zasilania|power plan|show power plan"),
    ("windows.system_controls", "Plan zasilania: zrównoważony", {"action": "power_plan", "plan": "balanced"},
     "wlacz zrownowazony plan zasilania|set balanced power plan"),
    ("windows.system_controls", "Plan zasilania: wydajność", {"action": "power_plan", "plan": "high_performance"},
     "wlacz wysoka wydajnosc|wlacz plan wysokiej wydajnosci|set high performance power plan"),
    ("windows.system_controls", "Plan zasilania: oszczędzanie", {"action": "power_plan", "plan": "power_saver"},
     "wlacz oszczedzanie energii|set power saver plan"),
    ("windows.system_controls", "Anulowanie wyłączenia", {"action": "cancel_shutdown"},
     "anuluj wylaczenie|anuluj wylaczanie|anuluj wylaczenie komputera|anuluj restart|anuluj uspienie|cancel shutdown"),
    ("windows.clipboard", "Skopiowane teksty", {"action": "clipboard_history_session"},
     "co ostatnio kopiowalem|co ostatnio kopiowalam|co ostatnio skopiowano|clipboard history"),
    ("windows.storage_audit", "Miejsce na dyskach", {"action": "storage_overview"},
     "stan dyskow|miejsce na dyskach|ile mam miejsca na dyskach|disk space|show disk space"),
    ("windows.storage_audit", "Podgląd plików tymczasowych", {"action": "clean_temp_preview"},
     "pokaz pliki tymczasowe|ile zajmuja pliki tymczasowe|preview temporary files"),
    ("windows.storage_audit", "Usunięcie plików tymczasowych", {"action": "clean_temp_execute"},
     "wyczysc pliki tymczasowe|usun pliki tymczasowe|wyczysc temp|clean temporary files"),
    ("windows.storage_audit", "Opróżnienie Kosza", {"action": "clean_temp_execute", "place": "recycle_bin"},
     "oproznij kosz|empty the recycle bin|empty recycle bin"),
    ("windows.hardware_net", "Raport systemu", {"action": "top_processes"},
     "raport systemu|raport obciazenia|najciezsze procesy|system report|system load report|top processes"),
    ("windows.hardware_net", "Karta graficzna", {"action": "gpu_status"},
     "stan karty graficznej|temperatura karty graficznej|jaka jest temperatura karty graficznej|gpu status|gpu temperature"),
    ("windows.hardware_net", "Stan sieci", {"action": "network_status"},
     "czy dziala internet|diagnostyka sieci|network status|is the internet working"),
    ("windows.dev_ops", "Porty programistyczne", {"action": "inspect_port"},
     "porty programistyczne|jakie porty dev dzialaja|show dev ports|list dev ports"),
    ("windows.dev_ops", "Usługi Windows", {"action": "service_status"},
     "stan uslug|pokaz uslugi|service status|show services"),
    ("windows.peripherals", "Podłączone urządzenia", {"action": "list_peripherals"},
     "podlaczone urzadzenia|jakie urzadzenia sa podlaczone|lista urzadzen|connected devices|show connected devices"),
    ("files.batch_ops", "Cofnięcie porządków", {"action": "organize_undo", "path": "Pobrane"},
     "cofnij porzadki|cofnij uporzadkowanie|undo organize"),
)  # fmt: skip
_BY_PHRASE = {phrase: (tool, title, args) for tool, title, args, phrases in _PHRASES for phrase in phrases.split("|")}

_LAUNCH = re.compile(r"^(?:uruchom|odpal|otworz|wlacz|open|launch|start|run)(?: (?:program|aplikacje|mi|the|app))* (?P<name>\w[\w .+#-]{1,50})$")
_SETTINGS = {
    "ms-settings:sound": "dzwieku|dzwiek|sound", "ms-settings:bluetooth": "bluetooth",
    "ms-settings:display": "ekranu|monitora|wyswietlacza|display",
    "ms-settings:network": "sieci|internetu|network", "ms-settings:powersleep": "zasilania|power",
    "ms-settings:windowsupdate": "aktualizacji|windows update|update",
    "ms-settings:privacy-microphone": "mikrofonu|microphone", "ms-settings:appsfeatures": "aplikacji|programow|apps",
}  # fmt: skip
_SETTINGS_PAGE = {word: page for page, words in _SETTINGS.items() for word in words.split("|")}
_OPEN_SETTINGS = re.compile(r"^(?:otworz|pokaz) ustawienia (?P<pl>[a-z ]+?)(?: windows)?$|^open (?P<en>[a-z ]+?) settings$")
_POWER = re.compile(
    r"^(?P<what>uspij|wylacz|uruchom ponownie|zrestartuj|zresetuj|put|shut down|restart)(?: the| my)? (?:komputer|computer|pc)(?: to sleep)?"
    r"(?: (?:za|in) (?P<count>\d{1,4}) ?(?P<unit>s|sek\w*|second\w*|min\w*|h|godz\w*|hour\w*))?$"
)
_POWER_KIND = {"uspij": "sleep", "put": "sleep", "wylacz": "shutdown", "shut down": "shutdown"}
_POWER_TITLE = {"sleep": "Uśpienie komputera", "shutdown": "Wyłączenie komputera", "restart": "Ponowne uruchomienie komputera"}
_SAVE_LAYOUT = re.compile(r"^(?:zapisz (?:uklad(?: okien)?)|save (?:window )?layout) (?P<name>.{2,60})$")
_RESTORE_LAYOUT = re.compile(r"^restore (?:window )?layout (?P<name>.{2,60})$")
_OUTPUT = re.compile(
    r"^(?:przelacz|ustaw) (?:dzwiek|wyjscie (?:audio|dzwieku)) na (?P<pl>.{2,80})$|^switch (?:audio|sound|output) to (?P<en>.{2,80})$"
)
_APP_VOLUME = re.compile(
    r"^(?:ustaw )?glosnosc (?P<pl>[a-z][\w .-]{1,40}?) na (?P<pl_level>\d{1,3})(?: procent)?$|"
    r"^set (?:(?:the|my) )?(?P<en>[a-z][\w .-]{1,40}?)(?: s)? volume to (?P<en_level>\d{1,3})(?: percent)?$"
)
# Names of the main volume, which `computer_commands` understands, and an article left without a name.
_NOT_APPS = frozenset(
    {"glowna", "systemu", "komputera", "dzwieku", "windows", "main", "master", "system", "computer", "pc", "the", "my"}
)
_SNAP = (
    (re.compile(r"^(?:przenies|przerzuc|daj)(?: okno)?(?P<window>(?: \w+){0,5}?) na (?:drugi|nastepny|inny) monitor$"), "move_next_monitor"),
    (re.compile(r"^move(?: the)?(?: window)?(?P<window>(?: \w+){0,5}?) to the (?:next|other|second) monitor$"), "move_next_monitor"),
    (re.compile(r"^(?:przypnij|przyciagnij|ustaw|daj)(?: okno)?(?P<window>(?: \w+){0,5}?) (?:do|na|u) (?:gory|gore|gorze)$"), "top"),
    (re.compile(r"^(?:przypnij|przyciagnij|ustaw|daj)(?: okno)?(?P<window>(?: \w+){0,5}?) (?:do|na) (?:dolu|dol|dole)$"), "bottom"),
    (re.compile(r"^(?:wysrodkuj|center)(?: the)?(?: okno| window)?(?P<window>(?: \w+){0,5})$"), "center"),
)  # fmt: skip
_ORGANIZE = re.compile(
    r"^(?:uporzadkuj|posprzataj|organize|tidy)(?: my| the)?(?: folder| katalog)? "
    r"(?P<folder>pobrane|pobranych|pulpit|pulpicie|pulpitu|dokumenty|dokumentach|dokumentow|downloads|desktop|documents)$"
)
_LARGEST = re.compile(
    r"^(?:co zajmuje (?:najwiecej )?(?:miejsca )?w|najwieksze pliki w|largest (?:files|items) in)(?: folderze| katalogu)? "
    r"(?P<folder>pobranych|pobrane|dokumentach|dokumenty|dokumentow|pulpicie|pulpit|pulpitu|downloads|documents|desktop)$"
)
_LIST_FOLDER = re.compile(
    r"^(?:co jest w|pokaz pliki w|wylistuj pliki w|lista plikow w|list files in|show files in)(?: folderze| katalogu| my| the)? "
    r"(?P<folder>pobranych|pobrane|dokumentach|dokumenty|dokumentow|pulpicie|pulpit|pulpitu|downloads|documents|desktop)$"
)
_SERVICE = re.compile(
    r"^(?:sprawdz |podaj |pokaz |jaki jest )?(?:status|stan) uslugi (?P<pl>[a-z0-9._ -]{2,60})$|"
    r"^czy (?:dziala usluga (?P<pl_run1>[a-z0-9._ -]{2,60})|usluga (?P<pl_run2>[a-z0-9._ -]{2,60}) dziala)$|"
    r"^(?:check (?:status of )?|show )?service(?: status)? (?P<en1>[a-z0-9._ -]{2,60})$|"
    r"^(?:check |status of )(?P<en2>[a-z0-9._ -]{2,60}) service(?: status)?$|"
    r"^is (?P<en3>[a-z0-9._ -]{2,60}) service running$"
)
_PORT = re.compile(r"^(?:sprawdz |co (?:zajmuje|dziala na|blokuje) |check )?port(?:cie|u)? (?P<port>\d{1,5})$|^what uses port (?P<en>\d{1,5})$")
_FREE_PORT = re.compile(r"^(?:zwolnij|free) port (?P<port>\d{1,5})$")


def _step(title: str, tool: str, args: dict[str, Any]) -> TaskPlan:
    return single_step_plan(title, tool, args, mutates=args.get("action") not in _READ)


class PcCommands:
    """Planner extension; ``services`` (PcServices) is asked only about names of installed programs."""

    def __init__(self, services: Any | None) -> None:
        self._services = services

    def plan(self, command: str) -> TaskPlan | None:
        if self._services is None or "://" in command:
            return None
        text = fold(command)
        if known := _BY_PHRASE.get(text):
            tool, title, args = known
            return _step(title, tool, dict(args))
        if match := _OPEN_SETTINGS.match(text):
            page = _SETTINGS_PAGE.get(match["pl"] or match["en"])
            if page:
                return _step("Ustawienia Windows", "windows.peripherals", {"action": "open_windows_settings", "page": page})
        if match := _POWER.match(text):
            return self._power(match)
        if match := _SAVE_LAYOUT.match(text):
            # The name keeps the user's own letters.
            name = " ".join(command.split()[-len(match["name"].split()):]).strip(" .!?\"„”")
            return _step("Zapis układu okien", "windows.workspaces", {"action": "save_layout", "name": name})
        if match := _RESTORE_LAYOUT.match(text):
            return _step("Przywrócenie układu okien", "windows.workspaces", {"action": "restore_layout", "name": match["name"]})
        if match := _OUTPUT.match(text):
            args = {"action": "set_default_output", "device": match["pl"] or match["en"]}
            return _step("Zmiana wyjścia dźwięku", "windows.audio_routing", args)
        if match := _APP_VOLUME.match(text):
            app, level = match["pl"] or match["en"], int(match["pl_level"] or match["en_level"])
            if app not in _NOT_APPS and level <= 100:
                args = {"action": "set_app_volume", "app": app, "percent": level}
                return _step("Głośność programu", "windows.audio_mixer", args)
        for pattern, position in _SNAP:
            if match := pattern.match(text):
                args = {"action": "snap", "position": position}
                if window := match["window"].strip():
                    args["window"] = window
                return _step("Położenie okna", "windows.window_manager", args)
        if match := _ORGANIZE.match(text):
            return _step("Porządki w folderze", "files.batch_ops", {"action": "organize_execute", "path": match["folder"]})
        if match := _LARGEST.match(text):
            return _step("Największe elementy", "windows.storage_audit", {"action": "largest_items", "folder": match["folder"]})
        if match := _LIST_FOLDER.match(text):
            return _step("Pliki w folderze", "files.locate", {"action": "search_fast", "folder": match["folder"], "modified_days": 3650})
        if match := _SERVICE.match(text):
            service_name = next((g.strip() for g in match.groups() if g and g.strip()), "")
            if service_name:
                return _step(f"Status usługi: {service_name}", "windows.dev_ops", {"action": "service_status", "service": service_name})
        for pattern, action, title in ((_PORT, "inspect_port", "Port TCP"), (_FREE_PORT, "free_port", "Zwolnienie portu")):
            if match := pattern.match(text):
                port = int(next(filter(None, match.groups())))
                return _step(title, "windows.dev_ops", {"action": action, "port": port}) if 1 <= port <= 65_535 else None
        return self._launch(command)

    @staticmethod
    def _power(match: re.Match[str]) -> TaskPlan:
        kind = _POWER_KIND.get(match["what"], "restart")
        args: dict[str, Any] = {"action": "power_action", "power": kind}
        if match["count"]:
            unit = match["unit"]
            seconds = 60 if unit.startswith("min") else 3600 if unit.startswith(("h", "godz")) else 1
            args["delay_seconds"] = min(86_400, int(match["count"]) * seconds)
        return _step(_POWER_TITLE[kind], "windows.system_controls", args)

    def _launch(self, command: str) -> TaskPlan | None:
        """Only a clear match: everything else is left to the other planners and the AI router."""
        match = _LAUNCH.match(re.sub(r"\s+", " ", fold(command)))
        found = self._services.catalog.find(match["name"]) if match else None
        if found is None or found[1] < STRONG_MATCH:
            return None
        return _step(f"Uruchomienie programu: {found[0].name}", "windows.launch_app", {"app_id": found[0].name[:64].lower()})
