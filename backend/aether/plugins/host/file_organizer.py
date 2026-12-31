"""Tidy one chosen folder: a preview first, then exactly that preview is carried out after consent.

Files are only renamed into subfolders of the same folder. Nothing is deleted or overwritten, and the last move can be
undone while AETHER is running.
"""

from __future__ import annotations

import hashlib
import os
import stat
import threading
import time
import uuid
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from aether.tools.models import ToolExecutionError
from aether.tools.user_paths import folder_problem, looks_secret, resolve_local

GroupBy = Literal["type", "date"]
MAX_FILES = 2000
_HASH_SECONDS = 10.0
_DUPLICATES = "Duplikaty"
_UNFINISHED = frozenset({".crdownload", ".part", ".partial", ".tmp", ".download", ".!ut"})
_GROUPS = {
    "Obrazy": "jpg jpeg png gif webp bmp svg heic tif tiff ico raw",
    "Dokumenty": "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp epub",
    "Wideo": "mp4 mkv avi mov webm wmv m4v",
    "Muzyka": "mp3 wav flac ogg m4a aac wma opus",
    "Archiwa": "zip rar 7z tar gz bz2 xz iso",
    "Programy": "exe msi msix appx bat cmd",
    "Druk 3D": "stl 3mf obj gcode step stp f3d",
    "Kod": "py js ts tsx jsx html css json xml yaml yml toml ini rs cpp c h cs java go sql sh ps1",
}


@dataclass(frozen=True, slots=True)
class Move:
    source: Path
    target: Path
    size: int
    mtime_ns: int


@dataclass(frozen=True, slots=True)
class Plan:
    folder: Path
    moves: tuple[Move, ...]


def _digest(path: Path, deadline: float) -> str | None:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as file:
            while block := file.read(1024 * 1024):
                if time.monotonic() > deadline:
                    return None
                digest.update(block)
    except OSError:
        return None
    return digest.hexdigest()


def _free_name(target: Path, taken: set[str]) -> Path:
    candidate, number = target, 2
    while str(candidate).lower() in taken or candidate.exists():
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
        number += 1
    taken.add(str(candidate).lower())
    return candidate


