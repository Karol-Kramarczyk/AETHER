"""dev.git_ops and dev.run_checks: a summary of an allowed repository and its own tests, run in the background.

There is no way to pass a command here. A check is one of four fixed argument lists, built only from files found in the
repository, and always runs without a shell and without AETHER's session token in its environment.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.config.logging_setup import redact_text
from aether.core.tasks.computer_commands import fold
from aether.plugins.host.git_pulse import _SAFE_OPTIONS, RunGit, run_git
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)

logger = logging.getLogger("aether.dev")

CheckName = Literal["pytest", "vitest", "typecheck", "cargo_check"]
LABELS: dict[str, str] = {"pytest": "pytest", "vitest": "vitest", "typecheck": "typecheck", "cargo_check": "cargo check"}
GROUPS: dict[str, tuple[str, ...]] = {
    "tests": ("pytest", "vitest"), "all": ("pytest", "vitest", "typecheck", "cargo_check"), **{name: (name,) for name in LABELS},
}
CHECK_SECONDS = 15 * 60
MAX_LINES = 40
_GIT = {
    "status": ("status", "--short", "--branch", "--ignore-submodules=all"),
    "stat": ("diff", "--stat", "--stat-width=80", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all"),
    "log": ("log", "-5", "--no-show-signature", "--pretty=format:%h %s"),
}
_SKIPPED = frozenset({"node_modules", ".venv", "venv", "target", "dist", "build", ".git"})
_ENVIRONMENT = (
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME",
    "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "TEMP", "TMP", "CARGO_HOME",
    "RUSTUP_HOME", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
)  # fmt: skip
_COUNT = re.compile(r"(\d+)\s+(passed|failed|errors?|skipped)")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    argv: tuple[str, ...]
    folder: Path


def _folders(repo: Path, marker: str, depth: int = 3) -> list[Path]:
    """Folders with the given file, the nearest first; dependencies and build output are not searched."""
    found, level = [], [repo]
    for _ in range(depth + 1):
        found += [folder for folder in level if (folder / marker).is_file()]
        following = []
        for folder in level:
            try:
                following += [
                    item for item in sorted(folder.iterdir())
                    if item.name not in _SKIPPED and not item.name.startswith(".") and item.is_dir() and not item.is_symlink()
                ]  # fmt: skip
            except OSError:
                continue
        level = following[:200]
    return found


def detect_checks(repo: Path, which: Callable[[str], str | None] = shutil.which) -> dict[str, Check]:
    """Only what the repository really has, with programs it brought itself (or node and cargo from PATH)."""
    found: dict[str, Check] = {}
    for base in (repo / "backend", repo):
        python = base / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.is_file() and (base / "tests").is_dir():
            argv = (str(python), "-m", "pytest", str(base / "tests"), "-q")
            found["pytest"] = Check("pytest", argv, repo)
            break
    node = which("node")
    for folder in _folders(repo, "package.json") if node else []:
        vitest = folder / "node_modules" / "vitest" / "vitest.mjs"
        compiler = folder / "node_modules" / "typescript" / "bin" / "tsc"
        if vitest.is_file():
            found.setdefault("vitest", Check("vitest", (str(node), str(vitest), "run"), folder))
        if compiler.is_file() and (folder / "tsconfig.json").is_file():
            found.setdefault("typecheck", Check("typecheck", (str(node), str(compiler), "--noEmit"), folder))
    if cargo := which("cargo"):
        for folder in _folders(repo, "Cargo.toml")[:1]:
            argv = (cargo, "check", "--manifest-path", str(folder / "Cargo.toml"))
            found["cargo_check"] = Check("cargo_check", argv, folder)
    return found


def check_environment() -> dict[str, str]:
    """Enough for the tools to work; keys and AETHER's token are not passed on."""
    kept = {key: os.environ[key] for key in _ENVIRONMENT if key in os.environ}
    return kept | {"PYTHONUTF8": "1", "NO_COLOR": "1", "CI": "1"}


