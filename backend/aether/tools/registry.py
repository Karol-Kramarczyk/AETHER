"""Central registry enforcing validation, scope checks, authorization, and verification."""

from __future__ import annotations

import json
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from aether.tools.models import (
    AuthorizationToken,
    RiskLevel,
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


_COMPACT_TYPE_NAMES: dict[str, str] = {
    "string": "str",
    "integer": "int",
    "number": "num",
    "boolean": "bool",
    "array": "list",
    "object": "obj",
}
_ROUTER_HIDDEN_OPTIONAL_FIELDS = frozenset(
    {
        "allow_cloud",
        "save_screenshot",
        "max_results",
        "max_bytes",
        "timeout_seconds",
        "working_subdir",
        "modifies_files",
        "snap_position",
        "pid",
        "sort_by",
        "limit",
        "element_selector",
        "automation_id",
        "control_type",
        "submit_enter",
        "max_depth",
        "max_nodes",
        "headless",
        "max_chars",
        "max_links",
        "value",
        "region_ref",
        "inflected",
        "note_id",
    }
)


def _build_args_schema(args_model: type[BaseModel]) -> dict[str, Any]:
    """Generate a clean, compact JSON Schema from a tool's Pydantic argument model."""
    raw = args_model.model_json_schema()
    clean_props: dict[str, Any] = {}
    for key, val in raw.get("properties", {}).items():
        if isinstance(val, dict) and "router_hint" in val:
            clean_props[key] = {k: v for k, v in val.items() if k != "router_hint"}
        else:
            clean_props[key] = val
    schema: dict[str, Any] = {
        "type": raw.get("type", "object"),
        "properties": clean_props,
        "additionalProperties": raw.get("additionalProperties", False),
    }
    if "required" in raw:
        schema["required"] = raw["required"]
    if "$defs" in raw:
        schema["$defs"] = raw["$defs"]
    return schema


def _build_compact_args(args_model: type[BaseModel]) -> dict[str, str]:
    """Generate a minimal {arg: type_or_allowed_values} mapping for the LLM router prompt."""
    raw = args_model.model_json_schema()
    props = raw.get("properties", {})
    required = set(raw.get("required", ()))
    compact: dict[str, str] = {}
    for field_name, prop in props.items():
        if field_name not in required and field_name in _ROUTER_HIDDEN_OPTIONAL_FIELDS:
            continue
        if not isinstance(prop, dict):
            continue
        hint = prop.get("router_hint")
        if isinstance(hint, str) and hint.strip():
            val_desc = hint.strip()
        elif isinstance(prop.get("enum"), list) and prop["enum"]:
            val_desc = "|".join(str(v) for v in prop["enum"])
        elif (
            isinstance(prop.get("pattern"), str)
            and prop["pattern"].startswith("^(")
            and prop["pattern"].endswith(")$")
        ):
            val_desc = prop["pattern"][2:-2]
        else:
            raw_type = str(prop.get("type", "str"))
            val_desc = _COMPACT_TYPE_NAMES.get(raw_type, raw_type)
        key = field_name if field_name in required else f"{field_name}?"
        compact[key] = val_desc
    return compact


class ToolRegistry:
    """Registry of explicitly declared AETHER tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.on_executed: Callable[[str], None] | None = None  # receives only the name of the tool

    def register(self, spec: ToolSpec) -> None:
        """Register an immutable tool specification; reject empty or duplicate names."""
        name = spec.name.strip()
        if not name:
            raise ValueError("Nazwa narzędzia nie może być pusta.")
        if name in self._tools:
            raise ValueError(f"Narzędzie '{name}' jest już zarejestrowane.")
        self._tools[name] = spec

    def unregister(self, name: str) -> bool:
        """Remove a registered tool by name (used when disabling/revoking plugins)."""
        return self._tools.pop(name.strip(), None) is not None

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
                    "short_description": spec.short_description or spec.description,
                    "examples": list(spec.examples),
                    "args_schema": _build_args_schema(spec.args_model),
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

    def build_tool_catalog(
        self,
        ctx: ToolExecutionContext | None = None,
        *,
        include_r4: bool = False,
        include_unavailable: bool = False,
    ) -> list[dict[str, Any]]:
        """Build a structured JSON-serializable tool catalog for LLM-first routing and inspection.

        Each entry contains ``name``, ``short_description``, colloquial Polish ``examples``,
        ``args_schema`` (from Pydantic ``args_model``), and read-only ``risk_level`` metadata.
        """
        catalog: list[dict[str, Any]] = []
        for spec in self._tools.values():
            if not include_r4 and spec.risk_level == RiskLevel.R4:
                continue
            if ctx is not None and not include_unavailable:
                available, _ = spec.availability_check(ctx)
                if not available:
                    continue
            catalog.append(
                {
                    "name": spec.name,
                    "short_description": spec.short_description or spec.description,
                    "examples": list(spec.examples),
                    "args_schema": _build_args_schema(spec.args_model),
                    "risk_level": spec.risk_level.value,
                }
            )
        return catalog

    def export_tool_catalog_json(
        self,
        ctx: ToolExecutionContext | None = None,
        *,
        include_r4: bool = False,
        include_unavailable: bool = False,
        indent: int | None = None,
    ) -> str:
        """Export the structured tool catalog as a UTF-8 JSON string."""
        catalog = self.build_tool_catalog(
            ctx,
            include_r4=include_r4,
            include_unavailable=include_unavailable,
        )
        return json.dumps(catalog, ensure_ascii=False, indent=indent)

    def get_eligible_specs(
        self,
        ctx: ToolExecutionContext | None = None,
        *,
        include_r4: bool = False,
        include_unavailable: bool = False,
    ) -> list[ToolSpec]:
        """Return currently registered ToolSpecs filtered by R4 and availability rules."""
        eligible: list[ToolSpec] = []
        for spec in self._tools.values():
            if not include_r4 and spec.risk_level == RiskLevel.R4:
                continue
            if ctx is not None and not include_unavailable:
                available, _ = spec.availability_check(ctx)
                if not available:
                    continue
            eligible.append(spec)
        return eligible

    def build_router_tool_catalog(
        self,
        ctx: ToolExecutionContext | None = None,
        *,
        include_r4: bool = False,
        include_unavailable: bool = False,
        max_examples: int = 2,
        allowed_names: list[str] | tuple[str, ...] | None = None,
    ) -> list[dict[str, Any]]:
        """Build an ultra-compact tool catalog specifically for small local LLM routers (e.g. 3B on 4 GB VRAM).

        Each entry keeps only ``name``, one-sentence Polish ``desc``, minimal ``args``, and 1–2 colloquial ``examples``.
        Strictly excludes R4 and unavailable tools by default.
        When ``allowed_names`` is provided, preserves its ranking order and includes only those eligible tools.
        """
        eligible = self.get_eligible_specs(
            ctx,
            include_r4=include_r4,
            include_unavailable=include_unavailable,
        )
        if allowed_names is not None:
            eligible_by_name = {spec.name: spec for spec in eligible}
            ordered_specs = [
                eligible_by_name[name]
                for name in allowed_names
                if name in eligible_by_name
            ]
        else:
            ordered_specs = eligible

        catalog: list[dict[str, Any]] = []
        limit = max(1, max_examples)
        for spec in ordered_specs:
            catalog.append(
                {
                    "name": spec.name,
                    "desc": spec.short_description or spec.description,
                    "args": _build_compact_args(spec.args_model),
                    "examples": list(spec.examples[:limit]),
                }
            )
        return catalog

    def export_router_tool_catalog_json(
        self,
        ctx: ToolExecutionContext | None = None,
        *,
        include_r4: bool = False,
        include_unavailable: bool = False,
        max_examples: int = 2,
        allowed_names: list[str] | tuple[str, ...] | None = None,
    ) -> str:
        """Export the ultra-compact router tool catalog as a minified UTF-8 JSON string."""
        catalog = self.build_router_tool_catalog(
            ctx,
            include_r4=include_r4,
            include_unavailable=include_unavailable,
            max_examples=max_examples,
            allowed_names=allowed_names,
        )
        return json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))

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

        if self.on_executed is not None:
            self.on_executed(spec.name)
        return output
