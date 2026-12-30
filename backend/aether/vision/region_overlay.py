"""Full-screen overlay for choosing a rectangle; runs as its own short process and prints the result as JSON.

It only draws and listens to its own window: it never captures the screen.
"""

from __future__ import annotations

import json
import sys
from typing import Any

TIMEOUT_MS = 30_000
MIN_SIDE = 8
ACCENT, BACKDROP, CLEAR = "#38BDF8", "#03070D", "#010203"


def normalized(start: tuple[int, int], end: tuple[int, int]) -> tuple[int, int, int, int]:
    return min(start[0], end[0]), min(start[1], end[1]), max(start[0], end[0]), max(start[1], end[1])


class Picker:
    """Drag with the left button to choose; Esc or the right button cancels."""

    def __init__(self, root: Any, canvas: Any, origin: tuple[int, int]) -> None:
        self._root, self._canvas, self._origin = root, canvas, origin
        self._start: tuple[int, int] | None = None
        self.result: tuple[int, int, int, int] | None = None
        self._frame = canvas.create_rectangle(0, 0, 0, 0, outline=ACCENT, width=2, fill=CLEAR, state="hidden")
        canvas.bind("<ButtonPress-1>", self.press)
        canvas.bind("<B1-Motion>", self.drag)
        canvas.bind("<ButtonRelease-1>", self.release)
        canvas.bind("<ButtonPress-3>", self.cancel)
        root.bind("<Escape>", self.cancel)

    def press(self, event: Any) -> None:
        self._start = event.x, event.y

    def drag(self, event: Any) -> None:
        if self._start is not None:
            self._canvas.coords(self._frame, *normalized(self._start, (event.x, event.y)))
            self._canvas.itemconfigure(self._frame, state="normal")

    def release(self, event: Any) -> None:
        if self._start is None:
            return
        left, top, right, bottom = normalized(self._start, (event.x, event.y))
        self._start = None
        if right - left < MIN_SIDE or bottom - top < MIN_SIDE:
            self._canvas.itemconfigure(self._frame, state="hidden")  # a plain click: let the user try again
            return
        x, y = self._origin
        self.result = left + x, top + y, right + x, bottom + y
        self._root.quit()

    def cancel(self, _event: Any = None) -> None:
        self.result = None
        self._root.quit()


def main() -> None:
    import ctypes
    import tkinter

    user32 = ctypes.WinDLL("user32")
    # Physical pixels on every monitor, the same as the screenshot uses.
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    left, top, width, height = (user32.GetSystemMetrics(index) for index in (76, 77, 78, 79))
    root = tkinter.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.geometry(f"{width}x{height}{left:+d}{top:+d}")
    root.attributes("-topmost", True, "-alpha", 0.45, "-transparentcolor", CLEAR)
    canvas = tkinter.Canvas(root, bg=BACKDROP, highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    # The hint belongs on the main monitor, which starts at (0, 0) of the desktop.
    canvas.create_text(
        user32.GetSystemMetrics(0) // 2 - left, 48 - top, fill="white", font=("Segoe UI", 14),
        text="Zaznacz obszar myszą. Esc lub prawy przycisk anuluje.",
    )  # fmt: skip
    picker = Picker(root, canvas, (left, top))
    root.after(TIMEOUT_MS, picker.cancel)
    root.deiconify()
    root.lift()
    root.focus_force()
    root.mainloop()
    root.destroy()
    print(json.dumps({"rect": picker.result}))


if __name__ == "__main__":
    main()
    sys.stdout.flush()
