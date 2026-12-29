"""Saving a code made by the qr-barcode-lab plugin as SVG and PNG."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from aether.tools.models import ToolExecutionError

_QUIET = 4
_SCALE = 10


def save(folder: Path, rows: list[str]) -> dict[str, Any]:
    """``rows`` are strings of 0 and 1; the picture is drawn here, so the plugin cannot write arbitrary files."""
    width = len(rows[0]) if rows else 0
    if not 8 <= width <= 200 or len(rows) > 200 or any(len(row) != width or set(row) - {"0", "1"} for row in rows):
        raise ToolExecutionError("Nieprawidłowy obraz kodu.")
    bars = len(rows) == 1  # a barcode is one row, drawn tall
    height = 60 if bars else len(rows)
    total = (width + 2 * _QUIET, height + 2 * _QUIET)
    dark = [(x, y) for y, row in enumerate(rows) for x, value in enumerate(row) if value == "1"]
    path = "".join(f"M{x + _QUIET},{y + _QUIET}h1v{height if bars else 1}h-1z" for x, y in dark)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total[0]} {total[1]}" shape-rendering="crispEdges">'
        f'<path fill="#fff" d="M0,0h{total[0]}v{total[1]}h-{total[0]}z"/><path fill="#000" d="{path}"/></svg>'
    )
    stem = folder / f"kod-{datetime.now():%Y-%m-%d-%H%M%S}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with stem.with_suffix(".svg").open("x", encoding="utf-8") as file:
            file.write(svg)
        saved = [str(stem.with_suffix(".svg"))]
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            pass  # the SVG is enough on an installation without the media packages
        else:
            image = Image.new("1", (total[0] * _SCALE, total[1] * _SCALE), 1)
            draw = ImageDraw.Draw(image)
            for x, y in dark:
                left, top = (x + _QUIET) * _SCALE, (y + _QUIET) * _SCALE
                draw.rectangle((left, top, left + _SCALE - 1, top + (height if bars else 1) * _SCALE - 1), fill=0)
            with stem.with_suffix(".png").open("xb") as file:
                image.save(file, "PNG")
            saved.append(str(stem.with_suffix(".png")))
    except OSError as exc:
        raise ToolExecutionError("Nie udało się zapisać kodu.") from exc
    return {"paths": saved, "summary": f"Zapisano kod w folderze {folder}."}
