"""files.locate and files.batch_ops: finding files, ZIP archives and tidying a folder, only in the user's folders."""

from __future__ import annotations

import fnmatch
import os
import shutil
import stat
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from pydantic import Field

from aether.core.tasks.computer_commands import fold
from aether.plugins.host.file_organizer import FileOrganizer
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolSpec,
)
from aether.tools.path_security import _contains_reserved_segment
from aether.tools.pc.common import Action, Args, allow, deny, pc_tool, report, services, size_text
from aether.tools.user_paths import _PRIVATE_NAMES, looks_secret, protected_reason, resolve_local

_ALIASES = {
    "pulpit": "desktop", "pulpitu": "desktop", "pulpicie": "desktop", "desktop": "desktop", "dokumenty": "documents",
    "dokumentach": "documents", "moje dokumenty": "documents", "documents": "documents", "pobrane": "downloads",
    "pobranych": "downloads", "downloads": "downloads",
}  # fmt: skip
_SKIPPED_FOLDERS = frozenset({"node_modules", "__pycache__", "dist", "target", "venv"})
SEARCH_SECONDS, SEARCH_DEPTH, SEARCH_LIMIT = 4.0, 12, 50
ZIP_MAX_FILES, ZIP_MAX_BYTES, ZIP_MAX_RATIO = 5000, 2 * 1024**3, 200
_BLOCK = 1024 * 1024
ORGANIZE_GROUPS = {
    "Dokumenty": "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp epub",
    "Obrazy": "jpg jpeg png gif webp bmp svg heic tif tiff ico raw",
    "Archiwa": "zip rar 7z tar gz bz2 xz iso",
    "Instalatory": "exe msi msix appx msixbundle appxbundle",
    "Kod": "py js ts tsx jsx html css json xml yaml yml toml ini rs cpp c h cs java go sql sh ps1 bat cmd ipynb",
}


class LocateArgs(Args):
    action: Literal["search_fast", "reveal_in_explorer"] = Field(..., description="Akcja.")
    pattern: str | None = Field(None, min_length=1, max_length=120, description="Fragment nazwy lub wzorzec, np. '*.pdf'.")
    extension: str | None = Field(None, pattern=r"^\.?[A-Za-z0-9]{1,10}$", description="Rozszerzenie, np. 'pdf'.")
    folder: str | None = Field(None, min_length=1, max_length=400, description="Pulpit, Dokumenty, Pobrane lub ścieżka.")
    modified_days: int | None = Field(None, ge=1, le=3650, description="Zmienione w ostatnich N dniach.")
    path: str | None = Field(None, min_length=1, max_length=400, description="Plik do pokazania w Eksploratorze.")


class BatchArgs(Args):
    action: Literal["zip_create", "zip_extract", "organize_preview", "organize_execute", "organize_undo"] = Field(
        ..., description="Akcja."
    )
    path: str = Field(..., min_length=1, max_length=400, description="Plik lub folder, np. 'Pobrane' albo 'Pobrane/raport.zip'.")


# -- where the tools may work ----------------------------------------------------------------


def _roots(ctx: ToolExecutionContext, *, write: bool) -> dict[str, Path]:
    folders = {name: path.resolve() for name, path in services(ctx).system.user_folders().items()}
    extra = ctx.effective_write_roots() if write else ctx.effective_read_roots()
    chosen = ctx.computer.files_root() if ctx.computer is not None else None
    for index, root in enumerate([*extra, *([chosen] if chosen else [])]):
        folders[f"extra{index}"] = Path(root).resolve()
    return folders


