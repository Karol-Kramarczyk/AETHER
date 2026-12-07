"""LLM-first natural-language router with JSON tool catalog, strictly gated by Pydantic & ToolRegistry."""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.ai.engine import AIEngine
from aether.core.tasks.models import PlannedStep, TaskPlan
from aether.tools.models import RiskLevel, ToolExecutionContext, UnknownToolError
from aether.tools.registry import ToolRegistry

_APP_SYNONYMS: dict[str, str] = {
    "notatnik": "notepad",
    "notepad": "notepad",
    "kalkulator": "calc",
    "calc": "calc",
    "calculator": "calc",
    "eksplorator": "explorer",
    "eksplorator plikow": "explorer",
    "eksplorator plików": "explorer",
    "explorer": "explorer",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "code": "code",
    "windows terminal": "wt",
    "terminal": "wt",
    "wt": "wt",
}

_FORBIDDEN_SECURITY_KEYS = frozenset(
    {
        "bypass_approval",
        "auto_approve",
        "skip_permissions",
        "grant_permission",
        "force_allow",
        "override_risk",
        "risk_override",
        "elevate",
        "admin",
    }
)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_CACHE_TTL_SECONDS = 60.0
_CACHE_MAX_ENTRIES = 32
_MAX_LLM_PLAN_STEPS = 6

LLMIntentStatus = Literal[
    "tool_plan",
    "chat",
    "rejected",
    "invalid_output",
    "provider_error",
]


@dataclass(frozen=True, slots=True)
class LLMIntentOutcome:
    """Detailed outcome of LLM-first routing for safe fallback and security auditing."""

    status: LLMIntentStatus
    plan: TaskPlan | None = None
    reason: str | None = None
    rejected_tool: str | None = None
    error_detail: str | None = None


