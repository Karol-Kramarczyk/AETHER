"""FastAPI router for Gemini-only AI Engine configuration, connectivity test, context, and SSE streaming."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from aether.ai.custom_prompt import MAX_INSTRUCTIONS
from aether.ai.engine import AIConfigError, AIEngine, TaskKind
from aether.ai.prompts.system import ChatModeId, PersonaId, PersonaMode, ResponseStyle
from aether.ai.providers.base import (
    AIProviderError,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.ai.protocol import ReportSplitter, VerdictOnlySplitter
from aether.api.security import require_session_token
from aether.tools.models import ToolExecutionError

router = APIRouter(
    prefix="/api/v1/ai",
    dependencies=[Depends(require_session_token)],
)


class UpdateGeminiAIConfigRequest(BaseModel):
    """Payload to update Google Gemini model and/or API key (never echoed back)."""

    model: str | None = Field(default=None, min_length=1, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False
    response_style: ResponseStyle | None = None
    persona: PersonaId | None = None
    persona_mode: PersonaMode | None = None


class ChatStreamRequest(BaseModel):
    """Payload to start a conversation turn with Google Gemini."""

    message: str = Field(..., min_length=1, max_length=8000)
    task_kind: TaskKind = "chat"
    speak: bool = Field(default=False, description="Read the reply aloud, sentence by sentence, while it streams.")
    chat_mode: ChatModeId | None = None


def _get_ai_engine(request: Request) -> AIEngine:
    return request.app.state.ai_engine


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/status")
async def get_ai_status(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return Gemini API readiness, selected model, available models, and local security notice."""
    return await engine.get_status()


class CustomInstructionsRequest(BaseModel):
    """The text itself is checked by ``CustomPrompt``; this limit only stops nonsense early."""

    instructions: str = Field(..., max_length=6000)


def _custom_prompt_view(engine: AIEngine) -> dict[str, Any]:
    custom = engine.custom_prompt
    if custom is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Własny prompt nie jest dostępny.")
    text, problem = custom.file()
    return {
        "instructions": custom.instructions(), "max_length": MAX_INSTRUCTIONS, "file_path": str(custom.path),
        "file_exists": custom.path.is_file(), "file_chars": len(text), "file_problem": problem,
        "preview": engine.system_prompt(),
    }  # fmt: skip


@router.get("/custom-prompt")
def get_custom_prompt(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """The user's own instructions and a preview of the composed prompt with secrets masked."""
    return _custom_prompt_view(engine)


@router.put("/custom-prompt")
def save_custom_prompt(
    payload: CustomInstructionsRequest, engine: AIEngine = Depends(_get_ai_engine)
) -> dict[str, Any]:
    if engine.custom_prompt is not None:
        try:
            engine.custom_prompt.save(payload.instructions)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return _custom_prompt_view(engine)


@router.post("/custom-prompt/open")
def open_custom_prompt_file(request: Request, engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Open this one fixed file in Notepad after the user's click; it is created when missing."""
    services = request.app.state.pc_services
    if services is None or engine.custom_prompt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="To działa tylko w Windows.")
    try:
        services.system.open_in_notepad(engine.custom_prompt.ensure_file())
    except (OSError, ToolExecutionError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Nie udało się otworzyć pliku promptu.") from exc
    return _custom_prompt_view(engine)


@router.get("/usage")
def get_ai_usage(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Return Gemini request/token counters of this session (numbers only, no prompt content)."""
    return engine.get_usage()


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
            response_style=payload.response_style,
            persona=payload.persona,
            persona_mode=payload.persona_mode,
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


class ExportedConversation(BaseModel):
    path: str
    filename: str


_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nie ma takiej rozmowy albo jest pusta.")


@router.get("/conversations")
def list_conversations(
    request: Request,
    query: str = Query(default="", max_length=200),
    engine: AIEngine = Depends(_get_ai_engine),
) -> dict[str, Any]:
    """Saved conversations, newest first, optionally filtered by their text."""
    return {
        "current_id": engine.current_conversation_id(),
        "conversations": request.app.state.store.list_conversations(query),
    }


@router.post("/conversations")
def start_new_conversation(engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Start an empty conversation and keep the previous one in the history."""
    return engine.new_conversation()


@router.post("/conversations/{conversation_id}/open")
def open_conversation(conversation_id: str, engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Continue an older conversation."""
    opened = engine.open_conversation(conversation_id)
    if opened is None:
        raise _NOT_FOUND
    return opened


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    if not engine.delete_conversation(conversation_id):
        raise _NOT_FOUND
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/restore")
def restore_conversation(conversation_id: str, engine: AIEngine = Depends(_get_ai_engine)) -> dict[str, Any]:
    """Undo a deletion made a moment ago."""
    if not engine.restore_conversation(conversation_id):
        raise HTTPException(status_code=409, detail="Tej rozmowy nie da się już przywrócić.")
    return {"restored": True}


class PinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pinned: bool


@router.put("/conversations/{conversation_id}/pin")
def pin_conversation(conversation_id: str, payload: PinRequest, request: Request) -> dict[str, Any]:
    if not request.app.state.store.pin_conversation(conversation_id, payload.pinned):
        raise _NOT_FOUND
    return {"pinned": payload.pinned}


@router.post("/conversations/{conversation_id}/export", response_model=ExportedConversation)
def export_conversation(
    conversation_id: str, request: Request, engine: AIEngine = Depends(_get_ai_engine)
) -> dict[str, Any]:
    """Save the conversation as a Markdown file in the AETHER workspace."""
    directory = request.app.state.tool_context.effective_workspace_dir() / "rozmowy"
    path = engine.export_conversation(conversation_id, directory)
    if path is None:
        raise _NOT_FOUND
    return ExportedConversation(path=str(path), filename=path.name).model_dump()


@router.post("/chat")
async def chat_once(
    payload: ChatStreamRequest,
    engine: AIEngine = Depends(_get_ai_engine),
) -> dict[str, Any]:
    """Run a non-streaming AI chat turn with Google Gemini."""
    try:
        return await engine.chat(payload.message, task_kind=payload.task_kind, chat_mode=payload.chat_mode)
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
    request: Request,
    engine: AIEngine = Depends(_get_ai_engine),
) -> StreamingResponse:
    """Stream a Google Gemini assistant reply as Server-Sent Events."""
    stream_iter = engine.chat_stream(payload.message, task_kind=payload.task_kind, chat_mode=payload.chat_mode)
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
        speech = None
        completed = False
        try:
            if payload.speak and not request.app.state.window_context.quiet():
                english = engine.language() == "en"
                if payload.chat_mode == "decide":
                    splitter = VerdictOnlySplitter(english=english)
                else:
                    formal = engine.get_persona_mode() == "protocol"
                    splitter = ReportSplitter(english=english) if formal else None
                speech = await run_in_threadpool(request.app.state.voice_engine.open_reply, splitter)
            yield _format_sse(first_event["event"], first_event["data"])
            async for item in stream_iter:
                if speech is not None and item["event"] == "token":
                    speech.feed(item["data"]["delta"])
                elif item["event"] == "done":
                    completed = True
                    if speech is not None:
                        speech.finish()
                    # False tells the UI that it may still read the reply with the browser voice.
                    item["data"]["speech_handled"] = speech is not None
                yield _format_sse(item["event"], item["data"])
        except AIProviderError as exc:
            yield _format_sse("error", {"detail": str(exc)})
        finally:
            if speech is not None and not completed:
                speech.cancel()  # failed or stopped by the user: do not read half a reply

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