def locate(raw: str, ctx: ToolExecutionContext, *, write: bool) -> Path:
    """A path inside the allowed folders with links resolved. Anything else ends the operation."""
    text, roots = raw.strip().strip('"'), _roots(ctx, write=write)
    first, _, rest = text.replace("\\", "/").partition("/")
    base = roots.get(_ALIASES.get(first.strip().lower(), ""))
    if first.strip().lower() in {"projekt", "projekcie", "project"} and not write:
        base = Path(ctx.effective_read_roots()[-1]).resolve()
    absolute = base / rest if base is not None and not PureWindowsPath(text).is_absolute() else Path(text)
    if ":" in str(absolute)[2:]:
        raise ToolScopeViolationError("Ta ścieżka zawiera niedozwolone znaki.")
    if not absolute.is_absolute():
        candidates = [root / text for root in roots.values() if (root / text).exists()]
        absolute = candidates[0] if candidates else Path(text)
    path = resolve_local(str(absolute))
    name, root = next(((name, item) for name, item in roots.items() if path is not None and path.is_relative_to(item)), ("", None))
    if path is None or root is None or _contains_reserved_segment(path):
        raise ToolScopeViolationError("Ta ścieżka leży poza dozwolonymi folderami: Pulpit, Dokumenty, Pobrane i folder projektu.")
    if _PRIVATE_NAMES.intersection(part.lower() for part in path.relative_to(root).parts):
        raise ToolScopeViolationError("To folder systemowy lub prywatny.")
    if any(path.is_relative_to(own) and not root.is_relative_to(own) for own in services(ctx).protected):
        raise ToolScopeViolationError("To dane AETHER-a.")
    if not name.startswith("extra") and protected_reason(path):
        raise ToolScopeViolationError("To folder systemowy lub prywatny.")
    if looks_secret(path):
        raise ToolScopeViolationError("Pliki z kluczami i hasłami są niedostępne.")
    return path


def _is_link(entry: os.DirEntry[str]) -> bool:
    return entry.is_symlink() or entry.is_junction()


