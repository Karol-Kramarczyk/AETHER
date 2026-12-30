"""Interface language: the user's own choice, then the installer's, then Windows'."""

from __future__ import annotations

import locale
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, get_args

from aether.database.sqlite_store import SQLiteStore

Language = Literal["pl", "en"]
LanguageChoice = Literal["auto", "pl", "en"]

SETTING_LANGUAGE = "ui.language"
_REGISTRY_KEY = r"Software\AETHER"
_REGISTRY_VALUE = "InstallLanguage"


def _known(value: object) -> Language | None:
    text = str(value or "").strip().lower()
    return "pl" if text == "pl" else "en" if text == "en" else None


def installer_language() -> Language | None:
    """What was picked in the installer: the registry value it writes, or the text file next to the data."""
    if os.name != "nt":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REGISTRY_KEY) as key:
            if found := _known(winreg.QueryValueEx(key, _REGISTRY_VALUE)[0]):
                return found
    except OSError:
        pass
    try:
        return _known((Path(os.environ["LOCALAPPDATA"]) / "AETHER" / "install_language.txt").read_text("utf-8")[:16])
    except (KeyError, OSError, UnicodeError):
        return None


def system_language() -> Language:
    """Polish when the Windows interface is Polish; English for every other language."""
    if os.name == "nt":
        import ctypes

        # The low ten bits are the primary language; 0x15 is Polish.
        return "pl" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x15 else "en"
    return "pl" if str(locale.getlocale()[0] or "").lower().startswith("pl") else "en"


def polish_computer() -> bool:
    """Windows was installed in Polish, uses Polish formats or has a Polish keyboard.

    The display language alone says little about speech: Windows installed in Polish and switched to English still
    belongs to somebody who most likely speaks Polish.
    """
    if os.name != "nt":
        return False
    import ctypes

    layouts = (ctypes.c_void_p * 16)()
    count = ctypes.windll.user32.GetKeyboardLayoutList(16, layouts)
    found = [layouts[at] or 0 for at in range(count)]
    found += [ctypes.windll.kernel32.GetSystemDefaultUILanguage(), ctypes.windll.kernel32.GetUserDefaultLCID()]
    return any(value & 0x3FF == 0x15 for value in found)


class LanguageService:
    def __init__(
        self,
        store: SQLiteStore,
        *,
        installer: Callable[[], Language | None] | None = None,
        system: Callable[[], Language] | None = None,
        polish: Callable[[], bool] | None = None,
    ) -> None:
        self._store = store
        self._installer = installer
        self._system = system
        self._polish = polish
        self._detected: tuple[Language, str] | None = None

    def choice(self) -> LanguageChoice:
        saved = self._store.get_setting(SETTING_LANGUAGE, "auto")
        return saved if saved in get_args(LanguageChoice) else "auto"  # type: ignore[return-value]

    def _detect(self) -> tuple[Language, str]:
        if self._detected is None:
            picked = (self._installer or installer_language)()
            self._detected = (picked, "installer") if picked else ((self._system or system_language)(), "system")
        return self._detected

    def current(self) -> Language:
        choice = self.choice()
        return self._detect()[0] if choice == "auto" else choice

    def speech(self) -> Literal["pl", "en", "auto"]:
        """Language to expect at the microphone when it follows the interface.

        An English interface that was only guessed from the display language of a Polish computer is no reason to
        write down Polish speech as English, so both languages are recognized then.
        """
        if self.choice() == "auto":
            language, source = self._detect()
            return "auto" if source == "system" and language == "en" and self.expects_polish() else language
        return self.current()

    def expects_polish(self) -> bool:
        return self.current() == "pl" or (self._polish or polish_computer)()

    def snapshot(self) -> dict[str, Any]:
        choice = self.choice()
        language, source = self._detect() if choice == "auto" else (choice, "user")
        return {"choice": choice, "language": language, "source": source}

    def choose(self, choice: LanguageChoice) -> dict[str, Any]:
        self._store.set_setting(SETTING_LANGUAGE, choice)
        return self.snapshot()
