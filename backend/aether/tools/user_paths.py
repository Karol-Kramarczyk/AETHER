"""Rules for files and folders the user points at: what AETHER refuses to read even when asked."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from aether.documents.extractor import SensitiveDocumentError, assert_not_secret
from aether.tools.path_security import is_secret_file

_SYSTEM_VARIABLES = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA")
# Keys, browser profiles, cloud credentials and system folders, wherever they are.
_PRIVATE_NAMES = frozenset(
    {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".config", ".git", "appdata", "$recycle.bin",
     "system volume information"}
)  # fmt: skip
_SYSTEM_FOLDERS = frozenset({"windows", "program files", "program files (x86)", "programdata"})


def looks_secret(path: Path) -> bool:
    """A name that suggests keys, tokens or passwords."""
    if is_secret_file(path):
        return True
    try:
        assert_not_secret(path.name)
    except SensitiveDocumentError:
        return True
    return False


def protected_reason(path: Path, protected: Iterable[Path] = ()) -> str | None:
    """Why this (resolved) location must not be opened, or None. ``protected`` adds AETHER's own data folder."""
    if any(path.is_relative_to(own) for own in protected):
        return "to dane AETHER-a"
    temporary = Path(tempfile.gettempdir()).resolve()
    in_temporary = path.is_relative_to(temporary)  # inside AppData, but with ordinary files
    parts = [part.lower() for part in (path.relative_to(temporary) if in_temporary else path).parts]
    if _PRIVATE_NAMES.intersection(parts) or (not in_temporary and _SYSTEM_FOLDERS.intersection(parts[1:2])):
        return "to folder systemowy lub prywatny"
    for name in () if in_temporary else _SYSTEM_VARIABLES:
        root = os.environ.get(name)
        if root and path.is_relative_to(Path(root)):
            return "to folder systemowy lub prywatny"
    return None


def resolve_local(raw: str) -> Path | None:
    """An absolute path on this computer with links resolved; None for network, device and relative paths."""
    raw = raw.strip().strip('"')
    if not raw or "\x00" in raw or raw.startswith(("\\\\", "//")) or not Path(raw).is_absolute():
        return None
    try:
        path = Path(raw).resolve()
    except (OSError, ValueError):
        return None
    return None if str(path).startswith("\\\\") else path


def folder_problem(raw: str, protected: Iterable[Path] = ()) -> str | None:
    """Why a folder cannot be used, in Polish, or None."""
    path = resolve_local(raw)
    if path is None:
        return "podaj pełną ścieżkę folderu na tym komputerze"
    if reason := protected_reason(path, protected):
        return reason
    if not path.is_dir():
        return "nie ma takiego folderu"
    if path == path.parent or path == Path.home().resolve():
        return "wybierz konkretny folder, a nie cały dysk lub profil"
    return None


def file_problem(raw: str, suffixes: frozenset[str], protected: Iterable[Path] = ()) -> str | None:
    """Why a file cannot be read, in Polish, or None."""
    path = resolve_local(raw)
    if path is None:
        return "podaj pełną ścieżkę pliku na tym komputerze"
    if reason := protected_reason(path, protected):
        return reason
    if looks_secret(path):
        return "nazwa wskazuje na hasła, klucze lub tokeny"
    if path.suffix.lower() not in suffixes:
        return f"obsługiwane rozszerzenia: {', '.join(sorted(suffixes))}"
    if not path.is_file():
        return "nie ma takiego pliku"
    return None
