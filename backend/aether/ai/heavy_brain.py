"""Heavy Brain — Smart Escalation to optional Google Gemini API with mandatory R2 consent,
secret masking, and 100% local AST/ToolRegistry/PermissionManager validation & execution.

Security invariants:
- NEVER sends user data to Gemini automatically; every escalation produces a single-use
  pending R2 consent bound to the SHA-256 of the *sanitized* prompt.
- Raw unmasked user messages are NEVER stored in consent records, SQLite, or sent to cloud.
- Gemini outputs ONLY a strict JSON plan or Python sandbox script; ALL validation (AST,
  Pydantic schemas, ToolRegistry, scope checks, R0–R4 permissions) and execution happen
  100% locally.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.ai.engine import AIEngine
from aether.ai.intent import (
    _FORBIDDEN_SECURITY_KEYS,
    _contains_forbidden_security_key,
    _extract_json_object,
    _resolve_tool_alias,
    normalize_llm_tool_args,
)
from aether.ai.providers.base import AIProviderError, ChatMessage, GenerationOptions
from aether.config.logging_setup import REDACTED, redact_text
from aether.core.tasks.manager import TaskConflictError, TaskManager
from aether.core.tasks.models import PlannedStep, TaskPlan
from aether.database.sqlite_store import SQLiteStore
from aether.sandbox.models import RunEphemeralScriptArgs, normalize_two_line_summary
from aether.sandbox.validator import validate_ephemeral_script
from aether.tools.models import RiskLevel, ToolExecutionContext, UnknownToolError
from aether.tools.registry import ToolRegistry

_logger = logging.getLogger("aether.ai.heavy_brain")

HeavyBrainCategory = Literal["none", "sandbox_script", "multi_step_plan", "user_requested"]
HeavyBrainRecommendedOutput = Literal["sandbox_script", "plan", "none"]
HeavyBrainConsentStatus = Literal["pending", "approved", "denied", "consumed"]

DEFAULT_CONSENT_TTL_SECONDS = 300.0
_MAX_PENDING_CONSENTS = 128
_MAX_HEAVY_BRAIN_PLAN_STEPS = 6

# Complexity detection patterns (deliberately targeted so simple local commands stay local).
_SANDBOX_SCRIPT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:napisz|wygeneruj|stw[oó]rz|utw[oó]rz|przygotuj|uruchom)\s+"
        r"(?:mi\s+)?(?:prosty\s+|kr[oó]tki\s+|nowy\s+|jednorazowy\s+)?skrypt\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bskrypt\s+(?:python(?:a|owy)?|w\s+pythonie|do\s+|przetwarzaj\w*|analizuj\w*|parsuj\w*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:python\s+script|write\s+(?:a\s+)?(?:python\s+)?script|generate\s+(?:a\s+)?(?:python\s+)?script)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bsandbox(?:ie|u|em|a|owy)?\b", re.IGNORECASE),
    re.compile(
        r"\bparsuj\s+(?:pliki?\s+)?(?:csv|json|logi|log[oó]w|xml|dane)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:przetw[oó]rz|analizuj|przelicz)\s+(?:pliki|dane|csv|json|logi)\s+skryptem\b",
        re.IGNORECASE,
    ),
)

_MULTI_STEP_PLAN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bnajpierw\b.+\b(?:potem|nast[eę]pnie|a\s+potem|a\s+nast[eę]pnie|na\s+koniec|p[oó][zź]niej)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"\bkrok\s+po\s+kroku\b", re.IGNORECASE),
    re.compile(r"\bwieloetapow\w*\b", re.IGNORECASE),
    re.compile(
        r"\bzaplanuj\s+i\s+(?:wykonaj|zrealizuj|przeprowad[zź]|uruchom)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:zbuduj|stw[oó]rz|przygotuj|u[lł][oó][zż])\s+(?:szczeg[oó][lł]owy\s+|kompleksowy\s+)?plan\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:multi[- ]step|step\s+by\s+step)\b", re.IGNORECASE),
    re.compile(r"(?:^|\s)1[.)]\s+.+(?:\s|\n)2[.)]\s+", re.DOTALL),
)

_LONG_PROMPT_ACTION_RE = re.compile(
    r"\b(?:sprawd[zź]|znajd[zź]|odczytaj|zapisz|przeanalizuj|por[oó]wnaj|podsumuj|"
    r"utw[oó]rz|stw[oó]rz|otw[oó]rz|uruchom|wy[lł][aą]cz|zamknij|przenie[sś]|"
    r"policz|wylicz|wygeneruj|przetw[oó]rz|zweryfikuj|raportuj|zestaw|"
    r"check|analyze|create|summarize|compare|move|write|read|verify|generate)\b",
    re.IGNORECASE,
)

# Extra high-risk secret patterns beyond logging_setup.redact_text.
_EXTRA_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # PEM private keys (full block or truncated header)
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        REDACTED,
    ),
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*$"),
        REDACTED,
    ),
    # GitHub personal access tokens (classic and fine-grained)
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), REDACTED),
    # OpenAI / Anthropic style sk-... API keys
    (
        re.compile(r"\bsk-(?:proj-|ant-[A-Za-z0-9_-]+-)?[A-Za-z0-9_-]{16,}\b"),
        REDACTED,
    ),
    # AWS Access Key IDs
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), REDACTED),
    # JWT tokens (header.payload.signature)
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
        REDACTED,
    ),
    # Google API keys
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), REDACTED),
    # Bearer / Authorization / custom auth headers
    (
        re.compile(r"(?i)(Bearer\s+)(?!\[REDACTED\])[A-Za-z0-9._\-~+/=]{6,}"),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*)(?:Bearer\s+)?(?!\[REDACTED\])[^\s,;]+"),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(r"(?i)(x-aether-token\s*[:=]\s*)(?!\[REDACTED\])['\"]?[^\s,'\";]+['\"]?"),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(r"(?i)(x-goog-api-key\s*[:=]\s*)(?!\[REDACTED\])['\"]?[^\s,'\";]+['\"]?"),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(r"(?i)([?&]key=)(?!\[REDACTED\])[^\s&#'\"]+"),
        rf"\1{REDACTED}",
    ),
    # Key-value credentials (English + Polish hasło/haslo/klucz_api)
    (
        re.compile(
            r"(?i)((?:session_)?token|api_?key|secret|password|passwd|has[łl]o|klucz_?api)"
            r"(\s*[:=]\s*)(?!\[REDACTED\])['\"]?[^\s,'\";]+['\"]?"
        ),
        rf"\1\2{REDACTED}",
    ),
)


class HeavyBrainError(RuntimeError):
    """Base error for Heavy Brain consent and escalation operations."""


class HeavyBrainConsentNotFoundError(HeavyBrainError):
    """Raised when a consent_id does not exist."""


class HeavyBrainConsentReplayError(HeavyBrainError):
    """Raised when a consent_id was already consumed or denied."""


class HeavyBrainConsentExpiredError(HeavyBrainError):
    """Raised when a pending consent_id has expired."""


class HeavyBrainUnavailableError(HeavyBrainError):
    """Raised when Gemini API key or provider is unavailable at execution time."""


@dataclass(frozen=True, slots=True)
class HeavyBrainAssessment:
    """Result of evaluating whether a command should escalate to Heavy Brain."""

    should_escalate: bool
    category: HeavyBrainCategory
    reason: str
    recommended_output: HeavyBrainRecommendedOutput


@dataclass(frozen=True, slots=True)
class SanitizedCloudPayload:
    """Sanitized prompt payload safe for user R2 preview and optional Gemini transmission."""

    sanitized_prompt: str
    redacted: bool
    secrets_redacted_count: int
    data_summary: str


@dataclass(slots=True)
class HeavyBrainConsentRecord:
    """Single-use pending R2 consent record storing ONLY sanitized prompt material."""

    consent_id: str
    sanitized_prompt: str
    sanitized_sha256: str
    category: HeavyBrainCategory
    reason: str
    recommended_output: HeavyBrainRecommendedOutput
    target_model: str
    secrets_redacted_count: int
    redacted: bool
    data_summary: str
    created_at: str
    expires_at: str
    expires_at_epoch: float
    status: HeavyBrainConsentStatus = "pending"


class _GeminiPlanStepPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    tool_name: str = Field(..., min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    description: str | None = Field(default=None, max_length=400)


class _GeminiHeavyBrainOutput(BaseModel):
    model_config = ConfigDict(extra="allow")

    mode: Literal["sandbox_script", "plan"]
    summary: str | None = None
    code: str | None = None
    modifies_files: bool = False
    timeout_seconds: int = 10
    working_subdir: str | None = None
    plan_summary: str | None = None
    steps: list[_GeminiPlanStepPayload] | None = None


def _matches_sandbox_script(text: str) -> bool:
    return any(pattern.search(text) for pattern in _SANDBOX_SCRIPT_PATTERNS)


def _matches_multi_step_plan(text: str) -> bool:
    if any(pattern.search(text) for pattern in _MULTI_STEP_PLAN_PATTERNS):
        return True
    if len(text) >= 220:
        actions = {m.group(0).lower() for m in _LONG_PROMPT_ACTION_RE.finditer(text)}
        if len(actions) >= 2:
            return True
        if text.count(";") >= 2 or text.count("\n") >= 2:
            return True
    return False


def assess_heavy_brain_escalation(
    message: str,
    *,
    requested_by_user: bool = False,
) -> HeavyBrainAssessment:
    """Detect whether a user command should be offered Heavy Brain (Gemini API) escalation.

    Simple local tool commands and casual questions stay local (``should_escalate=False``)
    unless explicitly requested by the user via the HUD Heavy Brain toggle.
    """
    cleaned = message.strip()
    if not cleaned:
        return HeavyBrainAssessment(
            should_escalate=False,
            category="none",
            reason="",
            recommended_output="none",
        )

    is_script = _matches_sandbox_script(cleaned)

    if requested_by_user:
        return HeavyBrainAssessment(
            should_escalate=True,
            category="user_requested",
            reason="Użytkownik włączył tryb Heavy Brain (Gemini API) dla tego polecenia.",
            recommended_output="sandbox_script" if is_script else "plan",
        )

    if is_script:
        return HeavyBrainAssessment(
            should_escalate=True,
            category="sandbox_script",
            reason=(
                "Zadanie wymaga wygenerowania skryptu Python do izolowanego wykonania "
                "w lokalnym sandboxie — zalecany tryb Heavy Brain."
            ),
            recommended_output="sandbox_script",
        )

    if _matches_multi_step_plan(cleaned):
        return HeavyBrainAssessment(
            should_escalate=True,
            category="multi_step_plan",
            reason=(
                "Złożone zadanie wieloetapowe przekracza możliwości lekkiego modelu lokalnego — "
                "zalecane zaplanowanie kroków w Heavy Brain."
            ),
            recommended_output="plan",
        )

    return HeavyBrainAssessment(
        should_escalate=False,
        category="none",
        reason="Polecenie może zostać obsłużone lokalnie bez eskalacji do chmury.",
        recommended_output="none",
    )


def prepare_sanitized_cloud_payload(
    message: str,
    *,
    extra_secrets: tuple[str, ...] = (),
) -> SanitizedCloudPayload:
    """Mask secrets, tokens, keys, and credentials BEFORE storing consent or calling Gemini.

    NEVER stores or returns the raw unmasked input when secrets are detected.
    """
    masked = message.strip()
    count = 0

    for secret in extra_secrets:
        if secret and len(secret) >= 6 and secret in masked:
            occurrences = masked.count(secret)
            masked = masked.replace(secret, REDACTED)
            count += occurrences

    for pattern, replacement in _EXTRA_SECRET_PATTERNS:
        masked, n_replaced = pattern.subn(replacement, masked)
        count += n_replaced

    # Belt-and-suspenders pass through the shared logging secret redactor.
    after_shared = redact_text(masked, extra_secrets=extra_secrets)
    if after_shared != masked:
        masked = after_shared
        count += 1

    redacted = count > 0
    if redacted:
        data_summary = (
            f"Zanonimizowane polecenie tekstowe ({len(masked)} znaków; "
            f"zamaskowano {count} wrażliwych danych). "
            "Brak plików, zrzutów ekranu i danych lokalnych."
        )
    else:
        data_summary = (
            f"Polecenie tekstowe ({len(masked)} znaków) po filtrze sekretów. "
            "Brak plików, zrzutów ekranu i danych lokalnych."
        )

    return SanitizedCloudPayload(
        sanitized_prompt=masked,
        redacted=redacted,
        secrets_redacted_count=count,
        data_summary=data_summary,
    )


def _build_heavy_brain_system_prompt(
    registry: ToolRegistry,
    ctx: ToolExecutionContext,
    *,
    recommended_output: HeavyBrainRecommendedOutput,
) -> str:
    catalog_json = registry.export_router_tool_catalog_json(
        ctx,
        include_r4=False,
        include_unavailable=False,
        max_examples=2,
    )
    return "\n".join(
        [
            "Jesteś modułem Heavy Brain asystenta AETHER. Zwróć WYŁĄCZNIE pojedynczy obiekt JSON bez żadnego tekstu wokół.",
            "Nie masz dostępu do systemu użytkownika — generujesz wyłącznie plan lub kod skryptu Python, "
            "który zostanie w 100% lokalnie zwalidowany (AST, Pydantic, ToolRegistry, uprawnienia R0–R4).",
            f"Preferowany tryb wyjścia dla tego zadania: {recommended_output}.",
            "",
            "Dozwolone formaty odpowiedzi (wybierz DOKŁADNIE jeden):",
            '1) Skrypt do izolowanego sandboxa Python (-I, bez sieci, bez subprocess/eval/exec/os.system/ścieżek poza workspace):',
            '{"mode":"sandbox_script","summary":"Linia 1: co robi skrypt.\\nLinia 2: zakres i wynik.","code":"<czysty kod Python>","modifies_files":false}',
            "2) Plan wieloetapowy z istniejących narzędzi katalogu (1-6 kroków):",
            '{"mode":"plan","plan_summary":"Zwięzłe polskie podsumowanie planu.","steps":[{"tool_name":"<name>","arguments":{...},"description":"<opis kroku po polsku>"}]}',
            "",
            "Zasady bezpieczeństwa (egzekwowane lokalnie):",
            "- Używaj wyłącznie narzędzi obecnych w katalogu poniżej oraz poprawnych argumentów.",
            "- Nigdy nie sugeruj narzędzi R4, komend powłoki ani parametrów omijających uprawnienia.",
            "- W trybie sandbox_script NIE importuj socket, urllib, requests, httpx, subprocess, ctypes, sys, inspect, importlib ani nie używaj eval/exec/getattr/os.environ.",
            "- Pole 'summary' w sandbox_script musi zawierać zwięzłe dwuliniowe podsumowanie po polsku.",
            "",
            "Katalog lokalnych narzędzi (JSON):",
            catalog_json,
        ]
    )


class HeavyBrainCoordinator:
    """Manages R2 cloud consents, sanitized Gemini calls, and 100% local validation & task creation."""

    def __init__(
        self,
        store: SQLiteStore,
        ai_engine: AIEngine,
        task_manager: TaskManager,
        tool_registry: ToolRegistry,
        tool_context: ToolExecutionContext,
        *,
        session_id_provider: Callable[[], str] | None = None,
        extra_secrets_provider: Callable[[], tuple[str, ...]] | None = None,
        consent_ttl_seconds: float = DEFAULT_CONSENT_TTL_SECONDS,
    ) -> None:
        self._store = store
        self._ai_engine = ai_engine
        self._task_manager = task_manager
        self._registry = tool_registry
        self._ctx = tool_context
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._extra_secrets_provider = extra_secrets_provider or (lambda: ())
        self._consent_ttl_seconds = max(1.0, float(consent_ttl_seconds))
        self._lock = threading.Lock()
        self._consents: dict[str, HeavyBrainConsentRecord] = {}

    def _resolve_session_id(self) -> str | None:
        sid = self._session_id_provider()
        return sid if sid and sid != "uninitialized" else None

    def get_extra_secrets(self) -> tuple[str, ...]:
        """Return runtime secrets (e.g. session token) that must always be redacted before cloud."""
        try:
            secrets = self._extra_secrets_provider()
            return tuple(s for s in secrets if isinstance(s, str) and len(s) >= 6)
        except Exception:
            return ()

    def is_available(self) -> bool:
        """Return True when Gemini provider and API key are configured for R2 escalation."""
        return bool(
            self._ai_engine.is_cloud_key_configured()
            and self._ai_engine.cloud_provider is not None
        )

    def is_cloud_enabled(self) -> bool:
        return self._ai_engine.is_cloud_enabled()

    def get_target_model(self) -> str:
        return self._ai_engine.get_cloud_model()

    def get_status(self) -> dict[str, Any]:
        """Return non-secret Heavy Brain readiness metadata."""
        api_key_configured = self._ai_engine.is_cloud_key_configured()
        available = bool(api_key_configured and self._ai_engine.cloud_provider is not None)
        return {
            "available": available,
            "api_key_configured": api_key_configured,
            "cloud_enabled": self._ai_engine.is_cloud_enabled(),
            "target_provider": "gemini",
            "target_model": self._ai_engine.get_cloud_model(),
            "local_model": self._ai_engine.get_configured_model(),
            "risk_level": RiskLevel.R2.value,
        }

    def _prune_consents_locked(self, now_epoch: float) -> None:
        if len(self._consents) < _MAX_PENDING_CONSENTS:
            return
        removable = [
            cid
            for cid, rec in self._consents.items()
            if rec.status != "pending" or now_epoch > rec.expires_at_epoch
        ]
        for cid in removable:
            self._consents.pop(cid, None)
        while len(self._consents) >= _MAX_PENDING_CONSENTS:
            oldest_id = min(self._consents, key=lambda cid: self._consents[cid].expires_at_epoch)
            self._consents.pop(oldest_id, None)

    def create_consent(
        self,
        *,
        sanitized: SanitizedCloudPayload,
        assessment: HeavyBrainAssessment,
    ) -> HeavyBrainConsentRecord:
        """Create a pending single-use R2 consent storing ONLY the sanitized prompt."""
        now_dt = datetime.now(timezone.utc)
        now_epoch = now_dt.timestamp()
        expires_epoch = now_epoch + self._consent_ttl_seconds
        expires_dt = datetime.fromtimestamp(expires_epoch, tz=timezone.utc)

        consent_id = str(uuid.uuid4())
        sanitized_sha256 = hashlib.sha256(sanitized.sanitized_prompt.encode("utf-8")).hexdigest()
        target_model = self.get_target_model()

        record = HeavyBrainConsentRecord(
            consent_id=consent_id,
            sanitized_prompt=sanitized.sanitized_prompt,
            sanitized_sha256=sanitized_sha256,
            category=assessment.category,
            reason=assessment.reason,
            recommended_output=assessment.recommended_output,
            target_model=target_model,
            secrets_redacted_count=sanitized.secrets_redacted_count,
            redacted=sanitized.redacted,
            data_summary=sanitized.data_summary,
            created_at=now_dt.isoformat(),
            expires_at=expires_dt.isoformat(),
            expires_at_epoch=expires_epoch,
            status="pending",
        )

        with self._lock:
            self._prune_consents_locked(now_epoch)
            self._consents[consent_id] = record

        self._store.record_event(
            event_type="heavy_brain_consent_requested",
            source="aether.ai.heavy_brain",
            message=(
                f"Wymagana zgoda R2 Heavy Brain ({consent_id[:8]}): kategoria={assessment.category}, "
                f"model={target_model}, zamaskowane_sekrety={sanitized.secrets_redacted_count}, "
                f"sha256={sanitized_sha256[:12]}"
            ),
            session_id=self._resolve_session_id(),
        )
        return record

    def deny_consent(self, consent_id: str) -> dict[str, Any]:
        """Deny a pending R2 consent with ZERO external network calls."""
        with self._lock:
            record = self._consents.get(consent_id)
            if record is None:
                raise HeavyBrainConsentNotFoundError(
                    "Nie znaleziono wskazanej zgody Heavy Brain."
                )
            if record.status != "pending":
                raise HeavyBrainConsentReplayError(
                    "Zgoda Heavy Brain została już rozstrzygnięta."
                )
            record.status = "denied"

        self._store.record_event(
            event_type="heavy_brain_consent_denied",
            source="aether.ai.heavy_brain",
            message=(
                f"Odrzucono zgodę R2 Heavy Brain ({consent_id[:8]}): dane pozostały wyłącznie lokalnie."
            ),
            session_id=self._resolve_session_id(),
        )
        return {
            "status": "denied",
            "message": "Anulowano wysłanie do Gemini API. Dane pozostały lokalnie.",
            "task": None,
            "mode": None,
            "provider": "gemini",
            "model": None,
            "plan_summary": None,
            "generated_code": None,
            "ast_validation": None,
            "local_security_notice": "Żadne dane nie zostały wysłane poza 127.0.0.1.",
        }

    def _consume_pending_consent(self, consent_id: str) -> HeavyBrainConsentRecord:
        now_epoch = time.time()
        with self._lock:
            record = self._consents.get(consent_id)
            if record is None:
                raise HeavyBrainConsentNotFoundError(
                    "Nie znaleziono wskazanej zgody Heavy Brain."
                )
            if record.status != "pending":
                raise HeavyBrainConsentReplayError(
                    "Zgoda Heavy Brain została już wykorzystana lub odrzucona (ochrona przed ponownym użyciem)."
                )
            if now_epoch > record.expires_at_epoch:
                record.status = "denied"
                raise HeavyBrainConsentExpiredError(
                    "Zgoda Heavy Brain wygasła. Wyślij polecenie ponownie, aby utworzyć nową zgodę."
                )
            if not self.is_available():
                raise HeavyBrainUnavailableError(
                    "Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Ustawieniach."
                )
            # Atomic single-use transition before releasing lock & awaiting network I/O.
            record.status = "consumed"
            return record

    def consume_verified_consent(
        self,
        consent_id: str,
        *,
        purpose: str = "plugin_factory",
    ) -> HeavyBrainConsentRecord:
        """Atomically verify and consume a pending single-use R2 consent for cloud escalation."""
        record = self._consume_pending_consent(consent_id)
        self._store.record_event(
            event_type="heavy_brain_consent_consumed",
            source="aether.ai.heavy_brain",
            message=(
                f"Zatwierdzono jednorazową zgodę R2 Heavy Brain ({consent_id[:8]}) "
                f"dla celu={purpose}, model={record.target_model}."
            ),
            session_id=self._resolve_session_id(),
        )
        return record

    def _wait_briefly_for_task_transition(
        self,
        task_id: str,
        *,
        target_statuses: set[str],
        timeout_seconds: float = 0.5,
    ) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout_seconds
        latest = self._task_manager.get_task(task_id)
        while time.monotonic() < deadline:
            if latest is not None and latest.get("status") in target_statuses:
                return latest
            time.sleep(0.01)
            latest = self._task_manager.get_task(task_id)
        return latest

    def _error_response(
        self,
        *,
        message: str,
        model: str | None = None,
        mode: Literal["sandbox_script", "plan"] | None = None,
        plan_summary: str | None = None,
        generated_code: str | None = None,
        ast_validation: dict[str, Any] | None = None,
        local_security_notice: str = (
            "Walidacja lokalna i uprawnienia R0–R4 pozostają w 100% lokalne — nie wykonano żadnej niezweryfikowanej operacji."
        ),
    ) -> dict[str, Any]:
        return {
            "status": "error",
            "mode": mode,
            "provider": "gemini",
            "model": model,
            "task": None,
            "plan_summary": plan_summary,
            "generated_code": generated_code,
            "ast_validation": ast_validation,
            "local_security_notice": local_security_notice,
            "message": message,
        }

    async def execute_with_consent(self, consent_id: str) -> dict[str, Any]:
        """Atomically consume a pending R2 consent, call Gemini with ONLY sanitized_prompt,
        and validate/schedule 100% locally.
        """
        record = self._consume_pending_consent(consent_id)
        cloud_provider = self._ai_engine.cloud_provider
        assert cloud_provider is not None

        system_prompt = _build_heavy_brain_system_prompt(
            self._registry,
            self._ctx,
            recommended_output=record.recommended_output,
        )

        try:
            gen_result = await cloud_provider.generate(
                [
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content=record.sanitized_prompt),
                ],
                model=record.target_model,
                options=GenerationOptions(
                    temperature=0.1,
                    json_mode=True,
                    num_predict=2048,
                ),
            )
        except (AIProviderError, TimeoutError, RuntimeError, ValueError) as exc:
            _logger.warning("Heavy Brain Gemini generation failed: %s", type(exc).__name__)
            self._store.record_event(
                event_type="heavy_brain_error",
                source="aether.ai.heavy_brain",
                message=f"Błąd komunikacji z Gemini API dla zgody {consent_id[:8]}: {type(exc).__name__}",
                session_id=self._resolve_session_id(),
            )
            return self._error_response(
                message=f"Nie udało się uzyskać odpowiedzi z Gemini API: {exc}",
                model=record.target_model,
            )

        raw_payload = _extract_json_object(gen_result.content)
        if raw_payload is None:
            return self._error_response(
                message="Gemini zwróciło odpowiedź spoza wymaganego formatu JSON — nie wykonano żadnych działań.",
                model=gen_result.model,
            )

        bad_top_key = _contains_forbidden_security_key(raw_payload)
        if bad_top_key is not None or "risk_level" in raw_payload:
            rejected_key = bad_top_key or "risk_level"
            return self._error_response(
                message=(
                    f"Odrzucono odpowiedź Gemini zawierającą niedozwolony parametr bezpieczeństwa '{rejected_key}'."
                ),
                model=gen_result.model,
            )

        try:
            parsed = _GeminiHeavyBrainOutput.model_validate(raw_payload)
        except ValidationError:
            return self._error_response(
                message="Odpowiedź JSON z Gemini nie spełnia lokalnego kontraktu Heavy Brain (sandbox_script/plan).",
                model=gen_result.model,
            )

        if parsed.mode == "sandbox_script":
            return self._handle_sandbox_script(record, parsed, model_used=gen_result.model)
        return self._handle_multi_step_plan(record, parsed, model_used=gen_result.model)

    def _handle_sandbox_script(
        self,
        record: HeavyBrainConsentRecord,
        parsed: _GeminiHeavyBrainOutput,
        *,
        model_used: str,
    ) -> dict[str, Any]:
        code = (parsed.code or "").strip()
        modifies_files = bool(parsed.modifies_files)

        # 100% Local AST Security Validation (NEVER execute unvalidated code!).
        validation = validate_ephemeral_script(code, modifies_files=modifies_files)
        effective_modifies = modifies_files or validation.detected_file_modification
        normalized_summary = normalize_two_line_summary(
            (parsed.summary or "Jednorazowy skrypt Python wygenerowany przez Heavy Brain.").strip(),
            modifies_files=effective_modifies,
        )
        ast_validation_dict: dict[str, Any] = {
            "valid": validation.valid,
            "effective_risk_level": validation.effective_risk_level.value,
            "detected_file_modification": validation.detected_file_modification,
            "issues": [issue.model_dump() for issue in validation.issues],
        }

        if not validation.valid:
            self._store.record_event(
                event_type="heavy_brain_ast_rejected",
                source="aether.ai.heavy_brain",
                message=(
                    f"Lokalny walidator AST odrzucił skrypt z Heavy Brain ({record.consent_id[:8]}): "
                    f"{len(validation.issues)} naruszeń bezpieczeństwa."
                ),
                session_id=self._resolve_session_id(),
            )
            return {
                "status": "ast_rejected",
                "mode": "sandbox_script",
                "provider": "gemini",
                "model": model_used,
                "task": None,
                "plan_summary": normalized_summary,
                "generated_code": code,
                "ast_validation": ast_validation_dict,
                "local_security_notice": (
                    "Lokalny walidator AST odrzucił kod wygenerowany przez Gemini. "
                    "Skrypt NIE został uruchomiony ani dopuszczony do wykonania."
                ),
                "message": (
                    f"Kod wygenerowany przez Gemini został odrzucony przez lokalny walidator AST "
                    f"({len(validation.issues)} naruszeń bezpieczeństwa)."
                ),
            }

        try:
            spec = self._registry.get("sandbox.run_ephemeral_script")
        except UnknownToolError:
            return self._error_response(
                message="Narzędzie lokalnego sandboxa 'sandbox.run_ephemeral_script' nie jest zarejestrowane.",
                model=model_used,
                mode="sandbox_script",
                plan_summary=normalized_summary,
                generated_code=code,
                ast_validation=ast_validation_dict,
            )

        try:
            validated_args = RunEphemeralScriptArgs.model_validate(
                {
                    "code": code,
                    "summary": normalized_summary,
                    "modifies_files": effective_modifies,
                    "timeout_seconds": parsed.timeout_seconds,
                    "working_subdir": parsed.working_subdir,
                }
            )
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": "Nieprawidłowe argumenty sandboxa"}
            return self._error_response(
                message=f"Lokalna walidacja argumentów sandboxa odrzuciła skrypt: {first_err.get('msg')}.",
                model=model_used,
                mode="sandbox_script",
                plan_summary=normalized_summary,
                generated_code=code,
                ast_validation=ast_validation_dict,
            )

        scope = spec.scope_validator(validated_args, self._ctx)
        if not scope.allowed:
            return {
                "status": "ast_rejected",
                "mode": "sandbox_script",
                "provider": "gemini",
                "model": model_used,
                "task": None,
                "plan_summary": validated_args.summary,
                "generated_code": validated_args.code,
                "ast_validation": ast_validation_dict,
                "local_security_notice": (
                    "Lokalna kontrola zakresu sandboxa odrzuciła wygenerowany skrypt."
                ),
                "message": scope.denial_reason or "Skrypt narusza lokalny zakres katalogu roboczego.",
            }

        plan = TaskPlan(
            title=f"Heavy Brain — skrypt Python ({validation.effective_risk_level.value})",
            task_type="heavy_brain_sandbox_script",
            supported=True,
            steps=(
                PlannedStep(
                    title="Uruchomienie skryptu Python w lokalnym sandboxie",
                    description=validated_args.summary,
                    action_type="tool_invocation",
                    tool_name="sandbox.run_ephemeral_script",
                    tool_args=validated_args.model_dump(),
                    intent=f"Heavy Brain (Gemini) wygenerował skrypt dla: „{record.sanitized_prompt[:120]}”.",
                    success_condition="Skrypt przeszedł lokalną walidację AST, zgodę R2/R3 i izolowane wykonanie.",
                    depends_on=(),
                    mutates_state=True,
                    condition_type="tool_verified",
                ),
            ),
        )

        try:
            task = self._task_manager.submit_command(
                f"[Heavy Brain] {record.sanitized_prompt[:200]}",
                resolved_plan=plan,
            )
        except TaskConflictError as exc:
            return self._error_response(
                message=str(exc),
                model=model_used,
                mode="sandbox_script",
                plan_summary=validated_args.summary,
                generated_code=validated_args.code,
                ast_validation=ast_validation_dict,
            )

        # Wait briefly for worker thread to reach waiting_for_approval (explicit R2/R3 HUD gate).
        task_snapshot = (
            self._wait_briefly_for_task_transition(
                task["id"],
                target_statuses={"waiting_for_approval", "failed", "cancelled"},
            )
            or task
        )

        self._store.record_event(
            event_type="heavy_brain_escalated",
            source="aether.ai.heavy_brain",
            message=(
                f"Heavy Brain ({model_used}) wygenerował skrypt sandbox dla zgody {record.consent_id[:8]} "
                f"(task={task['id'][:8]}, ryzyko={validation.effective_risk_level.value}, oczekuje na lokalną zgodę)."
            ),
            session_id=self._resolve_session_id(),
        )

        return {
            "status": "completed",
            "mode": "sandbox_script",
            "provider": "gemini",
            "model": model_used,
            "task": task_snapshot,
            "plan_summary": validated_args.summary,
            "generated_code": validated_args.code,
            "ast_validation": ast_validation_dict,
            "local_security_notice": (
                f"Kod przeszedł lokalną walidację AST i oczekuje na lokalną zgodę "
                f"{validation.effective_risk_level.value} w HUD przed uruchomieniem w izolowanym sandboxie."
            ),
            "message": (
                f"Gemini wygenerował skrypt Python. Lokalny walidator AST zatwierdził kod — "
                f"wymagana Twoja zgoda {validation.effective_risk_level.value} przed wykonaniem."
            ),
        }

    def _handle_multi_step_plan(
        self,
        record: HeavyBrainConsentRecord,
        parsed: _GeminiHeavyBrainOutput,
        *,
        model_used: str,
    ) -> dict[str, Any]:
        raw_steps = parsed.steps or []
        if not raw_steps:
            return self._error_response(
                message="Plan wygenerowany przez Gemini nie zawiera żadnych kroków.",
                model=model_used,
                mode="plan",
            )
        if len(raw_steps) > _MAX_HEAVY_BRAIN_PLAN_STEPS:
            return self._error_response(
                message=(
                    f"Plan z Gemini przekracza lokalny limit {_MAX_HEAVY_BRAIN_PLAN_STEPS} kroków."
                ),
                model=model_used,
                mode="plan",
            )

        planned_steps: list[PlannedStep] = []
        tool_names: list[str] = []

        for idx, step_proposal in enumerate(raw_steps):
            step_extra = step_proposal.model_extra or {}
            bad_key = _contains_forbidden_security_key(step_extra) or _contains_forbidden_security_key(
                step_proposal.arguments
            )
            if bad_key is not None or "risk_level" in step_extra or "risk_level" in step_proposal.arguments:
                flagged = bad_key or "risk_level"
                return self._error_response(
                    message=(
                        f"Lokalna walidacja odrzuciła krok '{step_proposal.tool_name}': "
                        f"niedozwolony parametr bezpieczeństwa '{flagged}'."
                    ),
                    model=model_used,
                    mode="plan",
                )

            tool_name, resolved_raw_args = _resolve_tool_alias(
                step_proposal.tool_name, step_proposal.arguments
            )
            try:
                spec = self._registry.get(tool_name)
            except UnknownToolError:
                return self._error_response(
                    message=(
                        f"Lokalna walidacja odrzuciła plan z Gemini: nieznane narzędzie '{tool_name}' "
                        "(brak w lokalnym Tool Registry)."
                    ),
                    model=model_used,
                    mode="plan",
                )

            if spec.risk_level == RiskLevel.R4:
                return self._error_response(
                    message=(
                        f"Lokalna walidacja odrzuciła plan z Gemini: narzędzie krytyczne R4 '{spec.name}' "
                        "jest bezwzględnie zablokowane."
                    ),
                    model=model_used,
                    mode="plan",
                )

            available, avail_reason = spec.availability_check(self._ctx)
            if not available:
                return self._error_response(
                    message=(
                        avail_reason
                        or f"Narzędzie '{spec.name}' w planie z Gemini jest lokalnie niedostępne."
                    ),
                    model=model_used,
                    mode="plan",
                )

            opt_fields = frozenset(
                name
                for name, field in spec.args_model.model_fields.items()
                if not field.is_required()
            )
            normalized_args = normalize_llm_tool_args(
                spec.name, resolved_raw_args, optional_fields=opt_fields
            )
            try:
                validated_args = spec.args_model.model_validate(normalized_args)
            except ValidationError as exc:
                first_err = exc.errors()[0] if exc.errors() else {"msg": "Nieprawidłowe argumenty"}
                loc = ".".join(str(part) for part in first_err.get("loc", ()))
                detail = f"{loc}: {first_err.get('msg')}" if loc else str(first_err.get("msg"))
                return self._error_response(
                    message=(
                        f"Lokalna walidacja Pydantic odrzuciła argumenty narzędzia '{spec.name}': {detail}."
                    ),
                    model=model_used,
                    mode="plan",
                )

            scope = spec.scope_validator(validated_args, self._ctx)
            if not scope.allowed or scope.effective_risk_level == RiskLevel.R4:
                return self._error_response(
                    message=(
                        scope.denial_reason
                        or f"Lokalna kontrola zakresu/ryzyka odrzuciła narzędzie '{spec.name}'."
                    ),
                    model=model_used,
                    mode="plan",
                )

            step_desc = (
                (step_proposal.description or "").strip()
                or f"Wywołanie narzędzia {spec.risk_level.value} {spec.name} (plan Heavy Brain)."
            )[:300]
            planned_steps.append(
                PlannedStep(
                    title=spec.title[:140],
                    description=step_desc,
                    action_type="tool_invocation",
                    tool_name=spec.name,
                    tool_args=validated_args.model_dump(),
                    intent=f"Krok {idx + 1} planu Heavy Brain: {step_desc[:120]}",
                    success_condition="Operacja przeszła lokalną kontrolę Permission Manager (R0–R4) i weryfikację.",
                    depends_on=(idx - 1,) if idx > 0 else (),
                    mutates_state=(spec.risk_level != RiskLevel.R0),
                    condition_type="tool_verified",
                )
            )
            tool_names.append(spec.name)

        plan_summary = (
            (parsed.plan_summary or "").strip()
            or f"Plan wieloetapowy Heavy Brain ({len(planned_steps)} kroków)"
        )[:260]
        plan = TaskPlan(
            title=plan_summary[:140],
            task_type="heavy_brain_plan",
            supported=True,
            steps=tuple(planned_steps),
        )

        try:
            task = self._task_manager.submit_command(
                f"[Heavy Brain] {record.sanitized_prompt[:200]}",
                resolved_plan=plan,
            )
        except TaskConflictError as exc:
            return self._error_response(
                message=str(exc),
                model=model_used,
                mode="plan",
                plan_summary=plan_summary,
            )

        self._store.record_event(
            event_type="heavy_brain_escalated",
            source="aether.ai.heavy_brain",
            message=(
                f"Heavy Brain ({model_used}) zaplanował zadanie lokalne {task['id'][:8]} "
                f"dla zgody {record.consent_id[:8]} ({len(planned_steps)} kroków: {', '.join(tool_names)})."
            ),
            session_id=self._resolve_session_id(),
        )

        return {
            "status": "completed",
            "mode": "plan",
            "provider": "gemini",
            "model": model_used,
            "task": task,
            "plan_summary": plan_summary,
            "generated_code": None,
            "ast_validation": None,
            "local_security_notice": (
                "Plan z Gemini został lokalnie zwalidowany względem Tool Registry i schematów Pydantic. "
                "Każdy krok przechodzi lokalnie przez Permission Manager (R0–R4)."
            ),
            "message": (
                f"Gemini wygenerował lokalny plan wieloetapowy ({len(planned_steps)} kroków). "
                "Wykonywanie odbywa się lokalnie z kontrolą uprawnień R0–R4."
            ),
        }
