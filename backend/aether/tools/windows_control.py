"""Stage 5 Windows Control tools: system info, approved app launch, bounded files, controlled terminal."""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)
from aether.tools.path_security import (
    has_allowed_write_extension,
    is_secret_file,
    resolve_within_roots,
)

MAX_SCAN_ENTRIES = 2500
MAX_TERMINAL_OUTPUT = 8192
_SKIP_SEARCH_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__", "dist", ".backups"})


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LaunchAppArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Nazwa programu: notepad, calc, explorer, browser, code, wt albo zainstalowany program, np. 'discord'.",
        json_schema_extra={"router_hint": "notepad|calc|explorer|browser|code|wt|<nazwa programu>"},
    )


class SearchFilesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="Fragment nazwy szukanego pliku.",
    )
    scope: Literal["workspace", "project"] = Field(
        default="workspace",
        description="Zakres wyszukiwania: 'workspace' lub 'project'.",
    )
    max_results: int = Field(
        default=25,
        ge=1,
        le=100,
        description="Maksymalna liczba zwróconych plików (1-100).",
    )


class ReadFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        ...,
        min_length=1,
        max_length=400,
        description="Ścieżka do pliku tekstowego w dozwolonym katalogu workspace lub project.",
    )
    max_bytes: int = Field(
        default=32768,
        ge=1,
        le=131072,
        description="Maksymalna liczba odczytanych bajtów (1-131072).",
    )


class WriteFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        ...,
        min_length=1,
        max_length=400,
        description="Ścieżka docelowa pliku tekstowego w katalogu roboczym workspace.",
    )
    content: str = Field(
        ...,
        max_length=100000,
        description="Treść tekstowa do zapisania lub dopisania.",
    )
    mode: Literal["overwrite", "append"] = Field(
        default="overwrite",
        description="Tryb zapisu: 'overwrite' (nadpisanie z kopią .bak) lub 'append' (dopisanie).",
    )


class RunTerminalArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="ID dozwolonego polecenia CLI z allowlisty: git_status, git_log, git_branch, git_diff_stat, python_version, node_version.",
        json_schema_extra={
            "router_hint": "git_status|git_log|git_branch|git_diff_stat|python_version|node_version"
        },
    )
    limit: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Liczba wpisów dla git_log (1-20).",
    )
    cwd_scope: Literal["project", "workspace"] = Field(
        default="project",
        description="Katalog roboczy polecenia: 'project' lub 'workspace'.",
    )


# Explicit allowlist of approved Windows desktop applications (no arbitrary executables).
APPROVED_WINDOWS_APPS: dict[str, dict[str, Any]] = {
    "notepad": {
        "display_name": "Notatnik",
        "display_name_en": "Notepad",
        "candidates": ("notepad.exe", r"C:\Windows\System32\notepad.exe"),
    },
    "calc": {
        "display_name": "Kalkulator",
        "display_name_en": "Calculator",
        "candidates": ("calc.exe", r"C:\Windows\System32\calc.exe"),
    },
    "explorer": {
        "display_name": "Eksplorator plików",
        "display_name_en": "File Explorer",
        "candidates": ("explorer.exe", r"C:\Windows\explorer.exe"),
    },
    "code": {
        "display_name": "Visual Studio Code",
        "display_name_en": "Visual Studio Code",
        "candidates": (
            "code.cmd",
            r"C:\Program Files\Microsoft VS Code\bin\code.cmd",
        ),
    },
    "wt": {
        "display_name": "Windows Terminal",
        "display_name_en": "Windows Terminal",
        "candidates": ("wt.exe",),
    },
    "browser": {
        "display_name": "Przeglądarka",
        "display_name_en": "Browser",
        "candidates": tuple(
            rf"{root}\{path}"
            for path in (
                r"Google\Chrome\Application\chrome.exe",
                r"Mozilla Firefox\firefox.exe",
                r"Microsoft\Edge\Application\msedge.exe",
            )
            for root in (r"C:\Program Files", r"C:\Program Files (x86)", os.path.expandvars(r"%LOCALAPPDATA%"))
        ),
    },
}


def _app_display_name(app_id: str, ctx: ToolExecutionContext) -> str:
    entry = APPROVED_WINDOWS_APPS[app_id]
    english = ctx.pc is not None and getattr(ctx.pc, "language", lambda: "pl")() == "en"
    return str(entry.get("display_name_en") if english else entry["display_name"])
