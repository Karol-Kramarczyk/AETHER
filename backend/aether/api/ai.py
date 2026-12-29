"""FastAPI router for Gemini-only AI Engine configuration, connectivity test, context, and SSE streaming."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from aether.ai.engine import AIConfigError, AIEngine, TaskKind
from aether.ai.providers.base import (
    AIProviderError,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.api.security import require_session_token

router = APIRouter(
    prefix="/api/v1/ai",
    dependencies=[Depends(require_session_token)],
)


class UpdateGeminiAIConfigRequest(BaseModel):
    """Payload to update Google Gemini model and/or API key (never echoed back)."""

    model: str | None = Field(default=None, min_length=1, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False


class ChatStreamRequest(BaseModel):
    """Payload to start a conversation turn with Google Gemini."""

    message: str = Field(..., min_length=1, max_length=8000)
    task_kind: TaskKind = "chat"


def _get_ai_engine(request: Request) -> AIEngine:
    return request.app.state.ai_engine


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/status")
async def get_ai_status(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return Gemini API readiness, selected model, available models, and local security notice."""
    return await engine.get_status()


@router.post("/config")
async def update_ai_config(
    payload: UpdateGeminiAIConfigRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> dict[str, Any]:
    """Persist Gemini model and/or API key in SecretStore and return updated AI status."""
    try:
        engine.update_config(
            model=payload.model,
            api_key=payload.api_key,
            clear_api_key=payload.clear_api_key,
        )
    except AIConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return await engine.get_status()


@router.post("/test")
async def test_ai_connection(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Test connectivity and API key against Google AI Studio / Gemini API."""
    return await engine.test_connection()


@router.get("/conversations/current")
def get_current_conversation(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return the persisted conversation context from SQLite."""
    return engine.get_current_conversation()


@router.delete("/conversations/current")
def clear_current_conversation(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Reset the active conversation context in SQLite."""
    return engine.clear_conversation()


@router.post("/chat")
async def chat_once(
    payload: ChatStreamRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> dict[str, Any]:
    """Run a non-streaming AI chat turn with Google Gemini."""
    try:
        return await engine.chat(payload.message, task_kind=payload.task_kind)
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


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatStreamRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> StreamingResponse:
    """Stream a Google Gemini assistant reply as Server-Sent Events."""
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
