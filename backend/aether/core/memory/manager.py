"""Stage 7 MemoryManager: user/project/system/task memory and safe startup session recovery."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from aether.config.logging_setup import redact_text
from aether.core.diagnostics import collect_diagnostics
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionContext
from aether.tools.registry import ToolRegistry

VALID_MEMORY_CATEGORIES = frozenset({"user", "project", "system"})
SYSTEM_MEMORY_STALE_SECONDS = 1800  # 30 minutes (README.md §8.4)

_SECRET_PATTERN = re.compile(
    r"(?:password|has[łl]o|api[_-]?key|secret[_-]?key|session[_-]?token|private[_-]?key|bearer\s+[A-Za-z0-9._-]+|sk-[A-Za-z0-9]{16,})",
    re.IGNORECASE,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


class MemoryValidationError(ValueError):
    """Raised when a memory operation violates schema or secret-protection rules."""


class MemoryNotFoundError(LookupError):
    """Raised when a memory entry ID does not exist."""


class MemoryManager:
    """Manages local user, project, system, and task memory plus startup session recovery."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        project_root: Path,
        workspace_dir: Path,
        tool_registry: ToolRegistry,
        tool_context: ToolExecutionContext,
        session_id_provider: Callable[[], str],
        extra_secrets: tuple[str, ...] = (),
        stale_seconds: int = SYSTEM_MEMORY_STALE_SECONDS,
    ) -> None:
        self._store = store
        self._project_root = Path(project_root)
        self._workspace_dir = Path(workspace_dir)
        self._tool_registry = tool_registry
        self._tool_context = tool_context
        self._session_id_provider = session_id_provider
        self._extra_secrets = tuple(s for s in extra_secrets if s)
        self._stale_seconds = max(1, stale_seconds)

    def _session_id(self) -> str | None:
        sid = self._session_id_provider()
        return sid if sid and sid != "uninitialized" else None

    def _validate_no_secrets(self, *fields: str) -> None:
        for text in fields:
            if not text:
                continue
            if _SECRET_PATTERN.search(text):
                raise MemoryValidationError(
                    "Zapisywanie haseł, tokenów i kluczy API w pamięci AETHER jest zablokowane ze względów bezpieczeństwa."
                )
            for secret in self._extra_secrets:
                if secret and secret in text:
                    raise MemoryValidationError(
                        "Wykryto sekret sesyjny — zapis w pamięci został zablokowany."
                    )

    def _sanitize_text(self, text: str) -> str:
        return redact_text(text.strip(), extra_secrets=self._extra_secrets)

    def _enrich_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(entry)
        is_stale = False
        age_seconds: int | None = None
        if entry["category"] in {"system", "project"}:
            verified_dt = _parse_iso(entry.get("verified_at"))
            if verified_dt is None:
                is_stale = True
            else:
                age_seconds = max(
                    0, int((datetime.now(timezone.utc) - verified_dt).total_seconds())
                )
                is_stale = age_seconds > self._stale_seconds
        enriched["is_stale"] = is_stale
        enriched["age_seconds"] = age_seconds
        return enriched

    def list_memories(
        self, *, category: str | None = None, query: str | None = None
    ) -> dict[str, Any]:
        """Return memory entries, category counts, and matching historical tasks."""
        if category and category not in VALID_MEMORY_CATEGORIES:
            raise MemoryValidationError(
                f"Nieobsługiwana kategoria pamięci: '{category}'. Dozwolone: user, project, system."
            )
        raw_entries = self._store.list_memory_entries(category=category, query=query, limit=100)
        entries = [self._enrich_entry(e) for e in raw_entries]
        counts = self._store.count_memory_by_category()
        matching_tasks = self._store.search_tasks(query or "", limit=10)
        stats = self._store.get_stats()
        counts["tasks"] = int(stats.get("task_count", 0))
        return {
            "entries": entries,
            "counts": counts,
            "matching_tasks": matching_tasks,
        }

    def create_or_upsert_entry(
        self,
        *,
        category: str,
        key: str,
        title: str,
        content: str,
        source: str = "user_explicit",
        confirmed: bool = True,
        metadata: dict[str, Any] | None = None,
        verified_at: str | None = None,
    ) -> dict[str, Any]:
        """Validate, redact, and persist a memory entry."""
        if category not in VALID_MEMORY_CATEGORIES:
            raise MemoryValidationError(
                f"Nieobsługiwana kategoria pamięci: '{category}'. Dozwolone: user, project, system."
            )
        clean_key = key.strip()
        clean_title = title.strip()
        clean_content = content.strip()
        if not clean_key or not clean_title or not clean_content:
            raise MemoryValidationError("Klucz, tytuł i treść wpisu pamięci nie mogą być puste.")
        self._validate_no_secrets(clean_key, clean_title, clean_content)

        saved = self._store.upsert_memory_entry(
            entry_id=str(uuid.uuid4()),
            category=category,
            key=clean_key[:120],
            title=self._sanitize_text(clean_title)[:200],
            content=self._sanitize_text(clean_content)[:4000],
            source=source.strip() or "user_explicit",
            confirmed=confirmed,
            metadata=metadata,
            verified_at=verified_at,
        )
        self._store.record_event(
            event_type="memory_saved",
            source="aether.memory",
            message=f"Zapisano wpis pamięci [{category}] {clean_key}",
            session_id=self._session_id(),
        )
        return self._enrich_entry(saved)

    def update_entry(
        self,
        entry_id: str,
        *,
        title: str | None = None,
        content: str | None = None,
        confirmed: bool | None = None,
    ) -> dict[str, Any]:
        """Edit an existing memory entry with secret protection."""
        existing = self._store.get_memory_entry(entry_id)
        if existing is None:
            raise MemoryNotFoundError(f"Wpis pamięci {entry_id} nie istnieje.")

        next_title = existing["title"] if title is None else title.strip()
        next_content = existing["content"] if content is None else content.strip()
        if not next_title or not next_content:
            raise MemoryValidationError("Tytuł i treść wpisu pamięci nie mogą być puste.")
        self._validate_no_secrets(next_title, next_content)

        updated = self._store.update_memory_entry(
            entry_id,
            title=self._sanitize_text(next_title)[:200],
            content=self._sanitize_text(next_content)[:4000],
            confirmed=existing["confirmed"] if confirmed is None else confirmed,
        )
        if updated is None:
            raise MemoryNotFoundError(f"Wpis pamięci {entry_id} nie istnieje.")
        self._store.record_event(
            event_type="memory_updated",
            source="aether.memory",
            message=f"Zaktualizowano wpis pamięci [{updated['category']}] {updated['key']}",
            session_id=self._session_id(),
        )
        return self._enrich_entry(updated)

    def delete_entry(self, entry_id: str) -> None:
        """Delete a single memory entry."""
        deleted = self._store.delete_memory_entry(entry_id)
        if not deleted:
            raise MemoryNotFoundError(f"Wpis pamięci {entry_id} nie istnieje.")
        self._store.record_event(
            event_type="memory_deleted",
            source="aether.memory",
            message=f"Usunięto wpis pamięci {entry_id}",
            session_id=self._session_id(),
        )

    def clear_category(self, category: str) -> int:
        """Delete all entries in a chosen memory category."""
        if category not in VALID_MEMORY_CATEGORIES:
            raise MemoryValidationError(
                f"Nieobsługiwana kategoria pamięci: '{category}'. Dozwolone: user, project, system."
            )
        removed = self._store.delete_memory_category(category)
        self._store.record_event(
            event_type="memory_category_cleared",
            source="aether.memory",
            message=f"Wyczyszczono kategorię pamięci '{category}' (usunięto: {removed})",
            session_id=self._session_id(),
        )
        return removed

    def search_memory_and_tasks(
        self, query: str, category: str = "all"
    ) -> dict[str, Any]:
        """Search across memory entries and historical tasks (README.md §8.6)."""
        cat_filter = None if category in {"all", "tasks"} else category
        entries = (
            []
            if category == "tasks"
            else [
                self._enrich_entry(e)
                for e in self._store.list_memory_entries(category=cat_filter, query=query, limit=20)
            ]
        )
        tasks = (
            self._store.search_tasks(query, limit=15)
            if category in {"all", "tasks"}
            else []
        )
        return {
            "query": query,
            "entries": entries,
            "tasks": [
                {
                    "id": t["id"],
                    "title": t["title"],
                    "command": t["command"],
                    "status": t["status"],
                    "created_at": t["created_at"],
                    "completed_at": t["completed_at"],
                    "progress": t["progress"],
                }
                for t in tasks
            ],
            "summary": (
                f"Znaleziono {len(entries)} wpisów pamięci i {len(tasks)} wcześniejszych zadań "
                f"dla zapytania '{query}'."
            ),
        }

    def _run_readonly_git(self, args: list[str]) -> str | None:
        git_exe = shutil.which("git")
        if not git_exe or not (self._project_root / ".git").exists():
            return None
        try:
            res = subprocess.run(
                [git_exe, *args],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                cwd=str(self._project_root),
                shell=False,
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if res.returncode == 0:
                return res.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return None

    def refresh_system_memory(self) -> dict[str, Any]:
        """Probe current OS/hardware/tools and persist system memory with verified_at timestamp."""
        now = _utc_now_iso()
        diag = collect_diagnostics(self._store)
        usage = shutil.disk_usage(self._workspace_dir if self._workspace_dir.exists() else self._project_root)
        free_gb = round(usage.free / (1024**3), 2)
        total_gb = round(usage.total / (1024**3), 2)
        available_tools = [
            f"{t['name']} ({t.get('version') or 'ok'})"
            for t in diag.get("tools", [])
            if t.get("available")
        ]
        summary = (
            f"{platform.system()} {platform.release()} ({platform.machine()}), "
            f"CPU: {os.cpu_count() or 0} wątków, dysk: {free_gb}/{total_gb} GB wolne. "
            f"Narzędzia: {', '.join(available_tools) or 'brak'}."
        )
        return self.create_or_upsert_entry(
            category="system",
            key="system:environment",
            title="Środowisko i zasoby komputera",
            content=summary,
            source="system_probe",
            confirmed=True,
            verified_at=now,
            metadata={
                "platform": diag.get("platform", {}),
                "cpu_cores": os.cpu_count() or 0,
                "disk_free_gb": free_gb,
                "disk_total_gb": total_gb,
                "available_tools": available_tools,
            },
        )

    def refresh_project_memory(self) -> dict[str, Any]:
        """Inspect project_root non-destructively and persist project memory with verified_at."""
        now = _utc_now_iso()
        root = self._project_root
        branch = self._run_readonly_git(["branch", "--show-current"])
        top_dirs: list[str] = []
        if root.is_dir():
            for child in sorted(root.iterdir()):
                if child.is_dir() and child.name not in {".git", "node_modules", ".venv", "__pycache__"}:
                    top_dirs.append(child.name)
        stack: list[str] = []
        if (root / "backend" / "pyproject.toml").is_file():
            stack.extend(["Python", "FastAPI", "SQLite", "Pytest"])
        if (root / "apps" / "desktop" / "package.json").is_file():
            stack.extend(["React", "TypeScript", "Vite", "Tailwind CSS", "Vitest"])
        latest_tasks = self._store.list_tasks(limit=1)
        last_task = latest_tasks[0] if latest_tasks else None
        content = (
            f"Projekt {root.name} w {root}. "
            f"Gałąź Git: {branch or 'brak repozytorium'}. "
            f"Katalogi: {', '.join(top_dirs[:8]) or 'brak'}. "
            f"Stos: {', '.join(stack) or 'nieokreślony'}."
        )
        return self.create_or_upsert_entry(
            category="project",
            key=f"project:{root.name}",
            title=f"Projekt: {root.name}",
            content=content,
            source="project_probe",
            confirmed=True,
            verified_at=now,
            metadata={
                "project_name": root.name,
                "project_root": str(root),
                "git_branch": branch,
                "directories": top_dirs[:12],
                "stack": stack,
                "commands": {
                    "dev": r"scripts\dev.cmd",
                    "backend_test": r"backend\.venv\Scripts\python.exe -m pytest backend\tests -v",
                    "frontend_test": r"npm.cmd --prefix apps\desktop test",
                },
                "last_task_id": last_task["id"] if last_task else None,
                "last_task_title": last_task["title"] if last_task else None,
                "last_task_status": last_task["status"] if last_task else None,
                "last_error": last_task["error"] if last_task and last_task.get("error") else None,
            },
        )

    def record_task_outcome(self, task: dict[str, Any]) -> None:
        """Update project memory with the latest task outcome without modifying Git or user memory."""
        key = f"project:{self._project_root.name}"
        entries = self._store.list_memory_entries(category="project", query=key, limit=5)
        existing = next((e for e in entries if e["key"] == key), None)
        if existing is None:
            self.refresh_project_memory()
            return
        meta = dict(existing.get("metadata") or {})
        meta["last_task_id"] = task.get("id")
        meta["last_task_title"] = task.get("title")
        meta["last_task_status"] = task.get("status")
        if task.get("error"):
            meta["last_error"] = self._sanitize_text(str(task["error"]))[:300]
        self._store.update_memory_entry(existing["id"], metadata=meta)

    def verify_environment_for_resume(self, task: dict[str, Any]) -> dict[str, Any]:
        """Non-destructively verify workspace, Git state, prerequisite files, and tools (README.md §8.7)."""
        now = _utc_now_iso()
        workspace_exists = self._workspace_dir.is_dir()
        project_exists = self._project_root.is_dir()
        git_branch = self._run_readonly_git(["branch", "--show-current"])
        git_porcelain = self._run_readonly_git(["status", "--porcelain"])
        dirty_lines = [line for line in (git_porcelain or "").splitlines() if line.strip()]

        missing_files: list[str] = []
        for step in task.get("steps", []):
            if step.get("status") == "completed" and step.get("mutates_state"):
                res = step.get("result")
                if isinstance(res, dict) and isinstance(res.get("path"), str) and res["path"]:
                    if not Path(res["path"]).exists():
                        missing_files.append(res["path"])

        available_tools = {
            t["name"]: bool(t["available"])
            for t in self._tool_registry.list_tools(self._tool_context)
        }
        unavailable_tools: list[str] = []
        for step in task.get("steps", []):
            if step.get("status") in {"pending", "ready"} and step.get("tool_name"):
                tname = str(step["tool_name"])
                if not available_tools.get(tname, False):
                    unavailable_tools.append(tname)

        warnings: list[str] = []
        if not project_exists:
            warnings.append(f"Katalog projektu nie istnieje: {self._project_root}")
        if dirty_lines:
            warnings.append(
                f"W repozytorium Git jest {len(dirty_lines)} niezatwierdzonych zmian (AETHER nie cofa zmian)."
            )
        if missing_files:
            warnings.append(
                f"Brak plików wytworzonych przez wcześniejsze kroki: {', '.join(missing_files)}"
            )
        if unavailable_tools:
            warnings.append(f"Niedostępne narzędzia: {', '.join(unavailable_tools)}")

        ready_to_resume = (
            project_exists and len(missing_files) == 0 and len(unavailable_tools) == 0
        )
        return {
            "ready_to_resume": ready_to_resume,
            "workspace_dir": str(self._workspace_dir),
            "workspace_exists": workspace_exists,
            "project_root": str(self._project_root),
            "project_root_exists": project_exists,
            "git_branch": git_branch,
            "git_dirty_files_count": len(dirty_lines),
            "missing_prerequisite_files": missing_files,
            "unavailable_tools": unavailable_tools,
            "warnings": warnings,
            "checked_at": now,
        }

    def get_session_recovery_state(self) -> dict[str, Any]:
        """Return at most ONE recoverable task from the previous session + live env check."""
        task = self._store.get_recoverable_task()
        if task is None:
            return {"recoverable_task": None, "environment_check": None}
        env_check = self.verify_environment_for_resume(task)
        return {
            "recoverable_task": task,
            "environment_check": env_check,
        }

    def build_prompt_context(self, *, max_chars: int = 600) -> str:
        """Build a compact prompt block of confirmed user preferences and fresh project context."""
        user_entries = [
            e
            for e in self._store.list_memory_entries(category="user", limit=6)
            if e.get("confirmed")
        ]
        project_entries = [
            self._enrich_entry(e)
            for e in self._store.list_memory_entries(category="project", limit=2)
        ]
        parts: list[str] = []
        if user_entries:
            prefs = "; ".join(f"{e['title']}: {e['content']}" for e in user_entries)
            parts.append(f"Potwierdzone preferencje użytkownika: {prefs}")
        fresh_projects = [p for p in project_entries if not p.get("is_stale")]
        if fresh_projects:
            parts.append(f"Kontekst projektu: {fresh_projects[0]['content']}")
        combined = " | ".join(parts)
        return combined[:max_chars] if combined else ""
