"""Versioned Pydantic models for Stage 10 AETHER Plugin System (README.md §11)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PluginCategory = Literal["dev", "system", "productivity", "hobby", "network"]

PluginStatus = Literal[
    "disabled",
    "validated",
    "tested",
    "accepted",
    "enabled",
    "rejected",
    "tampered",
]

ISOLATION_NOTICE = (
    "Pluginy uruchamiane są w osobnym podprocesie Python (-I) z okrojonym środowiskiem "
    "bez tokenów sesyjnych i sekretów, pod kontrolą Tool Registry oraz Permission Manager (R0–R4). "
    "Proces potomny nie zastępuje pełnej izolacji OS dla niezaufanego kodu — aktywuj wyłącznie "
    "zweryfikowane rozszerzenia."
)


class PluginFilesystemPermissions(BaseModel):
    """Declared filesystem read/write scopes for a plugin."""

    model_config = ConfigDict(extra="forbid")

    read: list[str] = Field(default_factory=list)
    write: list[str] = Field(default_factory=list)


class PluginPermissions(BaseModel):
    """Explicit least-privilege permission declaration in manifest.json."""

    model_config = ConfigDict(extra="forbid")

    filesystem: PluginFilesystemPermissions = Field(default_factory=PluginFilesystemPermissions)
    network: bool = False
    admin: bool = False
    host_services: list[str] = Field(default_factory=list)


class PluginToolManifest(BaseModel):
    """Tool contract declared by a plugin inside manifest.json."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., pattern=r"^[a-z][a-z0-9_]{1,48}$")
    title: str = Field(..., min_length=2, max_length=120)
    short_description: str = Field(..., min_length=4, max_length=300)
    examples: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    args_schema: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }
    )
    sample_args: dict[str, Any] = Field(default_factory=dict)
    # May only raise the plugin's own level; a lower value has no effect.
    risk_level: Literal["R0", "R1", "R2", "R3"] | None = None


class PluginManifest(BaseModel):
    """Versioned plugin manifest schema v1.0."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"]
    id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{1,48}$")
    name: str = Field(..., min_length=2, max_length=120)
    version: str = Field(..., min_length=1, max_length=40)
    description: str = Field(..., min_length=4, max_length=600)
    author: str = Field(default="AETHER", min_length=1, max_length=120)
    entrypoint: str = Field(..., min_length=4, max_length=120)
    category: PluginCategory | None = None
    icon: str | None = Field(default=None, pattern=r"^[a-z]{2,24}$")
    capabilities: list[str] = Field(default_factory=list)
    permissions: PluginPermissions = Field(default_factory=PluginPermissions)
    risk_level: Literal["R0", "R1", "R2", "R3", "R4"] = "R0"
    tools: list[PluginToolManifest] = Field(default_factory=list)


class PluginToolSummary(BaseModel):
    """UI-safe summary of a tool exposed by a plugin."""

    model_config = ConfigDict(extra="forbid")

    name: str
    registered_name: str
    title: str
    short_description: str
    examples: list[str] = Field(default_factory=list)
    risk_level: str = "R0"
    args_schema: dict[str, Any] = Field(default_factory=dict)


class ValidationIssue(BaseModel):
    """Single static validation finding."""

    model_config = ConfigDict(extra="forbid")

    severity: Literal["error", "warning"]
    code: str
    message: str
    location: str | None = None


class StaticValidationReport(BaseModel):
    """Result of manifest + Python AST static validation."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    checked_at: str
    sha256: str
    issues: list[ValidationIssue] = Field(default_factory=list)


class PluginTestCheck(BaseModel):
    """Individual check executed inside the isolated subprocess test suite."""

    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    details: str


class PluginTestReport(BaseModel):
    """Aggregated outcome of isolated subprocess plugin tests."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    ran_at: str
    sha256: str
    duration_ms: int
    checks: list[PluginTestCheck] = Field(default_factory=list)


class PluginRecord(BaseModel):
    """Full status record returned by /api/v1/plugins endpoints."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    version: str
    schema_version: str
    author: str
    description: str
    entrypoint: str
    category: PluginCategory | None = None
    icon: str | None = None
    has_config: bool = False
    risk_level: str
    capabilities: list[str]
    permissions: PluginPermissions
    tools: list[PluginToolSummary]
    status: PluginStatus
    accepted: bool
    enabled: bool
    sha256: str
    accepted_sha256: str | None = None
    tampered: bool = False
    validation: StaticValidationReport | None = None
    test_report: PluginTestReport | None = None
    last_error: str | None = None
