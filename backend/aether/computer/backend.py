"""The only place that touches the real mouse, keyboard, clipboard and windows.

Everything above it works against the ``ComputerBackend`` protocol, so tests use a fake desktop.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from aether.vision.foreground import _SHELL_CLASSES, WindowInfo, _read_window, find_user_window

Rect = tuple[int, int, int, int]
WindowState = Literal["normal", "maximized", "minimized"]


@dataclass(frozen=True, slots=True)
class Window:
    """A top-level window. ``elevated`` is also True when Windows refuses to tell."""

    hwnd: int
    title: str = ""
    process_name: str = ""
    class_name: str = ""
    elevated: bool = False
    rect: Rect = (0, 0, 800, 600)
    pid: int = 0


@dataclass(frozen=True, slots=True)
class AppWindow:
    """An ordinary program window and how it is shown."""

    window: Window
    state: WindowState = "normal"


@dataclass(frozen=True, slots=True)
class Clipboard:
    """``restorable`` is False when it holds an image or files, which must not be overwritten."""

    text: str | None
    restorable: bool = True


class ComputerBackend(Protocol):
    def monitors(self) -> list[Rect]: ...

    def cursor(self) -> tuple[int, int]: ...

    def active_window(self) -> Window | None: ...

    def user_window(self) -> Window | None:
        """The active window, or the one right under AETHER when AETHER is active."""

    def window_at(self, x: int, y: int) -> Window | None: ...

    def windows(self) -> list[Window]: ...

    def focus(self, hwnd: int) -> None: ...

    def minimize(self, hwnd: int) -> bool: ...

    def move(self, x: int, y: int) -> None: ...

    def button(self, name: str, down: bool) -> None: ...

    def wheel(self, amount: int) -> None: ...

    def key(self, code: int, down: bool) -> None: ...

    def type_unicode(self, text: str) -> None: ...

    def clipboard(self) -> Clipboard: ...

    def set_clipboard(self, text: str) -> None: ...

    def clipboard_sequence(self) -> int:
        """Changes whenever anything is copied; reading it does not touch the content."""

    def clipboard_owner(self) -> Window | None: ...

    def clipboard_private(self) -> bool:
        """The source program asked clipboard histories to ignore the content."""

    def app_windows(self) -> list[AppWindow]: ...

    def place(self, hwnd: int, rect: Rect, state: WindowState) -> None: ...

    def open_url(self, url: str) -> None: ...

    def release_all(self) -> None: ...


_INPUT_MOUSE, _INPUT_KEYBOARD = 0, 1
_KEYEVENTF_EXTENDED, _KEYEVENTF_KEYUP, _KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
_MOUSEEVENTF_WHEEL = 0x0800
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010)}
# Arrows, navigation block, Win and media keys carry the "extended" flag.
_EXTENDED_KEYS = frozenset({*range(0x21, 0x29), 0x2D, 0x2E, 0x5B, *range(0xAD, 0xB4)})
_SW_RESTORE, _SW_MINIMIZE, _SW_MAXIMIZE, _SW_SHOWNOACTIVATE = 9, 6, 3, 4
_SWP_QUIET = 0x4 | 0x10 | 0x4000  # keep the order, do not activate, do not wait for the program
_GWL_EXSTYLE, _WS_EX_TOOLWINDOW = -20, 0x80
_GA_ROOT = 2
_CF_UNICODETEXT = 13
_PRIVATE_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
_PER_MONITOR_AWARE_V2 = -4
_TOKEN_QUERY, _TOKEN_ELEVATION = 0x0008, 20
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def browser_dry_run() -> bool:
    """Automated runs go through the whole path, but no tab opens on the user's screen."""
    return "PYTEST_CURRENT_TEST" in os.environ or os.environ.get("AETHER_BROWSER_DRY_RUN") == "1"


