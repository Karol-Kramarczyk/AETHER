"""Hybrid LLM natural-language intent classifier strictly gated by Pydantic & ToolRegistry."""

from __future__ import annotations

import json
import re
import threading
import time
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

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_CACHE_TTL_SECONDS = 60.0
_CACHE_MAX_ENTRIES = 32


class LLMIntentClassification(BaseModel):
    """Strict structured JSON schema expected from the local LLM intent classifier."""

    model_config = ConfigDict(extra="ignore")

    intent: Literal["tool", "chat"]
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    title: str | None = None


def build_intent_system_prompt(
    registry: ToolRegistry, ctx: ToolExecutionContext
) -> str:
    """Build a concise tool-catalog prompt for structured JSON intent classification."""
    lines: list[str] = [
        "Jesteś klasyfikatorem intencji AETHER. Zwróć WYŁĄCZNIE poprawny obiekt JSON bez żadnego dodatkowego tekstu.",
        'Format odpowiedzi: {"intent": "tool", "tool_name": "<nazwa>", "arguments": {...}} albo {"intent": "chat"}.',
        "Wybierz 'tool' TYLKO gdy użytkownik wyraźnie prosi o wykonanie konkretnej czynności dokładnie pasującej do jednego z narzędzi poniżej.",
        "Wybierz 'chat' dla zwykłej rozmowy, pytań ogólnych, wyjaśnień oraz poleceń wykraczających poza katalog (np. backup, poczta, muzyka) — nigdy nie wymyślaj narzędzia na siłę.",
        "Przykłady:",
        '- "włącz notatnik" / "odpal notatnik" -> {"intent":"tool","tool_name":"windows.launch_app","arguments":{"app_id":"notepad"}}',
        '- "ile mam ramu?" / "jakie mam parametry komputera?" -> {"intent":"tool","tool_name":"windows.system_info","arguments":{}}',
        '- "jakie mam otwarte zmiany w git?" -> {"intent":"tool","tool_name":"terminal.run_allowed","arguments":{"command_id":"git_status"}}',
        '- "wyjaśnij czym jest SQLite" -> {"intent":"chat"}',
        "",
        "Dostępne narzędzia:",
    ]
    for info in registry.list_tools(ctx):
        if not info.get("available") or info.get("risk_level") == RiskLevel.R4.value:
            continue
        spec = registry.get(info["name"])
        schema = spec.args_model.model_json_schema()
        props = schema.get("properties", {})
        arg_list = ", ".join(
            f"{k}: {v.get('type', 'string')}" for k, v in props.items()
        )
        extra_hint = ""
        if spec.name == "windows.launch_app":
            extra_hint = " [app_id in: notepad, calc, explorer, code, wt]"
        elif spec.name == "terminal.run_allowed":
            extra_hint = " [command_id in: git_status, git_log, git_branch, git_diff_stat, python_version, node_version]"
        lines.append(
            f"- {spec.name}({arg_list}){extra_hint}: {spec.description}"
        )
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


def parse_and_validate_llm_intent(
    raw_text: str,
    user_command: str,
    registry: ToolRegistry,
    ctx: ToolExecutionContext,
) -> TaskPlan | None:
    """Validate LLM JSON strictly against Pydantic & ToolRegistry. Never executes tools."""
    payload = _extract_json_object(raw_text)
    if payload is None:
        return None

    try:
        classified = LLMIntentClassification.model_validate(payload)
    except ValidationError:
        return None

    if classified.intent != "tool" or not classified.tool_name:
        return None

    try:
        spec = registry.get(classified.tool_name.strip())
    except UnknownToolError:
        return None

    # Never allow LLM to suggest R4 operations as executable plans.
    if spec.risk_level == RiskLevel.R4:
        return None

    available, _ = spec.availability_check(ctx)
    if not available:
        return None

    normalized = normalize_llm_tool_args(spec.name, classified.arguments)
    try:
        validated_args = spec.args_model.model_validate(normalized)
    except ValidationError:
        return None

    step_title = (classified.title or f"{spec.title}").strip()[:140]
    return TaskPlan(
        title=step_title,
        task_type=f"llm_intent:{spec.name}",
        supported=True,
        steps=(
            PlannedStep(
                title=step_title,
                description=f"Wywołanie narzędzia {spec.risk_level.value} {spec.name} (klasyfikacja intencji LLM).",
                action_type="tool_invocation",
                tool_name=spec.name,
                tool_args=validated_args.model_dump(),
                intent=f"Realizacja polecenia naturalnego: „{user_command[:120]}”.",
                success_condition="Operacja przeszła kontrolę Permission Manager i niezależną weryfikację.",
                depends_on=(),
                mutates_state=(spec.risk_level != RiskLevel.R0),
                condition_type="tool_verified",
            ),
        ),
    )


class HybridIntentPlanner:
    """Asks the local LLM for structured JSON tool intent and caches validated plans briefly."""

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

    async def classify_command(self, command: str) -> TaskPlan | None:
        """Classify a natural-language command into a validated TaskPlan, or None for chat."""
        cleaned = command.strip()
        if not cleaned:
            return None
        system_prompt = build_intent_system_prompt(self._registry, self._ctx)
        raw_reply = await self._ai_engine.generate_intent_completion(system_prompt, cleaned)
        if not raw_reply:
            return None
        plan = parse_and_validate_llm_intent(raw_reply, cleaned, self._registry, self._ctx)
        if plan is not None:
            self._cache_plan(cleaned, plan)
        return plan
