"""Gemini-only AI Engine coordinator managing Google AI Studio API, context, secret redaction, and SSE streaming."""

from __future__ import annotations

import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Literal

from aether.ai import protocol
from aether.ai.custom_prompt import CustomPrompt
from aether.ai.prompts.system import (
    ChatModeId,
    DEFAULT_PERSONA,
    DEFAULT_PERSONA_MODE,
    PERSONA_MODES,
    PersonaMode,
    DEFAULT_RESPONSE_STYLE,
    PERSONAS,
    PersonaId,
    RESPONSE_STYLES,
    ResponseStyle,
    build_chat_system_prompt,
    in_language,
)
from aether.ai.providers.base import (
    AIProvider,
    AIProviderError,
    ChatMessage,
    GenerationOptions,
    ProviderUnavailableError,
)
from aether.ai.providers.gemini import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GEMINI_MODELS,
    normalize_gemini_model_name,
)
from aether.config.logging_setup import redact_text
from aether.config.secrets import SecretStore
from aether.database.sqlite_store import SQLiteStore

_logger = logging.getLogger("aether.ai.engine")

TaskKind = Literal["chat", "intent", "planning"]

DEFAULT_CONVERSATION_ID = "default"
DEFAULT_CONVERSATION_TITLE = "Rozmowa AETHER"
SETTING_CURRENT_CONVERSATION = "ai.current_conversation_id"
MAX_CONTEXT_MESSAGES = 16
#: Longer than the button is shown, because a slow click or request must still work.
UNDO_SECONDS = 60
GEMINI_INTENT_MAX_OUTPUT_TOKENS = 1024

GEMINI_API_KEY_SECRET = "gemini_api_key"
SETTING_GEMINI_MODEL = "ai.cloud.gemini.model"
SETTING_RESPONSE_STYLE = "ai.response_style"
SETTING_PERSONA = "ai.persona"
SETTING_PERSONA_MODE = "ai.persona_mode"
LOCAL_EXECUTION_NOTICE = (
    "Wykonywanie narzędzi, Permission Manager (R0–R4) i izolowany Sandbox Python (-I) "
    "działają w 100% lokalnie na Twoim komputerze."
)
GEMINI_PRIVACY_NOTICE = (
    "Treść poleceń (po lokalnym maskowaniu sekretów) trafia do Google Gemini API; "
    "wykonywanie narzędzi i uprawnienia R0–R4 pozostają w 100% lokalne."
)
MISSING_API_KEY_MESSAGE = (
    "Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Ustawienia → AI / Gemini."
)


class AIConfigError(ValueError):
    """Raised when Gemini API configuration is invalid or incomplete."""


@dataclass(frozen=True, slots=True)
class IntentCompletionResult:
    """Detailed outcome of a single-call JSON intent completion."""

    content: str | None
    provider: str
    model: str
    error: str | None = None


def _pick_preferred_free_tier_model(models: list[str]) -> str:
    """Select the best available default model from the live Gemini API model list."""
    if not models:
        return DEFAULT_GEMINI_MODEL
    for preferred in DEFAULT_GEMINI_MODELS:
        if preferred in models:
            return preferred
    for name in models:
        lowered = name.lower()
        if "flash-lite" in lowered:
            return name
    for name in models:
        lowered = name.lower()
        if "flash" in lowered:
            return name
    return models[0]


