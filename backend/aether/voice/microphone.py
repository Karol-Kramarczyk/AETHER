"""One microphone switch: the mute of the default Windows microphone and AETHER's own listening always agree.

Windows is the source of truth. Whoever changes it (this switch, a tool, a scene, the volume mixer, a headset key),
AETHER follows within ``POLL_SECONDS``. Without a microphone or its driver only AETHER's own listening is switched.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from aether.voice.controller import VoiceEngine

logger = logging.getLogger("aether.microphone")
POLL_SECONDS = 2.0


class MicrophoneSwitch:
    def __init__(self, voice: VoiceEngine, system: Callable[[], Any | None]) -> None:
        self._voice = voice
        self._system = system
        self._lock = threading.RLock()
        self._device: str | None = None
        self._hardware = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _windows(self, muted: bool | None = None) -> bool | None:
        """Mute state in Windows (after changing it when asked), or None when it cannot be read."""
        system = self._system()
        if system is None:
            self._hardware = False
            return None
        try:
            found = system.microphone(muted)
        except Exception as exc:
            if self._hardware:
                logger.info("Windows microphone is not available: %s", type(exc).__name__)
            self._hardware, self._device = False, None
            return None
        self._hardware, self._device = True, found["name"] or None
        return bool(found["muted"])

    def _state(self) -> dict[str, Any]:
        muted = self._voice.microphone_muted
        return {
            "muted": muted, "hardware": self._hardware, "device": self._device,
            "message": "Mikrofon wyciszony." if muted else "Mikrofon aktywny.",
            "note": None if self._hardware else "Windows nie udostępnia mikrofonu, więc przełączam tylko nasłuch AETHER-a.",
        }  # fmt: skip

    def sync(self) -> dict[str, Any]:
        """Follow what Windows says now."""
        with self._lock:
            muted = self._windows()
            if muted is not None:
                self._voice.set_microphone_muted(muted)
            return self._state()

    def state(self) -> dict[str, Any]:
        """A light read for the interface: the thread below already asks Windows."""
        with self._lock:
            running = self._thread is not None and self._thread.is_alive()
            return self._state() if running else self.sync()

    def set(self, muted: bool) -> dict[str, Any]:
        with self._lock:
            before = self._voice.microphone_muted
            # AETHER first when muting, so that not a word is heard while the driver answers.
            if muted:
                self._voice.set_microphone_muted(True)
            now = self._windows(muted)
            self._voice.set_microphone_muted(muted if now is None else now)
            state = self._state()
            if state["muted"] != before:
                self._voice.play_microphone_sound(state["muted"])
            return state

    def toggle(self) -> dict[str, Any]:
        with self._lock:
            now = self._windows()
            return self.set(not (self._voice.microphone_muted if now is None else now))

    # -- background thread -------------------------------------------------------------------

    def start(self) -> None:
        self.sync()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="aether-microphone", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.wait(POLL_SECONDS):
            try:
                self.sync()
            except Exception as exc:
                logger.warning("Microphone state could not be read: %s", type(exc).__name__)
