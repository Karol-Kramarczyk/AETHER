"""Pure R0 Markdown checklist & TODO extractor plugin for AETHER."""

from __future__ import annotations

import re
from typing import Any

_CHECKLIST_RE = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.+)$")
_TAG_RE = re.compile(r"\b(TODO|FIXME)\s*[:\-]\s*(.+)$", re.IGNORECASE)


def _extract_todos(args: dict[str, Any]) -> dict[str, Any]:
    allowed = {"markdown"}
    extra = set(args.keys()) - allowed
    if extra:
        raise ValueError(f"Nieznane argumenty: {sorted(extra)}")
    markdown = args.get("markdown")
    if not isinstance(markdown, str):
        raise ValueError("Parametr 'markdown' musi być ciągiem znaków.")

    items: list[dict[str, Any]] = []
    open_count = 0
    done_count = 0

    for line_no, raw_line in enumerate(markdown.splitlines(), start=1):
        chk = _CHECKLIST_RE.match(raw_line)
        if chk:
            is_done = chk.group(1).lower() == "x"
            text = chk.group(2).strip()
            if is_done:
                done_count += 1
            else:
                open_count += 1
            items.append(
                {
                    "line": line_no,
                    "kind": "checklist",
                    "done": is_done,
                    "text": text,
                }
            )
            continue

        tag = _TAG_RE.search(raw_line)
        if tag:
            open_count += 1
            items.append(
                {
                    "line": line_no,
                    "kind": tag.group(1).upper(),
                    "done": False,
                    "text": tag.group(2).strip(),
                }
            )

    total = len(items)
    return {
        "total_count": total,
        "open_count": open_count,
        "done_count": done_count,
        "items": items,
        "summary": f"Znaleziono {total} pozycji (otwarte: {open_count}, ukończone: {done_count}).",
    }


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Isolated plugin entrypoint invoked by AETHER PluginRunner."""
    if not isinstance(args, dict):
        raise ValueError("Argumenty muszą być słownikiem.")
    if tool_name == "extract_todos":
        return _extract_todos(args)
    raise ValueError(f"Nieznane narzędzie pluginu workspace-notes: '{tool_name}'.")