def describe_result(name: str, code: int | None, output: str) -> tuple[bool, str, str]:
    """Whether it passed and one sentence about it in Polish and English."""
    label = LABELS[name]
    if code is None:
        return False, f"{label}: przekroczono limit czasu.", f"{label}: time limit exceeded."
    lines = [line for line in _ANSI.sub("", output).splitlines() if line.strip()]
    counts: dict[str, int] = {}
    if name in {"pytest", "vitest"}:
        last = next((line for line in reversed(lines) if _COUNT.search(line) and "Test Files" not in line), "")
        counts = {word.rstrip("s"): int(number) for number, word in _COUNT.findall(last)}
    elif code:
        pattern = r"error TS\d+" if name == "typecheck" else r"^error(?:\[|:)"
        counts = {"error": sum(1 for line in lines if re.search(pattern, line))}
    passed, wrong = counts.get("passed", 0), counts.get("failed", 0) + counts.get("error", 0)
    if name in {"pytest", "vitest"} and (passed or wrong):
        return (
            code == 0, f"{label}: zaliczone {passed}, niezaliczone {wrong}.", f"{label}: {passed} passed, {wrong} failed.",
        )  # fmt: skip
    if code == 0:
        return True, f"{label}: bez błędów.", f"{label}: no errors."
    if wrong:
        return False, f"{label}: błędy {wrong}.", f"{label}: {wrong} errors."
    return False, f"{label}: zakończone błędem, kod {code}.", f"{label}: failed with code {code}."


