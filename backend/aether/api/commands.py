"""Command routing endpoint: decides between deterministic tasks and local AI conversation.

Routing lives in the backend so the planner remains the single source of truth
about which commands have a real, executable implementation.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from aether.ai.engine import AIEngine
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
    """Return which pipeline should handle the command.

    - ``task``: the deterministic planner has a real plan (e.g. system diagnostics), or
      no AI provider is reachable — the task pipeline then reports honestly that the
      command is unsupported instead of pretending to understand it.
    - ``chat``: the local AI provider is reachable; the AI Engine answers (and clearly
      reports a missing model if the configured one is not installed).
    """
    task_manager: TaskManager = request.app.state.task_manager
    ai_engine: AIEngine = request.app.state.ai_engine

    cleaned = payload.command.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Polecenie nie może być puste.",
        )

    if task_manager.supports_command(cleaned):
        route: CommandRoute = "task"
        reason = "Polecenie ma deterministyczną implementację w planerze zadań."
    elif await ai_engine.is_provider_available():
        route = "chat"
        reason = "Polecenie zostanie przekazane do lokalnego modelu AI."
    else:
        route = "task"
        reason = "Lokalny dostawca AI jest niedostępny; polecenie trafi do planera zadań."

    return {"route": route, "reason": reason}