_BROWSER_NAMES = frozenset({"chrome", "firefox", "edge"})  # the default browser, when the asked one is not installed
_BROWSER_PROG_IDS = {"ChromeHTML": "chrome.exe", "FirefoxURL": "firefox.exe", "MSEdgeHTM": "msedge.exe"}


def _default_browser_name() -> str | None:
    """Executable name of the browser chosen in Windows settings."""
    if os.name != "nt":
        return None
    import winreg

    key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            prog_id = str(winreg.QueryValueEx(handle, "ProgId")[0])
    except OSError:
        return None
    return next((name for prefix, name in _BROWSER_PROG_IDS.items() if prog_id.startswith(prefix)), None)

# Explicit allowlist of structured, read-only terminal commands (never shell=True).
ALLOWED_TERMINAL_COMMANDS: dict[str, str] = {
    "git_status": "git status --short --branch",
    "git_log": "git log -n <limit> --oneline",
    "git_branch": "git branch --show-current",
    "git_diff_stat": "git diff --stat",
    "python_version": "python --version",
    "node_version": "node --version",
}


def _always_available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return True, None


def _resolve_approved_app_executable(app_id: str) -> Path | None:
    entry = APPROVED_WINDOWS_APPS.get(app_id)
    if not entry:
        return None
    candidates = entry["candidates"]
    if app_id == "browser" and (preferred := _default_browser_name()):
        candidates = sorted(candidates, key=lambda path: not path.endswith(preferred))
    for candidate in candidates:
        if os.path.isabs(candidate):
            p = Path(candidate)
            if p.is_file():
                return p
        else:
            found = shutil.which(candidate)
            if found:
                return Path(found)
    return None


def _query_windows_memory() -> dict[str, Any]:
    """Read physical RAM statistics using Win32 GlobalMemoryStatusEx (or /proc/meminfo on Linux)."""
    if os.name == "nt":
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            total_mb = round(mem.ullTotalPhys / (1024 * 1024))
            avail_mb = round(mem.ullAvailPhys / (1024 * 1024))
            return {
                "total_mb": int(total_mb),
                "available_mb": int(avail_mb),
                "used_percent": int(mem.dwMemoryLoad),
            }
    else:
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            try:
                values_kb: dict[str, int] = {}
                for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if ":" not in line:
                        continue
                    key, rest = line.split(":", 1)
                    parts = rest.strip().split()
                    if parts and parts[0].isdigit():
                        values_kb[key.strip()] = int(parts[0])
                total_kb = values_kb.get("MemTotal", 0)
                avail_kb = values_kb.get("MemAvailable", values_kb.get("MemFree", 0))
                if total_kb > 0:
                    total_mb = round(total_kb / 1024)
                    avail_mb = round(avail_kb / 1024)
                    used_pct = round(((total_kb - avail_kb) / total_kb) * 100)
                    return {
                        "total_mb": int(total_mb),
                        "available_mb": int(avail_mb),
                        "used_percent": int(max(0, min(100, used_pct))),
                    }
            except OSError:
                pass
    return {"total_mb": 0, "available_mb": 0, "used_percent": 0}


