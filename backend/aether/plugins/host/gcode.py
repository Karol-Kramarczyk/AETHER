"""Reading G-code before a print: size, layers, time, filament, temperatures and the limits of the bed."""

from __future__ import annotations

import math
import re
import threading
from array import array
from pathlib import Path
from typing import Any

from aether.tools.models import ToolExecutionError
from aether.tools.user_paths import file_problem, folder_problem, resolve_local

SUFFIXES = frozenset({".gcode", ".gco", ".g"})
MAX_BYTES = 60 * 1024 * 1024
MAX_SEGMENTS = 3000
_WORD = re.compile(r"([A-Z])([-+]?(?:\d+\.?\d*|\.\d+))")
_TIME_SECONDS = re.compile(r"^;\s*TIME:(\d+)", re.IGNORECASE)
_TIME_TEXT = re.compile(r"^;.*estimated printing time[^=]*=\s*(.+)$", re.IGNORECASE)
_FILAMENT_M = re.compile(r"^;\s*Filament used:\s*([\d.]+)\s*m\b", re.IGNORECASE)
_FILAMENT_MM = re.compile(r"^;\s*filament used \[mm\]\s*=\s*([\d.]+)", re.IGNORECASE)
_UNIT_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


class _Box:
    """Smallest and largest coordinate on each axis."""

    def __init__(self) -> None:
        self.low = [math.inf] * 3
        self.high = [-math.inf] * 3

    def add(self, point: tuple[float, float, float]) -> None:
        for axis, value in enumerate(point):
            if value < self.low[axis]:
                self.low[axis] = value
            if value > self.high[axis]:
                self.high[axis] = value

    def view(self) -> dict[str, list[float]] | None:
        if self.low[0] is math.inf:
            return None
        return {name: [round(self.low[axis], 2), round(self.high[axis], 2)] for axis, name in enumerate("xyz")}


def _arc(start: tuple[float, float], end: tuple[float, float], i: float, j: float, clockwise: bool) -> list[tuple[float, float]]:
    """Points along G2/G3 given by the centre offset."""
    cx, cy = start[0] + i, start[1] + j
    radius = math.hypot(i, j)
    first = math.atan2(start[1] - cy, start[0] - cx)
    sweep = math.atan2(end[1] - cy, end[0] - cx) - first
    if clockwise and sweep >= -1e-9:
        sweep -= 2 * math.pi
    if not clockwise and sweep <= 1e-9:
        sweep += 2 * math.pi
    steps = max(2, min(72, int(abs(sweep) / (math.pi / 36)) + 1))
    points = [
        (cx + radius * math.cos(first + sweep * k / steps), cy + radius * math.sin(first + sweep * k / steps))
        for k in range(1, steps)
    ]
    return [*points, end]


