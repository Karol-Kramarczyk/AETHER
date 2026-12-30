"""Finds identical files in a chosen folder and moves picked copies to a quarantine folder after consent.

Nothing is deleted or overwritten. At least one file of every group always stays where it is, and the last move can be
undone, also after a restart.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import threading
import time
import uuid
from collections import OrderedDict, defaultdict
from collections.abc import Callable, Hashable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError
from aether.tools.user_paths import folder_problem, looks_secret, resolve_local

QUARANTINE = "Kwarantanna AETHER"
SKIPPED_FOLDERS = frozenset(
    {".venv", "venv", "node_modules", "__pycache__", ".git", "$recycle.bin", "system volume information", QUARANTINE.lower()}
)
MAX_FILES = 20000
MAX_GROUPS = 200
_SECONDS = 20.0
_EDGE = 64 * 1024
_UNDO = "plugins.duplicates.undo"
# Files kept only in the cloud: reading them would download them.
_ONLINE_ONLY = 0x1000 | 0x40000 | 0x400000


@dataclass(frozen=True, slots=True)
class Found:
    path: Path
    size: int
    mtime_ns: int

    def unchanged(self) -> bool:
        try:
            info = self.path.lstat()
        except OSError:
            return False
        return stat.S_ISREG(info.st_mode) and (info.st_size, info.st_mtime_ns) == (self.size, self.mtime_ns)


@dataclass(frozen=True, slots=True)
class Scan:
    folder: Path
    groups: tuple[tuple[Found, ...], ...]


class _OutOfTime(Exception):
    pass


def _edges(file: Found, _deadline: float) -> str:
    """Quick check: the beginning and the end only."""
    digest = hashlib.sha256()
    with file.path.open("rb") as handle:
        digest.update(handle.read(_EDGE))
        if file.size > _EDGE:
            handle.seek(max(_EDGE, file.size - _EDGE))
            digest.update(handle.read(_EDGE))
    return digest.hexdigest()


def _whole(file: Found, deadline: float) -> str:
    digest = hashlib.sha256()
    with file.path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            if time.monotonic() > deadline:
                raise _OutOfTime
            digest.update(block)
    return digest.hexdigest()


def _split(groups: list[list[Found]], key: Callable[[Found, float], Hashable], deadline: float) -> tuple[list[list[Found]], bool]:
    """Divide every group by ``key`` and keep the parts with at least two files; the flag says whether time sufficed."""
    result: list[list[Found]] = []
    for group in groups:
        parts: dict[Hashable, list[Found]] = defaultdict(list)
        for file in group:
            if time.monotonic() > deadline:
                return result, False
            try:
                parts[key(file, deadline)].append(file)
            except _OutOfTime:
                return result, False
            except OSError:
                continue
        result += [part for part in parts.values() if len(part) > 1]
    return result, True


class DuplicateFinder:
    def __init__(self, store: SQLiteStore, protected: tuple[Path, ...], on_tidied: Callable[[], None] = lambda: None) -> None:
        self._store = store
        self._protected = protected
        self._on_tidied = on_tidied
        self._lock = threading.Lock()
        self._scans: OrderedDict[str, Scan] = OrderedDict()

    def problem(self, raw: str) -> str | None:
        if reason := folder_problem(raw, self._protected):
            return reason
        path = resolve_local(raw)
        assert path is not None
        if SKIPPED_FOLDERS.intersection(part.lower() for part in path.parts):
            return "to folder programu, środowiska albo kwarantanny"
        return None

    # -- search ------------------------------------------------------------------------------

    @staticmethod
    def _walk(root: Path, deadline: float) -> Iterator[Path | None]:
        """Ordinary files; ``None`` stands for something left out on purpose."""
        for folder, folders, names in os.walk(root, followlinks=False):
            if time.monotonic() > deadline:
                raise _OutOfTime
            here = Path(folder)
            kept = [
                name for name in folders
                if name.lower() not in SKIPPED_FOLDERS and not name.startswith(".") and not (here / name).is_junction()
            ]  # fmt: skip
            yield from (None for _ in range(len(folders) - len(kept)))
            folders[:] = sorted(kept)
            yield from (here / name for name in sorted(names))

    def scan(self, configured: list[str], folder: str) -> dict[str, Any]:
        """Three steps: the same size, the same beginning and end, the same SHA-256 of the whole file."""
        if not folder:
            text = f"Foldery w ustawieniach: {len(configured)}." if configured else "Najpierw dodaj folder w ustawieniach wtyczki."
            return {"folders": configured, "scan": None, "undo": self._last(), "summary": text}
        if folder not in configured:
            raise ToolExecutionError("Najpierw dodaj ten folder w ustawieniach wtyczki.")
        if problem := self.problem(folder):
            raise ToolExecutionError(f"Nie można przeszukać: {problem}.")
        root = resolve_local(folder)
        assert root is not None
        deadline = time.monotonic() + _SECONDS
        by_size: dict[int, list[Found]] = defaultdict(list)
        seen: set[tuple[int, int]] = set()
        count, skipped, complete = 0, 0, True
        try:
            for path in self._walk(root, deadline):
                if path is None:
                    skipped += 1
                    continue
                try:
                    info = path.lstat()
                except OSError:
                    skipped += 1
                    continue
                attributes = getattr(info, "st_file_attributes", 0)
                hidden = attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM | _ONLINE_ONLY)
                identity = (info.st_dev, info.st_ino)
                # A second name of the same file (hard link) takes no extra space.
                if not stat.S_ISREG(info.st_mode) or hidden or looks_secret(path) or (info.st_ino and identity in seen):
                    skipped += 1
                    continue
                if count >= MAX_FILES:
                    complete = False
                    break
                seen.add(identity)
                count += 1
                if info.st_size:
                    by_size[info.st_size].append(Found(path, info.st_size, info.st_mtime_ns))
        except _OutOfTime:
            complete = False
        # The largest first: they give back the most space if the time runs out.
        groups = [by_size[size] for size in sorted(by_size, reverse=True) if len(by_size[size]) > 1]
        groups, edges_done = _split(groups, _edges, deadline)
        groups, whole_done = _split(groups, _whole, deadline)
        complete = complete and edges_done and whole_done
        groups.sort(key=lambda group: -group[0].size * (len(group) - 1))
        found = len(groups)
        # The oldest file of a group is proposed as the one to keep.
        kept = tuple(tuple(sorted(group, key=lambda file: (file.mtime_ns, str(file.path)))) for group in groups[:MAX_GROUPS])
        ref = None
        if kept:
            ref = uuid.uuid4().hex
            with self._lock:
                self._scans[ref] = Scan(root, kept)
                while len(self._scans) > 5:
                    self._scans.popitem(last=False)
        reclaimable = sum(group[0].size * (len(group) - 1) for group in kept)
        number, view = 0, []
        for group in kept:
            files = []
            for file in group:
                number += 1
                files.append({
                    "id": number, "name": file.path.name, "folder": str(file.path.parent.relative_to(root)),
                    "modified": datetime.fromtimestamp(file.mtime_ns / 1e9).isoformat(timespec="minutes"),
                })  # fmt: skip
            view.append({"size": group[0].size, "files": files})
        return {
            "folders": configured, "scan": ref, "folder": str(root), "groups": view, "found": found, "files": count,
            "skipped": skipped, "complete": complete, "reclaimable": reclaimable, "undo": self._last(),
            "summary": f"Sprawdzono plików: {count}. Grup identycznych: {found}, do odzyskania {show_size(reclaimable)}.",
        }  # fmt: skip

    # -- quarantine --------------------------------------------------------------------------

    def _chosen(self, ref: str, picked: str) -> tuple[Scan, list[tuple[Found, Found]]]:
        """Pairs (copy to move, file that stays); refuses to take every file of a group."""
        with self._lock:
            scan = self._scans.get(ref)
        if scan is None:
            raise ToolExecutionError("Wynik wyszukiwania wygasł. Przeszukaj folder ponownie.")
        try:
            wanted = {int(item) for item in picked.split(",") if item.strip()}
        except ValueError as exc:
            raise ToolExecutionError("Nieprawidłowy wybór plików.") from exc
        pairs, number, known = [], 0, 0
        for group in scan.groups:
            ids = range(number + 1, number + len(group) + 1)
            number += len(group)
            known += len(wanted.intersection(ids))
            staying = [file for index, file in zip(ids, group, strict=True) if index not in wanted]
            if not staying:
                raise ToolExecutionError(f"Z każdej grupy musi zostać co najmniej jeden plik: {group[0].path.name}.")
            pairs += [(file, staying[0]) for index, file in zip(ids, group, strict=True) if index in wanted]
        if not pairs or known != len(wanted):
            raise ToolExecutionError("Zaznacz kopie z ostatniego wyniku wyszukiwania.")
        return scan, pairs

    def describe(self, ref: str, picked: str) -> str:
        scan, pairs = self._chosen(ref, picked)
        names = ", ".join(str(copy.path.relative_to(scan.folder)) for copy, _stays in pairs[:8])
        more = f" i {len(pairs) - 8} innych" if len(pairs) > 8 else ""
        return (
            f"Przeniesienie {len(pairs)} kopii ({show_size(sum(copy.size for copy, _ in pairs))}) z folderu {scan.folder} "
            f"do podfolderu „{QUARANTINE}”: {names}{more}. Z każdej grupy zostaje oryginał, nic nie jest usuwane."
        )

    def quarantine(self, ref: str, picked: str) -> dict[str, Any]:
        scan, pairs = self._chosen(ref, picked)
        if problem := self.problem(str(scan.folder)):
            raise ToolExecutionError(f"Nie można przenieść: {problem}.")
        base = scan.folder / QUARANTINE
        batch = base / f"{datetime.now():%Y-%m-%d %H%M%S}"
        done: list[tuple[Path, Path]] = []
        failed: list[str] = []
        for copy, stays in pairs:
            target = batch / copy.path.relative_to(scan.folder)
            try:
                # Compared once more right before the move: the file that stays may have changed since the scan.
                deadline = time.monotonic() + _SECONDS
                if not copy.unchanged() or not stays.unchanged() or _whole(copy, deadline) != _whole(stays, deadline):
                    raise OSError("changed since the scan")
                if base.is_symlink() or base.is_junction():
                    raise OSError("quarantine is a link")
                target.parent.mkdir(parents=True, exist_ok=True)
                copy.path.rename(target)  # on Windows this fails instead of overwriting
                done.append((copy.path, target))
            except (OSError, _OutOfTime):
                failed.append(copy.path.name)
        with self._lock:
            self._scans.pop(ref, None)
        if done:
            self._remember(scan.folder, done)
            self._on_tidied()
        text = f"Przeniesiono do kwarantanny: {len(done)}." + (f" Pominięto zmienione lub zajęte: {len(failed)}." if failed else "")
        return {"moved": len(done), "failed": failed[:50], "path": str(batch) if done else None, "summary": text}

    # -- undo --------------------------------------------------------------------------------

    def _remember(self, folder: Path, moves: list[tuple[Path, Path]]) -> None:
        saved = {
            "ref": uuid.uuid4().hex, "folder": str(folder),
            "moves": [[str(source.relative_to(folder)), str(target.relative_to(folder))] for source, target in moves],
        }  # fmt: skip
        self._store.set_setting(_UNDO, json.dumps(saved, ensure_ascii=False))

    def _saved(self) -> dict[str, Any] | None:
        try:
            return json.loads(self._store.get_setting(_UNDO) or "null")
        except ValueError:
            return None

    def _last(self) -> dict[str, Any] | None:
        saved = self._saved()
        return {"ref": saved["ref"], "count": len(saved["moves"]), "folder": saved["folder"]} if saved else None

    def describe_undo(self, ref: str) -> str:
        saved = self._saved()
        if saved is None or saved["ref"] != ref:
            raise ToolExecutionError("Tego przeniesienia nie można już cofnąć.")
        return f"Przywrócenie {len(saved['moves'])} plików z kwarantanny na poprzednie miejsca w folderze {saved['folder']}."

    def undo(self, ref: str) -> dict[str, Any]:
        self.describe_undo(ref)
        saved = self._saved()
        assert saved is not None
        if problem := self.problem(saved["folder"]):
            raise ToolExecutionError(f"Nie można przywrócić: {problem}.")
        folder = Path(saved["folder"])
        left = []
        for source, target in saved["moves"]:
            try:
                if (folder / source).exists():
                    raise OSError("the place is taken")
                (folder / source).parent.mkdir(parents=True, exist_ok=True)
                (folder / target).rename(folder / source)
            except OSError:
                left.append([source, target])
        # What could not be restored stays available for another try.
        self._store.set_setting(_UNDO, json.dumps(saved | {"moves": left}, ensure_ascii=False) if left else "")
        count = len(saved["moves"]) - len(left)
        text = f"Przywrócono plików: {count}." + (f" Nie udało się: {len(left)}." if left else "")
        return {"moved": count, "failed": [source for source, _target in left][:50], "summary": text}


def show_size(size: int) -> str:
    value, unit = float(size), "B"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            break
        value /= 1024
    return f"{value:.0f} {unit}" if unit in {"B", "KB"} else f"{value:.1f} {unit}".replace(".", ",")
