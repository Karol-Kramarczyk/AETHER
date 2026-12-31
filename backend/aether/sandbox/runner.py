"""Isolated `python -I` subprocess runner with runtime filesystem confinement for Ephemeral Sandbox."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_ACTIVE_SANDBOX_PROCS_LOCK = threading.Lock()
_ACTIVE_SANDBOX_PROCS: set[subprocess.Popen[str]] = set()


def terminate_active_sandbox_processes() -> int:
    """Immediately kill all currently running ephemeral sandbox Python subprocesses (Kill-Switch)."""
    with _ACTIVE_SANDBOX_PROCS_LOCK:
        procs = list(_ACTIVE_SANDBOX_PROCS)
    killed = 0
    for proc in procs:
        try:
            if proc.poll() is None:
                proc.kill()
                killed += 1
        except Exception:
            pass
    return killed

from aether.config.logging_setup import redact_text
from aether.sandbox.models import SandboxExecutionResult
from aether.sandbox.validator import SANDBOX_FORBIDDEN_IMPORTS, SANDBOX_NETWORK_IMPORTS

MAX_SANDBOX_OUTPUT_BYTES = 65536
_TRUNCATION_MARKER = "\n...[obcięto wynik powyżej 64 KiB]"

_SAFE_CHILD_ENV_KEYS = frozenset({"PATH", "SYSTEMROOT", "WINDIR"})

_SANDBOX_HARNESS_CODE = r"""
import builtins
import io
import json
import os
import pathlib
import shutil
import sys


