"""Narrow Windows input adapter for Hand Steering: it can scroll and move the cursor, never click."""

from __future__ import annotations

import os
from typing import Any, Protocol

_MOUSEEVENTF_WHEEL = 0x0800
_VK_ESCAPE = 0x1B
_GA_ROOT = 2
_SM_CXSCREEN, _SM_CYSCREEN = 0, 1


class PointerAdapter(Protocol):
    def scroll(self, amount: int) -> None: ...

    def move_to(self, x: float, y: float) -> None: ...

    def target_windows(self) -> list[tuple[str | None, str | None]]: ...

    def escape_pressed(self) -> bool: ...


class WindowsPointer:
    """Win32 implementation; every method is a no-op outside Windows."""

    @staticmethod
    def _user32() -> Any:
        import ctypes

        return ctypes.WinDLL("user32")

    def scroll(self, amount: int) -> None:
        if os.name == "nt":
            import ctypes

            self._user32().mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, ctypes.c_int(amount), 0)

    def move_to(self, x: float, y: float) -> None:
        """Move the cursor to a relative [0..1] position on the primary screen."""
        if os.name == "nt":
            user32 = self._user32()
            width, height = user32.GetSystemMetrics(_SM_CXSCREEN), user32.GetSystemMetrics(_SM_CYSCREEN)
            user32.SetCursorPos(round(x * (width - 1)), round(y * (height - 1)))

    def target_windows(self) -> list[tuple[str | None, str | None]]:
        """(title, process) of the window under the cursor, which gets the wheel, and the active one."""
        if os.name != "nt":
            return []
        import ctypes
        from ctypes import wintypes

        from aether.vision.foreground import _read_window

        user32 = self._user32()
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetForegroundWindow.restype = wintypes.HWND
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        handles = {user32.GetAncestor(user32.WindowFromPoint(point), _GA_ROOT), user32.GetForegroundWindow()}
        windows = [_read_window(int(handle)) for handle in handles if handle]
        return [(window.title, window.process_name) for window in windows]

    def escape_pressed(self) -> bool:
        return os.name == "nt" and bool(self._user32().GetAsyncKeyState(_VK_ESCAPE) & 0x8000)
