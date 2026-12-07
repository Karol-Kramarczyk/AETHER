"""AI Engine coordinator managing local-first Ollama, optional cloud Gemini provider, context, and streaming."""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Literal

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
from aether.ai.providers.gemini import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GEMINI_MODELS,
    normalize_gemini_model_name,
)
from aether.ai.routing.router import (
    DEFAULT_KEEP_ALIVE,
    DEFAULT_LOCAL_MODEL,
    INTENT_ROUTER_NUM_CTX,
    INTENT_ROUTER_NUM_PREDICT,
    RECOMMENDED_MODELS,
    ModelRouter,
    TaskKind,
)
from aether.config.logging_setup import redact_text
from aether.config.secrets import SecretStore
from aether.database.sqlite_store import SQLiteStore

_logger = logging.getLogger("aether.ai.engine")

DEFAULT_CONVERSATION_ID = "default"
MAX_CONTEXT_MESSAGES = 16
GEMINI_INTENT_MAX_OUTPUT_TOKENS = 1024

GEMINI_API_KEY_SECRET = "gemini_api_key"
SETTING_ACTIVE_PROVIDER = "ai.active_provider"
SETTING_CLOUD_GEMINI_ENABLED = "ai.cloud.gemini.enabled"
SETTING_CLOUD_GEMINI_MODEL = "ai.cloud.gemini.model"
CLOUD_TRANSMISSION_NOTICE = (
    "Aktywny tryb chmurowy (Google Gemini): treść poleceń i rozmów jest przesyłana poza komputer "
    "do Google AI Studio."
)

ActiveAIProviderName = Literal["ollama", "gemini"]


@dataclass(frozen=True, slots=True)
class IntentCompletionResult:
    """Structured result of an intent-router LLM completion including active provider and redacted error."""

    content: str | None
    provider: ActiveAIProviderName
    model: str | None = None
    error: str | None = None


class CloudConfigError(ValueError):
    """Raised when an invalid optional cloud AI configuration transition is requested."""


