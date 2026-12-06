"""AI Engine coordinator managing local providers, model selection, context, and streaming."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable

from aether.ai.prompts.system import STAGE3_SYSTEM_PROMPT
from aether.ai.providers.base import (
    AIProvider,
    AIProviderError,
    ChatMessage,
    GenerationOptions,
    ModelInfo,
    ModelNotFoundError,
    ProviderUnavailableError,
)
from aether.ai.routing.router import (
    DEFAULT_LOCAL_MODEL,
    RECOMMENDED_MODELS,
    ModelRouter,
    TaskKind,
)
from aether.database.sqlite_store import SQLiteStore

DEFAULT_CONVERSATION_ID = "default"
MAX_CONTEXT_MESSAGES = 16


class AIEngine:
    """High-level local-first AI coordinator."""

    def __init__(
        self,
        store: SQLiteStore,
        provider: AIProvider,
        *,
        router: ModelRouter | None = None,
        session_id_provider: Callable[[], str] | None = None,
        memory_context_provider: Callable[[], str] | None = None,
        default_model: str = DEFAULT_LOCAL_MODEL,
    ) -> None:
        self._store = store
        self._provider = provider
        self._router = router or ModelRouter()
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._memory_context_provider = memory_context_provider
        self._default_model = default_model

    def get_configured_model(self) -> str:
        """Return the configured active model name from SQLite or default."""
        return self._store.get_setting("ai.model", self._default_model) or self._default_model

    def set_configured_model(self, model_name: str) -> str:
        """Validate and persist the configured local model name."""
        cleaned = model_name.strip()
        if not cleaned or len(cleaned) > 120:
            raise ValueError("Nazwa modelu musi zawierać od 1 do 120 znaków.")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("Nazwa modelu nie może zawierać spacji.")
        self._store.set_setting("ai.model", cleaned)
        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="ai_model_changed",
            source="aether.ai",
            message=f"Zmieniono skonfigurowany model lokalny na: {cleaned}",
            session_id=session_id if session_id != "uninitialized" else None,
        )
        return cleaned

    async def is_provider_available(self) -> bool:
        """Lightweight readiness probe used by command routing."""
        return (await self._provider.health_check()).available

    async def generate_intent_completion(
        self, system_prompt: str, user_command: str
    ) -> str | None:
        """Run a low-temperature JSON-mode local completion for LLM-first intent classification."""
        try:
            health = await self._provider.health_check()
            if not health.available:
                return None
            available_models = await self._provider.list_models()
            decision = self._router.select_model(
                task_kind="intent",
                configured_model=self.get_configured_model(),
                available_models=available_models,
            )
            opts = GenerationOptions(
                temperature=0.0,
                num_ctx=min(decision.options.num_ctx, 3072),
                keep_alive=decision.options.keep_alive,
                json_mode=True,
                extra={"num_predict": 380},
            )
            result = await self._provider.generate(
                [
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content=user_command),
                ],
                model=decision.model,
                options=opts,
            )
            return result.content
        except (AIProviderError, TimeoutError, ValueError, RuntimeError):
            return None

    async def get_status(self) -> dict[str, Any]:
        """Return provider readiness, configured model, installed models, and hardware tips."""
        configured_model = self.get_configured_model()
        health = await self._provider.health_check()
        caps = self._provider.capabilities()
        models: list[ModelInfo] = []
        model_available = False
        routing_warning: str | None = None
        status_message = health.details

        if health.available:
            try:
                models = await self._provider.list_models()
                decision = self._router.select_model(
                    task_kind="chat",
                    configured_model=configured_model,
                    available_models=models,
                )
                model_available = True
                routing_warning = decision.warning
                status_message = f"Lokalny model '{decision.model}' jest gotowy."
            except ModelNotFoundError as exc:
                status_message = str(exc)
            except AIProviderError as exc:
                status_message = str(exc)

        return {
            "provider": self._provider.name,
            "provider_available": health.available,
            "base_url": health.base_url,
            "configured_model": configured_model,
            "model_available": model_available,
            "ready": health.available and model_available,
            "status_message": status_message,
            "routing_warning": routing_warning,
            "capabilities": asdict(caps),
            "cloud_enabled": False,
            "installed_models": [asdict(m) for m in models],
            "recommended_models": list(RECOMMENDED_MODELS),
        }

    def get_current_conversation(self, conversation_id: str = DEFAULT_CONVERSATION_ID) -> dict[str, Any]:
        """Load persisted conversation messages from SQLite."""
        conv = self._store.ensure_conversation(conversation_id)
        messages = self._store.list_messages(conversation_id, limit=50)
        return {
            "conversation": conv,
            "messages": messages,
        }

    def clear_conversation(self, conversation_id: str = DEFAULT_CONVERSATION_ID) -> dict[str, Any]:
        """Clear current conversation history and reinitialize cleanly."""
        self._store.delete_conversation(conversation_id)
        conv = self._store.ensure_conversation(conversation_id)
        return {
            "conversation": conv,
            "messages": [],
        }

    async def chat_stream(
        self,
        user_message: str,
        *,
        conversation_id: str = DEFAULT_CONVERSATION_ID,
        task_kind: TaskKind = "chat",
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream a local AI response while maintaining bounded SQLite conversation context."""
        cleaned = user_message.strip()
        if not cleaned:
            raise ValueError("Wiadomość nie może być pusta.")

        configured_model = self.get_configured_model()
        health = await self._provider.health_check()
        if not health.available:
            raise ProviderUnavailableError(
                health.details
                or "Lokalny dostawca AI (Ollama) jest niedostępny. Zainstaluj i uruchom Ollamę lokalnie."
            )

        available_models = await self._provider.list_models()
        decision = self._router.select_model(
            task_kind=task_kind,
            configured_model=configured_model,
            available_models=available_models,
        )

        self._store.ensure_conversation(conversation_id)
        # Only completed, verified turns are persisted: the user message is stored together
        # with the assistant reply, so failed/aborted streams leave no orphaned context.
        history = self._store.list_messages(conversation_id, limit=MAX_CONTEXT_MESSAGES - 1)
        user_msg_id = str(uuid.uuid4())
        provisional_user_msg = {
            "id": user_msg_id,
            "conversation_id": conversation_id,
            "role": "user",
            "content": cleaned,
            "model": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        system_content = STAGE3_SYSTEM_PROMPT
        if self._memory_context_provider is not None:
            mem_ctx = self._memory_context_provider().strip()
            if mem_ctx:
                system_content = f"{STAGE3_SYSTEM_PROMPT}\n\n{mem_ctx}"

        prompt_messages: list[ChatMessage] = [
            ChatMessage(role="system", content=system_content),
            *[
                ChatMessage(
                    role=m["role"] if m["role"] in {"user", "assistant"} else "user",
                    content=m["content"],
                )
                for m in history
            ],
            ChatMessage(role="user", content=cleaned),
        ]

        yield {
            "event": "meta",
            "data": {
                "conversation_id": conversation_id,
                "user_message": provisional_user_msg,
                "model": decision.model,
                "fits_vram": decision.fits_vram,
                "warning": decision.warning,
            },
        }

        collected_chunks: list[str] = []
        eval_count: int | None = None

        async for chunk in self._provider.stream(
            prompt_messages,
            model=decision.model,
            options=decision.options,
        ):
            if chunk.delta:
                collected_chunks.append(chunk.delta)
                yield {
                    "event": "token",
                    "data": {
                        "delta": chunk.delta,
                        "model": chunk.model,
                    },
                }
            if chunk.eval_count is not None:
                eval_count = chunk.eval_count

        full_reply = "".join(collected_chunks).strip()
        if not full_reply:
            raise AIProviderError("Lokalny model zwrócił pustą odpowiedź — tura nie została zapisana.")

        self._store.add_message(
            message_id=user_msg_id,
            conversation_id=conversation_id,
            role="user",
            content=cleaned,
            model=None,
        )
        assistant_msg_record = self._store.add_message(
            message_id=str(uuid.uuid4()),
            conversation_id=conversation_id,
            role="assistant",
            content=full_reply,
            model=decision.model,
        )
        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="ai_chat_completed",
            source="aether.ai",
            message=f"Odpowiedź lokalnego AI ({decision.model})",
            session_id=session_id if session_id != "uninitialized" else None,
        )

        yield {
            "event": "done",
            "data": {
                "conversation_id": conversation_id,
                "assistant_message": assistant_msg_record,
                "model": decision.model,
                "eval_count": eval_count,
            },
        }

    async def close(self) -> None:
        await self._provider.close()
