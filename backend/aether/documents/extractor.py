"""Safe, local text extraction from documents the user explicitly handed to AETHER.

The caller supplies file *contents* (never a path), so this module cannot be used to read
arbitrary files. Nothing from the document is executed; PDF/DOCX parsing runs in a separate,
isolated Python process with a hard time limit.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from aether.tools.path_security import is_secret_file

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_EXTRACTED_CHARS = 60_000
_MAX_UNPACKED_DOCX_BYTES = 80 * 1024 * 1024
_WORKER_TIMEOUT_SECONDS = 35

CODE_EXTENSIONS = frozenset(
    {".py", ".js", ".jsx", ".ts", ".tsx", ".rs", ".cpp", ".cc", ".c", ".h", ".hpp", ".html", ".css", ".sql"}
)
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
TEXT_EXTENSIONS = frozenset({".txt", ".md", ".csv", ".json", ".log"}) | CODE_EXTENSIONS
BINARY_EXTENSIONS = frozenset({".pdf", ".docx"})
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | BINARY_EXTENSIONS

MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_SIDE = 2560

_SECRET_NAME_RE = re.compile(
    r"(?:^|[\W_])(?:credentials?|secrets?|passwords?|passwd|has[lł]a|tokens?|"
    r"api[\W_]?keys?|private[\W_]?key|service[\W_]?account|cookies?|recovery[\W_]?codes?)(?:$|[\W_])",
    re.IGNORECASE,
)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")


class DocumentError(ValueError):
    """The document cannot be read; the message is safe to show to the user."""


class SensitiveDocumentError(PermissionError):
    """The document looks like a secret store and is refused outright."""


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    filename: str
    text: str
    truncated: bool


def sanitize_filename(raw: str) -> str:
    """Keep only the final path component without control characters."""
    name = PurePosixPath(PureWindowsPath(raw).name).name
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    if not name:
        raise DocumentError("Plik nie ma poprawnej nazwy.")
    return name[:160]


def assert_not_secret(filename: str) -> None:
    if is_secret_file(Path(filename)) or _SECRET_NAME_RE.search(Path(filename).stem):
        raise SensitiveDocumentError(
            f"Plik „{filename}” wygląda na magazyn haseł, kluczy lub tokenów — AETHER go nie odczyta."
        )


def _decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:4096]:
        raise DocumentError("To nie jest plik tekstowy (zawiera dane binarne).")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1250", errors="replace")


def _check_binary_container(data: bytes, extension: str) -> None:
    if extension == ".pdf":
        if b"%PDF-" not in data[:1024]:
            raise DocumentError("Plik ma rozszerzenie .pdf, ale nie jest dokumentem PDF.")
        return
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            unpacked = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise DocumentError("Plik ma rozszerzenie .docx, ale nie jest dokumentem Word.") from exc
    if "word/document.xml" not in names:
        raise DocumentError("Plik ma rozszerzenie .docx, ale nie jest dokumentem Word.")
    if unpacked > _MAX_UNPACKED_DOCX_BYTES:
        raise DocumentError("Dokument po rozpakowaniu jest zbyt duży.")


def _convert_in_subprocess(data: bytes, extension: str) -> str:
    worker = Path(__file__).with_name("worker.py")
    try:
        completed = subprocess.run(
            [sys.executable, "-I", str(worker), extension],
            input=data,
            capture_output=True,
            timeout=_WORKER_TIMEOUT_SECONDS,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentError("Odczyt dokumentu trwał zbyt długo i został przerwany.") from exc
    except OSError as exc:
        raise DocumentError("Nie udało się uruchomić modułu odczytu dokumentów.") from exc
    try:
        payload = json.loads(completed.stdout.decode("utf-8").strip().splitlines()[-1])
    except (IndexError, ValueError, UnicodeDecodeError) as exc:
        raise DocumentError("Moduł odczytu dokumentów zakończył się błędem.") from exc
    if payload.get("error") == "missing":
        raise DocumentError(
            "Odczyt PDF i DOCX wymaga pakietu: pip install \"markitdown[pdf,docx]\" w backend\\.venv."
        )
    if payload.get("error"):
        raise DocumentError("Nie udało się odczytać dokumentu (może być uszkodzony lub zaszyfrowany hasłem).")
    return str(payload.get("text") or "")


def extract_document(filename: str, data: bytes) -> ExtractedDocument:
    """Validate and convert a document to plain text/Markdown."""
    name = sanitize_filename(filename)
    assert_not_secret(name)
    extension = Path(name).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentError(
            f"Nieobsługiwany typ pliku. Obsługiwane: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        )
    if not data:
        raise DocumentError("Plik jest pusty.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentError("Plik przekracza limit 10 MB.")

    if extension in TEXT_EXTENSIONS:
        text = _decode_text(data)
    else:
        _check_binary_container(data, extension)
        text = _convert_in_subprocess(data, extension)

    if _PRIVATE_KEY_RE.search(text):
        raise SensitiveDocumentError("Dokument zawiera klucz prywatny — AETHER go nie odczyta.")
    text = re.sub(r"!\[[^\]]*\]\(data:[^)]*\)", "", text).replace("\x00", "").strip()
    if not text:
        raise DocumentError("Dokument nie zawiera tekstu (np. jest to skan bez warstwy tekstowej).")
    return ExtractedDocument(name, text[:MAX_EXTRACTED_CHARS], len(text) > MAX_EXTRACTED_CHARS)


@dataclass(frozen=True, slots=True)
class DroppedImage:
    filename: str
    png: bytes
    width: int
    height: int


def read_image(filename: str, data: bytes) -> DroppedImage:
    """Decode a dropped picture and write it again as PNG in memory, without EXIF (place, device) and extra data."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    name = Path(filename.replace("\\", "/")).name
    assert_not_secret(name)
    if Path(name).suffix.lower() not in IMAGE_EXTENSIONS:
        raise DocumentError(f"Obsługiwane obrazy: {', '.join(sorted(IMAGE_EXTENSIONS))}.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentError("Obraz przekracza limit 10 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as opened:
            if opened.width * opened.height > MAX_IMAGE_PIXELS:
                raise DocumentError("Obraz ma za dużą rozdzielczość (limit 40 megapikseli).")
            picture = ImageOps.exif_transpose(opened).convert("RGB")
    except DocumentError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise DocumentError("Nie udało się odczytać obrazu.") from exc
    picture.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    output = io.BytesIO()
    picture.save(output, "PNG")
    return DroppedImage(name, output.getvalue(), picture.width, picture.height)
