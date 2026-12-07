"""Static AST security validator for Ephemeral Python Sandbox scripts.

Reuses and extends the static rule sets from ``aether.plugins.validator`` with
stricter reflection/dunder/environment/path-escape guards and monotonic R2->R3
file-modification escalation.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from aether.plugins.validator import (
    FORBIDDEN_AETHER_PREFIXES,
    FORBIDDEN_ATTR_CALLS,
    FORBIDDEN_BUILTINS,
    FORBIDDEN_IMPORTS,
    NETWORK_IMPORTS,
)
from aether.sandbox.models import SandboxAstIssue, SandboxValidationResult
from aether.tools.models import RiskLevel
from aether.tools.path_security import is_secret_file

SANDBOX_EXTRA_FORBIDDEN_IMPORTS = frozenset(
    {
        "sys",
        "builtins",
        "signal",
        "inspect",
        "gc",
        "resource",
        "posix",
        "nt",
        "_posixsubprocess",
        "_winapi",
        "_io",
        "_os",
        "msvcrt",
        "cffi",
        "types",
        "pkgutil",
        "zipimport",
        "site",
        "atexit",
        "venv",
        "ensurepip",
        "pip",
        "getpass",
        "pwd",
        "grp",
        "spwd",
        "termios",
        "tty",
        "mmap",
        "socketserver",
        "asyncio",
        "concurrent",
        "threading",
        "_thread",
        "sysconfig",
    }
)

SANDBOX_FORBIDDEN_IMPORTS = FORBIDDEN_IMPORTS | SANDBOX_EXTRA_FORBIDDEN_IMPORTS

SANDBOX_NETWORK_IMPORTS = NETWORK_IMPORTS | frozenset(
    {
        "urllib3",
        "websockets",
        "paramiko",
        "fabric",
        "scapy",
        "imaplib",
        "poplib",
        "nntplib",
        "dns",
        "grpc",
        "zmq",
        "pika",
        "pycurl",
        "tornado",
        "twisted",
    }
)

SANDBOX_FORBIDDEN_BUILTINS = FORBIDDEN_BUILTINS | frozenset(
    {
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "input",
    }
)

SANDBOX_FORBIDDEN_NAMES = SANDBOX_FORBIDDEN_BUILTINS | frozenset(
    {
        "__builtins__",
        "__loader__",
        "__spec__",
    }
)

SANDBOX_FORBIDDEN_DUNDER_ATTRS = frozenset(
    {
        "__subclasses__",
        "__bases__",
        "__base__",
        "__mro__",
        "__class__",
        "__globals__",
        "__code__",
        "__builtins__",
        "__loader__",
        "__spec__",
        "__dict__",
        "__closure__",
        "__func__",
        "__self__",
        "__module__",
        "__import__",
        "__reduce__",
        "__reduce_ex__",
        "__getattribute__",
        "__setattr__",
        "__delattr__",
        "__init_subclass__",
        "__wrapped__",
        "gi_frame",
        "gi_code",
        "cr_frame",
        "cr_code",
        "ag_frame",
        "ag_code",
        "f_globals",
        "f_locals",
        "f_builtins",
        "f_back",
        "f_code",
        "tb_frame",
    }
)

SANDBOX_FORBIDDEN_MODULE_ATTRS: dict[str, frozenset[str]] = {
    "os": FORBIDDEN_ATTR_CALLS["os"]
    | frozenset(
        {
            "environ",
            "environb",
            "getenv",
            "getenvb",
            "putenv",
            "unsetenv",
            "startfile",
            "chmod",
            "chown",
            "lchown",
            "chroot",
            "symlink",
            "link",
            "mkfifo",
            "mknod",
            "setuid",
            "setgid",
            "seteuid",
            "setegid",
            "setreuid",
            "setregid",
            "setpgid",
            "setsid",
            "killpg",
            "removedirs",
            "fdopen",
            "dup",
            "dup2",
            "pipe",
            "open",
            "execvpe",
            "execlpe",
            "forkpty",
            "openpty",
            "posix_spawn",
            "posix_spawnp",
            "register_at_fork",
        }
    ),
    "shutil": FORBIDDEN_ATTR_CALLS["shutil"]
    | frozenset(
        {
            "chown",
            "which",
            "unpack_archive",
            "make_archive",
        }
    ),
    "subprocess": FORBIDDEN_ATTR_CALLS["subprocess"],
}

_PATH_CALL_BUILTINS = frozenset(
    {
        "open",
        "Path",
        "PurePath",
        "PosixPath",
        "WindowsPath",
    }
)

_PATH_CALL_MODULE_FUNCS: dict[str, frozenset[str]] = {
    "io": frozenset({"open"}),
    "pathlib": frozenset({"Path", "PurePath", "PosixPath", "WindowsPath"}),
    "os": frozenset(
        {
            "listdir",
            "scandir",
            "walk",
            "mkdir",
            "makedirs",
            "rename",
            "replace",
            "renames",
            "chdir",
            "stat",
            "lstat",
            "access",
        }
    ),
    "shutil": frozenset({"copy", "copy2", "copyfile", "copytree", "move"}),
    "glob": frozenset({"glob", "iglob"}),
    "gzip": frozenset({"open"}),
    "bz2": frozenset({"open"}),
    "lzma": frozenset({"open"}),
    "zipfile": frozenset({"ZipFile"}),
    "tarfile": frozenset({"open"}),
}

_WRITE_METHOD_NAMES = frozenset(
    {
        "write_text",
        "write_bytes",
        "mkdir",
        "touch",
        "rename",
        "replace",
        "unlink",
        "rmdir",
        "chmod",
        "lchmod",
        "symlink_to",
        "hardlink_to",
    }
)

_OS_WRITE_FUNCS = frozenset({"mkdir", "makedirs", "rename", "replace", "renames", "truncate"})
_SHUTIL_WRITE_FUNCS = frozenset({"copy", "copy2", "copyfile", "copytree", "move"})
_ARCHIVE_MODE_MODULES = frozenset({"gzip", "bz2", "lzma", "zipfile", "tarfile"})

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WRITE_MODE_CHARS = frozenset({"w", "a", "x", "+"})


def _check_module_import(
    full_module: str,
    root_module: str,
    line: int | None,
    issues: list[SandboxAstIssue],
) -> None:
    if any(
        full_module == prefix or full_module.startswith(f"{prefix}.")
        for prefix in FORBIDDEN_AETHER_PREFIXES
    ):
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="FORBIDDEN_INTERNAL_IMPORT",
                message=f"Skrypt sandbox nie może importować wewnętrznych modułów AETHER ('{full_module}').",
                line=line,
            )
        )
        return

    if root_module in SANDBOX_FORBIDDEN_IMPORTS:
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="FORBIDDEN_IMPORT",
                message=f"Niedozwolony moduł systemowy lub refleksyjny '{full_module}'.",
                line=line,
            )
        )
        return

    if root_module in SANDBOX_NETWORK_IMPORTS:
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="FORBIDDEN_NETWORK_IMPORT",
                message=f"Moduł sieciowy '{full_module}' jest bezwzględnie zablokowany w sandboxie.",
                line=line,
            )
        )


def _extract_string_candidates(
    node: ast.AST,
    var_strings: dict[str, str],
) -> list[str]:
    """Extract constant string values (including simple variable references & f-string parts)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Name) and node.id in var_strings:
        return [var_strings[node.id]]
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for val in node.values:
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                parts.append(val.value)
            elif isinstance(val, ast.FormattedValue):
                parts.extend(_extract_string_candidates(val.value, var_strings))
        joined = "".join(parts)
        return [joined] if joined else parts
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _extract_string_candidates(node.left, var_strings)
        right = _extract_string_candidates(node.right, var_strings)
        if left and right:
            return [left[0] + right[0]]
        return left + right
    return []


