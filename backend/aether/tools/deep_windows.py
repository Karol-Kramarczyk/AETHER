"""Phase 2 Deep Windows Control tools with clean Win32 / Linux fallback abstraction.

Provides five structured, security-gated tools:
- ``windows.windows`` (R1): list, move, and snap top-level windows across monitors.
- ``windows.audio`` (R1): master and per-application WASAPI/pycaw audio mixer control.
- ``windows.processes`` (R1 -> R2 / R4): top CPU/RAM processes and guarded process termination
  with a hard R4 denylist for critical OS processes.
- ``windows.clipboard`` (R0 history of this session / R1 read and write): mandatory secret redaction.
- ``windows.net_gpu_diag`` (R1): local network interface and GPU diagnostics (zero external packets).

All Windows-only dependencies (``win32gui``, ``win32con``, ``win32api``, ``win32process``,
``win32clipboard``, ``pycaw``, ``comtypes``) and optional ``psutil`` are strictly guarded so
module import and execution never crash on Linux or minimal environments. ``shell=True`` is
never used anywhere in this module.
"""

from __future__ import annotations

import csv
import importlib
import io
import os
import platform
import shutil
import socket
import subprocess
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.ai.protocol import concise_process_spoken_summary, short_process_name
from aether.config.logging_setup import redact_text
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)
from aether.tools.ui_automation import classify_sensitive_window

if TYPE_CHECKING:
    from aether.computer.backend import Window

# ---------------------------------------------------------------------------
# Critical process denylist (hard-blocked at R4 — never approvable/bypassable)
# ---------------------------------------------------------------------------

CRITICAL_PROCESS_DENYLIST: frozenset[str] = frozenset(
    {
        "csrss.exe",
        "lsass.exe",
        "wininit.exe",
        "services.exe",
        "smss.exe",
        "system",
        "system idle process",
        "explorer.exe",
        "svchost.exe",
        "winlogon.exe",
        "dwm.exe",
        "registry",
        "ntoskrnl.exe",
        "fontdrvhost.exe",
        "sihost.exe",
        "taskhostw.exe",
        "audiodg.exe",
        "securityhealthservice.exe",
        "msmpeng.exe",
        "spoolsv.exe",
        "ctfmon.exe",
        "memory compression",
        "init",
        "systemd",
    }
)

_CRITICAL_NORMALIZED_NAMES: frozenset[str] = frozenset(
    {
        variant
        for raw in CRITICAL_PROCESS_DENYLIST
        for variant in (raw.strip().lower(), raw.strip().lower().removesuffix(".exe"))
        if variant
    }
)


def normalize_process_name(name: str) -> str:
    """Normalize a process name to a lowercase basename without directory segments."""
    cleaned = name.strip().replace("\\", "/")
    base = cleaned.rsplit("/", 1)[-1]
    return base.strip().lower()


def is_critical_process_name(name: str | None) -> bool:
    """Return True if ``name`` matches any protected OS critical process (with or without .exe)."""
    if not name or not name.strip():
        return False
    base = normalize_process_name(name)
    if not base:
        return False
    return base in _CRITICAL_NORMALIZED_NAMES or base.removesuffix(".exe") in _CRITICAL_NORMALIZED_NAMES


def is_critical_pid(pid: int | None) -> bool:
    """Return True if ``pid`` is a critical kernel/system PID (<= 4) or the current AETHER backend PID."""
    if pid is None:
        return False
    return pid <= 4 or pid == os.getpid()


def _safe_import(module_name: str) -> Any | None:
    """Import an optional platform library without ever raising ImportError."""
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Strict Pydantic argument models (ConfigDict(extra="forbid"))
# ---------------------------------------------------------------------------


class WindowsManageArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["list", "active", "focus", "minimize", "move", "snap"] = Field(
        ...,
        description="Akcja: 'list', 'active' (aktywne okno), 'focus', 'minimize', 'move' lub 'snap'.",
    )
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=160,
        description="Fragment tytułu okna, nazwa programu lub 'aktywne okno' (niewymagany dla 'list' i 'active').",
    )
    monitor_index: int | None = Field(
        default=None,
        ge=1,
        le=16,
        description="Numer monitora docelowego (1-based, 1–16).",
        json_schema_extra={"router_hint": "int"},
    )
    snap_position: Literal["left", "right", "maximize", "center"] | None = Field(
        default=None,
        description="Pozycja dokowania okna: 'left', 'right', 'maximize' lub 'center'.",
    )


class AudioMixerArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["get", "set", "mute", "unmute"] = Field(
        ...,
        description="Akcja miksera audio: 'get', 'set', 'mute' lub 'unmute'.",
    )
    volume: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Poziom głośności w procentach (0–100, wymagany dla akcji 'set').",
        json_schema_extra={"router_hint": "int"},
    )
    app_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Opcjonalna nazwa aplikacji/procesu (np. 'spotify', 'discord.exe', 'chrome').",
    )


class ProcessesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["top", "terminate"] = Field(
        ...,
        description="Akcja na procesach: 'top' (odczyt listy) lub 'terminate' (zakończenie procesu).",
    )
    process_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Nazwa procesu docelowego do zamknięcia (np. 'notepad.exe').",
    )
    pid: int | None = Field(
        default=None,
        ge=0,
        le=4_194_304,
        description="Identyfikator PID procesu docelowego.",
        json_schema_extra={"router_hint": "int"},
    )
    sort_by: Literal["cpu", "ram"] = Field(
        default="ram",
        description="Kryterium sortowania dla 'top': 'ram' lub 'cpu'.",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=30,
        description="Liczba zwracanych procesów dla 'top' (1–30).",
    )


class ClipboardArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["read", "write", "clipboard_history_session"] = Field(
        ...,
        description=(
            "Akcja schowka: 'read' (odczyt z maskowaniem sekretów), 'write' (zapis) lub "
            "'clipboard_history_session' (co kopiowano w tej sesji)."
        ),
    )
    text: str | None = Field(
        default=None,
        max_length=16000,
        description="Tekst do zapisania w schowku (wymagany dla 'write', maks. 16000 znaków).",
    )


class NetGpuDiagArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["all", "network", "gpu"] = Field(
        default="all",
        description="Zakres lokalnej diagnostyki: 'all', 'network' lub 'gpu'.",
    )


# ---------------------------------------------------------------------------
# Cross-platform helpers (psutil / /proc / socket / nvidia-smi — zero shell=True)
# ---------------------------------------------------------------------------


def _query_processes_via_psutil() -> list[dict[str, Any]] | None:
    psutil = _safe_import("psutil")
    if psutil is None:
        return None
    items: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "memory_percent"]):
        try:
            info = proc.info
            pid = int(info.get("pid") or 0)
            name = str(info.get("name") or "")
            mem_info = info.get("memory_info")
            rss_bytes = int(getattr(mem_info, "rss", 0) or 0)
            mem_mb = round(rss_bytes / (1024 * 1024), 2)
            cpu_pct = round(float(info.get("cpu_percent") or 0.0), 1)
            mem_pct = round(float(info.get("memory_percent") or 0.0), 2)
            items.append(
                {
                    "pid": pid,
                    "name": name,
                    "cpu_percent": cpu_pct,
                    "memory_mb": mem_mb,
                    "memory_percent": mem_pct,
                    "critical": is_critical_pid(pid) or is_critical_process_name(name),
                }
            )
        except Exception:
            continue
    return items


def _query_processes_via_procfs() -> list[dict[str, Any]]:
    """Read local Linux process list safely from /proc without spawning subprocesses."""
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            name = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip()
            if not name:
                continue
            rss_kb = 0
            status_path = entry / "status"
            if status_path.is_file():
                for line in status_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("VmRSS:"):
                        parts = line.split()
                        if len(parts) >= 2 and parts[1].isdigit():
                            rss_kb = int(parts[1])
                        break
            items.append(
                {
                    "pid": pid,
                    "name": name,
                    "cpu_percent": 0.0,
                    "memory_mb": round(rss_kb / 1024.0, 2),
                    "memory_percent": 0.0,
                    "critical": is_critical_pid(pid) or is_critical_process_name(name),
                }
            )
        except OSError:
            continue
    return items


