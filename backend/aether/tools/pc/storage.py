"""windows.storage_audit: free space, the largest items of a folder and old temporary files."""

from __future__ import annotations

import os
import stat
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolExecutionError, ToolSpec
from aether.tools.pc.common import Action, Args, allow, deny, pc_tool, report, services, size_text
from aether.tools.pc.files import _guarded, _is_link, locate

MIN_AGE_SECONDS = 24 * 3600
LARGEST_SECONDS, LARGEST_DEPTH, TOP = 8.0, 30, 10


class StorageArgs(Args):
    action: Literal["storage_overview", "largest_items", "clean_temp_preview", "clean_temp_execute"] = Field(
        ..., description="Akcja."
    )
    folder: str | None = Field(None, min_length=1, max_length=400, description="Folder dla 'largest_items', np. 'Pobrane'.")
    place: Literal["temp", "recycle_bin"] = Field("temp", description="Co wyczyścić: pliki tymczasowe lub Kosz.")


@dataclass(frozen=True, slots=True)
class OldFile:
    path: Path
    size: int
    stamp: int


def temp_folder() -> Path:
    """%TEMP%, and only when it really is a temporary folder."""
    folder = Path(tempfile.gettempdir()).resolve()
    if folder == folder.parent or folder == Path.home().resolve() or not {"temp", "tmp"} & {part.lower() for part in folder.parts}:
        raise ToolExecutionError("Zmienna %TEMP% nie wskazuje folderu tymczasowego.")
    return folder


