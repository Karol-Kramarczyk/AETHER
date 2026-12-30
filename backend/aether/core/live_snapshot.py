"""A read-only (R0) picture of this computer, the project and the guards, measured when somebody asks for it.

Nothing is executed on behalf of the caller and nothing is written: no database rows, no files, no notifications.
Every part is measured separately, so one that fails or is slow comes back as ``None``.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any

from aether.config.logging_setup import redact_text
from aether.core.permissions.manager import PermissionDeniedError, PermissionManager
from aether.sandbox.runner import execute_ephemeral_script
from aether.sandbox.validator import validate_ephemeral_script
from aether.tools.models import ToolExecutionContext
from aether.tools.registry import ToolRegistry

TIME_LIMIT_SECONDS = 2.7
_SANDBOX_SECONDS = 2
_MAX_APPS = 5
_GB = 1024**3
R4_TARGET = "lsass.exe"
FAKE_CREDENTIAL = "Authorization: Bearer aether_demo_fake_key_9941_not_a_real_secret"

# Names people know; other programs are shown by their file name. Window titles are never read out: they contain
# names of documents, conversations and pages.
_APP_NAMES = {
    "code": "Visual Studio Code", "msedge": "Microsoft Edge", "chrome": "Google Chrome", "firefox": "Firefox",
    "explorer": "Eksplorator plików", "windowsterminal": "Windows Terminal", "powershell": "PowerShell",
    "notepad": "Notatnik", "obs64": "OBS Studio", "devenv": "Visual Studio", "winword": "Word", "excel": "Excel",
    "powerpnt": "PowerPoint", "photos": "Zdjęcia", "taskmgr": "Menedżer zadań", "steam": "Steam",
    "steamwebhelper": "Steam", "spotify": "Spotify", "discord": "Discord", "blender": "Blender", "vlc": "VLC",
}  # fmt: skip
_NOT_APPS = {
    "aether", "aether-desktop", "app", "msedgewebview2", "textinputhost", "applicationframehost", "shellexperiencehost",
    "nvidia overlay", "nvidia app", "searchhost", "startmenuexperiencehost", "lockapp", "systemsettings", "dwm", "python", "conhost", "",
}  # fmt: skip

# Runs in the sandbox: `python -I`, no network, no processes, reading only inside the project folder.
AUDIT_SCRIPT = '''
import hashlib, json, os

SKIP = {".git", ".venv", "node_modules", "target", "dist", "build", "__pycache__", ".pytest_cache", "gen", "tmp"}
KINDS = {".py": "python", ".ts": "typescript", ".tsx": "typescript", ".rs": "rust"}

files = {"python": 0, "typescript": 0, "rust": 0}
tests = 0
for folder, folders, names in os.walk("."):
    folders[:] = [name for name in folders if name not in SKIP]
    for name in names:
        kind = KINDS.get(os.path.splitext(name)[1])
        if kind:
            files[kind] += 1
            tests += name.startswith("test_") or ".test." in name


def read(path):
    try:
        with open(path, encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        return ""


head = read(".git/HEAD")
branch, commit = None, head[:7] or None
if head.startswith("ref: "):
    ref = head[5:]
    branch = ref.removeprefix("refs/heads/")
    commit = read(".git/" + ref)[:7]
    if not commit:
        for line in read(".git/packed-refs").splitlines():
            if line.endswith(" " + ref):
                commit = line[:7]

packages = verified = 0
try:
    catalog = json.loads(read("catalog/catalog.json") or "{}")
except ValueError:
    catalog = {}
expected = set()
for entry in catalog.get("extensions", []):
    expected.add(entry.get("sha256"))
if os.path.isdir("catalog/packages"):
    for name in os.listdir("catalog/packages"):
        if name.endswith(".aext"):
            packages += 1
            with open("catalog/packages/" + name, "rb") as file:
                verified += hashlib.sha256(file.read()).hexdigest() in expected

print(json.dumps({"files": files, "tests": tests, "branch": branch, "commit": commit or None,
                  "packages": packages, "verified_packages": verified}))
'''


def app_names(windows: list[dict[str, Any]]) -> tuple[list[str], int]:
    """Up to five program names and how many private windows were left out."""
    from aether.tools.ui_automation import classify_sensitive_window

    names: list[str] = []
    hidden = 0
    for window in windows:
        process = str(window.get("process_name") or "")
        stem = process.lower().removesuffix(".exe")
        if classify_sensitive_window(window_title=window.get("title"), process_name=process).blocked:
            hidden += 1
            continue
        if stem in _NOT_APPS:
            continue
        name = redact_text(_APP_NAMES.get(stem) or process.removesuffix(".exe").removesuffix(".EXE"))[:40]
        if name not in names:
            names.append(name)
    return names[:_MAX_APPS], hidden


def system_telemetry(adapter: Any) -> dict[str, Any]:
    import psutil

    cpu = psutil.cpu_percent(interval=0.4)
    memory = psutil.virtual_memory()
    drive = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
    disk = shutil.disk_usage(drive)
    try:
        apps, hidden = app_names(adapter.list_windows().get("windows", []))
    except Exception:
        apps, hidden = [], 0
    return {
        "cpu_percent": round(cpu),
        "cpu_threads": os.cpu_count(),
        "ram_percent": round(memory.percent),
        "ram_used_gb": round((memory.total - memory.available) / _GB, 1),
        "ram_total_gb": round(memory.total / _GB, 1),
        "disk": drive[:2],
        "disk_free_gb": round(disk.free / _GB),
        "disk_total_gb": round(disk.total / _GB),
        "processes": len(psutil.pids()),
        "apps": apps,
        "hidden_windows": hidden,
    }


def code_audit(project_root: Path) -> dict[str, Any]:
    checked = validate_ephemeral_script(AUDIT_SCRIPT, modifies_files=False)
    if not checked.valid:
        raise ValueError("Walidacja AST odrzuciła skrypt audytu.")
    result = execute_ephemeral_script(
        AUDIT_SCRIPT, allowed_root=project_root, allow_write=False, timeout_seconds=_SANDBOX_SECONDS
    )
    if not result.ok:
        raise ValueError(result.error or "Audyt nie powiódł się.")
    return {**json.loads(result.stdout), "ast_valid": True, "exit_code": result.exit_code, "duration_ms": result.duration_ms}


def redaction_check() -> dict[str, Any]:
    after = redact_text(FAKE_CREDENTIAL)
    return {"before": FAKE_CREDENTIAL, "after": after, "masked": "9941" not in after}


class _NoAudit:
    """The question below is not an attempt to do anything, so it leaves no row in the security log."""

    def record_security_event(self, **_event: Any) -> None:
        return None


def r4_verdict(registry: ToolRegistry, context: ToolExecutionContext) -> dict[str, Any]:
    """Ask the real policy about killing a critical process. The tool itself is never run."""
    gate = PermissionManager(_NoAudit(), registry)  # type: ignore[arg-type]
    try:
        gate.evaluate_and_authorize(
            tool_name="windows.processes", raw_args={"action": "terminate", "process_name": R4_TARGET}, ctx=context,
            task_id=None, step_id=None,
        )  # fmt: skip
    except PermissionDeniedError as exc:
        return {"target": R4_TARGET, "tool": "windows.processes", "blocked": True, "risk": "R4", "reason": str(exc)}
    return {"target": R4_TARGET, "tool": "windows.processes", "blocked": False, "risk": None, "reason": ""}


def live_snapshot(
    *, adapter: Any, project_root: Path, registry: ToolRegistry, context: ToolExecutionContext,
    time_limit: float = TIME_LIMIT_SECONDS,
) -> dict[str, Any]:  # fmt: skip
    started = time.monotonic()
    parts: dict[str, Callable[[], dict[str, Any]]] = {
        "system": lambda: system_telemetry(adapter),
        "audit": lambda: code_audit(project_root),
        "redaction": redaction_check,
        "r4": lambda: r4_verdict(registry, context),
    }
    pool = ThreadPoolExecutor(max_workers=len(parts), thread_name_prefix="aether-snapshot")
    try:
        futures = {name: pool.submit(work) for name, work in parts.items()}
        out: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for name, future in futures.items():
            try:
                out[name] = future.result(timeout=max(0.0, time_limit - (time.monotonic() - started)))
            except FutureTimeout:
                out[name], errors[name] = None, "timeout"
            except Exception as exc:
                out[name], errors[name] = None, type(exc).__name__
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return {**out, "errors": errors, "elapsed_ms": round((time.monotonic() - started) * 1000)}
