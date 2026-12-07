"""Static manifest and Python AST security validator with deterministic SHA-256 hashing."""

from __future__ import annotations

import ast
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from aether.plugins.models import (
    PluginManifest,
    StaticValidationReport,
    ValidationIssue,
)

FORBIDDEN_IMPORTS = frozenset(
    {
        "subprocess",
        "ctypes",
        "winreg",
        "pickle",
        "marshal",
        "importlib",
        "pty",
        "fcntl",
        "multiprocessing",
        "webbrowser",
        "runpy",
        "code",
        "pdb",
    }
)

NETWORK_IMPORTS = frozenset(
    {
        "socket",
        "urllib",
        "http",
        "httpx",
        "requests",
        "aiohttp",
        "ssl",
        "ftplib",
        "smtplib",
        "telnetlib",
        "xmlrpc",
    }
)

FORBIDDEN_AETHER_PREFIXES = (
    "aether.core.permissions",
    "aether.database",
    "aether.config.secrets",
    "aether.api",
    "aether.tools.registry",
    "aether",
)

FORBIDDEN_BUILTINS = frozenset({"eval", "exec", "compile", "__import__", "breakpoint"})

FORBIDDEN_ATTR_CALLS: dict[str, frozenset[str]] = {
    "os": frozenset(
        {
            "system",
            "popen",
            "spawnl",
            "spawnle",
            "spawnlp",
            "spawnlpe",
            "spawnv",
            "spawnve",
            "spawnvp",
            "spawnvpe",
            "execl",
            "execle",
            "execlp",
            "execv",
            "execve",
            "execvp",
            "fork",
            "kill",
            "remove",
            "unlink",
            "rmdir",
        }
    ),
    "shutil": frozenset({"rmtree"}),
    "subprocess": frozenset({"run", "Popen", "call", "check_call", "check_output"}),
}

# Backward-compatible private aliases used within plugin validation and tests.
_FORBIDDEN_IMPORTS = FORBIDDEN_IMPORTS
_NETWORK_IMPORTS = NETWORK_IMPORTS
_FORBIDDEN_AETHER_PREFIXES = FORBIDDEN_AETHER_PREFIXES
_FORBIDDEN_BUILTINS = FORBIDDEN_BUILTINS
_FORBIDDEN_ATTR_CALLS = FORBIDDEN_ATTR_CALLS


def compute_plugin_sha256(plugin_dir: Path) -> str:
    """Compute a deterministic SHA-256 across manifest.json and all plugin .py files."""
    digest = hashlib.sha256()
    root = plugin_dir.resolve()
    files: list[Path] = []
    manifest_file = root / "manifest.json"
    if manifest_file.is_file():
        files.append(manifest_file)
    for py_file in sorted(root.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        if py_file.is_file():
            files.append(py_file)

    for path in files:
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def _resolve_safe_entrypoint(plugin_dir: Path, entrypoint: str) -> Path | None:
    raw = entrypoint.strip()
    if not raw or not raw.endswith(".py"):
        return None
    if raw.startswith(("/", "\\")) or ".." in Path(raw).parts or ":" in raw:
        return None
    root = plugin_dir.resolve()
    candidate = (root / raw).resolve()
    if not candidate.is_relative_to(root):
        return None
    return candidate


def _inspect_python_ast(
    py_path: Path,
    rel_name: str,
    *,
    allow_network: bool,
    require_run_tool: bool,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    try:
        source = py_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_name)
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        issues.append(
            ValidationIssue(
                severity="error",
                code="SYNTAX_ERROR",
                message=f"Błąd parsowania pliku '{rel_name}': {exc}",
                location=rel_name,
            )
        )
        return issues

    found_run_tool = False
    for top_node in tree.body:
        if isinstance(top_node, ast.FunctionDef) and top_node.name == "run_tool":
            if len(top_node.args.args) >= 2:
                found_run_tool = True

    if require_run_tool and not found_run_tool:
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_ENTRYPOINT_FUNCTION",
                message=f"Plik wejściowy '{rel_name}' musi definiować funkcję run_tool(tool_name, args).",
                location=rel_name,
            )
        )

    # Track imported module aliases (e.g. `import os as _os`) to detect obfuscated calls.
    alias_to_root: dict[str, str] = {}

    for node in ast.walk(tree):
        line_loc = f"{rel_name}:{getattr(node, 'lineno', '?')}"

        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                root_mod = mod.split(".")[0]
                local_name = alias.asname or root_mod
                alias_to_root[local_name] = root_mod
                _check_module_import(mod, root_mod, allow_network, line_loc, issues)

        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root_mod = mod.split(".")[0] if mod else ""
            if mod:
                _check_module_import(mod, root_mod, allow_network, line_loc, issues)
            for alias in node.names:
                if root_mod in _FORBIDDEN_ATTR_CALLS and alias.name in _FORBIDDEN_ATTR_CALLS[root_mod]:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="FORBIDDEN_IMPORT_SYMBOL",
                            message=f"Niedozwolony symbol '{root_mod}.{alias.name}'.",
                            location=line_loc,
                        )
                    )

        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in _FORBIDDEN_BUILTINS:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="FORBIDDEN_BUILTIN",
                        message=f"Niedozwolone wywołanie wbudowane '{func.id}()'.",
                        location=line_loc,
                    )
                )
            elif isinstance(func, ast.Attribute):
                if isinstance(func.value, ast.Name):
                    target_mod = alias_to_root.get(func.value.id, func.value.id)
                    banned = _FORBIDDEN_ATTR_CALLS.get(target_mod)
                    if banned and func.attr in banned:
                        issues.append(
                            ValidationIssue(
                                severity="error",
                                code="FORBIDDEN_CALL",
                                message=f"Niedozwolone wywołanie '{target_mod}.{func.attr}()'.",
                                location=line_loc,
                            )
                        )

    return issues


