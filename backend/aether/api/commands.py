"""Hybrid command routing endpoint: deterministic planner -> local LLM intent -> chat."""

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
    """Classify a command using deterministic fast-path first, then local LLM JSON intent.

    - ``task`` (deterministic): known pattern in ``RuleBasedTaskPlanner``.
    - ``task`` (llm_intent): local LLM selected a registered tool validated by Pydantic/ToolRegistry
      (still enforced by PermissionManager R0-R4 when executed).
    - ``chat``: conversational query or invalid/non-tool LLM output when local AI is reachable.
    - ``task`` (offline_fallback): local AI is unreachable, so TaskManager gives honest unsupported feedback.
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

    if task_manager.supports_command(cleaned):
        return {
            "route": "task",
            "source": "deterministic",
            "reason": "Polecenie ma deterministyczną implementację w planerze zadań.",
        }

    if await ai_engine.is_provider_available():
        llm_plan = await intent_planner.classify_command(cleaned)
        if llm_plan is not None and llm_plan.steps:
            return {
                "route": "task",
                "source": "llm_intent",
                "tool_name": llm_plan.steps[0].tool_name,
                "reason": (
                    f"Lokalny model AI rozpoznał intencję wywołania narzędzia "
                    f"'{llm_plan.steps[0].tool_name}'."
                ),
            }
        return {
            "route": "chat",
            "source": "chat",
            "reason": "Polecenie zostanie przekazane do lokalnego modelu AI.",
        }

    return {
        "route": "task",
        "source": "offline_fallback",
        "reason": "Lokalny dostawca AI jest niedostępny; polecenie trafi do planera zadań.",
    }