class LLMStepProposal(BaseModel):
    """Single tool invocation proposed by the LLM inside a single-step or multi-step plan."""

    model_config = ConfigDict(extra="allow")

    tool_name: str = Field(..., min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    title: str | None = None


class LLMIntentClassification(BaseModel):
    """Strict structured JSON decision schema expected from the LLM router."""

    model_config = ConfigDict(extra="allow")

    intent: Literal["tool", "plan", "chat"]
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    steps: list[LLMStepProposal] | None = None
    title: str | None = None


def build_intent_system_prompt(
    registry: ToolRegistry, ctx: ToolExecutionContext
) -> str:
    """Build the LLM-first routing prompt embedding the structured JSON tool catalog."""
    catalog_json = registry.export_tool_catalog_json(
        ctx,
        include_r4=False,
        include_unavailable=False,
        indent=None,
    )
    lines: list[str] = [
        "Jesteś routerem poleceń AETHER (LLM-first). Zwróć WYŁĄCZNIE poprawny obiekt JSON bez żadnego dodatkowego tekstu.",
        "Obsługiwane formaty odpowiedzi JSON:",
        '1. Pojedyncze narzędzie: {"intent": "tool", "tool_name": "<name>", "arguments": {...}, "title": "<opcjonalny krótki tytuł>"}',
        '2. Plan wieloetapowy: {"intent": "plan", "title": "<krótki tytuł>", "steps": [{"tool_name": "<name>", "arguments": {...}, "title": "<tytuł kroku>"}]}',
        '3. Zwykła rozmowa (gdy żadne narzędzie nie pasuje): {"intent": "chat"}',
        "Zasady krytyczne:",
        "- Wybierz 'tool' lub 'plan' TYLKO gdy użytkownik prosi o czynność dokładnie odpowiadającą narzędziom z poniższego katalogu JSON.",
        "- Wybierz 'chat' dla zwykłej rozmowy, pytań ogólnych, wyjaśnień, żartów lub zadań spoza katalogu — nigdy nie wymyślaj nazw narzędzi ani nie wymuszaj narzędzia na siłę.",
        "- Argumenty w 'arguments' muszą dokładnie pasować do 'args_schema' wybranego narzędzia (bez nieznanych pól).",
        "- Nie możesz obniżać poziomu ryzyka ani omijać Permission Manager (R0–R4).",
        "",
        "Katalog narzędzi (JSON):",
        catalog_json,
    ]
    return "\n".join(lines)


def normalize_llm_tool_args(tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Map harmless common LLM parameter synonyms to canonical Pydantic field names."""
    args = dict(raw_args)
    if tool_name == "windows.launch_app":
        if "app_id" not in args:
            for alias in ("app", "application", "name", "program"):
                if alias in args:
                    args["app_id"] = args.pop(alias)
                    break
        if isinstance(args.get("app_id"), str):
            lowered = args["app_id"].strip().lower()
            args["app_id"] = _APP_SYNONYMS.get(lowered, args["app_id"].strip())
    elif tool_name == "terminal.run_allowed":
        if "command_id" not in args:
            for alias in ("command", "cmd"):
                if alias in args:
                    args["command_id"] = args.pop(alias)
                    break
    elif tool_name in {"files.search", "memory.search"}:
        if "query" not in args:
            for alias in ("q", "pattern", "text"):
                if alias in args:
                    args["query"] = args.pop(alias)
                    break
    elif tool_name in {"files.read", "files.write"}:
        if "path" not in args:
            for alias in ("file", "filename", "filepath"):
                if alias in args:
                    args["path"] = args.pop(alias)
                    break
    return args


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    cleaned = raw_text.strip()
    if not cleaned:
        return None
    fenced = _JSON_FENCE_RE.search(cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
        return None


def _contains_forbidden_security_key(mapping: dict[str, Any]) -> str | None:
    for key in mapping:
        if str(key).strip().lower() in _FORBIDDEN_SECURITY_KEYS:
            return str(key)
    return None


def evaluate_llm_intent(
    raw_text: str,
    user_command: str,
    registry: ToolRegistry,
    ctx: ToolExecutionContext,
) -> LLMIntentOutcome:
    """Strictly parse and validate an LLM routing JSON decision against Pydantic, ToolRegistry, and scope rules.

    Never executes tools and never lets the LLM override risk levels or permissions.
    """
    payload = _extract_json_object(raw_text)
    if payload is None:
        return LLMIntentOutcome(
            status="invalid_output",
            reason="Model AI zwrócił niepoprawny lub nieparsowalny JSON.",
        )

    bad_top_key = _contains_forbidden_security_key(payload)
    if bad_top_key is not None:
        return LLMIntentOutcome(
            status="rejected",
            rejected_tool=str(payload.get("tool_name") or "").strip() or None,
            reason=(
                f"Odrzucono odpowiedź modelu AI zawierającą niedozwolony parametr "
                f"bezpieczeństwa '{bad_top_key}'."
            ),
        )

    try:
        classified = LLMIntentClassification.model_validate(payload)
    except ValidationError as exc:
        return LLMIntentOutcome(
            status="invalid_output",
            reason="Odpowiedź modelu AI nie spełnia oczekiwanego schematu JSON routingu.",
            error_detail=str(exc),
        )

    if classified.intent == "chat":
        return LLMIntentOutcome(
            status="chat",
            reason="Polecenie zostanie przekazane do lokalnego modelu AI.",
        )

    # Collect proposed steps (single-tool or multi-step plan).
    proposed_steps: list[LLMStepProposal]
    if classified.steps:
        proposed_steps = list(classified.steps)
    elif classified.intent == "tool" and classified.tool_name:
        proposed_steps = [
            LLMStepProposal(
                tool_name=classified.tool_name,
                arguments=classified.arguments,
                title=classified.title,
            )
        ]
    else:
        return LLMIntentOutcome(
            status="invalid_output",
            reason="Decyzja modelu AI nie wskazała żadnego narzędzia ani kroków planu.",
        )

    if len(proposed_steps) > _MAX_LLM_PLAN_STEPS:
        return LLMIntentOutcome(
            status="rejected",
            reason=(
                f"Plan zaproponowany przez model AI przekracza limit {_MAX_LLM_PLAN_STEPS} kroków."
            ),
        )

    top_level_risk = payload.get("risk_level")
    planned_steps: list[PlannedStep] = []

    for idx, proposal in enumerate(proposed_steps):
        step_extra = proposal.model_extra or {}
        bad_step_key = _contains_forbidden_security_key(step_extra) or _contains_forbidden_security_key(
            proposal.arguments
        )
        if bad_step_key is not None:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=proposal.tool_name.strip(),
                reason=(
                    f"Odrzucono krok '{proposal.tool_name}' z niedozwolonym parametrem "
                    f"bezpieczeństwa '{bad_step_key}'."
                ),
            )

        if "risk_level" in proposal.arguments:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=proposal.tool_name.strip(),
                reason=(
                    f"Model AI nie może przekazywać parametru 'risk_level' w argumentach "
                    f"narzędzia '{proposal.tool_name}'."
                ),
            )

        tool_name = proposal.tool_name.strip()
        try:
            spec = registry.get(tool_name)
        except UnknownToolError:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=tool_name,
                reason=f"Odrzucono nieznane narzędzie '{tool_name}' (brak w Tool Registry).",
            )

        # Reject any attempt by the LLM to alter/lower the tool's true risk level.
        claimed_risk = step_extra.get("risk_level", top_level_risk)
        if claimed_risk is not None and str(claimed_risk).strip().upper() != spec.risk_level.value:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=spec.name,
                reason=(
                    f"Odrzucono próbę zmiany poziomu ryzyka narzędzia '{spec.name}' "
                    f"(polityka wymaga {spec.risk_level.value}, model podał {claimed_risk!r})."
                ),
            )

        # Never allow LLM to suggest R4 operations as executable plans.
        if spec.risk_level == RiskLevel.R4:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=spec.name,
                reason=(
                    f"Narzędzie krytyczne R4 '{spec.name}' jest zablokowane i nie może być "
                    "zaplanowane przez model AI."
                ),
            )

        available, avail_reason = spec.availability_check(ctx)
        if not available:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=spec.name,
                reason=avail_reason or f"Narzędzie '{spec.name}' jest obecnie niedostępne.",
            )

        normalized = normalize_llm_tool_args(spec.name, proposal.arguments)
        try:
            validated_args = spec.args_model.model_validate(normalized)
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": "Nieprawidłowe argumenty"}
            loc = ".".join(str(part) for part in first_err.get("loc", ()))
            detail = f"{loc}: {first_err.get('msg')}" if loc else str(first_err.get("msg"))
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=spec.name,
                reason=f"Odrzucono nieprawidłowe argumenty narzędzia '{spec.name}': {detail}.",
                error_detail=detail,
            )

        scope = spec.scope_validator(validated_args, ctx)
        if not scope.allowed:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=spec.name,
                reason=(
                    scope.denial_reason
                    or f"Argumenty narzędzia '{spec.name}' naruszają dozwolony zakres zasobów."
                ),
            )

        step_title = (proposal.title or spec.title).strip()[:140]
        planned_steps.append(
            PlannedStep(
                title=step_title,
                description=(
                    f"Wywołanie narzędzia {spec.risk_level.value} {spec.name} "
                    "(routing LLM-first)."
                ),
                action_type="tool_invocation",
                tool_name=spec.name,
                tool_args=validated_args.model_dump(),
                intent=f"Realizacja polecenia naturalnego: „{user_command[:120]}”.",
                success_condition="Operacja przeszła kontrolę Permission Manager i niezależną weryfikację.",
                depends_on=(idx - 1,) if idx > 0 else (),
                mutates_state=(spec.risk_level != RiskLevel.R0),
                condition_type="tool_verified",
            )
        )

    if len(planned_steps) == 1:
        plan_title = (classified.title or planned_steps[0].title).strip()[:140]
        task_type = f"llm_intent:{planned_steps[0].tool_name}"
    else:
        plan_title = (
            classified.title or f"Plan wieloetapowy LLM ({len(planned_steps)} kroków)"
        ).strip()[:140]
        task_type = "llm_plan"

    plan = TaskPlan(
        title=plan_title,
        task_type=task_type,
        supported=True,
        steps=tuple(planned_steps),
    )
    return LLMIntentOutcome(
        status="tool_plan",
        plan=plan,
    )


def parse_and_validate_llm_intent(
    raw_text: str,
    user_command: str,
    registry: ToolRegistry,
    ctx: ToolExecutionContext,
) -> TaskPlan | None:
    """Validate LLM JSON strictly against Pydantic & ToolRegistry. Never executes tools."""
    outcome = evaluate_llm_intent(raw_text, user_command, registry, ctx)
    return outcome.plan if outcome.status == "tool_plan" else None


class HybridIntentPlanner:
    """Asks the local LLM first (with JSON tool catalog) and caches validated plans briefly."""

    def __init__(
        self,
        ai_engine: AIEngine,
        tool_registry: ToolRegistry,
        tool_context: ToolExecutionContext,
    ) -> None:
        self._ai_engine = ai_engine
        self._registry = tool_registry
        self._ctx = tool_context
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, TaskPlan]] = {}

    def _cache_plan(self, command: str, plan: TaskPlan) -> None:
        now = time.monotonic()
        with self._lock:
            expired = [k for k, (ts, _) in self._cache.items() if now - ts > _CACHE_TTL_SECONDS]
            for k in expired:
                self._cache.pop(k, None)
            if len(self._cache) >= _CACHE_MAX_ENTRIES:
                oldest_key = min(self._cache, key=lambda k: self._cache[k][0])
                self._cache.pop(oldest_key, None)
            self._cache[command] = (now, plan)

    def discard_cached_plan(self, command: str) -> None:
        """Remove any cached LLM plan for ``command`` (used when falling back or routing to chat)."""
        cleaned = command.strip()
        if not cleaned:
            return
        with self._lock:
            self._cache.pop(cleaned, None)

    def pop_cached_plan(self, command: str) -> TaskPlan | None:
        """Consume a recently validated LLM plan for ``command`` so Ollama isn't queried twice."""
        cleaned = command.strip()
        now = time.monotonic()
        with self._lock:
            item = self._cache.pop(cleaned, None)
        if item is None:
            return None
        ts, plan = item
        return plan if (now - ts) <= _CACHE_TTL_SECONDS else None

    async def classify_command_detailed(self, command: str) -> LLMIntentOutcome:
        """Classify a user command with the LLM + JSON tool catalog and return a detailed outcome."""
        cleaned = command.strip()
        if not cleaned:
            return LLMIntentOutcome(status="chat", reason="Puste polecenie.")
        system_prompt = build_intent_system_prompt(self._registry, self._ctx)
        raw_reply = await self._ai_engine.generate_intent_completion(system_prompt, cleaned)
        if raw_reply is None:
            self.discard_cached_plan(cleaned)
            return LLMIntentOutcome(
                status="provider_error",
                reason="Lokalny dostawca AI nie odpowiedział poprawnie podczas routingu polecenia.",
            )
        outcome = evaluate_llm_intent(raw_reply, cleaned, self._registry, self._ctx)
        if outcome.status == "tool_plan" and outcome.plan is not None:
            self._cache_plan(cleaned, outcome.plan)
        else:
            self.discard_cached_plan(cleaned)
        return outcome

    async def classify_command(self, command: str) -> TaskPlan | None:
        """Classify a natural-language command into a validated TaskPlan, or None for chat/fallback."""
        outcome = await self.classify_command_detailed(command)
        return outcome.plan if outcome.status == "tool_plan" else None
