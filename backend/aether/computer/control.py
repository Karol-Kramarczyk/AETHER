"""Runs guarded input: the safety rules are checked again before every single mouse or key event."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from aether.computer.backend import ComputerBackend, Window
from aether.computer.safety import KEY_CODES, is_own, window_problem
from aether.tools.models import ToolExecutionError, ToolScopeViolationError
from aether.tools.ui_automation import WindowInfo as NamedWindow
from aether.tools.ui_automation import matches_ui_window

INPUT_TOOLS = frozenset({"computer.mouse", "computer.type_text", "computer.hotkey"})
FAILSAFE_REASON = "Awaryjne zatrzymanie: kursor w rogu ekranu."
CORNER_PX = 3
_TOLERANCE_PX = 8
_POLL_SECONDS = 0.015
_DESKTOP_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})


class ComputerBlocked(ToolScopeViolationError):
    """A hard R4 rule stopped the action; the task must not continue."""


class ComputerStopped(ToolExecutionError):
    """The user stopped the action (Kill-Switch, screen corner, cancel or their own mouse)."""


class ComputerControl:
    """Shared entry point for the computer tools, the Kill-Switch and the screen-corner failsafe."""

    def __init__(self, backend: ComputerBackend, *, files_root: Callable[[], Path | None] = lambda: None) -> None:
        self.backend = backend
        self.files_root = files_root
        self.on_failsafe: Callable[[str], object] = lambda _reason: None
        self.on_blocked: Callable[[str], object] = lambda _reason: None
        self._epoch = 0
        # Epoch ended by the screen corner; whoever notices the stop first gives the right reason.
        self._corner_epoch = -1
        self._targets: dict[str, int] = {}

    def emergency_stop(self) -> None:
        """Interrupt whatever is being executed and let go of every held key and button."""
        self._epoch += 1
        self.backend.release_all()

    def corners(self) -> list[tuple[int, int]]:
        return [
            (x, y)
            for left, top, right, bottom in self.backend.monitors()
            for x in (left, right - 1)
            for y in (top, bottom - 1)
        ]

    def in_corner(self, point: tuple[int, int]) -> bool:
        return any(abs(point[0] - x) <= CORNER_PX and abs(point[1] - y) <= CORNER_PX for x, y in self.corners())

    def on_screen(self, x: int, y: int) -> bool:
        return any(left <= x < right and top <= y < bottom for left, top, right, bottom in self.backend.monitors())

    def failsafe(self) -> None:
        self._corner_epoch = self._epoch
        self.emergency_stop()
        self.on_failsafe(FAILSAFE_REASON)

    @contextmanager
    def guard_task(self, tool_names: Iterable[str]) -> Iterator[None]:
        """Watch the screen corners for the whole task, also between its steps."""
        if not INPUT_TOOLS.intersection(tool_names):
            yield
            return
        done = threading.Event()

        def watch() -> None:
            while not done.wait(_POLL_SECONDS):
                if self.in_corner(self.backend.cursor()):
                    self.failsafe()
                    return

        threading.Thread(target=watch, name="aether-failsafe", daemon=True).start()
        try:
            yield
        finally:
            done.set()

    # -- windows -----------------------------------------------------------------------------

    def find_window(self, name: str, *, wait: float = 0.0) -> Window | None:
        """Best match by Polish/English app name or title; waits for an app that is still starting."""
        deadline = time.monotonic() + wait
        while True:
            best: tuple[int, Window] | None = None
            for window in self.backend.windows():
                if window.class_name in _DESKTOP_CLASSES or is_own(window):
                    continue
                named = NamedWindow(title=window.title, process_name=window.process_name)
                matched, score = matches_ui_window(named, window_title=name)
                if matched and (best is None or score > best[0]):
                    best = (score, window)
            if best is not None:
                return best[1]
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.1)

    def remember_target(self, key: str, window: Window | None) -> None:
        """Note which window the user is about to approve, so a later switch is noticed."""
        if len(self._targets) > 50:
            self._targets.clear()
        if window is None:
            self._targets.pop(key, None)
        else:
            self._targets[key] = window.hwnd

    def approved_target(self, key: str) -> int | None:
        return self._targets.pop(key, None)

    def focus(self, window: Window) -> None:
        """Bring a window to the front and confirm that Windows really did it."""
        self.refuse(window)
        self.backend.focus(window.hwnd)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            active = self.backend.active_window()
            if active is not None and active.hwnd == window.hwnd:
                return
            time.sleep(0.02)
        raise ToolExecutionError(f"Windows nie pozwolił aktywować okna „{window.title}”.")

    def refuse(self, window: Window | None) -> None:
        if problem := window_problem(window):
            reason = f"Zablokowano (R4): {problem}"
            self.on_blocked(reason)
            raise ComputerBlocked(reason)

    @contextmanager
    def run(self) -> Iterator[Run]:
        """One tool call; always releases keys and buttons at the end."""
        action = Run(self, self._epoch)
        try:
            yield action
        finally:
            self.backend.release_all()


class Run:
    """Atomic input events of one tool call, each preceded by the full set of checks."""

    def __init__(self, control: ComputerControl, epoch: int) -> None:
        self._control = control
        self._backend = control.backend
        self._epoch = epoch
        self._window: Window | None = None

    def _alive(self) -> tuple[int, int]:
        if self._control._epoch != self._epoch:
            corner = self._control._corner_epoch == self._epoch
            raise ComputerStopped(FAILSAFE_REASON if corner else "Działanie zostało zatrzymane.")
        cursor = self._backend.cursor()
        if self._control.in_corner(cursor):
            self._control.failsafe()
            raise ComputerStopped(FAILSAFE_REASON)
        return cursor

    def pause(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while True:
            self._alive()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(_POLL_SECONDS, remaining))

    # -- keyboard ----------------------------------------------------------------------------

    def target(self, name: str | None, approved: int | None) -> Window:
        """Activate the window that will receive the keys."""
        self._alive()
        window = self._control.find_window(name, wait=6.0) if name else self._backend.user_window()
        if window is None:
            raise ToolExecutionError(f"Nie znaleziono okna „{name}”." if name else "Brak aktywnego okna.")
        if name is None and approved is not None and window.hwnd != approved:
            raise ComputerStopped("Aktywne okno zmieniło się od chwili zgody — nic nie wpisano.")
        active = self._backend.active_window()
        if active is None or active.hwnd != window.hwnd:
            self._control.focus(window)
        else:
            self._control.refuse(window)
        self._window = window
        self.pause(0.05)
        return window

    def _check_keyboard(self) -> None:
        self._alive()
        active = self._backend.active_window()
        self._control.refuse(active)
        assert active is not None
        if is_own(active):
            raise ComputerBlocked("AETHER nie wysyła klawiszy do własnego okna.")
        if self._window is not None and active.hwnd != self._window.hwnd:
            raise ComputerStopped("Aktywne okno zmieniło się w trakcie działania — przerwano.")

    def shortcut(self, keys: list[str], *, everywhere: bool = False) -> None:
        """Press the keys together. ``everywhere`` is for desktop-wide shortcuts such as Win+D."""
        codes = [KEY_CODES[key] for key in keys]
        for code in codes:
            if everywhere:
                self._alive()
            else:
                self._check_keyboard()
            self._backend.key(code, True)
        for code in reversed(codes):
            self._backend.key(code, False)

    def tap_media(self, code: int) -> None:
        """Media keys go to the player, never to a window."""
        self._alive()
        self._backend.key(code, True)
        self._backend.key(code, False)

    def paste(self, text: str) -> None:
        """Paste through the clipboard and give the previous content back."""
        previous = self._backend.clipboard()
        if not previous.restorable:
            # An image or files are on the clipboard: type instead of destroying them.
            for start in range(0, len(text), 16):
                self._check_keyboard()
                self._backend.type_unicode(text[start : start + 16])
            return
        self._check_keyboard()
        self._backend.set_clipboard(text)
        try:
            self.shortcut(["ctrl", "v"])
            self.pause(0.3)  # the application reads the clipboard after the keys arrive
        finally:
            if self._backend.clipboard().text == text:
                self._backend.set_clipboard(previous.text or "")

    # -- mouse -------------------------------------------------------------------------------

    def _check_point(self, x: int, y: int) -> None:
        self._alive()
        active = self._backend.active_window()
        if active is not None:
            self._control.refuse(active)
        under = self._backend.window_at(x, y)
        self._control.refuse(under)
        if under is not None and is_own(under):
            raise ComputerBlocked("AETHER nie klika we własne okno, bo mógłby sam zatwierdzić zgodę.")

    def _check_not_moved(self, x: int, y: int) -> None:
        now = self._backend.cursor()
        if abs(now[0] - x) > _TOLERANCE_PX or abs(now[1] - y) > _TOLERANCE_PX:
            raise ComputerStopped("Mysz została poruszona ręcznie — działanie przerwano.")

    def move(self, x: int, y: int) -> None:
        self._check_point(x, y)
        self._backend.move(x, y)

    def click(self, x: int, y: int, *, button: str = "left", times: int = 1) -> None:
        self.move(x, y)
        self.pause(0.04)
        for _ in range(times):
            self._check_point(x, y)
            self._check_not_moved(x, y)
            self._backend.button(button, True)
            self._backend.button(button, False)

    def drag(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        self.move(*start)
        self.pause(0.04)
        self._check_point(*start)
        self._backend.button("left", True)
        steps, at = 20, start
        for step in range(1, steps + 1):
            self._check_not_moved(*at)
            at = tuple(round(a + (b - a) * step / steps) for a, b in zip(start, end, strict=True))  # type: ignore[assignment]
            self.move(*at)
            self.pause(0.015)
        self._check_point(*end)
        self._backend.button("left", False)

    def scroll(self, x: int, y: int, notches: int) -> None:
        self.move(x, y)
        for _ in range(abs(notches)):
            self._check_point(x, y)
            self._backend.wheel(120 if notches > 0 else -120)
            self.pause(0.02)
