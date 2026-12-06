"""Local OCR interface and lazy optional pytesseract/easyocr adapter."""

from __future__ import annotations

import importlib.util
import io
import shutil
from typing import Protocol

from aether.vision.models import OCRResult


class OCREngine(Protocol):
    """Contract for local optical character recognition engines."""

    @property
    def engine_name(self) -> str: ...

    def is_available(self) -> bool: ...

    def availability_reason(self) -> str | None: ...

    def extract_text(self, image_bytes: bytes, *, mime_type: str = "image/png") -> OCRResult: ...


class LocalOCREngine:
    """Lazy local OCR adapter probing optional pytesseract+tesseract or easyocr."""

    def _detect_backend(self) -> tuple[str, bool, str | None]:
        has_pytesseract = importlib.util.find_spec("pytesseract") is not None
        has_pil = importlib.util.find_spec("PIL") is not None
        has_tesseract_bin = shutil.which("tesseract") is not None
        if has_pytesseract and has_pil and has_tesseract_bin:
            return "pytesseract", True, None

        if importlib.util.find_spec("easyocr") is not None:
            return "easyocr", True, None

        return (
            "unavailable",
            False,
            "Brak lokalnego silnika OCR (pytesseract + Tesseract lub easyocr) — odczyt tekstu z obrazu wymaga opcjonalnego pakietu OCR.",
        )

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

                with Image.open(io.BytesIO(image_bytes)) as img:
                    text = str(pytesseract.image_to_string(img, lang="pol+eng")).strip()
                return OCRResult(
                    text=text,
                    confidence=0.75 if text else 0.0,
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
