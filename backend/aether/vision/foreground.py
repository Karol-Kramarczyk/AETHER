"""Finds the window the user is actually looking at, seeing through AETHER's own windows.

The hard R4 guard must classify the window *under* AETHER: when a command is typed in the full
panel or the Orb bar, AETHER itself is the foreground window and would otherwise hide e.g. a
password manager that is about to be captured.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

_OWN_PROCESS_PREFIX = "aether"
_SHELL_CLASSES = frozenset(
    {
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "TopLevelWindowForOverflowXamlIsland",
        "Progman",
        "WorkerW",
    }
)
_MIN_WINDOW_SIDE = 64
_DWMWA_CLOAKED = 14
_GW_HWNDNEXT = 2
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


@dataclass(frozen=True, slots=True)
class WindowInfo:
    """A top-level window candidate, listed from the top of the z-order down."""

    hwnd: int
    title: str | None
    process_name: str | None
    class_name: str = ""
    visible: bool = True
    width: int = 800
    height: int = 600


def is_own_window(window: WindowInfo) -> bool:
    return (window.process_name or "").lower().startswith(_OWN_PROCESS_PREFIX)


def pick_user_window(foreground: WindowInfo | None, z_order: list[WindowInfo]) -> WindowInfo | None:
    """Return the foreground window, or the first real window beneath it when AETHER is on top."""
    if foreground is not None and not is_own_window(foreground):
        return foreground
    for window in z_order:
        if (
            window.visible
            and not is_own_window(window)
            and window.class_name not in _SHELL_CLASSES
            and window.width >= _MIN_WINDOW_SIDE
            and window.height >= _MIN_WINDOW_SIDE
        ):
            return window
    return foreground


def _read_window(hwnd: int) -> WindowInfo:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    handle = wintypes.HWND(hwnd)

    length = user32.GetWindowTextLengthW(handle)
    title = ctypes.create_unicode_buffer(max(0, length) + 1)
    user32.GetWindowTextW(handle, title, len(title))
    class_name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(handle, class_name, 256)
    rect = wintypes.RECT()
    user32.GetWindowRect(handle, ctypes.byref(rect))

    cloaked = wintypes.DWORD(0)
    try:
        ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
            handle, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
    except OSError:
        pass

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process_name: str | None = None
    kernel32.OpenProcess.restype = wintypes.HANDLE
    process = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value) if pid.value else None
    if process:
        try:
            path = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(path))
            if kernel32.QueryFullProcessImageNameW(
                wintypes.HANDLE(process), 0, path, ctypes.byref(size)
            ):
                process_name = os.path.basename(path.value) or None
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(process))

    return WindowInfo(
        hwnd=hwnd,
        title=title.value or None,
        process_name=process_name,
        class_name=class_name.value,
        visible=bool(user32.IsWindowVisible(handle)) and not user32.IsIconic(handle) and not cloaked.value,
        width=rect.right - rect.left,
        height=rect.bottom - rect.top,
    )


def find_user_window() -> WindowInfo | None:
    """Best-effort lookup of the window the user is working with (Windows only)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetTopWindow.restype = wintypes.HWND
        user32.GetWindow.restype = wintypes.HWND

        raw_foreground = user32.GetForegroundWindow()
        foreground = _read_window(int(raw_foreground)) if raw_foreground else None
        if foreground is not None and not is_own_window(foreground):
            return foreground

        z_order: list[WindowInfo] = []
        current = user32.GetTopWindow(None)
        for _ in range(2000):
            if not current:
                break
            if user32.IsWindowVisible(wintypes.HWND(current)):
                info = _read_window(int(current))
                z_order.append(info)
                if pick_user_window(None, [info]) is not None:
                    break
            current = user32.GetWindow(wintypes.HWND(current), _GW_HWNDNEXT)
        return pick_user_window(foreground, z_order)
    except Exception:
        return None