def _query_processes_via_tasklist() -> list[dict[str, Any]]:
    """Read Windows processes via `tasklist /FO CSV /NH` (shell=False) when psutil is absent."""
    tasklist_exe = shutil.which("tasklist")
    if not tasklist_exe:
        return []
    try:
        completed = subprocess.run(
            [tasklist_exe, "/FO", "CSV", "/NH"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            shell=False,
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if completed.returncode != 0 or not completed.stdout:
        return []

    items: list[dict[str, Any]] = []
    reader = csv.reader(io.StringIO(completed.stdout))
    for row in reader:
        if len(row) < 5:
            continue
        name = row[0].strip()
        try:
            pid = int(row[1].strip())
        except ValueError:
            continue
        digits = "".join(ch for ch in row[4] if ch.isdigit())
        mem_kb = int(digits) if digits else 0
        items.append(
            {
                "pid": pid,
                "name": name,
                "cpu_percent": 0.0,
                "memory_mb": round(mem_kb / 1024.0, 2),
                "memory_percent": 0.0,
                "critical": is_critical_pid(pid) or is_critical_process_name(name),
            }
        )
    return items


def _collect_local_network_diagnostics(platform_name: str) -> dict[str, Any]:
    """Inspect local network interfaces and addresses strictly locally (zero external packets)."""
    hostname = socket.gethostname()
    interfaces: list[dict[str, Any]] = []
    method = "socket"

    psutil = _safe_import("psutil")
    if psutil is not None:
        method = "psutil"
        try:
            addrs = psutil.net_if_addrs()
            stats = psutil.net_if_stats()
            for iface_name, addr_list in sorted(addrs.items()):
                ipv4 = [a.address for a in addr_list if a.family == socket.AF_INET]
                ipv6 = [a.address for a in addr_list if a.family == socket.AF_INET6]
                st = stats.get(iface_name)
                interfaces.append(
                    {
                        "name": iface_name,
                        "is_up": bool(st.isup) if st is not None else bool(ipv4 or ipv6),
                        "speed_mbps": int(st.speed) if st is not None else 0,
                        "ipv4": ipv4,
                        "ipv6": ipv6,
                    }
                )
        except Exception:
            interfaces = []

    if not interfaces:
        sys_net = Path("/sys/class/net")
        if sys_net.is_dir():
            method = "sysfs+socket"
            for entry in sorted(sys_net.iterdir()):
                if not entry.is_dir():
                    continue
                operstate = "unknown"
                try:
                    operstate = (entry / "operstate").read_text(encoding="utf-8", errors="ignore").strip()
                except OSError:
                    pass
                interfaces.append(
                    {
                        "name": entry.name,
                        "is_up": operstate in {"up", "unknown"},
                        "speed_mbps": 0,
                        "ipv4": [],
                        "ipv6": [],
                    }
                )

    local_ips: list[str] = []
    try:
        for res in socket.getaddrinfo(hostname, None):
            ip = res[4][0]
            if isinstance(ip, str) and ip not in local_ips:
                local_ips.append(ip)
    except OSError:
        pass

    has_active_non_loopback = any(
        iface.get("is_up") and iface.get("name", "").lower() not in {"lo", "loopback"}
        for iface in interfaces
    ) or any(not ip.startswith("127.") and ip != "::1" for ip in local_ips)

    return {
        "platform": platform_name,
        "supported": True,
        "hostname": hostname,
        "local_ips": local_ips,
        "interfaces": interfaces,
        "interface_count": len(interfaces),
        "has_local_network": has_active_non_loopback,
        "method": method,
    }


def _query_nvidia_smi() -> list[dict[str, Any]] | None:
    """Query local NVIDIA GPU telemetry via nvidia-smi (shell=False, timeout=3s)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        completed = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            shell=False,
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None

    gpus: list[dict[str, Any]] = []
    for raw_line in completed.stdout.strip().splitlines():
        parts = [p.strip() for p in raw_line.split(",")]
        if len(parts) < 5:
            continue
        def _to_int(val: str) -> int | None:
            try:
                return int(float(val))
            except ValueError:
                return None

        gpus.append(
            {
                "name": parts[0],
                "vram_used_mb": _to_int(parts[1]),
                "vram_total_mb": _to_int(parts[2]),
                "utilization_percent": _to_int(parts[3]),
                "temperature_c": _to_int(parts[4]),
            }
        )
    return gpus


def _query_win32_display_devices() -> list[dict[str, Any]] | None:
    """List Windows display adapters via win32api.EnumDisplayDevices without spawning any shell."""
    win32api = _safe_import("win32api")
    if win32api is None:
        return None
    gpus: list[dict[str, Any]] = []
    seen: set[str] = set()
    idx = 0
    while idx < 16:
        try:
            dev = win32api.EnumDisplayDevices(None, idx)
        except Exception:
            break
        idx += 1
        name = str(getattr(dev, "DeviceString", "") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        gpus.append(
            {
                "name": name,
                "vram_used_mb": None,
                "vram_total_mb": None,
                "utilization_percent": None,
                "temperature_c": None,
            }
        )
    return gpus if gpus else None


def _collect_local_gpu_diagnostics(platform_name: str) -> dict[str, Any]:
    """Query GPU summary via nvidia-smi (or Win32 display devices), falling back cleanly."""
    nvidia_gpus = _query_nvidia_smi()
    if nvidia_gpus:
        return {
            "platform": platform_name,
            "available": True,
            "source": "nvidia-smi",
            "gpus": nvidia_gpus,
            "message": None,
        }
    if platform_name == "windows":
        win_gpus = _query_win32_display_devices()
        if win_gpus:
            return {
                "platform": platform_name,
                "available": True,
                "source": "win32_display_devices",
                "gpus": win_gpus,
                "message": "Odczytano nazwy kart graficznych przez Win32 (szczegóły VRAM wymagają nvidia-smi).",
            }
    return {
        "platform": platform_name,
        "available": False,
        "source": "unavailable",
        "gpus": [],
        "message": "Brak dostępnego narzędzia diagnostycznego GPU (nvidia-smi / Win32) w tym środowisku.",
    }


# ---------------------------------------------------------------------------
# Platform Abstraction Layer
# ---------------------------------------------------------------------------


class WindowsPlatformAdapter(ABC):
    """Abstract platform adapter for Deep Windows Control operations."""

    @property
    @abstractmethod
    def platform_name(self) -> str:
        """Canonical platform identifier (e.g. 'windows' or 'linux')."""

    @abstractmethod
    def list_windows(self) -> dict[str, Any]:
        """Enumerate visible top-level windows and connected monitors."""

    @abstractmethod
    def move_or_snap_window(
        self,
        *,
        action: Literal["move", "snap"],
        title: str,
        monitor_index: int | None = None,
        snap_position: Literal["left", "right", "maximize", "center"] | None = None,
    ) -> dict[str, Any]:
        """Move and/or snap a matching window onto the target monitor."""

    @abstractmethod
    def audio_control(
        self,
        *,
        action: Literal["get", "set", "mute", "unmute"],
        volume: int | None = None,
        app_name: str | None = None,
    ) -> dict[str, Any]:
        """Read or adjust master or per-application audio mixer volume/mute."""

    @abstractmethod
    def list_top_processes(
        self,
        *,
        sort_by: Literal["cpu", "ram"] = "ram",
        limit: int = 10,
    ) -> dict[str, Any]:
        """Return top running processes sorted by RAM or CPU."""

    @abstractmethod
    def get_process_by_pid(self, pid: int) -> dict[str, Any] | None:
        """Resolve a single process by PID (returns None if not found)."""

    @abstractmethod
    def find_processes_by_name(self, process_name: str) -> list[dict[str, Any]]:
        """Find running processes matching ``process_name`` (case-insensitive, with/without .exe)."""

    @abstractmethod
    def terminate_process(
        self,
        *,
        process_name: str | None = None,
        pid: int | None = None,
    ) -> dict[str, Any]:
        """Terminate a non-critical process by PID or process name."""

    @abstractmethod
    def read_clipboard(self) -> dict[str, Any]:
        """Read plain text from the OS clipboard (tool layer always masks secrets)."""

    @abstractmethod
    def write_clipboard(self, text: str) -> dict[str, Any]:
        """Write plain text to the OS clipboard."""

    @abstractmethod
    def get_network_diagnostics(self) -> dict[str, Any]:
        """Collect local network interface & address diagnostics."""

    @abstractmethod
    def get_gpu_diagnostics(self) -> dict[str, Any]:
        """Collect local GPU diagnostics."""


class Win32WindowsPlatformAdapter(WindowsPlatformAdapter):
    """Windows 11 implementation backed by pywin32, pycaw/COM, psutil, and nvidia-smi."""

    @property
    def platform_name(self) -> str:
        return "windows"

    def _enumerate_monitors(self, win32api: Any) -> list[dict[str, Any]]:
        raw_monitors: list[dict[str, Any]] = []
        for hmon, _hdc, rect in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(hmon)
            mon_rect = info.get("Monitor", rect)
            work_rect = info.get("Work", mon_rect)
            is_primary = bool(info.get("Flags", 0) & 1)
            raw_monitors.append(
                {
                    "primary": is_primary,
                    "bounds": {
                        "left": int(mon_rect[0]),
                        "top": int(mon_rect[1]),
                        "right": int(mon_rect[2]),
                        "bottom": int(mon_rect[3]),
                    },
                    "work_area": {
                        "left": int(work_rect[0]),
                        "top": int(work_rect[1]),
                        "right": int(work_rect[2]),
                        "bottom": int(work_rect[3]),
                    },
                }
            )
        raw_monitors.sort(key=lambda m: (not m["primary"], m["bounds"]["left"], m["bounds"]["top"]))
        for idx, mon in enumerate(raw_monitors, start=1):
            mon["index"] = idx
        return raw_monitors

    @staticmethod
    def _monitor_index_for_rect(rect: tuple[int, int, int, int], monitors: list[dict[str, Any]]) -> int:
        cx = (rect[0] + rect[2]) // 2
        cy = (rect[1] + rect[3]) // 2
        for mon in monitors:
            b = mon["bounds"]
            if b["left"] <= cx < b["right"] and b["top"] <= cy < b["bottom"]:
                return int(mon["index"])
        return 1 if monitors else 0

    def list_windows(self) -> dict[str, Any]:
        win32gui = _safe_import("win32gui")
        win32api = _safe_import("win32api")
        win32process = _safe_import("win32process")
        if win32gui is None or win32api is None or win32process is None:
            return {
                "platform": self.platform_name,
                "supported": False,
                "windows": [],
                "monitors": [],
                "message": "Biblioteka pywin32 (win32gui/win32api/win32process) nie jest zainstalowana.",
            }

        monitors = self._enumerate_monitors(win32api)
        pid_name_cache: dict[int, str] = {}
        windows: list[dict[str, Any]] = []

        def _enum_cb(hwnd: int, _extra: Any) -> bool:
            try:
                if not win32gui.IsWindowVisible(hwnd):
                    return True
                title = (win32gui.GetWindowText(hwnd) or "").strip()
                if not title:
                    return True
                rect = win32gui.GetWindowRect(hwnd)
                if rect[2] - rect[0] <= 0 or rect[3] - rect[1] <= 0:
                    return True
                _tid, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid not in pid_name_cache:
                    proc = self.get_process_by_pid(int(pid))
                    pid_name_cache[pid] = str(proc["name"]) if proc else ""
                windows.append(
                    {
                        "hwnd": int(hwnd),
                        "title": title,
                        "pid": int(pid),
                        "process_name": pid_name_cache[pid],
                        "rect": {
                            "left": int(rect[0]),
                            "top": int(rect[1]),
                            "right": int(rect[2]),
                            "bottom": int(rect[3]),
                        },
                        "monitor_index": self._monitor_index_for_rect(rect, monitors),
                    }
                )
            except Exception:
                return True
            return True

        win32gui.EnumWindows(_enum_cb, None)
        return {
            "platform": self.platform_name,
            "supported": True,
            "windows": windows,
            "monitors": monitors,
            "message": None,
        }

    def move_or_snap_window(
        self,
        *,
        action: Literal["move", "snap"],
        title: str,
        monitor_index: int | None = None,
        snap_position: Literal["left", "right", "maximize", "center"] | None = None,
    ) -> dict[str, Any]:
        win32gui = _safe_import("win32gui")
        win32con = _safe_import("win32con")
        if win32gui is None or win32con is None:
            return {
                "platform": self.platform_name,
                "supported": False,
                "moved": False,
                "action": action,
                "title": title,
                "monitor_index": monitor_index,
                "snap_position": snap_position,
                "message": "Biblioteka pywin32 (win32gui/win32con) nie jest zainstalowana.",
            }

        listing = self.list_windows()
        if not listing.get("supported"):
            return {
                "platform": self.platform_name,
                "supported": False,
                "moved": False,
                "action": action,
                "title": title,
                "monitor_index": monitor_index,
                "snap_position": snap_position,
                "message": listing.get("message"),
            }

        monitors: list[dict[str, Any]] = listing["monitors"]
        if not monitors:
            raise ToolExecutionError("Nie wykryto żadnego aktywnego monitora.")

        if monitor_index is not None and not (1 <= monitor_index <= len(monitors)):
            raise ToolExecutionError(
                f"Nieprawidłowy numer monitora: {monitor_index} (dostępne monitory: 1–{len(monitors)})."
            )

        needle = title.strip().lower()
        matched: dict[str, Any] | None = None
        for win in listing["windows"]:
            w_title = str(win.get("title", "")).lower()
            w_proc = str(win.get("process_name", "")).lower()
            if needle == w_title or needle == w_proc or needle == w_proc.removesuffix(".exe"):
                matched = win
                break
        if matched is None:
            for win in listing["windows"]:
                w_title = str(win.get("title", "")).lower()
                w_proc = str(win.get("process_name", "")).lower()
                if needle in w_title or needle in w_proc:
                    matched = win
                    break
        if matched is None:
            raise ToolExecutionError(f"Nie znaleziono widocznego okna pasującego do '{title}'.")

        target_mon_idx = monitor_index or int(matched.get("monitor_index") or 1)
        if not (1 <= target_mon_idx <= len(monitors)):
            target_mon_idx = 1
        target_mon = monitors[target_mon_idx - 1]
        wa = target_mon["work_area"]
        wa_l, wa_t, wa_r, wa_b = wa["left"], wa["top"], wa["right"], wa["bottom"]
        wa_w = max(200, wa_r - wa_l)
        wa_h = max(200, wa_b - wa_t)

        effective_snap = snap_position or ("maximize" if action == "snap" else "center")
        cur = matched["rect"]
        cur_w = min(max(300, cur["right"] - cur["left"]), wa_w)
        cur_h = min(max(200, cur["bottom"] - cur["top"]), wa_h)

        if effective_snap == "left":
            x, y, w, h = wa_l, wa_t, wa_w // 2, wa_h
        elif effective_snap == "right":
            x, y, w, h = wa_l + (wa_w // 2), wa_t, wa_w - (wa_w // 2), wa_h
        elif effective_snap == "maximize":
            x, y, w, h = wa_l, wa_t, wa_w, wa_h
        else:  # center
            x = wa_l + (wa_w - cur_w) // 2
            y = wa_t + (wa_h - cur_h) // 2
            w, h = cur_w, cur_h

        hwnd = int(matched["hwnd"])
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.MoveWindow(hwnd, int(x), int(y), int(w), int(h), True)
        if effective_snap == "maximize":
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)

        return {
            "platform": self.platform_name,
            "supported": True,
            "moved": True,
            "action": action,
            "hwnd": hwnd,
            "title": matched["title"],
            "process_name": matched["process_name"],
            "monitor_index": target_mon_idx,
            "snap_position": effective_snap,
            "rect": {"left": int(x), "top": int(y), "right": int(x + w), "bottom": int(y + h)},
            "message": None,
        }

    def audio_control(
        self,
        *,
        action: Literal["get", "set", "mute", "unmute"],
        volume: int | None = None,
        app_name: str | None = None,
    ) -> dict[str, Any]:
        pycaw_mod = _safe_import("pycaw.pycaw")
        comtypes_mod = _safe_import("comtypes")
        ctypes_mod = _safe_import("ctypes")
        if pycaw_mod is None or comtypes_mod is None or ctypes_mod is None:
            return {
                "platform": self.platform_name,
                "supported": False,
                "action": action,
                "app_name": app_name,
                "volume": None,
                "muted": None,
                "message": "Biblioteki pycaw/comtypes nie są zainstalowane — sterowanie mikserem audio jest niedostępne.",
            }

        AudioUtilities = pycaw_mod.AudioUtilities
        IAudioEndpointVolume = pycaw_mod.IAudioEndpointVolume
        ISimpleAudioVolume = pycaw_mod.ISimpleAudioVolume

        comtypes_mod.CoInitialize()
        try:
            if not app_name:
                devices = AudioUtilities.GetSpeakers()
                endpoint = getattr(devices, "EndpointVolume", None)
                if endpoint is None:
                    interface = devices.Activate(
                        IAudioEndpointVolume._iid_, comtypes_mod.CLSCTX_ALL, None
                    )
                    endpoint = ctypes_mod.cast(interface, ctypes_mod.POINTER(IAudioEndpointVolume))

                if action == "set":
                    if volume is None:
                        raise ToolExecutionError("Brak parametru 'volume' dla akcji 'set'.")
                    endpoint.SetMasterVolumeLevelScalar(max(0.0, min(1.0, volume / 100.0)), None)
                elif action == "mute":
                    endpoint.SetMute(1, None)
                elif action == "unmute":
                    endpoint.SetMute(0, None)

                current_vol = int(round(float(endpoint.GetMasterVolumeLevelScalar()) * 100))
                current_muted = bool(endpoint.GetMute())
                return {
                    "platform": self.platform_name,
                    "supported": True,
                    "action": action,
                    "target": "master",
                    "app_name": None,
                    "volume": current_vol,
                    "muted": current_muted,
                    "message": None,
                }

            needle = normalize_process_name(app_name)
            needle_stem = needle.removesuffix(".exe")
            sessions = AudioUtilities.GetAllSessions()
            matched_sessions: list[tuple[str, Any]] = []
            for session in sessions:
                proc = getattr(session, "Process", None)
                if proc is None:
                    continue
                try:
                    proc_name = normalize_process_name(proc.name())
                except Exception:
                    continue
                if (
                    proc_name == needle
                    or proc_name.removesuffix(".exe") == needle_stem
                    or needle_stem in proc_name
                ):
                    simple_vol = getattr(session, "SimpleAudioVolume", None)
                    if simple_vol is None:
                        simple_vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                    matched_sessions.append((proc_name, simple_vol))

            if not matched_sessions:
                raise ToolExecutionError(
                    f"Nie znaleziono aktywnej sesji audio dla aplikacji '{app_name}'."
                )

            last_vol = 0
            last_muted = False
            matched_names: list[str] = []
            for proc_name, simple_vol in matched_sessions:
                if action == "set":
                    if volume is None:
                        raise ToolExecutionError("Brak parametru 'volume' dla akcji 'set'.")
                    simple_vol.SetMasterVolume(max(0.0, min(1.0, volume / 100.0)), None)
                elif action == "mute":
                    simple_vol.SetMute(1, None)
                elif action == "unmute":
                    simple_vol.SetMute(0, None)
                last_vol = int(round(float(simple_vol.GetMasterVolume()) * 100))
                last_muted = bool(simple_vol.GetMute())
                if proc_name not in matched_names:
                    matched_names.append(proc_name)

            return {
                "platform": self.platform_name,
                "supported": True,
                "action": action,
                "target": "application",
                "app_name": app_name,
                "matched_processes": matched_names,
                "volume": last_vol,
                "muted": last_muted,
                "message": None,
            }
        finally:
            try:
                comtypes_mod.CoUninitialize()
            except Exception:
                pass

    def _all_processes(self) -> list[dict[str, Any]]:
        via_psutil = _query_processes_via_psutil()
        if via_psutil is not None:
            return via_psutil
        return _query_processes_via_tasklist()

    def list_top_processes(
        self,
        *,
        sort_by: Literal["cpu", "ram"] = "ram",
        limit: int = 10,
    ) -> dict[str, Any]:
        procs = self._all_processes()
        key_fn = (
            (lambda p: (float(p.get("cpu_percent", 0.0)), float(p.get("memory_mb", 0.0))))
            if sort_by == "cpu"
            else (lambda p: (float(p.get("memory_mb", 0.0)), float(p.get("cpu_percent", 0.0))))
        )
        procs.sort(key=key_fn, reverse=True)
        return {
            "platform": self.platform_name,
            "supported": True,
            "sort_by": sort_by,
            "limit": limit,
            "processes": procs[:limit],
            "total_scanned": len(procs),
            "message": None,
        }

    def get_process_by_pid(self, pid: int) -> dict[str, Any] | None:
        psutil = _safe_import("psutil")
        if psutil is not None:
            try:
                p = psutil.Process(pid)
                return {"pid": int(p.pid), "name": str(p.name())}
            except Exception:
                return None
        for item in _query_processes_via_tasklist():
            if item["pid"] == pid:
                return {"pid": item["pid"], "name": item["name"]}
        return None

    def find_processes_by_name(self, process_name: str) -> list[dict[str, Any]]:
        needle = normalize_process_name(process_name)
        needle_stem = needle.removesuffix(".exe")
        matches: list[dict[str, Any]] = []
        for item in self._all_processes():
            pname = normalize_process_name(str(item.get("name", "")))
            if pname == needle or pname.removesuffix(".exe") == needle_stem:
                matches.append({"pid": int(item["pid"]), "name": str(item["name"])})
        return matches

    def terminate_process(
        self,
        *,
        process_name: str | None = None,
        pid: int | None = None,
    ) -> dict[str, Any]:
        # Third-layer defense-in-depth critical process guard.
        if is_critical_process_name(process_name) or is_critical_pid(pid):
            raise ToolExecutionError(
                "Zablokowano (R4): nie wolno zamykać krytycznego procesu systemowego."
            )

        targets: list[dict[str, Any]] = []
        if pid is not None:
            found = self.get_process_by_pid(pid)
            if found is None:
                raise ToolExecutionError(f"Nie znaleziono procesu o PID {pid}.")
            if is_critical_pid(found["pid"]) or is_critical_process_name(found["name"]):
                raise ToolExecutionError(
                    f"Zablokowano (R4): proces '{found['name']}' (PID {found['pid']}) jest krytyczny."
                )
            targets.append(found)
        elif process_name:
            matches = self.find_processes_by_name(process_name)
            if not matches:
                raise ToolExecutionError(f"Nie znaleziono uruchomionego procesu '{process_name}'.")
            for proc in matches:
                if is_critical_pid(proc["pid"]) or is_critical_process_name(proc["name"]):
                    raise ToolExecutionError(
                        f"Zablokowano (R4): proces '{proc['name']}' (PID {proc['pid']}) jest krytyczny."
                    )
            targets.extend(matches)
        else:
            raise ToolExecutionError("Wymagany parametr 'process_name' lub 'pid'.")

        terminated: list[dict[str, Any]] = []
        psutil = _safe_import("psutil")
        if psutil is not None:
            for proc in targets:
                try:
                    p = psutil.Process(int(proc["pid"]))
                    p.terminate()
                    try:
                        p.wait(timeout=3.0)
                    except Exception:
                        pass
                    terminated.append({"pid": int(proc["pid"]), "name": str(proc["name"])})
                except Exception as exc:
                    raise ToolExecutionError(
                        f"Nie udało się zakończyć procesu '{proc['name']}' (PID {proc['pid']}): {exc}"
                    ) from exc
        else:
            win32api = _safe_import("win32api")
            win32con = _safe_import("win32con")
            if win32api is None or win32con is None:
                return {
                    "platform": self.platform_name,
                    "supported": False,
                    "terminated": [],
                    "message": "Brak bibliotek psutil oraz pywin32 do zakończenia procesu.",
                }
            for proc in targets:
                handle = None
                try:
                    handle = win32api.OpenProcess(win32con.PROCESS_TERMINATE, False, int(proc["pid"]))
                    win32api.TerminateProcess(handle, 1)
                    terminated.append({"pid": int(proc["pid"]), "name": str(proc["name"])})
                except Exception as exc:
                    raise ToolExecutionError(
                        f"Nie udało się zakończyć procesu '{proc['name']}' (PID {proc['pid']}): {exc}"
                    ) from exc
                finally:
                    if handle is not None:
                        try:
                            win32api.CloseHandle(handle)
                        except Exception:
                            pass

        return {
            "platform": self.platform_name,
            "supported": True,
            "terminated": terminated,
            "count": len(terminated),
            "message": None,
        }

    def read_clipboard(self) -> dict[str, Any]:
        win32clipboard = _safe_import("win32clipboard")
        win32con = _safe_import("win32con")
        if win32clipboard is None or win32con is None:
            return {
                "platform": self.platform_name,
                "supported": False,
                "text": "",
                "message": "Biblioteka pywin32 (win32clipboard) nie jest zainstalowana.",
            }
        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                raw = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                text = str(raw) if raw is not None else ""
            else:
                text = ""
        finally:
            win32clipboard.CloseClipboard()
        return {
            "platform": self.platform_name,
            "supported": True,
            "text": text,
            "message": None,
        }

    def write_clipboard(self, text: str) -> dict[str, Any]:
        win32clipboard = _safe_import("win32clipboard")
        win32con = _safe_import("win32con")
        if win32clipboard is None or win32con is None:
            return {
                "platform": self.platform_name,
                "supported": False,
                "written": False,
                "message": "Biblioteka pywin32 (win32clipboard) nie jest zainstalowana.",
            }
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        finally:
            win32clipboard.CloseClipboard()
        return {
            "platform": self.platform_name,
            "supported": True,
            "written": True,
            "message": None,
        }

    def get_network_diagnostics(self) -> dict[str, Any]:
        return _collect_local_network_diagnostics(self.platform_name)

    def get_gpu_diagnostics(self) -> dict[str, Any]:
        return _collect_local_gpu_diagnostics(self.platform_name)


class LinuxFallbackPlatformAdapter(WindowsPlatformAdapter):
    """Honest, safe fallback adapter for non-Windows environments (e.g. Ubuntu CI/devbox)."""

    @property
    def platform_name(self) -> str:
        return "linux"

    def list_windows(self) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": False,
            "windows": [],
            "monitors": [],
            "message": (
                "Zarządzanie oknami i monitorami (Win32) wymaga Windows 11; "
                "w środowisku Linux dostępny jest wyłącznie tryb diagnostyczny."
            ),
        }

    def move_or_snap_window(
        self,
        *,
        action: Literal["move", "snap"],
        title: str,
        monitor_index: int | None = None,
        snap_position: Literal["left", "right", "maximize", "center"] | None = None,
    ) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": False,
            "moved": False,
            "action": action,
            "title": title,
            "monitor_index": monitor_index,
            "snap_position": snap_position,
            "message": (
                "Przenoszenie i dokowanie okien (Win32) nie jest obsługiwane na platformie Linux "
                "(funkcja dostępna wyłącznie na Windows 11)."
            ),
        }

    def audio_control(
        self,
        *,
        action: Literal["get", "set", "mute", "unmute"],
        volume: int | None = None,
        app_name: str | None = None,
    ) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": False,
            "action": action,
            "target": "application" if app_name else "master",
            "app_name": app_name,
            "volume": None,
            "muted": None,
            "message": (
                "Mikser audio Windows (WASAPI/pycaw) nie jest dostępny na platformie Linux "
                "(funkcja dostępna wyłącznie na Windows 11)."
            ),
        }

    def _all_processes(self) -> list[dict[str, Any]]:
        via_psutil = _query_processes_via_psutil()
        if via_psutil is not None:
            return via_psutil
        return _query_processes_via_procfs()

    def list_top_processes(
        self,
        *,
        sort_by: Literal["cpu", "ram"] = "ram",
        limit: int = 10,
    ) -> dict[str, Any]:
        procs = self._all_processes()
        key_fn = (
            (lambda p: (float(p.get("cpu_percent", 0.0)), float(p.get("memory_mb", 0.0))))
            if sort_by == "cpu"
            else (lambda p: (float(p.get("memory_mb", 0.0)), float(p.get("cpu_percent", 0.0))))
        )
        procs.sort(key=key_fn, reverse=True)
        return {
            "platform": self.platform_name,
            "supported": True,
            "sort_by": sort_by,
            "limit": limit,
            "processes": procs[:limit],
            "total_scanned": len(procs),
            "message": None if procs else "Nie udało się odczytać listy procesów w tym środowisku.",
        }

    def get_process_by_pid(self, pid: int) -> dict[str, Any] | None:
        psutil = _safe_import("psutil")
        if psutil is not None:
            try:
                p = psutil.Process(pid)
                return {"pid": int(p.pid), "name": str(p.name())}
            except Exception:
                return None
        comm = Path(f"/proc/{pid}/comm")
        if comm.is_file():
            try:
                name = comm.read_text(encoding="utf-8", errors="ignore").strip()
                if name:
                    return {"pid": pid, "name": name}
            except OSError:
                return None
        return None

    def find_processes_by_name(self, process_name: str) -> list[dict[str, Any]]:
        needle = normalize_process_name(process_name)
        needle_stem = needle.removesuffix(".exe")
        matches: list[dict[str, Any]] = []
        for item in self._all_processes():
            pname = normalize_process_name(str(item.get("name", "")))
            if pname == needle or pname.removesuffix(".exe") == needle_stem:
                matches.append({"pid": int(item["pid"]), "name": str(item["name"])})
        return matches

    def terminate_process(
        self,
        *,
        process_name: str | None = None,
        pid: int | None = None,
    ) -> dict[str, Any]:
        if is_critical_process_name(process_name) or is_critical_pid(pid):
            raise ToolExecutionError(
                "Zablokowano (R4): nie wolno zamykać krytycznego procesu systemowego."
            )
        if pid is not None:
            resolved = self.get_process_by_pid(pid)
            if resolved and (
                is_critical_pid(resolved["pid"]) or is_critical_process_name(resolved["name"])
            ):
                raise ToolExecutionError(
                    f"Zablokowano (R4): proces '{resolved['name']}' (PID {pid}) jest krytyczny."
                )
        return {
            "platform": self.platform_name,
            "supported": False,
            "terminated": [],
            "count": 0,
            "message": (
                "Zamykanie procesów Windows (Win32) nie jest wykonywane na platformie Linux "
                "(tryb bezpiecznego fallbacku)."
            ),
        }

    def read_clipboard(self) -> dict[str, Any]:
        return {
            "platform": self.platform_name,
            "supported": False,
            "text": "",
            "message": "Odczyt schowka Windows (Win32) nie jest dostępny na platformie Linux.",
        }

    def write_clipboard(self, text: str) -> dict[str, Any]:
        _ = text
        return {
            "platform": self.platform_name,
            "supported": False,
            "written": False,
            "message": "Zapis schowka Windows (Win32) nie jest dostępny na platformie Linux.",
        }

    def get_network_diagnostics(self) -> dict[str, Any]:
        return _collect_local_network_diagnostics(self.platform_name)

    def get_gpu_diagnostics(self) -> dict[str, Any]:
        return _collect_local_gpu_diagnostics(self.platform_name)


def resolve_platform_adapter(ctx: ToolExecutionContext) -> WindowsPlatformAdapter:
    """Return injected adapter from ``ctx`` or the OS-appropriate default adapter."""
    if ctx.deep_windows_adapter is not None:
        return ctx.deep_windows_adapter
    if os.name == "nt":
        return Win32WindowsPlatformAdapter()
    return LinuxFallbackPlatformAdapter()


def _always_available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return True, None


# ---------------------------------------------------------------------------
# 1. windows.windows (R1)
# ---------------------------------------------------------------------------


ACTIVE_WINDOW = "aktywne okno"

_APP_SUFFIXES: tuple[tuple[str, str], ...] = (
    ("mozilla firefox", "Firefox"),
    ("google chrome", "Chrome"),
    ("microsoft edge", "Edge"),
    ("visual studio code", "VS Code"),
    ("windows terminal", "Windows Terminal"),
    ("eksplorator plików", "Eksplorator plików"),
    ("file explorer", "File Explorer"),
    ("notatnik", "Notatnik"),
    ("notepad", "Notepad"),
    ("kalkulator", "Kalkulator"),
    ("calculator", "Calculator"),
    ("spotify", "Spotify"),
    ("discord", "Discord"),
    ("steam", "Steam"),
)
_SNAP_PL: dict[str, str] = {
    "left": "po lewej",
    "right": "po prawej",
    "maximize": "pełny ekran",
    "center": "na środek",
}


def short_window_name(title: str | None, process_name: str | None = None) -> str:
    """Short human program name for Orb/TTS instead of a full browser tab title."""
    proc = (process_name or "").strip()
    if proc:
        return short_process_name(proc)
    raw = redact_text((title or "").strip())
    if not raw:
        return "okno"
    for sep in (" — ", " – ", " - "):
        if sep in raw:
            tail = raw.rsplit(sep, 1)[-1].strip()
            low = tail.lower()
            for needle, pretty in _APP_SUFFIXES:
                if needle in low:
                    return pretty
            if 2 <= len(tail) <= 32:
                return tail
    low = raw.lower()
    for needle, pretty in _APP_SUFFIXES:
        if needle in low:
            return pretty
    return raw[:36]


def _find_window(title: str, ctx: ToolExecutionContext, *, wait: float = 0.0) -> Window | None:
    if title.lower() == ACTIVE_WINDOW:
        return ctx.computer.backend.user_window()
    return ctx.computer.find_window(title, wait=wait)


def _describe_window(window: Window) -> dict[str, Any]:
    return {"title": redact_text(window.title), "process_name": window.process_name, "rect": list(window.rect)}


def _window_action(args: WindowsManageArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    """'active', 'focus' and 'minimize' through the guarded Computer Control backend."""
    if ctx.computer is None:
        message = "Ta akcja na oknach działa tylko w Windows."
        return {"action": args.action, "platform": "linux", "supported": False, "message": message, "summary": message}
    result: dict[str, Any] = {"action": args.action, "platform": "windows", "supported": True, "message": None}
    window = _find_window((args.title or ACTIVE_WINDOW).strip(), ctx, wait=3.0)
    if window is None:
        raise ToolExecutionError(f"Nie znaleziono okna pasującego do '{args.title or ACTIVE_WINDOW}'.")
    result |= {"window": _describe_window(window)}
    name = short_window_name(result["window"]["title"], window.process_name)
    if args.action == "active":
        return result | {"moved": True, "summary": f"Aktywne okno: {name}."}
    if args.action == "focus":
        ctx.computer.focus(window)
        return result | {"moved": True, "summary": f"Przełączono na {name}."}
    done = ctx.computer.backend.minimize(window.hwnd)
    return result | {"moved": done, "summary": f"Zminimalizowano {name}."}


def _windows_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, WindowsManageArgs)
    if args.action in ("active", "focus", "minimize"):
        title = (args.title or "").strip()
        if args.action == "focus" and (not title or classify_sensitive_window(window_title=title).blocked):
            return ScopeAssessment(
                allowed=False,
                scope_path="windows:windows",
                target_resources=("windows",),
                expected_effect="Zablokowano.",
                denial_reason=(
                    "Zablokowano (R4): to okno jest wrażliwe." if title else "Podaj nazwę okna ('title')."
                ),
            )
        effects = {"active": "Odczyt aktywnego okna", "focus": "Przejście do okna", "minimize": "Minimalizacja okna"}
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:windows",
            target_resources=(title or ACTIVE_WINDOW,),
            expected_effect=f"{effects[args.action]}: {title or ACTIVE_WINDOW}.",
        )
    if args.action in ("move", "snap"):
        if not args.title or not args.title.strip():
            return ScopeAssessment(
                allowed=False,
                scope_path="windows:windows",
                target_resources=("windows",),
                expected_effect="Brak wskazanego okna do przeniesienia lub zadokowania.",
                denial_reason=(
                    f"Akcja '{args.action}' wymaga podania fragmentu tytułu okna lub nazwy procesu ('title')."
                ),
            )
        if args.action == "move" and args.monitor_index is None and args.snap_position is None:
            return ScopeAssessment(
                allowed=False,
                scope_path="windows:windows",
                target_resources=(args.title.strip(),),
                expected_effect="Brak celu przeniesienia okna.",
                denial_reason=(
                    "Akcja 'move' wymaga podania 'monitor_index' (1–16) lub 'snap_position'."
                ),
            )
        target = args.title.strip()
        mon_desc = f" na monitor {args.monitor_index}" if args.monitor_index else ""
        snap_desc = f" (pozycja: {args.snap_position})" if args.snap_position else ""
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:windows",
            target_resources=(target,),
            expected_effect=f"Zmiana położenia okna '{target}'{mon_desc}{snap_desc}.",
        )

    return ScopeAssessment(
        allowed=True,
        scope_path="windows:windows",
        target_resources=("windows", "monitors"),
        expected_effect="Odczyt listy widocznych okien i podłączonych monitorów.",
    )


def _windows_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, WindowsManageArgs)
    adapter = resolve_platform_adapter(ctx)
    if args.action == "list":
        res = adapter.list_windows()
        windows = res.get("windows", [])
        monitors = res.get("monitors", [])
        if not res.get("supported"):
            summary = str(res.get("message") or "Zarządzanie oknami niedostępne na tej platformie.")
        else:
            summary = f"Wykryto {len(windows)} widocznych okien na {len(monitors)} monitorach."
        return {
            "action": "list",
            "platform": res.get("platform", adapter.platform_name),
            "supported": bool(res.get("supported")),
            "windows": windows,
            "monitors": monitors,
            "window_count": len(windows),
            "monitor_count": len(monitors),
            "message": res.get("message"),
            "summary": summary,
        }

    if args.action in ("active", "focus", "minimize"):
        return _window_action(args, ctx)

    assert args.title is not None
    title = args.title.strip()
    # Resolves Polish program names and waits for a program that was started a moment ago.
    if ctx.computer is not None and ctx.deep_windows_adapter is None:
        found = _find_window(title, ctx, wait=3.0)
        title = found.title if found is not None and found.title else title
    res = adapter.move_or_snap_window(
        action=args.action,
        title=title,
        monitor_index=args.monitor_index,
        snap_position=args.snap_position,
    )
    if not res.get("supported"):
        summary = str(res.get("message") or "Przenoszenie okien niedostępne na tej platformie.")
    else:
        mon = res.get("monitor_index")
        pos = res.get("snap_position")
        short_name = short_window_name(str(res.get("title") or args.title), res.get("process_name"))
        if args.action == "move" or pos is None or (args.monitor_index is not None and args.snap_position is None):
            summary = f"Przeniesiono {short_name} na monitor {mon}."
        elif pos == "maximize":
            summary = f"Zmaksymalizowano {short_name}."
        else:
            pos_pl = _SNAP_PL.get(str(pos), str(pos))
            summary = (
                f"Przeniesiono {short_name} na monitor {mon} ({pos_pl})."
                if args.monitor_index is not None
                else f"Ustawiono {short_name} {pos_pl}."
            )
    return {
        **res,
        "action": args.action,
        "platform": res.get("platform", adapter.platform_name),
        "supported": bool(res.get("supported")),
        "summary": summary,
    }


def _windows_verifier(
    args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, WindowsManageArgs)
    if "supported" not in output or "platform" not in output:
        return VerificationOutcome(False, "Brak metadanych platformy w wyniku zarządzania oknami.")
    if not output["supported"]:
        if output.get("moved") is True:
            return VerificationOutcome(False, "Nieprawidłowy stan fallbacku: oznaczono ruch okna jako wykonany.")
        return VerificationOutcome(True, "Zweryfikowano jawny komunikat fallbacku dla zarządzania oknami.")
    if args.action == "list":
        if not isinstance(output.get("windows"), list) or not isinstance(output.get("monitors"), list):
            return VerificationOutcome(False, "Niepoprawny format listy okien lub monitorów.")
        return VerificationOutcome(True, "Lista okien i monitorów zweryfikowana.")
    if output.get("moved") is not True:
        return VerificationOutcome(False, "Nie potwierdzono zmiany położenia okna.")
    return VerificationOutcome(True, "Zmiana położenia okna zweryfikowana.")


# ---------------------------------------------------------------------------
# 2. windows.audio (R1)
# ---------------------------------------------------------------------------


def _audio_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, AudioMixerArgs)
    if args.action == "set" and args.volume is None:
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:audio",
            target_resources=(args.app_name or "master",),
            expected_effect="Brak docelowego poziomu głośności.",
            denial_reason="Akcja 'set' wymaga podania parametru 'volume' w zakresie 0–100.",
        )
    target = args.app_name.strip() if args.app_name else "master"
    if args.action == "get":
        effect = f"Odczyt poziomu głośności i wyciszenia dla '{target}'."
    elif args.action == "set":
        effect = f"Ustawienie głośności dla '{target}' na {args.volume}%."
    elif args.action == "mute":
        effect = f"Wyciszenie dźwięku dla '{target}'."
    else:
        effect = f"Wyłączenie wyciszenia dźwięku dla '{target}'."
    return ScopeAssessment(
        allowed=True,
        scope_path="windows:audio",
        target_resources=(f"audio:{target}",),
        expected_effect=effect,
    )


def _audio_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, AudioMixerArgs)
    adapter = resolve_platform_adapter(ctx)
    res = adapter.audio_control(
        action=args.action,
        volume=args.volume,
        app_name=args.app_name.strip() if args.app_name else None,
    )
    if not res.get("supported"):
        summary = str(res.get("message") or "Mikser audio niedostępny na tej platformie.")
    else:
        target_label = res.get("app_name") or "system (master)"
        vol = res.get("volume")
        muted = res.get("muted")
        state = "wyciszony" if muted else "aktywny"
        summary = f"Audio [{target_label}]: głośność {vol}%, stan: {state}."
    return {
        **res,
        "action": args.action,
        "platform": res.get("platform", adapter.platform_name),
        "supported": bool(res.get("supported")),
        "summary": summary,
    }


def _audio_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if "supported" not in output or "platform" not in output:
        return VerificationOutcome(False, "Brak metadanych platformy w wyniku miksera audio.")
    if not output["supported"]:
        return VerificationOutcome(True, "Zweryfikowano jawny fallback miksera audio.")
    vol = output.get("volume")
    if not isinstance(vol, int) or not (0 <= vol <= 100):
        return VerificationOutcome(False, "Niepoprawny poziom głośności w odpowiedzi miksera audio.")
    return VerificationOutcome(True, "Stan miksera audio zweryfikowany.")


# ---------------------------------------------------------------------------
# 3. windows.processes (R1 top, R2 normal terminate, R4 hard-blocked critical)
# ---------------------------------------------------------------------------


def _detect_critical_target(
    args: ProcessesArgs, adapter: WindowsPlatformAdapter
) -> tuple[bool, str]:
    """Check whether a terminate request targets any critical OS process by name or resolved PID."""
    if args.process_name and is_critical_process_name(args.process_name):
        return True, args.process_name.strip()

    if args.pid is not None:
        if is_critical_pid(args.pid):
            return True, f"PID {args.pid}"
        resolved = adapter.get_process_by_pid(args.pid)
        if resolved is not None:
            r_name = str(resolved.get("name", ""))
            r_pid = resolved.get("pid")
            if is_critical_pid(r_pid if isinstance(r_pid, int) else None) or is_critical_process_name(r_name):
                return True, f"{r_name} (PID {args.pid})"

    if args.process_name:
        try:
            matches = adapter.find_processes_by_name(args.process_name.strip())
        except Exception:
            matches = []
        for proc in matches:
            p_name = str(proc.get("name", ""))
            p_pid = proc.get("pid")
            if is_critical_pid(p_pid if isinstance(p_pid, int) else None) or is_critical_process_name(p_name):
                return True, f"{p_name} (PID {p_pid})"

    if args.process_name and args.pid is not None:
        return False, f"{args.process_name.strip()} (PID {args.pid})"
    if args.process_name:
        return False, args.process_name.strip()
    return False, f"PID {args.pid}"


def _processes_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, ProcessesArgs)
    if args.action == "top":
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:processes:read",
            target_resources=(f"processes:top:{args.sort_by}",),
            expected_effect=(
                f"Odczyt {args.limit} najbardziej obciążających procesów (sortowanie: {args.sort_by.upper()})."
            ),
            effective_risk_level=RiskLevel.R1,
            reversible_override=True,
        )

    # action == "terminate"
    if (not args.process_name or not args.process_name.strip()) and args.pid is None:
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:processes",
            target_resources=("processes",),
            expected_effect="Brak wskazanego procesu do zakończenia.",
            denial_reason="Akcja 'terminate' wymaga podania parametru 'process_name' lub 'pid'.",
        )

    adapter = resolve_platform_adapter(ctx)
    is_critical, target_label = _detect_critical_target(args, adapter)
    if is_critical:
        # Allowed=True with effective_risk_level=R4 ensures PermissionManager unconditionally
        # blocks at R4, logs `blocked_r4` in security_events, and prevents approval/bypass.
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:processes:critical",
            target_resources=(target_label,),
            expected_effect=(
                f"ZABLOKOWANA (R4) próba zakończenia krytycznego procesu systemowego: {target_label}."
            ),
            effective_risk_level=RiskLevel.R4,
            reversible_override=False,
            require_explicit_approval=True,
        )

    return ScopeAssessment(
        allowed=True,
        scope_path="windows:processes",
        target_resources=(target_label,),
        expected_effect=f"Zakończenie procesu '{target_label}' (operacja R2, nieodwracalna).",
        effective_risk_level=RiskLevel.R2,
        reversible_override=False,
    )


def _processes_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, ProcessesArgs)
    adapter = resolve_platform_adapter(ctx)
    if args.action == "top":
        res = adapter.list_top_processes(sort_by=args.sort_by, limit=args.limit)
        procs = res.get("processes", [])
        top_names = ", ".join(
            f"{p.get('name')} ({p.get('memory_mb', 0)} MB)" for p in procs[:3]
        ) or "brak danych"
        english = ctx.pc is not None and getattr(ctx.pc, "language", lambda: "pl")() == "en"
        return {
            **res,
            "action": "top",
            "platform": res.get("platform", adapter.platform_name),
            "supported": bool(res.get("supported")),
            "count": len(procs),
            "summary": f"Top {len(procs)} procesów ({args.sort_by.upper()}): {top_names}.",
            "spoken_summary": concise_process_spoken_summary(procs, sort_by=args.sort_by, english=english),
        }

    # Defense-in-depth denylist check inside handler before calling adapter.
    is_critical, target_label = _detect_critical_target(args, adapter)
    if is_critical:
        raise ToolExecutionError(
            f"Zablokowano (R4): proces '{target_label}' znajduje się na liście chronionych procesów krytycznych."
        )

    res = adapter.terminate_process(
        process_name=args.process_name.strip() if args.process_name else None,
        pid=args.pid,
    )
    terminated = res.get("terminated", [])
    if not res.get("supported"):
        summary = str(res.get("message") or "Zamykanie procesów niedostępne na tej platformie.")
    else:
        summary = f"Zakończono proces '{target_label}' (liczba zamkniętych instancji: {len(terminated)})."
    return {
        **res,
        "action": "terminate",
        "platform": res.get("platform", adapter.platform_name),
        "supported": bool(res.get("supported")),
        "summary": summary,
    }


def _processes_verifier(
    args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, ProcessesArgs)
    if "supported" not in output or "platform" not in output:
        return VerificationOutcome(False, "Brak metadanych platformy w wyniku narzędzia procesów.")
    if args.action == "top":
        if not isinstance(output.get("processes"), list):
            return VerificationOutcome(False, "Niepoprawny format listy procesów.")
        return VerificationOutcome(True, "Lista procesów zweryfikowana.")
    if not output["supported"]:
        return VerificationOutcome(True, "Zweryfikowano jawny fallback zamykania procesów.")
    if not isinstance(output.get("terminated"), list) or not output["terminated"]:
        return VerificationOutcome(False, "Nie potwierdzono zakończenia żadnego procesu.")
    return VerificationOutcome(True, "Zakończenie procesu zweryfikowane.")


# ---------------------------------------------------------------------------
# 4. windows.clipboard (R0 session history, R1 read with secret masking, R1 write with masked preview)
# ---------------------------------------------------------------------------


MAX_SESSION_ENTRIES = 10


def _clipboard_history(ctx: ToolExecutionContext) -> dict[str, Any]:
    """What was copied, without the texts: results of tools are saved in the database, the history never is."""
    history = getattr(ctx.pc, "clipboard_history", None)
    base = {"action": "clipboard_history_session", "platform": "windows", "supported": history is not None}
    if history is None or not history.enabled:
        text = "Historia schowka jest wyłączona. Włączysz ją w Ustawienia → Ogólne."
        return base | {"entries": [], "message": text, "summary": text}
    entries = history.entries()[:MAX_SESSION_ENTRIES]
    lines = [f"{datetime.fromtimestamp(item['at']):%H:%M:%S} · {item['source'] or '?'} · {item['chars']}" for item in entries]
    return base | {
        "entries": [{"at": item["at"], "source": item["source"], "chars": item["chars"]} for item in entries],
        "content": "\n".join(lines) or None,
        "message": None,
        "summary": f"Skopiowane teksty w tej sesji: {len(entries)}. Treść jest tylko w pamięci, w panelu Historia schowka (/clip).",
    }


def _clipboard_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, ClipboardArgs)
    if args.action == "clipboard_history_session":
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:clipboard:history",
            target_resources=("clipboard",),
            expected_effect="Odczyt listy ostatnio skopiowanych tekstów z pamięci, bez ich treści.",
        )
    if args.action == "read":
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:clipboard:read",
            target_resources=("clipboard",),
            expected_effect="Odczyt tekstu ze schowka z automatycznym maskowaniem wykrytych sekretów.",
            effective_risk_level=RiskLevel.R1,
            reversible_override=True,
        )

    # action == "write"
    if args.text is None or len(args.text) == 0:
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:clipboard:write",
            target_resources=("clipboard",),
            expected_effect="Brak tekstu do zapisania w schowku.",
            denial_reason="Akcja 'write' wymaga niepustego parametru 'text'.",
        )

    masked_preview = redact_text(args.text[:80])
    return ScopeAssessment(
        allowed=True,
        scope_path="windows:clipboard:write",
        target_resources=("clipboard",),
        expected_effect=(
            f"Zapis tekstu do schowka ({len(args.text)} znaków, podgląd: {masked_preview})."
        ),
        effective_risk_level=RiskLevel.R1,
        reversible_override=False,
    )


def _clipboard_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, ClipboardArgs)
    if args.action == "clipboard_history_session":
        return _clipboard_history(ctx)
    adapter = resolve_platform_adapter(ctx)
    if args.action == "read":
        res = adapter.read_clipboard()
        raw_text = str(res.get("text") or "")
        masked_text = redact_text(raw_text)
        redacted = masked_text != raw_text
        if not res.get("supported"):
            summary = str(res.get("message") or "Odczyt schowka niedostępny na tej platformie.")
        elif redacted:
            summary = (
                f"Ostrzeżenie: schowek zawiera hasło, klucz lub token. Zamaskowano. Znaki: {len(masked_text)}."
            )
        else:
            summary = f"Odczytano schowek ({len(masked_text)} znaków)."
        return {
            "action": "read",
            "platform": res.get("platform", adapter.platform_name),
            "supported": bool(res.get("supported")),
            "text": masked_text,
            "redacted": redacted,
            "length": len(masked_text),
            "message": res.get("message"),
            "summary": summary,
        }

    assert args.text is not None
    res = adapter.write_clipboard(args.text)
    raw_snippet = args.text[:120]
    masked_preview = redact_text(raw_snippet)
    redacted_preview = masked_preview != raw_snippet
    if not res.get("supported"):
        summary = str(res.get("message") or "Zapis schowka niedostępny na tej platformie.")
    else:
        summary = (
            f"Zapisano tekst w schowku ({len(args.text)} znaków, podgląd: {masked_preview})."
        )
    return {
        "action": "write",
        "platform": res.get("platform", adapter.platform_name),
        "supported": bool(res.get("supported")),
        "written": bool(res.get("written")),
        "length": len(args.text),
        "preview": masked_preview,
        "redacted": redacted_preview,
        "message": res.get("message"),
        "summary": summary,
    }


def _clipboard_verifier(
    args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, ClipboardArgs)
    if "supported" not in output or "platform" not in output:
        return VerificationOutcome(False, "Brak metadanych platformy w wyniku schowka.")
    if args.action == "clipboard_history_session":
        clean = all(set(item) == {"at", "source", "chars"} for item in output["entries"])
        return VerificationOutcome(clean, "Lista bez treści tekstów." if clean else "Wynik zawiera treść schowka.")
    if args.action == "read":
        text = output.get("text")
        if not isinstance(text, str) or not isinstance(output.get("redacted"), bool):
            return VerificationOutcome(False, "Niepoprawny format odczytu schowka.")
        if redact_text(text) != text:
            return VerificationOutcome(False, "Wykryto niezamaskowany sekret w wyniku odczytu schowka.")
        return VerificationOutcome(True, "Odczyt schowka i maskowanie sekretów zweryfikowane.")

    preview = str(output.get("preview") or "")
    summary = str(output.get("summary") or "")
    if redact_text(preview) != preview or redact_text(summary) != summary:
        return VerificationOutcome(False, "Wykryto niezamaskowany sekret w podglądzie zapisu schowka.")
    if not output["supported"]:
        if output.get("written") is True:
            return VerificationOutcome(False, "Nieprawidłowy stan fallbacku schowka.")
        return VerificationOutcome(True, "Zweryfikowano jawny fallback zapisu schowka.")
    if output.get("written") is not True:
        return VerificationOutcome(False, "Nie potwierdzono zapisu tekstu w schowku.")
    return VerificationOutcome(True, "Zapis tekstu w schowku zweryfikowany (z maskowaniem podglądu).")


# ---------------------------------------------------------------------------
# 5. windows.net_gpu_diag (R1)
# ---------------------------------------------------------------------------


def _net_gpu_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, NetGpuDiagArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path=f"windows:diagnostics:{args.scope}",
        target_resources=("network_interfaces", "gpu")
        if args.scope == "all"
        else (args.scope,),
        expected_effect=(
            f"Lokalna diagnostyka sieci i/lub GPU (zakres: {args.scope}, bez wysyłki pakietów zewnętrznych)."
        ),
    )


def _net_gpu_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, NetGpuDiagArgs)
    adapter = resolve_platform_adapter(ctx)
    network_data = (
        adapter.get_network_diagnostics() if args.scope in ("all", "network") else None
    )
    gpu_data = adapter.get_gpu_diagnostics() if args.scope in ("all", "gpu") else None

    parts: list[str] = []
    if network_data is not None:
        iface_cnt = int(network_data.get("interface_count", len(network_data.get("interfaces", []))))
        host = network_data.get("hostname", platform.node())
        parts.append(f"Sieć ({host}): {iface_cnt} interfejsów")
    if gpu_data is not None:
        gpus = gpu_data.get("gpus") or []
        if gpu_data.get("available") and gpus:
            first = gpus[0]
            vram = (
                f" ({first.get('vram_used_mb')}/{first.get('vram_total_mb')} MB VRAM)"
                if first.get("vram_total_mb")
                else ""
            )
            parts.append(f"GPU: {first.get('name')}{vram}")
        else:
            parts.append("GPU: brak dostępnych danych telemetrycznych")

    return {
        "scope": args.scope,
        "platform": adapter.platform_name,
        "network": network_data,
        "gpu": gpu_data,
        "summary": "; ".join(parts) + "." if parts else "Diagnostyka zakończona.",
    }


def _net_gpu_verifier(
    args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, NetGpuDiagArgs)
    if args.scope in ("all", "network") and not isinstance(output.get("network"), dict):
        return VerificationOutcome(False, "Brak danych diagnostycznych sieci.")
    if args.scope in ("all", "gpu") and not isinstance(output.get("gpu"), dict):
        return VerificationOutcome(False, "Brak danych diagnostycznych GPU.")
    return VerificationOutcome(True, "Lokalna diagnostyka sieci i GPU zweryfikowana.")


# ---------------------------------------------------------------------------
# Tool registration builder
# ---------------------------------------------------------------------------


def build_deep_windows_tools() -> tuple[ToolSpec, ...]:
    """Return Phase 2 Deep Windows Control ToolSpecs for registration in ToolRegistry."""
    return (
        ToolSpec(
            name="windows.windows",
            title="Zarządzanie oknami i monitorami",
            description=(
                "Wylistowuje okna i monitory, podaje aktywne okno, przełącza, minimalizuje, przenosi "
                "lub dokuje wybrane okno (Win32 na Windows 11, bezpieczny fallback na Linux)."
            ),
            short_description="Okna, monitory",
            examples=(
                "pokaż otwarte okna",
                "przenieś okno na drugi monitor",
                "lista okien",
            ),
            tags=(
                "okna",
                "okno",
                "otwarte",
                "widoczne",
                "monitor",
                "monitory",
                "ekran",
                "pulpit",
                "przenies",
                "przesun",
                "dokuj",
                "lewo",
                "prawo",
                "maksymalizuj",
                "minimalizuj",
            ),
            risk_level=RiskLevel.R1,
            args_model=WindowsManageArgs,
            required_capabilities=frozenset({"windows_manage_windows"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=8.0,
            scope_validator=_windows_scope,
            handler=_windows_handler,
            verifier=_windows_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="windows.audio",
            title="Mikser audio Windows",
            description=(
                "Odczytuje i zmienia głośność oraz wyciszenie głównego wyjścia audio lub "
                "wskazanej aplikacji (WASAPI/pycaw na Windows 11)."
            ),
            short_description="Mikser audio",
            examples=(
                "ustaw głośność na 30%",
                "wycisz dźwięk",
                "ścisz spotify",
            ),
            tags=(
                "audio",
                "glosnosc",
                "dzwiek",
                "glosnik",
                "glosniki",
                "scisz",
                "ciszej",
                "glosniej",
                "podglosnij",
                "wycisz",
                "odcisz",
                "mute",
                "unmute",
                "procent",
                "spotify",
            ),
            risk_level=RiskLevel.R1,
            args_model=AudioMixerArgs,
            required_capabilities=frozenset({"windows_audio_mixer"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=8.0,
            scope_validator=_audio_scope,
            handler=_audio_handler,
            verifier=_audio_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="windows.processes",
            title="Procesy i zasoby (CPU/RAM)",
            description=(
                "Wyświetla listę najbardziej obciążających procesów (R1) oraz pozwala zakończyć "
                "zwykłe procesy po zgodzie R2, twardo blokując procesy krytyczne OS na poziomie R4."
            ),
            short_description="Procesy (RAM/CPU), zabij",
            examples=(
                "top procesy RAM",
                "zabij proces",
                "pokaż 5 procesów zużywających najwięcej RAM",
                "co zjada najwięcej RAM?",
            ),
            tags=(
                "proces",
                "procesy",
                "zadania",
                "menedzer",
                "ram",
                "cpu",
                "zuzycie",
                "obciazenie",
                "zjada",
                "zuzywa",
                "dzialajace",
                "zabij",
                "ubij",
                "zakoncz",
                "zamknij",
                "kill",
                "terminate",
                "exe",
            ),
            risk_level=RiskLevel.R1,
            args_model=ProcessesArgs,
            required_capabilities=frozenset({"windows_processes"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=10.0,
            scope_validator=_processes_scope,
            handler=_processes_handler,
            verifier=_processes_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="windows.clipboard",
            title="Schowek systemowy (z maskowaniem sekretów)",
            description=(
                "Odczytuje schowek z maskowaniem tokenów i kluczy lub zapisuje w nim tekst (R1); podaje listę "
                "tekstów skopiowanych w tej sesji, bez ich treści (R0)."
            ),
            short_description="Schowek OS",
            examples=(
                "co w schowku",
                "skopiuj to",
                "odczytaj tekst ze schowka",
                "co ostatnio kopiowałem",
            ),
            tags=("schowek", "clipboard", "skopiuj", "wklej", "skopiowane"),
            risk_level=RiskLevel.R0,
            args_model=ClipboardArgs,
            required_capabilities=frozenset({"windows_clipboard"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_clipboard_scope,
            handler=_clipboard_handler,
            verifier=_clipboard_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="windows.net_gpu_diag",
            title="Lokalna diagnostyka sieci i GPU",
            description=(
                "Zbiera lokalne informacje o interfejsach sieciowych (bez wysyłki pakietów) "
                "oraz karcie graficznej (nvidia-smi / Win32)."
            ),
            short_description="Sieć i GPU",
            examples=(
                "stan sieci",
                "stan GPU",
                "sprawdź użycie karty graficznej i sieć",
            ),
            tags=("siec", "gpu", "karta graficzna", "nvidia", "vram", "interfejsy", "ip"),
            risk_level=RiskLevel.R1,
            args_model=NetGpuDiagArgs,
            required_capabilities=frozenset({"windows_net_gpu_diag"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=8.0,
            scope_validator=_net_gpu_scope,
            handler=_net_gpu_handler,
            verifier=_net_gpu_verifier,
            availability_check=_always_available,
        ),
    )
