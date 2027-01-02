"""The only place where the Windows tools touch Windows. The tools above it work on plain values.

Programs are started without a shell and only from fixed system paths or from the list of installed programs.
Tests replace ``_run``, ``_spawn``, ``_open``, ``_library``, ``_registry_write`` and ``_audio``.
"""

from __future__ import annotations

import io
import os
import re
import socket
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aether.computer.backend import Rect, Win32Backend, browser_dry_run
from aether.tools.models import ToolExecutionError

_THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_THEME_VALUES = ("AppsUseLightTheme", "SystemUsesLightTheme")
_DESKTOPS_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\VirtualDesktops"
_APP_PATHS_KEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
_HWND_BROADCAST, _WM_SETTINGCHANGE, _WM_SYSCOMMAND, _SC_MONITORPOWER = 0xFFFF, 0x1A, 0x112, 0xF170
_SMTO_ABORTIFHUNG, _SW_RESTORE = 0x2, 9
_VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "right": 0x27, "left": 0x25, "d": 0x44}
_DESKTOP_KEYS = {"next": "right", "prev": "left", "new": "d"}
_RUN_AS_USER = 0x2000  # the shortcut asks for administrator rights
_FOLDER_IDS = {
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
}
_NAME, _DESCRIPTION, _INSTANCE_BATTERY, _BUS_NAME, _BT_CONNECTED = (
    ("{a45c254e-df1c-4efd-8020-67d146a850e0}", 14), ("{a45c254e-df1c-4efd-8020-67d146a850e0}", 2),
    ("{104ea319-6ee2-4701-bd47-8ddbf425bbe5}", 2), ("{540b947e-8b40-45bc-a8a2-6a0b894cbda2}", 4),
    ("{83da6326-97a6-4088-9453-a1923f573b29}", 15),
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class RawApp:
    """A program found in the Start menu or in App Paths, before any judgement about it."""

    name: str
    target: str
    arguments: str = ""
    directory: str = ""
    as_admin: bool = False


@dataclass(frozen=True, slots=True)
class Monitor:
    handle: int
    name: str
    rect: Rect
    work: Rect
    primary: bool
    refresh_hz: int | None = None


@dataclass(frozen=True, slots=True)
class PowerPlan:
    guid: str
    name: str
    active: bool


def _system32(name: str) -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name)


