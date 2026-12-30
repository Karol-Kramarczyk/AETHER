"""Backend entrypoint for dev-monitor (.aext, R3) — local ports, processes, GPU VRAM, and R4-guarded termination."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any

# Hard R4 critical Windows & OS process denylist matching backend/aether/tools/deep_windows.py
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

_CRITICAL_NORMALIZED: frozenset[str] = frozenset(
    {
        variant
        for raw in CRITICAL_PROCESS_DENYLIST
        for variant in (raw.lower(), raw.lower().removesuffix(".exe"))
    }
)


def _normalize(name: str) -> str:
    return name.strip().replace("\\", "/").rsplit("/", 1)[-1].lower()


def is_protected_process(pid: int | None, name: str | None) -> str | None:
    if pid is not None and (pid <= 4 or pid == os.getpid() or pid == os.getppid()):
        return "proces systemowy / AETHER"
    base = _normalize(name or "")
    if not base:
        return None
    if base in _CRITICAL_NORMALIZED or base.removesuffix(".exe") in _CRITICAL_NORMALIZED:
        return "krytyczny proces Windows (R4)"
    if base.startswith("aether"):
        return "proces AETHER"
    return None


def _query_gpu() -> dict[str, Any] | None:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        completed = subprocess.run(
            [
                smi,
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=2.0,
            shell=False,
            check=False,
        )
        if completed.returncode != 0 or not completed.stdout.strip():
            return None
        parts = [p.strip() for p in completed.stdout.strip().splitlines()[0].split(",")]
        if len(parts) < 4:
            return None
        return {
            "name": parts[0],
            "util_percent": float(parts[1]),
            "vram_used_mb": float(parts[2]),
            "vram_total_mb": float(parts[3]),
        }
    except Exception:
        return None


def _snapshot(args: dict[str, Any]) -> dict[str, Any]:
    limit = max(5, min(40, int(args.get("limit", 15))))
    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError:
        return {
            "available": False,
            "cpu_percent": None,
            "ram_percent": None,
            "ram_used_gb": None,
            "ram_total_gb": None,
            "gpu": _query_gpu(),
            "ports": [],
            "processes": [],
            "summary": "Brak pakietu psutil w środowisku Pythona.",
        }

    vm = psutil.virtual_memory()
    cpu_pct = psutil.cpu_percent(interval=0.05)

    ports: list[dict[str, Any]] = []
    seen_ports: set[tuple[int, int | None]] = set()
    try:
        for conn in psutil.net_connections(kind="tcp"):
            if conn.status != psutil.CONN_LISTEN or not conn.laddr:
                continue
            key = (conn.laddr.port, conn.pid)
            if key in seen_ports:
                continue
            seen_ports.add(key)
            pname = "System"
            if conn.pid:
                try:
                    pname = psutil.Process(conn.pid).name()
                except psutil.Error:
                    pname = "nieznany"
            ports.append(
                {
                    "port": conn.laddr.port,
                    "ip": conn.laddr.ip,
                    "pid": conn.pid,
                    "process": pname,
                    "protected": is_protected_process(conn.pid, pname),
                }
            )
    except Exception:
        pass
    ports.sort(key=lambda r: (r["port"], r["pid"] or 0))

    procs: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
        try:
            info = proc.info
            pid = int(info["pid"])
            name = str(info.get("name") or "nieznany")
            rss_mb = round((info["memory_info"].rss if info.get("memory_info") else 0) / (1024 * 1024), 1)
            cpu = round(float(info.get("cpu_percent") or 0.0), 1)
            procs.append(
                {
                    "pid": pid,
                    "name": name,
                    "ram_mb": rss_mb,
                    "cpu_percent": cpu,
                    "protected": is_protected_process(pid, name),
                }
            )
        except Exception:
            continue
    procs.sort(key=lambda r: (r["ram_mb"], r["cpu_percent"]), reverse=True)

    return {
        "available": True,
        "cpu_percent": round(float(cpu_pct), 1),
        "ram_percent": round(float(vm.percent), 1),
        "ram_used_gb": round((vm.total - vm.available) / (1024**3), 1),
        "ram_total_gb": round(vm.total / (1024**3), 1),
        "gpu": _query_gpu(),
        "ports": ports[:60],
        "processes": procs[:limit],
        "summary": f"Porty: {len(ports)}, CPU: {cpu_pct:.0f}%, RAM: {vm.percent:.0f}%.",
    }


def _terminate_process(args: dict[str, Any]) -> dict[str, Any]:
    raw_pid = args.get("pid")
    if not isinstance(raw_pid, int) or isinstance(raw_pid, bool) or raw_pid <= 0:
        raise ValueError("Podaj poprawny dodatni numer PID.")
    proc_name = str(args.get("process_name") or "")
    reason = is_protected_process(raw_pid, proc_name)
    if reason:
        raise ValueError(f"Zablokowano (R4): {proc_name or raw_pid} — {reason}.")

    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ValueError("Brak pakietu psutil.") from exc

    try:
        proc = psutil.Process(raw_pid)
        actual_name = proc.name()
    except psutil.NoSuchProcess as exc:
        raise ValueError(f"Proces o PID {raw_pid} już nie istnieje.") from exc
    except psutil.Error as exc:
        raise ValueError(f"Nie można odczytać procesu {raw_pid}: {exc}") from exc

    actual_reason = is_protected_process(raw_pid, actual_name)
    if actual_reason:
        raise ValueError(f"Zablokowano (R4): {actual_name} — {actual_reason}.")

    try:
        proc.terminate()
        proc.wait(timeout=3.0)
    except psutil.NoSuchProcess:
        pass
    except psutil.TimeoutExpired as exc:
        raise ValueError(f"Proces {actual_name} (PID {raw_pid}) nie zamknął się w ciągu 3 s.") from exc
    except psutil.AccessDenied as exc:
        raise ValueError(f"Brak uprawnień systemu do zakończenia {actual_name}.") from exc

    return {
        "terminated": True,
        "pid": raw_pid,
        "process": actual_name,
        "summary": f"Zakończono proces {actual_name} (PID {raw_pid}).",
    }


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    if tool_name == "snapshot":
        return _snapshot(args)
    if tool_name == "terminate_process":
        return _terminate_process(args)
    raise ValueError(f"Nieznane narzędzie dev-monitor: {tool_name}")
