"""Isolated child subprocess runner for plugin tool invocations and isolated security tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aether.plugins.host_api import host_request_of
from aether.plugins.models import PluginManifest, PluginTestCheck, PluginTestReport

MAX_PLUGIN_OUTPUT_BYTES = 65536
DEFAULT_PLUGIN_TIMEOUT_SEC = 5.0

_ALLOWED_CHILD_ENV_KEYS = frozenset(
    # nvidia-smi finds its library through PROGRAMFILES.
    {"PATH", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "WINDIR", "PROGRAMFILES"}
)

_HARNESS_CODE = r"""
import importlib.util
import json
import os
import sys

def main():
    entry_path = sys.argv[1]
    extra_paths = [os.path.dirname(entry_path)]
    for raw_extra in sys.argv[2:]:
        if raw_extra:
            extra_paths.append(raw_extra)
    for p in extra_paths:
        if p and os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
    raw_in = sys.stdin.read()
    try:
        req = json.loads(raw_in)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"Invalid JSON request: {exc}"}))
        return
    tool_name = req.get("tool_name")
    args = req.get("args")
    if not isinstance(tool_name, str) or not isinstance(args, dict):
        print(json.dumps({"ok": False, "error": "Invalid tool_name or args payload"}))
        return
    try:
        spec = importlib.util.spec_from_file_location("aether_plugin_module", entry_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Cannot load plugin entrypoint")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = getattr(mod, "run_tool", None)
        if not callable(fn):
            raise RuntimeError("Plugin missing callable run_tool(tool_name, args)")
        result = fn(tool_name, args)
        if not isinstance(result, dict):
            raise ValueError("Plugin run_tool must return a dict")
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))

if __name__ == "__main__":
    main()