def _query_windows_uptime_seconds() -> int:
    if os.name == "nt":
        try:
            return int(ctypes.windll.kernel32.GetTickCount64() // 1000)
        except Exception:
            return 0
    uptime_path = Path("/proc/uptime")
    if uptime_path.is_file():
        try:
            first = uptime_path.read_text(encoding="utf-8", errors="ignore").split()[0]
            return int(float(first))
        except (OSError, ValueError, IndexError):
            return 0
    return 0


# --- 1. windows.system_info (R0) ---
def _sysinfo_scope(_args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return ScopeAssessment(
        allowed=True,
        scope_path="system:info",
        target_resources=("OS", "CPU", "RAM", "Dysk"),
        expected_effect="Odczyt podstawowych parametrów systemu i zasobów (tylko do odczytu).",
    )


def _sysinfo_handler(_args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    ws = ctx.effective_workspace_dir()
    ws.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(ws)
    total_gb = round(usage.total / (1024**3), 2)
    free_gb = round(usage.free / (1024**3), 2)
    used_pct = round(((usage.total - usage.free) / usage.total) * 100, 1) if usage.total else 0.0

    memory = _query_windows_memory()
    uptime_s = _query_windows_uptime_seconds()
    cores = os.cpu_count() or 0

    summary = (
        f"System {platform.system()} {platform.release()} ({platform.machine()}), "
        f"CPU: {cores} wątków, RAM: {memory['available_mb']}/{memory['total_mb']} MB wolne "
        f"({memory['used_percent']}% zajęte), dysk: {free_gb}/{total_gb} GB wolne."
    )
    return {
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "cpu_logical_cores": cores,
        "memory": memory,
        "disk": {
            "path": str(ws.resolve()),
            "total_gb": total_gb,
            "free_gb": free_gb,
            "used_percent": used_pct,
        },
        "uptime_seconds": uptime_s,
        "allowed_read_roots": [str(p.resolve()) for p in ctx.effective_read_roots()],
        "allowed_write_roots": [str(p.resolve()) for p in ctx.effective_write_roots()],
        "summary": summary,
    }


def _sysinfo_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    if output.get("cpu_logical_cores", 0) < 1:
        return VerificationOutcome(False, "Nie udało się potwierdzić liczby rdzeni CPU.")
    if output.get("disk", {}).get("total_gb", 0) <= 0:
        return VerificationOutcome(False, "Nie udało się odczytać pojemności dysku.")
    if os.name == "nt" and output.get("memory", {}).get("total_mb", 0) <= 0:
        return VerificationOutcome(False, "Nie udało się odczytać rozmiaru pamięci RAM.")
    return VerificationOutcome(True, "Parametry systemu zweryfikowane.")


# --- 2. windows.launch_app (R1) ---
def _resolve_executable_for_context(app_id: str, ctx: ToolExecutionContext) -> Path | None:
    """Resolve an allowlisted app binary; allow synthetic candidate only when an explicit test app_launcher is injected."""
    exe = _resolve_approved_app_executable(app_id)
    if exe is not None:
        return exe
    if ctx.app_launcher is not None and app_id in APPROVED_WINDOWS_APPS:
        return Path(APPROVED_WINDOWS_APPS[app_id]["candidates"][0])
    return None


def _installed_app(name: str, ctx: ToolExecutionContext) -> Any | None:
    """A program from the Start menu or App Paths that goes by this name."""
    found = ctx.pc.catalog.find(name) if ctx.pc is not None else None
    return found[0] if found else None


def _launch_app_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, LaunchAppArgs)
    from aether.tools.pc.catalog import BLOCKED_PROGRAMS, block_reason

    app_id = args.app_id.strip().lower()
    if app_id not in APPROVED_WINDOWS_APPS and app_id.removesuffix(".exe") not in BLOCKED_PROGRAMS:
        app = _installed_app(app_id, ctx)
        if app is not None:
            reason = block_reason(app.source)
            return ScopeAssessment(
                allowed=reason is None,
                scope_path="windows:apps",
                target_resources=(app.target,),
                expected_effect=f"Uruchomienie programu: {app.name}.",
                denial_reason=reason and f"Nie można uruchomić programu {app.name}: {reason}.",
            )
        if app_id in _BROWSER_NAMES:
            app_id = "browser"
    if app_id not in APPROVED_WINDOWS_APPS:
        allowed_list = ", ".join(sorted(APPROVED_WINDOWS_APPS))
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:apps",
            target_resources=(args.app_id,),
            expected_effect="Zablokowana próba uruchomienia niezatwierdzonej aplikacji.",
            denial_reason=(
                f"Aplikacja '{args.app_id}' nie jest zainstalowanym programem i nie znajduje się na "
                f"zatwierdzonej allowliście ({allowed_list})."
            ),
        )
    exe = _resolve_executable_for_context(app_id, ctx)
    if exe is None:
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:apps",
            target_resources=(app_id,),
            expected_effect=f"Brak pliku wykonywalnego dla '{app_id}'.",
            denial_reason=f"Aplikacja '{app_id}' nie jest zainstalowana w tym systemie.",
        )
    display = APPROVED_WINDOWS_APPS[app_id]["display_name"]
    return ScopeAssessment(
        allowed=True,
        scope_path="windows:apps",
        target_resources=(str(exe),),
        expected_effect=f"Uruchomienie zatwierdzonej aplikacji: {display}.",
    )


