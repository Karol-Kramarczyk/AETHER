"""LLM-first command routing endpoint with ultra-compact JSON tool catalog, fast-path, and safe fallback."""

from __future__ import annotations

import logging
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from aether.ai.intent import HybridIntentPlanner
from aether.api.security import require_session_token
from aether.core.tasks.manager import TaskManager
from aether.core.tasks.models import TaskPlan

router = APIRouter(
    prefix="/api/v1/commands",
    dependencies=[Depends(require_session_token)],
)

_logger = logging.getLogger("aether.ai.routing")

CommandRoute = Literal["task", "chat"]
RoutingPath = Literal["llm_router", "deterministic_fallback", "chat"]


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
    tool_name: str | None = None,
    step_count: int = 0,
    detail: str | None = None,
) -> float:
    elapsed_ms = round((time.perf_counter() - started_at) * 1000.0, 1)
    tool_label = tool_name or "none"
    if detail:
        _logger.info(
            "Command routing completed in %.1f ms | path=%s | route=%s | source=%s | tool=%s | steps=%d | detail=%s",
            elapsed_ms,
            path,
            route,
            source,
            tool_label,
            step_count,
            detail,
        )
    else:
        _logger.info(
            "Command routing completed in %.1f ms | path=%s | route=%s | source=%s | tool=%s | steps=%d",
            elapsed_ms,
            path,
            route,
            source,
            tool_label,
            step_count,
        )
    return elapsed_ms


@router.post("/route")
async def route_command(payload: RouteCommandRequest, request: Request) -> dict[str, Any]:
    """Route a user command with preset fast-path, single-call LLM-first router, and safe fallback.

    Routing order:
    1. Fast-path for unambiguous preset / quick-example / explicit structured commands
       (zero LLM calls, sub-millisecond latency).
    2. Single-call LLM-first router with ultra-compact JSON tool catalog (`format="json"`,
       `temperature=0.0`, `num_ctx=2048`, `num_predict=160`, `keep_alive="15m"`):
       - ``task`` (``llm_intent``): validated single-tool or multi-step plan checked against
         Pydantic, ``ToolRegistry``, and scope rules (``PermissionManager`` R0–R4 still enforced).
       - ``chat`` (``llm_rejected``): security/validation rejection (unknown tool, R4, invalid args,
         scope violation, risk-level override) — never falls back to tool execution.
       - ``chat``: if the command clearly matches a safe catalog tool via deterministic fallback,
         promotes safely to ``deterministic_fallback``; otherwise routes to regular chat.
       - ``invalid_output`` / ``provider_error``: safe fallback to ``RuleBasedTaskPlanner``
         if supported, otherwise regular chat (for invalid output) or ``offline_fallback``.
    """
    started = time.perf_counter()
    task_manager: TaskManager = request.app.state.task_manager
    intent_planner: HybridIntentPlanner = request.app.state.intent_planner

    cleaned = payload.command.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Polecenie nie może być puste.",
        )

    # 1. Fast-path for unambiguous quick presets and explicit structured commands (0 LLM calls).
    fast_plan = task_manager.plan_fast_path(cleaned)
    if fast_plan is not None:
        intent_planner.discard_cached_plan(cleaned)
        primary_tool, tool_names, step_count = _extract_plan_tools(fast_plan)
        _log_routing_telemetry(
            started,
            path="deterministic_fallback",
            route="task",
            source="deterministic_fallback",
            tool_name=primary_tool,
            step_count=step_count,
            detail="fast_path",
        )
        return {
            "route": "task",
            "source": "deterministic_fallback",
            "tool_name": primary_tool,
            "tool_names": tool_names,
            "step_count": step_count,
            "reason": (
                "Jednoznaczne polecenie obsłużone szybką ścieżką planera deterministycznego "
                "(bez zbędnego wywołania LLM)."
            ),
        }

    # 2. Single-call compact LLM-first router (no redundant pre-flight /api/tags check).
    outcome = await intent_planner.classify_command_detailed(cleaned)

    if outcome.status == "tool_plan" and outcome.plan is not None and outcome.plan.steps:
        primary_tool, tool_names, step_count = _extract_plan_tools(outcome.plan)
        if len(tool_names) > 1:
            reason = (
                f"Lokalny model AI zaplanował zadanie wieloetapowe ({len(tool_names)} kroków: "
                f"{', '.join(tool_names)})."
            )
        else:
            reason = (
                f"Lokalny model AI rozpoznał intencję wywołania narzędzia '{primary_tool}'."
            )
        _log_routing_telemetry(
            started,
            path="llm_router",
            route="task",
            source="llm_intent",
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

    if outcome.status == "rejected":
        _log_routing_telemetry(
            started,
            path="chat",
            route="chat",
            source="llm_rejected",
            tool_name=outcome.rejected_tool,
            detail="security_rejected",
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
                tool_name=primary_tool,
                step_count=step_count,
                detail="fallback_after_llm_chat",
            )
            return {
                "route": "task",
                "source": "deterministic_fallback",
                "tool_name": primary_tool,
                "tool_names": tool_names,
                "step_count": step_count,
                "reason": (
                    "Model AI wskazał tryb czatu, ale polecenie wyraźnie pasuje do narzędzia z katalogu; "
                    "użyto bezpiecznego planera deterministycznego."
                ),
            }
        _log_routing_telemetry(
            started,
            path="chat",
            route="chat",
            source="chat",
        )
        return {
            "route": "chat",
            "source": "chat",
            "reason": outcome.reason or "Polecenie zostanie przekazane do lokalnego modelu AI.",
        }

    # Safe fallback to deterministic planner when LLM returns malformed JSON or provider errors/offline.
    fallback_plan = task_manager.plan_command(cleaned)
    if fallback_plan is not None:
        primary_tool, tool_names, step_count = _extract_plan_tools(fallback_plan)
        _log_routing_telemetry(
            started,
            path="deterministic_fallback",
            route="task",
            source="deterministic_fallback",
            tool_name=primary_tool,
            step_count=step_count,
            detail=f"fallback_after_{outcome.status}",
        )
        return {
            "route": "task",
            "source": "deterministic_fallback",
            "tool_name": primary_tool,
            "tool_names": tool_names,
            "step_count": step_count,
            "reason": (
                "Model AI nie zwrócił poprawnej decyzji JSON lub był niedostępny; "
                "użyto bezpiecznego planera deterministycznego."
            ),
        }

    if outcome.status == "invalid_output":
        _log_routing_telemetry(
            started,
            path="chat",
            route="chat",
            source="chat",
            detail="invalid_output_to_chat",
        )
        return {
            "route": "chat",
            "source": "chat",
            "reason": "Polecenie zostanie przekazane do lokalnego modelu AI.",
        }

    _log_routing_telemetry(
        started,
        path="deterministic_fallback",
        route="task",
        source="offline_fallback",
        detail="provider_unavailable",
    )
    return {
        "route": "task",
        "source": "offline_fallback",
        "reason": (
            "Lokalny dostawca AI nie odpowiedział poprawnie lub jest niedostępny; "
            "polecenie trafi do planera zadań."
        ),
    }