class Win32Backend:
    """Win32 implementation. Coordinates are physical screen pixels."""

    def __init__(self) -> None:
        self._held_keys: set[int] = set()
        self._held_buttons: set[str] = set()

    @staticmethod
    def _user32() -> Any:
        """user32 with physical coordinates for this thread; tests replace it to stay off the real desktop."""
        import ctypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(_PER_MONITOR_AWARE_V2))
        except AttributeError:
            pass
        return user32

    @staticmethod
    def available() -> bool:
        return os.name == "nt"

    # -- reading -----------------------------------------------------------------------------

    def monitors(self) -> list[Rect]:
        import ctypes
        from ctypes import wintypes

        user32 = self._user32()
        found: list[Rect] = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
        )

        def collect(_monitor: Any, _dc: Any, rect: Any, _data: Any) -> bool:
            r = rect.contents
            found.append((r.left, r.top, r.right, r.bottom))
            return True

        user32.EnumDisplayMonitors(None, None, callback_type(collect), 0)
        return found

    def cursor(self) -> tuple[int, int]:
        import ctypes
        from ctypes import wintypes

        point = wintypes.POINT()
        self._user32().GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    @staticmethod
    def _elevated(user32: Any, hwnd: int) -> bool:
        import ctypes
        from ctypes import wintypes

        kernel32, advapi32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
        kernel32.OpenProcess.restype = wintypes.HANDLE
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        process = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not process:
            return True
        token = wintypes.HANDLE()
        try:
            if not advapi32.OpenProcessToken(wintypes.HANDLE(process), _TOKEN_QUERY, ctypes.byref(token)):
                return True
            value, size = wintypes.DWORD(1), wintypes.DWORD()
            ok = advapi32.GetTokenInformation(
                token, _TOKEN_ELEVATION, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)
            )
            return not ok or bool(value.value)
        finally:
            if token:
                kernel32.CloseHandle(token)
            kernel32.CloseHandle(wintypes.HANDLE(process))

    def _window(self, hwnd: int | None, info: WindowInfo | None = None) -> Window | None:
        if not hwnd:
            return None
        import ctypes
        from ctypes import wintypes

        user32 = self._user32()
        info = info or _read_window(int(hwnd))
        rect = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return Window(
            hwnd=int(hwnd),
            title=info.title or "",
            process_name=info.process_name or "",
            class_name=info.class_name,
            elevated=self._elevated(user32, int(hwnd)),
            rect=(rect.left, rect.top, rect.right, rect.bottom),
            pid=int(pid.value),
        )

    def active_window(self) -> Window | None:
        from ctypes import wintypes

        user32 = self._user32()
        user32.GetForegroundWindow.restype = wintypes.HWND
        return self._window(user32.GetForegroundWindow())

    def user_window(self) -> Window | None:
        self._user32()
        info = find_user_window()
        return self._window(info.hwnd, info) if info else None

    def window_at(self, x: int, y: int) -> Window | None:
        from ctypes import wintypes

        user32 = self._user32()
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        return self._window(user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), _GA_ROOT))

    def windows(self) -> list[Window]:
        import ctypes
        from ctypes import wintypes

        user32 = self._user32()
        handles: list[int] = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def collect(hwnd: int, _data: Any) -> bool:
            if user32.IsWindowVisible(wintypes.HWND(hwnd)):
                handles.append(int(hwnd))
            return True

        user32.EnumWindows(callback_type(collect), 0)
        return [window for hwnd in handles if (window := self._window(hwnd)) is not None and window.title]

    # -- windows -----------------------------------------------------------------------------

    def focus(self, hwnd: int) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = self._user32()
        user32.GetForegroundWindow.restype = wintypes.HWND
        handle = wintypes.HWND(hwnd)
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, _SW_RESTORE)
        if user32.SetForegroundWindow(handle) and user32.GetForegroundWindow() == hwnd:
            return
        # Windows lets a background process change the active window only while joined to its input queue.
        current = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        other = user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), None)
        joined = bool(other) and other != current and user32.AttachThreadInput(current, other, True)
        try:
            user32.BringWindowToTop(handle)
            user32.SetForegroundWindow(handle)
        finally:
            if joined:
                user32.AttachThreadInput(current, other, False)

    def minimize(self, hwnd: int) -> bool:
        from ctypes import wintypes

        user32 = self._user32()
        user32.ShowWindow(wintypes.HWND(hwnd), _SW_MINIMIZE)
        return bool(user32.IsIconic(wintypes.HWND(hwnd)))

    def app_windows(self) -> list[AppWindow]:
        from ctypes import wintypes

        user32 = self._user32()
        found = []
        for window in self.windows():
            handle = wintypes.HWND(window.hwnd)
            minimized, maximized = bool(user32.IsIconic(handle)), bool(user32.IsZoomed(handle))
            info = _read_window(window.hwnd)
            tool_window = user32.GetWindowLongW(handle, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW
            if tool_window or info.class_name in _SHELL_CLASSES or not (info.visible or minimized):
                continue
            found.append(AppWindow(window, "minimized" if minimized else "maximized" if maximized else "normal"))
        return found

    def place(self, hwnd: int, rect: Rect, state: WindowState) -> None:
        """Move without changing which window is active or on top."""
        from ctypes import wintypes

        user32, handle = self._user32(), wintypes.HWND(hwnd)
        if state == "minimized":
            user32.ShowWindow(handle, _SW_MINIMIZE)
            return
        if user32.IsIconic(handle) or user32.IsZoomed(handle):
            user32.ShowWindow(handle, _SW_SHOWNOACTIVATE)
        left, top, right, bottom = rect
        if state == "maximized":
            # The saved frame of a maximized window spills over the edges; stay inside to pick the right monitor.
            left, top, right, bottom = left + 60, top + 60, right - 60, bottom - 60
        user32.SetWindowPos(handle, None, left, top, right - left, bottom - top, _SWP_QUIET)
        if state == "maximized":
            user32.ShowWindow(handle, _SW_MAXIMIZE)

    # -- input -------------------------------------------------------------------------------

    def _send(self, *events: tuple[int, int, int, int]) -> None:
        """Each event is (kind, code or wheel amount, scan code, flags)."""
        import ctypes
        from ctypes import wintypes

        pointer = ctypes.c_size_t

        class Mouse(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", pointer)]  # fmt: skip

        class Key(ctypes.Structure):
            _fields_ = [("code", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", pointer)]  # fmt: skip

        class Body(ctypes.Union):
            _fields_ = [("mouse", Mouse), ("key", Key)]

        class Input(ctypes.Structure):
            _fields_ = [("kind", wintypes.DWORD), ("body", Body)]

        batch = (Input * len(events))()
        for item, (kind, code, scan, flags) in zip(batch, events, strict=True):
            item.kind = kind
            if kind == _INPUT_MOUSE:
                item.body.mouse = Mouse(0, 0, code & 0xFFFFFFFF, flags, 0, 0)
            else:
                item.body.key = Key(code, scan, flags, 0, 0)
        if self._user32().SendInput(len(events), batch, ctypes.sizeof(Input)) != len(events):
            raise OSError("Windows odrzucił symulowane wejście (okno o wyższych uprawnieniach?).")

    def move(self, x: int, y: int) -> None:
        self._user32().SetCursorPos(x, y)

    def button(self, name: str, down: bool) -> None:
        if down:
            self._held_buttons.add(name)
        self._send((_INPUT_MOUSE, 0, 0, _BUTTONS[name][0 if down else 1]))
        if not down:
            self._held_buttons.discard(name)

    def wheel(self, amount: int) -> None:
        self._send((_INPUT_MOUSE, amount, 0, _MOUSEEVENTF_WHEEL))

    def key(self, code: int, down: bool) -> None:
        flags = _KEYEVENTF_EXTENDED if code in _EXTENDED_KEYS else 0
        if down:
            self._held_keys.add(code)
        self._send((_INPUT_KEYBOARD, code, 0, flags if down else flags | _KEYEVENTF_KEYUP))
        if not down:
            self._held_keys.discard(code)

    def type_unicode(self, text: str) -> None:
        raw = text.replace("\r\n", "\n").replace("\n", "\r").encode("utf-16-le")
        for i in range(0, len(raw), 2):
            unit = int.from_bytes(raw[i : i + 2], "little")
            self._send(
                (_INPUT_KEYBOARD, 0, unit, _KEYEVENTF_UNICODE),
                (_INPUT_KEYBOARD, 0, unit, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP),
            )

    def release_all(self) -> None:
        for name in tuple(self._held_buttons):
            self.button(name, False)
        for code in tuple(self._held_keys):
            self.key(code, False)

    # -- clipboard and shell -----------------------------------------------------------------

    @staticmethod
    def _open_clipboard() -> Any:
        import win32clipboard

        for attempt in range(10):
            try:
                win32clipboard.OpenClipboard()
                return win32clipboard
            except Exception:  # another program holds it for a moment
                if attempt == 9:
                    raise
                time.sleep(0.02)

    def clipboard(self) -> Clipboard:
        self._user32()
        board = self._open_clipboard()
        try:
            if board.IsClipboardFormatAvailable(_CF_UNICODETEXT):
                return Clipboard(str(board.GetClipboardData(_CF_UNICODETEXT)))
            return Clipboard(None, restorable=board.CountClipboardFormats() == 0)
        finally:
            board.CloseClipboard()

    def set_clipboard(self, text: str) -> None:
        self._user32()
        board = self._open_clipboard()
        try:
            board.EmptyClipboard()
            if text:
                board.SetClipboardData(_CF_UNICODETEXT, text)
                # Keeps the temporary text out of the Win+V history and cloud clipboard.
                private = board.RegisterClipboardFormat("ExcludeClipboardContentFromMonitorProcessing")
                board.SetClipboardData(private, b"\0")
        finally:
            board.CloseClipboard()

    def clipboard_sequence(self) -> int:
        return int(self._user32().GetClipboardSequenceNumber())

    def clipboard_owner(self) -> Window | None:
        from ctypes import wintypes

        user32 = self._user32()
        user32.GetClipboardOwner.restype = wintypes.HWND
        return self._window(user32.GetClipboardOwner())

    def clipboard_private(self) -> bool:
        self._user32()
        board = self._open_clipboard()
        try:
            if any(board.IsClipboardFormatAvailable(board.RegisterClipboardFormat(name)) for name in _PRIVATE_FORMATS):
                return True
            allowed = board.RegisterClipboardFormat("CanIncludeInClipboardHistory")
            if not board.IsClipboardFormatAvailable(allowed):
                return False
            value = board.GetClipboardData(allowed)
            return isinstance(value, bytes) and not any(value)
        finally:
            board.CloseClipboard()

    def open_url(self, url: str) -> None:
        self._user32()
        if browser_dry_run():
            return
        os.startfile(url)  # type: ignore[attr-defined]  # http(s) only, checked by the tool
