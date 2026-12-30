"""One-page A4 study card in two columns, made from Markdown with a Windows font, so Polish letters work."""

from __future__ import annotations

import base64
import html
import io
import logging
import os
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.plugins.host.markdown_docs import MarkdownService
from aether.tools.models import ToolExecutionError
from aether.tools.user_paths import folder_problem, resolve_local

# It reports every font table left out of the file.
logging.getLogger("fontTools").setLevel(logging.ERROR)

MAX_CHARS = 20000
_NOTE_SUFFIXES = {".md", ".markdown", ".txt"}
_MARGIN, _GAP, _TOP, _BOTTOM = 12.0, 7.0, 26.0, 285.0
_COLUMN = (210 - 2 * _MARGIN - _GAP) / 2
_SIZES = (10.5, 10.0, 9.5, 9.0, 8.5, 8.0, 7.5, 7.0)
_ACCENT, _INK, _MUTED, _BOX = (42, 98, 120), (28, 32, 36), (105, 112, 118), (238, 243, 245)
_FAMILIES = (
    ("segoeui.ttf", "segoeuib.ttf"), ("arial.ttf", "arialbd.ttf"), ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
)  # fmt: skip
_MONO = ("consola.ttf", "cour.ttf", "DejaVuSansMono.ttf")
TOO_LONG = "Tekst nie mieści się na jednej stronie A4 nawet małym drukiem. Skróć go albo podziel na dwie karty."


# -- Markdown --------------------------------------------------------------------------------


@dataclass(slots=True)
class Block:
    kind: str  # heading, text, item, definition, quote, code
    text: str = ""
    level: int = 0
    term: str = ""
    marker: str = ""
    lines: list[str] = field(default_factory=list)


_ITEM = re.compile(r"^(\s*)(?:([-*+])|(\d{1,3})[.)])\s+(.*)$")
_DEFINITION = re.compile(r"^\*\*(.{1,80}?)\*\*\s*(?::|–|—|-|=)\s*(.+)$|^\*\*(.{1,80}?):\*\*\s*(.+)$|^([^:]{1,60}?)\s*::\s*(.+)$")


