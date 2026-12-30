"""LLM-first natural-language router with JSON tool catalog, strictly gated by Pydantic & ToolRegistry."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from aether.ai.engine import AIEngine
from aether.ai.tool_retriever import (
    DEFAULT_ROUTER_TOP_K,
    MAX_ROUTER_TOP_K,
    retrieve_top_k_tools,
)
from aether.config.logging_setup import redact_text
from aether.core.tasks.computer_commands import bind_launched_app, wants_browser
from aether.core.tasks.models import PlannedStep, TaskPlan
from aether.tools.models import RiskLevel, ToolExecutionContext, UnknownToolError, max_risk_level
from aether.tools.registry import ToolRegistry

_logger = logging.getLogger("aether.ai.intent")

_APP_SYNONYMS: dict[str, str] = {
    "notatnik": "notepad",
    "notatnika": "notepad",
    "notatniku": "notepad",
    "notepad": "notepad",
    "notepad.exe": "notepad",
    "kalkulator": "calc",
    "kalkulatora": "calc",
    "calc": "calc",
    "calc.exe": "calc",
    "calculator": "calc",
    "eksplorator": "explorer",
    "eksploratora": "explorer",
    "eksplorator plikow": "explorer",
    "eksplorator plików": "explorer",
    "eksploratora plikow": "explorer",
    "eksploratora plików": "explorer",
    "explorer": "explorer",
    "explorer.exe": "explorer",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "code": "code",
    "przeglądarka": "browser",
    "przeglądarkę": "browser",
    "przegladarka": "browser",
    "przegladarke": "browser",
    "windows terminal": "wt",
    "terminal": "wt",
    "terminala": "wt",
    "wt": "wt",
}

# Strict exact-match mapping from safe CLI phrasing to allowlisted terminal.run_allowed IDs.
# Never uses substring matching so chained/shell-injection strings remain strictly rejected.
_TERMINAL_COMMAND_SYNONYMS: dict[str, str] = {
    "git_status": "git_status",
    "git status": "git_status",
    "git status --short": "git_status",
    "git status --short --branch": "git_status",
    "status git": "git_status",
    "status gita": "git_status",
    "git_log": "git_log",
    "git log": "git_log",
    "historia git": "git_log",
    "git_branch": "git_branch",
    "git branch": "git_branch",
    "galaz git": "git_branch",
    "gałąź git": "git_branch",
    "git_diff_stat": "git_diff_stat",
    "git diff": "git_diff_stat",
    "git diff --stat": "git_diff_stat",
    "python_version": "python_version",
    "python --version": "python_version",
    "python -v": "python_version",
    "wersja pythona": "python_version",
    "node_version": "node_version",
    "node --version": "node_version",
    "node -v": "node_version",
    "wersja node": "node_version",
}

_CWD_SCOPE_SYNONYMS: dict[str, str] = {
    "project": "project",
    "projekt": "project",
    "projekcie": "project",
    "repo": "project",
    "repozytorium": "project",
    "workspace": "workspace",
    "roboczy": "workspace",
}

# Safe unambiguous short-name aliases for non-R4 built-in tools (still validated via ToolRegistry + Pydantic + scope).
_SAFE_TOOL_NAME_ALIASES: dict[str, tuple[str, dict[str, Any]]] = {
    "launch_app": ("windows.launch_app", {}),
    "system_info": ("windows.system_info", {}),
    "run_terminal": ("terminal.run_allowed", {}),
    "run_allowed": ("terminal.run_allowed", {}),
    "git_status": ("terminal.run_allowed", {"command_id": "git_status", "cwd_scope": "project"}),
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

_BROWSER_READ_ACTION_SYNONYMS: dict[str, str] = {
    "read": "read_page",
    "extract_text": "read_page",
    "get_text": "read_page",
    "open": "read_page",
    "visit": "read_page",
    "summarize": "read_page",
    "fetch": "read_page",
}

_BROWSER_BARE_SEARCH_KEYS = frozenset({"q", "query", "search", "s"})

_EXPLICIT_FORM_INTENT_RE = re.compile(
    r"(?i)\b(?:formularz\w*|wype[łl]ni\w*|wpisz\s+w\s+pole|wy[sś]lij\s+formularz|zaloguj|"
    r"fill_form|submit_form|fill\s+form|submit\s+form)\b"
)

_FILENAME_CONNECTOR_SUFFIX_RE = re.compile(
    r"\s+(?:z\s+tre[sś]ci[aą]|o\s+tre[sś]ci|z\s+zawarto[sś]ci[aą]|o\s+zawarto[sś]ci|z\s+tekstem)$",
    re.IGNORECASE,
)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
_LEADING_FENCE_RE = re.compile(r"^```(?:json)?\s*", re.IGNORECASE)
_TRAILING_FENCE_RE = re.compile(r"\s*```$")
_CACHE_TTL_SECONDS = 60.0
_OPEN_URL = "computer.open_url"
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
    provider: str | None = None
    tools_considered: int = 0
    total_tools: int = 0
    selected_tools: tuple[str, ...] = ()


class LLMStepProposal(BaseModel):
    """Single tool invocation proposed by the LLM inside a single-step or multi-step plan."""

    model_config = ConfigDict(extra="allow")

    tool_name: str = Field(..., min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    title: str | None = None


class LLMIntentClassification(BaseModel):
    """Strict structured JSON decision schema expected from the Gemini LLM router."""

    model_config = ConfigDict(extra="allow")

    intent: Literal["tool", "plan", "chat"]
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    steps: list[LLMStepProposal] | None = None
    title: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_mode_alias(cls, data: Any) -> Any:
        """Accept both 'intent' and 'mode' keys emitted by Gemini JSON responses."""
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if "intent" not in normalized and "mode" in normalized:
            raw_mode = normalized.pop("mode")
            if isinstance(raw_mode, str):
                lowered = raw_mode.strip().lower()
                if lowered in {"tool", "single_tool", "execute"}:
                    normalized["intent"] = "tool"
                elif lowered in {"plan", "multi_step", "steps"}:
                    normalized["intent"] = "plan"
                elif lowered == "chat":
                    normalized["intent"] = "chat"
                else:
                    normalized["intent"] = raw_mode
        elif "intent" not in normalized:
            if isinstance(normalized.get("steps"), list) and normalized["steps"]:
                normalized["intent"] = "plan"
            elif isinstance(normalized.get("tool_name"), str) and normalized["tool_name"].strip():
                normalized["intent"] = "tool"
        return normalized


def build_intent_system_prompt(
    registry: ToolRegistry,
    ctx: ToolExecutionContext,
    *,
    user_command: str | None = None,
    top_k: int = DEFAULT_ROUTER_TOP_K,
    allowed_tool_names: tuple[str, ...] | list[str] | None = None,
    playbook_hints: str | None = None,
) -> str:
    """Build a concise LLM-first routing prompt with few-shot JSON examples and Top-K compact tool catalog."""
    selected_names: tuple[str, ...] | list[str] | None = allowed_tool_names
    if selected_names is None and user_command is not None and user_command.strip():
        clamped_k = max(1, min(top_k, MAX_ROUTER_TOP_K))
        retrieval = retrieve_top_k_tools(
            user_command,
            registry,
            ctx,
            top_k=clamped_k,
            include_r4=False,
            include_unavailable=False,
        )
        selected_names = retrieval.selected_names

    catalog_json = registry.export_router_tool_catalog_json(
        ctx,
        include_r4=False,
        include_unavailable=False,
        max_examples=1 if selected_names is None else 2,
        allowed_names=selected_names,
    )
    lines: list[str] = [
        "Router narzędzi lokalnego agenta AETHER (Windows 11). Zwróć WYŁĄCZNIE JSON:",
        '- {"intent":"tool","tool_name":"<name>","arguments":{...}}',
        '- {"intent":"plan","title":"<tytuł>","steps":[{"tool_name":"<name>","arguments":{...}}]}',
        '- {"intent":"chat"}',
        'ZASADA: dla operacji systemowych (okna, procesy, audio, UI, URL, playbooki, pluginy, pliki, Git, ekran) ZAWSZE zwróć "intent":"tool" z katalogu; "chat" tylko dla zwykłej rozmowy.',
        "Przykłady:",
        '"włącz notatnik" -> {"intent":"tool","tool_name":"windows.launch_app","arguments":{"app_id":"notepad"}}',
        '"ile mam ramu i jaki procek?" -> {"intent":"tool","tool_name":"windows.system_info","arguments":{}}',
        '"sprawdź status gita w repozytorium" -> {"intent":"tool","tool_name":"terminal.run_allowed","arguments":{"command_id":"git_status","cwd_scope":"project"}}',
        '"Cześć, kim jesteś?" -> {"intent":"chat"}',
    ]
    if playbook_hints and playbook_hints.strip():
        lines.append("")
        lines.append(playbook_hints.strip())
    if selected_names is None or _OPEN_URL in selected_names:
        lines += [
            '"open the GitHub page" -> {"intent":"tool","tool_name":"computer.open_url","arguments":{"url":"https://github.com"}}',
            '"wyszukaj w przeglądarce kurs euro" -> {"intent":"tool","tool_name":"computer.open_url","arguments":{"url":"https://www.google.com/search?q=kurs+euro"}}',
        ]
    lines.extend(
        [
            "",
            "Katalog narzędzi (JSON):",
            catalog_json,
        ]
    )
    return "\n".join(lines)


def _with_browser(command: str, names: tuple[str, ...], registry: ToolRegistry, ctx: ToolExecutionContext) -> tuple[str, ...]:
    """The ranking may miss the tool that opens a page; a command about the web always gets it when it is available."""
    if _OPEN_URL in names or not wants_browser(command):
        return names
    if all(spec.name != _OPEN_URL for spec in registry.get_eligible_specs(ctx, include_r4=False, include_unavailable=False)):
        return names
    return (_OPEN_URL, *names[: MAX_ROUTER_TOP_K - 1])


def _resolve_tool_alias(
    raw_tool_name: str, raw_args: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """Map unambiguous short tool aliases to canonical ToolRegistry names without weakening validation."""
    cleaned = raw_tool_name.strip()
    alias = _SAFE_TOOL_NAME_ALIASES.get(cleaned.lower())
    if alias is None:
        return cleaned, dict(raw_args)
    canonical_name, default_args = alias
    merged = {**default_args, **raw_args}
    return canonical_name, merged


def normalize_llm_tool_args(
    tool_name: str,
    raw_args: dict[str, Any],
    *,
    optional_fields: frozenset[str] = frozenset(),
    user_command: str = "",
) -> dict[str, Any]:
    """Map harmless common LLM parameter synonyms to canonical Pydantic field names."""
    args = dict(raw_args)
    if optional_fields:
        for opt_key in list(args.keys()):
            if opt_key in optional_fields and args[opt_key] is None:
                args.pop(opt_key, None)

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
        if isinstance(args.get("command_id"), str):
            lowered_cmd = " ".join(args["command_id"].strip().lower().split())
            args["command_id"] = _TERMINAL_COMMAND_SYNONYMS.get(
                lowered_cmd, args["command_id"].strip()
            )
        if isinstance(args.get("cwd_scope"), str):
            lowered_scope = args["cwd_scope"].strip().lower()
            args["cwd_scope"] = _CWD_SCOPE_SYNONYMS.get(
                lowered_scope, args["cwd_scope"].strip()
            )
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
        if isinstance(args.get("path"), str):
            cleaned_path = _FILENAME_CONNECTOR_SUFFIX_RE.sub("", args["path"].strip()).strip("\"'` ")
            if cleaned_path:
                args["path"] = cleaned_path
    elif tool_name == "windows.ui_automation":
        if "window_title" not in args:
            for alias in ("window", "title"):
                if alias in args:
                    args["window_title"] = args.pop(alias)
                    break
        if "process_name" not in args:
            for alias in ("process", "app"):
                if alias in args:
                    args["process_name"] = args.pop(alias)
                    break
        if "element_name" not in args:
            for alias in ("element", "button", "target"):
                if alias in args:
                    args["element_name"] = args.pop(alias)
                    break
        if "element_selector" not in args and "selector" in args:
            args["element_selector"] = args.pop("selector")
        if "text" not in args:
            for alias in ("value", "input"):
                if alias in args:
                    args["text"] = args.pop(alias)
                    break
    elif tool_name == "browser.agent":
        if "url" not in args:
            for alias in ("link", "href", "page", "address"):
                if alias in args:
                    args["url"] = args.pop(alias)
                    break
        if "query" not in args:
            for alias in ("q", "search", "keyword"):
                if alias in args:
                    args["query"] = args.pop(alias)
                    break
        if "form_fields" not in args:
            for alias in ("fields", "data"):
                if alias in args and isinstance(args[alias], dict):
                    args["form_fields"] = args.pop(alias)
                    break
        raw_action = args.get("action")
        if raw_action is None or (isinstance(raw_action, str) and not raw_action.strip()):
            if "url" in args:
                args["action"] = (
                    "search_docs"
                    if args.get("query") and not args.get("form_fields") and not args.get("selector")
                    else "read_page"
                )
        elif isinstance(raw_action, str):
            lowered_act = raw_action.strip().lower()
            if lowered_act in _BROWSER_READ_ACTION_SYNONYMS:
                args["action"] = _BROWSER_READ_ACTION_SYNONYMS[lowered_act]
        # Prevent LLM hallucinated form filling on bare search placeholder ('q'/'search')
        # when the user asked to open/read/summarize a direct URL without form-fill intent.
        if (
            args.get("action") in {"fill_form", "submit_form"}
            and user_command
            and not _EXPLICIT_FORM_INTENT_RE.search(user_command)
        ):
            ff = args.get("form_fields")
            sel = args.get("selector")
            only_bare_form_keys = (
                isinstance(ff, dict)
                and bool(ff)
                and all(str(k).strip().lower() in _BROWSER_BARE_SEARCH_KEYS for k in ff)
            )
            bare_sel = isinstance(sel, str) and sel.strip().lower() in _BROWSER_BARE_SEARCH_KEYS
            if only_bare_form_keys or (bare_sel and not ff):
                args["action"] = "read_page"
                args.pop("form_fields", None)
                args.pop("selector", None)
                args.pop("value", None)
                args.pop("query", None)
    elif tool_name in {"computer.type_text", "computer.hotkey"}:
        for alias in ("window_title", "app", "process_name", "title"):
            if "window" not in args and alias in args:
                args["window"] = args.pop(alias)
        field = "text" if tool_name == "computer.type_text" else "keys"
        for alias in ("value", "content", "shortcut", "hotkey", "key"):
            if field not in args and alias in args:
                args[field] = args.pop(alias)
        if isinstance(args.get("keys"), list):
            args["keys"] = "+".join(str(key) for key in args["keys"])
    elif tool_name == "sandbox.run_ephemeral_script":
        if "code" not in args:
            for alias in ("script", "python_code", "source"):
                if alias in args:
                    args["code"] = args.pop(alias)
                    break
        if "summary" not in args:
            for alias in ("description", "title"):
                if alias in args:
                    args["summary"] = args.pop(alias)
                    break
    elif tool_name == "memory.save_playbook":
        if "trigger_pattern" not in args:
            for alias in ("trigger", "pattern", "title", "name"):
                if alias in args:
                    args["trigger_pattern"] = args.pop(alias)
                    break
        if "avoid_errors" not in args:
            for alias in ("avoid", "errors", "warning"):
                if alias in args:
                    args["avoid_errors"] = args.pop(alias)
                    break
    elif tool_name == "memory.delete_playbook":
        if "playbook_id" not in args and "id" in args:
            args["playbook_id"] = args.pop("id")
    elif tool_name == "plugins.create_skill":
        if "goal" not in args:
            for alias in ("description", "prompt", "task", "request"):
                if alias in args:
                    args["goal"] = args.pop(alias)
                    break
        if "plugin_name" not in args:
            for alias in ("name", "skill_name", "id"):
                if alias in args:
                    args["plugin_name"] = args.pop(alias)
                    break
    return args


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    cleaned = raw_text.strip()
    if not cleaned:
        return None
    fenced = _JSON_FENCE_RE.search(cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    else:
        cleaned = _LEADING_FENCE_RE.sub("", cleaned)
        cleaned = _TRAILING_FENCE_RE.sub("", cleaned).strip()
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

        tool_name, resolved_raw_args = _resolve_tool_alias(
            proposal.tool_name, proposal.arguments
        )
        try:
            spec = registry.get(tool_name)
        except UnknownToolError:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=tool_name,
                reason=f"Odrzucono nieznane narzędzie '{tool_name}' (brak w Tool Registry).",
                error_detail="unknown_tool",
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
                error_detail="unavailable",
            )

        opt_fields = frozenset(
            name for name, field in spec.args_model.model_fields.items() if not field.is_required()
        )
        normalized = normalize_llm_tool_args(
            spec.name,
            resolved_raw_args,
            optional_fields=opt_fields,
            user_command=user_command,
        )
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
        if max_risk_level(spec.risk_level, scope.effective_risk_level) == RiskLevel.R4:
            return LLMIntentOutcome(
                status="rejected",
                rejected_tool=spec.name,
                reason=(
                    scope.denial_reason
                    or scope.expected_effect
                    or f"Operacja narzędzia '{spec.name}' została zablokowana na poziomie R4."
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
        steps=tuple(bind_launched_app(planned_steps)),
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
    """Asks the active LLM provider first (with Top-K JSON tool catalog) and caches validated plans briefly."""

    def __init__(
        self,
        ai_engine: AIEngine,
        tool_registry: ToolRegistry,
        tool_context: ToolExecutionContext,
        *,
        playbook_hints_provider: Callable[[str], str] | None = None,
        top_k: int = DEFAULT_ROUTER_TOP_K,
    ) -> None:
        self._ai_engine = ai_engine
        self._registry = tool_registry
        self._ctx = tool_context
        self._playbook_hints_provider = playbook_hints_provider
        self._top_k = max(1, min(top_k, MAX_ROUTER_TOP_K))
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, TaskPlan]] = {}

    def get_active_provider_name(self) -> str:
        """Return the active AI provider name ('gemini')."""
        return self._ai_engine.get_active_provider_name()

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
        """Consume a recently validated LLM plan for ``command`` so the LLM isn't queried twice."""
        cleaned = command.strip()
        now = time.monotonic()
        with self._lock:
            item = self._cache.pop(cleaned, None)
        if item is None:
            return None
        ts, plan = item
        return plan if (now - ts) <= _CACHE_TTL_SECONDS else None

    async def classify_command_detailed(self, command: str) -> LLMIntentOutcome:
        """Classify a user command with the active LLM + Top-K compact JSON tool catalog."""
        cleaned = command.strip()
        active_provider = self._ai_engine.get_active_provider_name()
        if not cleaned:
            return LLMIntentOutcome(
                status="chat",
                reason="Puste polecenie.",
                provider=active_provider,
            )
        started = time.perf_counter()
        playbook_hints = ""
        if self._playbook_hints_provider is not None:
            try:
                playbook_hints = self._playbook_hints_provider(cleaned) or ""
            except Exception:
                playbook_hints = ""

        retrieval = retrieve_top_k_tools(
            cleaned,
            self._registry,
            self._ctx,
            top_k=self._top_k,
            include_r4=False,
            include_unavailable=False,
        )
        selected = _with_browser(cleaned, retrieval.selected_names, self._registry, self._ctx)
        system_prompt = build_intent_system_prompt(
            self._registry,
            self._ctx,
            allowed_tool_names=selected,
            playbook_hints=playbook_hints,
        )
        completion = await self._ai_engine.generate_intent_completion_detailed(system_prompt, cleaned)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        provider_used = completion.provider
        tools_considered = len(selected)

        if completion.content is None:
            self.discard_cached_plan(cleaned)
            safe_err = redact_text(completion.error or "provider_unavailable")
            _logger.debug(
                "LLM router completion unavailable in %.1f ms | provider=%s | top_k=%d/%d | prompt_chars=%d | error=%s",
                elapsed_ms,
                provider_used,
                tools_considered,
                retrieval.total_eligible,
                len(system_prompt),
                safe_err,
            )
            provider_label = "Google Gemini" if provider_used == "gemini" else "Lokalny dostawca AI"
            return LLMIntentOutcome(
                status="provider_error",
                reason=f"{provider_label} nie odpowiedział poprawnie podczas routingu polecenia.",
                error_detail=safe_err,
                provider=provider_used,
                tools_considered=tools_considered,
                total_tools=retrieval.total_eligible,
                selected_tools=selected,
            )

        evaluated = evaluate_llm_intent(completion.content, cleaned, self._registry, self._ctx)
        outcome = LLMIntentOutcome(
            status=evaluated.status,
            plan=evaluated.plan,
            reason=evaluated.reason,
            rejected_tool=evaluated.rejected_tool,
            error_detail=evaluated.error_detail,
            provider=provider_used,
            tools_considered=tools_considered,
            total_tools=retrieval.total_eligible,
            selected_tools=selected,
        )
        if outcome.status == "tool_plan" and outcome.plan is not None:
            self._cache_plan(cleaned, outcome.plan)
            primary_tool = outcome.plan.steps[0].tool_name if outcome.plan.steps else None
        else:
            self.discard_cached_plan(cleaned)
            primary_tool = outcome.rejected_tool
        _logger.debug(
            "LLM router evaluated in %.1f ms | provider=%s | top_k=%d/%d | status=%s | tool=%s | prompt_chars=%d",
            elapsed_ms,
            provider_used,
            tools_considered,
            retrieval.total_eligible,
            outcome.status,
            primary_tool or "none",
            len(system_prompt),
        )
        return outcome

    async def classify_command(self, command: str) -> TaskPlan | None:
        """Classify a natural-language command into a validated TaskPlan, or None for chat/fallback."""
        outcome = await self.classify_command_detailed(command)
        return outcome.plan if outcome.status == "tool_plan" else None