def _run_sandbox():
    raw_payload = sys.stdin.read()
    sys.stdin = io.StringIO("")
    payload = json.loads(raw_payload)
    code = payload["code"]
    allowed_root = payload["allowed_root"]
    allow_write = bool(payload["allow_write"])
    forbidden_roots = frozenset(payload["forbidden_imports"])

    # Capture original callables in local closure before monkey-patching.
    _orig_open = builtins.open
    _orig_os_open = os.open
    _orig_os_listdir = os.listdir
    _orig_os_scandir = os.scandir
    _orig_os_walk = os.walk
    _orig_os_mkdir = os.mkdir
    _orig_os_makedirs = os.makedirs
    _orig_os_remove = os.remove
    _orig_os_unlink = os.unlink
    _orig_os_rmdir = os.rmdir
    _orig_os_removedirs = os.removedirs
    _orig_os_rename = os.rename
    _orig_os_replace = os.replace
    _orig_os_renames = os.renames
    _orig_os_chdir = os.chdir
    _orig_os_stat = os.stat
    _orig_os_lstat = os.lstat
    _orig_os_access = os.access
    _orig_os_truncate = os.truncate
    _orig_os_chmod = os.chmod
    _orig_os_utime = os.utime
    _orig_getcwd = os.getcwd
    _orig_realpath = os.path.realpath
    _orig_isabs = os.path.isabs
    _orig_join = os.path.join
    _orig_basename = os.path.basename
    _orig_splitext = os.path.splitext
    _orig_commonpath = os.path.commonpath
    _orig_fspath = os.fspath
    _orig_compile = builtins.compile
    _orig_exec = builtins.exec
    _orig_import = builtins.__import__

    _orig_path_open = pathlib.Path.open
    _orig_path_read_text = pathlib.Path.read_text
    _orig_path_read_bytes = pathlib.Path.read_bytes
    _orig_path_write_text = pathlib.Path.write_text
    _orig_path_write_bytes = pathlib.Path.write_bytes
    _orig_path_mkdir = pathlib.Path.mkdir
    _orig_path_touch = pathlib.Path.touch
    _orig_path_unlink = pathlib.Path.unlink
    _orig_path_rmdir = pathlib.Path.rmdir
    _orig_path_rename = pathlib.Path.rename
    _orig_path_replace = pathlib.Path.replace
    _orig_path_iterdir = pathlib.Path.iterdir
    _orig_path_glob = pathlib.Path.glob
    _orig_path_rglob = pathlib.Path.rglob
    _orig_path_stat = pathlib.Path.stat
    _orig_path_lstat = pathlib.Path.lstat
    _orig_path_exists = pathlib.Path.exists
    _orig_path_is_file = pathlib.Path.is_file
    _orig_path_is_dir = pathlib.Path.is_dir
    _orig_path_is_symlink = pathlib.Path.is_symlink
    _orig_path_resolve = pathlib.Path.resolve

    _orig_shutil_copy = shutil.copy
    _orig_shutil_copy2 = shutil.copy2
    _orig_shutil_copyfile = shutil.copyfile
    _orig_shutil_copytree = shutil.copytree
    _orig_shutil_move = shutil.move

    _root_real = _orig_realpath(allowed_root)
    _secret_exts = frozenset({".token", ".key", ".pem", ".pfx", ".p12"})
    _write_mode_chars = frozenset({"w", "a", "x", "+"})
    _write_os_flags = (
        getattr(os, "O_WRONLY", 1)
        | getattr(os, "O_RDWR", 2)
        | getattr(os, "O_CREAT", 0)
        | getattr(os, "O_TRUNC", 0)
        | getattr(os, "O_APPEND", 0)
        | getattr(os, "O_EXCL", 0)
    )

    def _within_root(resolved_path):
        try:
            return _orig_commonpath([_root_real, resolved_path]) == _root_real
        except ValueError:
            return False

    def _is_secret_name(resolved_path):
        name = _orig_basename(resolved_path).lower()
        if name == ".env.example":
            return False
        if name == ".env" or name.startswith(".env."):
            return True
        if name.startswith("id_rsa") or name.startswith("id_ed25519"):
            return True
        _, ext = _orig_splitext(name)
        return ext in _secret_exts

    _in_confine = False

    def _confine(raw_path, *, write=False):
        nonlocal _in_confine
        if isinstance(raw_path, int):
            raise PermissionError("Bezpośredni dostęp do deskryptorów plików jest zablokowany w sandboxie.")
        p = _orig_fspath(raw_path)
        if isinstance(p, bytes):
            p = p.decode("utf-8")
        if "\x00" in p:
            raise PermissionError("Wykryto niedozwolony znak NUL w ścieżce.")
        if p.startswith("\\\\") or p.startswith("//"):
            raise PermissionError("Ścieżki sieciowe UNC są zablokowane w sandboxie.")
        joined = p if _orig_isabs(p) else _orig_join(_orig_getcwd(), p)
        _in_confine = True
        try:
            resolved = _orig_realpath(joined)
        finally:
            _in_confine = False
        if not _within_root(resolved):
            raise PermissionError(f"Dostęp poza dozwolony katalog roboczy jest zablokowany: {p}")
        if _is_secret_name(resolved):
            raise PermissionError(f"Dostęp do pliku sekretów jest zablokowany w sandboxie: {p}")
        if write and not allow_write:
            raise PermissionError("Zapis i modyfikacja plików są zablokowane w trybie tylko do odczytu (R2).")
        return resolved

    def _mode_writes(mode):
        return any(ch in _write_mode_chars for ch in str(mode).lower())

    def _blocked_op(*_args, **_kwargs):
        raise PermissionError("Ta operacja systemowa jest zablokowana w izolowanym sandboxie.")

    # --- Patch open / io.open ---
    def _confined_open(file, mode="r", *args, **kwargs):
        resolved = _confine(file, write=_mode_writes(mode))
        return _orig_open(resolved, mode, *args, **kwargs)

    builtins.open = _confined_open
    io.open = _confined_open

    # --- Patch os filesystem & process functions ---
    def _confined_os_open(path, flags, *args, **kwargs):
        is_write = bool(flags & _write_os_flags)
        resolved = _confine(path, write=is_write)
        return _orig_os_open(resolved, flags, *args, **kwargs)

    def _confined_os_listdir(path="."):
        resolved = _confine("." if path is None else path, write=False)
        return _orig_os_listdir(resolved)

    def _confined_os_scandir(path="."):
        resolved = _confine("." if path is None else path, write=False)
        return _orig_os_scandir(resolved)

    def _confined_os_walk(top, topdown=True, onerror=None, followlinks=False):
        resolved = _confine(top, write=False)
        return _orig_os_walk(resolved, topdown=topdown, onerror=onerror, followlinks=False)

    def _confined_os_mkdir(path, *args, **kwargs):
        resolved = _confine(path, write=True)
        return _orig_os_mkdir(resolved, *args, **kwargs)

    def _confined_os_makedirs(name, *args, **kwargs):
        resolved = _confine(name, write=True)
        return _orig_os_makedirs(resolved, *args, **kwargs)

    def _confined_os_remove(path, *args, **kwargs):
        resolved = _confine(path, write=True)
        return _orig_os_remove(resolved, *args, **kwargs)

    def _confined_os_unlink(path, *args, **kwargs):
        resolved = _confine(path, write=True)
        return _orig_os_unlink(resolved, *args, **kwargs)

    def _confined_os_rmdir(path, *args, **kwargs):
        resolved = _confine(path, write=True)
        return _orig_os_rmdir(resolved, *args, **kwargs)

    def _confined_os_removedirs(name):
        resolved = _confine(name, write=True)
        return _orig_os_removedirs(resolved)

    def _confined_os_rename(src, dst, *args, **kwargs):
        r_src = _confine(src, write=True)
        r_dst = _confine(dst, write=True)
        return _orig_os_rename(r_src, r_dst, *args, **kwargs)

    def _confined_os_replace(src, dst, *args, **kwargs):
        r_src = _confine(src, write=True)
        r_dst = _confine(dst, write=True)
        return _orig_os_replace(r_src, r_dst, *args, **kwargs)

    def _confined_os_renames(old, new):
        r_old = _confine(old, write=True)
        r_new = _confine(new, write=True)
        return _orig_os_renames(r_old, r_new)

    def _confined_os_chdir(path):
        resolved = _confine(path, write=False)
        return _orig_os_chdir(resolved)

    def _safe_realpath(path_str):
        nonlocal _in_confine
        _in_confine = True
        try:
            return _orig_realpath(path_str)
        finally:
            _in_confine = False

    def _confined_os_stat(path, *args, **kwargs):
        if _in_confine:
            return _orig_os_stat(path, *args, **kwargs)
        resolved = _confine(path, write=False)
        return _orig_os_stat(resolved, *args, **kwargs)

    def _confined_os_lstat(path, *args, **kwargs):
        if _in_confine:
            return _orig_os_lstat(path, *args, **kwargs)
        resolved = _confine(path, write=False)
        return _orig_os_lstat(resolved, *args, **kwargs)

    def _confined_os_access(path, mode, *args, **kwargs):
        resolved = _confine(path, write=False)
        return _orig_os_access(resolved, mode, *args, **kwargs)

    def _confined_os_truncate(path, length):
        resolved = _confine(path, write=True)
        return _orig_os_truncate(resolved, length)

    def _confined_os_chmod(path, mode, *args, **kwargs):
        resolved = _confine(path, write=True)
        return _orig_os_chmod(resolved, mode, *args, **kwargs)

    def _confined_os_utime(path, *args, **kwargs):
        resolved = _confine(path, write=True)
        return _orig_os_utime(resolved, *args, **kwargs)

    os.open = _confined_os_open
    os.listdir = _confined_os_listdir
    os.scandir = _confined_os_scandir
    os.walk = _confined_os_walk
    os.mkdir = _confined_os_mkdir
    os.makedirs = _confined_os_makedirs
    os.remove = _confined_os_remove
    os.unlink = _confined_os_unlink
    os.rmdir = _confined_os_rmdir
    os.removedirs = _confined_os_removedirs
    os.rename = _confined_os_rename
    os.replace = _confined_os_replace
    os.renames = _confined_os_renames
    os.chdir = _confined_os_chdir
    os.stat = _confined_os_stat
    os.lstat = _confined_os_lstat
    os.access = _confined_os_access
    os.truncate = _confined_os_truncate
    os.chmod = _confined_os_chmod
    os.utime = _confined_os_utime

    for _danger in (
        "system", "popen", "symlink", "link", "fork", "kill", "killpg",
        "putenv", "unsetenv", "startfile", "execl", "execle", "execlp",
        "execlpe", "execv", "execve", "execvp", "execvpe", "spawnl",
        "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp",
        "spawnvpe", "posix_spawn", "posix_spawnp", "chroot", "chown",
    ):
        if hasattr(os, _danger):
            setattr(os, _danger, _blocked_op)

    # --- Patch pathlib.Path methods ---
    def _confined_path_open(self, mode="r", *args, **kwargs):
        resolved = _confine(self, write=_mode_writes(mode))
        return _orig_open(resolved, mode, *args, **kwargs)

    def _confined_path_read_text(self, *args, **kwargs):
        resolved = _confine(self, write=False)
        return _orig_path_read_text(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_read_bytes(self):
        resolved = _confine(self, write=False)
        return _orig_path_read_bytes(pathlib.Path(resolved))

    def _confined_path_write_text(self, data, *args, **kwargs):
        resolved = _confine(self, write=True)
        return _orig_path_write_text(pathlib.Path(resolved), data, *args, **kwargs)

    def _confined_path_write_bytes(self, data):
        resolved = _confine(self, write=True)
        return _orig_path_write_bytes(pathlib.Path(resolved), data)

    def _confined_path_mkdir(self, *args, **kwargs):
        resolved = _confine(self, write=True)
        return _orig_path_mkdir(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_touch(self, *args, **kwargs):
        resolved = _confine(self, write=True)
        return _orig_path_touch(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_unlink(self, *args, **kwargs):
        resolved = _confine(self, write=True)
        return _orig_path_unlink(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_rmdir(self):
        resolved = _confine(self, write=True)
        return _orig_path_rmdir(pathlib.Path(resolved))

    def _confined_path_rename(self, target):
        r_src = _confine(self, write=True)
        r_dst = _confine(target, write=True)
        return _orig_path_rename(pathlib.Path(r_src), pathlib.Path(r_dst))

    def _confined_path_replace(self, target):
        r_src = _confine(self, write=True)
        r_dst = _confine(target, write=True)
        return _orig_path_replace(pathlib.Path(r_src), pathlib.Path(r_dst))

    def _confined_path_iterdir(self):
        resolved = _confine(self, write=False)
        for item in _orig_path_iterdir(pathlib.Path(resolved)):
            if _within_root(_safe_realpath(str(item))):
                yield item

    def _check_glob_pattern(pattern):
        pat = str(pattern)
        norm = pat.replace("\\", "/")
        if norm.startswith("/") or norm.startswith("~") or ".." in norm.split("/"):
            raise PermissionError(f"Wzorzec glob poza katalogiem roboczym jest zablokowany: {pat}")

    def _confined_path_glob(self, pattern, *args, **kwargs):
        _check_glob_pattern(pattern)
        resolved = _confine(self, write=False)
        for item in _orig_path_glob(pathlib.Path(resolved), pattern, *args, **kwargs):
            if _within_root(_safe_realpath(str(item))):
                yield item

    def _confined_path_rglob(self, pattern, *args, **kwargs):
        _check_glob_pattern(pattern)
        resolved = _confine(self, write=False)
        for item in _orig_path_rglob(pathlib.Path(resolved), pattern, *args, **kwargs):
            if _within_root(_safe_realpath(str(item))):
                yield item

    def _confined_path_stat(self, *args, **kwargs):
        resolved = _confine(self, write=False)
        return _orig_path_stat(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_lstat(self):
        resolved = _confine(self, write=False)
        return _orig_path_lstat(pathlib.Path(resolved))

    def _confined_path_exists(self, *args, **kwargs):
        resolved = _confine(self, write=False)
        return _orig_path_exists(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_is_file(self, *args, **kwargs):
        resolved = _confine(self, write=False)
        return _orig_path_is_file(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_is_dir(self, *args, **kwargs):
        resolved = _confine(self, write=False)
        return _orig_path_is_dir(pathlib.Path(resolved), *args, **kwargs)

    def _confined_path_is_symlink(self):
        resolved = _confine(self, write=False)
        return _orig_path_is_symlink(pathlib.Path(resolved))

    def _confined_path_resolve(self, *args, **kwargs):
        resolved = _confine(self, write=False)
        return _orig_path_resolve(pathlib.Path(resolved), *args, **kwargs)

    pathlib.Path.open = _confined_path_open
    pathlib.Path.read_text = _confined_path_read_text
    pathlib.Path.read_bytes = _confined_path_read_bytes
    pathlib.Path.write_text = _confined_path_write_text
    pathlib.Path.write_bytes = _confined_path_write_bytes
    pathlib.Path.mkdir = _confined_path_mkdir
    pathlib.Path.touch = _confined_path_touch
    pathlib.Path.unlink = _confined_path_unlink
    pathlib.Path.rmdir = _confined_path_rmdir
    pathlib.Path.rename = _confined_path_rename
    pathlib.Path.replace = _confined_path_replace
    pathlib.Path.iterdir = _confined_path_iterdir
    pathlib.Path.glob = _confined_path_glob
    pathlib.Path.rglob = _confined_path_rglob
    pathlib.Path.stat = _confined_path_stat
    pathlib.Path.lstat = _confined_path_lstat
    pathlib.Path.exists = _confined_path_exists
    pathlib.Path.is_file = _confined_path_is_file
    pathlib.Path.is_dir = _confined_path_is_dir
    pathlib.Path.is_symlink = _confined_path_is_symlink
    pathlib.Path.resolve = _confined_path_resolve
    pathlib.Path.symlink_to = _blocked_op
    pathlib.Path.hardlink_to = _blocked_op
    pathlib.Path.chmod = _blocked_op
    pathlib.Path.lchmod = _blocked_op

    # --- Patch shutil ---
    def _confined_shutil_copy(src, dst, *args, **kwargs):
        return _orig_shutil_copy(_confine(src, write=False), _confine(dst, write=True), *args, **kwargs)

    def _confined_shutil_copy2(src, dst, *args, **kwargs):
        return _orig_shutil_copy2(_confine(src, write=False), _confine(dst, write=True), *args, **kwargs)

    def _confined_shutil_copyfile(src, dst, *args, **kwargs):
        return _orig_shutil_copyfile(_confine(src, write=False), _confine(dst, write=True), *args, **kwargs)

    def _confined_shutil_copytree(src, dst, *args, **kwargs):
        return _orig_shutil_copytree(_confine(src, write=False), _confine(dst, write=True), *args, **kwargs)

    def _confined_shutil_move(src, dst, *args, **kwargs):
        return _orig_shutil_move(_confine(src, write=True), _confine(dst, write=True), *args, **kwargs)

    shutil.copy = _confined_shutil_copy
    shutil.copy2 = _confined_shutil_copy2
    shutil.copyfile = _confined_shutil_copyfile
    shutil.copytree = _confined_shutil_copytree
    shutil.move = _confined_shutil_move
    shutil.rmtree = _blocked_op
    shutil.chown = _blocked_op
    shutil.unpack_archive = _blocked_op
    shutil.make_archive = _blocked_op

    # --- Restricted builtins & import guard for user script namespace ---
    _blocked_builtin_names = frozenset(
        {
            "eval",
            "exec",
            "compile",
            "breakpoint",
            "getattr",
            "setattr",
            "delattr",
            "globals",
            "locals",
            "vars",
            "input",
        }
    )

    def _restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level and level > 0:
            raise ImportError("Importy względne są zablokowane w sandboxie.")
        root = str(name).split(".")[0]
        if root == "aether" or root in forbidden_roots:
            raise ImportError(f"Import modułu '{name}' jest zablokowany w sandboxie.")
        return _orig_import(name, globals, locals, fromlist, level)

    safe_builtins = {
        k: v for k, v in builtins.__dict__.items() if k not in _blocked_builtin_names
    }
    safe_builtins["open"] = _confined_open
    safe_builtins["__import__"] = _restricted_import

    exec_globals = {
        "__builtins__": safe_builtins,
        "__name__": "__main__",
    }

    try:
        compiled = _orig_compile(code, "<ephemeral_script>", "exec")
        _orig_exec(compiled, exec_globals, exec_globals)
    except SystemExit as exc:
        code_val = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        sys.exit(code_val)
    except BaseException as exc:
        sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        sys.stderr.flush()
        sys.exit(1)


if __name__ == "__main__":
    _run_sandbox()
"""


def build_sanitized_sandbox_env(temp_dir: Path | None = None) -> dict[str, str]:
    """Build a strictly stripped child environment with zero secrets and isolated TEMP/TMP."""
    env: dict[str, str] = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    for key in _SAFE_CHILD_ENV_KEYS:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val

    if temp_dir is not None:
        resolved_tmp = str(temp_dir.resolve())
        env["TEMP"] = resolved_tmp
        env["TMP"] = resolved_tmp
        env["TMPDIR"] = resolved_tmp

    return env


def _decode_stream(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _truncate_and_redact(text: str, max_bytes: int = MAX_SANDBOX_OUTPUT_BYTES) -> tuple[str, bool]:
    """Redact secrets and enforce a strict UTF-8 byte cap on captured output."""
    redacted = redact_text(text)
    encoded = redacted.encode("utf-8")
    if len(encoded) <= max_bytes:
        return redacted, False
    sliced = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return f"{sliced}{_TRUNCATION_MARKER}", True


def execute_ephemeral_script(
    code: str,
    *,
    allowed_root: Path,
    allow_write: bool = False,
    timeout_seconds: int = 10,
) -> SandboxExecutionResult:
    """Execute a validated Python script inside an isolated `python -I` subprocess."""
    clamped_timeout = max(1, min(30, int(timeout_seconds)))
    target_dir = allowed_root.resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    forbidden_imports = sorted(SANDBOX_FORBIDDEN_IMPORTS | SANDBOX_NETWORK_IMPORTS)
    stdin_payload = json.dumps(
        {
            "code": code,
            "allowed_root": str(target_dir),
            "allow_write": bool(allow_write),
            "forbidden_imports": forbidden_imports,
        },
        ensure_ascii=False,
    )

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="aether_sandbox_") as isolated_tmp:
        env = build_sanitized_sandbox_env(Path(isolated_tmp))
        proc: subprocess.Popen[str] | None = None
        try:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-X", "utf8", "-c", _SANDBOX_HARNESS_CODE],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(target_dir),
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
            with _ACTIVE_SANDBOX_PROCS_LOCK:
                _ACTIVE_SANDBOX_PROCS.add(proc)
            raw_stdout, raw_stderr = proc.communicate(
                input=stdin_payload,
                timeout=clamped_timeout,
            )
            returncode = proc.returncode
        except subprocess.TimeoutExpired as exc:
            if proc is not None:
                try:
                    proc.kill()
                    proc.communicate(timeout=1.0)
                except Exception:
                    pass
            duration_ms = max(1, int((time.monotonic() - started) * 1000))
            out_text, out_trunc = _truncate_and_redact(_decode_stream(exc.stdout))
            err_text, err_trunc = _truncate_and_redact(_decode_stream(exc.stderr))
            return SandboxExecutionResult(
                ok=False,
                exit_code=None,
                stdout=out_text,
                stderr=err_text,
                truncated=out_trunc or err_trunc,
                timed_out=True,
                duration_ms=duration_ms,
                working_dir=str(target_dir),
                error=f"Przekroczono limit czasu wykonania skryptu ({clamped_timeout} s).",
            )
        except OSError as exc:
            duration_ms = max(1, int((time.monotonic() - started) * 1000))
            return SandboxExecutionResult(
                ok=False,
                exit_code=None,
                stdout="",
                stderr="",
                truncated=False,
                timed_out=False,
                duration_ms=duration_ms,
                working_dir=str(target_dir),
                error=f"Błąd uruchomienia podprocesu sandbox: {exc}",
            )
        finally:
            if proc is not None:
                with _ACTIVE_SANDBOX_PROCS_LOCK:
                    _ACTIVE_SANDBOX_PROCS.discard(proc)

    duration_ms = max(1, int((time.monotonic() - started) * 1000))
    stdout_clean, stdout_trunc = _truncate_and_redact(raw_stdout or "")
    stderr_clean, stderr_trunc = _truncate_and_redact(raw_stderr or "")
    ok = returncode == 0
    error_msg: str | None = None
    if not ok:
        error_msg = (
            stderr_clean.strip()
            or f"Skrypt Python zakończył się kodem błędu {returncode}."
        )

    return SandboxExecutionResult(
        ok=ok,
        exit_code=returncode,
        stdout=stdout_clean,
        stderr=stderr_clean,
        truncated=stdout_trunc or stderr_trunc,
        timed_out=False,
        duration_ms=duration_ms,
        working_dir=str(target_dir),
        error=error_msg,
    )
