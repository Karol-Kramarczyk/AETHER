"""Installed programs found in the Start menu and in App Paths, matched by the name people use."""

from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from aether.core.tasks.computer_commands import fold
from aether.tools.pc.system import PcSystem, RawApp

logger = logging.getLogger("aether.pc.catalog")

# Shells, script hosts and administration tools: they have their own guarded tools or none at all.
BLOCKED_PROGRAMS = frozenset(
    """cmd powershell powershell_ise pwsh wt windowsterminal bash sh git-bash git-cmd mintty wsl wslg ubuntu debian kali
    conhost openconsole putty plink ssh telnet python python3 pythonw py pyw node wscript cscript mshta rundll32 regsvr32
    msiexec reg regedit regedt32 mmc taskmgr msconfig gpedit secpol services taskschd schtasks sc net netsh diskpart
    diskmgmt bcdedit bootcfg vssadmin wbadmin format cipher takeown icacls runas psexec control compmgmt eventvwr perfmon
    resmon systempropertiesadvanced useraccountcontrolsettings optionalfeatures dism sfc cleanmgr dfrgui mstsc
    shutdown logoff msdt recoverydrive rstrui odbcad32 iscsicpl lsass csrss wininit smss svchost winlogon""".split()
)
# The only programs from the Windows folder that may be started; everything else there belongs to the system.
_SYSTEM_ACCESSORIES = frozenset(
    "notepad calc mspaint snippingtool charmap magnify narrator osk explorer write wmplayer wordpad".split()
)
_UNINSTALLER = re.compile(r"\b(?:uninstall|uninst|unins\d*|odinstaluj|remove|repair|deinstal\w*)\b|^unins", re.IGNORECASE)
# Two-word names people shorten in their own way; found programs only, nothing is started from here.
_NICKNAMES = {"vsc": "vs code", "vscode": "vs code", "ps": "photoshop", "teamsy": "teams", "kalkulatora": "kalkulator"}
STRONG_MATCH, WEAK_MATCH = 85, 72


@dataclass(frozen=True, slots=True)
class InstalledApp:
    name: str
    source: RawApp

    @property
    def target(self) -> str:
        return self.source.target


def block_reason(app: RawApp) -> str | None:
    """Why this program must not be started, or None."""
    target = Path(app.target)
    stem = target.stem.lower()
    if target.suffix.lower() != ".exe":
        return "to nie jest zwykły program"
    if app.target.startswith(("\\\\", "//")):
        return "program leży w sieci, a nie na tym komputerze"
    if app.as_admin:
        return "program wymaga uprawnień administratora"
    if stem in BLOCKED_PROGRAMS:
        return "to powłoka albo narzędzie administracyjne systemu"
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    if target.is_relative_to(system) and stem not in _SYSTEM_ACCESSORIES:
        return "to program systemowy Windows"
    return None


def _words(text: str) -> list[str]:
    return fold(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)).split()


def match_score(query: str, name: str) -> int:
    """0–100: exact names, all words, initials ("vs code"), Polish endings ("discorda") and small typos."""
    asked, have = _words(query), _words(name)
    if not asked or not have:
        return 0
    if asked == have or "".join(asked) == "".join(have):
        return 100
    left, position, literal = list(have), 0, True
    for word in asked:
        found = next(
            (at for at in range(position, len(left))
             if left[at].startswith(word) or (len(left[at]) >= 4 and word.startswith(left[at]) and len(word) - len(left[at]) <= 3)),
            None,
        )  # fmt: skip
        if found is not None and len(word) >= 3:
            position = found + 1
            continue
        initials = "".join(item[0] for item in left[position : position + len(word)])
        if 2 <= len(word) <= 4 and initials == word:
            position += len(word)
            literal = False
            continue
        break
    else:
        # The fewer words are left unsaid, the closer the name.
        return max(STRONG_MATCH, (98 if literal else 95) - 2 * (len(have) - len(asked)))
    ratio = max(
        SequenceMatcher(None, "".join(asked), "".join(have)).ratio(),
        SequenceMatcher(None, "".join(asked), have[0]).ratio() - 0.04,
    )
    return round(ratio * 84) if ratio >= 0.8 else 0


class AppCatalog:
    """Read once and kept in memory; ``refresh`` reads it again."""

    def __init__(self, system: PcSystem) -> None:
        self._system = system
        self._lock = threading.Lock()
        self._apps: list[InstalledApp] | None = None
        self._store_apps: list[str] | None = None

    def store_apps(self, *, refresh: bool = False) -> list[str]:
        """Programs from Microsoft Store that the Start menu shortcuts do not cover; empty when Windows gives no list."""
        known = {fold(app.name) for app in self.apps(refresh=refresh)}
        with self._lock:
            if self._store_apps is None or refresh:
                try:
                    self._store_apps = sorted({name.strip() for name in self._system.store_apps() if name.strip()}, key=str.lower)
                except Exception as exc:  # a broken package registration must not hide the ordinary programs
                    logger.info("Microsoft Store programs could not be read: %s", type(exc).__name__)
                    self._store_apps = []
            return [name for name in self._store_apps if fold(name) not in known]

    def apps(self, *, refresh: bool = False) -> list[InstalledApp]:
        with self._lock:
            if self._apps is None or refresh:
                found: dict[str, InstalledApp] = {}
                for raw in [*self._system.start_menu(), *self._system.app_paths()]:
                    known = {item.target.lower() for item in found.values() if not item.source.arguments}
                    if not raw.target or _UNINSTALLER.search(raw.name) or _UNINSTALLER.search(Path(raw.target).stem):
                        continue
                    if fold(raw.name) in found or (not raw.arguments and raw.target.lower() in known):
                        continue
                    found[fold(raw.name)] = InstalledApp(raw.name, raw)
                self._apps = sorted(found.values(), key=lambda item: item.name.lower())
            return list(self._apps)

    def find(self, query: str) -> tuple[InstalledApp, int] | None:
        """The best match, also among blocked programs, so that the refusal can name the reason."""
        query = _NICKNAMES.get(fold(query), query)
        best: tuple[int, int, InstalledApp] | None = None
        for app in self.apps():
            score = max(match_score(query, app.name), match_score(query, Path(app.target).stem) - 1)
            if score >= WEAK_MATCH and (best is None or (score, -len(app.name)) > best[:2]):
                best = (score, -len(app.name), app)
        return (best[2], best[0]) if best else None
