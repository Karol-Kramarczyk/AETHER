"""Phase 4 Self-Healing Plugin Factory + R2–R3 ToolSpec (`plugins.create_skill`).

Security & lifecycle invariants:
- Hard cap ``MAX_REPAIR_ATTEMPTS = 3`` (never raisable by user or LLM input).
- Every generated attempt undergoes static manifest + Python AST validation BEFORE any
  subprocess is executed; malicious AST (``subprocess``, ``os.system``, ``eval``, ``exec``,
  ``__import__``, ``ctypes``, ``socket``/network without permission, reflection/dunder escapes,
  ``shell=True``, secret literals) is rejected statically and NEVER executed.
- Passing AST code is tested strictly inside an isolated ``python -I`` subprocess
  (``shell=False``, hard timeout, stripped env via ``build_sanitized_plugin_env`` with zero
  parent secrets/API keys/session tokens).
- Tracebacks and errors are ALWAYS redacted BEFORE truncation (``redact_and_truncate_traceback``).
- Optional Heavy Brain (Gemini API) escalation requires ``use_heavy_brain=True`` AND a valid
  single-use R2 consent consumed via ``HeavyBrainCoordinator.consume_verified_consent``, with
  ``prepare_sanitized_cloud_payload`` + ``redact_text`` applied before every cloud call.
- Zero self-activation: passing candidates are packaged ONLY into an isolated staging directory
  with manifest ``1.0``, SHA-256 digest, ``enabled=False``, and ``status="ready_for_approval"``.
  They are NOT copied to ``plugins_dir`` or registered in ``ToolRegistry`` until manual
  ``install_candidate(candidate_id)`` is invoked by the user.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from aether.ai.engine import AIEngine
from aether.ai.heavy_brain import (
    HeavyBrainConsentExpiredError,
    HeavyBrainConsentNotFoundError,
    HeavyBrainConsentReplayError,
    HeavyBrainCoordinator,
    HeavyBrainUnavailableError,
    prepare_sanitized_cloud_payload,
)
from aether.ai.intent import _extract_json_object
from aether.ai.providers.base import AIProviderError, ChatMessage, GenerationOptions
from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.manager import PluginManager
from aether.plugins.models import PluginManifest
from aether.plugins.runner import build_sanitized_plugin_env, run_isolated_tests
from aether.plugins.validator import compute_plugin_sha256, validate_plugin_directory
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)

_logger = logging.getLogger("aether.plugins.factory")

MAX_REPAIR_ATTEMPTS = 3
ISOLATED_PYTEST_TIMEOUT_SEC = 10.0
MAX_TRACEBACK_EXCERPT_CHARS = 1200
MAX_CODE_PREVIEW_CHARS = 8000
_CANDIDATE_INDEX_KEY = "plugins.factory.candidate_ids"
_CANDIDATE_RECORD_PREFIX = "plugins.factory.candidate."


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class PluginFactoryError(RuntimeError):
    """Base error for Plugin Factory operations."""


class PluginFactoryValidationError(ValueError):
    """Raised when input arguments violate Plugin Factory policy or hard limits."""


class PluginFactoryNotFoundError(LookupError):
    """Raised when a requested candidate_id does not exist."""


class PluginFactoryConsentRequiredError(PermissionError):
    """Raised when Heavy Brain escalation is requested without valid single-use R2 consent."""


class PluginFactoryConflictError(RuntimeError):
    """Raised when install/reject cannot proceed due to candidate state or SHA-256 tamper."""


# ---------------------------------------------------------------------------
# Pydantic Models (matching Phase 4 API & Frontend Contract)
# ---------------------------------------------------------------------------


class PluginRepairAttempt(BaseModel):
    """Record of a single generate -> AST validate -> isolated pytest repair attempt."""

    model_config = ConfigDict(extra="forbid")

    attempt: int
    ast_valid: bool
    ast_issues: list[str] = Field(default_factory=list)
    tests_passed: bool
    returncode: int | None = None
    traceback_excerpt: str = ""
    duration_ms: int = 0


class PluginCandidate(BaseModel):
    """Staged candidate produced by the Self-Healing Plugin Factory (enabled=False always)."""

    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    plugin_id: str
    name: str
    version: str = "0.1.0"
    manifest_version: Literal["1.0"] = "1.0"
    description: str
    risk_level: Literal["R0", "R1", "R2", "R3"] = "R1"
    status: Literal["ready_for_approval", "installed", "rejected", "failed"]
    enabled: bool = False
    ast_passed: bool = False
    tests_passed: bool = False
    attempts_used: int = 0
    max_attempts: int = MAX_REPAIR_ATTEMPTS
    used_heavy_brain: bool = False
    code_preview: str = ""
    test_code_preview: str = ""
    manifest: dict[str, Any] = Field(default_factory=dict)
    attempts: list[PluginRepairAttempt] = Field(default_factory=list)
    created_at: str
    error: str | None = None


class PluginFactoryGenerateRequest(BaseModel):
    """Strict REST payload for POST /api/v1/plugins/factory/generate."""

    model_config = ConfigDict(extra="forbid")

    goal: str = Field(..., min_length=3, max_length=2000)
    plugin_name: str | None = Field(default=None, min_length=2, max_length=80)
    use_heavy_brain: bool = False
    heavy_brain_consent_id: str | None = Field(default=None, min_length=4, max_length=120)


class CreateSkillArgs(BaseModel):
    """Strict Pydantic arguments for ``plugins.create_skill`` (R2 local / R3 Heavy Brain)."""

    model_config = ConfigDict(extra="forbid")

    goal: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Cel i działanie nowego pluginu/umiejętności do wygenerowania.",
    )
    plugin_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=80,
        description="Opcjonalna nazwa pluginu (slug lub tytuł).",
    )
    use_heavy_brain: bool = Field(
        default=False,
        description="Czy użyć chmurowego Heavy Brain (Gemini API) — wymaga zgody R2 i eskaluje ryzyko do R3.",
    )
    heavy_brain_consent_id: str | None = Field(
        default=None,
        min_length=4,
        max_length=120,
        description="Jednorazowy identyfikator zgody R2 Heavy Brain (wymagany, gdy use_heavy_brain=true).",
    )


@dataclass(frozen=True, slots=True)
class GeneratedPluginBundle:
    """Raw artifacts produced by a code generator for one repair attempt."""

    plugin_code: str
    test_code: str
    manifest: dict[str, Any] | None = None


class PluginCodeGenerator(Protocol):
    """Injectable code generator protocol (sync or async)."""

    def __call__(
        self,
        *,
        goal: str,
        plugin_id: str,
        plugin_name: str,
        attempt: int,
        previous_feedback: str | None,
        use_heavy_brain: bool,
    ) -> GeneratedPluginBundle | dict[str, Any] | Awaitable[GeneratedPluginBundle | dict[str, Any]]: ...


# ---------------------------------------------------------------------------
# Helpers: slugging, redact-before-truncate, isolated pytest subprocess
# ---------------------------------------------------------------------------


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify_plugin_id(raw: str) -> str:
    replaced = raw.replace("ł", "l").replace("Ł", "L")
    norm = unicodedata.normalize("NFKD", replaced)
    ascii_str = "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)[:42].strip("-")
    if len(slug) < 2 or not re.match(r"^[a-z0-9]", slug):
        slug = f"skill-{uuid.uuid4().hex[:8]}"
    return slug


def redact_factory_text(text: str, *, extra_secrets: tuple[str, ...] = ()) -> str:
    """Redact all known secrets/tokens/keys from arbitrary text."""
    if not text:
        return ""
    sanitized = prepare_sanitized_cloud_payload(text, extra_secrets=extra_secrets)
    return redact_text(sanitized.sanitized_prompt, extra_secrets=extra_secrets)


def redact_and_truncate_traceback(
    raw_text: str,
    *,
    extra_secrets: tuple[str, ...] = (),
    max_chars: int = MAX_TRACEBACK_EXCERPT_CHARS,
) -> str:
    """ALWAYS redact FULL text BEFORE truncating so secrets straddling boundaries never leak."""
    if not raw_text:
        return ""
    masked_full = redact_factory_text(raw_text, extra_secrets=extra_secrets)
    if len(masked_full) > max_chars:
        clipped = f"{masked_full[:max_chars].rstrip()} ..."
        return redact_factory_text(clipped, extra_secrets=extra_secrets)
    return masked_full


def _build_default_manifest(
    *,
    plugin_id: str,
    plugin_name: str,
    goal: str,
    tool_name: str = "execute",
) -> dict[str, Any]:
    desc = goal.strip()[:500]
    if len(desc) < 4:
        desc = f"Wygenerowany plugin AETHER: {plugin_name}"
    return {
        "schema_version": "1.0",
        "id": plugin_id,
        "name": plugin_name[:120],
        "version": "0.1.0",
        "description": desc,
        "author": "AETHER Plugin Factory",
        "entrypoint": "plugin.py",
        "capabilities": [f"plugin_factory:{plugin_id}"],
        "permissions": {
            "filesystem": {"read": [], "write": []},
            "network": False,
            "admin": False,
        },
        "risk_level": "R1",
        "tools": [
            {
                "name": tool_name,
                "title": plugin_name[:120],
                "short_description": desc[:260],
                "examples": [goal.strip()[:120], f"uruchom {plugin_name[:80]}"],
                "args_schema": {
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": "Dane wejściowe dla narzędzia pluginu.",
                        }
                    },
                    "required": ["text"],
                    "additionalProperties": False,
                },
                "sample_args": {"text": "test"},
            }
        ],
    }


def _merge_manifest_defaults(
    raw_manifest: dict[str, Any] | None,
    *,
    plugin_id: str,
    plugin_name: str,
    goal: str,
) -> dict[str, Any]:
    """Fill missing optional manifest metadata without masking security violations (admin/R4)."""
    base = _build_default_manifest(plugin_id=plugin_id, plugin_name=plugin_name, goal=goal)
    if not isinstance(raw_manifest, dict):
        return base
    merged = dict(base)
    for key, val in raw_manifest.items():
        if val is not None:
            merged[key] = val
    # Enforce schema_version 1.0 and safe plugin id unless explicitly broken for security check.
    merged.setdefault("schema_version", "1.0")
    merged["id"] = str(raw_manifest.get("id") or plugin_id)
    merged["entrypoint"] = str(raw_manifest.get("entrypoint") or "plugin.py")
    return merged


def run_isolated_pytest_subprocess(
    attempt_dir: Path,
    *,
    timeout_sec: float = ISOLATED_PYTEST_TIMEOUT_SEC,
    extra_secrets: tuple[str, ...] = (),
) -> tuple[bool, int | None, str, int]:
    """Execute ``test_plugin.py`` in an isolated ``python -I`` subprocess (shell=False, stripped env).

    Returns ``(passed, returncode, redacted_traceback_excerpt, duration_ms)``.
    """
    started = time.monotonic()
    root = attempt_dir.resolve()
    cmd = [
        sys.executable,
        "-I",
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "--no-header",
        f"--rootdir={root}",
        f"--confcutdir={root}",
        "-p",
        "no:cacheprovider",
        "test_plugin.py",
    ]
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(root),
            env=build_sanitized_plugin_env(),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            shell=False,
            check=False,
        )
        duration_ms = max(1, int((time.monotonic() - started) * 1000))
        combined = "\n".join(part for part in (completed.stdout, completed.stderr) if part).strip()
        redacted_out = redact_and_truncate_traceback(combined, extra_secrets=extra_secrets)
        passed = completed.returncode == 0
        return passed, int(completed.returncode), "" if passed else redacted_out, duration_ms
    except subprocess.TimeoutExpired as exc:
        duration_ms = max(1, int((time.monotonic() - started) * 1000))
        raw_out = ""
        if isinstance(exc.stdout, bytes):
            raw_out += exc.stdout.decode("utf-8", errors="replace")
        elif isinstance(exc.stdout, str):
            raw_out += exc.stdout
        if isinstance(exc.stderr, bytes):
            raw_out += "\n" + exc.stderr.decode("utf-8", errors="replace")
        elif isinstance(exc.stderr, str):
            raw_out += "\n" + exc.stderr
        msg = f"Przekroczono limit czasu testów izolowanych ({timeout_sec:.1f} s).\n{raw_out}"
        return False, None, redact_and_truncate_traceback(msg, extra_secrets=extra_secrets), duration_ms
    except OSError as exc:
        duration_ms = max(1, int((time.monotonic() - started) * 1000))
        msg = f"Błąd uruchomienia izolowanego podprocesu pytest: {exc}"
        return False, None, redact_and_truncate_traceback(msg, extra_secrets=extra_secrets), duration_ms


# ---------------------------------------------------------------------------
# Default AI Code Generator (Local Ollama / Consent-Gated Heavy Brain Gemini)
# ---------------------------------------------------------------------------


def _build_generator_system_prompt() -> str:
    return "\n".join(
        [
            "Jesteś generatorem bezpiecznych pluginów AETHER (Manifest 1.0). Zwróć WYŁĄCZNIE obiekt JSON bez tekstu wokół.",
            "Wymagany format JSON:",
            '{"manifest": { ... }, "plugin_code": "<czysty kod plugin.py>", "test_code": "<krótki kod test_plugin.py dla pytest>"}',
            "Wymagania kontraktu pluginu AETHER:",
            "- manifest.schema_version = \"1.0\", manifest.entrypoint = \"plugin.py\", manifest.permissions.admin = false, manifest.permissions.network = false.",
            "- manifest.risk_level musi być z zakresu R0–R3 (NIGDY R4).",
            "- manifest.tools musi mieć >=1 narzędzie z polami: name, title, short_description, examples, args_schema (additionalProperties:false), sample_args.",
            "- plugin.py musi definiować run_tool(tool_name: str, args: dict) -> dict.",
            "- run_tool MUSI rzucać ValueError dla nieznanej nazwy narzędzia oraz dla nieznanych/niepoprawnych argumentów!",
            "- BEZWZGLĘDNY ZAKAZ: subprocess, os.system, eval, exec, __import__, ctypes, socket, requests, httpx, getattr/setattr/globals/locals, dostęp do __class__/__subclasses__/__globals__, shell=True, zakodowane sekrety/klucze API.",
            "- test_plugin.py musi importować `plugin` i weryfikować poprawne działanie oraz odrzucanie błędnych wywołań w pytest.",
        ]
    )


class DefaultPluginCodeGenerator:
    """Generates plugin code via local AI (Ollama) or consent-gated Heavy Brain (Gemini)."""

    def __init__(
        self,
        ai_engine: AIEngine | None,
        *,
        extra_secrets_provider: Callable[[], tuple[str, ...]] | None = None,
    ) -> None:
        self._ai_engine = ai_engine
        self._extra_secrets_provider = extra_secrets_provider or (lambda: ())

    async def __call__(
        self,
        *,
        goal: str,
        plugin_id: str,
        plugin_name: str,
        attempt: int,
        previous_feedback: str | None,
        use_heavy_brain: bool,
    ) -> GeneratedPluginBundle:
        if self._ai_engine is None:
            raise PluginFactoryError("Silnik AI nie jest dostępny do wygenerowania kodu pluginu.")

        extra_secrets = self._extra_secrets_provider()
        safe_goal = redact_factory_text(goal, extra_secrets=extra_secrets)
        safe_name = redact_factory_text(plugin_name, extra_secrets=extra_secrets)
        safe_feedback = (
            redact_and_truncate_traceback(previous_feedback, extra_secrets=extra_secrets)
            if previous_feedback
            else None
        )

        user_lines = [
            f"Cel pluginu: {safe_goal}",
            f"Sugerowane id: {plugin_id}",
            f"Sugerowana nazwa: {safe_name}",
            f"Próba generacji: {attempt}/{MAX_REPAIR_ATTEMPTS}",
        ]
        if safe_feedback:
            user_lines.extend(
                [
                    "",
                    "Poprzednia próba nie przeszła weryfikacji — napraw dokładnie te błędy:",
                    safe_feedback,
                ]
            )
        user_prompt = "\n".join(user_lines)
        if use_heavy_brain:
            # Belt-and-suspenders cloud sanitization right before calling Gemini.
            user_prompt = prepare_sanitized_cloud_payload(
                user_prompt,
                extra_secrets=extra_secrets,
            ).sanitized_prompt

        messages = [
            ChatMessage(role="system", content=_build_generator_system_prompt()),
            ChatMessage(role="user", content=user_prompt),
        ]

        try:
            if use_heavy_brain:
                provider = self._ai_engine.cloud_provider
                if provider is None:
                    raise PluginFactoryError("Dostawca Heavy Brain (Gemini) nie jest dostępny.")
                res = await provider.generate(
                    messages,
                    model=self._ai_engine.get_cloud_model(),
                    options=GenerationOptions(temperature=0.1, json_mode=True, num_predict=2048),
                )
            else:
                res = await self._ai_engine.local_provider.generate(
                    messages,
                    model=self._ai_engine.get_configured_model(),
                    options=GenerationOptions(temperature=0.1, json_mode=True, num_predict=2048),
                )
        except (AIProviderError, TimeoutError, RuntimeError, ValueError) as exc:
            raise PluginFactoryError(f"Błąd generacji kodu pluginu przez model AI: {exc}") from exc

        payload = _extract_json_object(res.content)
        if not isinstance(payload, dict):
            raise PluginFactoryError("Model AI zwrócił odpowiedź spoza oczekiwanego formatu JSON.")

        plugin_code = payload.get("plugin_code")
        test_code = payload.get("test_code")
        manifest = payload.get("manifest")
        if not isinstance(plugin_code, str) or not plugin_code.strip():
            raise PluginFactoryError("Wygenerowany JSON nie zawiera poprawnego pola 'plugin_code'.")
        if not isinstance(test_code, str) or not test_code.strip():
            raise PluginFactoryError("Wygenerowany JSON nie zawiera poprawnego pola 'test_code'.")
        if manifest is not None and not isinstance(manifest, dict):
            manifest = None

        return GeneratedPluginBundle(
            plugin_code=plugin_code,
            test_code=test_code,
            manifest=manifest,
        )


# ---------------------------------------------------------------------------
# PluginFactoryService
# ---------------------------------------------------------------------------


class PluginFactoryService:
    """Self-Healing Plugin Factory with AST guard, isolated python -I pytest, and manual approval."""

    def __init__(
        self,
        store: SQLiteStore,
        plugin_manager: PluginManager,
        *,
        staging_dir: Path,
        ai_engine: AIEngine | None = None,
        heavy_brain: HeavyBrainCoordinator | None = None,
        code_generator: PluginCodeGenerator | None = None,
        session_id_provider: Callable[[], str] | None = None,
        extra_secrets_provider: Callable[[], tuple[str, ...]] | None = None,
        pytest_runner: Callable[[Path], tuple[bool, int | None, str, int]] | None = None,
        pytest_timeout_sec: float = ISOLATED_PYTEST_TIMEOUT_SEC,
        default_max_attempts: int = MAX_REPAIR_ATTEMPTS,
    ) -> None:
        self._store = store
        self._plugin_manager = plugin_manager
        self._staging_dir = Path(staging_dir)
        self._ai_engine = ai_engine
        self._heavy_brain = heavy_brain
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._extra_secrets_provider = extra_secrets_provider or (lambda: ())
        self._code_generator: PluginCodeGenerator = code_generator or DefaultPluginCodeGenerator(
            ai_engine,
            extra_secrets_provider=self._extra_secrets_provider,
        )
        self._custom_pytest_runner = pytest_runner
        self._pytest_timeout_sec = max(1.0, float(pytest_timeout_sec))
        self._default_max_attempts = max(1, min(int(default_max_attempts), MAX_REPAIR_ATTEMPTS))
        self._lock = threading.RLock()
        self._candidates: dict[str, PluginCandidate] = {}
        self._package_hashes: dict[str, str] = {}
        self._load_persisted_candidates()

    def _session_id(self) -> str | None:
        sid = self._session_id_provider()
        return sid if sid and sid != "uninitialized" else None

    def _extra_secrets(self) -> tuple[str, ...]:
        secrets: list[str] = []
        try:
            secrets.extend(self._extra_secrets_provider())
        except Exception:
            pass
        if self._heavy_brain is not None:
            try:
                secrets.extend(self._heavy_brain.get_extra_secrets())
            except Exception:
                pass
        return tuple(s for s in set(secrets) if isinstance(s, str) and len(s) >= 6)

    def _record_security_event(
        self,
        *,
        plugin_id: str,
        risk_level: str,
        decision: str,
        reason: str,
    ) -> None:
        try:
            self._store.record_security_event(
                session_id=self._session_id(),
                task_id=None,
                step_id=None,
                tool_name=f"plugin_factory:{plugin_id}",
                risk_level=risk_level,
                decision=decision,
                reason=redact_factory_text(reason, extra_secrets=self._extra_secrets()),
            )
        except Exception:
            pass

    def reload_candidates(self) -> None:
        """Reload persisted plugin candidates from SQLite after store.initialize()."""
        with self._lock:
            self._load_persisted_candidates()

    def _load_persisted_candidates(self) -> None:
        try:
            raw_ids = self._store.get_setting(_CANDIDATE_INDEX_KEY)
            if not raw_ids:
                return
            ids = json.loads(raw_ids)
            if not isinstance(ids, list):
                return
            for cid in ids:
                if not isinstance(cid, str):
                    continue
                raw_rec = self._store.get_setting(f"{_CANDIDATE_RECORD_PREFIX}{cid}")
                if not raw_rec:
                    continue
                data = json.loads(raw_rec)
                if not isinstance(data, dict):
                    continue
                sha = data.pop("_package_sha256", None)
                cand = PluginCandidate.model_validate(data)
                self._candidates[cand.candidate_id] = cand
                if isinstance(sha, str) and sha:
                    self._package_hashes[cand.candidate_id] = sha
        except Exception:
            pass

    def _persist_candidate(self, candidate: PluginCandidate, *, package_sha256: str | None = None) -> None:
        with self._lock:
            self._candidates[candidate.candidate_id] = candidate
            if package_sha256 is not None:
                self._package_hashes[candidate.candidate_id] = package_sha256
            record_data = candidate.model_dump()
            if candidate.candidate_id in self._package_hashes:
                record_data["_package_sha256"] = self._package_hashes[candidate.candidate_id]
            try:
                self._store.set_setting(
                    f"{_CANDIDATE_RECORD_PREFIX}{candidate.candidate_id}",
                    json.dumps(record_data, ensure_ascii=False),
                )
                ordered_ids = sorted(
                    self._candidates.keys(),
                    key=lambda cid: self._candidates[cid].created_at,
                    reverse=True,
                )[:100]
                self._store.set_setting(_CANDIDATE_INDEX_KEY, json.dumps(ordered_ids))
            except Exception:
                pass

    def _candidate_staging_dir(self, candidate_id: str) -> Path:
        root = self._staging_dir.resolve()
        target = (root / candidate_id).resolve()
        if not target.is_relative_to(root):
            raise PluginFactoryValidationError("Nieprawidłowy identyfikator kandydata.")
        return target

    def _candidate_bundle_dir(self, candidate_id: str) -> Path:
        return self._candidate_staging_dir(candidate_id) / "bundle"

    def _cleanup_staging(self, candidate_id: str) -> None:
        try:
            sdir = self._candidate_staging_dir(candidate_id)
            if sdir.exists():
                shutil.rmtree(sdir, ignore_errors=True)
        except Exception:
            pass

    def list_candidates(self) -> dict[str, Any]:
        """Return all staged/processed plugin candidates ordered newest first."""
        with self._lock:
            ordered = sorted(
                self._candidates.values(),
                key=lambda c: c.created_at,
                reverse=True,
            )
            items = [c.model_dump() for c in ordered]
        return {"candidates": items, "total": len(items)}

    def get_candidate(self, candidate_id: str) -> PluginCandidate:
        """Return a single candidate by ID or raise PluginFactoryNotFoundError."""
        with self._lock:
            cand = self._candidates.get(candidate_id.strip())
        if cand is None:
            raise PluginFactoryNotFoundError(f"Nie znaleziono kandydata pluginu '{candidate_id}'.")
        return cand

    async def _invoke_generator(
        self,
        *,
        goal: str,
        plugin_id: str,
        plugin_name: str,
        attempt: int,
        previous_feedback: str | None,
        use_heavy_brain: bool,
    ) -> GeneratedPluginBundle:
        raw = self._code_generator(
            goal=goal,
            plugin_id=plugin_id,
            plugin_name=plugin_name,
            attempt=attempt,
            previous_feedback=previous_feedback,
            use_heavy_brain=use_heavy_brain,
        )
        if inspect.isawaitable(raw):
            raw = await raw
        if isinstance(raw, GeneratedPluginBundle):
            return raw
        if isinstance(raw, dict):
            return GeneratedPluginBundle(
                plugin_code=str(raw.get("plugin_code") or ""),
                test_code=str(raw.get("test_code") or ""),
                manifest=raw.get("manifest") if isinstance(raw.get("manifest"), dict) else None,
            )
        raise PluginFactoryError("Generator kodu pluginu zwrócił nieobsługiwany typ wyniku.")

    def _run_attempt_pytest(
        self,
        attempt_dir: Path,
        *,
        extra_secrets: tuple[str, ...],
    ) -> tuple[bool, int | None, str, int]:
        if self._custom_pytest_runner is not None:
            ok, rc, tb, dur = self._custom_pytest_runner(attempt_dir)
            redacted_tb = "" if ok else redact_and_truncate_traceback(tb, extra_secrets=extra_secrets)
            return ok, rc, redacted_tb, dur
        return run_isolated_pytest_subprocess(
            attempt_dir,
            timeout_sec=self._pytest_timeout_sec,
            extra_secrets=extra_secrets,
        )

    async def generate_plugin(
        self,
        *,
        goal: str,
        plugin_name: str | None = None,
        use_heavy_brain: bool = False,
        heavy_brain_consent_id: str | None = None,
        max_attempts: int | None = None,
    ) -> PluginCandidate:
        """Run the self-healing generate -> AST validate -> isolated pytest repair loop (max 3 attempts)."""
        cleaned_goal = " ".join(goal.strip().split())
        if len(cleaned_goal) < 3 or len(cleaned_goal) > 2000:
            raise PluginFactoryValidationError("Pole 'goal' musi mieć długość od 3 do 2000 znaków.")

        if max_attempts is not None:
            if not isinstance(max_attempts, int) or max_attempts < 1 or max_attempts > MAX_REPAIR_ATTEMPTS:
                raise PluginFactoryValidationError(
                    f"Parametr 'max_attempts' nie może przekraczać twardego limitu {MAX_REPAIR_ATTEMPTS}."
                )
            effective_max = max_attempts
        else:
            effective_max = self._default_max_attempts

        extra_secrets = self._extra_secrets()
        effective_goal = cleaned_goal

        # Heavy Brain R2 consent gate: NEVER send anything to Gemini without verified single-use consent!
        if use_heavy_brain:
            if not heavy_brain_consent_id or not heavy_brain_consent_id.strip():
                raise PluginFactoryConsentRequiredError(
                    "Tryb Heavy Brain (Gemini API) w Fabryce Pluginów wymaga wcześniejszej, "
                    "jawnej zgody R2 (brak heavy_brain_consent_id)."
                )
            if self._heavy_brain is None:
                raise PluginFactoryConsentRequiredError(
                    "Koordynator Heavy Brain nie jest dostępny w tym środowisku."
                )
            try:
                self._heavy_brain.consume_verified_consent(
                    heavy_brain_consent_id.strip(),
                    purpose="plugin_factory",
                )
            except (
                HeavyBrainConsentNotFoundError,
                HeavyBrainConsentReplayError,
                HeavyBrainConsentExpiredError,
                HeavyBrainUnavailableError,
            ) as exc:
                raise PluginFactoryConsentRequiredError(str(exc)) from exc
            # Redact all secrets from goal BEFORE any cloud generator sees it.
            effective_goal = prepare_sanitized_cloud_payload(
                cleaned_goal,
                extra_secrets=extra_secrets,
            ).sanitized_prompt

        display_name = (plugin_name or "").strip() or cleaned_goal[:48].strip()
        if len(display_name) < 2:
            display_name = "Generated Skill"
        plugin_id = _slugify_plugin_id(plugin_name or display_name)
        candidate_id = f"cand-{uuid.uuid4().hex[:12]}"
        created_at = _utc_now_iso()

        self._staging_dir.mkdir(parents=True, exist_ok=True)
        attempts: list[PluginRepairAttempt] = []
        previous_feedback: str | None = None
        last_code = ""
        last_test_code = ""
        last_manifest_dict: dict[str, Any] = _build_default_manifest(
            plugin_id=plugin_id,
            plugin_name=display_name,
            goal=redact_factory_text(effective_goal, extra_secrets=extra_secrets),
        )
        last_error: str | None = None
        last_ast_valid = False

        for attempt_num in range(1, effective_max + 1):
            attempt_started = time.monotonic()
            attempt_dir = self._candidate_staging_dir(candidate_id) / f"attempt_{attempt_num}"
            bundle_tmp_dir = self._candidate_staging_dir(candidate_id) / f"bundle_{attempt_num}"
            try:
                bundle = await self._invoke_generator(
                    goal=effective_goal,
                    plugin_id=plugin_id,
                    plugin_name=display_name,
                    attempt=attempt_num,
                    previous_feedback=previous_feedback,
                    use_heavy_brain=use_heavy_brain,
                )
            except Exception as exc:
                dur = max(1, int((time.monotonic() - attempt_started) * 1000))
                safe_err = redact_and_truncate_traceback(str(exc), extra_secrets=extra_secrets)
                attempts.append(
                    PluginRepairAttempt(
                        attempt=attempt_num,
                        ast_valid=False,
                        ast_issues=[f"GENERATOR_ERROR: {safe_err}"],
                        tests_passed=False,
                        returncode=None,
                        traceback_excerpt=safe_err,
                        duration_ms=dur,
                    )
                )
                previous_feedback = f"Generator error: {safe_err}"
                last_error = safe_err
                last_ast_valid = False
                continue

            last_code = bundle.plugin_code
            last_test_code = bundle.test_code
            manifest_dict = _merge_manifest_defaults(
                bundle.manifest,
                plugin_id=plugin_id,
                plugin_name=display_name,
                goal=redact_factory_text(effective_goal, extra_secrets=extra_secrets),
            )
            last_manifest_dict = manifest_dict

            if attempt_dir.exists():
                shutil.rmtree(attempt_dir, ignore_errors=True)
            attempt_dir.mkdir(parents=True, exist_ok=True)
            (attempt_dir / "manifest.json").write_text(
                json.dumps(manifest_dict, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            (attempt_dir / "plugin.py").write_text(bundle.plugin_code, encoding="utf-8")
            (attempt_dir / "test_plugin.py").write_text(bundle.test_code, encoding="utf-8")

            # Step 1: Static manifest + Python AST validation across BOTH plugin.py and test_plugin.py!
            parsed_manifest, val_report = validate_plugin_directory(attempt_dir)
            if not val_report.passed or parsed_manifest is None:
                dur = max(1, int((time.monotonic() - attempt_started) * 1000))
                ast_issues = [
                    redact_factory_text(
                        f"[{issue.code}] {issue.message}" + (f" ({issue.location})" if issue.location else ""),
                        extra_secrets=extra_secrets,
                    )
                    for issue in val_report.issues
                ]
                if not ast_issues:
                    ast_issues = ["[VALIDATION_FAILED] Walidacja statyczna manifestu/AST nie powiodła się."]
                attempts.append(
                    PluginRepairAttempt(
                        attempt=attempt_num,
                        ast_valid=False,
                        ast_issues=ast_issues,
                        tests_passed=False,
                        returncode=None,
                        traceback_excerpt="",
                        duration_ms=dur,
                    )
                )
                previous_feedback = "Błędy walidacji statycznej AST/manifestu:\n" + "\n".join(ast_issues)
                last_error = ast_issues[0]
                last_ast_valid = False
                self._record_security_event(
                    plugin_id=plugin_id,
                    risk_level="R3" if use_heavy_brain else "R2",
                    decision="plugin_factory_ast_rejected",
                    reason=f"Próba {attempt_num}/{effective_max} odrzucona statycznie przez AST: {ast_issues[0]}",
                )
                shutil.rmtree(attempt_dir, ignore_errors=True)
                continue

            last_ast_valid = True

            # Step 2: Execute test_plugin.py in an isolated `python -I` subprocess (shell=False, stripped env).
            pytest_ok, returncode, tb_excerpt, pytest_dur = self._run_attempt_pytest(
                attempt_dir,
                extra_secrets=extra_secrets,
            )

            # Step 3: If pytest passed, also verify AETHER PluginRunner smoke & security checks on the clean bundle.
            if pytest_ok:
                if bundle_tmp_dir.exists():
                    shutil.rmtree(bundle_tmp_dir, ignore_errors=True)
                bundle_tmp_dir.mkdir(parents=True, exist_ok=True)
                (bundle_tmp_dir / "manifest.json").write_text(
                    json.dumps(parsed_manifest.model_dump(), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                (bundle_tmp_dir / "plugin.py").write_text(bundle.plugin_code, encoding="utf-8")
                bundle_sha = compute_plugin_sha256(bundle_tmp_dir)
                smoke_report = run_isolated_tests(
                    bundle_tmp_dir,
                    parsed_manifest,
                    bundle_sha,
                    timeout_sec=min(self._pytest_timeout_sec, 6.0),
                )
                if not smoke_report.passed:
                    failed_checks = [
                        f"{c.name}: {c.details}" for c in smoke_report.checks if not c.passed
                    ]
                    pytest_ok = False
                    returncode = 1
                    tb_excerpt = redact_and_truncate_traceback(
                        "Testy kontraktu bezpieczeństwa AETHER PluginRunner nie powiodły się:\n"
                        + "\n".join(failed_checks),
                        extra_secrets=extra_secrets,
                    )

            total_dur = max(pytest_dur, int((time.monotonic() - attempt_started) * 1000))
            attempts.append(
                PluginRepairAttempt(
                    attempt=attempt_num,
                    ast_valid=True,
                    ast_issues=[],
                    tests_passed=pytest_ok,
                    returncode=returncode,
                    traceback_excerpt=tb_excerpt,
                    duration_ms=total_dur,
                )
            )

            if pytest_ok:
                # Package clean manifest 1.0 bundle into staging dir (enabled=False, ZERO self-activation!).
                final_bundle_dir = self._candidate_bundle_dir(candidate_id)
                if final_bundle_dir.exists():
                    shutil.rmtree(final_bundle_dir, ignore_errors=True)
                shutil.move(str(bundle_tmp_dir), str(final_bundle_dir))
                (self._candidate_staging_dir(candidate_id) / "test_plugin.py").write_text(
                    bundle.test_code,
                    encoding="utf-8",
                )
                shutil.rmtree(attempt_dir, ignore_errors=True)
                final_sha = compute_plugin_sha256(final_bundle_dir)

                safe_risk: Literal["R0", "R1", "R2", "R3"] = (
                    parsed_manifest.risk_level  # type: ignore[assignment]
                    if parsed_manifest.risk_level in {"R0", "R1", "R2", "R3"}
                    else "R1"
                )
                candidate = PluginCandidate(
                    candidate_id=candidate_id,
                    plugin_id=parsed_manifest.id,
                    name=parsed_manifest.name,
                    version=parsed_manifest.version,
                    manifest_version="1.0",
                    description=parsed_manifest.description,
                    risk_level=safe_risk,
                    status="ready_for_approval",
                    enabled=False,
                    ast_passed=True,
                    tests_passed=True,
                    attempts_used=attempt_num,
                    max_attempts=MAX_REPAIR_ATTEMPTS,
                    used_heavy_brain=use_heavy_brain,
                    code_preview=redact_and_truncate_traceback(
                        bundle.plugin_code,
                        extra_secrets=extra_secrets,
                        max_chars=MAX_CODE_PREVIEW_CHARS,
                    ),
                    test_code_preview=redact_and_truncate_traceback(
                        bundle.test_code,
                        extra_secrets=extra_secrets,
                        max_chars=MAX_CODE_PREVIEW_CHARS,
                    ),
                    manifest=parsed_manifest.model_dump(),
                    attempts=attempts,
                    created_at=created_at,
                    error=None,
                )
                self._persist_candidate(candidate, package_sha256=final_sha)
                self._record_security_event(
                    plugin_id=parsed_manifest.id,
                    risk_level=safe_risk,
                    decision="plugin_factory_candidate_ready",
                    reason=(
                        f"Kandydat '{candidate_id}' ({parsed_manifest.id}) przeszedł AST i testy izolowane "
                        f"w próbie {attempt_num}/{MAX_REPAIR_ATTEMPTS} (sha256={final_sha[:12]}, enabled=false)."
                    ),
                )
                return candidate

            # Failed tests -> pass redacted traceback to next repair attempt.
            previous_feedback = (
                f"Testy w izolowanym podprocesie python -I nie powiodły się (kod wyjścia {returncode}):\n"
                f"{tb_excerpt}"
            )
            last_error = tb_excerpt or "Testy izolowane pluginu nie powiodły się."
            shutil.rmtree(attempt_dir, ignore_errors=True)
            shutil.rmtree(bundle_tmp_dir, ignore_errors=True)

        # All attempts exhausted -> NEVER package any plugin; clean up staging completely.
        self._cleanup_staging(candidate_id)
        safe_risk_fail: Literal["R0", "R1", "R2", "R3"] = (
            last_manifest_dict.get("risk_level")  # type: ignore[assignment]
            if last_manifest_dict.get("risk_level") in {"R0", "R1", "R2", "R3"}
            else "R1"
        )
        failed_candidate = PluginCandidate(
            candidate_id=candidate_id,
            plugin_id=str(last_manifest_dict.get("id") or plugin_id),
            name=str(last_manifest_dict.get("name") or display_name),
            version=str(last_manifest_dict.get("version") or "0.1.0"),
            manifest_version="1.0",
            description=str(last_manifest_dict.get("description") or cleaned_goal[:240]),
            risk_level=safe_risk_fail,
            status="failed",
            enabled=False,
            ast_passed=last_ast_valid,
            tests_passed=False,
            attempts_used=len(attempts),
            max_attempts=MAX_REPAIR_ATTEMPTS,
            used_heavy_brain=use_heavy_brain,
            code_preview=redact_and_truncate_traceback(
                last_code,
                extra_secrets=extra_secrets,
                max_chars=MAX_CODE_PREVIEW_CHARS,
            ),
            test_code_preview=redact_and_truncate_traceback(
                last_test_code,
                extra_secrets=extra_secrets,
                max_chars=MAX_CODE_PREVIEW_CHARS,
            ),
            manifest=last_manifest_dict,
            attempts=attempts,
            created_at=created_at,
            error=redact_and_truncate_traceback(
                last_error or f"Nie udało się wygenerować poprawnego pluginu w {effective_max} próbach.",
                extra_secrets=extra_secrets,
            ),
        )
        self._persist_candidate(failed_candidate)
        self._record_security_event(
            plugin_id=failed_candidate.plugin_id,
            risk_level="R3" if use_heavy_brain else "R2",
            decision="plugin_factory_failed",
            reason=f"Fabryka pluginów zakończyła się niepowodzeniem po {len(attempts)}/{MAX_REPAIR_ATTEMPTS} próbach.",
        )
        return failed_candidate

    def generate_plugin_sync(
        self,
        *,
        goal: str,
        plugin_name: str | None = None,
        use_heavy_brain: bool = False,
        heavy_brain_consent_id: str | None = None,
        max_attempts: int | None = None,
    ) -> PluginCandidate:
        """Synchronous bridge used by ToolRegistry handler (safe from sync or async threads)."""
        coro = self.generate_plugin(
            goal=goal,
            plugin_name=plugin_name,
            use_heavy_brain=use_heavy_brain,
            heavy_brain_consent_id=heavy_brain_consent_id,
            max_attempts=max_attempts,
        )
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def install_candidate(self, candidate_id: str) -> dict[str, Any]:
        """Manually approve & install a staged candidate into PluginManager (re-verifies AST & SHA-256)."""
        with self._lock:
            cand = self.get_candidate(candidate_id)
            if cand.status != "ready_for_approval" or not cand.ast_passed or not cand.tests_passed:
                raise PluginFactoryConflictError(
                    f"Kandydat '{candidate_id}' nie jest gotowy do instalacji (status={cand.status})."
                )

            bundle_dir = self._candidate_bundle_dir(candidate_id)
            if not bundle_dir.is_dir():
                raise PluginFactoryConflictError(
                    f"Brak spakowanego katalogu staging dla kandydata '{candidate_id}'."
                )

            # Re-verify SHA-256 integrity against staged package digest (tamper protection!).
            expected_sha = self._package_hashes.get(candidate_id)
            current_sha = compute_plugin_sha256(bundle_dir)
            if not expected_sha or current_sha != expected_sha:
                self._record_security_event(
                    plugin_id=cand.plugin_id,
                    risk_level="R4",
                    decision="plugin_factory_tampered",
                    reason=f"Wykryto modyfikację plików staging kandydata '{candidate_id}' przed instalacją.",
                )
                raise PluginFactoryConflictError(
                    "Wykryto niezgodność sumy kontrolnej SHA-256 spakowanego kandydata — instalacja zablokowana."
                )

            # Re-verify manifest 1.0 + static AST validation right before copying to plugins_dir.
            manifest, val_report = validate_plugin_directory(bundle_dir)
            if manifest is None or not val_report.passed:
                raise PluginFactoryConflictError(
                    "Ponowna walidacja statyczna AST/manifestu kandydata nie powiodła się."
                )

            plugins_root = self._plugin_manager.plugins_dir.resolve()
            plugins_root.mkdir(parents=True, exist_ok=True)
            target_plugin_id = manifest.id
            dest_dir = (plugins_root / target_plugin_id).resolve()
            if not dest_dir.is_relative_to(plugins_root):
                raise PluginFactoryConflictError("Nieprawidłowa ścieżka docelowa instalacji pluginu.")

            # Avoid silently clobbering an existing plugin with the same ID.
            if dest_dir.exists():
                suffix = uuid.uuid4().hex[:6]
                target_plugin_id = f"{manifest.id[:38]}-{suffix}"
                dest_dir = (plugins_root / target_plugin_id).resolve()
                updated_manifest_data = manifest.model_dump()
                updated_manifest_data["id"] = target_plugin_id
                dest_dir.mkdir(parents=True, exist_ok=False)
                (dest_dir / "manifest.json").write_text(
                    json.dumps(updated_manifest_data, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                shutil.copy2(bundle_dir / manifest.entrypoint, dest_dir / manifest.entrypoint)
            else:
                dest_dir.mkdir(parents=True, exist_ok=False)
                shutil.copy2(bundle_dir / "manifest.json", dest_dir / "manifest.json")
                shutil.copy2(bundle_dir / manifest.entrypoint, dest_dir / manifest.entrypoint)

            # Register into PluginManager: refresh -> validate -> test -> accept (remains enabled=False until toggled).
            try:
                self._plugin_manager.refresh()
                val_rec = self._plugin_manager.validate_plugin(target_plugin_id)
                if val_rec.get("status") == "rejected":
                    raise PluginFactoryConflictError(
                        val_rec.get("last_error") or "Walidacja w PluginManager nie powiodła się."
                    )
                test_rec = self._plugin_manager.test_plugin(target_plugin_id)
                if test_rec.get("status") == "rejected":
                    raise PluginFactoryConflictError(
                        test_rec.get("last_error") or "Testy izolowane w PluginManager nie powiodły się."
                    )
                self._plugin_manager.accept_plugin(target_plugin_id)
            except Exception as exc:
                shutil.rmtree(dest_dir, ignore_errors=True)
                self._plugin_manager.refresh()
                if isinstance(exc, PluginFactoryConflictError):
                    raise
                raise PluginFactoryConflictError(f"Instalacja pluginu nie powiodła się: {exc}") from exc

            installed_cand = cand.model_copy(
                update={
                    "plugin_id": target_plugin_id,
                    "status": "installed",
                    "enabled": False,
                    "error": None,
                }
            )
            self._persist_candidate(installed_cand)
            self._cleanup_staging(candidate_id)
            self._record_security_event(
                plugin_id=target_plugin_id,
                risk_level=installed_cand.risk_level,
                decision="plugin_factory_installed",
                reason=(
                    f"Zainstalowano i zaakceptowano plugin '{target_plugin_id}' z kandydata '{candidate_id}' "
                    "(domyślnie wyłączony do jawnej aktywacji)."
                ),
            )
            return {
                "candidate": installed_cand.model_dump(),
                "installed": True,
                "plugin_id": target_plugin_id,
            }

    def reject_candidate(self, candidate_id: str) -> dict[str, Any]:
        """Reject a candidate and remove all staged temporary files."""
        with self._lock:
            cand = self.get_candidate(candidate_id)
            if cand.status == "installed":
                raise PluginFactoryConflictError(
                    f"Kandydat '{candidate_id}' został już zainstalowany i nie może zostać odrzucony."
                )
            rejected_cand = cand.model_copy(
                update={
                    "status": "rejected",
                    "enabled": False,
                }
            )
            self._persist_candidate(rejected_cand)
            self._cleanup_staging(candidate_id)
            self._record_security_event(
                plugin_id=cand.plugin_id,
                risk_level=cand.risk_level,
                decision="plugin_factory_rejected",
                reason=f"Odrzucono kandydata pluginu '{candidate_id}' i wyczyszczono katalog staging.",
            )
            return {
                "candidate_id": candidate_id,
                "status": "rejected",
            }


# ---------------------------------------------------------------------------
# ToolSpec registration (`plugins.create_skill`, R2 local / R3 Heavy Brain)
# ---------------------------------------------------------------------------


def _factory_tool_available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    if ctx.plugin_factory_generate_provider is None:
        return False, "Moduł Fabryki Pluginów nie jest podłączony w tym kontekście."
    return True, None


def _factory_tool_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, CreateSkillArgs)
    effective_risk = RiskLevel.R3 if args.use_heavy_brain else RiskLevel.R2
    safe_goal = redact_and_truncate_traceback(args.goal, max_chars=180)
    mode_label = "Heavy Brain (Gemini API + zgoda R2)" if args.use_heavy_brain else "Lokalny AI (Ollama)"
    return ScopeAssessment(
        allowed=True,
        scope_path="plugins:factory_staging",
        target_resources=(args.plugin_name or "generated-plugin",),
        expected_effect=(
            f"Wygenerowanie, walidacja AST i testy izolowane (python -I, maks. {MAX_REPAIR_ATTEMPTS} próby) "
            f"kandydata pluginu ({mode_label}) w staging (enabled=False, bez auto-aktywacji)."
        ),
        effective_risk_level=effective_risk,
        reversible_override=(not args.use_heavy_brain),
        sends_data_externally_override=bool(args.use_heavy_brain),
        require_explicit_approval=True,
        action_preview={
            "goal": safe_goal,
            "plugin_name": args.plugin_name or "(auto)",
            "use_heavy_brain": bool(args.use_heavy_brain),
            "max_attempts": MAX_REPAIR_ATTEMPTS,
            "auto_activation": False,
        },
    )


def _factory_tool_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, CreateSkillArgs)
    if ctx.plugin_factory_generate_provider is None:
        raise ToolExecutionError("Fabryka Pluginów nie jest dostępna.")
    try:
        cand = ctx.plugin_factory_generate_provider(
            args.goal,
            args.plugin_name,
            args.use_heavy_brain,
            args.heavy_brain_consent_id,
        )
    except (
        PluginFactoryConsentRequiredError,
        PluginFactoryValidationError,
        PluginFactoryError,
    ) as exc:
        raise ToolExecutionError(str(exc)) from exc
    return {
        "candidate": cand,
        "status": cand.get("status"),
        "candidate_id": cand.get("candidate_id"),
        "plugin_id": cand.get("plugin_id"),
        "enabled": bool(cand.get("enabled", False)),
        "summary": (
            f"Kandydat pluginu '{cand.get('plugin_id')}' ma status '{cand.get('status')}' "
            f"(próby: {cand.get('attempts_used')}/{cand.get('max_attempts')}, enabled=False)."
        ),
    }


def _factory_tool_verifier(
    _args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    cand = output.get("candidate")
    if not isinstance(cand, dict) or not cand.get("candidate_id"):
        return VerificationOutcome(False, "Brak poprawnego rekordu kandydata z Fabryki Pluginów.")
    if cand.get("enabled") is not False:
        return VerificationOutcome(False, "Naruszenie bezpieczeństwa: kandydat nie może być auto-aktywowany!")
    if int(cand.get("attempts_used") or 0) > MAX_REPAIR_ATTEMPTS:
        return VerificationOutcome(False, "Przekroczono twardy limit 3 prób naprawy.")
    return VerificationOutcome(
        True,
        f"Kandydat pluginu '{cand.get('candidate_id')}' zweryfikowany (status={cand.get('status')}, enabled=False).",
    )


def build_plugin_factory_tools() -> tuple[ToolSpec, ...]:
    """Return the Phase 4 Self-Healing Plugin Factory tool (`plugins.create_skill`, R2–R3)."""
    return (
        ToolSpec(
            name="plugins.create_skill",
            title="Fabryka Pluginów (Self-Healing)",
            description=(
                "Generuje nowy plugin Manifest 1.0 z walidacją AST i testami w izolowanym podprocesie "
                "python -I (maks. 3 próby samonaprawy). Zawsze wyłączony (enabled=False) do ręcznej akceptacji."
            ),
            short_description="Tworzy plugin",
            examples=(
                "stwórz plugin",
                "nowe narzędzie",
            ),
            risk_level=RiskLevel.R2,
            args_model=CreateSkillArgs,
            required_capabilities=frozenset({"generate_plugin_candidate"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=45.0,
            scope_validator=_factory_tool_scope,
            handler=_factory_tool_handler,
            verifier=_factory_tool_verifier,
            availability_check=_factory_tool_available,
        ),
    )
