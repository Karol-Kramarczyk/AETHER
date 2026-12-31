"""Shared PortAudio (sounddevice) helpers that follow the Windows default devices.

On Windows the first MME device of each direction is the "Sound Mapper": opening it always
routes to whatever the user has currently selected as the default speaker/microphone and
resamples to any requested rate, so AETHER does not need to be restarted after a change.
"""

from __future__ import annotations

import importlib.util
import os
import threading
from typing import Any, Literal

# PortAudio does not guarantee thread safety for opening/closing streams.
PORTAUDIO_LOCK = threading.RLock()

Direction = Literal["input", "output"]

_open_streams = 0
_scan = 0


def device_scan() -> int:
    """Changes when the devices were listed again, which makes remembered indexes useless."""
    return _scan


def stream_opened() -> None:
    """Call with PORTAUDIO_LOCK held, after a stream was created."""
    global _open_streams
    _open_streams += 1


def stream_closed() -> None:
    global _open_streams
    _open_streams = max(0, _open_streams - 1)


def refresh_devices() -> bool:
    """See microphones and speakers plugged in after start; PortAudio lists devices only once.

    Impossible while something plays or records, because it would cut that stream.
    """
    global _scan
    if not sounddevice_installed():
        return False
    with PORTAUDIO_LOCK:
        if _open_streams:
            return False
        try:
            import sounddevice as sd  # type: ignore[import-not-found]

            sd._terminate()
            sd._initialize()
            _scan += 1
            return True
        except Exception:
            return False


_CONSENT_KEY = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def microphone_blocked_by_windows() -> bool:
    """True when Windows privacy settings do not let desktop programs use the microphone."""
    if os.name != "nt":
        return False
    import winreg

    for root, path in (
        (winreg.HKEY_LOCAL_MACHINE, _CONSENT_KEY),
        (winreg.HKEY_CURRENT_USER, _CONSENT_KEY),
        (winreg.HKEY_CURRENT_USER, _CONSENT_KEY + r"\NonPackaged"),
    ):
        try:
            with winreg.OpenKey(root, path) as key:
                if str(winreg.QueryValueEx(key, "Value")[0]).lower() == "deny":
                    return True
        except OSError:
            continue
    return False


def _api_devices(direction: Direction) -> tuple[list[Any], dict[str, list[int]], dict[str, int]]:
    """All devices, usable indexes per host API, and the default index per host API."""
    import sounddevice as sd  # type: ignore[import-not-found]

    with PORTAUDIO_LOCK:
        devices = list(sd.query_devices())
        hostapis = list(sd.query_hostapis())
    usable: dict[str, list[int]] = {}
    defaults: dict[str, int] = {}
    for api in hostapis:
        name = str(api.get("name", ""))
        # WDM-KS takes the device exclusively and lists jacks with nothing plugged in.
        short = next((s for s in ("MME", "DirectSound", "WASAPI") if s in name), None)
        if short:
            usable[short] = [int(i) for i in api.get("devices", ()) if _channels(devices[int(i)], direction) > 0]
            defaults[short] = int(api.get(f"default_{direction}_device", -1))
    return devices, usable, defaults


def list_input_devices() -> list[dict[str, Any]]:
    """Microphones that can be chosen in Settings. The name identifies one, since indexes change."""
    if not sounddevice_installed():
        return []
    try:
        devices, usable, defaults = _api_devices("input")
    except Exception:
        return []
    # The first MME and DirectSound entries are the generic "default device".
    api = next((a for a in ("WASAPI", "DirectSound", "MME") if usable.get(a)), None)
    if api is None:
        return []
    indexes = usable[api] if api == "WASAPI" else usable[api][1:]
    found: dict[str, dict[str, Any]] = {}
    for index in indexes:
        name = str(devices[index].get("name", "")).strip()
        if name and name not in found:
            found[name] = {"name": name, "is_default": index == defaults[api]}
    return list(found.values())


def input_candidates(name: str | None) -> list[tuple[int, int, int]]:
    """``(index, native_rate, channels)`` to try in turn for the chosen microphone (None = Windows default)."""
    devices, usable, defaults = _api_devices("input")
    indexes: list[int] = []
    for api in ("MME", "DirectSound", "WASAPI"):
        if name is None:
            # MME index 0 follows the Windows default and resamples by itself.
            first = usable.get(api, [])[:1] if api != "WASAPI" else [defaults.get(api, -1)]
            indexes += [i for i in first if i in usable.get(api, [])]
            continue
        for index in usable.get(api, []):
            shown = str(devices[index].get("name", "")).strip()
            # MME cuts names to 31 characters.
            if shown == name or (api == "MME" and len(shown) >= 30 and name.startswith(shown)):
                indexes.append(index)
    # MME and DirectSound report 44100 for everything; WASAPI knows what the microphone really sends.
    real = {str(devices[i].get("name", "")).strip(): devices[i].get("default_samplerate") for i in usable.get("WASAPI", [])}
    chosen = defaults.get("WASAPI", -1)
    follows = devices[chosen].get("default_samplerate") if name is None and chosen in usable.get("WASAPI", []) else real.get(name or "")
    return [
        (i, int(follows or devices[i].get("default_samplerate") or 48000), min(2, _channels(devices[i], "input"))) for i in indexes
    ]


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
