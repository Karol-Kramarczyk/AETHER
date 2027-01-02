"""Screen region chosen by the user: overlay, R4 check of every window inside, one screenshot kept in memory."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from aether.computer.backend import ComputerBackend, Rect
from aether.tools.ui_automation import classify_sensitive_window
from aether.vision.capture import png_size
from aether.vision.models import ScreenCaptureResult

KEEP_SECONDS = 120.0
_OVERLAY = Path(__file__).with_name("region_overlay.py")
_OVERLAY_TIMEOUT_SECONDS = 35.0
# Lets the overlay disappear from the screen before the picture is taken.
_REPAINT_SECONDS = 0.2


class RegionBlockedError(PermissionError):
    """A sensitive window lies in the chosen area (R4)."""


class RegionUnavailableError(RuntimeError):
    """The overlay or the screenshot could not be made."""


def grab(rect: Rect) -> bytes:
    """One PNG of the given physical pixels."""
    import mss
    import mss.tools

    left, top, right, bottom = rect
    with mss.mss() as screen:
        shot = screen.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
        return mss.tools.to_png(shot.rgb, shot.size) or b""


class RegionPicker:
    def __init__(
        self,
        backend: ComputerBackend | None,
        *,
        on_blocked: Callable[[str], None] = lambda _reason: None,
        capture: Callable[[Rect], bytes] = grab,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._backend = backend
        self._on_blocked = on_blocked
        self._capture = capture
        self._clock = clock
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._held: dict[str, tuple[float, bytes]] = {}

    def cancel(self) -> None:
        """Kill-Switch: close the overlay and forget the pictures."""
        with self._lock:
            process, self._held = self._process, {}
        if process is not None:
            process.kill()

    def forget(self) -> None:
        with self._lock:
            self._held = {}

    def _choose(self) -> Rect | None:
        with self._lock:
            if self._process is not None:
                raise RegionUnavailableError("Zaznaczanie obszaru już trwa.")
            try:
                process = self._process = subprocess.Popen(
                    [sys.executable, "-I", "-X", "utf8", str(_OVERLAY)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                    encoding="utf-8", shell=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )  # fmt: skip
            except OSError as exc:
                raise RegionUnavailableError("Nie udało się otworzyć nakładki.") from exc
        try:
            output, _ = process.communicate(timeout=_OVERLAY_TIMEOUT_SECONDS)
            rect = json.loads(output)["rect"] if process.returncode == 0 else None
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            rect = None
        except (ValueError, KeyError) as exc:
            raise RegionUnavailableError("Nakładka nie zwróciła obszaru.") from exc
        finally:
            with self._lock:
                self._process = None
        return tuple(rect) if rect else None

    def _check(self, rect: Rect) -> None:
        """Also counts a sensitive window hidden behind another one: a see-through window cannot be told apart."""
        assert self._backend is not None
        left, top, right, bottom = rect
        for window in self._backend.windows():
            x1, y1, x2, y2 = window.rect
            overlaps = min(right, x2) > max(left, x1) and min(bottom, y2) > max(top, y1)
            if overlaps and classify_sensitive_window(
                window_title=window.title, process_name=window.process_name
            ).blocked:
                program = window.process_name.removesuffix(".exe") or "program"
                reason = (
                    f"Blokada R4: w zaznaczonym obszarze jest wrażliwe okno ({program}), także jeśli zasłania je inne. "
                    "Zminimalizuj je i spróbuj ponownie."
                )
                self._on_blocked(reason)
                raise RegionBlockedError(reason)

    def pick(self) -> dict[str, object] | None:
        """Let the user choose and return a reference to the picture; None when they cancelled."""
        if self._backend is None:
            raise RegionUnavailableError("Zaznaczanie obszaru działa tylko w Windows.")
        rect = self._choose()
        if rect is None:
            return None
        time.sleep(_REPAINT_SECONDS)
        self._check(rect)
        image = self._capture(rect)
        self._check(rect)  # something may have popped up in the meantime
        if not image:
            raise RegionUnavailableError("Nie udało się zrobić zrzutu tego obszaru.")
        ref = uuid.uuid4().hex
        with self._lock:
            self._held = {ref: (self._clock(), image)}
        width, height = png_size(image)
        return {"ref": ref, "width": width, "height": height}

    def _get(self, ref: str) -> bytes | None:
        with self._lock:
            self._held = {key: item for key, item in self._held.items() if self._clock() - item[0] < KEEP_SECONDS}
            return self._held[ref][1] if ref in self._held else None

    def picture(self, ref: str) -> ScreenCaptureResult:
        image = self._get(ref)
        if image is None:
            raise RegionUnavailableError("Zaznaczenie wygasło. Zaznacz obszar jeszcze raz.")
        width, height = png_size(image)
        return ScreenCaptureResult(
            captured=True, source="screen", engine="mss", mime_type="image/png", width=width, height=height,
            reason=None, image_bytes=image,
        )  # fmt: skip

    def capture_primary(self) -> ScreenCaptureResult:
        """Capture the primary desktop monitor directly in RAM after R4 sensitive-window check."""
        if self._backend is None:
            raise RegionUnavailableError("Zrzut ekranu działa tylko w Windows.")
        try:
            import mss
        except ImportError as exc:
            raise RegionUnavailableError("Brak biblioteki mss do wykonania zrzutu ekranu.") from exc
        with mss.mss() as screen:
            mon = screen.monitors[1] if len(screen.monitors) > 1 else screen.monitors[0]
            rect: Rect = (
                int(mon["left"]),
                int(mon["top"]),
                int(mon["left"] + mon["width"]),
                int(mon["top"] + mon["height"]),
            )
        self._check(rect)
        image = self._capture(rect)
        self._check(rect)
        if not image:
            raise RegionUnavailableError("Nie udało się wykonać zrzutu ekranu.")
        width, height = png_size(image)
        return ScreenCaptureResult(
            captured=True, source="screen", engine="mss", mime_type="image/png", width=width, height=height,
            reason=None, image_bytes=image,
        )  # fmt: skip