def _launch_app_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, LaunchAppArgs)
    from aether.tools.pc.catalog import block_reason

    app_id = args.app_id.strip().lower()
    if app_id not in APPROVED_WINDOWS_APPS:
        app = _installed_app(app_id, ctx)
        if app is not None:
            if reason := block_reason(app.source):  # the list may have been read again since the plan
                raise ToolExecutionError(f"Nie można uruchomić programu {app.name}: {reason}.")
            pid = ctx.pc.system.start_program(app.source)
            exit_code = ctx.pc.system.exit_code(pid, 0.4)
            return {
                "app_id": app_id, "display_name": app.name, "executable": app.target, "pid": pid, "exit_code": exit_code,
                "process_verified": pid > 0 and exit_code in (None, 0), "summary": f"Uruchomiono program {app.name}.",
            }  # fmt: skip
        app_id = "browser" if app_id in _BROWSER_NAMES else app_id
    exe = _resolve_executable_for_context(app_id, ctx)
    if exe is None:
        raise ToolExecutionError(f"Nie odnaleziono pliku wykonywalnego dla '{app_id}'.")

    display = _app_display_name(app_id, ctx)
    english = ctx.pc is not None and getattr(ctx.pc, "language", lambda: "pl")() == "en"
    launched_summary = f"Launched {display}." if english else f"Uruchomiono {display}."
    if ctx.app_launcher is not None:
        launched = ctx.app_launcher(app_id, exe)
        pid = int(launched.get("pid", 0))
        exit_code = launched.get("exit_code")
        verified = pid > 0 and exit_code in (None, 0)
        return {
            "app_id": app_id,
            "display_name": display,
            "executable": str(exe),
            "pid": pid,
            "exit_code": exit_code,
            "process_verified": verified,
            "summary": launched_summary,
        }

    try:
        proc = subprocess.Popen([str(exe)], shell=False, close_fds=True)
    except OSError as exc:
        raise ToolExecutionError(f"Nie udało się uruchomić '{display}': {exc}") from exc

    time.sleep(0.15)
    exit_code = proc.poll()
    verified = proc.pid > 0 and exit_code in (None, 0)
    return {
        "app_id": app_id,
        "display_name": display,
        "executable": str(exe),
        "pid": proc.pid,
        "exit_code": exit_code,
        "process_verified": verified,
        "summary": launched_summary,
    }


def _launch_app_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    pid = output.get("pid", 0)
    exit_code = output.get("exit_code")
    if not isinstance(pid, int) or pid <= 0:
        return VerificationOutcome(False, "System nie zwrócił poprawnego PID uruchomionego procesu.")
    if exit_code not in (None, 0):
        return VerificationOutcome(
            False, f"Proces aplikacji zakończył się błędem zaraz po starcie (kod {exit_code})."
        )
    if not output.get("process_verified"):
        return VerificationOutcome(False, "Nie udało się potwierdzić uruchomienia aplikacji.")
    return VerificationOutcome(True, f"Potwierdzono start procesu PID {pid}.")


# --- 3. files.search (R0) ---
def _pick_search_root(scope: str, ctx: ToolExecutionContext) -> Path:
    roots = ctx.effective_read_roots()
    if scope == "project" and len(roots) >= 1:
        return roots[-1]
    return ctx.effective_workspace_dir()


def _files_search_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, SearchFilesArgs)
    base = _pick_search_root(args.scope, ctx)
    resolved = resolve_within_roots(
        str(base), default_base=base, allowed_roots=ctx.effective_read_roots()
    )
    if resolved is None:
        return ScopeAssessment(
            allowed=False,
            scope_path=str(base),
            target_resources=(str(base),),
            expected_effect="Zablokowane wyszukiwanie poza dozwolonym zakresem.",
            denial_reason="Wybrany katalog wyszukiwania wykracza poza dozwolone korzenie odczytu.",
        )
    return ScopeAssessment(
        allowed=True,
        scope_path=str(resolved),
        target_resources=(str(resolved),),
        expected_effect=f"Wyszukanie plików pasujących do '{args.query}' w katalogu {resolved}.",
    )


def _files_search_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, SearchFilesArgs)
    base = _pick_search_root(args.scope, ctx).resolve()
    if args.scope == "workspace":
        base.mkdir(parents=True, exist_ok=True)
    if not base.exists():
        raise ToolExecutionError(f"Katalog wyszukiwania nie istnieje: {base}")

    needle = args.query.strip().lower()
    matches: list[dict[str, Any]] = []
    scanned = 0
    truncated_scan = False

    for root_str, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_SEARCH_DIRS]
        for fname in filenames:
            scanned += 1
            if scanned > MAX_SCAN_ENTRIES:
                truncated_scan = True
                break
            full = Path(root_str) / fname
            if is_secret_file(full):
                continue
            if needle in fname.lower():
                try:
                    size_b = full.stat().st_size
                except OSError:
                    size_b = 0
                matches.append(
                    {
                        "name": fname,
                        "path": str(full.resolve()),
                        "relative_path": str(full.resolve().relative_to(base)),
                        "size_bytes": size_b,
                    }
                )
                if len(matches) >= args.max_results:
                    break
        if truncated_scan or len(matches) >= args.max_results:
            break

    preview = ", ".join(m["relative_path"] for m in matches[:5]) if matches else "brak wyników"
    return {
        "query": args.query,
        "scope": args.scope,
        "root": str(base),
        "matches": matches,
        "count": len(matches),
        "scanned_files": scanned,
        "truncated_scan": truncated_scan,
        "summary": f"Znaleziono {len(matches)} plików dla '{args.query}' ({args.scope}): {preview}.",
    }