class PcSystem:
    # -- the narrow gate ---------------------------------------------------------------------

    @staticmethod
    def _run(argv: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
        """A system program with fixed arguments and no window; console programs answer in the OEM code page."""
        try:
            return subprocess.run(
                argv, shell=False, capture_output=True, text=True, encoding="oem", errors="replace", timeout=timeout,
                check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ToolExecutionError(f"Windows nie uruchomił programu {Path(argv[0]).name}.") from exc

    @staticmethod
    def _spawn(command: str, directory: str | None = None) -> int:
        """Start a program that lives on by itself; returns its PID. Never asks for administrator rights."""
        return subprocess.Popen(command, shell=False, close_fds=True, cwd=directory or None).pid

    @staticmethod
    def _open(uri: str) -> None:
        if not browser_dry_run():
            os.startfile(uri)  # type: ignore[attr-defined]  # only from the allowlist of settings pages

    @staticmethod
    def _library(name: str) -> Any:
        import ctypes

        return ctypes.WinDLL(name, use_last_error=True)

    @staticmethod
    def _registry_write(key: str, name: str, value: int) -> None:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.SetValueEx(handle, name, 0, winreg.REG_DWORD, value)

    @staticmethod
    def _registry_read(key: str, name: str) -> Any:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                return winreg.QueryValueEx(handle, name)[0]
        except OSError:
            return None

    @staticmethod
    @contextmanager
    def _audio() -> Iterator[Any]:
        """pycaw with COM started for this thread; every driver error becomes a readable message."""
        try:
            import comtypes
            from pycaw import pycaw
        except ImportError as exc:
            raise ToolExecutionError("Sterowanie dźwiękiem jest niedostępne: brak biblioteki pycaw.") from exc
        comtypes.CoInitialize()
        try:
            yield pycaw
        except (OSError, comtypes.COMError) as exc:
            raise ToolExecutionError("Sterownik dźwięku odrzucił operację albo urządzenie zostało odłączone.") from exc
        finally:
            comtypes.CoUninitialize()

    @staticmethod
    def _user32() -> Any:
        return Win32Backend._user32()

    # -- programs ----------------------------------------------------------------------------

    def start_menu(self) -> list[RawApp]:
        import pythoncom
        from win32com.shell import shell

        roots = [
            Path(root) / r"Microsoft\Windows\Start Menu\Programs"
            for name in ("ProgramData", "APPDATA") if (root := os.environ.get(name))
        ]  # fmt: skip
        found = []
        pythoncom.CoInitialize()
        try:
            for link in (path for root in roots if root.is_dir() for path in root.rglob("*.lnk")):
                try:
                    item = pythoncom.CoCreateInstance(
                        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
                    )
                    item.QueryInterface(pythoncom.IID_IPersistFile).Load(str(link))
                    as_admin = bool(item.QueryInterface(shell.IID_IShellLinkDataList).GetFlags() & _RUN_AS_USER)
                    target = os.path.expandvars(item.GetPath(0)[0])
                    found.append(
                        RawApp(link.stem, target, item.GetArguments(), os.path.expandvars(item.GetWorkingDirectory()), as_admin)
                    )
                except pythoncom.com_error:
                    continue
        finally:
            pythoncom.CoUninitialize()
        return found

    def store_apps(self) -> list[str]:
        """Names of Microsoft Store programs from the "Applications" folder of the shell; nothing is started."""
        import pythoncom
        from win32com.client import Dispatch

        pythoncom.CoInitialize()
        try:
            folder = Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
            # Only packaged programs have an identifier like "Publisher.Name_hash!App".
            return [str(item.Name) for item in folder.Items() if "!" in str(item.Path)] if folder else []
        finally:
            pythoncom.CoUninitialize()

    def app_paths(self) -> list[RawApp]:
        import winreg

        found = []
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, _APP_PATHS_KEY) as key:
                    for index in range(winreg.QueryInfoKey(key)[0]):
                        name = winreg.EnumKey(key, index)
                        try:
                            target = str(winreg.QueryValue(key, name)).strip('"')
                        except OSError:
                            continue
                        found.append(RawApp(Path(name).stem, os.path.expandvars(target)))
            except OSError:
                continue
        return found

    def start_program(self, app: RawApp) -> int:
        command = f'"{app.target}" {app.arguments}'.strip()
        directory = app.directory if app.directory and Path(app.directory).is_dir() else str(Path(app.target).parent)
        try:
            return self._spawn(command, directory)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 740:
                raise ToolExecutionError(f"Program {app.name} wymaga uprawnień administratora. Uruchom go ręcznie.") from exc
            raise ToolExecutionError(f"Windows nie uruchomił programu {app.name}.") from exc

    def open_in_notepad(self, path: Path) -> int:
        return self._spawn(f'"{_system32("notepad.exe")}" "{path}"')  # a Windows path cannot contain a quotation mark

    def exit_code(self, pid: int, wait: float) -> int | None:
        """How a program that was just started ended, or None while it is running."""
        import psutil

        try:
            return int(psutil.Process(pid).wait(timeout=wait) or 0)
        except psutil.TimeoutExpired:
            return None
        except psutil.Error:
            return 0

    # -- windows and monitors ----------------------------------------------------------------

    def monitors(self) -> list[Monitor]:
        import win32api
        import win32con

        self._user32()  # physical pixels for this thread
        found = []
        for handle, _dc, _rect in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(handle)
            name = info["Device"]
            try:
                refresh = int(win32api.EnumDisplaySettings(name, win32con.ENUM_CURRENT_SETTINGS).DisplayFrequency)
            except win32api.error:
                refresh = 0
            try:
                label = win32api.EnumDisplayDevices(name, 0).DeviceString or name
            except win32api.error:
                label = name
            primary = bool(info["Flags"] & 1)
            found.append(Monitor(int(handle), label, info["Monitor"], info["Work"], primary, refresh if refresh > 1 else None))
        return sorted(found, key=lambda item: (not item.primary, item.rect))

    def monitor_of(self, hwnd: int) -> int:
        """Handle of the monitor that shows most of the window (the nearest one when it shows none)."""
        from ctypes import wintypes

        user32 = self._user32()
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        return int(user32.MonitorFromWindow(wintypes.HWND(hwnd), 2) or 0)

    def frame_margins(self, hwnd: int) -> Rect:
        """Invisible borders of a window: how far its rectangle reaches outside of what is drawn."""
        import ctypes
        from ctypes import wintypes

        outer, drawn, handle = wintypes.RECT(), wintypes.RECT(), wintypes.HWND(hwnd)
        self._user32().GetWindowRect(handle, ctypes.byref(outer))
        if self._library("dwmapi").DwmGetWindowAttribute(handle, 9, ctypes.byref(drawn), ctypes.sizeof(drawn)):
            return 0, 0, 0, 0
        margins = (
            drawn.left - outer.left, drawn.top - outer.top, outer.right - drawn.right, outer.bottom - drawn.bottom,
        )  # fmt: skip
        return margins if all(0 <= value <= 40 for value in margins) else (0, 0, 0, 0)

    def restore_window(self, hwnd: int) -> None:
        from ctypes import wintypes

        self._user32().ShowWindowAsync(wintypes.HWND(hwnd), _SW_RESTORE)

    def virtual_desktops(self) -> tuple[int | None, int]:
        """Index of the current virtual desktop (from 0) and how many there are, as Explorer keeps them."""
        ids = self._registry_read(_DESKTOPS_KEY, "VirtualDesktopIDs") or b""
        current = self._registry_read(_DESKTOPS_KEY, "CurrentVirtualDesktop")
        known = [ids[at : at + 16] for at in range(0, len(ids), 16)]
        return (known.index(current) if current in known else None), max(1, len(known))

    def switch_desktop(self, action: str) -> None:
        """The system shortcut Win+Ctrl+arrow in one batch, so no single key can reach a text field."""
        user32 = self._user32()
        if any(user32.GetAsyncKeyState(_VK[name]) & 0x8000 for name in ("ctrl", "shift", "alt", "win")):
            raise ToolExecutionError("Puść klawisze Ctrl, Alt, Shift i Win, a potem powtórz polecenie.")
        keys = [_VK["win"], _VK["ctrl"], _VK[_DESKTOP_KEYS[action]]]
        extended = {_VK["win"], _VK["left"], _VK["right"]}
        down = [(1, code, 0, int(code in extended)) for code in keys]
        up = [(1, code, 0, int(code in extended) | 2) for code in reversed(keys)]
        Win32Backend()._send(*down, *up)

    def capture_window(self, hwnd: int) -> bytes:
        """PNG of one window only, drawn by the window itself, so nothing lying over it gets into the picture."""
        import win32gui
        import win32ui
        from ctypes import wintypes
        from PIL import Image

        user32 = self._user32()
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        width, height = right - left, bottom - top
        if width < 1 or height < 1:
            raise ToolExecutionError("Okno nie ma widocznej zawartości.")
        source = win32gui.GetWindowDC(hwnd)
        screen = win32ui.CreateDCFromHandle(source)
        memory, bitmap = screen.CreateCompatibleDC(), win32ui.CreateBitmap()
        try:
            bitmap.CreateCompatibleBitmap(screen, width, height)
            memory.SelectObject(bitmap)
            drawn = user32.PrintWindow(wintypes.HWND(hwnd), wintypes.HDC(memory.GetSafeHdc()), 2)
            image = Image.frombuffer("RGB", (width, height), bitmap.GetBitmapBits(True), "raw", "BGRX", 0, 1)
        finally:
            memory.DeleteDC()
            screen.DeleteDC()
            win32gui.ReleaseDC(hwnd, source)
            win32gui.DeleteObject(bitmap.GetHandle())
        if not drawn or not any(high for _low, high in image.getextrema()):
            raise ToolExecutionError("Okno nie pozwala odczytać swojej zawartości.")
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()

    # -- sound -------------------------------------------------------------------------------

    def audio_sessions(self) -> list[dict[str, Any]]:
        with self._audio() as audio:
            found = []
            for session in audio.AudioUtilities.GetAllSessions():
                process = session.Process
                volume = session.SimpleAudioVolume
                found.append(
                    {"app": process.name() if process else "", "pid": session.ProcessId, "active": int(session.State) == 1,
                     "volume": round(volume.GetMasterVolume() * 100), "muted": bool(volume.GetMute())}
                )  # fmt: skip
            return found

    def audio_devices(self) -> list[dict[str, Any]]:
        with self._audio() as audio:
            found = []
            for kind, flow in (("output", 0), ("input", 1)):
                enumerator = audio.AudioUtilities.GetDeviceEnumerator()
                try:
                    default = enumerator.GetDefaultAudioEndpoint(flow, 1).GetId()
                except OSError:
                    default = None  # there is no such device
                for device in audio.AudioUtilities.GetAllDevices(flow, 1):
                    name = str(device.FriendlyName or "")
                    found.append({"id": device.id, "name": name, "kind": kind, "default": device.id == default})
            return found

    def set_default_output(self, device_id: str) -> None:
        with self._audio() as audio:
            from pycaw.constants import ERole

            roles = [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications]
            audio.AudioUtilities.SetDefaultDevice(device_id, roles)

    def microphone(self, muted: bool | None = None) -> dict[str, Any]:
        """State of the default microphone, after muting or unmuting it when asked to."""
        with self._audio() as audio:
            device = audio.AudioUtilities.CreateDevice(audio.AudioUtilities.GetMicrophone())
            volume = device.EndpointVolume
            if muted is not None:
                volume.SetMute(int(muted), None)
            level = round(volume.GetMasterVolumeLevelScalar() * 100)
            return {"name": str(device.FriendlyName or ""), "volume": level, "muted": bool(volume.GetMute())}

    # -- display, theme and power ------------------------------------------------------------

    def display_off(self) -> bool:
        return bool(self._user32().PostMessageW(_HWND_BROADCAST, _WM_SYSCOMMAND, _SC_MONITORPOWER, 2))

    def lock(self) -> bool:
        return bool(self._user32().LockWorkStation())

    def theme(self) -> str | None:
        """"dark" or "light"; "mixed" when programs and the taskbar differ."""
        values = [self._registry_read(_THEME_KEY, name) for name in _THEME_VALUES]
        if values[0] is None and values[1] is None:
            return None
        light = {bool(value) for value in values if value is not None}
        return "mixed" if len(light) > 1 else "light" if light.pop() else "dark"

    def set_theme(self, theme: str) -> None:
        import ctypes
        from ctypes import wintypes

        for name in _THEME_VALUES:
            self._registry_write(_THEME_KEY, name, int(theme == "light"))
        self._user32().SendMessageTimeoutW(
            wintypes.HWND(_HWND_BROADCAST), _WM_SETTINGCHANGE, 0, ctypes.c_wchar_p("ImmersiveColorSet"),
            _SMTO_ABORTIFHUNG, 200, None,
        )  # fmt: skip

    def power_plans(self) -> list[PowerPlan]:
        output = self._run([_system32("powercfg.exe"), "/list"]).stdout
        return [
            PowerPlan(match[1].lower(), match[2], bool(match[3]))
            for match in re.finditer(r"([0-9a-fA-F-]{36})\s+\((.*)\)[ \t]*(\*)?", output)
        ]

    def set_power_plan(self, guid: str) -> None:
        if self._run([_system32("powercfg.exe"), "/setactive", str(uuid.UUID(guid))]).returncode:
            raise ToolExecutionError("Windows odrzucił zmianę planu zasilania.")

    def power(self, action: str) -> None:
        """Without the "force" flag: a program with unsaved work can still stop the shutdown."""
        if action == "sleep":
            if not self._library("powrprof").SetSuspendState(0, 0, 0):
                raise ToolExecutionError("Windows nie uśpił komputera.")
            return
        flag = {"shutdown": "/s", "restart": "/r"}[action]
        if self._run([_system32("shutdown.exe"), flag, "/t", "0"]).returncode:
            raise ToolExecutionError("Windows odrzucił polecenie zasilania.")

    def abort_shutdown(self) -> bool:
        """Stop a shutdown announced by Windows or another program; False when there was none."""
        return self._run([_system32("shutdown.exe"), "/a"]).returncode == 0

    # -- files and disks ---------------------------------------------------------------------

    def user_folders(self) -> dict[str, Path]:
        """Desktop, documents and downloads where Windows really keeps them (they can be in OneDrive)."""
        import pywintypes
        from win32com.shell import shell

        found = {}
        for name, folder_id in _FOLDER_IDS.items():
            try:
                found[name] = Path(shell.SHGetKnownFolderPath(pywintypes.IID(folder_id), 0, None))
            except pywintypes.com_error:
                continue
        return found

    def reveal(self, path: Path) -> int:
        explorer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
        return self._spawn(f'"{explorer}" /select,"{path}"')  # a Windows path cannot contain a quotation mark

    def partitions(self) -> list[dict[str, Any]]:
        import psutil

        found = []
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts:
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except OSError:
                continue  # an empty card reader or a locked drive
            found.append(
                {"drive": part.mountpoint, "filesystem": part.fstype, "removable": "removable" in part.opts,
                 "total": usage.total, "free": usage.free}
            )  # fmt: skip
        return found

    def recycle_bin(self) -> tuple[int, int]:
        """Number of items in the bin and their size."""
        from win32com.shell import shell

        size, count = shell.SHQueryRecycleBin(None)
        return int(count), int(size)

    def empty_recycle_bin(self) -> None:
        import ctypes

        # No question, no progress window, no sound: AETHER has already asked.
        self._library("shell32").SHEmptyRecycleBinW(None, ctypes.c_wchar_p(None), 0x7)

    # -- hardware ----------------------------------------------------------------------------

    def processes(self, sample_seconds: float = 0.6) -> list[dict[str, Any]]:
        import psutil

        running = []
        for process in psutil.process_iter(["pid", "name"]):
            if process.pid == 0:
                continue
            try:
                process.cpu_percent(None)
                running.append(process)
            except psutil.Error:
                continue
        time.sleep(sample_seconds)
        cores, found = psutil.cpu_count() or 1, []
        for process in running:
            try:
                found.append(
                    {"pid": process.pid, "name": process.info["name"] or "", "cpu": round(process.cpu_percent(None) / cores, 1),
                     "ram_mb": round(process.memory_info().rss / 1024**2)}
                )  # fmt: skip
            except psutil.Error:
                continue
        return found

    def load(self) -> tuple[float, float]:
        """Processor and memory use of the whole computer in percent."""
        import psutil

        return psutil.cpu_percent(None), psutil.virtual_memory().percent

    def gateway(self) -> str | None:
        import ctypes

        row = (ctypes.c_uint32 * 14)()
        if self._library("iphlpapi").GetBestRoute(ctypes.c_uint32(0), ctypes.c_uint32(0), ctypes.byref(row)) or not row[3]:
            return None
        return socket.inet_ntoa(int(row[3]).to_bytes(4, "little"))

    def internet(self) -> bool | None:
        """What Windows itself says about the connection; nothing is sent."""
        try:
            import pythoncom
            from win32com.client import Dispatch

            pythoncom.CoInitialize()
            try:
                return bool(Dispatch("{DCB00C01-570F-4A9B-8D69-199FDBA5723B}").IsConnectedToInternet)
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            return None

    def ping(self, address: str) -> int | None:
        """Milliseconds to an address in the home network, or None without a reply."""
        output = self._run([_system32("ping.exe"), "-n", "2", "-w", "800", address], timeout=5.0).stdout
        times = [int(value) for value in re.findall(r"[=<]\s*(\d+)\s*ms\s+TTL", output)]
        return min(times) if times else None

    def services(self, names: tuple[str, ...], prefixes: tuple[str, ...]) -> list[dict[str, str]]:
        """Read only: name, label and status of the chosen Windows services."""
        import psutil

        wanted = {name.lower() for name in names}
        found = []
        for service in psutil.win_service_iter():
            name = service.name()
            if name.lower() not in wanted and not name.lower().startswith(prefixes):
                continue
            try:
                found.append({"name": name, "label": service.display_name(), "status": service.status()})
            except psutil.Error:
                continue
        return found

    def query_service(self, query: str) -> list[dict[str, str]]:
        """Find one or more Windows services by service name, display name, or common alias."""
        import psutil

        aliases = {
            "spooler": "spooler",
            "print spooler": "spooler",
            "bufor wydruku": "spooler",
            "drukarka": "spooler",
            "windows update": "wuauserv",
            "wuauserv": "wuauserv",
            "defender": "windefend",
            "windows defender": "windefend",
            "docker": "com.docker.service",
            "audio": "audiosrv",
            "dzwiek": "audiosrv",
            "bluetooth": "bthserv",
            "dhcp": "dhcp",
            "dns": "dnscache",
            "wlan": "wlansvc",
            "wifi": "wlansvc",
        }
        cleaned = " ".join(query.strip().lower().split())
        target = aliases.get(cleaned, cleaned)
        exact: list[dict[str, str]] = []
        partial: list[dict[str, str]] = []
        for service in psutil.win_service_iter():
            try:
                name = service.name()
                label = service.display_name()
                status = service.status()
            except psutil.Error:
                continue
            low_name, low_label = name.lower(), label.lower()
            row = {"name": name, "label": label, "status": status}
            if low_name == target or low_label == target or low_name == cleaned or low_label == cleaned:
                exact.append(row)
            elif target in low_name or target in low_label or cleaned in low_name or cleaned in low_label:
                partial.append(row)
        return exact or partial[:10]

    def devices(self) -> list[dict[str, Any]]:
        """Paired Bluetooth devices and connected USB devices, with the battery level when Windows knows it."""
        found: dict[str, dict[str, Any]] = {}
        batteries: dict[str, int] = {}
        for instance, read in self._device_nodes():
            address = re.search(r"(?:DEV_|[&_])([0-9A-F]{12})(?:_|$|&|\\)", instance)
            if instance.startswith("BTH") and address:
                level = read(_INSTANCE_BATTERY)
                if isinstance(level, int) and 0 <= level <= 100:
                    batteries[address[1]] = level
            if re.match(r"BTH(?:ENUM|LE)\\DEV_", instance) and address:
                name = read(_NAME) or read(_DESCRIPTION)
                if name:
                    found[address[1]] = {"name": name, "kind": "bluetooth", "connected": bool(read(_BT_CONNECTED)), "battery": None}
            elif instance.startswith("USB\\VID_") and "&MI_" not in instance:
                name = read(_BUS_NAME) or read(_NAME) or read(_DESCRIPTION)
                if name:
                    found[instance] = {"name": name, "kind": "usb", "connected": True, "battery": None}
        for key, level in batteries.items():
            if key in found:
                found[key]["battery"] = level
        return sorted(found.values(), key=lambda item: (item["kind"], not item["connected"], item["name"].lower()))

    def _device_nodes(self) -> Iterator[tuple[str, Any]]:
        """Instance identifier of every present device and a reader of its properties (SetupAPI)."""
        import ctypes
        from ctypes import wintypes

        class Guid(ctypes.Structure):
            _fields_ = [("raw", ctypes.c_ubyte * 16)]

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("kind", Guid), ("node", wintypes.DWORD), ("reserved", ctypes.c_size_t)]

        class Key(ctypes.Structure):
            _fields_ = [("group", Guid), ("number", wintypes.ULONG)]

        api, handle_type = self._library("setupapi"), ctypes.c_void_p
        api.SetupDiGetClassDevsW.restype = handle_type
        api.SetupDiEnumDeviceInfo.argtypes = [handle_type, wintypes.DWORD, ctypes.c_void_p]
        api.SetupDiGetDeviceInstanceIdW.argtypes = [handle_type, ctypes.c_void_p, ctypes.c_wchar_p, wintypes.DWORD, ctypes.c_void_p]
        api.SetupDiGetDevicePropertyW.argtypes = [
            handle_type, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
            wintypes.DWORD,
        ]  # fmt: skip
        api.SetupDiDestroyDeviceInfoList.argtypes = [handle_type]
        listing = api.SetupDiGetClassDevsW(None, None, None, 0x2 | 0x4)
        if listing in (None, ctypes.c_void_p(-1).value):
            return
        try:
            info, index = Info(size=ctypes.sizeof(Info)), 0
            while api.SetupDiEnumDeviceInfo(listing, index, ctypes.byref(info)):
                index += 1
                name = ctypes.create_unicode_buffer(400)
                if not api.SetupDiGetDeviceInstanceIdW(listing, ctypes.byref(info), name, 400, None):
                    continue

                def read(key: tuple[str, int]) -> Any:
                    wanted = Key(Guid.from_buffer_copy(uuid.UUID(key[0]).bytes_le), key[1])
                    kind, data = wintypes.ULONG(), ctypes.create_string_buffer(1024)
                    if not api.SetupDiGetDevicePropertyW(
                        listing, ctypes.byref(info), ctypes.byref(wanted), ctypes.byref(kind), data, 1024, None, 0
                    ):
                        return None
                    if kind.value == 0x12:  # text
                        return data.raw.decode("utf-16-le", "replace").split("\0", 1)[0].strip()
                    return data.raw[0] if kind.value in (0x3, 0x11) else None  # a byte or a yes/no

                yield name.value.upper(), read
        finally:
            api.SetupDiDestroyDeviceInfoList(listing)

    def open_settings(self, uri: str) -> None:
        self._open(uri)