class FileOrganizer:
    def __init__(
        self, protected: tuple[Path, ...], *, groups: dict[str, str] = _GROUPS, leave: frozenset[str] = frozenset()
    ) -> None:
        self._protected = protected
        self._leave = _UNFINISHED | leave
        self._folder_of = {suffix: name for name, suffixes in groups.items() for suffix in suffixes.split()}
        self._lock = threading.Lock()
        self._plans: OrderedDict[str, Plan] = OrderedDict()
        self._undo: tuple[str, Plan] | None = None

    def problem(self, raw: str) -> str | None:
        return folder_problem(raw, self._protected)

    def _hold(self, plan: Plan) -> str:
        ref = uuid.uuid4().hex
        with self._lock:
            self._plans[ref] = plan
            while len(self._plans) > 5:
                self._plans.popitem(last=False)
        return ref

    def _scan(self, folder: Path) -> tuple[list[tuple[Path, os.stat_result]], int]:
        found, skipped = [], 0
        for path in sorted(folder.iterdir()):
            try:
                info = path.lstat()
            except OSError:
                skipped += 1
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            hidden = getattr(info, "st_file_attributes", 0) & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)
            if hidden or path.name.startswith((".", "~$")) or path.suffix.lower() in self._leave or looks_secret(path):
                skipped += 1
                continue
            found.append((path, info))
        if len(found) > MAX_FILES:
            raise ToolExecutionError(f"W folderze jest ponad {MAX_FILES} plików. Wybierz mniejszy.")
        return found, skipped

    @staticmethod
    def _duplicates(files: list[tuple[Path, os.stat_result]]) -> tuple[list[list[Path]], bool]:
        """Groups of identical files, oldest first; the flag says whether everything was compared in time."""
        by_size: dict[int, list[tuple[Path, int]]] = defaultdict(list)
        for path, info in files:
            if info.st_size:
                by_size[info.st_size].append((path, info.st_mtime_ns))
        deadline, complete = time.monotonic() + _HASH_SECONDS, True
        groups: list[list[Path]] = []
        for size in sorted(size for size, same in by_size.items() if len(same) > 1):
            same_content: dict[str, list[Path]] = defaultdict(list)
            for path, _mtime in sorted(by_size[size], key=lambda item: (item[1], item[0].name)):
                digest = _digest(path, deadline)
                if digest is None:
                    complete = False
                else:
                    same_content[digest].append(path)
            groups += [paths for paths in same_content.values() if len(paths) > 1]
        return groups, complete

    def preview(self, configured: list[str], folder: str, by: GroupBy, collect_duplicates: bool, *, compare: bool = True) -> dict[str, Any]:
        """Dry run: nothing on the disk changes."""
        if not folder:
            text = f"Foldery w ustawieniach: {len(configured)}." if configured else "Najpierw dodaj folder w ustawieniach wtyczki."
            return {"folders": configured, "plan": None, "undo": self._last_move(), "summary": text}
        if folder not in configured:
            raise ToolExecutionError("Najpierw dodaj ten folder w ustawieniach wtyczki.")
        if problem := self.problem(folder):
            raise ToolExecutionError(f"Nie można uporządkować: {problem}.")
        root = resolve_local(folder)
        assert root is not None
        files, skipped = self._scan(root)
        groups, complete = self._duplicates(files) if compare else ([], True)
        copies = {path for group in groups for path in group[1:]} if collect_duplicates else set()
        taken: set[str] = set()
        moves = []
        for path, info in files:
            if path in copies:
                name = _DUPLICATES
            elif by == "date":
                name = f"{datetime.fromtimestamp(info.st_mtime):%Y-%m}"
            else:
                name = self._folder_of.get(path.suffix.lower().lstrip("."), "Inne")
            moves.append(Move(path, _free_name(root / name / path.name, taken), info.st_size, info.st_mtime_ns))
        ref = self._hold(Plan(root, tuple(moves))) if moves else None
        targets = Counter(move.target.parent.name for move in moves)
        return {
            "folders": configured, "plan": ref, "folder": str(root), "skipped": skipped,
            "moves": [{"name": move.source.name, "to": f"{move.target.parent.name}/{move.target.name}", "size": move.size}
                      for move in moves],
            "groups": [{"name": name, "count": count} for name, count in targets.most_common()],
            "duplicates": [[path.name for path in group] for group in groups], "duplicates_complete": complete,
            "summary": f"Podgląd: {len(moves)} plików do {len(targets)} folderów, grup duplikatów: {len(groups)}. Nic nie przeniesiono.",
        }  # fmt: skip

    def _get(self, ref: str) -> Plan:
        with self._lock:
            plan = self._plans.get(ref)
        if plan is None:
            raise ToolExecutionError("Podgląd wygasł. Zrób go ponownie.")
        return plan

    def describe(self, ref: str) -> str:
        plan = self._get(ref)
        targets = ", ".join(sorted({move.target.parent.name for move in plan.moves})[:12])
        return (
            f"Przeniesienie {len(plan.moves)} plików w folderze {plan.folder} do podfolderów: {targets}. "
            "Nic nie zostanie usunięte ani nadpisane."
        )

    def _carry_out(self, plan: Plan) -> tuple[list[Move], list[str]]:
        if problem := self.problem(str(plan.folder)):
            raise ToolExecutionError(f"Nie można uporządkować: {problem}.")
        done, failed = [], []
        for move in plan.moves:
            try:
                info = move.source.lstat()
                if (info.st_size, info.st_mtime_ns) != (move.size, move.mtime_ns) or move.target.exists():
                    raise OSError("changed since the preview")
                move.target.parent.mkdir(exist_ok=True)
                if move.target.parent.is_symlink() or move.target.parent.is_junction():
                    raise OSError("target is a link")
                move.source.rename(move.target)  # on Windows this fails instead of overwriting
                done.append(move)
            except OSError:
                failed.append(move.source.name)
        return done, failed

    def move(self, ref: str) -> dict[str, Any]:
        plan = self._get(ref)
        with self._lock:
            self._plans.pop(ref, None)
        done, failed = self._carry_out(plan)
        undo = uuid.uuid4().hex if done else None
        if undo:
            back = tuple(Move(item.target, item.source, item.size, item.mtime_ns) for item in done)
            with self._lock:
                self._undo = (undo, Plan(plan.folder, back))
        text = f"Przeniesiono {len(done)} plików." + (f" Pominięto {len(failed)} zmienionych lub zajętych." if failed else "")
        return {"moved": len(done), "failed": failed[:50], "undo": undo, "summary": text}

    def _last_move(self) -> dict[str, Any] | None:
        """The move that can still be undone, for the panel opened again after the consent."""
        with self._lock:
            held = self._undo
        return {"ref": held[0], "count": len(held[1].moves), "folder": str(held[1].folder)} if held else None

    def describe_undo(self, ref: str) -> str:
        with self._lock:
            held = self._undo
        if held is None or held[0] != ref:
            raise ToolExecutionError("Tego przeniesienia nie można już cofnąć.")
        return f"Przeniesienie {len(held[1].moves)} plików z powrotem do folderu {held[1].folder}."

    def export_undo(self, ref: str) -> dict[str, Any] | None:
        """Return a serializable snapshot of the latest move for SQLite persistence."""
        with self._lock:
            held = self._undo
        if held is None or held[0] != ref:
            return None
        plan = held[1]
        return {
            "folder": str(plan.folder),
            "moves": [
                {
                    "source": str(item.source),
                    "target": str(item.target),
                    "size": int(item.size),
                    "mtime_ns": int(item.mtime_ns),
                }
                for item in plan.moves
            ],
        }

    def undo_from_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate a persisted undo payload against disk state and restore intact files."""
        folder_raw = payload.get("folder")
        moves_raw = payload.get("moves")
        if not isinstance(folder_raw, str) or not folder_raw.strip() or not isinstance(moves_raw, list) or not moves_raw:
            raise ToolExecutionError("Zapisane dane cofania są nieprawidłowe lub puste.")
        if problem := self.problem(folder_raw):
            raise ToolExecutionError(f"Nie można cofnąć porządków: {problem}.")
        folder = Path(folder_raw).resolve()
        moves: list[Move] = []
        for entry in moves_raw:
            if not isinstance(entry, dict):
                raise ToolExecutionError("Zapisane dane cofania są uszkodzone.")
            src_raw, dst_raw = entry.get("source"), entry.get("target")
            size, mtime_ns = entry.get("size"), entry.get("mtime_ns")
            if (
                not isinstance(src_raw, str)
                or not isinstance(dst_raw, str)
                or not isinstance(size, int)
                or isinstance(size, bool)
                or size < 0
                or not isinstance(mtime_ns, int)
                or isinstance(mtime_ns, bool)
            ):
                raise ToolExecutionError("Zapisane dane cofania są uszkodzone.")
            src = Path(src_raw)
            dst = Path(dst_raw)
            if not src.resolve().is_relative_to(folder) or not dst.resolve().is_relative_to(folder):
                raise ToolExecutionError("Zapisana ścieżka cofania wychodzi poza dozwolony folder.")
            moves.append(Move(src, dst, size, mtime_ns))
        done, failed = self._carry_out(Plan(folder, tuple(moves)))
        with self._lock:
            self._undo = None
        if not done and failed:
            raise ToolExecutionError("Pliki zostały zmienione lub przeniesione — nie można bezpiecznie cofnąć porządków.")
        text = f"Przywrócono {len(done)} plików." + (f" Nie udało się przywrócić {len(failed)}." if failed else "")
        return {"moved": len(done), "failed": failed[:50], "undo": None, "summary": text}

    def undo(self, ref: str) -> dict[str, Any]:
        self.describe_undo(ref)
        with self._lock:
            plan = self._undo[1]
            self._undo = None
        done, failed = self._carry_out(plan)
        text = f"Przywrócono {len(done)} plików." + (f" Nie udało się przywrócić {len(failed)}." if failed else "")
        return {"moved": len(done), "failed": failed[:50], "undo": None, "summary": text}