def _files_search_verifier(
    _args: BaseModel, output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    matches = output.get("matches")
    if not isinstance(matches, list):
        return VerificationOutcome(False, "Niepoprawny format wyników wyszukiwania.")
    roots = ctx.effective_read_roots()
    for item in matches:
        p = resolve_within_roots(
            str(item.get("path", "")),
            default_base=ctx.effective_workspace_dir(),
            allowed_roots=roots,
        )
        if p is None or not p.is_file():
            return VerificationOutcome(False, "Weryfikacja wykryła nieistniejący lub niedozwolony wynik.")
    return VerificationOutcome(True, f"Zweryfikowano {len(matches)} wyników wyszukiwania.")


# --- 4. files.read (R0) ---
def _files_read_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, ReadFileArgs)
    resolved = resolve_within_roots(
        args.path,
        default_base=ctx.effective_workspace_dir(),
        allowed_roots=ctx.effective_read_roots(),
    )
    if resolved is None:
        return ScopeAssessment(
            allowed=False,
            scope_path=args.path,
            target_resources=(args.path,),
            expected_effect="Zablokowana próba odczytu pliku poza dozwolonymi katalogami.",
            denial_reason=f"Ścieżka '{args.path}' wykracza poza dozwolone katalogi odczytu.",
        )
    if is_secret_file(resolved):
        return ScopeAssessment(
            allowed=False,
            scope_path=str(resolved),
            target_resources=(str(resolved),),
            expected_effect="Zablokowana próba odczytu pliku z sekretami.",
            denial_reason=f"Plik '{resolved.name}' jest chroniony polityką sekretów i nie może być odczytany.",
        )
    return ScopeAssessment(
        allowed=True,
        scope_path=str(resolved.parent),
        target_resources=(str(resolved),),
        expected_effect=f"Odczyt zawartości pliku '{resolved.name}' (tylko do odczytu).",
    )


def _files_read_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, ReadFileArgs)
    resolved = resolve_within_roots(
        args.path,
        default_base=ctx.effective_workspace_dir(),
        allowed_roots=ctx.effective_read_roots(),
    )
    if resolved is None or is_secret_file(resolved):
        raise ToolExecutionError("Odczyt ścieżki jest niedozwolony.")
    if not resolved.is_file():
        raise ToolExecutionError(f"Plik nie istnieje: '{args.path}'.")

    raw_bytes = resolved.read_bytes()
    if b"\x00" in raw_bytes[:4096]:
        raise ToolExecutionError(f"Plik '{resolved.name}' wygląda na binarny — dozwolony jest wyłącznie odczyt tekstowy.")

    truncated = len(raw_bytes) > args.max_bytes
    sliced = raw_bytes[: args.max_bytes]
    content = sliced.decode("utf-8", errors="replace")
    return {
        "path": str(resolved),
        "filename": resolved.name,
        "size_bytes": len(raw_bytes),
        "bytes_read": len(sliced),
        "truncated": truncated,
        "content": content,
        "summary": f"Odczytano plik '{resolved.name}' ({len(sliced)} B{', skrócono' if truncated else ''}).",
    }


def _files_read_verifier(
    args: BaseModel, output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, ReadFileArgs)
    resolved = resolve_within_roots(
        args.path,
        default_base=ctx.effective_workspace_dir(),
        allowed_roots=ctx.effective_read_roots(),
    )
    if resolved is None or not resolved.is_file():
        return VerificationOutcome(False, "Nie potwierdzono istnienia odczytanego pliku.")
    if not isinstance(output.get("content"), str):
        return VerificationOutcome(False, "Niepoprawna treść odpowiedzi odczytu.")
    return VerificationOutcome(True, "Odczyt pliku zweryfikowany.")


