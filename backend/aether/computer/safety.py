"""Rules deciding which windows, shortcuts and texts Computer Control must never touch (R4)."""

from __future__ import annotations

import re

from aether.computer.backend import Window
from aether.tools.ui_automation import _fold_polish_ascii, classify_sensitive_window, redact_ui_text

_LOGIN_TITLE = re.compile(
    r"\b(zaloguj|logowanie|log\s?in|sign\s?in|haslo|hasla|password|passkey|passphrase|"
    r"2fa|mfa|kod weryfikacyjny|verification code|authenticator|uwierzytelni\w*)\b",
    re.IGNORECASE,
)
_ADMIN_PROCESSES = frozenset(
    {
        "regedit.exe", "mmc.exe", "taskmgr.exe", "msconfig.exe", "gpedit.exe", "control.exe", "systemsettings.exe",
        "systemsettingsadminflows.exe", "useraccountcontrolsettings.exe", "msiexec.exe",
    }
)  # fmt: skip
# Text sent here is executed as a command.
_COMMAND_PROCESSES = frozenset(
    {
        "cmd.exe", "powershell.exe", "pwsh.exe", "powershell_ise.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
        "openconsole.exe", "wsl.exe", "bash.exe", "mintty.exe", "ubuntu.exe", "alacritty.exe", "wezterm-gui.exe",
        "putty.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "powertoys.powerlauncher.exe",
        "python.exe", "py.exe", "node.exe",
    }
)  # fmt: skip
_RUN_DIALOG_TITLES = frozenset({"uruchamianie", "run"})

_DESTRUCTIVE_TEXT = re.compile(
    r"(\brm\s+-\w*[rf]|\bdel\s+/|\berase\s+/|\brd\s+/s|\brmdir\s+/s|\bformat\s+[a-z]:|remove-item|clear-disk|"
    r"\bdiskpart\b|\bbcdedit\b|\bvssadmin\b|\bcipher\s+/w|\bmkfs|\bdd\s+if=|\breg(\.exe)?\s+(add|delete|import)|"
    r"\bregedit\b|set-itemproperty\s+.*hk(lm|cu)|\bshutdown\b\s*[/-]|\btakeown\b|\bicacls\b|\bnet\s+(user|localgroup)|"
    r"\brunas\b|-verb\s+runas|\bsudo\s|set-executionpolicy|\bschtasks\b|\bsc\s+(delete|config|stop)|"
    r"(powershell|pwsh)\S*\s+.*-e(nc\w*)?\s|\b(iex|invoke-expression)\b|\b(curl|wget|iwr)\b.*\|\s*(ba|z)?sh|"
    r"git\s+(reset\s+--hard|clean\s+-\w*f|push\s+.*(--force|-f\b))|\bdrop\s+(table|database)\b)",
    re.IGNORECASE,
)

KEY_CODES: dict[str, int] = {
    "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08,
    "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "+": 0xBB, "-": 0xBD, ",": 0xBC, ".": 0xBE,
    **{chr(code): code for code in range(ord("0"), ord("9") + 1)},
    **{chr(code).lower(): code for code in range(ord("A"), ord("Z") + 1)},
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
}  # fmt: skip
MODIFIERS = ("ctrl", "alt", "shift", "win")
_KEY_ALIASES = {
    "control": "ctrl", "escape": "esc", "return": "enter", "spacja": "space", "windows": "win", "super": "win",
    "lewo": "left", "prawo": "right", "gora": "up", "dol": "down", "delete": "delete", "del": "delete",
    "plus": "+", "minus": "-", "pgup": "pageup", "pgdn": "pagedown", "tabulator": "tab",
}  # fmt: skip
# Shortcuts that act on the whole desktop, not on one window.
GLOBAL_SHORTCUTS = frozenset(
    {"alt+tab", "win+d", "win+m", "win+tab", "win+e", "win+left", "win+right", "win+up", "win+down"}
)
_FORBIDDEN_SHORTCUTS = {
    "alt+f4": "zamyka program", "ctrl+w": "zamyka kartę lub dokument", "ctrl+f4": "zamyka dokument",
    "ctrl+q": "zamyka program", "ctrl+shift+w": "zamyka okno", "ctrl+shift+esc": "otwiera Menedżera zadań",
    "ctrl+shift+enter": "uruchamia program jako administrator", "alt+space": "otwiera menu systemowe okna",
    "ctrl+esc": "otwiera menu Start", "ctrl+shift+n": "otwiera okno prywatne",
}  # fmt: skip


def window_problem(window: Window | None) -> str | None:
    """Why this window must not receive any input, or None when it may."""
    if window is None:
        return "Nie udało się ustalić, które okno jest aktywne."
    title, process = _fold_polish_ascii(window.title).strip(), window.process_name.lower()
    match = classify_sensitive_window(window_title=window.title, process_name=window.process_name)
    if match.blocked:
        return "To okno jest wrażliwe (hasła, bank, tryb prywatny lub zabezpieczenia Windows)."
    if _LOGIN_TITLE.search(title):
        return "To okno logowania lub haseł."
    if process in _ADMIN_PROCESSES:
        return "To narzędzie administracyjne systemu Windows."
    if process in _COMMAND_PROCESSES or (window.class_name == "#32770" and title.lower() in _RUN_DIALOG_TITLES):
        return "To miejsce wykonuje wpisany tekst jako polecenie."
    if window.elevated or not process:
        return "To okno działa z uprawnieniami administratora albo nie da się tego sprawdzić."
    return None


def is_own(window: Window) -> bool:
    return window.process_name.lower().startswith("aether")


def text_problem(text: str) -> str | None:
    """Why this text must not be typed, or None when it may."""
    if redact_ui_text(text)[1]:
        return "Tekst wygląda na hasło, klucz lub token — wpisz go samodzielnie."
    if _DESTRUCTIVE_TEXT.search(text):
        return "Tekst zawiera niszczące lub administracyjne polecenie."
    if any(ord(char) < 32 and char not in "\n\r\t" for char in text):
        return "Tekst zawiera znaki sterujące."
    return None


def parse_shortcut(raw: str) -> list[str]:
    """Return canonical keys with modifiers first; raise ValueError with a user-facing reason."""
    cleaned = _fold_polish_ascii(raw).strip().lower()
    parts = [_KEY_ALIASES.get(part, part) for part in re.split(r"\s*\+\s*|\s+", cleaned) if part]
    modifiers = [name for name in MODIFIERS if name in parts]
    keys = [part for part in parts if part not in MODIFIERS]
    if len(keys) != 1:
        raise ValueError("Podaj jeden klawisz, opcjonalnie z Ctrl, Alt, Shift lub Win, np. ctrl+s.")
    shortcut = "+".join([*modifiers, keys[0]])
    if keys[0] == "delete":
        raise ValueError("Klawisz Delete jest zablokowany, bo usuwa dane.")
    if reason := _FORBIDDEN_SHORTCUTS.get(shortcut):
        raise ValueError(f"Skrót {shortcut} jest zablokowany: {reason}.")
    if "win" in modifiers and shortcut not in GLOBAL_SHORTCUTS:
        raise ValueError(f"Skrót {shortcut} jest zablokowany (uruchamia funkcje systemu).")
    if "ctrl" in modifiers and "alt" in modifiers:
        raise ValueError("Skróty Ctrl+Alt są zarezerwowane dla systemu i AETHER-a.")
    if keys[0] not in KEY_CODES:
        raise ValueError(f"Nieobsługiwany klawisz: {keys[0]}.")
    return [*modifiers, keys[0]]
