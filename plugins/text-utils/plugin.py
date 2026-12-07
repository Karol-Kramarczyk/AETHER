"""Pure R0 text statistics and JSON formatting plugin for AETHER."""

from __future__ import annotations

import json
from typing import Any


def _text_stats(args: dict[str, Any]) -> dict[str, Any]:
    allowed = {"text"}
    extra = set(args.keys()) - allowed
    if extra:
        raise ValueError(f"Nieznane argumenty: {sorted(extra)}")
    text = args.get("text")
    if not isinstance(text, str):
        raise ValueError("Parametr 'text' musi być ciągiem znaków.")

    lines = text.splitlines() if text else []
    words = text.split()
    char_count = len(text)
    word_count = len(words)
    line_count = len(lines)
    reading_seconds = max(1, round((word_count / 200.0) * 60)) if word_count else 0

    return {
        "characters": char_count,
        "words": word_count,
        "lines": line_count,
        "estimated_reading_seconds": reading_seconds,
        "summary": f"Tekst zawiera {word_count} słów, {char_count} znaków i {line_count} linii.",
    }


def _format_json(args: dict[str, Any]) -> dict[str, Any]:
    allowed = {"text", "indent"}
    extra = set(args.keys()) - allowed
    if extra:
        raise ValueError(f"Nieznane argumenty: {sorted(extra)}")
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Parametr 'text' musi być niepustym ciągiem JSON.")
    indent = args.get("indent", 2)
    if indent is None:
        indent = 2
    if not isinstance(indent, int) or isinstance(indent, bool) or not (0 <= indent <= 8):
        raise ValueError("Parametr 'indent' musi być liczbą całkowitą z zakresu 0..8.")

    parsed = json.loads(text)
    formatted = json.dumps(parsed, ensure_ascii=False, indent=indent)
    return {
        "valid": True,
        "formatted": formatted,
        "root_type": type(parsed).__name__,
        "summary": f"Poprawny JSON ({type(parsed).__name__}), sformatowano z wcięciem {indent}.",
    }


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Isolated plugin entrypoint invoked by AETHER PluginRunner."""
    if not isinstance(args, dict):
        raise ValueError("Argumenty muszą być słownikiem.")
    if tool_name == "text_stats":
        return _text_stats(args)
    if tool_name == "format_json":
        return _format_json(args)
    raise ValueError(f"Nieznane narzędzie pluginu text-utils: '{tool_name}'.")