# --- 5. files.write (R2) ---
def _files_write_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, WriteFileArgs)
    ws = ctx.effective_workspace_dir()
    resolved = resolve_within_roots(
        args.path,
        default_base=ws,
        allowed_roots=ctx.effective_write_roots(),
    )
    if resolved is None:
        return ScopeAssessment(
            allowed=False,
            scope_path=str(ws),
            target_resources=(args.path,),
            expected_effect="Zablokowana próba zapisu poza dozwolonym katalogiem roboczym.",
            denial_reason=(
                f"Ścieżka '{args.path}' wykracza poza dozwolone katalogi zapisu "
                "(zapis jest ograniczony wyłącznie do katalogu roboczego AETHER)."
            ),
        )
    if not has_allowed_write_extension(resolved):
        return ScopeAssessment(
            allowed=False,
            scope_path=str(resolved.parent),
            target_resources=(str(resolved),),
            expected_effect="Zablokowana próba zapisu pliku o niedozwolonym rozszerzeniu.",
            denial_reason=(
                f"Rozszerzenie '{resolved.suffix or '<brak>'}' jest niedozwolone do zapisu "
                "(zablokowane m.in. pliki wykonywalne i skrypty powłoki)."
            ),
        )
    action_desc = "Dopisanie treści do pliku" if args.mode == "append" else "Utworzenie lub nadpisanie pliku"
    return ScopeAssessment(
        allowed=True,
        scope_path=str(resolved.parent),
        target_resources=(str(resolved),),
        expected_effect=f"{action_desc} '{resolved.name}' w katalogu roboczym AETHER.",
    )


def _files_write_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, WriteFileArgs)
    ws = ctx.effective_workspace_dir()
    resolved = resolve_within_roots(
        args.path,
        default_base=ws,
        allowed_roots=ctx.effective_write_roots(),
    )
    if resolved is None or not has_allowed_write_extension(resolved):
        raise ToolExecutionError("Zapis tej ścieżki lub rozszerzenia jest niedozwolony.")

    resolved.parent.mkdir(parents=True, exist_ok=True)
    backup_path: str | None = None
    if resolved.is_file() and args.mode == "overwrite":
        backups_dir = ws / ".backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        bak_file = backups_dir / f"{resolved.name}.bak"
        shutil.copy2(resolved, bak_file)
        backup_path = str(bak_file.resolve())

    if args.mode == "append":
        with resolved.open("a", encoding="utf-8") as fh:
            fh.write(args.content)
    else:
        resolved.write_text(args.content, encoding="utf-8")

    bytes_written = len(args.content.encode("utf-8"))
    verb = "Dopisano do pliku" if args.mode == "append" else "Zapisano plik"
    return {
        "path": str(resolved),
        "filename": resolved.name,
        "mode": args.mode,
        "bytes_written": bytes_written,
        "backup_path": backup_path,
        "summary": f"{verb} '{resolved.name}' ({bytes_written} B){' [utworzono kopię .bak]' if backup_path else ''}.",
    }


def _files_write_verifier(
    args: BaseModel, _output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, WriteFileArgs)
    resolved = resolve_within_roots(
        args.path,
        default_base=ctx.effective_workspace_dir(),
        allowed_roots=ctx.effective_write_roots(),
    )
    if resolved is None or not resolved.is_file():
        return VerificationOutcome(False, "Plik docelowy nie istnieje na dysku po zapisie.")
    actual = resolved.read_text(encoding="utf-8")
    if args.mode == "overwrite":
        if actual != args.content:
            return VerificationOutcome(False, "Zawartość pliku na dysku nie odpowiada zapisanej treści.")
    else:
        if not actual.endswith(args.content):
            return VerificationOutcome(False, "Dopisana treść nie znajduje się na końcu pliku.")
    return VerificationOutcome(True, "Zapis pliku potwierdzony odczytem z dysku.")


# --- 6. terminal.run_allowed (R2) ---
def _resolve_terminal_cwd(scope: str, ctx: ToolExecutionContext) -> Path | None:
    roots = ctx.effective_read_roots()
    target = roots[-1] if scope == "project" and roots else ctx.effective_workspace_dir()
    return resolve_within_roots(str(target), default_base=target, allowed_roots=roots)