def _check_module_import(
    full_module: str,
    root_module: str,
    allow_network: bool,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    if any(full_module == prefix or full_module.startswith(f"{prefix}.") for prefix in _FORBIDDEN_AETHER_PREFIXES):
        issues.append(
            ValidationIssue(
                severity="error",
                code="FORBIDDEN_INTERNAL_IMPORT",
                message=f"Plugin nie może importować wewnętrznych modułów AETHER ('{full_module}').",
                location=location,
            )
        )
        return

    if root_module in _FORBIDDEN_IMPORTS:
        issues.append(
            ValidationIssue(
                severity="error",
                code="FORBIDDEN_IMPORT",
                message=f"Niedozwolony moduł '{full_module}' w kodzie pluginu.",
                location=location,
            )
        )
        return

    if not allow_network and root_module in _NETWORK_IMPORTS:
        issues.append(
            ValidationIssue(
                severity="error",
                code="UNDECLARED_NETWORK_IMPORT",
                message=(
                    f"Import modułu sieciowego '{full_module}' jest zablokowany, "
                    "gdy manifest deklaruje permissions.network = false."
                ),
                location=location,
            )
        )


def validate_plugin_directory(plugin_dir: Path) -> tuple[PluginManifest | None, StaticValidationReport]:
    """Perform full static manifest + AST security validation on a plugin directory."""
    checked_at = datetime.now(timezone.utc).isoformat()
    sha256 = compute_plugin_sha256(plugin_dir)
    issues: list[ValidationIssue] = []

    manifest_path = plugin_dir / "manifest.json"
    if not manifest_path.is_file():
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_MANIFEST",
                message="Brak pliku manifest.json w katalogu pluginu.",
                location="manifest.json",
            )
        )
        return None, StaticValidationReport(
            passed=False, checked_at=checked_at, sha256=sha256, issues=issues
        )

    try:
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        issues.append(
            ValidationIssue(
                severity="error",
                code="INVALID_MANIFEST_JSON",
                message=f"Niepoprawny JSON w manifest.json: {exc}",
                location="manifest.json",
            )
        )
        return None, StaticValidationReport(
            passed=False, checked_at=checked_at, sha256=sha256, issues=issues
        )

    try:
        manifest = PluginManifest.model_validate(raw_manifest)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", ()))
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="MANIFEST_SCHEMA_ERROR",
                    message=f"{loc}: {err.get('msg')}" if loc else str(err.get("msg")),
                    location="manifest.json",
                )
            )
        return None, StaticValidationReport(
            passed=False, checked_at=checked_at, sha256=sha256, issues=issues
        )

    if manifest.permissions.admin:
        issues.append(
            ValidationIssue(
                severity="error",
                code="ADMIN_FORBIDDEN",
                message="Pluginy nie mogą żądać uprawnień administracyjnych (permissions.admin = true).",
                location="manifest.json",
            )
        )

    if manifest.risk_level == "R4":
        issues.append(
            ValidationIssue(
                severity="error",
                code="R4_FORBIDDEN",
                message="Poziom ryzyka R4 jest zablokowany dla pluginów.",
                location="manifest.json",
            )
        )

    if not manifest.tools:
        issues.append(
            ValidationIssue(
                severity="error",
                code="NO_TOOLS_DECLARED",
                message="Manifest pluginu musi deklarować co najmniej jedno narzędzie w polu 'tools'.",
                location="manifest.json",
            )
        )
    else:
        seen_names: set[str] = set()
        for tool in manifest.tools:
            if tool.name in seen_names:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="DUPLICATE_TOOL_NAME",
                        message=f"Zduplikowana nazwa narzędzia '{tool.name}' w manifeście.",
                        location="manifest.json",
                    )
                )
            seen_names.add(tool.name)

    entry_path = _resolve_safe_entrypoint(plugin_dir, manifest.entrypoint)
    if entry_path is None or not entry_path.is_file():
        issues.append(
            ValidationIssue(
                severity="error",
                code="INVALID_ENTRYPOINT",
                message=(
                    f"Nieprawidłowa ścieżka entrypoint '{manifest.entrypoint}' "
                    "(wymagany istniejący plik .py w katalogu pluginu bez path traversal)."
                ),
                location="manifest.json",
            )
        )
        return manifest, StaticValidationReport(
            passed=False, checked_at=checked_at, sha256=sha256, issues=issues
        )

    root = plugin_dir.resolve()
    for py_file in sorted(root.rglob("*.py")):
        if "__pycache__" in py_file.parts or not py_file.is_file():
            continue
        rel = py_file.relative_to(root).as_posix()
        issues.extend(
            _inspect_python_ast(
                py_file,
                rel,
                allow_network=manifest.permissions.network,
                require_run_tool=(py_file.resolve() == entry_path.resolve()),
            )
        )

    passed = not any(i.severity == "error" for i in issues)
    return manifest, StaticValidationReport(
        passed=passed,
        checked_at=checked_at,
        sha256=sha256,
        issues=issues,
    )