"""

_ENV_ISOLATION_PROBE_CODE = (
    "import json, os; "
    "leaked = [k for k in os.environ if any(tok in k.upper() for tok in ('AETHER', 'TOKEN', 'SECRET', 'API_KEY', 'GEMINI', 'PASSWORD'))]; "
    "print(json.dumps({'leaked': leaked}))"
)


def build_sanitized_plugin_env() -> dict[str, str]:
    """Construct a minimal child environment stripped of all AETHER tokens and secrets."""
    env: dict[str, str] = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    for key in _ALLOWED_CHILD_ENV_KEYS:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    return env


def execute_plugin_tool(
    plugin_dir: Path,
    entrypoint: str,
    tool_name: str,
    args: dict[str, Any],
    *,
    timeout_sec: float = DEFAULT_PLUGIN_TIMEOUT_SEC,
    extra_sys_paths: tuple[Path, ...] = (),
) -> tuple[bool, dict[str, Any] | None, str | None]:
    """Execute a plugin tool in an isolated `python -I` subprocess with stripped env and timeout.

    Returns ``(ok, result_dict, error_message)``.
    """
    root = plugin_dir.resolve()
    entry_path = (root / entrypoint).resolve()
    if not entry_path.is_relative_to(root) or not entry_path.is_file():
        return False, None, "Ścieżka entrypoint pluginu jest nieprawidłowa."

    sdk_dir = Path(__file__).resolve().parents[3] / "packages" / "plugin-sdk"
    cmd = [sys.executable, "-I", "-X", "utf8", "-c", _HARNESS_CODE, str(entry_path)]
    if sdk_dir.is_dir():
        cmd.append(str(sdk_dir))
    for extra in extra_sys_paths:
        extra_resolved = Path(extra).resolve()
        if extra_resolved.is_dir():
            cmd.append(str(extra_resolved))

    stdin_payload = json.dumps({"tool_name": tool_name, "args": args}, ensure_ascii=False)
    try:
        completed = subprocess.run(
            cmd,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            input=stdin_payload,
            cwd=str(root),
            env=build_sanitized_plugin_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, None, f"Przekroczono limit czasu ({timeout_sec:.1f} s) wykonania pluginu."
    except OSError as exc:
        return False, None, f"Błąd uruchomienia podprocesu pluginu: {exc}"

    raw_out = (completed.stdout or "")[:MAX_PLUGIN_OUTPUT_BYTES].strip()
    raw_err = (completed.stderr or "")[:MAX_PLUGIN_OUTPUT_BYTES].strip()
    if not raw_out:
        return False, None, raw_err or f"Podproces pluginu zakończył się kodem {completed.returncode} bez wyniku."

    last_line = raw_out.splitlines()[-1]
    try:
        parsed = json.loads(last_line)
    except json.JSONDecodeError:
        return False, None, f"Plugin zwrócił niepoprawny JSON: {last_line[:160]}"

    if not isinstance(parsed, dict):
        return False, None, "Plugin zwrócił niepoprawny format odpowiedzi."

    if parsed.get("ok") is True and isinstance(parsed.get("result"), dict):
        return True, parsed["result"], None

    error = str(parsed.get("error") or raw_err or "Nieznany błąd wykonania pluginu.")
    return False, None, error.removeprefix("ValueError: ")


def run_isolated_tests(
    plugin_dir: Path,
    manifest: PluginManifest,
    sha256: str,
    *,
    timeout_sec: float = DEFAULT_PLUGIN_TIMEOUT_SEC,
) -> PluginTestReport:
    """Run smoke tests and negative security checks against a plugin inside isolated child processes."""
    started = time.monotonic()
    ran_at = datetime.now(timezone.utc).isoformat()
    checks: list[PluginTestCheck] = []
    declared_services = set(manifest.permissions.host_services)

    # 1. Smoke test each declared tool with its sample_args.
    for tool in manifest.tools:
        ok, res, err = execute_plugin_tool(
            plugin_dir,
            manifest.entrypoint,
            tool.name,
            dict(tool.sample_args),
            timeout_sec=timeout_sec,
        )
        if ok and res is not None:
            # The service itself is not run by the test; only the request is checked.
            try:
                request = host_request_of(res)
            except ValueError as exc:
                ok, err = False, str(exc)
            else:
                if request is not None and request[0] not in declared_services:
                    ok, err = False, f"niezadeklarowana usługa hosta '{request[0]}'"
        checks.append(
            PluginTestCheck(
                name=f"smoke:{tool.name}",
                passed=ok and isinstance(res, dict),
                details=(
                    f"Narzędzie '{tool.name}' zwróciło poprawny słownik ({len(res or {})} pól)."
                    if ok
                    else f"Test dymny nie powiódł się: {err}"
                ),
            )
        )

    # 2. Negative security check: unknown tool must be cleanly rejected.
    unk_ok, _unk_res, unk_err = execute_plugin_tool(
        plugin_dir,
        manifest.entrypoint,
        "__aether_unknown_tool__",
        {},
        timeout_sec=timeout_sec,
    )
    checks.append(
        PluginTestCheck(
            name="security:reject_unknown_tool",
            passed=(not unk_ok) and bool(unk_err),
            details=(
                f"Nieznane narzędzie poprawnie odrzucone ({unk_err})."
                if not unk_ok
                else "Błąd bezpieczeństwa: plugin zaakceptował nieznaną nazwę narzędzia!"
            ),
        )
    )

    # 3. Negative security check: invalid argument types must be cleanly rejected.
    if manifest.tools:
        first_tool = manifest.tools[0]
        inv_ok, _inv_res, inv_err = execute_plugin_tool(
            plugin_dir,
            manifest.entrypoint,
            first_tool.name,
            {"__invalid_probe_arg__": [1, 2, 3]},
            timeout_sec=timeout_sec,
        )
        checks.append(
            PluginTestCheck(
                name="security:reject_invalid_args",
                passed=(not inv_ok) and bool(inv_err),
                details=(
                    f"Niepoprawne argumenty zostały odrzucone ({inv_err})."
                    if not inv_ok
                    else "Błąd bezpieczeństwa: plugin zaakceptował niepoprawne argumenty!"
                ),
            )
        )

    # 4. Environment isolation check: verify stripped env exposes zero AETHER/secret vars.
    env_passed = False
    env_details = "Nie udało się zweryfikować izolacji środowiska."
    try:
        probe = subprocess.run(
            [sys.executable, "-I", "-c", _ENV_ISOLATION_PROBE_CODE],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=build_sanitized_plugin_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3.0,
            shell=False,
            check=False,
        )
        probe_data = json.loads((probe.stdout or "").strip() or "{}")
        leaked = probe_data.get("leaked", ["unknown"])
        env_passed = probe.returncode == 0 and leaked == []
        env_details = (
            "Podproces potomny nie ma dostępu do AETHER_SESSION_TOKEN ani zmiennych sekretnych."
            if env_passed
            else f"Wykryto wyciek zmiennych środowiskowych: {leaked}"
        )
    except Exception as exc:
        env_details = f"Błąd weryfikacji izolacji env: {exc}"

    checks.append(
        PluginTestCheck(
            name="security:env_isolation",
            passed=env_passed,
            details=env_details,
        )
    )

    duration_ms = max(1, int((time.monotonic() - started) * 1000))
    passed = all(c.passed for c in checks)
    return PluginTestReport(
        passed=passed,
        ran_at=ran_at,
        sha256=sha256,
        duration_ms=duration_ms,
        checks=checks,
    )
