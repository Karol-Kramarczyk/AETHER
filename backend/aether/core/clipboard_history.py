"""The last copied texts, kept only in memory and only after the user turns the history on.

Nothing that could be a secret is ever added: texts that look like keys, tokens or passwords, texts copied from
sensitive (R4) windows and texts that the source program marked as private.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from typing import Any

from aether.computer.backend import ComputerBackend, Window
from aether.computer.safety import is_own
from aether.config.secret_scan import looks_like_password, looks_like_secret
from aether.tools.ui_automation import classify_sensitive_window

logger = logging.getLogger("aether.clipboard")

MAX_ENTRIES = 20
MAX_CHARS = 50_000
PREVIEW_CHARS = 240
POLL_SECONDS = 0.5
# A password is often copied right before switching to another window.
SENSITIVE_MEMORY_SECONDS = 5.0


def _sensitive(window: Window | None) -> bool:
    return window is not None and classify_sensitive_window(
        window_title=window.title, process_name=window.process_name
    ).blocked


class ClipboardHistory:
    def __init__(
        self,
        backend: ComputerBackend,
        *,
        extra_secrets: Callable[[], tuple[str, ...]] = tuple,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._backend = backend
        self._extra_secrets = extra_secrets
        self._clock = clock
        self._entries: deque[dict[str, Any]] = deque(maxlen=MAX_ENTRIES)
        self._lock = threading.Lock()
        self._sequence: int | None = None
        self._sensitive_at = float("-inf")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return self._thread is not None

    def set_enabled(self, enabled: bool) -> None:
        """Turning the history off also forgets everything it holds."""
        if enabled and self._thread is None:
            self._stop.clear()
            self._sequence = None
            self._thread = threading.Thread(target=self._loop, name="aether-clipboard", daemon=True)
            self._thread.start()
        elif not enabled and self._thread is not None:
            self._stop.set()
            self._thread.join(timeout=2.0)
            self._thread = None
            self.clear()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"id": item["id"], "preview": item["text"][:PREVIEW_CHARS], "chars": len(item["text"]),
                 "source": item["source"], "at": item["at"]}
                for item in reversed(self._entries)
            ]  # fmt: skip

    def text(self, entry_id: str) -> str | None:
        with self._lock:
            return next((item["text"] for item in self._entries if item["id"] == entry_id), None)

    def poll(self) -> bool:
        """Look at the clipboard once; True when a new text was added."""
        now, window = self._clock(), self._backend.active_window()
        if _sensitive(window):
            self._sensitive_at = now
        sequence = self._backend.clipboard_sequence()
        if sequence == self._sequence:
            return False
        first, self._sequence = self._sequence is None, sequence
        if first:
            return False  # whatever was copied before the history was turned on
        owner = self._backend.clipboard_owner()
        if (
            now - self._sensitive_at < SENSITIVE_MEMORY_SECONDS
            or _sensitive(owner)
            or (owner is not None and is_own(owner))
            or self._backend.clipboard_private()
        ):
            return False
        text = self._backend.clipboard().text or ""
        if self._backend.clipboard_sequence() != sequence:
            self._sequence = -1  # changed while reading: judge the new content from the start
            return False
        if (
            not text.strip()
            or len(text) > MAX_CHARS
            or looks_like_secret(text, extra_secrets=self._extra_secrets())
            or looks_like_password(text)
        ):
            return False
        source = owner or window
        entry = {
            "id": uuid.uuid4().hex, "text": text, "at": time.time(),
            "source": (source.process_name.removesuffix(".exe") if source else ""),
        }  # fmt: skip
        with self._lock:
            kept = [item for item in self._entries if item["text"] != text]
            self._entries.clear()
            self._entries.extend([*kept, entry])
        return True

    def _loop(self) -> None:
        while not self._stop.wait(POLL_SECONDS):
            try:
                self.poll()
            except Exception as exc:
                # The message could quote the clipboard, so only the kind of error is logged.
                logger.warning("Clipboard could not be read: %s", type(exc).__name__)
