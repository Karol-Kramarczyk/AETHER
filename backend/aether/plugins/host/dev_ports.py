"""Listening TCP ports and, after consent, ending the program that holds one."""

from __future__ import annotations

import os
import re
from typing import Any

from aether.tools.deep_windows import is_critical_pid, is_critical_process_name
from aether.tools.models import ToolExecutionError

# The chain of our own parents ends at the shell or editor AETHER was started from.
_SHELLS = frozenset(
    {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "explorer.exe", "code.exe", "bash.exe",
     "conhost.exe", "openconsole.exe"}
)  # fmt: skip


def _psutil() -> Any:
    try:
        import psutil
    except ImportError as exc:
        raise ToolExecutionError("Brak biblioteki psutil.") from exc
    return psutil


def _own_family(psutil: Any) -> set[int]:
    family = {os.getpid()}
    try:
        for parent in psutil.Process().parents():
            if parent.name().lower() in _SHELLS:
                break
            family.add(parent.pid)
    except psutil.Error:
        pass
    return family


def protection(pid: int, name: str, psutil: Any | None = None) -> str | None:
    """Why this process must not be ended, or None."""
    if is_critical_pid(pid) and pid != os.getpid() or is_critical_process_name(name):
        return "proces systemowy"
    if pid == os.getpid() or name.lower().startswith("aether"):
        return "część AETHER-a"
    psutil = psutil or _psutil()
    family = _own_family(psutil)
    try:
        lineage = {pid, *(parent.pid for parent in psutil.Process(pid).parents())}
    except psutil.Error:
        return "nie da się go sprawdzić"
    return "część AETHER-a" if lineage & family else None


def _listeners(psutil: Any) -> list[tuple[int, str, int | None]]:
    try:
        connections = psutil.net_connections(kind="tcp")
    except psutil.AccessDenied as exc:
        raise ToolExecutionError("System nie pozwolił odczytać listy portów.") from exc
    found = {
        (item.laddr.port, item.laddr.ip, item.pid) for item in connections if item.status == psutil.CONN_LISTEN
    }
    return sorted(found, key=lambda row: (row[0], row[1], row[2] or 0))


def _name(psutil: Any, pid: int | None) -> str:
    if not pid:
        return "System"
    try:
        return str(psutil.Process(pid).name())
    except psutil.Error:
        return "nieznany"


def list_ports(port: int | None = None) -> dict[str, Any]:
    psutil = _psutil()
    rows: dict[tuple[int, int | None], dict[str, Any]] = {}
    for number, address, pid in _listeners(psutil):
        if port is not None and number != port:
            continue
        row = rows.get((number, pid))
        if row is None:
            name = _name(psutil, pid)
            row = rows[(number, pid)] = {"port": number, "process": name, "pid": pid, "addresses": []}
            row["protected"] = "proces systemowy" if pid is None else protection(pid, name, psutil)
        row["addresses"].append(address)
    ports = [{**row, "addresses": ", ".join(row["addresses"])} for row in rows.values()]
    if port is not None:
        summary = (
            f"Port {port} zajmuje {ports[0]['process']} (PID {ports[0]['pid']})." if ports else f"Port {port} jest wolny."
        )
    else:
        summary = f"Zajęte porty TCP: {len(ports)}. " + ", ".join(f"{p['port']} {p['process']}" for p in ports[:6])
    return {"ports": ports, "summary": summary}


def development_ports() -> list[dict[str, Any]]:
    """What a developer runs, not what Windows runs."""
    return [row for row in list_ports()["ports"] if 1024 <= row["port"] < 49_152 and row["protected"] != "proces systemowy"]


_SERVERS = re.compile(
    r"^(?:node|deno|bun|pythonw?|py|java|ruby|php|dotnet|go|cargo|nginx|httpd|caddy|postgres|mysqld|mariadbd|mongod|redis-server"
    r"|ollama|wslrelay|com\.docker\.backend|docker.*|uvicorn|hugo|vite)[\d.]*(?:\.exe)?$",
    re.IGNORECASE,
)


def development_servers() -> list[dict[str, Any]]:
    """Only runtimes and databases, without the many programs that listen for themselves."""
    return [row for row in development_ports() if _SERVERS.match(row["process"] or "")]


def holder(port: int, pid: int) -> dict[str, Any]:
    """The program that still listens on the port, or an error when that changed."""
    match = next((row for row in list_ports(port)["ports"] if row["pid"] == pid), None)
    if match is None:
        raise ToolExecutionError(f"Port {port} nie jest już zajęty przez proces {pid}. Odśwież listę.")
    return match


def end_process(port: int, pid: int) -> dict[str, Any]:
    psutil = _psutil()
    row = holder(port, pid)
    if row["protected"]:
        raise ToolExecutionError(f"Zablokowano (R4): {row['process']} to {row['protected']}.")
    try:
        process = psutil.Process(pid)
        process.terminate()
        process.wait(timeout=3.0)
    except psutil.NoSuchProcess:
        pass
    except psutil.TimeoutExpired as exc:
        raise ToolExecutionError(f"{row['process']} nie zakończył się w ciągu 3 sekund.") from exc
    except psutil.AccessDenied as exc:
        raise ToolExecutionError(f"System nie pozwolił zakończyć {row['process']}.") from exc
    return {"port": port, "pid": pid, "summary": f"Zakończono {row['process']} (PID {pid}), port {port} jest wolny."}