def old_files(folder: Path, now: float, protected: tuple[Path, ...] = ()) -> list[OldFile]:
    """Ordinary files not changed or created for 24 hours. Links are neither followed nor deleted."""
    found, waiting = [], [folder]
    while waiting:
        try:
            entries = list(os.scandir(waiting.pop()))
        except OSError:
            continue
        for entry in entries:
            try:
                if _is_link(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if not any(Path(entry.path).is_relative_to(own) for own in protected):
                        waiting.append(Path(entry.path))
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            born = getattr(info, "st_birthtime", info.st_ctime)
            if stat.S_ISREG(info.st_mode) and now - max(info.st_mtime, born) > MIN_AGE_SECONDS:
                found.append(OldFile(Path(entry.path), info.st_size, info.st_mtime_ns))
    return found


def _plan_overview(_args: StorageArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return allow("Odczyt zajętości dysków.", "dyski")


def _overview(_args: StorageArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, disks = services(ctx), services(ctx).system.partitions()
    removable, free = pc.say("wymienny", "removable"), pc.say("wolne", "free")
    lines = [
        f"{disk['drive']} · {free} {size_text(disk['free'])} / {size_text(disk['total'])} · "
        f"{100 * (disk['total'] - disk['free']) / max(1, disk['total']):.0f}%{f' · {removable}' if disk['removable'] else ''}"
        for disk in disks
    ]
    return report(f"Dyski: {len(disks)}. Wolne miejsce: {size_text(sum(disk['free'] for disk in disks))}.", lines, disks=disks)


def _plan_largest(args: StorageArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if not args.folder:
        return deny("Podaj folder, np. Pobrane.")
    folder = locate(args.folder, ctx, write=False)
    if not folder.is_dir():
        return deny("Nie ma takiego folderu.", str(folder))
    return allow("Odczyt rozmiarów plików i podfolderów.", str(folder))


def _largest(args: StorageArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    from aether.tools.pc.files import walk

    folder = locate(str(args.folder), ctx, write=False)
    deadline, sizes, folders = time.monotonic() + LARGEST_SECONDS, {}, set()
    for path, info in walk(folder, depth=LARGEST_DEPTH, deadline=deadline):
        first = path.relative_to(folder).parts[0]
        sizes[first] = sizes.get(first, 0) + info.st_size
        if path.parent != folder:
            folders.add(first)
    top = sorted(sizes.items(), key=lambda item: -item[1])[:TOP]
    lines = [f"{name}{'/' if name in folders else ''} · {size_text(size)}" for name, size in top]
    limit = " Przerwano po limicie czasu." if time.monotonic() >= deadline else ""
    items = [{"name": name, "bytes": size, "folder": name in folders} for name, size in top]
    return report(f"Folder {folder.name}: {size_text(sum(sizes.values()))}.{limit}", lines, items=items)


def _scan(args: StorageArgs, ctx: ToolExecutionContext) -> tuple[int, int, list[OldFile]]:
    if args.place == "recycle_bin":
        count, size = services(ctx).system.recycle_bin()
        return count, size, []
    files = old_files(temp_folder(), time.time(), services(ctx).protected)
    return len(files), sum(item.size for item in files), files


def _plan_preview(args: StorageArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return allow("Podgląd czyszczenia. Nic nie zostanie usunięte.", "%TEMP%" if args.place == "temp" else "Kosz")


def _preview(args: StorageArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    count, size, files = _scan(args, ctx)
    data = {"count": count, "bytes": size}
    if args.place == "recycle_bin":
        return report(f"Kosz. Elementy: {count}, {size_text(size)}. Nic nie usunięto.", **data)
    largest = sorted(files, key=lambda item: -item.size)[:TOP]
    lines = [f"{item.path} · {size_text(item.size)}" for item in largest]
    return report(f"Pliki tymczasowe starsze niż 24 godziny: {count}, {size_text(size)}. Nic nie usunięto.", lines, **data)


def _plan_clean(args: StorageArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    count, size, files = _scan(args, ctx)
    if not count:
        return deny("Nie ma czego usuwać.", args.place)
    services(ctx).hold("clean", args.place, (count, size, files))
    if args.place == "recycle_bin":
        return allow(f"Trwałe opróżnienie Kosza. Elementy: {count}, {size_text(size)}.", "Kosz")
    effect = f"Trwałe usunięcie plików tymczasowych starszych niż 24 godziny. Pliki: {count}, {size_text(size)}."
    return allow(effect, str(temp_folder()))


def _clean(args: StorageArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    count, size, files = pc.take("clean", args.place)
    if args.place == "recycle_bin":
        if pc.system.recycle_bin() != (count, size):
            raise ToolExecutionError("Zawartość Kosza zmieniła się od chwili zgody. Powtórz polecenie.")
        pc.system.empty_recycle_bin()
        return report(f"Opróżniono Kosz. Elementy: {count}, {size_text(size)}.", removed=count)
    root, removed, freed = temp_folder(), 0, 0
    for item in files:
        try:
            info = item.path.lstat()
            unchanged = (info.st_size, info.st_mtime_ns) == (item.size, item.stamp)
            # The parent could have been swapped for a link since the preview.
            if not unchanged or not item.path.parent.resolve().is_relative_to(root):
                continue
            item.path.unlink()
        except OSError:
            continue  # in use
        removed += 1
        freed += item.size
    text = f"Usunięto pliki tymczasowe: {removed}, {size_text(freed)}. Pominięte, w użyciu lub zmienione: {count - removed}."
    return report(text, removed=removed)


def _check_clean(args: StorageArgs, output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    if args.place == "recycle_bin":
        return "Kosz nie jest pusty." if services(ctx).system.recycle_bin()[0] else None
    return None if output["removed"] else "Nie usunięto żadnego pliku. Wszystkie są w użyciu."


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {
                "storage_overview": Action(RiskLevel.R0, _plan_overview, _overview),
                "largest_items": Action(RiskLevel.R0, _guarded(_plan_largest), _largest),
                "clean_temp_preview": Action(RiskLevel.R0, _plan_preview, _preview),
                "clean_temp_execute": Action(RiskLevel.R3, _guarded(_plan_clean), _clean, _check_clean),
            },
            args_model=StorageArgs,
            name="windows.storage_audit",
            title="Dyski i czyszczenie",
            description=(
                "Wolne miejsce na dyskach, największe elementy folderu i podgląd plików tymczasowych (R0); usunięcie starych "
                "plików z %TEMP% albo opróżnienie Kosza zawsze po osobnej zgodzie z liczbą plików i rozmiarem (R3)."
            ),
            short_description="Miejsce na dyskach, największe pliki, czyszczenie TEMP i Kosza",
            examples=("ile mam miejsca na dyskach", "co zajmuje najwięcej w pobranych", "wyczyść pliki tymczasowe", "empty recycle bin"),
            tags=("dysk", "miejsce", "pendrive", "kosz", "temp", "największe pliki", "disk space"),
            timeout_seconds=120.0,
        ),
    )