class DevOperator:
    def __init__(
        self,
        repositories: Callable[[], list[Path]],
        *,
        own: Path,
        report: Callable[[str, str, str], object] = lambda _kind, _pl, _en: None,
        run_git: RunGit = run_git,
        start: Callable[..., Any] = subprocess.Popen,
        which: Callable[[str], str | None] = shutil.which,
    ) -> None:
        self._repositories = repositories
        self.own = own
        self._report = report
        self._run_git = run_git
        self._start = start
        self._which = which
        self._lock = threading.Lock()
        self._process: Any = None
        self._cancelled = threading.Event()
        self._job: dict[str, Any] | None = None
        self._thread: threading.Thread | None = None

    def repository(self, wanted: str | None) -> Path:
        """One of the allowed repositories, by name or path; never any other folder."""
        known = [path for path in dict.fromkeys(self._repositories()) if (path / ".git").exists()]
        if not known:
            raise ToolExecutionError("Nie ma dozwolonego repozytorium. Dodaj je w ustawieniach wtyczki Git Pulse.")
        if not wanted:
            return known[0]
        asked = wanted.strip().strip('"').rstrip("\\/")
        for path in known:
            if fold(path.name) == fold(asked) or os.path.normcase(str(path)) == os.path.normcase(asked):
                return path
        names = ", ".join(path.name for path in known)
        raise ToolExecutionError(f"Repozytorium „{asked[:80]}” nie jest dozwolone. Dostępne: {names}.")

    # -- git ---------------------------------------------------------------------------------

    def git_summary(self, wanted: str | None) -> dict[str, Any]:
        repo = self.repository(wanted)
        git = self._which("git")
        if git is None:
            raise ToolExecutionError("Nie znaleziono programu Git.")

        def read(name: str) -> str:
            try:
                return redact_text(self._run_git([git, "-C", str(repo), *_SAFE_OPTIONS, *_GIT[name]])).rstrip()
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ToolExecutionError("Git nie odpowiedział.") from exc

        head, *changes = read("status").splitlines() or ["## ?"]
        branch = head.removeprefix("## ").removeprefix("No commits yet on ").split("...")[0]
        stat = read("stat")
        try:
            log = read("log")
        except ToolExecutionError:
            log = ""  # a new repository has no commits yet
        shown = changes[:MAX_LINES] + ([f"… +{len(changes) - MAX_LINES}"] if len(changes) > MAX_LINES else [])
        content = "\n\n".join(part for part in ("\n".join([head, *shown]), stat, log) if part)
        return {
            "done": True, "summary": f"Repozytorium {repo.name}. Gałąź: {branch}. Zmienione pliki: {len(changes)}.",
            "content": content, "branch": branch, "changes": len(changes), "commits": log.splitlines(),
        }  # fmt: skip

    # -- checks ------------------------------------------------------------------------------

    def checks(self, wanted: str | None, profile: str) -> tuple[Path, list[Check]]:
        repo = self.repository(wanted)
        found = detect_checks(repo, self._which)
        chosen = [found[name] for name in GROUPS[profile] if name in found]
        if not chosen:
            raise ToolExecutionError(f"W repozytorium {repo.name} nie ma takiego zestawu testów.")
        return repo, chosen

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def run(self, wanted: str | None, profile: str) -> dict[str, Any]:
        repo, chosen = self.checks(wanted, profile)
        with self._lock:
            if self.running():
                raise ToolExecutionError("Testy już działają w tle.")
            self._cancelled.clear()
            self._job = {"repository": repo.name, "running": True, "results": [], "started": time.time()}
            self._thread = threading.Thread(target=self._work, args=(repo, chosen), name="aether-dev-checks", daemon=True)
            self._thread.start()
        names = ", ".join(LABELS[check.name] for check in chosen)
        return {"done": True, "summary": f"Testy uruchomione w tle: {names}. Zamelduję wynik.", "repository": repo.name}

    def _work(self, repo: Path, chosen: list[Check]) -> None:
        polish, english = [], []
        for check in chosen:
            if self._cancelled.is_set():
                break
            code, output = self._execute(check)
            if self._cancelled.is_set():
                break
            passed, said, said_en = describe_result(check.name, code, output)
            tail = "\n".join(redact_text(_ANSI.sub("", output)).splitlines()[-MAX_LINES:])
            polish.append(said)
            english.append(said_en)
            if self._job is not None:
                self._job["results"].append({"check": check.name, "passed": passed, "summary": said, "output": tail})
        if self._job is not None:
            self._job |= {"running": False, "cancelled": self._cancelled.is_set()}
        if polish and not self._cancelled.is_set():
            self._report(
                "checks", f"Testy zakończone: {repo.name}. {' '.join(polish)}",
                f"Checks finished: {repo.name}. {' '.join(english)}",
            )  # fmt: skip

    def _execute(self, check: Check) -> tuple[int | None, str]:
        low = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        try:
            process = self._start(
                list(check.argv), cwd=str(check.folder), env=check_environment(), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                shell=False, creationflags=low,
            )  # fmt: skip
        except OSError as exc:
            return 1, type(exc).__name__
        with self._lock:
            self._process = process
        try:
            output, _ = process.communicate(timeout=CHECK_SECONDS)
            return process.returncode, output or ""
        except subprocess.TimeoutExpired:
            _end_tree(process)
            return None, ""
        finally:
            with self._lock:
                self._process = None

    def status(self) -> dict[str, Any]:
        job = self._job
        if job is None:
            return {"done": True, "summary": "W tej sesji nie uruchomiono testów."}
        lines = [item["summary"] for item in job["results"]]
        state = "Testy działają w tle" if job["running"] else "Testy przerwane" if job.get("cancelled") else "Testy zakończone"
        failed = [item["output"] for item in job["results"] if not item["passed"] and item["output"]]
        content = "\n".join(lines) + "".join(f"\n\n{output}" for output in failed)
        return {
            "done": True, "summary": f"{state}: {job['repository']}.", **({"content": content} if content else {}),
            "running": job["running"],
        }  # fmt: skip

    def stop(self) -> bool:
        """Also used by the Kill-Switch and when the backend ends."""
        self._cancelled.set()
        with self._lock:
            process = self._process
        if process is not None:
            _end_tree(process)
        return process is not None


def _end_tree(process: Any) -> None:
    """Test runners start workers of their own; only this process and its children are ended."""
    import psutil

    try:
        family = psutil.Process(process.pid).children(recursive=True)
    except psutil.Error:
        family = []
    for item in [*family, process]:
        try:
            item.kill()
        except (psutil.Error, OSError):
            continue


# -- the tools -----------------------------------------------------------------------------------------


class GitArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["git_summary"] = Field(default="git_summary", description="Podsumowanie repozytorium.")
    repository: str | None = Field(default=None, max_length=260, description="Nazwa dozwolonego repozytorium; puste = pierwsze.")


class ChecksArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["run_project_checks", "status", "stop"] = Field(..., description="Uruchom, pokaż wynik albo przerwij.")
    profile: Literal["pytest", "vitest", "typecheck", "cargo_check", "tests", "all"] = Field(
        default="tests", description="Jeden z gotowych zestawów testów."
    )
    repository: str | None = Field(default=None, max_length=260, description="Nazwa dozwolonego repozytorium; puste = pierwsze.")


def _git_scope(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
    try:
        repo = ctx.dev.repository(args.repository)
    except ToolExecutionError as exc:
        return ScopeAssessment(False, "git", (), "Zablokowano.", denial_reason=str(exc))
    return ScopeAssessment(True, str(repo), (str(repo),), "Odczyt gałęzi, zmian i ostatnich commitów.")


def _checks_scope(args: Any, ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action != "run_project_checks":
        text = "Odczyt wyniku testów." if args.action == "status" else "Przerwanie testów uruchomionych przez AETHER-a."
        risk = RiskLevel.R0 if args.action == "status" else RiskLevel.R1
        return ScopeAssessment(True, "checks", ("testy",), text, effective_risk_level=risk)
    try:
        repo, chosen = ctx.dev.checks(args.repository, args.profile)
    except ToolExecutionError as exc:
        return ScopeAssessment(False, "checks", (), "Zablokowano.", denial_reason=str(exc))
    # Tests run code of the repository. Only the type check of AETHER's own project does not.
    harmless = repo == ctx.dev.own and {check.name for check in chosen} == {"typecheck"}
    return ScopeAssessment(
        True, str(repo), tuple(f"{LABELS[check.name]} · {check.folder}" for check in chosen),
        "Uruchomienie testów repozytorium w tle. Testy wykonują kod z tego folderu.",
        effective_risk_level=RiskLevel.R1 if harmless else RiskLevel.R2,
    )  # fmt: skip


def _checks_run(args: Any, ctx: ToolExecutionContext) -> dict[str, Any]:
    if args.action == "run_project_checks":
        return ctx.dev.run(args.repository, args.profile)
    if args.action == "stop":
        stopped = ctx.dev.stop()
        return {"done": True, "summary": "Testy przerwane." if stopped else "Żadne testy nie działają."}
    return ctx.dev.status()


def build_dev_tools() -> tuple[ToolSpec, ...]:
    shared: dict[str, Any] = {
        "required_capabilities": frozenset({"dev"}), "reversible": True, "sends_data_externally": False,
        "timeout_seconds": 30.0, "availability_check": lambda ctx: (ctx.dev is not None, None),
        "verifier": lambda _args, output, _ctx: VerificationOutcome(output.get("done") is True, "Zakończono."),
        "risk_level": RiskLevel.R0,
    }  # fmt: skip
    return (
        ToolSpec(
            name="dev.git_ops",
            title="Podsumowanie repozytorium Git",
            description="Gałąź, git status, git diff --stat i 5 ostatnich commitów dozwolonego repozytorium (R0).",
            short_description="Stan repozytorium: gałąź, zmiany, ostatnie commity",
            examples=("podsumowanie git", "podsumuj repozytorium AETHER", "git summary"),
            tags=("git", "repozytorium", "gałąź", "commity", "git summary"),
            args_model=GitArgs, scope_validator=_git_scope,
            handler=lambda args, ctx: ctx.dev.git_summary(args.repository), **shared,
        ),
        ToolSpec(
            name="dev.run_checks",
            title="Testy projektu",
            description=(
                "Uruchamia w tle wykryte testy dozwolonego repozytorium: pytest, vitest, typecheck lub cargo check (R1–R2) "
                "i melduje wynik. Nie przyjmuje żadnych poleceń."
            ),
            short_description="Testy projektu w tle: pytest, vitest, typecheck, cargo check",
            examples=("uruchom testy", "uruchom typecheck", "wynik testów", "run the tests"),
            tags=("testy", "pytest", "vitest", "typecheck", "cargo", "tests"),
            args_model=ChecksArgs, scope_validator=_checks_scope, handler=_checks_run, **shared,
        ),
    )  # fmt: skip