def _check_static_path_literal(
    raw_value: str,
    line: int | None,
    issues: list[SandboxAstIssue],
) -> None:
    if "\x00" in raw_value:
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="STATIC_PATH_ESCAPE",
                message="Wykryto niedozwolony znak NUL w ścieżce pliku.",
                line=line,
            )
        )
        return

    cleaned = raw_value.strip()
    if not cleaned:
        return

    normalized = cleaned.replace("\\", "/")
    segments = [seg for seg in normalized.split("/") if seg]
    if (
        cleaned.startswith(("/", "\\"))
        or _WINDOWS_DRIVE_RE.match(cleaned)
        or cleaned.startswith("~")
        or ".." in segments
    ):
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="STATIC_PATH_ESCAPE",
                message=f"Wykryto niedozwoloną ścieżkę poza katalog roboczy ('{cleaned[:80]}').",
                line=line,
            )
        )
        return

    try:
        if is_secret_file(Path(cleaned)):
            issues.append(
                SandboxAstIssue(
                    severity="error",
                    code="STATIC_SECRET_FILE_ACCESS",
                    message=f"Dostęp do pliku sekretów/kluczy ('{cleaned[:80]}') jest zablokowany w sandboxie.",
                    line=line,
                )
            )
    except OSError:
        pass


def _mode_implies_write(
    mode_node: ast.AST | None,
    var_strings: dict[str, str],
) -> bool:
    """Return True if an open() mode argument writes/creates/mutates or is non-constant."""
    if mode_node is None:
        return False
    candidates = _extract_string_candidates(mode_node, var_strings)
    if not candidates:
        # Dynamic / unknown mode expression cannot be proven read-only -> escalate monotonically.
        return True
    mode_str = candidates[0].lower()
    return any(ch in _WRITE_MODE_CHARS for ch in mode_str)


