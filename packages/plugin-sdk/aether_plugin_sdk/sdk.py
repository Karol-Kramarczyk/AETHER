"""Zero-dependency SDK for authoring AETHER 1.0 plugins compatible with python -I isolation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

ParamType = Literal["string", "integer", "number", "boolean"]
RiskLevelLiteral = Literal["R0", "R1", "R2", "R3"]


@dataclass(frozen=True, slots=True)
class Param:
    """Typed parameter specification used for manifest JSON Schema and strict runtime validation."""

    type: ParamType = "string"
    description: str = ""
    required: bool = True
    default: Any = None
    minimum: int | float | None = None
    maximum: int | float | None = None
    enum: tuple[Any, ...] | None = None

    def to_json_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {"type": self.type}
        if self.description:
            schema["description"] = self.description
        if self.default is not None:
            schema["default"] = self.default
        if self.minimum is not None:
            schema["minimum"] = self.minimum
        if self.maximum is not None:
            schema["maximum"] = self.maximum
        if self.enum is not None:
            schema["enum"] = list(self.enum)
        return schema

    def validate(self, name: str, value: Any) -> Any:
        if value is None:
            if self.default is not None:
                return self.default
            if self.required:
                raise ValueError(f"Parametr '{name}' jest wymagany.")
            return None

        if self.type == "string":
            if not isinstance(value, str):
                raise ValueError(f"Parametr '{name}' musi być ciągiem znaków (string).")
        elif self.type == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"Parametr '{name}' musi być liczbą całkowitą (integer).")
        elif self.type == "number":
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"Parametr '{name}' musi być liczbą (number).")
        elif self.type == "boolean":
            if not isinstance(value, bool):
                raise ValueError(f"Parametr '{name}' musi być wartością logiczną (boolean).")

        if self.minimum is not None and value < self.minimum:
            raise ValueError(f"Parametr '{name}' musi być >= {self.minimum}.")
        if self.maximum is not None and value > self.maximum:
            raise ValueError(f"Parametr '{name}' musi być <= {self.maximum}.")
        if self.enum is not None and value not in self.enum:
            raise ValueError(f"Parametr '{name}' musi należeć do {list(self.enum)}.")
        return value


def host_request(service: str, **params: Any) -> dict[str, Any]:
    """Ask the backend to run a host service declared in the manifest (built-in plugins only)."""
    return {"host_request": {"service": service, "params": params}}


@dataclass(slots=True)
class ToolDefinition:
    """Registered tool handler and metadata inside an AetherPlugin."""

    name: str
    title: str
    short_description: str
    handler: Callable[..., dict[str, Any]]
    examples: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    params: dict[str, Param] = field(default_factory=dict)
    sample_args: dict[str, Any] = field(default_factory=dict)
    risk_level: RiskLevelLiteral | None = None

    def to_manifest_dict(self) -> dict[str, Any]:
        properties = {k: p.to_json_schema() for k, p in self.params.items()}
        required = [k for k, p in self.params.items() if p.required and p.default is None]
        schema: dict[str, Any] = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        if required:
            schema["required"] = required
        out: dict[str, Any] = {
            "name": self.name,
            "title": self.title,
            "short_description": self.short_description,
            "examples": list(self.examples),
            "tags": list(self.tags),
            "args_schema": schema,
            "sample_args": dict(self.sample_args),
        }
        if self.risk_level is not None:
            out["risk_level"] = self.risk_level
        return out


class AetherPlugin:
    """Declarative builder for safe AETHER 1.0 plugins.

    Usage in ``plugins/<my-plugin>/plugin.py``::

        from aether_plugin_sdk import AetherPlugin, Param

        plugin = AetherPlugin(
            id="my-plugin",
            name="My Plugin",
            description="Short description.",
            risk_level="R0",
        )

        @plugin.tool(
            name="hello",
            title="Say Hello",
            short_description="Greets a user by name.",
            examples=["przywitaj Jana"],
            tags=["hello", "powitanie"],
            params={"who": Param("string", "Name to greet")},
            sample_args={"who": "AETHER"},
        )
        def hello(who: str) -> dict:
            return {"greeting": f"Cześć, {who}!", "summary": f"Przywitano {who}."}

        def run_tool(tool_name: str, args: dict) -> dict:
            return plugin.run(tool_name, args)
    """

    def __init__(
        self,
        *,
        id: str,
        name: str,
        description: str,
        version: str = "1.0.0",
        author: str = "AETHER Community",
        entrypoint: str = "plugin.py",
        risk_level: RiskLevelLiteral = "R0",
        capabilities: tuple[str, ...] | list[str] = ("pure_computation",),
        read_paths: tuple[str, ...] | list[str] = (),
        write_paths: tuple[str, ...] | list[str] = (),
        network: bool = False,
        category: str | None = None,
        icon: str | None = None,
        host_services: tuple[str, ...] | list[str] = (),
    ) -> None:
        if risk_level not in {"R0", "R1", "R2", "R3"}:
            raise ValueError("Poziom ryzyka pluginu musi należeć do R0..R3 (R4 jest zabronione).")
        self.id = id
        self.name = name
        self.description = description
        self.version = version
        self.author = author
        self.entrypoint = entrypoint
        self.risk_level = risk_level
        self.capabilities = list(capabilities)
        self.read_paths = list(read_paths)
        self.write_paths = list(write_paths)
        self.network = bool(network)
        self.category = category
        self.icon = icon
        self.host_services = list(host_services)
        self._tools: dict[str, ToolDefinition] = {}

    def tool(
        self,
        *,
        name: str,
        title: str,
        short_description: str,
        examples: list[str] | tuple[str, ...] = (),
        tags: list[str] | tuple[str, ...] = (),
        params: dict[str, Param] | None = None,
        sample_args: dict[str, Any] | None = None,
        risk_level: RiskLevelLiteral | None = None,
    ) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., dict[str, Any]]]:
        """Register a typed tool handler. ``risk_level`` may only raise the plugin's own level."""

        def _decorator(fn: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
            self._tools[name] = ToolDefinition(
                name=name,
                title=title,
                short_description=short_description,
                handler=fn,
                examples=list(examples),
                tags=list(tags),
                params=dict(params or {}),
                sample_args=dict(sample_args or {}),
                risk_level=risk_level,
            )
            return fn

        return _decorator

    def run(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Validate tool_name and args strictly (extra keys forbidden) and invoke the handler."""
        if not isinstance(args, dict):
            raise ValueError("Argumenty muszą być słownikiem.")
        tool_def = self._tools.get(tool_name)
        if tool_def is None:
            raise ValueError(f"Nieznane narzędzie pluginu {self.id}: '{tool_name}'.")

        allowed_keys = set(tool_def.params.keys())
        extra = set(args.keys()) - allowed_keys
        if extra:
            raise ValueError(f"Nieznane argumenty dla '{tool_name}': {sorted(extra)}")

        validated: dict[str, Any] = {}
        for param_name, param_spec in tool_def.params.items():
            raw_val = args.get(param_name, param_spec.default)
            validated[param_name] = param_spec.validate(param_name, raw_val)

        result = tool_def.handler(**validated)
        if not isinstance(result, dict):
            raise ValueError(f"Narzędzie '{tool_name}' musi zwrócić słownik (dict).")
        return result

    def build_manifest(self) -> dict[str, Any]:
        """Generate a valid AETHER manifest.json (schema_version 1.0) dictionary."""
        manifest: dict[str, Any] = {
            "schema_version": "1.0",
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "entrypoint": self.entrypoint,
            "capabilities": list(self.capabilities),
            "permissions": {
                "filesystem": {
                    "read": list(self.read_paths),
                    "write": list(self.write_paths),
                },
                "network": self.network,
                "admin": False,
            },
            "risk_level": self.risk_level,
            "tools": [t.to_manifest_dict() for t in self._tools.values()],
        }
        # Optional fields are left out so that manifests of existing plugins keep their SHA-256.
        if self.category:
            manifest["category"] = self.category
        if self.icon:
            manifest["icon"] = self.icon
        if self.host_services:
            manifest["permissions"]["host_services"] = list(self.host_services)
        return manifest

    def write_manifest(self, directory: Path) -> Path:
        """Write manifest.json (UTF-8, schema 1.0) into ``directory``."""
        target = Path(directory) / "manifest.json"
        target.write_text(
            json.dumps(self.build_manifest(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",  # the file is part of the plugin's SHA-256
        )
        return target
