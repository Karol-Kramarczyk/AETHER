"""FastAPI router for local-first AI Engine status, optional cloud Gemini config, context, and SSE streaming."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from aether.ai.engine import AIEngine, CloudConfigError
from aether.ai.heavy_brain import (
    HeavyBrainConsentExpiredError,
    HeavyBrainConsentNotFoundError,
    HeavyBrainConsentReplayError,
    HeavyBrainCoordinator,
    HeavyBrainUnavailableError,
)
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


class UpdateCloudAIConfigRequest(BaseModel):
    """Payload to configure optional Google AI Studio / Gemini cloud settings."""

    enabled: bool | None = None
    active_provider: Literal["ollama", "gemini"] | None = None
    model: str | None = Field(default=None, min_length=1, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False


class ChatStreamRequest(BaseModel):
    """Payload to start a conversation turn with the active AI model."""

    message: str = Field(..., min_length=1, max_length=8000)
    task_kind: TaskKind = "chat"


class ExecuteHeavyBrainRequest(BaseModel):
    """Payload to approve or deny a pending Heavy Brain R2 consent."""

    model_config = ConfigDict(extra="forbid")

    consent_id: str = Field(..., min_length=1, max_length=128)
    approved: bool


def _get_ai_engine(request: Request) -> AIEngine:
    return request.app.state.ai_engine


def _get_heavy_brain(request: Request) -> HeavyBrainCoordinator:
    return request.app.state.heavy_brain


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/status")
async def get_ai_status(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return active AI provider readiness, local models, and optional cloud Gemini status."""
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


@router.get("/cloud")
async def get_cloud_ai_config(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return non-secret optional cloud provider configuration and readiness (never returns API key)."""
    return await engine.get_cloud_status(probe_network=False)


@router.post("/cloud/config")
async def update_cloud_ai_config(
    payload: UpdateCloudAIConfigRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> dict[str, Any]:
    """Update optional cloud Gemini preferences and/or API key; never echoes secrets."""
    try:
        engine.update_cloud_config(
            enabled=payload.enabled,
            active_provider=payload.active_provider,
            model=payload.model,
            api_key=payload.api_key,
            clear_api_key=payload.clear_api_key,
        )
    except CloudConfigError as exc:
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


@router.post("/cloud/test")
async def test_cloud_ai_connection(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Test connectivity and credentials against Google AI Studio / Gemini API."""
    return await engine.test_cloud_connection()


@router.get("/heavy-brain/status")
def get_heavy_brain_status(
    heavy_brain: HeavyBrainCoordinator = Depends(_get_heavy_brain),
) -> dict[str, Any]:
    """Return non-secret Heavy Brain readiness, Gemini model, and local model metadata."""
    return heavy_brain.get_status()


@router.post("/heavy-brain/execute")
async def execute_heavy_brain(
    payload: ExecuteHeavyBrainRequest,
    heavy_brain: HeavyBrainCoordinator = Depends(_get_heavy_brain),
) -> dict[str, Any]:
    """Approve or deny a pending R2 Heavy Brain consent and execute 100% locally validated output."""
    try:
        if not payload.approved:
            return heavy_brain.deny_consent(payload.consent_id)
        return await heavy_brain.execute_with_consent(payload.consent_id)
    except HeavyBrainConsentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (
        HeavyBrainConsentReplayError,
        HeavyBrainConsentExpiredError,
        HeavyBrainUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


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
    """Run a non-streaming AI chat turn with explicit provider and is_cloud metadata."""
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
    """Stream an AI assistant reply as Server-Sent Events with provider & is_cloud metadata."""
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