def parse(path: Path) -> dict[str, Any]:
    """One pass over the file. ``layers`` maps a height to printed segments ``x1, y1, x2, y2``."""
    x = y = z = e = 0.0
    feed, scale = 1500.0, 1.0
    absolute = absolute_e = True
    printed, travelled = _Box(), _Box()
    layers: dict[float, array] = {}
    seconds = filament = 0.0
    commented_time: float | None = None
    commented_filament: float | None = None
    nozzle: set[int] = set()
    bed: set[int] = set()
    with path.open(encoding="utf-8", errors="replace") as file:
        for raw in file:
            if raw[0] == ";":
                if match := _TIME_SECONDS.match(raw):
                    commented_time = float(match[1])
                elif match := _FILAMENT_M.match(raw):
                    commented_filament = float(match[1]) * 1000
                elif match := _FILAMENT_MM.match(raw):
                    commented_filament = float(match[1])
                elif match := _TIME_TEXT.match(raw):
                    parts = re.findall(r"(\d+)\s*([dhms])", match[1])
                    commented_time = float(sum(int(count) * _UNIT_SECONDS[unit] for count, unit in parts)) or commented_time
                continue
            found = _WORD.findall(raw.split(";", 1)[0].upper())
            if not found:
                continue
            letter, number = found[0]
            code = f"{letter}{int(float(number))}" if float(number).is_integer() else f"{letter}{number}"
            words = {key: float(value) for key, value in found[1:]}
            if code in {"G0", "G1", "G2", "G3"}:
                if "F" in words:
                    feed = max(1.0, words["F"] * scale)
                nx, ny, nz = (
                    (words[key] * scale + (0.0 if absolute else now)) if key in words else now
                    for key, now in (("X", x), ("Y", y), ("Z", z))
                )
                pushed = 0.0
                if "E" in words:
                    target = words["E"] * scale + (0.0 if absolute_e else e)
                    pushed, e = target - e, target
                if code in {"G2", "G3"} and ("I" in words or "J" in words):
                    centre = (words.get("I", 0.0) * scale, words.get("J", 0.0) * scale)
                    path_points = _arc((x, y), (nx, ny), *centre, code == "G2")
                else:
                    path_points = [(nx, ny)]
                length, at = 0.0, (x, y)
                extruding = pushed > 0 and (nx != x or ny != y or len(path_points) > 1)
                if extruding:
                    printed.add((x, y, nz))
                    layer = layers.setdefault(round(nz, 2), array("f"))
                for point in path_points:
                    length += math.dist(at, point)
                    if extruding:
                        printed.add((*point, nz))
                        layer.extend((*at, *point))
                    else:
                        travelled.add((*point, nz))
                    at = point
                filament += pushed
                seconds += math.hypot(length, nz - z) / (feed / 60) if length or nz != z else abs(pushed) / (feed / 60)
                x, y, z = nx, ny, nz
            elif code == "G92":
                x, y, z = (words[key] * scale if key in words else now for key, now in (("X", x), ("Y", y), ("Z", z)))
                e = words["E"] * scale if "E" in words else e
            elif code == "G28":
                axes = set(words) & set("XYZ") or {name for name in "XYZ" if name in raw.upper().split(";", 1)[0]} or set("XYZ")
                x, y, z = (0.0 if name in axes else now for name, now in (("X", x), ("Y", y), ("Z", z)))
            elif code in {"G90", "G91"}:
                absolute = absolute_e = code == "G90"
            elif code in {"M82", "M83"}:
                absolute_e = code == "M82"
            elif code in {"G20", "G21"}:
                scale = 25.4 if code == "G20" else 1.0
            elif code in {"M104", "M109"} and (words.get("S") or words.get("R")):
                nozzle.add(round(words.get("S") or words["R"]))
            elif code in {"M140", "M190"} and (words.get("S") or words.get("R")):
                bed.add(round(words.get("S") or words["R"]))
    return {
        "layers": dict(sorted(layers.items())), "box": printed.view(), "travel": travelled.view(),
        "seconds": round(commented_time if commented_time is not None else seconds * 1.1),
        "time_source": "slicer" if commented_time is not None else "szacunek",
        "filament_mm": round(commented_filament if commented_filament is not None else max(0.0, filament)),
        "nozzle": sorted(nozzle), "bed": sorted(bed),
    }  # fmt: skip


def bed_warnings(parsed: dict[str, Any], bed_x: float, bed_y: float, height: float, clip_margin: float) -> list[str]:
    box, travel, found = parsed["box"], parsed["travel"], []
    if box is None:
        return ["Plik nie zawiera ruchów z wyciskaniem."]
    limits = (("x", "X", bed_x), ("y", "Y", bed_y), ("z", "Z", height))
    for key, name, limit in limits:
        low, high = box[key]
        if low < 0:
            found.append(f"Wydruk wychodzi poza stół: {name} od {low} mm (najmniej 0).")
        if high > limit:
            found.append(f"Wydruk wychodzi poza obszar: {name} do {high} mm (najwięcej {limit:g}).")
    if clip_margin and bed_y - clip_margin < box["y"][1] <= bed_y:
        found.append(f"Wydruk wchodzi w strefę klipsów: Y do {box['y'][1]} mm, a bezpiecznie do {bed_y - clip_margin:g} mm.")
    if travel and (min(travel["x"][0], travel["y"][0]) < 0 or travel["x"][1] > bed_x or travel["y"][1] > bed_y):
        found.append("Sam przejazd głowicy (bez druku) wychodzi poza stół. Sprawdź kod startowy i końcowy.")
    return found


