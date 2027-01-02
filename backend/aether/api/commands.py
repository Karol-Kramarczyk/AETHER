"""Gemini-only LLM-first command routing endpoint with dynamic Top-K tool catalog, fast-path, and safe fallback."""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from aether.ai.intent import HybridIntentPlanner
from aether.api.security import require_session_token
from aether.config.logging_setup import redact_text
from aether.core.tasks.computer_commands import UNCLEAR_TARGET, names_no_target
from aether.core.tasks.manager import TaskManager
from aether.core.tasks.models import TaskPlan

router = APIRouter(
    prefix="/api/v1/commands",
    dependencies=[Depends(require_session_token)],
)

_logger = logging.getLogger("aether.ai.routing")

CommandRoute = Literal["task", "chat", "navigate"]
RoutingPath = Literal["llm_router", "deterministic_fallback", "chat"]

# Typed or dictated (local STT writes the name in several ways). Only opens the view: the camera
# always waits for the user's own click.
_OPEN_AETHER_SPACE = re.compile(
    r"^(?:otwórz|otworz|pokaż|pokaz|uruchom|włącz|wlacz|open)\s+"
    r"(?:(?:a?ether|eter|ejter)[\s-]*(?:space|spejs|spais|speis)|przestrzeń ar|przestrzen ar)\W*$",
    re.IGNORECASE,
)


# Tools whose missing argument is the thing to open.
_NEEDS_TARGET = frozenset({"computer.open_url", "windows.launch_app", "browser.agent"})


class RouteCommandRequest(BaseModel):
    """Payload describing a raw user command to classify."""

    command: str = Field(..., min_length=1, max_length=8000)


def _extract_plan_tools(plan: TaskPlan) -> tuple[str | None, list[str], int]:
    tool_names = [step.tool_name for step in plan.steps if step.tool_name is not None]
    primary_tool = tool_names[0] if tool_names else None
    return primary_tool, tool_names, len(plan.steps)


def _log_routing_telemetry(
    started_at: float,
    *,
    path: RoutingPath,
    route: CommandRoute,
    source: str,
    provider: str = "gemini",
    top_k_count: int = 0,
    tool_name: str | None = None,
    step_count: int = 0,
    detail: str | None = None,
) -> None:
    """Emit structured routing telemetry without raw commands or secrets."""
    elapsed_ms = (time.perf_counter() - started_at) * 1000.0
    parts = [
        f"Command routed in {elapsed_ms:.1f} ms",
        f"path={path}",
        f"route={route}",
        f"source={source}",
        f"provider={provider}",
    ]
    if top_k_count > 0:
        parts.append(f"top_k={top_k_count}")
    if tool_name:
        parts.append(f"tool={tool_name}")
    if step_count > 0:
        parts.append(f"steps={step_count}")
    if detail:
        parts.append(f"detail={redact_text(detail)[:120]}")
    _logger.info(" | ".join(parts))