def _build_terminal_argv(command_id: str, limit: int) -> list[str] | None:
    if command_id == "git_status":
        git_exe = shutil.which("git")
        return [git_exe, "status", "--short", "--branch"] if git_exe else None
    if command_id == "git_log":
        git_exe = shutil.which("git")
        return [git_exe, "log", "-n", str(limit), "--oneline"] if git_exe else None
    if command_id == "git_branch":
        git_exe = shutil.which("git")
        return [git_exe, "branch", "--show-current"] if git_exe else None
    if command_id == "git_diff_stat":
        git_exe = shutil.which("git")
        return [git_exe, "diff", "--stat"] if git_exe else None
    if command_id == "python_version":
        return [sys.executable, "--version"]
    if command_id == "node_version":
        node_exe = shutil.which("node")
        return [node_exe, "--version"] if node_exe else None
    return None


def _terminal_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, RunTerminalArgs)
    cmd_id = args.command_id.strip().lower()
    if cmd_id not in ALLOWED_TERMINAL_COMMANDS:
        allowed_str = ", ".join(sorted(ALLOWED_TERMINAL_COMMANDS))
        return ScopeAssessment(
            allowed=False,
            scope_path="terminal:restricted",
            target_resources=(args.command_id,),
            expected_effect="Zablokowana próba uruchomienia niedozwolonego polecenia terminala.",
            denial_reason=(
                f"Polecenie '{args.command_id}' nie należy do jawnej allowlisty terminala "
                f"({allowed_str}). Wykonywanie dowolnej powłoki jest zablokowane."
            ),
        )
    cwd = _resolve_terminal_cwd(args.cwd_scope, ctx)
    if cwd is None or not cwd.is_dir():
        return ScopeAssessment(
            allowed=False,
            scope_path="terminal:restricted",
            target_resources=(args.cwd_scope,),
            expected_effect="Niedozwolony lub nieistniejący katalog roboczy terminala.",
            denial_reason="Katalog roboczy polecenia wykracza poza dozwolony zakres lub nie istnieje.",
        )
    desc = ALLOWED_TERMINAL_COMMANDS[cmd_id]
    return ScopeAssessment(
        allowed=True,
        scope_path=str(cwd),
        target_resources=(desc, str(cwd)),
        expected_effect=f"Uruchomienie kontrolowanego polecenia '{desc}' w katalogu {cwd} (timeout 8 s).",
    )