class GcodeInspector:
    def __init__(self, protected: tuple[Path, ...]) -> None:
        self._protected = protected
        self._lock = threading.Lock()
        self._cached: tuple[tuple[str, int, int], dict[str, Any]] | None = None

    def problem(self, raw: str) -> str | None:
        return folder_problem(raw, self._protected)

    def files(self, folder: str) -> dict[str, Any]:
        if not folder:
            return {"files": [], "summary": "Najpierw wskaż folder z plikami G-code w ustawieniach wtyczki."}
        if problem := self.problem(folder):
            raise ToolExecutionError(f"Folder jest niedostępny: {problem}.")
        found = [path for path in Path(folder).iterdir() if path.suffix.lower() in SUFFIXES and path.is_file()]
        rows = sorted(((path.stat().st_mtime, path) for path in found), reverse=True)[:200]
        listed = [{"name": path.name, "size": path.stat().st_size, "modified": when} for when, path in rows]
        return {"files": listed, "summary": f"Pliki G-code: {len(listed)}."}

    def _load(self, folder: str, name: str) -> dict[str, Any]:
        if not folder or Path(name).name != name:
            raise ToolExecutionError("Wybierz plik z folderu wskazanego w ustawieniach wtyczki.")
        raw = str(Path(folder) / name)
        if problem := (self.problem(folder) or file_problem(raw, SUFFIXES, self._protected)):
            raise ToolExecutionError(f"Nie otworzono pliku: {problem}.")
        path = resolve_local(raw)
        assert path is not None
        info = path.stat()
        if info.st_size > MAX_BYTES:
            raise ToolExecutionError(f"Plik ma ponad {MAX_BYTES // 1024 // 1024} MB.")
        key = (str(path), info.st_mtime_ns, info.st_size)
        with self._lock:
            if self._cached is None or self._cached[0] != key:
                self._cached = (key, parse(path))
            return self._cached[1]

    def inspect(self, folder: str, name: str, *, bed_x: float, bed_y: float, height: float, clip_margin: float) -> dict[str, Any]:
        parsed = self._load(folder, name)
        warnings = bed_warnings(parsed, bed_x, bed_y, height, clip_margin)
        hours, minutes = divmod(round(parsed["seconds"] / 60), 60)
        box = parsed["box"]
        size = " × ".join(f"{box[key][1] - box[key][0]:.1f}" for key in "xyz") if box else "?"
        text = f"{name}: {size} mm, warstw: {len(parsed['layers'])}, czas {hours} h {minutes} min, filament {parsed['filament_mm'] / 1000:.2f} m."
        return {
            **{key: value for key, value in parsed.items() if key != "layers"},
            "name": name, "layer_count": len(parsed["layers"]), "warnings": warnings,
            "area": {"x": bed_x, "y": bed_y, "z": height, "clip_margin": clip_margin},
            "summary": text + (f" Uwaga: {warnings[0]}" if warnings else " Mieści się w obszarze roboczym."),
        }  # fmt: skip

    def layer(self, folder: str, name: str, number: int) -> dict[str, Any]:
        layers = self._load(folder, name)["layers"]
        if not 1 <= number <= len(layers):
            raise ToolExecutionError(f"Plik ma {len(layers)} warstw.")
        height = list(layers)[number - 1]
        points = layers[height]
        count = len(points) // 4
        step = max(1, math.ceil(count / MAX_SEGMENTS))
        segments = [[round(value, 2) for value in points[at * 4 : at * 4 + 4]] for at in range(0, count, step)]
        return {
            "number": number, "z": height, "segments": segments, "total": count,
            "summary": f"Warstwa {number} z {len(layers)}, Z = {height} mm.",
        }  # fmt: skip