def walk(root: Path, *, depth: int, deadline: float) -> Any:
    """Files below a folder: no links, no private folders. Yields (path, stat); stops at the deadline."""
    waiting = [(root, 0)]
    while waiting:
        folder, level = waiting.pop(0)
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if time.monotonic() > deadline:
                return
            name = entry.name.lower()
            try:
                if _is_link(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if level < depth and name not in _SKIPPED_FOLDERS | _PRIVATE_NAMES and not name.startswith("."):
                        waiting.append((Path(entry.path), level + 1))
                    continue
                yield Path(entry.path), entry.stat(follow_symlinks=False)
            except OSError:
                continue


# -- files.locate ----------------------------------------------------------------------------


def _guarded(plan: Any) -> Any:
    """A path outside the allowed folders is a refusal with a reason, not an error."""

    def safe(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
        try:
            return plan(args, ctx)
        except (ToolScopeViolationError, ToolExecutionError) as exc:
            return deny(str(exc), str(getattr(args, "path", None) or getattr(args, "folder", None) or ""))

    return safe


def _plan_search(args: LocateArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if not (args.pattern or args.extension or args.modified_days):
        return deny("Podaj nazwę, rozszerzenie albo liczbę dni od zmiany.")
    if args.folder:
        locate(args.folder, ctx, write=False)
    return allow("Wyszukanie plików po nazwie, bez czytania treści.", args.folder or "Pulpit, Dokumenty, Pobrane, projekt")


def _search(args: LocateArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    folders = [locate(args.folder, ctx, write=False)] if args.folder else list(dict.fromkeys(_roots(ctx, write=False).values()))
    started = time.monotonic()
    pattern = fold(args.pattern or "") if args.pattern and not set("*?") & set(args.pattern) else None
    suffix = f".{args.extension.lstrip('.').lower()}" if args.extension else None
    oldest = time.time() - args.modified_days * 86_400 if args.modified_days else 0.0
    found: dict[Path, os.stat_result] = {}
    for folder in folders:
        for path, info in walk(folder, depth=SEARCH_DEPTH, deadline=started + SEARCH_SECONDS):
            name = path.name
            if pattern is not None and pattern not in fold(name) and (args.pattern or "").lower() not in name.lower():
                continue
            if pattern is None and args.pattern and not fnmatch.fnmatch(name.lower(), args.pattern.lower()):
                continue
            if (suffix and path.suffix.lower() != suffix) or info.st_mtime < oldest or looks_secret(path):
                continue
            found[path] = info
    complete = time.monotonic() - started < SEARCH_SECONDS
    newest = sorted(found.items(), key=lambda item: -item[1].st_mtime)[:SEARCH_LIMIT]
    lines = [f"{path} · {size_text(info.st_size)} · {datetime.fromtimestamp(info.st_mtime):%Y-%m-%d}" for path, info in newest]
    limit = "" if complete else " Przerwano po limicie czasu."
    data = {"files": [str(path) for path, _info in newest], "count": len(found), "complete": complete}
    return report(f"Znaleziono plików: {len(found)}.{limit}", lines, **data)


def _plan_reveal(args: LocateArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if not args.path:
        return deny("Podaj ścieżkę pliku.")
    path = locate(args.path, ctx, write=False)
    return allow("Pokazanie w Eksploratorze plików.", str(path)) if path.exists() else deny("Nie ma takiego pliku.", str(path))


def _reveal(args: LocateArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    path = locate(str(args.path), ctx, write=False)
    if not path.exists():
        raise ToolExecutionError("Nie ma takiego pliku.")
    pid = services(ctx).system.reveal(path)
    return report(f"Otwarto Eksplorator: {path.name}.", path=str(path), pid=pid)


# -- ZIP archives ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Packing:
    source: Path
    target: Path
    files: tuple[tuple[Path, str], ...]
    size: int
    skipped: int


@dataclass(frozen=True, slots=True)
class Unpacking:
    source: Path
    target: Path
    entries: tuple[tuple[str, Path], ...]
    size: int
    stamp: tuple[int, int]


def free_name(path: Path) -> Path:
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def packing(source: Path) -> Packing:
    if source.is_file():
        files, size, skipped = ((source, source.name),), source.stat().st_size, 0
    elif source.is_dir():
        found, size, skipped = [], 0, 0
        for path, info in walk(source, depth=40, deadline=time.monotonic() + 15):
            if looks_secret(path):
                skipped += 1
                continue
            found.append((path, f"{source.name}/{path.relative_to(source).as_posix()}"))
            size += info.st_size
            if len(found) > ZIP_MAX_FILES or size > ZIP_MAX_BYTES:
                raise ToolExecutionError("Za dużo danych na jedno archiwum: limit to 5000 plików i 2 GB.")
        files = tuple(found)
    else:
        raise ToolExecutionError("Nie ma takiego pliku ani folderu.")
    if not files:
        raise ToolExecutionError("Folder jest pusty.")
    if size > ZIP_MAX_BYTES:
        raise ToolExecutionError("Za dużo danych na jedno archiwum: limit to 5000 plików i 2 GB.")
    name = f"{source.stem if source.is_file() else source.name}.zip"
    return Packing(source, free_name(source.with_name(name)), files, size, skipped)


def unpacking(source: Path) -> Unpacking:
    """Every entry is resolved inside the new folder first; one bad entry refuses the whole archive."""
    if not source.is_file() or not zipfile.is_zipfile(source):
        raise ToolExecutionError("To nie jest poprawne archiwum ZIP.")
    target = free_name(source.with_suffix("")).resolve()
    info, entries, size, packed = source.stat(), [], 0, 0
    try:
        with zipfile.ZipFile(source) as archive:
            items = archive.infolist()
    except (zipfile.BadZipFile, OSError, NotImplementedError) as exc:
        raise ToolExecutionError("To nie jest poprawne archiwum ZIP.") from exc
    if len(items) > ZIP_MAX_FILES:
        raise ToolExecutionError("Archiwum ma ponad 5000 plików.")
    taken: set[str] = set()
    for item in items:
        name = PureWindowsPath(item.filename)
        kind = stat.S_IFMT(item.external_attr >> 16)
        place = (target / item.filename).resolve()
        if (
            name.is_absolute() or name.drive or name.root or ".." in name.parts or ":" in item.filename or "\x00" in item.filename
            or not place.is_relative_to(target) or kind not in (0, stat.S_IFREG, stat.S_IFDIR) or _contains_reserved_segment(Path(name))
        ):  # fmt: skip
            raise ToolExecutionError("Archiwum jest niebezpieczne: zawiera wpis poza folderem docelowym (Zip Slip).")
        if item.is_dir():
            continue
        if item.flag_bits & 0x1:
            raise ToolExecutionError("Archiwum jest zaszyfrowane hasłem.")
        if str(place).lower() in taken:
            raise ToolExecutionError("Archiwum zawiera dwa pliki o tej samej nazwie.")
        taken.add(str(place).lower())
        size += item.file_size
        packed += item.compress_size
        entries.append((item.filename, place))
    if size > ZIP_MAX_BYTES or (size > 50 * _BLOCK and size > ZIP_MAX_RATIO * max(1, packed)):
        raise ToolExecutionError("Archiwum jest niebezpieczne: po rozpakowaniu przekracza limit 2 GB (zip bomb).")
    if size > shutil.disk_usage(source.parent).free:
        raise ToolExecutionError("Za mało miejsca na dysku.")
    if not entries:
        raise ToolExecutionError("Archiwum jest puste.")
    return Unpacking(source, target, tuple(entries), size, (info.st_size, info.st_mtime_ns))


def _plan_zip(args: BatchArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    pc, source = services(ctx), locate(args.path, ctx, write=True)
    if args.action == "zip_create":
        pack = pc.hold("zip_create", str(source), packing(source))
        skipped = f" Pominięte pliki z hasłami lub kluczami: {pack.skipped}." if pack.skipped else ""
        effect = f"Utworzenie archiwum {pack.target.name}. Pliki: {len(pack.files)}, {size_text(pack.size)}.{skipped}"
        return allow(effect, str(source), str(pack.target))
    plan = pc.hold("zip_extract", str(source), unpacking(source))
    effect = f"Rozpakowanie do nowego folderu {plan.target.name}. Pliki: {len(plan.entries)}, {size_text(plan.size)}."
    return allow(effect, str(source), *(name for name, _place in plan.entries))


def _zip_create(args: BatchArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pack: Packing = services(ctx).take("zip_create", str(locate(args.path, ctx, write=True)))
    target, missing = pack.target, 0
    try:
        with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:  # "x" never overwrites
            for path, name in pack.files:
                try:
                    archive.write(path, name)
                except PermissionError:
                    missing += 1
    except FileExistsError as exc:
        raise ToolExecutionError("Plik docelowy już istnieje. Powtórz polecenie.") from exc
    except Exception:
        target.unlink(missing_ok=True)  # an unfinished archive made a moment ago by this very call
        raise
    note = f" Pominięte zajęte pliki: {missing}." if missing else ""
    count = len(pack.files) - missing
    return report(f"Utworzono archiwum {target.name}. Pliki: {count}.{note}", path=str(target), count=count)


def _check_zip(_args: BatchArgs, output: dict[str, Any], _ctx: ToolExecutionContext) -> str | None:
    try:
        with zipfile.ZipFile(output["path"]) as archive:
            good = archive.testzip() is None and len(archive.namelist()) == output["count"]
    except (OSError, zipfile.BadZipFile):
        good = False
    return None if good else "Archiwum jest niekompletne."


def _zip_extract(args: BatchArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    source = locate(args.path, ctx, write=True)
    shown: Unpacking = services(ctx).take("zip_extract", str(source))
    plan = unpacking(source)  # checked again right before writing
    if plan.stamp != shown.stamp or [name for name, _place in plan.entries] != [name for name, _place in shown.entries]:
        raise ToolExecutionError("Archiwum zmieniło się od chwili zgody. Powtórz polecenie.")
    try:
        mark = Path(f"{source}:Zone.Identifier").read_bytes()  # "downloaded from the internet"
    except OSError:
        mark = b""
    plan.target.mkdir()
    written = 0
    try:
        with zipfile.ZipFile(source) as archive:
            for name, place in plan.entries:
                place.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as reader, place.open("xb") as writer:
                    while block := reader.read(_BLOCK):
                        written += len(block)
                        if written > plan.size:  # the header lied about the size
                            raise ToolExecutionError("Archiwum jest niebezpieczne: plik jest większy, niż podaje (zip bomb).")
                        writer.write(block)
                if mark:
                    try:
                        Path(f"{place}:Zone.Identifier").write_bytes(mark)
                    except OSError:
                        pass
    except Exception as exc:
        shutil.rmtree(plan.target, ignore_errors=True)  # only the folder created by this very call
        if isinstance(exc, ToolExecutionError):
            raise
        raise ToolExecutionError("Nie udało się rozpakować archiwum. Nic nie zostało zapisane.") from exc
    return report(f"Rozpakowano archiwum do folderu {plan.target.name}. Pliki: {len(plan.entries)}.", path=str(plan.target),
                  count=len(plan.entries))  # fmt: skip


def _check_extract(_args: BatchArgs, output: dict[str, Any], _ctx: ToolExecutionContext) -> str | None:
    count = sum(1 for path in Path(output["path"]).rglob("*") if path.is_file())
    return None if count == output["count"] else "Liczba rozpakowanych plików się nie zgadza."


# -- tidying a folder ------------------------------------------------------------------------


def _organizer(ctx: ToolExecutionContext) -> FileOrganizer:
    pc = services(ctx)
    keep = pc.held("organizer", "")
    # Shortcuts on the desktop stay where they are.
    return keep or pc.hold("organizer", "", FileOrganizer(pc.protected, groups=ORGANIZE_GROUPS, leave=frozenset({".lnk", ".url"})))


def _preview(args: BatchArgs, ctx: ToolExecutionContext) -> tuple[Path, dict[str, Any]]:
    folder = locate(args.path, ctx, write=True)
    if not folder.is_dir():
        raise ToolExecutionError("Nie ma takiego folderu.")
    return folder, _organizer(ctx).preview([str(folder)], str(folder), "type", False, compare=False)


def _moves(preview: dict[str, Any]) -> list[str]:
    return [f"{move['name']} → {move['to']}" for move in preview["moves"]]


def _plan_organize(args: BatchArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "organize_undo":
        pc = services(ctx)
        persisted = pc.latest_files_undo()
        if persisted is not None:
            return allow("Przeniesienie plików z powrotem na ich miejsca.", str(persisted["target"]))
        held = pc.held("undo", "")
        return allow("Przeniesienie plików z powrotem na ich miejsca.", held[0]) if held else deny(
            "Nie ma przeniesienia, które można cofnąć."
        )
    folder, preview = _preview(args, ctx)
    if args.action == "organize_preview":
        return allow("Podgląd porządków. Nic nie zostanie przeniesione.", str(folder))
    if not preview["moves"]:
        return deny("W tym folderze nie ma luźnych plików do przeniesienia.", str(folder))
    services(ctx).hold("organize", str(folder), (_organizer(ctx), preview["plan"], len(preview["moves"])))
    effect = f"Przeniesienie plików do podfolderów: {len(preview['moves'])}. Nic nie zostanie usunięte ani nadpisane."
    return allow(effect, *_moves(preview))


def _organize_preview(args: BatchArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    folder, preview = _preview(args, ctx)
    moves = _moves(preview)
    return report(f"Podgląd folderu {folder.name}. Pliki do przeniesienia: {len(moves)}. Nic nie przeniesiono.", moves, count=len(moves))


def _organize(args: BatchArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    folder = locate(args.path, ctx, write=True)
    pc = services(ctx)
    organizer, ref, count = pc.take("organize", str(folder))
    result = organizer.move(ref)
    if result["undo"]:
        pc.hold("undo", "", (str(folder), organizer, result["undo"]))
        if payload := organizer.export_undo(result["undo"]):
            pc.save_files_undo(str(folder), payload)
    failed = f" Pominięte zmienione lub zajęte: {len(result['failed'])}." if result["failed"] else ""
    return report(f"Uporządkowano folder {folder.name}. Przeniesione pliki: {result['moved']}.{failed}", moved=result["moved"],
                  failed=len(result["failed"]), planned=count)  # fmt: skip


def _check_organize(_args: BatchArgs, output: dict[str, Any], _ctx: ToolExecutionContext) -> str | None:
    return None if output["moved"] and output["moved"] + output["failed"] == output["planned"] else "Nie przeniesiono plików."


def _undo(_args: BatchArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    persisted = pc.latest_files_undo()
    if persisted is not None:
        organizer = _organizer(ctx)
        result = organizer.undo_from_payload(persisted["payload"])
        pc.clear_files_undo(persisted["id"])
        folder = str(persisted["target"])
        return report(f"Cofnięto porządki w folderze {Path(folder).name}. Przywrócone pliki: {result['moved']}.")
    folder, organizer, ref = pc.take("undo", "")
    result = organizer.undo(ref)
    return report(f"Cofnięto porządki w folderze {Path(folder).name}. Przywrócone pliki: {result['moved']}.")


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {
                "search_fast": Action(RiskLevel.R0, _guarded(_plan_search), _search),
                "reveal_in_explorer": Action(RiskLevel.R1, _guarded(_plan_reveal), _reveal),
            },
            args_model=LocateArgs,
            name="files.locate",
            title="Szukanie plików",
            description=(
                "Szuka plików po nazwie, rozszerzeniu i dacie zmiany na Pulpicie, w Dokumentach, Pobranych i projekcie (R0); "
                "pokazuje plik w Eksploratorze (R1)."
            ),
            short_description="Znajdź pliki po nazwie, rozszerzeniu lub dacie; pokaż w Eksploratorze",
            examples=("znajdź pdf z ostatnich 7 dni w pobranych", "gdzie jest plik umowa", "find my latest zip files"),
            tags=("pobrane", "pulpit", "dokumenty", "ostatnie pliki", "downloads", "pokaż w eksploratorze"),
        ),
        pc_tool(
            {
                "zip_create": Action(RiskLevel.R2, _guarded(_plan_zip), _zip_create, _check_zip),
                "zip_extract": Action(RiskLevel.R2, _guarded(_plan_zip), _zip_extract, _check_extract),
                "organize_preview": Action(RiskLevel.R0, _guarded(_plan_organize), _organize_preview),
                "organize_execute": Action(RiskLevel.R2, _guarded(_plan_organize), _organize, _check_organize),
                "organize_undo": Action(RiskLevel.R2, _guarded(_plan_organize), _undo),
            },
            args_model=BatchArgs,
            name="files.batch_ops",
            title="Archiwa ZIP i porządkowanie folderu",
            description=(
                "Podgląd porządków w folderze (R0); tworzenie i rozpakowanie ZIP oraz przeniesienie plików do podfolderów "
                "według pokazanego planu (R2). Niczego nie usuwa ani nie nadpisuje."
            ),
            short_description="Spakuj, rozpakuj ZIP, uporządkuj folder",
            examples=("uporządkuj pobrane", "spakuj folder Dokumenty/projekt", "rozpakuj Pobrane/paczka.zip", "organize downloads"),
            tags=("zip", "archiwum", "spakuj", "rozpakuj", "porządki", "posprzątaj folder", "unzip"),
            timeout_seconds=120.0,
        ),
    )
