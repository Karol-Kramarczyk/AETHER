"""LLM-first command routing endpoint with structured JSON tool catalog and deterministic fallback."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from aether.ai.engine import AIEngine
from aether.ai.intent import HybridIntentPlanner
from aether.api.security import require_session_token
from aether.core.tasks.manager import TaskManager

router = APIRouter(
    prefix="/api/v1/commands",
    dependencies=[Depends(require_session_token)],
)

CommandRoute = Literal["task", "chat"]


class RouteCommandRequest(BaseModel):
    """Payload describing a raw user command to classify."""

    command: str = Field(..., min_length=1, max_length=8000)


@router.post("/route")
async def route_command(payload: RouteCommandRequest, request: Request) -> dict[str, Any]:
    """Route a user command LLM-first using the ToolRegistry JSON catalog, with safe fallback.

    Routing order:
    1. When the AI provider (e.g. Ollama) is available, ALL commands go FIRST to the LLM
       with the structured JSON tool catalog:
       - ``task`` (``llm_intent``): LLM selected a validated single-tool or multi-step plan
         checked against Pydantic, ``ToolRegistry``, and scope rules (still enforced by
         ``PermissionManager`` R0–R4 upon execution).
       - ``chat`` (``chat``): LLM explicitly determined that no tool matches -> regular chat.
       - ``chat`` (``llm_rejected``): LLM proposed an unknown tool, R4 tool, invalid args,
         scope violation, or risk-level override -> rejected safely without executing any tool.
       - ``invalid_output`` / ``provider_error``: safe fallback to deterministic ``RuleBasedTaskPlanner``
         if supported, otherwise regular chat (for invalid output) or ``offline_fallback``.
    2. When the AI provider is unavailable:
       - ``task`` (``deterministic_fallback``): handled by deterministic ``RuleBasedTaskPlanner``.
       - ``task`` (``offline_fallback``): honest unsupported feedback via ``TaskManager``.
    """
    task_manager: TaskManager = request.app.state.task_manager
    ai_engine: AIEngine = request.app.state.ai_engine
    intent_planner: HybridIntentPlanner = request.app.state.intent_planner

    cleaned = payload.command.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Polecenie nie może być puste.",
        )

    if await ai_engine.is_provider_available():
        outcome = await intent_planner.classify_command_detailed(cleaned)

        if outcome.status == "tool_plan" and outcome.plan is not None and outcome.plan.steps:
            tool_names = [
                step.tool_name for step in outcome.plan.steps if step.tool_name is not None
            ]
            primary_tool = tool_names[0] if tool_names else None
            if len(tool_names) > 1:
                reason = (
                    f"Lokalny model AI zaplanował zadanie wieloetapowe ({len(tool_names)} kroków: "
                    f"{', '.join(tool_names)})."
                )
            else:
                reason = (
                    f"Lokalny model AI rozpoznał intencję wywołania narzędzia '{primary_tool}'."
                )
            return {
                "route": "task",
                "source": "llm_intent",
                "tool_name": primary_tool,
                "tool_names": tool_names,
                "step_count": len(outcome.plan.steps),
                "reason": reason,
            }

        if outcome.status == "chat":
            return {
                "route": "chat",
                "source": "chat",
                "reason": outcome.reason or "Polecenie zostanie przekazane do lokalnego modelu AI.",
            }

        if outcome.status == "rejected":
            return {
                "route": "chat",
                "source": "llm_rejected",
                "rejected_tool": outcome.rejected_tool,
                "reason": outcome.reason
                or "Propozycja narzędzia z modelu AI została odrzucona przez walidację bezpieczeństwa.",
            }

        # Safe fallback to deterministic planner when LLM returns malformed JSON or provider errors.
        if task_manager.supports_command(cleaned):
            return {
                "route": "task",
                "source": "deterministic_fallback",
                "reason": (
                    "Model AI nie zwrócił poprawnej decyzji JSON lub wystąpił błąd komunikacji; "
                    "użyto bezpiecznego planera deterministycznego."
                ),
            }

        if outcome.status == "invalid_output":
            return {
                "route": "chat",
                "source": "chat",
                "reason": "Polecenie zostanie przekazane do lokalnego modelu AI.",
            }

        return {
            "route": "task",
            "source": "offline_fallback",
            "reason": (
                "Lokalny dostawca AI nie odpowiedział poprawnie; polecenie trafi do planera zadań."
            ),
        }

    # Provider unavailable -> discard any stale cached LLM plan and fall back safely.
    intent_planner.discard_cached_plan(cleaned)
    if task_manager.supports_command(cleaned):
        return {
            "route": "task",
            "source": "deterministic_fallback",
            "reason": (
                "Lokalny dostawca AI jest niedostępny; polecenie obsłuży planer deterministyczny."
            ),
        }

    return {
        "route": "task",
        "source": "offline_fallback",
        "reason": "Lokalny dostawca AI jest niedostępny; polecenie trafi do planera zadań.",
    }
