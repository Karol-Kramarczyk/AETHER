"""Central registry enforcing validation, scope checks, authorization, and verification."""

from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from aether.tools.models import (
    AuthorizationToken,
    ScopeAssessment,
    ToolError,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolSpec,
    ToolUnavailableError,
    ToolValidationError,
    ToolVerificationError,
    UnknownToolError,
)


class ToolRegistry:
    """Registry of explicitly declared AETHER tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        """Register an immutable tool specification; reject empty or duplicate names."""
        name = spec.name.strip()
        if not name:
            raise ValueError("Nazwa narzędzia nie może być pusta.")
        if name in self._tools:
            raise ValueError(f"Narzędzie '{name}' jest już zarejestrowane.")
        self._tools[name] = spec

    def get(self, name: str) -> ToolSpec:
        """Retrieve a tool specification or raise UnknownToolError."""
        spec = self._tools.get(name)
        if spec is None:
            raise UnknownToolError(f"Nieznane narzędzie: '{name}'.")
        return spec

    def list_tools(self, ctx: ToolExecutionContext) -> list[dict[str, Any]]:
        """Return metadata and real-time availability for all registered tools."""
        result: list[dict[str, Any]] = []
        for spec in self._tools.values():
            available, details = spec.availability_check(ctx)
            result.append(
                {
                    "name": spec.name,
                    "title": spec.title,
                    "description": spec.description,
                    "risk_level": spec.risk_level.value,
                    "required_capabilities": sorted(spec.required_capabilities),
                    "reversible": spec.reversible,
                    "sends_data_externally": spec.sends_data_externally,
                    "timeout_seconds": spec.timeout_seconds,
                    "available": available,
                    "availability_details": details,
                }
            )
        return result

    def validate_and_assess(
        self,
        name: str,
        raw_args: dict[str, Any],
        ctx: ToolExecutionContext,
    ) -> tuple[ToolSpec, BaseModel, ScopeAssessment]:
        """Resolve tool, check availability, validate typed args, and assess resource scope."""
        spec = self.get(name)

        available, reason = spec.availability_check(ctx)
        if not available:
            raise ToolUnavailableError(
                reason or f"Narzędzie '{name}' jest obecnie niedostępne."
            )

        if not isinstance(raw_args, dict):
            raise ToolValidationError("Argumenty narzędzia muszą być obiektem JSON.")

        try:
            parsed_args = spec.args_model.model_validate(raw_args)
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": "Nieprawidłowe argumenty"}
            loc = ".".join(str(part) for part in first_err.get("loc", ()))
            detail = f"{loc}: {first_err.get('msg')}" if loc else str(first_err.get("msg"))
            raise ToolValidationError(
                f"Nieprawidłowe argumenty narzędzia '{name}': {detail}"
            ) from exc

        assessment = spec.scope_validator(parsed_args, ctx)
        if not assessment.allowed:
            raise ToolScopeViolationError(
                assessment.denial_reason
                or f"Narzędzie '{name}' narusza dozwolony zakres zasobów."
            )

        return spec, parsed_args, assessment

    def execute(
        self,
        spec: ToolSpec,
        parsed_args: BaseModel,
        ctx: ToolExecutionContext,
        *,
        auth_token: AuthorizationToken,
        verify_token: Callable[[AuthorizationToken, str, BaseModel], None],
    ) -> dict[str, Any]:
        """Execute a tool ONLY after burning a valid PermissionManager token, then verify output."""
        verify_token(auth_token, spec.name, parsed_args)

        try:
            output = spec.handler(parsed_args, ctx)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolExecutionError(
                f"Błąd wykonania narzędzia '{spec.name}': {exc}"
            ) from exc

        verification = spec.verifier(parsed_args, output, ctx)
        if not verification.verified:
            raise ToolVerificationError(
                verification.details
                or f"Niezależna weryfikacja wyniku narzędzia '{spec.name}' nie powiodła się."
            )

        return output
