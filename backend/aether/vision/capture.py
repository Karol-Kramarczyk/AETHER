"""On-demand screen capture adapter and strict PNG/JPEG upload validator (never records in background)."""

from __future__ import annotations

import base64
import binascii
import importlib.util
import io
import os
import struct
from typing import Protocol

from aether.vision.models import ScreenCaptureResult

MAX_UPLOADED_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB limit for user-provided screenshots
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"


class ScreenCaptureAdapter(Protocol):
    """Contract for strictly on-demand single-frame screen capture."""

    @property
    def engine_name(self) -> str: ...

    def is_available(self) -> bool: ...

    def availability_reason(self) -> str | None: ...

    def capture_screen(self) -> ScreenCaptureResult: ...


def png_size(image: bytes) -> tuple[int, int]:
    width, height = struct.unpack(">II", image[16:24])
    return width, height


def decode_uploaded_image(image_base64: str) -> ScreenCaptureResult:
    """Validate and decode a user-provided PNG or JPEG base64 screenshot safely."""
    raw_str = image_base64.strip()
    if not raw_str:
        raise ValueError("Przekazane dane obrazu (image_base64) są puste.")

    if raw_str.startswith("data:"):
        comma_idx = raw_str.find(",")
        if comma_idx == -1:
            raise ValueError("Nieprawidłowy format data URI dla obrazu.")
        header = raw_str[:comma_idx].lower()
        if "image/png" not in header and "image/jpeg" not in header and "image/jpg" not in header:
            raise ValueError("Obsługiwane są wyłącznie obrazy PNG oraz JPEG.")
        raw_str = raw_str[comma_idx + 1 :].strip()

    try:
        image_bytes = base64.b64decode(raw_str, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Nieprawidłowe kodowanie base64 przesłanego obrazu.") from exc

    if not image_bytes:
        raise ValueError("Zdekodowany obraz jest pusty.")
    if len(image_bytes) > MAX_UPLOADED_IMAGE_BYTES:
        raise ValueError("Przesłany obraz przekracza limit rozmiaru 10 MB.")

    width: int | None = None
    height: int | None = None
    mime_type: str

    if image_bytes.startswith(_PNG_SIGNATURE):
        mime_type = "image/png"
        if len(image_bytes) >= 24 and image_bytes[12:16] == b"IHDR":
            width, height = struct.unpack(">II", image_bytes[16:24])
    elif image_bytes.startswith(_JPEG_SIGNATURE):
        mime_type = "image/jpeg"
    else:
        raise ValueError("Nieobsługiwany format obrazu — dozwolone są wyłącznie pliki PNG i JPEG.")

    return ScreenCaptureResult(
        captured=True,
        source="uploaded_image",
        engine="user_upload",
        mime_type=mime_type,
        width=width,
        height=height,
        reason=None,
        image_bytes=image_bytes,
    )


class LocalScreenCapture:
    """Lazy, strictly on-demand single-frame capture with safe headless fallback."""

    def _has_display(self) -> bool:
        if os.name == "nt":
            return True
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    def _detect_backend(self) -> tuple[str, bool, str | None]:
        if not self._has_display():
            return (
                "headless",
                False,
                "Brak aktywnego środowiska graficznego (DISPLAY/Wayland) — zrzut ekranu OS jest niedostępny; możesz przesłać obraz PNG/JPEG ręcznie.",
            )
        if importlib.util.find_spec("mss") is not None:
            return "mss", True, None
        if importlib.util.find_spec("PIL") is not None:
            return "pillow-imagegrab", True, None
        return (
            "unavailable",
            False,
            "Brak zainstalowanej biblioteki zrzutów ekranu (mss/Pillow) — możesz przesłać obraz PNG/JPEG ręcznie.",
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

    def capture_screen(self, target: str = "screen") -> ScreenCaptureResult:
        """Capture a single screenshot (primary monitor or active window) strictly on explicit demand."""
        backend, available, reason = self._detect_backend()
        if not available:
            return ScreenCaptureResult(
                captured=False,
                source="unavailable",
                engine=backend,
                reason=reason,
                image_bytes=None,
            )

        if backend == "mss":
            try:
                import mss  # type: ignore[import-not-found]
                import mss.tools  # type: ignore[import-not-found]

                with mss.mss() as sct:
                    region: dict[str, int] | None = None
                    if target == "active_window" and os.name == "nt":
                        try:
                            import ctypes
                            from ctypes import wintypes

                            from aether.vision.foreground import find_user_window

                            window = find_user_window()
                            hwnd = window.hwnd if window is not None else 0
                            if hwnd:
                                rect = wintypes.RECT()
                                if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                                    w = rect.right - rect.left
                                    h = rect.bottom - rect.top
                                    if w >= 64 and h >= 64:
                                        region = {
                                            "left": int(rect.left),
                                            "top": int(rect.top),
                                            "width": int(w),
                                            "height": int(h),
                                        }
                        except Exception:
                            region = None
                    monitor = region or (sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0])
                    raw = sct.grab(monitor)
                    png_bytes = mss.tools.to_png(raw.rgb, raw.size)
                    return ScreenCaptureResult(
                        captured=True,
                        source="screen",
                        engine="mss",
                        mime_type="image/png",
                        width=raw.width,
                        height=raw.height,
                        image_bytes=png_bytes,
                    )
            except Exception as exc:
                return ScreenCaptureResult(
                    captured=False,
                    source="unavailable",
                    engine="mss",
                    reason=f"Nie udało się wykonać zrzutu ekranu (mss): {exc}",
                    image_bytes=None,
                )

        if backend == "pillow-imagegrab":
            try:
                from PIL import ImageGrab  # type: ignore[import-not-found]

                img = ImageGrab.grab()
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return ScreenCaptureResult(
                    captured=True,
                    source="screen",
                    engine="pillow-imagegrab",
                    mime_type="image/png",
                    width=img.width,
                    height=img.height,
                    image_bytes=buf.getvalue(),
                )
            except Exception as exc:
                return ScreenCaptureResult(
                    captured=False,
                    source="unavailable",
                    engine="pillow-imagegrab",
                    reason=f"Nie udało się wykonać zrzutu ekranu (Pillow): {exc}",
                    image_bytes=None,
                )

        return ScreenCaptureResult(
            captured=False,
            source="unavailable",
            engine=backend,
            reason=reason or "Zrzut ekranu jest niedostępny.",
            image_bytes=None,
        )