def parse(markdown: str) -> list[Block]:
    blocks: list[Block] = []
    code: Block | None = None
    joined = False  # whether the next plain line continues the previous block
    for raw in markdown.replace("\r\n", "\n").expandtabs(4).split("\n"):
        line = raw.strip()
        if line.startswith(("```", "~~~")):
            if code is None:
                code = Block("code")
                blocks.append(code)
            else:
                code = None
            joined = False
            continue
        if code is not None:
            code.lines.append(raw.rstrip())
            continue
        if not line or re.fullmatch(r"[-*_]{3,}|\|?[\s:|-]*-{3,}[\s:|-]*", line):
            joined = False
            continue
        if heading := re.match(r"^(#{1,6})\s+(.*?)\s*#*$", line):
            blocks.append(Block("heading", heading[2], level=len(heading[1])))
            joined = False
            continue
        if item := _ITEM.match(raw):
            text = re.sub(r"^\[([ xX])\]\s+", lambda box: "☑ " if box[1] in "xX" else "☐ ", item[4])
            level = min(3, len(item[1]) // 2)
            blocks.append(Block("item", text, level=level, marker=f"{item[3]}." if item[3] else "•"))
            joined = True
            continue
        if definition := _DEFINITION.match(line):
            term, text = [part for part in definition.groups() if part is not None]
            blocks.append(Block("definition", text, term=term.strip("* ")))
            joined = True
            continue
        if line.startswith(">"):
            text = line.lstrip("> ")
            if joined and blocks[-1].kind == "quote":
                blocks[-1].text += f" {text}"
            else:
                blocks.append(Block("quote", text))
            joined = True
            continue
        if line.startswith("|"):
            blocks.append(Block("text", "  |  ".join(cell.strip() for cell in line.strip("|").split("|"))))
            joined = False
            continue
        if joined and blocks:
            blocks[-1].text += f" {line}"
        else:
            blocks.append(Block("text", line))
        joined = True
    return [block for block in blocks if block.text or any(block.lines)]


def _runs(text: str) -> list[tuple[str, str]]:
    """Inline Markdown as (style, text): "" plain, "B" bold, "M" code."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    runs = []
    for part in re.split(r"(`[^`]+`|\*\*.+?\*\*|__.+?__)", text):
        if len(part) > 2 and part[0] == part[-1] == "`":
            runs.append(("M", part[1:-1]))
        elif len(part) > 4 and part[:2] in {"**", "__"} and part[-2:] == part[:2]:
            runs.append(("B", part[2:-2]))
        elif part:
            runs.append(("", re.sub(r"(?<![\w*])[*_](\S(?:.*?\S)?)[*_](?![\w*])", r"\1", part)))
    return runs


# -- PDF -------------------------------------------------------------------------------------


def _fonts() -> tuple[Path, Path, Path] | None:
    folder = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"
    text = next(((folder / a, folder / b) for a, b in _FAMILIES if (folder / a).is_file() and (folder / b).is_file()), None)
    mono = next((folder / name for name in _MONO if (folder / name).is_file()), None)
    return (*text, mono or text[0]) if text else None


def pdf_available() -> bool:
    try:
        import fpdf  # noqa: F401
    except ImportError:
        return False
    return _fonts() is not None


class _TooLong(Exception):
    pass


class _Page:
    """Places blocks in two columns at one font size; raises ``_TooLong`` when they do not fit."""

    def __init__(self, title: str, size: float) -> None:
        from fpdf import FPDF

        fonts = _fonts()
        assert fonts is not None
        self.size, self.line = size, size * 0.3528 * 1.34
        pdf = self.pdf = FPDF(format="A4")
        pdf.set_auto_page_break(False)
        pdf.set_margin(0)
        pdf.c_margin = 0
        for style, path in zip(("", "B"), fonts[:2], strict=True):
            pdf.add_font("card", style, str(path))
        pdf.add_font("mono", "", str(fonts[2]))
        self._known = {"card": pdf.fonts["card"].cmap, "mono": pdf.fonts["mono"].cmap}
        pdf.set_title(title)
        pdf.set_creator("AETHER")
        pdf.set_lang("pl")
        pdf.add_page()
        self.column, self.y = 0, _TOP
        self._after_list = False
        self._heading(title)

    def _heading(self, title: str) -> None:
        pdf = self.pdf
        size = 17.0
        self._font("B", size)
        while size > 9 and pdf.get_string_width(self._clean(title, "card")) > 210 - 2 * _MARGIN - 30:
            size -= 0.5
            self._font("B", size)
        self._put(_MARGIN, 11, title, "B", size, _ACCENT)
        date = f"{datetime.now():%d.%m.%Y}"
        self._font("", 8)
        self._put(210 - _MARGIN - pdf.get_string_width(date), 13.5, date, "", 8, _MUTED)
        pdf.set_draw_color(*_ACCENT)
        pdf.set_line_width(0.5)
        pdf.line(_MARGIN, 20.5, 210 - _MARGIN, 20.5)

    def _clean(self, text: str, family: str) -> str:
        """Characters the font does not have (mostly emoji) would be printed as empty boxes."""
        known = self._known[family]
        return "".join(char for char in text if ord(char) in known)

    def _font(self, style: str, size: float) -> None:
        self.pdf.set_font("mono" if style == "M" else "card", "B" if style == "B" else "", size * (0.92 if style == "M" else 1))

    def _put(self, x: float, y: float, text: str, style: str, size: float, color: tuple[int, int, int]) -> float:
        self._font(style, size)
        text = self._clean(text, "mono" if style == "M" else "card")
        self.pdf.set_text_color(*color)
        self.pdf.set_xy(x, y)
        width = self.pdf.get_string_width(text)
        self.pdf.cell(width, size * 0.3528 * 1.34, text)
        return width

    @property
    def x(self) -> float:
        return _MARGIN + self.column * (_COLUMN + _GAP)

    def _room(self, height: float) -> None:
        if self.y + height > _BOTTOM:
            self.column += 1
            self.y = _TOP
            if self.column > 1 or self.y + height > _BOTTOM:
                raise _TooLong

    def _wrap(self, runs: list[tuple[str, str]], width: float, size: float) -> list[list[tuple[str, str, float]]]:
        """Lines of (style, text, width); a word longer than the line is cut."""
        lines: list[list[tuple[str, str, float]]] = [[]]
        used = 0.0
        for style, text in runs:
            self._font(style, size)
            family = "mono" if style == "M" else "card"
            for piece in re.findall(r"\s+|\S+", self._clean(text, family)):
                piece = " " if piece.isspace() else piece
                if piece == " " and not lines[-1]:
                    continue
                while piece:
                    wide = self.pdf.get_string_width(piece)
                    if used + wide <= width:
                        lines[-1].append((style, piece, wide))
                        used += wide
                        break
                    if piece == " ":
                        break
                    if lines[-1]:
                        lines.append([])
                        used = 0.0
                        continue
                    cut = max(1, next((n for n in range(len(piece), 0, -1) if self.pdf.get_string_width(piece[:n]) <= width), 1))
                    lines[-1].append((style, piece[:cut], self.pdf.get_string_width(piece[:cut])))
                    piece = piece[cut:]
                    lines.append([])
                    used = 0.0
        return [line for line in lines if line]

    def _write(self, lines: list[list[tuple[str, str, float]]], x: float, size: float, color: tuple[int, int, int]) -> None:
        for line in lines:
            at = x
            for style, text, wide in line:
                self._put(at, self.y, text, style, size, color)
                at += wide
            self.y += size * 0.3528 * 1.34

    def add(self, block: Block) -> None:
        if self._after_list and block.kind not in {"item", "heading"}:
            self.y += self.line * 0.35
        self._after_list = block.kind == "item"
        getattr(self, f"_add_{block.kind}")(block)

    def _add_heading(self, block: Block) -> None:
        size = self.size * {1: 1.3, 2: 1.2}.get(block.level, 1.06)
        lines = self._wrap([("B", re.sub(r"[*_`]", "", block.text))], _COLUMN, size)
        if self.y > _TOP:
            self.y += self.line * 0.45
        self._room(len(lines) * size * 0.3528 * 1.34 + self.line * 1.6)  # never alone at the bottom
        self._write(lines, self.x, size, _ACCENT)
        self.y += self.line * 0.2

    def _flow(self, runs: list[tuple[str, str]], indent: float = 0.0, color: tuple[int, int, int] = _INK) -> None:
        for line in self._wrap(runs, _COLUMN - indent, self.size):
            self._room(self.line)
            self._write([line], self.x + indent, self.size, color)

    def _add_text(self, block: Block) -> None:
        self._flow(_runs(block.text))
        self.y += self.line * 0.35

    def _add_item(self, block: Block) -> None:
        self._room(self.line)
        indent = 1.0 + block.level * 3.5
        self._put(self.x + indent, self.y, block.marker, "B", self.size, _ACCENT)
        self._flow(_runs(block.text), indent + (5.2 if len(block.marker) > 2 else 3.8))
        self.y += self.line * 0.12

    def _box(self, lines: list[list[tuple[str, str, float]]], size: float, bar: bool) -> None:
        height = len(lines) * size * 0.3528 * 1.34
        self._room(height + 2.4)
        self.pdf.set_fill_color(*_BOX)
        self.pdf.rect(self.x, self.y, _COLUMN, height + 2.4, "F")
        if bar:
            self.pdf.set_fill_color(*_ACCENT)
            self.pdf.rect(self.x, self.y, 0.8, height + 2.4, "F")
        self.y += 1.2
        self._write(lines, self.x + 2.8, size, _INK)
        self.y += 1.2 + self.line * 0.35

    def _add_definition(self, block: Block) -> None:
        self._box(self._wrap([("B", f"{block.term} "), ("", "– "), *_runs(block.text)], _COLUMN - 4.6, self.size), self.size, True)

    def _add_quote(self, block: Block) -> None:
        self._flow(_runs(block.text), 3.0, _MUTED)
        self.y += self.line * 0.35

    def _add_code(self, block: Block) -> None:
        size = self.size * 0.88
        self._font("M", size)
        lines = []
        for raw in block.lines:
            text = self._clean(raw, "mono") or " "
            while text:  # spaces matter here, so lines are cut, not wrapped at words
                cut = next((n for n in range(len(text), 0, -1) if self.pdf.get_string_width(text[:n]) <= _COLUMN - 5.4), 1)
                lines.append([("M", text[:cut], 0.0)])
                text = text[cut:]
        for start in range(0, len(lines), 40):
            self._box(lines[start : start + 40], size, False)


def make_pdf(title: str, blocks: list[Block]) -> bytes:
    """The largest type size that fits on one page."""
    for size in _SIZES:
        page = _Page(title, size)
        try:
            for block in blocks:
                page.add(block)
        except _TooLong:
            continue
        return bytes(page.pdf.output())
    raise ToolExecutionError(TOO_LONG)


# -- printable HTML, used only without the PDF library or a suitable font ----------------------


def make_html(title: str, blocks: list[Block]) -> bytes:
    def inline(text: str) -> str:
        tags = {"": "{}", "B": "<b>{}</b>", "M": "<code>{}</code>"}
        return "".join(tags[style].format(html.escape(part)) for style, part in _runs(text))

    body = []
    for block in blocks:
        if block.kind == "heading":
            body.append(f"<h{min(4, block.level + 1)}>{inline(block.text)}</h{min(4, block.level + 1)}>")
        elif block.kind == "code":
            body.append(f"<pre>{html.escape(chr(10).join(block.lines))}</pre>")
        elif block.kind == "item":
            body.append(f'<p class="item" style="margin-left:{block.level * 3.5 + 4}mm">{block.marker} {inline(block.text)}</p>')
        elif block.kind == "definition":
            body.append(f'<p class="definition"><b>{html.escape(block.term)}</b> – {inline(block.text)}</p>')
        else:
            body.append(f'<p class="{block.kind}">{inline(block.text)}</p>')
    style = (
        "@page{size:A4;margin:12mm}body{font:9.5pt/1.35 'Segoe UI',Arial,sans-serif;color:#1c2024}"
        "h1{font-size:17pt;margin:0 0 4mm;color:#2a6278;border-bottom:.5mm solid}h2,h3,h4{color:#2a6278;margin:2mm 0 1mm}"
        "main{columns:2;column-gap:7mm}p{margin:0 0 1.5mm}pre,.definition{background:#eef3f5;padding:1.2mm 2mm;break-inside:avoid}"
        "pre{font:8.5pt Consolas,monospace;white-space:pre-wrap}.definition{border-left:.8mm solid #2a6278}.quote{color:#69707a}"
    )
    page = (
        f'<!doctype html><html lang="pl"><head><meta charset="utf-8"><title>{html.escape(title)}</title><style>{style}</style>'
        f"</head><body><h1>{html.escape(title)}</h1><main>{''.join(body)}</main></body></html>"
    )
    return page.encode("utf-8")


# -- service ---------------------------------------------------------------------------------


def _picture(pdf: bytes) -> str | None:
    try:
        import pypdfium2
    except ImportError:
        return None
    document = pypdfium2.PdfDocument(pdf)
    try:
        image = document[0].render(scale=1.5).to_pil().quantize(32)
        output = io.BytesIO()
        image.save(output, "PNG", optimize=True)
    finally:
        document.close()
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


class StudyPdf:
    def __init__(
        self,
        markdown: MarkdownService,
        notes_dir: Path | None,
        default_folder: Path,
        protected: tuple[Path, ...],
        opener: Callable[[str], None] | None = None,
    ) -> None:
        self._markdown, self._notes_dir, self._default, self._protected = markdown, notes_dir, default_folder, protected
        self._opener = opener or (lambda path: os.startfile(path))  # type: ignore[attr-defined]
        self._lock = threading.Lock()
        self._saved: dict[str, Path] = {}

    def _note_files(self) -> list[Path]:
        try:
            return sorted(
                path for path in (self._notes_dir.iterdir() if self._notes_dir else ())
                if path.suffix.lower() in _NOTE_SUFFIXES and path.is_file() and not path.is_symlink()
            )[:100]  # fmt: skip
        except OSError:
            return []

    def sources(self, folder: str) -> dict[str, Any]:
        documents = self._markdown.list()["documents"]
        rows = [{"id": f"doc:{item['id']}", "name": item["title"], "kind": "Studio Markdown"} for item in documents[:100]]
        rows += [{"id": f"note:{path.name}", "name": path.stem, "kind": "Notatki robocze"} for path in self._note_files()]
        kind = "pdf" if pdf_available() else "html"
        return {
            "sources": rows, "format": kind, "folder": folder or str(self._default),
            "summary": f"Dokumenty i notatki do wyboru: {len(rows)}. Format zapisu: {kind.upper()}.",
        }  # fmt: skip

    def load(self, source: str) -> dict[str, Any]:
        kind, _, name = source.partition(":")
        if kind == "doc" and name.isdecimal():
            document = self._markdown.open(int(name))
            title, text = document["title"], document["content"]
        else:
            path = next((path for path in self._note_files() if kind == "note" and path.name == name), None)
            if path is None:
                raise ToolExecutionError("Nie ma takiego dokumentu ani notatki.")
            try:
                with path.open(encoding="utf-8", errors="replace") as file:
                    title, text = path.stem, file.read(MAX_CHARS + 1)
            except OSError as exc:
                raise ToolExecutionError("Nie udało się odczytać notatki.") from exc
        if looks_like_secret(text):
            raise ToolExecutionError("Ten tekst wygląda na zawierający hasło, klucz lub token, więc go nie wczytuję.")
        return {"title": title, "text": text[:MAX_CHARS], "cut": len(text) > MAX_CHARS, "summary": f"Wczytano: {title}."}

    @staticmethod
    def _build(title: str, text: str) -> tuple[bytes, str, int]:
        blocks = parse(text)
        if not blocks:
            raise ToolExecutionError("Wpisz albo wklej tekst.")
        title = " ".join(title.split())[:100]
        if blocks[0].kind == "heading" and blocks[0].level == 1 and (not title or title == blocks[0].text):
            title = re.sub(r"[*_`]", "", blocks.pop(0).text)[:100]
        title = title or "Karta powtórek"
        count = len(blocks)
        if pdf_available():
            return make_pdf(title, blocks), "pdf", count
        return make_html(title, blocks), "html", count

    def preview(self, title: str, text: str) -> dict[str, Any]:
        """The real page as a picture; nothing is saved."""
        data, kind, count = self._build(title, text)
        picture = _picture(data) if kind == "pdf" else None
        return {"format": kind, "image": picture, "blocks": count, "size": len(data), "summary": f"Podgląd gotowy, bloków: {count}."}

    def save(self, folder: str, title: str, text: str, name: str) -> dict[str, Any]:
        if folder and (problem := folder_problem(folder, self._protected)):
            raise ToolExecutionError(f"Folder z ustawień: {problem}.")
        target_folder = resolve_local(folder) if folder else self._default
        assert target_folder is not None
        data, kind, _count = self._build(title, text)
        stem = re.sub(r"\.(?:pdf|html)$", "", name.strip(), flags=re.IGNORECASE)
        stem = re.sub(r"\s+", " ", re.sub(r"[^\w .()–-]", "", stem or title)).strip(" .")[:80] or "karta-powtorek"
        if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem.split(".")[0]):
            stem = f"karta-{stem}"
        try:
            target_folder.mkdir(parents=True, exist_ok=True)
            for number in range(1, 100):
                path = target_folder / f"{stem}{f' ({number})' if number > 1 else ''}.{kind}"
                try:
                    with path.open("xb") as file:  # never replaces an existing file
                        file.write(data)
                    break
                except FileExistsError:
                    continue
            else:
                raise ToolExecutionError("W folderze jest już zbyt wiele kart o tej nazwie.")
        except OSError as exc:
            raise ToolExecutionError("Nie udało się zapisać karty.") from exc
        ref = uuid.uuid4().hex
        with self._lock:
            self._saved[ref] = path
        return {"ref": ref, "path": str(path), "format": kind, "summary": f"Zapisano {path.name}."}

    def open(self, ref: str, folder: bool) -> dict[str, Any]:
        """Opens only a card saved a moment ago, never a path from outside."""
        with self._lock:
            path = self._saved.get(ref)
        if path is None or not path.is_file():
            raise ToolExecutionError("Nie ma już tej karty. Zapisz ją ponownie.")
        try:
            self._opener(str(path.parent if folder else path))
        except OSError as exc:
            raise ToolExecutionError("System nie otworzył pliku. Sprawdź domyślny program dla PDF.") from exc
        return {"summary": "Otwarto folder." if folder else "Otwarto kartę."}
