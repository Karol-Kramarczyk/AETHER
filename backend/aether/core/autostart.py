"""Windows autostart: one correct entry for the packaged application and removal of broken old ones.

Only this module writes ``HKCU\\...\\Run``. A development build is never registered: it opens a
console and loads its page from a Vite server that does not run after signing in to Windows.
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PureWindowsPath
from typing import Any, Protocol

VALUE_NAME = "AETHER"
LEGACY_NAMES = ("JARVIS_AI", "JARVIS_ClapListener")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
BACKGROUND_ARGUMENT = "--background"

DEVELOPMENT_BUILD = (
    "To jest wersja deweloperska (tauri dev), która po starcie Windows nie zadziała. Zbuduj aplikację poleceniem "
    "„npx.cmd tauri build” w folderze apps/desktop, uruchom ją i włącz autostart tam."
)
NO_SHELL = "Autostart można włączyć tylko w aplikacji AETHER dla Windows, a nie w przeglądarce."


class AutostartError(RuntimeError):
    """The entry cannot be written; the message tells the user what to do."""


class RunRegistry(Protocol):
    """The part of the Windows registry this module needs."""

    def read(self, name: str) -> str | None: ...

    def write(self, name: str, command: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def disabled_in_task_manager(self, name: str) -> bool: ...


class WindowsRunRegistry:
    """Current user only; other programs' entries are never read or changed."""

    def read(self, name: str) -> str | None:
        return self._value(RUN_KEY, name, str)

    def disabled_in_task_manager(self, name: str) -> bool:
        flag = self._value(APPROVED_KEY, name, bytes)
        return bool(flag) and bool(flag[0] & 1)

    @staticmethod
    def _value(path: str, name: str, kind: type) -> Any:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                value = winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None
        return value if isinstance(value, kind) else None

    def write(self, name: str, command: str) -> None:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        self._delete(APPROVED_KEY, name)  # an old "disabled" mark would silently win

    def delete(self, name: str) -> None:
        self._delete(RUN_KEY, name)
        self._delete(APPROVED_KEY, name)

    @staticmethod
    def _delete(path: str, name: str) -> None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass


class MemoryRunRegistry:
    """Used by default, so that tests and scripts never touch the real registry."""

    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = dict(values or {})
        self.disabled: set[str] = set()

    def read(self, name: str) -> str | None:
        return self.values.get(name)

    def write(self, name: str, command: str) -> None:
        self.values[name] = command
        self.disabled.discard(name)

    def delete(self, name: str) -> None:
        self.values.pop(name, None)
        self.disabled.discard(name)

    def disabled_in_task_manager(self, name: str) -> bool:
        return name in self.disabled


def program_of(command: str) -> str:
    """Executable of a Run command, with or without quotes."""
    quoted = re.match(r'\s*"([^"]+)"', command)
    if quoted:
        return quoted.group(1)
    bare = re.match(r"\s*(.+?\.(?:exe|bat|cmd|vbs|pyw?))(?=\s|$)", command, re.IGNORECASE)
    return bare.group(1) if bare else command.strip()


def is_development_path(program: str) -> bool:
    parts = [part.lower() for part in PureWindowsPath(program.replace("/", "\\")).parts]
    return any(pair == ("target", "debug") for pair in zip(parts, parts[1:]))


class AutostartService:
    def __init__(
        self, registry: RunRegistry | None = None, *, executable: str | None = None, development: bool = False
    ) -> None:
        self._registry: RunRegistry = registry or MemoryRunRegistry()
        self._executable = executable or None
        self._development = development or bool(executable and is_development_path(executable))

    @classmethod
    def from_environment(cls) -> AutostartService:
        """The Windows application tells its backend where it is; without it there is nothing to register."""
        return cls(
            WindowsRunRegistry() if os.name == "nt" else None,
            executable=os.environ.get("AETHER_SHELL_EXE"),
            development=os.environ.get("AETHER_SHELL_DEV") == "1",
        )

    def _blocked(self) -> str | None:
        if self._executable is None:
            return NO_SHELL
        return DEVELOPMENT_BUILD if self._development else None

    def _problem(self, command: str) -> str | None:
        program = program_of(command)
        if is_development_path(program):
            return "Wskazuje wersję deweloperską (target\\debug), która po starcie Windows otwiera pustą konsolę."
        if not Path(program).is_file():
            return "Wskazuje plik, którego już nie ma."
        return None

    def status(self) -> dict[str, Any]:
        command = self._registry.read(VALUE_NAME)
        problem = self._problem(command) if command else None
        stale = [{"name": VALUE_NAME, "command": command, "problem": problem}] if problem else []
        for name in LEGACY_NAMES:
            old = self._registry.read(name)
            if old is not None:
                stale.append({"name": name, "command": old, "problem": "Pozostałość po poprzedniej wersji programu."})
        off_in_windows = bool(command) and self._registry.disabled_in_task_manager(VALUE_NAME)
        return {
            "enabled": bool(command) and problem is None and not off_in_windows,
            "command": command,
            "disabled_in_task_manager": off_in_windows,
            "stale": stale,
            "blocked_reason": self._blocked(),
        }

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        if not enabled:
            self._registry.delete(VALUE_NAME)
            return self.status()
        reason = self._blocked()
        if reason:
            raise AutostartError(reason)
        assert self._executable is not None
        if not Path(self._executable).is_file():
            raise AutostartError("Nie znaleziono pliku programu AETHER. Zainstaluj aplikację ponownie.")
        self._registry.write(VALUE_NAME, f'"{self._executable}" {BACKGROUND_ARGUMENT}')
        return self.status()

    def repair(self) -> list[str]:
        """Delete only the entries reported as stale; returns their names."""
        names = [str(entry["name"]) for entry in self.status()["stale"]]
        for name in names:
            self._registry.delete(name)
        return names