def _get_open_mode_node(call: ast.Call) -> ast.AST | None:
    if len(call.args) >= 2:
        return call.args[1]
    for kw in call.keywords:
        if kw.arg == "mode":
            return kw.value
    return None


def validate_ephemeral_script(
    code: str,
    *,
    modifies_files: bool = False,
) -> SandboxValidationResult:
    """Statically validate an ephemeral Python script and compute monotonic risk (R2 vs R3)."""
    issues: list[SandboxAstIssue] = []

    if not code or not code.strip():
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="EMPTY_CODE",
                message="Kod skryptu Python jest pusty.",
                line=1,
            )
        )
        return SandboxValidationResult(
            valid=False,
            issues=issues,
            detected_file_modification=False,
            effective_risk_level=RiskLevel.R3 if modifies_files else RiskLevel.R2,
        )

    try:
        tree = ast.parse(code, filename="<ephemeral_script>")
    except SyntaxError as exc:
        issues.append(
            SandboxAstIssue(
                severity="error",
                code="SYNTAX_ERROR",
                message=f"Błąd składni Python: {exc.msg}",
                line=exc.lineno,
            )
        )
        return SandboxValidationResult(
            valid=False,
            issues=issues,
            detected_file_modification=False,
            effective_risk_level=RiskLevel.R3 if modifies_files else RiskLevel.R2,
        )

    # Pass 1: collect module/symbol aliases and simple constant string variable assignments.
    module_aliases: dict[str, str] = {}
    symbol_aliases: dict[str, tuple[str, str]] = {}
    var_strings: dict[str, str] = {}

    for node in ast.walk(tree):
        line = getattr(node, "lineno", None)

        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                root_mod = mod.split(".")[0]
                local_name = alias.asname or root_mod
                module_aliases[local_name] = root_mod
                _check_module_import(mod, root_mod, line, issues)

        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                issues.append(
                    SandboxAstIssue(
                        severity="error",
                        code="FORBIDDEN_IMPORT",
                        message="Importy względne nie są dozwolone w jednorazowych skryptach sandbox.",
                        line=line,
                    )
                )
                continue
            mod = node.module or ""
            root_mod = mod.split(".")[0] if mod else ""
            if mod:
                _check_module_import(mod, root_mod, line, issues)
            for alias in node.names:
                if alias.name == "*":
                    issues.append(
                        SandboxAstIssue(
                            severity="error",
                            code="FORBIDDEN_WILDCARD_IMPORT",
                            message=f"Import wieloznaczny 'from {mod} import *' jest zablokowany w sandboxie.",
                            line=line,
                        )
                    )
                    continue
                local_name = alias.asname or alias.name
                symbol_aliases[local_name] = (root_mod, alias.name)
                banned_attrs = SANDBOX_FORBIDDEN_MODULE_ATTRS.get(root_mod)
                if banned_attrs and alias.name in banned_attrs:
                    issues.append(
                        SandboxAstIssue(
                            severity="error",
                            code="FORBIDDEN_IMPORT_SYMBOL",
                            message=f"Niedozwolony symbol '{root_mod}.{alias.name}'.",
                            line=line,
                        )
                    )

        elif isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        var_strings[target.id] = node.value.value

    # Pass 2: inspect names, dunder attributes, module attribute accesses, calls, paths, and writes.
    detected_file_modification = False

    for node in ast.walk(tree):
        line = getattr(node, "lineno", None)

        # Block forbidden builtins & reflection names (both calls and reference aliasing like `f = eval`).
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in SANDBOX_FORBIDDEN_NAMES:
                issues.append(
                    SandboxAstIssue(
                        severity="error",
                        code="FORBIDDEN_BUILTIN",
                        message=f"Niedozwolony symbol wbudowany lub refleksyjny '{node.id}'.",
                        line=line,
                    )
                )

        # Block dangerous dunder attribute accesses & forbidden module attributes (including aliases).
        elif isinstance(node, ast.Attribute):
            if node.attr in SANDBOX_FORBIDDEN_DUNDER_ATTRS:
                issues.append(
                    SandboxAstIssue(
                        severity="error",
                        code="FORBIDDEN_DUNDER_ACCESS",
                        message=f"Niedozwolony dostęp do atrybutu wewnętrznego '{node.attr}'.",
                        line=line,
                    )
                )
            elif isinstance(node.value, ast.Name):
                target_mod = module_aliases.get(node.value.id, node.value.id)
                banned_attrs = SANDBOX_FORBIDDEN_MODULE_ATTRS.get(target_mod)
                if banned_attrs and node.attr in banned_attrs:
                    code_kind = (
                        "FORBIDDEN_ENV_ACCESS"
                        if target_mod == "os"
                        and node.attr in {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}
                        else "FORBIDDEN_CALL"
                    )
                    issues.append(
                        SandboxAstIssue(
                            severity="error",
                            code=code_kind,
                            message=f"Niedozwolone odwołanie do '{target_mod}.{node.attr}'.",
                            line=line,
                        )
                    )

        # Static path escape check on `Path(...) / "../outside"`.
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            for candidate in _extract_string_candidates(node.right, var_strings):
                _check_static_path_literal(candidate, line, issues)

        # Inspect function / method calls for path escapes and file-modification intent.
        elif isinstance(node, ast.Call):
            func = node.func
            is_path_op = False

            if isinstance(func, ast.Name):
                fn_name = func.id
                if fn_name in _PATH_CALL_BUILTINS:
                    is_path_op = True
                if fn_name == "open":
                    if _mode_implies_write(_get_open_mode_node(node), var_strings):
                        detected_file_modification = True

                # Direct symbol import (e.g., `from os import mkdir as mk; mk("x")`).
                if fn_name in symbol_aliases:
                    src_mod, orig_sym = symbol_aliases[fn_name]
                    if orig_sym in _PATH_CALL_MODULE_FUNCS.get(src_mod, ()):
                        is_path_op = True
                    if src_mod == "os" and orig_sym in _OS_WRITE_FUNCS:
                        detected_file_modification = True
                    elif src_mod == "shutil" and orig_sym in _SHUTIL_WRITE_FUNCS:
                        detected_file_modification = True
                    elif src_mod == "io" and orig_sym == "open":
                        if _mode_implies_write(_get_open_mode_node(node), var_strings):
                            detected_file_modification = True
                    elif src_mod in _ARCHIVE_MODE_MODULES and orig_sym in {"open", "ZipFile"}:
                        if _mode_implies_write(_get_open_mode_node(node), var_strings):
                            detected_file_modification = True

            elif isinstance(func, ast.Attribute):
                attr = func.attr

                # Detect Path / file mutation methods.
                if attr in _WRITE_METHOD_NAMES:
                    detected_file_modification = True

                # Detect `path_obj.open(...)` or `io.open(...)` or `gzip.open(...)`.
                if attr == "open":
                    if _mode_implies_write(_get_open_mode_node(node), var_strings):
                        detected_file_modification = True

                # Detect module.func(...) including aliased imports (e.g. `import os as _o`).
                if isinstance(func.value, ast.Name):
                    target_mod = module_aliases.get(func.value.id, func.value.id)
                    if attr in _PATH_CALL_MODULE_FUNCS.get(target_mod, ()):
                        is_path_op = True
                    if target_mod == "os" and attr in _OS_WRITE_FUNCS:
                        detected_file_modification = True
                    elif target_mod == "shutil" and attr in _SHUTIL_WRITE_FUNCS:
                        detected_file_modification = True
                    elif target_mod in _ARCHIVE_MODE_MODULES and attr in {"open", "ZipFile"}:
                        if _mode_implies_write(_get_open_mode_node(node), var_strings):
                            detected_file_modification = True
                elif (
                    isinstance(func.value, ast.Attribute)
                    and isinstance(func.value.value, ast.Name)
                    and module_aliases.get(func.value.value.id, func.value.value.id) == "os"
                    and func.value.attr == "path"
                    and attr in {"join", "abspath", "realpath", "expanduser"}
                ):
                    is_path_op = True

                # Check target path arguments on Path.rename / Path.replace.
                if attr in {"rename", "replace", "joinpath"}:
                    is_path_op = True

            if is_path_op:
                for arg in node.args:
                    for candidate in _extract_string_candidates(arg, var_strings):
                        _check_static_path_literal(candidate, line, issues)
                for kw in node.keywords:
                    if kw.arg in {"file", "path", "src", "dst", "target", "top"}:
                        for candidate in _extract_string_candidates(kw.value, var_strings):
                            _check_static_path_literal(candidate, line, issues)

    # Deduplicate identical issues preserving order.
    deduped: list[SandboxAstIssue] = []
    seen: set[tuple[str, int | None, str]] = set()
    for issue in issues:
        key = (issue.code, issue.line, issue.message)
        if key not in seen:
            seen.add(key)
            deduped.append(issue)

    valid = not any(issue.severity == "error" for issue in deduped)
    effective_risk = (
        RiskLevel.R3 if (modifies_files or detected_file_modification) else RiskLevel.R2
    )
    return SandboxValidationResult(
        valid=valid,
        issues=deduped,
        detected_file_modification=detected_file_modification,
        effective_risk_level=effective_risk,
    )
