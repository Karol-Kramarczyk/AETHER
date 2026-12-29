"""Common AI provider contract and typed data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import AsyncIterator, Literal, Protocol, Sequence


class AIProviderError(Exception):
    """Base error raised by an AI provider adapter."""


class ProviderUnavailableError(AIProviderError):
    """Raised when the local or optional AI provider cannot be reached."""


class ModelNotFoundError(AIProviderError):
    """Raised when the requested model is not installed or available."""


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """Single message in a bounded conversation context (supports optional inline images for Gemini Vision)."""

    role: Literal["system", "user", "assistant"]
    content: str
    images: tuple[tuple[str, bytes], ...] = ()


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """Metadata describing an installed model."""

    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    family: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderHealth:
    """Readiness probe result for an AI provider."""

    provider: str
    available: bool
    base_url: str
    details: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    """Explicit capabilities supported by a provider."""

    streaming: bool
    local: bool
    requires_network: bool


@dataclass(frozen=True, slots=True)
class GenerateResult:
    """Non-streaming completion result."""

    model: str
    content: str
    done: bool = True
    eval_count: int | None = None


@dataclass(frozen=True, slots=True)
class StreamChunk:
    """Single streamed token/delta emitted by a provider."""

    model: str
    delta: str
    done: bool = False
    eval_count: int | None = None


@dataclass(frozen=True, slots=True)
class GenerationOptions:
    """Hardware-aware generation parameters."""

    temperature: float = 0.3
    num_ctx: int = 4096
    keep_alive: str = "15m"
    json_mode: bool = False
    num_predict: int | None = None
    extra: dict[str, object] = field(default_factory=dict)


class AIProvider(Protocol):
    """Common provider interface defined in README.md §12.4."""

    @property
    def name(self) -> str: ...

    async def health_check(self) -> ProviderHealth: ...

    def capabilities(self) -> ProviderCapabilities: ...

    async def list_models(self) -> list[ModelInfo]: ...

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        options: GenerationOptions | None = None,
    ) -> GenerateResult: ...

    def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        options: GenerationOptions | None = None,
    ) -> AsyncIterator[StreamChunk]: ...

    async def close(self) -> None: ...
