"""Offline text tools for developers."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from aether_plugin_sdk import AetherPlugin, Param

MAX_TEXT = 20000
MAX_MATCHES = 50
UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")

plugin = AetherPlugin(
    id="text-dev-toolkit",
    name="Narzędzia tekstowe",
    description="JSON, Base64, URL, SHA-256, tester wyrażeń regularnych, czas Unix i licznik tekstu. Wszystko działa lokalnie, bez sieci.",
    author="AETHER",
    risk_level="R0",
    category="dev",
    icon="braces",
)

TEXT = Param("string", "Tekst")


def checked(text: str) -> str:
    if not text:
        raise ValueError("Podaj tekst.")
    if len(text) > MAX_TEXT:
        raise ValueError("Tekst może mieć najwyżej 20 000 znaków.")
    return text


@plugin.tool(
    name="format_json",
    title="Formatuj JSON",
    short_description="Sprawdza JSON i układa go w czytelne wiersze albo zwija do jednego.",
    examples=["sformatuj ten JSON"],
    tags=["json", "formatuj", "walidacja"],
    params={"text": TEXT, "minify": Param("boolean", "Zwiń do jednego wiersza", required=False, default=False)},
    sample_args={"text": '{"a": 1}'},
)
def format_json(text: str, minify: bool) -> dict[str, Any]:
    try:
        parsed = json.loads(checked(text))
    except json.JSONDecodeError as exc:
        return {
            "valid": False, "line": exc.lineno, "column": exc.colno,
            "summary": f"Niepoprawny JSON: wiersz {exc.lineno}, kolumna {exc.colno} ({exc.msg}).",
        }  # fmt: skip
    except RecursionError as exc:
        raise ValueError("JSON jest zbyt głęboko zagnieżdżony.") from exc
    output = json.dumps(parsed, ensure_ascii=False, **({"separators": (",", ":")} if minify else {"indent": 2}))
    if len(output) > 2 * MAX_TEXT:
        raise ValueError("Sformatowany JSON jest za długi.")
    return {"valid": True, "content": output, "summary": "Poprawny JSON."}


@plugin.tool(
    name="convert",
    title="Base64 i URL",
    short_description="Koduje i dekoduje Base64 oraz adresy URL.",
    examples=["zakoduj w base64"],
    tags=["base64", "url", "koduj", "dekoduj", "encode", "decode"],
    params={
        "text": TEXT,
        "operation": Param("string", "Operacja", enum=("base64_encode", "base64_decode", "url_encode", "url_decode")),
    },
    sample_args={"text": "zażółć", "operation": "base64_encode"},
)
def convert(text: str, operation: str) -> dict[str, Any]:
    checked(text)
    if operation == "base64_encode":
        output = base64.b64encode(text.encode()).decode()
    elif operation == "base64_decode":
        compact = "".join(text.split()).replace("-", "+").replace("_", "/")
        try:
            output = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True).decode()
        except ValueError as exc:
            raise ValueError("To nie jest tekst zapisany w Base64.") from exc
    elif operation == "url_encode":
        output = "".join(chr(byte) if chr(byte) in UNRESERVED else f"%{byte:02X}" for byte in text.encode())
        if len(output) > 2 * MAX_TEXT:
            raise ValueError("Zakodowany tekst jest za długi.")
    else:
        # The urllib module is off limits for a plugin without network permission, so decode by hand.
        raw = re.sub(rb"%([0-9A-Fa-f]{2})", lambda match: bytes([int(match[1], 16)]), text.encode())
        output = raw.decode("utf-8", errors="replace")
    return {"content": output, "summary": f"Gotowe: {len(output)} znaków."}


@plugin.tool(
    name="sha256",
    title="Skrót SHA-256",
    short_description="Liczy skrót SHA-256 tekstu (UTF-8).",
    examples=["policz sha256"],
    tags=["sha256", "hash", "skrót"],
    params={"text": TEXT},
    sample_args={"text": "abc"},
)
def sha256(text: str) -> dict[str, Any]:
    digest = hashlib.sha256(checked(text).encode()).hexdigest()
    return {"content": digest, "summary": f"SHA-256: {digest}"}


@plugin.tool(
    name="test_regex",
    title="Tester regex",
    short_description="Sprawdza wyrażenie regularne Pythona na tekście i pokazuje dopasowania. Zbyt wolne wyrażenie jest przerywane.",
    examples=["przetestuj regex"],
    tags=["regex", "wyrażenie regularne", "dopasowanie"],
    params={
        "pattern": Param("string", "Wyrażenie regularne"),
        "text": TEXT,
        "ignore_case": Param("boolean", "Nie rozróżniaj wielkości liter", required=False, default=False),
    },
    sample_args={"pattern": r"\d+", "text": "a1 b22"},
)
def test_regex(pattern: str, text: str, ignore_case: bool) -> dict[str, Any]:
    # The whole tool runs in its own process that AETHER ends after a few seconds, so a slow pattern cannot hang it.
    if not pattern or len(pattern) > 300:
        raise ValueError("Wyrażenie musi mieć od 1 do 300 znaków.")
    try:
        found = re.finditer(pattern, checked(text), re.IGNORECASE if ignore_case else 0)
        matches = []
        total = 0
        for match in found:
            total += 1
            if len(matches) < MAX_MATCHES:
                groups = [value[:200] if value else value for value in match.groups()[:10]]
                matches.append({"match": match.group()[:200], "start": match.start(), "end": match.end(), "groups": groups})
    except re.error as exc:
        raise ValueError(f"Błąd w wyrażeniu: {exc}") from exc
    return {"count": total, "matches": matches, "summary": f"Dopasowań: {total}."}


@plugin.tool(
    name="timestamp",
    title="Czas Unix i data",
    short_description="Zamienia czas Unix na datę i datę na czas Unix.",
    examples=["zamień timestamp 1700000000"],
    tags=["timestamp", "unix", "czas", "data", "epoch"],
    params={"value": Param("string", "Czas Unix (s lub ms) albo data, np. 2026-01-31 12:00; puste = teraz", required=False, default="")},
)
def timestamp(value: str) -> dict[str, Any]:
    value = value.strip()
    try:
        if not value:
            moment = datetime.now(timezone.utc)
        elif re.fullmatch(r"-?\d{1,17}(\.\d+)?", value):
            number = float(value)
            moment = datetime.fromtimestamp(number / 1000 if abs(number) >= 1e11 else number, timezone.utc)
        else:
            moment = datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("Podaj czas Unix albo datę, np. 2026-01-31 12:00.") from exc
    seconds = int(moment.timestamp())
    local = moment.astimezone().isoformat(sep=" ", timespec="seconds")
    return {
        "unix": seconds, "unix_ms": int(moment.timestamp() * 1000), "local": local,
        "utc": moment.isoformat(sep=" ", timespec="seconds"), "summary": f"{seconds} = {local}",
    }  # fmt: skip


@plugin.tool(
    name="count_text",
    title="Licznik tekstu",
    short_description="Liczy znaki, słowa i wiersze.",
    examples=["policz znaki"],
    tags=["licznik", "znaki", "słowa", "linie"],
    params={"text": TEXT},
    sample_args={"text": "Ala ma kota"},
)
def count_text(text: str) -> dict[str, Any]:
    checked(text)
    counts = {
        "characters": len(text), "characters_without_spaces": len("".join(text.split())), "words": len(text.split()),
        "lines": len(text.splitlines()),
    }  # fmt: skip
    return {**counts, "summary": f"Znaki: {counts['characters']}, słowa: {counts['words']}, wiersze: {counts['lines']}."}


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