class AIEngine:
    """High-level local-first AI coordinator with optional disabled-by-default cloud Gemini adapter."""

    def __init__(
        self,
        store: SQLiteStore,
        provider: AIProvider,
        *,
        router: ModelRouter | None = None,
        session_id_provider: Callable[[], str] | None = None,
        memory_context_provider: Callable[[], str] | None = None,
        default_model: str = DEFAULT_LOCAL_MODEL,
        cloud_provider: AIProvider | None = None,
        secret_store: SecretStore | None = None,
    ) -> None:
        self._store = store
        self._provider = provider
        self._cloud_provider = cloud_provider
        self._secret_store = secret_store
        self._router = router or ModelRouter()
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._memory_context_provider = memory_context_provider
        self._default_model = default_model
        self._cached_cloud_models: list[str] = list(DEFAULT_GEMINI_MODELS)
        self._last_cloud_error: str | None = None

    def get_configured_model(self) -> str:
        """Return the configured active local model name from SQLite or default."""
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

    @property
    def cloud_provider(self) -> AIProvider | None:
        """Return the configured optional cloud AI provider adapter, if present."""
        return self._cloud_provider

    def is_cloud_enabled(self) -> bool:
        """Return True only when the user has explicitly enabled the optional Gemini cloud provider."""
        return (self._store.get_setting(SETTING_CLOUD_GEMINI_ENABLED, "false") or "false").lower() == "true"

    def is_cloud_key_configured(self) -> bool:
        """Return True if a Gemini API key is stored in the local SecretStore."""
        if self._secret_store is None:
            return False
        return self._secret_store.has_secret(GEMINI_API_KEY_SECRET)

    def get_cloud_model(self) -> str:
        """Return the configured optional Gemini model name from SQLite or default."""
        return self._store.get_setting(SETTING_CLOUD_GEMINI_MODEL, DEFAULT_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL

    def get_active_provider_name(self) -> ActiveAIProviderName:
        """Return the active provider ('ollama' by default; 'gemini' only when enabled and configured)."""
        desired = (self._store.get_setting(SETTING_ACTIVE_PROVIDER, "ollama") or "ollama").strip().lower()
        if (
            desired == "gemini"
            and self._cloud_provider is not None
            and self.is_cloud_enabled()
            and self.is_cloud_key_configured()
        ):
            return "gemini"
        return "ollama"

    def is_cloud_active(self) -> bool:
        """Return True when requests are actively routed to the external Gemini cloud provider."""
        return self.get_active_provider_name() == "gemini"

    def get_cloud_notice(self) -> str | None:
        """Return an explicit external data transmission notice when cloud AI is active."""
        return CLOUD_TRANSMISSION_NOTICE if self.is_cloud_active() else None

    async def get_cloud_status(self, *, probe_network: bool = False) -> dict[str, Any]:
        """Return safe non-secret cloud provider metadata (never includes the API key)."""
        enabled = self.is_cloud_enabled()
        key_configured = self.is_cloud_key_configured()
        selected_model = self.get_cloud_model()
        storage_backend = (
            self._secret_store.storage_backend if self._secret_store is not None else "unavailable"
        )
        available_models = list(self._cached_cloud_models or DEFAULT_GEMINI_MODELS)
        if selected_model not in available_models:
            available_models.insert(0, selected_model)

        cloud_status: Literal["disabled", "not_configured", "ready", "error"]
        warning: str | None = None

        if not enabled:
            cloud_status = "disabled"
        elif not key_configured or self._cloud_provider is None:
            cloud_status = "not_configured"
            warning = "Dodaj klucz API Google AI Studio, aby korzystać z Google Gemini."
        elif probe_network:
            health = await self._cloud_provider.health_check()
            if health.available:
                cloud_status = "ready"
                self._last_cloud_error = None
                try:
                    models = await self._cloud_provider.list_models()
                    if models:
                        self._cached_cloud_models = [m.name for m in models]
                        available_models = list(self._cached_cloud_models)
                        if selected_model not in available_models:
                            available_models.insert(0, selected_model)
                except AIProviderError:
                    pass
            else:
                cloud_status = "error"
                warning = health.details or "Nie udało się połączyć z Google Gemini API."
                self._last_cloud_error = warning
        else:
            if self._last_cloud_error:
                cloud_status = "error"
                warning = self._last_cloud_error
            else:
                cloud_status = "ready"

        return {
            "provider": "gemini",
            "enabled": enabled,
            "api_key_configured": key_configured,
            "storage_backend": storage_backend,
            "selected_model": selected_model,
            "available_models": available_models,
            "status": cloud_status,
            "warning": warning,
        }

    def update_cloud_config(
        self,
        *,
        enabled: bool | None = None,
        active_provider: ActiveAIProviderName | None = None,
        model: str | None = None,
        api_key: str | None = None,
        clear_api_key: bool = False,
    ) -> None:
        """Validate and persist optional cloud Gemini preferences and API key (never in SQLite/logs)."""
        if model is not None:
            cleaned_model = normalize_gemini_model_name(model)
        else:
            cleaned_model = None

        if api_key is not None and not clear_api_key and api_key.strip():
            cleaned_key: str | None = api_key.strip()
            if any(ch.isspace() for ch in cleaned_key):
                raise CloudConfigError("Klucz API nie może zawierać spacji ani znaków nowej linii.")
            if self._secret_store is None:
                raise CloudConfigError("Magazyn sekretów nie jest dostępny w tej konfiguracji.")
        else:
            cleaned_key = None

        enabled_after = self.is_cloud_enabled() if enabled is None else bool(enabled)
        if clear_api_key:
            key_after = False
        elif cleaned_key is not None:
            key_after = True
        else:
            key_after = self.is_cloud_key_configured()

        if active_provider == "gemini":
            if self._cloud_provider is None:
                raise CloudConfigError("Adapter Google Gemini nie jest dostępny.")
            if not enabled_after:
                raise CloudConfigError(
                    "Aby aktywować Google Gemini, najpierw włącz opcjonalnego providera chmurowego."
                )
            if not key_after:
                raise CloudConfigError(
                    "Aby aktywować Google Gemini, skonfiguruj najpierw klucz API Google AI Studio."
                )

        # Apply secret changes outside SQLite.
        if clear_api_key and self._secret_store is not None:
            self._secret_store.delete_secret(GEMINI_API_KEY_SECRET)
            self._last_cloud_error = None
        elif cleaned_key is not None and self._secret_store is not None:
            self._secret_store.set_secret(GEMINI_API_KEY_SECRET, cleaned_key)
            self._last_cloud_error = None

        # Persist non-secret preferences in SQLite.
        if enabled is not None:
            self._store.set_setting(SETTING_CLOUD_GEMINI_ENABLED, "true" if enabled else "false")
            if not enabled:
                self._last_cloud_error = None

        if cleaned_model is not None:
            self._store.set_setting(SETTING_CLOUD_GEMINI_MODEL, cleaned_model)

        if active_provider is not None:
            self._store.set_setting(SETTING_ACTIVE_PROVIDER, active_provider)
        elif not enabled_after or not key_after:
            # Automatically revert to local-first Ollama if cloud was disabled or key cleared.
            self._store.set_setting(SETTING_ACTIVE_PROVIDER, "ollama")

        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="ai_cloud_config_updated",
            source="aether.ai",
            message=(
                f"Zaktualizowano konfigurację chmury Google Gemini "
                f"(enabled={enabled_after}, active_provider={self.get_active_provider_name()}, "
                f"model={self.get_cloud_model()}, key_configured={self.is_cloud_key_configured()})"
            ),
            session_id=session_id if session_id != "uninitialized" else None,
        )

    async def test_cloud_connection(self) -> dict[str, Any]:
        """Probe Google Gemini API with the configured secret key and return structured diagnostics."""
        selected_model = self.get_cloud_model()
        if self._cloud_provider is None:
            return {
                "ok": False,
                "provider": "gemini",
                "model": selected_model,
                "message": "Adapter Google Gemini nie jest dostępny.",
                "models": list(DEFAULT_GEMINI_MODELS),
            }
        if not self.is_cloud_key_configured():
            return {
                "ok": False,
                "provider": "gemini",
                "model": selected_model,
                "message": "Klucz API Google Gemini nie jest skonfigurowany.",
                "models": list(DEFAULT_GEMINI_MODELS),
            }

        health = await self._cloud_provider.health_check()
        if not health.available:
            msg = health.details or "Nie udało się połączyć z Google Gemini API."
            self._last_cloud_error = msg
            return {
                "ok": False,
                "provider": "gemini",
                "model": selected_model,
                "message": msg,
                "models": list(self._cached_cloud_models or DEFAULT_GEMINI_MODELS),
            }

        self._last_cloud_error = None
        model_names = list(DEFAULT_GEMINI_MODELS)
        try:
            fetched = await self._cloud_provider.list_models()
            if fetched:
                model_names = [m.name for m in fetched]
                self._cached_cloud_models = list(model_names)
        except AIProviderError:
            pass

        return {
            "ok": True,
            "provider": "gemini",
            "model": selected_model,
            "message": health.details or "Połączenie z Google AI Studio (Gemini API) działa poprawnie.",
            "models": model_names,
        }

    async def is_provider_available(self) -> bool:
        """Lightweight readiness probe for the currently active AI provider."""
        if self.is_cloud_active() and self._cloud_provider is not None:
            return (await self._cloud_provider.health_check()).available
        return (await self._provider.health_check()).available

    async def generate_intent_completion_detailed(
        self, system_prompt: str, user_command: str
    ) -> IntentCompletionResult:
        """Run a low-temperature JSON-mode completion against the active provider (Gemini or Ollama)."""
        active_provider = self.get_active_provider_name()
        try:
            if active_provider == "gemini" and self._cloud_provider is not None:
                cloud_model = self.get_cloud_model()
                opts = GenerationOptions(
                    temperature=0.0,
                    num_ctx=INTENT_ROUTER_NUM_CTX,
                    num_predict=GEMINI_INTENT_MAX_OUTPUT_TOKENS,
                    json_mode=True,
                )
                result = await self._cloud_provider.generate(
                    [
                        ChatMessage(role="system", content=system_prompt),
                        ChatMessage(role="user", content=user_command),
                    ],
                    model=cloud_model,
                    options=opts,
                )
                content = result.content.strip() if isinstance(result.content, str) else ""
                if not content:
                    return IntentCompletionResult(
                        content=None,
                        provider="gemini",
                        model=cloud_model,
                        error="empty_response",
                    )
                return IntentCompletionResult(
                    content=content,
                    provider="gemini",
                    model=cloud_model,
                )

            # list_models() probes /api/tags directly and raises ProviderUnavailableError if offline,
            # avoiding a redundant health_check() HTTP round-trip on every routed command.
            available_models = await self._provider.list_models()
            decision = self._router.select_model(
                task_kind="intent",
                configured_model=self.get_configured_model(),
                available_models=available_models,
            )
            opts = GenerationOptions(
                temperature=0.0,
                num_ctx=min(decision.options.num_ctx, INTENT_ROUTER_NUM_CTX),
                num_predict=decision.options.num_predict or INTENT_ROUTER_NUM_PREDICT,
                keep_alive=decision.options.keep_alive or DEFAULT_KEEP_ALIVE,
                json_mode=True,
            )
            result = await self._provider.generate(
                [
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content=user_command),
                ],
                model=decision.model,
                options=opts,
            )
            content = result.content.strip() if isinstance(result.content, str) else ""
            if not content:
                return IntentCompletionResult(
                    content=None,
                    provider="ollama",
                    model=decision.model,
                    error="empty_response",
                )
            return IntentCompletionResult(
                content=content,
                provider="ollama",
                model=decision.model,
            )
        except (AIProviderError, TimeoutError, ValueError, RuntimeError) as exc:
            safe_err = redact_text(str(exc)) or type(exc).__name__
            _logger.warning(
                "Intent completion failed for provider=%s: %s",
                active_provider,
                safe_err,
            )
            return IntentCompletionResult(
                content=None,
                provider=active_provider,
                model=self.get_cloud_model() if active_provider == "gemini" else self.get_configured_model(),
                error=safe_err,
            )

    async def generate_intent_completion(
        self, system_prompt: str, user_command: str
    ) -> str | None:
        """Run a low-temperature JSON-mode completion for LLM-first intent classification."""
        detailed = await self.generate_intent_completion_detailed(system_prompt, user_command)
        return detailed.content

    async def generate_vision_explanation(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        allow_cloud: bool = False,
    ) -> tuple[str | None, str | None, bool]:
        """Generate a concise Vision OCR explanation strictly respecting allow_cloud.

        - When ``allow_cloud=False`` (default), NEVER transmits Vision data to cloud even if
          Gemini is active for chat; uses local Ollama only if available.
        - When ``allow_cloud=True``, uses Gemini only if enabled and configured.
        Returns ``(text, model_used, used_cloud)``.
        """
        try:
            if allow_cloud:
                if (
                    self._cloud_provider is None
                    or not self.is_cloud_enabled()
                    or not self.is_cloud_key_configured()
                ):
                    return None, None, False
                cloud_model = self.get_cloud_model()
                result = await self._cloud_provider.generate(
                    [
                        ChatMessage(role="system", content=system_prompt),
                        ChatMessage(role="user", content=user_prompt),
                    ],
                    model=cloud_model,
                    options=GenerationOptions(temperature=0.2, extra={"max_output_tokens": 220}),
                )
                return result.content.strip() or None, cloud_model, True

            health = await self._provider.health_check()
            if not health.available:
                return None, None, False
            available_models = await self._provider.list_models()
            decision = self._router.select_model(
                task_kind="chat",
                configured_model=self.get_configured_model(),
                available_models=available_models,
            )
            result = await self._provider.generate(
                [
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content=user_prompt),
                ],
                model=decision.model,
                options=GenerationOptions(
                    temperature=0.2,
                    num_ctx=min(decision.options.num_ctx, 3072),
                    keep_alive=decision.options.keep_alive,
                    extra={"num_predict": 220},
                ),
            )
            return result.content.strip() or None, decision.model, False
        except (AIProviderError, TimeoutError, ValueError, RuntimeError):
            return None, None, False

    async def get_status(self) -> dict[str, Any]:
        """Return active provider readiness, local models, hardware tips, and optional cloud status."""
        active_provider = self.get_active_provider_name()
        cloud_active = active_provider == "gemini"
        cloud_notice = self.get_cloud_notice()
        cloud_info = await self.get_cloud_status(probe_network=cloud_active)

        configured_local_model = self.get_configured_model()
        local_health = await self._provider.health_check()
        local_models: list[ModelInfo] = []
        local_model_available = False
        local_routing_warning: str | None = None
        local_status_message = local_health.details

        if local_health.available:
            try:
                local_models = await self._provider.list_models()
                decision = self._router.select_model(
                    task_kind="chat",
                    configured_model=configured_local_model,
                    available_models=local_models,
                )
                local_model_available = True
                local_routing_warning = decision.warning
                local_status_message = f"Lokalny model '{decision.model}' jest gotowy."
            except ModelNotFoundError as exc:
                local_status_message = str(exc)
            except AIProviderError as exc:
                local_status_message = str(exc)

        if cloud_active and self._cloud_provider is not None:
            caps = self._cloud_provider.capabilities()
            cloud_ready = cloud_info["status"] == "ready"
            selected_cloud_model = cloud_info["selected_model"]
            cloud_msg = (
                f"Provider chmurowy Google Gemini ('{selected_cloud_model}') jest aktywny."
                if cloud_ready
                else (cloud_info["warning"] or "Provider chmurowy Google Gemini wymaga uwagi.")
            )
            return {
                "provider": "gemini",
                "active_provider": "gemini",
                "provider_available": cloud_ready,
                "base_url": getattr(self._cloud_provider, "base_url", ""),
                "configured_model": selected_cloud_model,
                "model_available": cloud_ready,
                "ready": cloud_ready,
                "status_message": cloud_msg,
                "routing_warning": cloud_info["warning"],
                "capabilities": asdict(caps),
                "cloud_enabled": cloud_info["enabled"],
                "cloud_active": True,
                "cloud_notice": cloud_notice,
                "cloud": cloud_info,
                "installed_models": [asdict(m) for m in local_models],
                "recommended_models": list(RECOMMENDED_MODELS),
            }

        caps = self._provider.capabilities()
        return {
            "provider": self._provider.name,
            "active_provider": "ollama",
            "provider_available": local_health.available,
            "base_url": local_health.base_url,
            "configured_model": configured_local_model,
            "model_available": local_model_available,
            "ready": local_health.available and local_model_available,
            "status_message": local_status_message,
            "routing_warning": local_routing_warning,
            "capabilities": asdict(caps),
            "cloud_enabled": cloud_info["enabled"],
            "cloud_active": False,
            "cloud_notice": None,
            "cloud": cloud_info,
            "installed_models": [asdict(m) for m in local_models],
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

    def _build_prompt_messages(
        self,
        cleaned_user_message: str,
        *,
        conversation_id: str,
    ) -> tuple[str, dict[str, Any], list[ChatMessage]]:
        self._store.ensure_conversation(conversation_id)
        history = self._store.list_messages(conversation_id, limit=MAX_CONTEXT_MESSAGES - 1)
        user_msg_id = str(uuid.uuid4())
        provisional_user_msg = {
            "id": user_msg_id,
            "conversation_id": conversation_id,
            "role": "user",
            "content": cleaned_user_message,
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
            ChatMessage(role="user", content=cleaned_user_message),
        ]
        return user_msg_id, provisional_user_msg, prompt_messages

    async def _resolve_active_chat_target(
        self, task_kind: TaskKind
    ) -> tuple[AIProvider, str, str, bool, bool, str | None, GenerationOptions]:
        """Resolve the active provider, model, cloud flags, and generation options."""
        if self.is_cloud_active() and self._cloud_provider is not None:
            cloud_model = self.get_cloud_model()
            temp = 0.15 if task_kind == "planning" else 0.35
            opts = GenerationOptions(temperature=temp, num_ctx=8192)
            return (
                self._cloud_provider,
                "gemini",
                cloud_model,
                True,
                True,
                None,
                opts,
            )

        configured_model = self.get_configured_model()
        available_models = await self._provider.list_models()
        decision = self._router.select_model(
            task_kind=task_kind,
            configured_model=configured_model,
            available_models=available_models,
        )
        return (
            self._provider,
            self._provider.name,
            decision.model,
            False,
            decision.fits_vram,
            decision.warning,
            decision.options,
        )

    async def chat(
        self,
        user_message: str,
        *,
        conversation_id: str = DEFAULT_CONVERSATION_ID,
        task_kind: TaskKind = "chat",
    ) -> dict[str, Any]:
        """Execute a non-streaming AI turn against the active local or optional cloud provider."""
        cleaned = user_message.strip()
        if not cleaned:
            raise ValueError("Wiadomość nie może być pusta.")

        (
            active_adapter,
            provider_name,
            selected_model,
            is_cloud,
            _fits_vram,
            _warning,
            options,
        ) = await self._resolve_active_chat_target(task_kind)

        user_msg_id, _provisional, prompt_messages = self._build_prompt_messages(
            cleaned, conversation_id=conversation_id
        )

        result = await active_adapter.generate(
            prompt_messages,
            model=selected_model,
            options=options,
        )
        full_reply = result.content.strip()
        if not full_reply:
            raise AIProviderError("Model AI zwrócił pustą odpowiedź — tura nie została zapisana.")

        user_record = self._store.add_message(
            message_id=user_msg_id,
            conversation_id=conversation_id,
            role="user",
            content=cleaned,
            model=None,
        )
        assistant_record = self._store.add_message(
            message_id=str(uuid.uuid4()),
            conversation_id=conversation_id,
            role="assistant",
            content=full_reply,
            model=selected_model,
        )
        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="ai_chat_completed",
            source="aether.ai",
            message=(
                f"Odpowiedź AI ({'chmura ' if is_cloud else 'lokalne '}{provider_name}/{selected_model})"
            ),
            session_id=session_id if session_id != "uninitialized" else None,
        )

        return {
            "conversation_id": conversation_id,
            "user_message": user_record,
            "assistant_message": assistant_record,
            "model": selected_model,
            "provider": provider_name,
            "is_cloud": is_cloud,
            "cloud_notice": CLOUD_TRANSMISSION_NOTICE if is_cloud else None,
            "eval_count": result.eval_count,
        }

    async def chat_stream(
        self,
        user_message: str,
        *,
        conversation_id: str = DEFAULT_CONVERSATION_ID,
        task_kind: TaskKind = "chat",
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream an AI response (local Ollama or optional Gemini cloud) while maintaining SQLite context."""
        cleaned = user_message.strip()
        if not cleaned:
            raise ValueError("Wiadomość nie może być pusta.")

        (
            active_adapter,
            provider_name,
            selected_model,
            is_cloud,
            fits_vram,
            warning,
            options,
        ) = await self._resolve_active_chat_target(task_kind)

        # Only completed, verified turns are persisted: the user message is stored together
        # with the assistant reply, so failed/aborted streams leave no orphaned context.
        user_msg_id, provisional_user_msg, prompt_messages = self._build_prompt_messages(
            cleaned, conversation_id=conversation_id
        )

        yield {
            "event": "meta",
            "data": {
                "conversation_id": conversation_id,
                "user_message": provisional_user_msg,
                "model": selected_model,
                "provider": provider_name,
                "is_cloud": is_cloud,
                "cloud_notice": CLOUD_TRANSMISSION_NOTICE if is_cloud else None,
                "fits_vram": fits_vram,
                "warning": warning,
            },
        }

        collected_chunks: list[str] = []
        eval_count: int | None = None

        async for chunk in active_adapter.stream(
            prompt_messages,
            model=selected_model,
            options=options,
        ):
            if chunk.delta:
                collected_chunks.append(chunk.delta)
                yield {
                    "event": "token",
                    "data": {
                        "delta": chunk.delta,
                        "model": chunk.model,
                        "provider": provider_name,
                        "is_cloud": is_cloud,
                    },
                }
            if chunk.eval_count is not None:
                eval_count = chunk.eval_count

        full_reply = "".join(collected_chunks).strip()
        if not full_reply:
            raise AIProviderError("Model AI zwrócił pustą odpowiedź — tura nie została zapisana.")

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
            model=selected_model,
        )
        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="ai_chat_completed",
            source="aether.ai",
            message=(
                f"Odpowiedź AI ({'chmura ' if is_cloud else 'lokalne '}{provider_name}/{selected_model})"
            ),
            session_id=session_id if session_id != "uninitialized" else None,
        )

        yield {
            "event": "done",
            "data": {
                "conversation_id": conversation_id,
                "assistant_message": assistant_msg_record,
                "model": selected_model,
                "provider": provider_name,
                "is_cloud": is_cloud,
                "eval_count": eval_count,
            },
        }

    async def close(self) -> None:
        await self._provider.close()
        if self._cloud_provider is not None:
            await self._cloud_provider.close()
