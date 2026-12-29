"""Read-only summary of chosen Git repositories."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from aether.tools.models import ToolExecutionError

TIMEOUT_SECONDS = 6.0
# Repository settings could otherwise start other programs (fsmonitor, hooks, gpg).
_SAFE_OPTIONS = (
    "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
    "-c", "log.showSignature=false", "-c", "color.ui=false",
)  # fmt: skip
_STATUS = ("status", "--porcelain=v2", "--branch", "--untracked-files=normal", "--ignore-submodules=all")
_LOG = ("log", "-3", "--no-show-signature", "--pretty=format:%h%x1f%s%x1f%an%x1f%cI")
_ENV_KEYS = ("PATH", "SYSTEMROOT", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME", "TEMP", "TMP")

RunGit = Callable[[list[str]], str]


def repository_problem(raw: str) -> str | None:
    path = Path(raw)
    if raw.startswith(("\\\\", "//")) or not path.is_absolute():
        return "podaj pełną ścieżkę na tym komputerze"
    if not path.is_dir() or not (path / ".git").exists():
        return "to nie jest repozytorium Git"
    return None


def run_git(argv: list[str]) -> str:
    env = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ} | {"GIT_TERMINAL_PROMPT": "0"}
    completed = subprocess.run(
        argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS, env=env,
        stdin=subprocess.DEVNULL, shell=False, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )  # fmt: skip
    if completed.returncode != 0:
        raise ToolExecutionError((completed.stderr.strip().splitlines() or ["Git zwrócił błąd."])[0][:200])
    return completed.stdout


def parse_status(output: str) -> dict[str, Any]:
    branch, ahead, behind, changes, untracked = "?", 0, 0, 0, 0
    upstream = False
    for line in output.splitlines():
        if line.startswith("# branch.head "):
            branch = line.removeprefix("# branch.head ")
        elif line.startswith("# branch.ab "):
            plus, minus = line.removeprefix("# branch.ab ").split()
            ahead, behind, upstream = int(plus), -int(minus), True
        elif line.startswith("? "):
            untracked += 1
        elif line[:2] in {"1 ", "2 ", "u "}:
            changes += 1
    return {
        "branch": branch, "changes": changes + untracked, "untracked": untracked, "ahead": ahead, "behind": behind,
        "has_upstream": upstream,
    }  # fmt: skip


def inspect(path: str, git: str, run: RunGit) -> dict[str, Any]:
    base = {"name": Path(path).name, "path": path}
    try:
        status = parse_status(run([git, "-C", path, *_SAFE_OPTIONS, *_STATUS]))
    except (ToolExecutionError, OSError, subprocess.TimeoutExpired) as exc:
        return base | {"error": str(exc) if isinstance(exc, ToolExecutionError) else "Git nie odpowiedział."}
    try:
        log = run([git, "-C", path, *_SAFE_OPTIONS, *_LOG])
    except (ToolExecutionError, OSError, subprocess.TimeoutExpired):
        log = ""  # a new repository has no commits yet
    commits = [dict(zip(("hash", "subject", "author", "date"), line.split("\x1f"), strict=False)) for line in log.splitlines()]
    return base | status | {"commits": commits}


def describe(repo: dict[str, Any]) -> str:
    if "error" in repo:
        return f"{repo['name']}: {repo['error']}"
    parts = [f"gałąź {repo['branch']}", f"zmian: {repo['changes']}" if repo["changes"] else "bez zmian"]
    if repo["ahead"]:
        parts.append(f"do wypchnięcia: {repo['ahead']}")
    if repo["behind"]:
        parts.append(f"do pobrania: {repo['behind']}")
    return f"{repo['name']}: {', '.join(parts)}"


def pulse(repositories: list[str], *, run: RunGit = run_git, git: str | None = None) -> dict[str, Any]:
    if not repositories:
        raise ToolExecutionError("Dodaj repozytoria w ustawieniach wtyczki Git Pulse.")
    git = git or shutil.which("git")
    if git is None:
        raise ToolExecutionError("Nie znaleziono programu Git.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        repos = list(pool.map(lambda path: inspect(path, git, run), repositories))
    return {"repositories": repos, "summary": "; ".join(describe(repo) for repo in repos) + "."}
