"""Real environment and hardware diagnostics for AETHER."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aether.database.sqlite_store import SQLiteStore


@dataclass(frozen=True, slots=True)
class ToolCheck:
    """Result of probing a local tool or runtime."""

    name: str
    available: bool
    version: str | None = None
    path: str | None = None
    details: str | None = None


def _run_probe(cmd: list[str], timeout: float = 2.5) -> tuple[bool, str]:
    """Run a short read-only version probe without shell interpolation."""
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        output = (completed.stdout or completed.stderr or "").strip()
        first_line = output.splitlines()[0].strip() if output else ""
        return completed.returncode == 0, first_line
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def check_python() -> ToolCheck:
    """Report the active Python interpreter running the backend."""
    arch = platform.architecture()[0]
    return ToolCheck(
        name="python",
        available=True,
        version=f"{platform.python_version()} ({arch})",
        path=sys.executable,
    )


def check_command_tool(name: str, executable: str, args: list[str]) -> ToolCheck:
    """Probe an external CLI tool if present on PATH."""
    resolved = shutil.which(executable)
    if not resolved:
        return ToolCheck(name=name, available=False, details="Not found on PATH")
    ok, output = _run_probe([resolved, *args])
    return ToolCheck(
        name=name,
        available=ok,
        version=output if ok and output else None,
        path=resolved,
        details=None if ok else (output or "Probe failed"),
    )


def check_gpu() -> ToolCheck:
    """Probe NVIDIA GPU availability via nvidia-smi without failing if absent."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return ToolCheck(name="gpu", available=False, details="nvidia-smi not found")
    ok, output = _run_probe(
        [smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"]
    )
    if not ok or not output:
        return ToolCheck(
            name="gpu",
            available=False,
            path=smi,
            details=output or "Unable to query GPU",
        )
    return ToolCheck(name="gpu", available=True, version=output, path=smi)


def check_ollama() -> ToolCheck:
    """Check whether Ollama is installed locally (Stage 1 does not require it)."""
    resolved = shutil.which("ollama")
    if not resolved and os.name == "nt":
        candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.is_file():
            resolved = str(candidate)
    if not resolved:
        return ToolCheck(
            name="ollama",
            available=False,
            details="Not installed (optional in Stage 1)",
        )
    ok, output = _run_probe([resolved, "--version"])
    return ToolCheck(
        name="ollama",
        available=ok,
        version=output if ok and output else None,
        path=resolved,
        details=None if ok else (output or "Installed, probe failed"),
    )


def check_webview2() -> ToolCheck:
    """Check presence of Microsoft Edge WebView2 Runtime on Windows."""
    if os.name != "nt":
        return ToolCheck(name="webview2", available=False, details="Windows only")
    candidates = (
        Path(r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application"),
        Path(r"C:\Program Files\Microsoft\EdgeWebView\Application"),
    )
    for path in candidates:
        if path.exists():
            return ToolCheck(name="webview2", available=True, path=str(path))
    return ToolCheck(name="webview2", available=False, details="Runtime directory not found")


def collect_diagnostics(store: SQLiteStore) -> dict[str, Any]:
    """Collect real, non-fabricated diagnostics about the local environment."""
    npm_exec = "npm.cmd" if os.name == "nt" else "npm"
    checks = [
        check_python(),
        check_command_tool("git", "git", ["--version"]),
        check_command_tool("node", "node", ["--version"]),
        check_command_tool("npm", npm_exec, ["--version"]),
        check_gpu(),
        check_ollama(),
        check_webview2(),
    ]
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "readiness": {
            "core_backend": True,
            "local_ai": any(c.name == "ollama" and c.available for c in checks),
        },
        "database": store.get_stats(),
        "tools": [asdict(c) for c in checks],
    }