@router.post("/route")
async def route_command(
    payload: RouteCommandRequest,
    request: Request,
) -> dict[str, Any]:
    """Classify a user command via fast-path presets or Gemini Top-K LLM-first routing.

    All tool execution, Pydantic validation, scope checks, and R0–R4 permissions remain 100% local.
    """
    started = time.perf_counter()
    cleaned = payload.command.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Polecenie nie może być puste.",
        )

    task_manager: TaskManager = request.app.state.task_manager
    intent_planner: HybridIntentPlanner = request.app.state.intent_planner

    if getattr(request.app.state, "aether_space_service", None) is not None and _OPEN_AETHER_SPACE.match(cleaned):
        _log_routing_telemetry(
            started, path="deterministic_fallback", route="navigate", source="ui_navigation"
        )
        return {
            "route": "navigate",
            "source": "ui_navigation",
            "view": "aetherspace",
            "reason": "Otwieram AetherSpace. Kamera pozostaje wyłączona, dopóki jej nie włączysz.",
        }

    # 1. Deterministic fast-path for unambiguous built-in presets & structured commands (0 ms, 0 tokens).
    fast_plan = task_manager.plan_fast_path(cleaned)
    if fast_plan is not None:
        intent_planner.discard_cached_plan(cleaned)
        primary_tool, tool_names, step_count = _extract_plan_tools(fast_plan)
        _log_routing_telemetry(
            started,
            path="deterministic_fallback",
            route="task",
            source="deterministic_fallback",
            provider="gemini",
            tool_name=primary_tool,
            step_count=step_count,
            detail="preset_fast_path",
        )
        return {
            "route": "task",
            "source": "deterministic_fallback",
            "tool_name": primary_tool,
            "tool_names": tool_names,
            "step_count": step_count,
            "reason": "Polecenie rozpoznane natychmiast przez deterministyczną ścieżkę szybką.",
        }

    def ask_for_target() -> dict[str, Any]:
        _log_routing_telemetry(started, path="chat", route="chat", source="clarify")
        return {"route": "chat", "source": "clarify", "reason": UNCLEAR_TARGET}

    if names_no_target(cleaned):
        intent_planner.discard_cached_plan(cleaned)
        return ask_for_target()

    # 2. Single-call Top-K LLM-first router using Google Gemini API.
    outcome = await intent_planner.classify_command_detailed(cleaned)
    provider_used = outcome.provider or "gemini"
    top_k_count = outcome.tools_considered

    if outcome.status == "tool_plan" and outcome.plan is not None and outcome.plan.steps:
        primary_tool, tool_names, step_count = _extract_plan_tools(outcome.plan)
        if len(tool_names) > 1:
            reason = (
                f"Google Gemini zaplanował zadanie wieloetapowe ({len(tool_names)} kroków: "
                f"{', '.join(tool_names)})."
            )
        else:
            reason = f"Google Gemini rozpoznał intencję wywołania narzędzia '{primary_tool}'."
        _log_routing_telemetry(
            started,
            path="llm_router",
            route="task",
            source="llm_intent",
            provider=provider_used,
            top_k_count=top_k_count,
            tool_name=primary_tool,
            step_count=step_count,
        )
        return {
            "route": "task",
            "source": "llm_intent",
            "tool_name": primary_tool,
            "tool_names": tool_names,
            "step_count": step_count,
            "reason": reason,
        }

    # An unknown tool or a wrong argument is a mistake of the model, not a policy: the local planner gets its turn.
    if outcome.status == "rejected" and outcome.error_detail and (plan := task_manager.plan_command(cleaned)) is not None:
        primary_tool, tool_names, step_count = _extract_plan_tools(plan)
        _log_routing_telemetry(
            started, path="deterministic_fallback", route="task", source="deterministic_fallback", provider=provider_used,
            top_k_count=top_k_count, tool_name=primary_tool, step_count=step_count, detail="model_mistake",
        )  # fmt: skip
        return {
            "route": "task", "source": "deterministic_fallback", "tool_name": primary_tool, "tool_names": tool_names,
            "step_count": step_count, "reason": "Polecenie zostało dopasowane przez bezpieczny fallback narzędziowy.",
        }  # fmt: skip
    if outcome.status == "rejected" and outcome.rejected_tool in _NEEDS_TARGET and outcome.error_detail not in {None, "unavailable"}:
        return ask_for_target()

    if outcome.status == "rejected":
        _log_routing_telemetry(
            started,
            path="chat",
            route="chat",
            source="llm_rejected",
            provider=provider_used,
            top_k_count=top_k_count,
            tool_name=outcome.rejected_tool,
            detail=f"security_rejected:{outcome.error_detail or outcome.reason or 'validation_failed'}",
        )
        return {
            "route": "chat",
            "source": "llm_rejected",
            "rejected_tool": outcome.rejected_tool,
            "reason": outcome.reason
            or "Propozycja narzędzia z modelu AI została odrzucona przez walidację bezpieczeństwa.",
        }

    if outcome.status == "chat":
        # Safe colloquial fallback before handing off to plain chat when command clearly matches a tool.
        fallback_plan = task_manager.plan_command(cleaned)
        if fallback_plan is not None:
            primary_tool, tool_names, step_count = _extract_plan_tools(fallback_plan)
            _log_routing_telemetry(
                started,
                path="deterministic_fallback",
                route="task",
                source="deterministic_fallback",
                provider=provider_used,
                top_k_count=top_k_count,
                tool_name=primary_tool,
                step_count=step_count,
                detail="colloquial_safety_net",
            )
            return {
                "route": "task",
                "source": "deterministic_fallback",
                "tool_name": primary_tool,
                "tool_names": tool_names,
                "step_count": step_count,
                "reason": "Polecenie zostało dopasowane przez bezpieczny fallback narzędziowy.",
            }
        _log_routing_telemetry(
            started,
            path="chat",
            route="chat",
            source="chat",
            provider=provider_used,
            top_k_count=top_k_count,
        )
        return {
            "route": "chat",
            "source": "chat",
            "reason": "Polecenie zostanie przekazane do Google Gemini w trybie rozmowy.",
        }

    # 3. Safe fallback when Gemini API key is missing, provider failed, or returned invalid JSON.
    fallback_plan = task_manager.plan_command(cleaned)
    if fallback_plan is not None:
        primary_tool, tool_names, step_count = _extract_plan_tools(fallback_plan)
        fallback_detail = (
            f"{outcome.status}:{outcome.error_detail}" if outcome.error_detail else outcome.status
        )
        _log_routing_telemetry(
            started,
            path="deterministic_fallback",
            route="task",
            source="deterministic_fallback",
            provider=provider_used,
            top_k_count=top_k_count,
            tool_name=primary_tool,
            step_count=step_count,
            detail=fallback_detail,
        )
        return {
            "route": "task",
            "source": "deterministic_fallback",
            "tool_name": primary_tool,
            "tool_names": tool_names,
            "step_count": step_count,
            "reason": (
                "Google Gemini nie zwrócił poprawnej decyzji JSON lub wymaga konfiguracji klucza; "
                "użyto bezpiecznego planera deterministycznego."
            ),
        }

    if outcome.status == "invalid_output":
        _log_routing_telemetry(
            started,
            path="chat",
            route="chat",
            source="chat",
            provider=provider_used,
            top_k_count=top_k_count,
            detail=f"invalid_output_to_chat:{outcome.error_detail or 'unparseable_json'}",
        )
        return {
            "route": "chat",
            "source": "chat",
            "reason": "Polecenie zostanie przekazane do Google Gemini.",
        }

    _log_routing_telemetry(
        started,
        path="deterministic_fallback",
        route="task",
        source="offline_fallback",
        provider=provider_used,
        top_k_count=top_k_count,
        detail=f"provider_unavailable:{outcome.error_detail or 'no_response'}",
    )
    return {
        "route": "task",
        "source": "offline_fallback",
        "reason": (
            "Google Gemini API wymaga skonfigurowania klucza w Ustawienia → AI / Gemini "
            "lub jest chwilowo niedostępne; użyto lokalnego planera awaryjnego."
        ),
    }