class AIEngine:
    """Coordinates Gemini API chat, JSON intent routing, conversation persistence, and secret masking."""

    def __init__(
        self,
        store: SQLiteStore,
        provider: AIProvider,
        *,
        session_id_provider: Callable[[], str] | None = None,
        memory_context_provider: Callable[[], str] | None = None,
        default_model: str = DEFAULT_GEMINI_MODEL,
        secret_store: SecretStore | None = None,
        extra_secrets_provider: Callable[[], tuple[str, ...]] | None = None,
    ) -> None:
        self._store = store
        self._removed_conversation: tuple[str, dict[str, list[dict[str, Any]]], float] | None = None
        self._provider = provider
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._memory_context_provider = memory_context_provider
        # A window rule may change the length of replies for a while without touching the saved setting.
        self.style_override: Callable[[], ResponseStyle | None] = lambda: None
        self.language: Callable[[], str] = lambda: "pl"
        self.custom_prompt: CustomPrompt | None = None
        self._default_model = default_model or DEFAULT_GEMINI_MODEL
        self._secret_store = secret_store
        self._extra_secrets_provider = extra_secrets_provider or (lambda: ())
        self._cached_models: list[str] = []
        self._last_error: str | None = None
        self.last_vision_error: str | None = None

    def bind_event_loop(self) -> None:
        """Mark the running loop as the owner of the provider's pooled HTTP connections."""
        bind = getattr(self._provider, "bind_home_loop", None)
        if callable(bind):
            bind()

    def get_usage(self) -> dict[str, Any]:
        """Return request/token counters for this backend session (never any prompt content)."""
        snapshot = getattr(self._provider, "usage_snapshot", None)
        usage = snapshot() if callable(snapshot) else {}
        return {
            "requests": int(usage.get("requests", 0)),
            "failed_requests": int(usage.get("failed_requests", 0)),
            "prompt_tokens": int(usage.get("prompt_tokens", 0)),
            "output_tokens": int(usage.get("output_tokens", 0)),
            "total_tokens": int(usage.get("total_tokens", 0)),
        }

    @property
    def provider(self) -> AIProvider:
        """Return the configured Gemini AI provider adapter."""
        return self._provider

    def _collect_extra_secrets(self) -> tuple[str, ...]:
        secrets: list[str] = []
        try:
            for item in self._extra_secrets_provider():
                if isinstance(item, str) and len(item) >= 6:
                    secrets.append(item)
        except Exception:
            pass
        if self._secret_store is not None:
            key = self._secret_store.get_secret(GEMINI_API_KEY_SECRET)
            if key:
                secrets.append(key)
        return tuple(secrets)

    def redact_for_cloud(self, text: str) -> str:
        """Mask secrets and runtime tokens before sending text to Gemini API or logging."""
        return redact_text(text, extra_secrets=self._collect_extra_secrets())

    def is_api_key_configured(self) -> bool:
        """Return True when a Gemini API key is present in SecretStore or injected provider."""
        if self._secret_store is not None and self._secret_store.has_secret(GEMINI_API_KEY_SECRET):
            return True
        has_key_fn = getattr(self._provider, "has_api_key", None)
        if callable(has_key_fn):
            return bool(has_key_fn())
        return False

    def get_configured_model(self) -> str:
        """Return the active Gemini model persisted in SQLite or the default fallback."""
        saved = self._store.get_setting(SETTING_GEMINI_MODEL, "")
        if saved and saved.strip():
            return saved.strip()
        return self._default_model

    def get_response_style(self) -> ResponseStyle:
        """Return the saved length of chat replies (short by default)."""
        saved = self._store.get_setting(SETTING_RESPONSE_STYLE, "")
        return next((style for style in RESPONSE_STYLES if style == saved), DEFAULT_RESPONSE_STYLE)

    def get_persona(self) -> PersonaId:
        """Return the saved assistant persona (konkret by default)."""
        saved = self._store.get_setting(SETTING_PERSONA, "")
        return next((p for p in PERSONAS if p == saved), DEFAULT_PERSONA)

    def get_persona_mode(self) -> PersonaMode:
        """How AETHER speaks: "protocol" unless the user chose another manner. Read on every use, so a change works at once."""
        saved = self._store.get_setting(SETTING_PERSONA_MODE, "")
        return next((mode for mode in PERSONA_MODES if mode == saved), DEFAULT_PERSONA_MODE)

    def _finished(self, reply: str) -> str:
        """The answer as it is saved: in the Protocol manner also when the model forgot about it."""
        return protocol.tidy(reply) if self.get_persona_mode() == "protocol" else reply

    def get_active_provider_name(self) -> str:
        """Always returns 'gemini' in Gemini-only architecture."""
        return "gemini"

    def set_configured_model(self, model: str) -> str:
        """Validate and persist a new active Gemini model."""
        cleaned = normalize_gemini_model_name(model)
        self._store.set_setting(SETTING_GEMINI_MODEL, cleaned)
        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="ai_model_changed",
            source="aether.ai",
            message=f"Zmieniono aktywny model Google Gemini na: {cleaned}",
            session_id=session_id if session_id != "uninitialized" else None,
        )
        return cleaned

    def update_config(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        clear_api_key: bool = False,
        response_style: ResponseStyle | None = None,
        persona: PersonaId | None = None,
        persona_mode: PersonaMode | None = None,
    ) -> None:
        """Validate and persist Gemini model preference and/or API key (never stored in SQLite/logs)."""
        cleaned_model: str | None = None
        if model is not None:
            cleaned_model = normalize_gemini_model_name(model)

        cleaned_key: str | None = None
        if api_key is not None and not clear_api_key and api_key.strip():
            cleaned_key = api_key.strip()
            if any(ch.isspace() for ch in cleaned_key):
                raise AIConfigError("Klucz API nie może zawierać spacji ani znaków nowej linii.")
            if self._secret_store is None:
                raise AIConfigError("Magazyn sekretów nie jest dostępny w tej konfiguracji.")

        if clear_api_key and self._secret_store is not None:
            self._secret_store.delete_secret(GEMINI_API_KEY_SECRET)
            self._last_error = None
            self._cached_models = []
        elif cleaned_key is not None and self._secret_store is not None:
            self._secret_store.set_secret(GEMINI_API_KEY_SECRET, cleaned_key)
            self._last_error = None

        if cleaned_model is not None:
            self._store.set_setting(SETTING_GEMINI_MODEL, cleaned_model)
        if response_style is not None:
            self._store.set_setting(SETTING_RESPONSE_STYLE, response_style)
        if persona is not None:
            self._store.set_setting(SETTING_PERSONA, persona)
        if persona_mode is not None:
            self._store.set_setting(SETTING_PERSONA_MODE, persona_mode)

        session_id = self._session_id_provider()
        resolved_session = session_id if session_id != "uninitialized" else None
        key_note = (
            "usunięto klucz API"
            if clear_api_key
            else ("zaktualizowano klucz API" if cleaned_key is not None else "bez zmian klucza")
        )
        self._store.record_event(
            event_type="gemini_ai_config_updated",
            source="aether.ai",
            message=(
                f"Zaktualizowano konfigurację Google Gemini "
                f"(model={self.get_configured_model()}, {key_note})."
            ),
            session_id=resolved_session,
        )

    async def test_connection(self) -> dict[str, Any]:
        """Verify Gemini API connectivity/key and refresh available models from Google AI Studio."""
        selected_model = self.get_configured_model()
        if not self.is_api_key_configured():
            return {
                "ok": False,
                "provider": "gemini",
                "model": selected_model,
                "message": MISSING_API_KEY_MESSAGE,
                "models": [],
            }

        health = await self._provider.health_check()
        if not health.available:
            msg = health.details or "Nie udało się połączyć z Google Gemini API."
            self._last_error = msg
            return {
                "ok": False,
                "provider": "gemini",
                "model": selected_model,
                "message": msg,
                "models": list(self._cached_models or DEFAULT_GEMINI_MODELS),
            }

        self._last_error = None
        available_models = list(self._cached_models or DEFAULT_GEMINI_MODELS)
        live_models: list[str] = []
        try:
            models = await self._provider.list_models()
            if models:
                live_models = [m.name for m in models]
                self._cached_models = list(live_models)
                available_models = list(live_models)
        except AIProviderError:
            pass

        # If the user hasn't saved a valid live model (or saved a retired model not in live list),
        # automatically pick the best available Free Tier model from the fetched API list.
        active_model = selected_model
        if live_models and selected_model not in live_models:
            saved_explicit = self._store.get_setting(SETTING_GEMINI_MODEL, "")
            if not saved_explicit or selected_model == "gemini-2.5-flash":
                active_model = _pick_preferred_free_tier_model(live_models)
                self._store.set_setting(SETTING_GEMINI_MODEL, active_model)
            else:
                available_models.insert(0, selected_model)

        session_id = self._session_id_provider()
        self._store.record_event(
            event_type="gemini_ai_connection_tested",
            source="aether.ai",
            message=f"Test połączenia Google Gemini zakończony sukcesem (model={active_model}).",
            session_id=session_id if session_id != "uninitialized" else None,
        )
        return {
            "ok": True,
            "provider": "gemini",
            "model": active_model,
            "message": health.details or "Połączenie z Google AI Studio (Gemini API) działa poprawnie.",
            "models": available_models,
        }

    async def is_provider_available(self) -> bool:
        """Return True if Gemini API key is configured and health_check succeeds."""
        if not self.is_api_key_configured():
            return False
        return (await self._provider.health_check()).available

    async def get_status(self, *, probe_network: bool = False) -> dict[str, Any]:
        """Return non-secret Gemini AI status, available models, and local security notice."""
        key_configured = self.is_api_key_configured()
        selected_model = self.get_configured_model()
        storage_backend = (
            self._secret_store.storage_backend if self._secret_store is not None else "injected"
        )
        available_models = list(self._cached_models or DEFAULT_GEMINI_MODELS)
        if selected_model not in available_models:
            available_models.insert(0, selected_model)

        status_kind: Literal["not_configured", "ready", "error"]
        warning: str | None = None

        if not key_configured:
            status_kind = "not_configured"
            status_message = MISSING_API_KEY_MESSAGE
            ready = False
        elif probe_network:
            health = await self._provider.health_check()
            if health.available:
                status_kind = "ready"
                self._last_error = None
                try:
                    models = await self._provider.list_models()
                    if models:
                        self._cached_models = [m.name for m in models]
                        available_models = list(self._cached_models)
                        if selected_model not in available_models:
                            available_models.insert(0, selected_model)
                except AIProviderError:
                    pass
                status_message = f"Połączono z Google Gemini API (model: {selected_model})."
                ready = True
            else:
                status_kind = "error"
                warning = health.details or "Nie udało się połączyć z Google Gemini API."
                self._last_error = warning
                status_message = warning
                ready = False
        else:
            if self._last_error:
                status_kind = "error"
                warning = self._last_error
                status_message = self._last_error
                ready = False
            else:
                status_kind = "ready"
                status_message = f"Google Gemini API gotowe (model: {selected_model})."
                ready = True

        caps = self._provider.capabilities()
        return {
            "provider": "gemini",
            "api_key_configured": key_configured,
            "storage_backend": storage_backend,
            "base_url": getattr(self._provider, "base_url", ""),
            "configured_model": selected_model,
            "selected_model": selected_model,
            "available_models": available_models,
            "provider_available": ready,
            "model_available": ready,
            "ready": ready,
            "status": status_kind,
            "status_message": status_message,
            "warning": warning,
            "response_style": self.get_response_style(),
            "persona": self.get_persona(),
            "persona_mode": self.get_persona_mode(),
            "privacy_notice": GEMINI_PRIVACY_NOTICE,
            "local_execution_notice": LOCAL_EXECUTION_NOTICE,
            "capabilities": asdict(caps),
        }

    async def generate_intent_completion_detailed(
        self, system_prompt: str, user_command: str
    ) -> IntentCompletionResult:
        """Run a low-temperature JSON-mode intent classification call against GeminiProvider."""
        selected_model = self.get_configured_model()
        if not self.is_api_key_configured():
            return IntentCompletionResult(
                content=None,
                provider="gemini",
                model=selected_model,
                error="missing_api_key",
            )
        try:
            opts = GenerationOptions(
                temperature=0.0,
                num_predict=GEMINI_INTENT_MAX_OUTPUT_TOKENS,
                json_mode=True,
            )
            result = await self._provider.generate(
                [
                    ChatMessage(role="system", content=self.redact_for_cloud(system_prompt)),
                    ChatMessage(role="user", content=self.redact_for_cloud(user_command)),
                ],
                model=selected_model,
                options=opts,
            )
            content = result.content.strip() if isinstance(result.content, str) else ""
            if not content:
                return IntentCompletionResult(
                    content=None,
                    provider="gemini",
                    model=selected_model,
                    error="empty_response",
                )
            return IntentCompletionResult(
                content=content,
                provider="gemini",
                model=selected_model,
            )
        except (AIProviderError, TimeoutError, ValueError, RuntimeError) as exc:
            safe_err = self.redact_for_cloud(str(exc)) or type(exc).__name__
            _logger.warning("Gemini intent completion failed: %s", safe_err)
            return IntentCompletionResult(
                content=None,
                provider="gemini",
                model=selected_model,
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
        image_bytes: bytes | None = None,
        mime_type: str = "image/png",
    ) -> tuple[str | None, str | None, bool]:
        """Generate a Vision explanation via Google Gemini Vision API when allow_cloud=True.

        - When ``allow_cloud=False``, NEVER transmits Vision data to Gemini API.
        - When ``allow_cloud=True`` and Gemini key is configured, sends inline PNG/JPEG image
          (when provided) + redacted prompt directly to Gemini Vision API (no Tesseract required).
        Returns ``(text, model_used, used_cloud)``.
        """
        if not allow_cloud or not self.is_api_key_configured():
            self.last_vision_error = "Klucz API Gemini nie jest skonfigurowany." if allow_cloud else None
            return None, None, False
        self.last_vision_error = None
        system_prompt = in_language(system_prompt, self.language())
        try:
            model = self.get_configured_model()
            images = ((mime_type or "image/png", image_bytes),) if image_bytes else ()
            result = await self._provider.generate(
                [
                    ChatMessage(role="system", content=self.redact_for_cloud(system_prompt)),
                    ChatMessage(
                        role="user",
                        content=self.redact_for_cloud(user_prompt),
                        images=images,
                    ),
                ],
                model=model,
                options=GenerationOptions(temperature=0.2, extra={"max_output_tokens": 2048}),
            )
            text = result.content.strip()
            if not text:
                self.last_vision_error = "Gemini zwróciło pustą odpowiedź."
            return text or None, model, True
        except (AIProviderError, TimeoutError, ValueError, RuntimeError) as exc:
            self.last_vision_error = self.redact_for_cloud(str(exc)) or type(exc).__name__
            _logger.warning("Gemini Vision request failed: %s", type(exc).__name__)
            return None, None, False

    def generate_vision_explanation_sync(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        image_bytes: bytes | None = None,
        mime_type: str = "image/png",
    ) -> tuple[str | None, str | None, bool]:
        """Synchronous bridge for ToolRegistry worker threads to invoke Gemini Vision API."""
        import asyncio

        coro = self.generate_vision_explanation(
            system_prompt,
            user_prompt,
            allow_cloud=True,
            image_bytes=image_bytes,
            mime_type=mime_type,
        )
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        # Called from a thread that already runs a loop: use a helper thread, never block-wait on itself.
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def generate_text_sync(self, system_prompt: str, user_prompt: str) -> tuple[str, str]:
        """One-off reply for a tool running on a worker thread; returns (text, model)."""
        import asyncio

        if not self.is_api_key_configured():
            raise ProviderUnavailableError(MISSING_API_KEY_MESSAGE)
        model = self.get_configured_model()
        result = asyncio.run(
            self._provider.generate(
                [
                    ChatMessage(role="system", content=in_language(system_prompt, self.language())),
                    ChatMessage(role="user", content=self.redact_for_cloud(user_prompt)),
                ],
                model=model,
                options=GenerationOptions(temperature=0.2, num_predict=1024),
            )
        )
        if not result.content.strip():
            raise AIProviderError("Google Gemini zwróciło pustą odpowiedź.")
        return result.content.strip(), result.model or model

    # -- conversation history ----------------------------------------------------------------

    def current_conversation_id(self) -> str:
        return self._store.get_setting(SETTING_CURRENT_CONVERSATION, "") or DEFAULT_CONVERSATION_ID

    def new_conversation(self) -> dict[str, Any]:
        """Start an empty conversation; the previous one stays in the history."""
        current = self.current_conversation_id()
        if self._store.list_messages(current, limit=1):
            current = str(uuid.uuid4())
            self._store.set_setting(SETTING_CURRENT_CONVERSATION, current)
        return self.get_current_conversation(current)

    def open_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        if self._store.get_conversation(conversation_id) is None:
            return None
        self._store.set_setting(SETTING_CURRENT_CONVERSATION, conversation_id)
        return self.get_current_conversation(conversation_id)

    def delete_conversation(self, conversation_id: str) -> bool:
        if self._store.get_conversation(conversation_id) is None:
            return False
        removed = self._store.delete_conversation(conversation_id)
        # Only in memory and only until the next one, so that "Usuń" still really deletes.
        self._removed_conversation = (conversation_id, removed, time.monotonic())
        if conversation_id == self.current_conversation_id():
            self._store.set_setting(SETTING_CURRENT_CONVERSATION, str(uuid.uuid4()))
        return True

    def restore_conversation(self, conversation_id: str) -> bool:
        """Undo the latest ``delete_conversation``, for up to ``UNDO_SECONDS``."""
        kept, self._removed_conversation = self._removed_conversation, None
        if kept is None or kept[0] != conversation_id or time.monotonic() - kept[2] > UNDO_SECONDS:
            return False
        self._store.restore_conversation(kept[1])
        return True

    def export_conversation(self, conversation_id: str, directory: Path) -> Path | None:
        """Write the conversation as Markdown with secrets masked; never overwrites a file."""
        conversation = self._store.get_conversation(conversation_id)
        messages = self._store.all_messages(conversation_id)
        if conversation is None or not messages:
            return None
        lines = [f"# {self.redact_for_cloud(conversation['title'])}", ""]
        for message in messages:
            when = datetime.fromisoformat(message["created_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
            who = "Ty" if message["role"] == "user" else "AETHER"
            lines += [f"## {who} · {when}", "", self.redact_for_cloud(message["content"]), ""]
        directory.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w-]+", "-", self.redact_for_cloud(conversation["title"]).lower()).strip("-_")[:50] or "rozmowa"
        stem = f"{conversation['created_at'][:10]}-{slug}"
        for number in range(1, 1000):
            path = directory / f"{stem}{'' if number == 1 else f'-{number}'}.md"
            try:
                with path.open("x", encoding="utf-8") as file:
                    file.write("\n".join(lines))
                return path
            except FileExistsError:
                continue
        raise OSError("Za dużo plików o tej samej nazwie.")

    def get_current_conversation(self, conversation_id: str | None = None) -> dict[str, Any]:
        """Load persisted conversation messages from SQLite."""
        conversation_id = conversation_id or self.current_conversation_id()
        conv = self._store.ensure_conversation(conversation_id)
        messages = self._store.list_messages(conversation_id, limit=50)
        return {
            "conversation": conv,
            "messages": messages,
        }

    def clear_conversation(self, conversation_id: str | None = None) -> dict[str, Any]:
        """Clear current conversation history and reinitialize cleanly."""
        conversation_id = conversation_id or self.current_conversation_id()
        self._store.delete_conversation(conversation_id)
        conv = self._store.ensure_conversation(conversation_id)
        return {
            "conversation": conv,
            "messages": [],
        }

    def system_prompt(self, chat_mode: ChatModeId | None = None) -> str:
        """Exactly what is sent with a question, secrets already masked; also shown in Settings."""
        memory = self._memory_context_provider() if self._memory_context_provider is not None else ""
        content = build_chat_system_prompt(
            self.style_override() or self.get_response_style(),
            persona=self.get_persona(),
            persona_mode=self.get_persona_mode(),
            chat_mode=chat_mode,
            memory_context=memory,
            language=self.language(),
            custom=self.custom_prompt.text() if self.custom_prompt else "",
        )
        return self.redact_for_cloud(content)

    def _build_prompt_messages(
        self,
        cleaned_user_message: str,
        *,
        conversation_id: str,
        chat_mode: ChatModeId | None = None,
    ) -> tuple[str, dict[str, Any], list[ChatMessage]]:
        conversation = self._store.ensure_conversation(conversation_id)
        if conversation.get("title") == DEFAULT_CONVERSATION_TITLE:
            title = " ".join(self.redact_for_cloud(cleaned_user_message).split())
            self._store.rename_conversation(conversation_id, title if len(title) <= 60 else f"{title[:59]}…")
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
        prompt_messages: list[ChatMessage] = [
            ChatMessage(role="system", content=self.system_prompt(chat_mode)),
            *[
                ChatMessage(
                    role=m["role"] if m["role"] in {"user", "assistant"} else "user",
                    content=self.redact_for_cloud(m["content"]),
                )
                for m in history
            ],
            ChatMessage(role="user", content=self.redact_for_cloud(cleaned_user_message)),
        ]
        return user_msg_id, provisional_user_msg, prompt_messages

    def _resolve_chat_target(self, task_kind: TaskKind) -> tuple[str, GenerationOptions]:
        if not self.is_api_key_configured():
            raise ProviderUnavailableError(MISSING_API_KEY_MESSAGE)
        selected_model = self.get_configured_model()
        temp = 0.15 if task_kind == "planning" else 0.35
        return selected_model, GenerationOptions(temperature=temp, num_ctx=8192)

    async def chat(
        self,
        user_message: str,
        *,
        conversation_id: str | None = None,
        task_kind: TaskKind = "chat",
        chat_mode: ChatModeId | None = None,
    ) -> dict[str, Any]:
        """Execute a non-streaming AI turn against Google Gemini API."""
        cleaned = user_message.strip()
        if not cleaned:
            raise ValueError("Wiadomość nie może być pusta.")
        conversation_id = conversation_id or self.current_conversation_id()

        selected_model, options = self._resolve_chat_target(task_kind)
        user_msg_id, _provisional, prompt_messages = self._build_prompt_messages(
            cleaned, conversation_id=conversation_id, chat_mode=chat_mode
        )

        result = await self._provider.generate(
            prompt_messages,
            model=selected_model,
            options=options,
        )
        full_reply = self._finished(result.content.strip())
        if not full_reply:
            raise AIProviderError("Google Gemini zwróciło pustą odpowiedź — tura nie została zapisana.")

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
            message=f"Odpowiedź AI (gemini/{selected_model})",
            session_id=session_id if session_id != "uninitialized" else None,
        )

        return {
            "conversation_id": conversation_id,
            "user_message": user_record,
            "assistant_message": assistant_record,
            "model": selected_model,
            "provider": "gemini",
            "eval_count": result.eval_count,
        }

    async def chat_stream(
        self,
        user_message: str,
        *,
        conversation_id: str | None = None,
        task_kind: TaskKind = "chat",
        chat_mode: ChatModeId | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream a Google Gemini response as SSE events while maintaining SQLite context."""
        cleaned = user_message.strip()
        if not cleaned:
            raise ValueError("Wiadomość nie może być pusta.")
        conversation_id = conversation_id or self.current_conversation_id()

        selected_model, options = self._resolve_chat_target(task_kind)
        user_msg_id, provisional_user_msg, prompt_messages = self._build_prompt_messages(
            cleaned, conversation_id=conversation_id, chat_mode=chat_mode
        )

        yield {
            "event": "meta",
            "data": {
                "conversation_id": conversation_id,
                "user_message": provisional_user_msg,
                "model": selected_model,
                "provider": "gemini",
                "warning": None,
            },
        }

        collected_chunks: list[str] = []
        eval_count: int | None = None

        async for chunk in self._provider.stream(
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
                        "provider": "gemini",
                    },
                }
            if chunk.eval_count is not None:
                eval_count = chunk.eval_count

        full_reply = self._finished("".join(collected_chunks).strip())
        if not full_reply:
            raise AIProviderError("Google Gemini zwróciło pustą odpowiedź — tura nie została zapisana.")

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
            message=f"Odpowiedź AI (gemini/{selected_model})",
            session_id=session_id if session_id != "uninitialized" else None,
        )

        yield {
            "event": "done",
            "data": {
                "conversation_id": conversation_id,
                "assistant_message": assistant_msg_record,
                "model": selected_model,
                "provider": "gemini",
                "eval_count": eval_count,
            },
        }

    async def close(self) -> None:
        await self._provider.close()
