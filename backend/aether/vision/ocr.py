"""Local OCR interface and lazy optional pytesseract/easyocr adapter."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from aether.vision.models import OCRResult


_PREFERRED_LANGUAGES: tuple[str, ...] = ("pol", "eng")
_OCR_TIMEOUT_SECONDS = 25


def find_tesseract() -> str | None:
    """Locate tesseract.exe on PATH or in the standard Windows install folders."""
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    if os.name != "nt":
        return None
    roots = (
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
    )
    for root in roots:
        candidate = Path(root) / "Tesseract-OCR" / "tesseract.exe"
        if root and candidate.is_file():
            return str(candidate)
    return None


@lru_cache(maxsize=4)
def installed_languages(executable: str) -> tuple[str, ...]:
    """Return language packs known to this Tesseract installation."""
    try:
        completed = subprocess.run(
            [executable, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    lines = (completed.stdout or completed.stderr or "").splitlines()
    return tuple(line.strip() for line in lines[1:] if line.strip())


class OCREngine(Protocol):
    """Contract for local optical character recognition engines."""

    @property
    def engine_name(self) -> str: ...

    def is_available(self) -> bool: ...

    def availability_reason(self) -> str | None: ...

    def extract_text(self, image_bytes: bytes, *, mime_type: str = "image/png") -> OCRResult: ...


def _join_words(data: dict[str, list]) -> tuple[str, float]:
    """Rebuild lines from Tesseract word boxes and return the mean word confidence (0..1)."""
    lines: dict[tuple[int, int, int], list[str]] = {}
    scores: list[float] = []
    for index, raw in enumerate(data.get("text", [])):
        word = str(raw).strip()
        if not word:
            continue
        key = (int(data["block_num"][index]), int(data["par_num"][index]), int(data["line_num"][index]))
        lines.setdefault(key, []).append(word)
        score = float(data["conf"][index])
        if score >= 0:
            scores.append(score / 100.0)
    text = "\n".join(" ".join(words) for words in lines.values())
    return text, (sum(scores) / len(scores) if scores else 0.0)


class LocalOCREngine:
    """Lazy local OCR adapter probing optional pytesseract+tesseract or easyocr."""

    def _detect_backend(self) -> tuple[str, bool, str | None]:
        has_pytesseract = importlib.util.find_spec("pytesseract") is not None
        has_pil = importlib.util.find_spec("PIL") is not None
        executable = find_tesseract()
        if has_pytesseract and has_pil and executable:
            if self._languages(executable):
                return "pytesseract", True, None
            return "pytesseract", False, "Tesseract nie ma pakietu językowego polskiego (pol) ani angielskiego (eng)."

        if importlib.util.find_spec("easyocr") is not None:
            return "easyocr", True, None

        return (
            "unavailable",
            False,
            "Brak lokalnego silnika OCR (pytesseract + Tesseract lub easyocr) — odczyt tekstu z obrazu wymaga opcjonalnego pakietu OCR.",
        )

    @staticmethod
    def _languages(executable: str) -> str:
        available = installed_languages(executable)
        return "+".join(lang for lang in _PREFERRED_LANGUAGES if lang in available)

    @property
    def engine_name(self) -> str:
        name, _, _ = self._detect_backend()
        return name

    def is_available(self) -> bool:
        _, available, _ = self._detect_backend()
        return available

    def availability_reason(self) -> str | None:
        _, _, reason = self._detect_backend()
        return reason

    def extract_text(self, image_bytes: bytes, *, mime_type: str = "image/png") -> OCRResult:
        backend, available, reason = self._detect_backend()
        if not available or not image_bytes:
            return OCRResult(
                text="",
                confidence=0.0,
                engine=backend,
                available=False,
                reason=reason or "Brak danych obrazu do OCR.",
            )

        if backend == "pytesseract":
            try:
                import pytesseract  # type: ignore[import-not-found]
                from PIL import Image  # type: ignore[import-not-found]

                executable = find_tesseract() or "tesseract"
                pytesseract.pytesseract.tesseract_cmd = executable
                with Image.open(io.BytesIO(image_bytes)) as img:
                    data = pytesseract.image_to_data(
                        img.convert("RGB"),
                        lang=self._languages(executable),
                        output_type=pytesseract.Output.DICT,
                        timeout=_OCR_TIMEOUT_SECONDS,
                    )
                text, confidence = _join_words(data)
                return OCRResult(
                    text=text,
                    confidence=confidence,
                    engine="pytesseract",
                    available=True,
                )
            except Exception as exc:
                return OCRResult(
                    text="",
                    confidence=0.0,
                    engine="pytesseract",
                    available=False,
                    reason=f"Błąd odczytu OCR (pytesseract): {exc}",
                )

        if backend == "easyocr":
            try:
                import easyocr  # type: ignore[import-not-found]

                reader = easyocr.Reader(["pl", "en"], gpu=False)
                results = reader.readtext(image_bytes)
                lines = [str(item[1]).strip() for item in results if len(item) >= 2 and str(item[1]).strip()]
                confs = [float(item[2]) for item in results if len(item) >= 3 and isinstance(item[2], (int, float))]
                avg_conf = sum(confs) / len(confs) if confs else 0.0
                return OCRResult(
                    text="\n".join(lines),
                    confidence=max(0.0, min(1.0, avg_conf)),
                    engine="easyocr",
                    available=True,
                )
            except Exception as exc:
                return OCRResult(
                    text="",
                    confidence=0.0,
                    engine="easyocr",
                    available=False,
                    reason=f"Błąd odczytu OCR (easyocr): {exc}",
                )

        return OCRResult(
            text="",
            confidence=0.0,
            engine=backend,
            available=False,
            reason=reason,
        )