def _terminal_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, RunTerminalArgs)
    cmd_id = args.command_id.strip().lower()
    argv = _build_terminal_argv(cmd_id, args.limit)
    if argv is None:
        raise ToolExecutionError(f"Wymagane narzędzie CLI dla '{cmd_id}' nie jest dostępne w PATH.")
    cwd = _resolve_terminal_cwd(args.cwd_scope, ctx)
    if cwd is None or not cwd.is_dir():
        raise ToolExecutionError("Katalog roboczy terminala jest niedozwolony lub nie istnieje.")

    try:
        completed = subprocess.run(
            argv,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            cwd=str(cwd),
            shell=False,
            capture_output=True,
            text=True,
            timeout=8.0,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolExecutionError(
            f"Przekroczono limit czasu (8 s) dla polecenia '{cmd_id}'."
        ) from exc
    except OSError as exc:
        raise ToolExecutionError(f"Błąd uruchomienia polecenia '{cmd_id}': {exc}") from exc

    raw_out = completed.stdout or ""
    raw_err = completed.stderr or ""
    truncated = len(raw_out) > MAX_TERMINAL_OUTPUT or len(raw_err) > MAX_TERMINAL_OUTPUT
    stdout = raw_out[:MAX_TERMINAL_OUTPUT].strip()
    stderr = raw_err[:MAX_TERMINAL_OUTPUT].strip()

    first_line = stdout.splitlines()[0] if stdout else "(brak wyjścia)"
    return {
        "command_id": cmd_id,
        "cwd": str(cwd),
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": truncated,
        "summary": f"Polecenie '{ALLOWED_TERMINAL_COMMANDS[cmd_id]}' zakończone (kod {completed.returncode}): {first_line}",
    }


def _terminal_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    exit_code = output.get("exit_code")
    if exit_code != 0:
        err = output.get("stderr") or "brak szczegółów stderr"
        return VerificationOutcome(
            False, f"Polecenie terminala zakończyło się kodem błędu {exit_code}: {err}"
        )
    return VerificationOutcome(True, "Polecenie terminala zakończone kodem 0.")


def build_windows_control_tools() -> tuple[ToolSpec, ...]:
    """Return the Stage 5 Windows Control tool specifications."""
    return (
        ToolSpec(
            name="windows.system_info",
            title="Informacje o sprzęcie i systemie Windows",
            description="Odczytuje parametry sprzętu i OS: procesor (CPU), pamięć RAM, dysk oraz czas pracy Windows.",
            short_description="Sprzęt PC: procesor CPU, RAM, dysk.",
            examples=(
                "jaki procesor mam?",
                "ile mam ramu i jaki procek?",
                "jakie mam parametry komputera?",
                "ile zostało wolnego miejsca na dysku?",
            ),
            tags=("procesor", "procek", "cpu", "ram", "pamiec", "dysk", "sprzet", "komputer", "parametry", "windows"),
            risk_level=RiskLevel.R0,
            args_model=EmptyArgs,
            required_capabilities=frozenset({"read_system"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_sysinfo_scope,
            handler=_sysinfo_handler,
            verifier=_sysinfo_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="windows.launch_app",
            title="Uruchomienie programu",
            description=(
                "Uruchamia program zainstalowany w systemie po nazwie (menu Start, App Paths). Powłoki, narzędzia "
                "administracyjne i programy wymagające uprawnień administratora są zablokowane."
            ),
            short_description="Uruchamia zainstalowany program po nazwie.",
            examples=(
                "włącz notatnik",
                "odpal notatnik",
                "włącz kalkulator",
                "otwórz vs code",
                "włącz eksplorator plików",
                "odpal discorda",
                "open spotify",
            ),
            tags=("uruchom", "wlacz", "odpal", "otworz", "aplikacja", "program", "notatnik", "notepad", "kalkulator", "calc", "eksplorator", "vscode", "terminal"),
            risk_level=RiskLevel.R1,
            args_model=LaunchAppArgs,
            required_capabilities=frozenset({"launch_approved_app"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_launch_app_scope,
            handler=_launch_app_handler,
            verifier=_launch_app_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="files.search",
            title="Wyszukiwanie plików w dozwolonych katalogach",
            description="Wyszukuje pliki po nazwie wyłącznie w katalogu roboczym lub repozytorium projektu.",
            short_description="Szuka plików w projekcie",
            examples=(
                "znajdź plik README",
                "poszukaj plików",
                "gdzie jest plik package.json?",
            ),
            risk_level=RiskLevel.R0,
            args_model=SearchFilesArgs,
            required_capabilities=frozenset({"read_allowed_files"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=8.0,
            scope_validator=_files_search_scope,
            handler=_files_search_handler,
            verifier=_files_search_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="files.read",
            title="Odczyt pliku tekstowego",
            description="Odczytuje plik tekstowy z dozwolonych katalogów (z blokadą sekretów i path traversal).",
            short_description="Odczytuje plik tekstowy.",
            examples=(
                "przeczytaj raport.md",
                "pokaż plik",
                "otwórz i przeczytaj README.md",
            ),
            risk_level=RiskLevel.R0,
            args_model=ReadFileArgs,
            required_capabilities=frozenset({"read_allowed_files"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_files_read_scope,
            handler=_files_read_handler,
            verifier=_files_read_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="files.write",
            title="Zapis lub modyfikacja pliku w katalogu roboczym",
            description="Tworzy lub modyfikuje plik tekstowy w katalogu roboczym AETHER z kopią zapasową .bak.",
            short_description="Zapisuje plik w workspace",
            examples=(
                "zapisz plik raport.txt",
                "utwórz plik lista.md",
                "dopisz do pliku dziennik.txt: krok ukończony",
            ),
            risk_level=RiskLevel.R2,
            args_model=WriteFileArgs,
            required_capabilities=frozenset({"write_workspace_files"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=5.0,
            scope_validator=_files_write_scope,
            handler=_files_write_handler,
            verifier=_files_write_verifier,
            availability_check=_always_available,
        ),
        ToolSpec(
            name="terminal.run_allowed",
            title="Kontrolowane polecenie terminala",
            description="Wykonuje wyłącznie dozwolone polecenia CLI z allowlisty bez powłoki shell, z timeoutem i limitem wyjścia.",
            short_description="Dozwolone polecenia CLI.",
            examples=(
                "status gita",
                "zmiany w gicie",
                "na jakiej gałęzi git jestem?",
                "pokaż ostatnie commity w repozytorium",
                "jaką mam wersję pythona?",
            ),
            risk_level=RiskLevel.R2,
            args_model=RunTerminalArgs,
            required_capabilities=frozenset({"run_allowed_terminal"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=8.0,
            scope_validator=_terminal_scope,
            handler=_terminal_handler,
            verifier=_terminal_verifier,
            availability_check=_always_available,
        ),
    )
