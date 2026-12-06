"""FastAPI router for local AI Engine status, configuration, context, and SSE streaming."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from aether.ai.engine import AIEngine
from aether.ai.providers.base import (
    AIProviderError,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.ai.routing.router import TaskKind
from aether.api.security import require_session_token

router = APIRouter(
    prefix="/api/v1/ai",
    dependencies=[Depends(require_session_token)],
)


class UpdateAIConfigRequest(BaseModel):
    """Payload to change the active local AI model."""

    model: str = Field(..., min_length=1, max_length=120)


class ChatStreamRequest(BaseModel):
    """Payload to start a streaming conversation turn with the local AI model."""

    message: str = Field(..., min_length=1, max_length=8000)
    task_kind: TaskKind = "chat"


def _get_ai_engine(request: Request) -> AIEngine:
    return request.app.state.ai_engine


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/status")
async def get_ai_status(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return local AI provider readiness, configured model, and installed models."""
    return await engine.get_status()


@router.post("/config")
async def update_ai_config(
    payload: UpdateAIConfigRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> dict[str, Any]:
    """Persist a new configured local model and return updated AI status."""
    try:
        engine.set_configured_model(payload.model)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return await engine.get_status()


@router.get("/conversations/current")
def get_current_conversation(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return the persisted conversation context from SQLite."""
    return engine.get_current_conversation()


@router.delete("/conversations/current")
def clear_current_conversation(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Reset the active conversation context in SQLite."""
    return engine.clear_conversation()


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatStreamRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> StreamingResponse:
    """Stream a local AI assistant reply as Server-Sent Events."""
    stream_iter = engine.chat_stream(payload.message, task_kind=payload.task_kind)
    try:
        first_event = await anext(stream_iter)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except ProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ModelNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    async def event_generator():
        yield _format_sse(first_event["event"], first_event["data"])
        try:
            async for item in stream_iter:
                yield _format_sse(item["event"], item["data"])
        except AIProviderError as exc:
            yield _format_sse("error", {"detail": str(exc)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
