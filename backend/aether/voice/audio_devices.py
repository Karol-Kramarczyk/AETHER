"""Shared PortAudio (sounddevice) helpers that follow the Windows default devices.

On Windows the first MME device of each direction is the "Sound Mapper": opening it always
routes to whatever the user has currently selected as the default speaker/microphone and
resamples to any requested rate, so AETHER does not need to be restarted after a change.
"""

from __future__ import annotations

import importlib.util
import threading
from typing import Any, Literal

# PortAudio does not guarantee thread safety for opening/closing streams.
PORTAUDIO_LOCK = threading.RLock()

Direction = Literal["input", "output"]


def sounddevice_installed() -> bool:
    return importlib.util.find_spec("sounddevice") is not None


def _channels(device: Any, direction: Direction) -> int:
    try:
        return int(device.get(f"max_{direction}_channels", 0))
    except Exception:
        return 0


def _full_name(devices: list[Any], mme_name: str) -> str | None:
    """MME truncates names to 31 characters; recover the full one from another host API."""
    short = mme_name.strip()
    if len(short) < 30:
        return short or None
    names = [str(d.get("name", "")).strip() for d in devices]
    return max((n for n in names if n.startswith(short)), key=len, default=short)


def find_default_device(direction: Direction) -> tuple[int | None, str | None, str | None]:
    """Return ``(device_index, human_name, error)`` for the system default device."""
    label = "wyjściowego audio (głośnika)" if direction == "output" else "wejściowego audio (mikrofonu)"
    if not sounddevice_installed():
        return None, None, "Pakiet 'sounddevice' nie jest zainstalowany w backend\\.venv."
    try:
        import sounddevice as sd  # type: ignore[import-not-found]

        with PORTAUDIO_LOCK:
            devices = list(sd.query_devices())
            hostapis = list(sd.query_hostapis())
        for api in hostapis:
            if "MME" not in str(api.get("name", "")):
                continue
            usable = [int(i) for i in api.get("devices", ()) if _channels(devices[int(i)], direction) > 0]
            if not usable:
                break
            mapper = usable[0]
            real_default = int(api.get(f"default_{direction}_device", -1))
            # The mapper itself has a generic name; show the physical device behind it.
            if real_default == mapper and len(usable) > 1:
                real_default = usable[1]
            shown = real_default if real_default in usable else mapper
            return mapper, _full_name(devices, str(devices[shown].get("name", ""))), None
        for index, device in enumerate(devices):
            if _channels(device, direction) > 0:
                return index, str(device.get("name", "")).strip() or None, None
        return None, None, f"Nie wykryto urządzenia {label}."
    except Exception as exc:
        return None, None, f"Sterownik audio nie może odczytać urządzenia {label}: {exc}"
