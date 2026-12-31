"""Pydantic models and risk policy helpers for AETHER Extension Store."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ExtensionCategory = Literal["productivity", "dev", "hobby", "ai_media", "system"]
ExtensionPermission = Literal[
    "fs_read",
    "fs_write",
    "network",
    "subprocess",
    "os_control",
    "gpu_optional",
]
ExtensionUIMode = Literal["declarative", "sandbox_html", "builtin_lazy"]
ExtensionRiskLevel = Literal["R0", "R1", "R2", "R3", "R4"]
ExtensionStatus = Literal["enabled", "disabled"]
ConsentLevel = Literal["R2", "R3"]

_R3_PERMISSIONS = frozenset({"subprocess", "fs_write", "os_control"})
_PEP508_SAFE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}(?:\[[A-Za-z0-9,._-]+\])?(?:\s*(?:==|!=|>=|<=|>|<|~=)\s*[A-Za-z0-9.*+_!-]+(?:\s*,\s*(?:==|!=|>=|<=|>|<|~=)\s*[A-Za-z0-9.*+_!-]+)*)?$")

_RISK_ORDER: dict[str, int] = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}


def compare_versions(a: str, b: str) -> int:
    """Compare simple dotted SemVer strings; returns -1 if a < b, 0 if equal, 1 if a > b."""
    def _parts(v: str) -> tuple[int, ...]:
        nums = [int(p) for p in re.findall(r"\d+", v)]
        return tuple(nums) if nums else (0,)

    pa, pb = _parts(a), _parts(b)
    max_len = max(len(pa), len(pb))
    pa = pa + (0,) * (max_len - len(pa))
    pb = pb + (0,) * (max_len - len(pb))
    return (pa > pb) - (pa < pb)


def is_safe_python_dep(spec: str) -> bool:
    """Ensure a python_deps entry is a plain PEP 508 package specifier without flags or URLs."""
    cleaned = spec.strip()
    if not cleaned or cleaned.startswith("-"):
        return False
    return bool(_PEP508_SAFE_RE.match(cleaned))


class ExtensionManifest(BaseModel):
    """Versioned extension package manifest (schema v2.0, compatible with plugin v1.0)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0", "2.0"] = "2.0"
    id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{1,48}$")
    name: str = Field(..., min_length=2, max_length=120)
    version: str = Field(..., min_length=1, max_length=40)
    category: ExtensionCategory
    description: str = Field(..., min_length=4, max_length=600)
    name_en: str | None = Field(default=None, min_length=2, max_length=120)
    description_en: str | None = Field(default=None, min_length=4, max_length=600)
    min_aether_version: str = Field(default="1.0.0", min_length=1, max_length=40)
    max_risk: ExtensionRiskLevel = "R0"
    permissions: list[ExtensionPermission] = Field(default_factory=list)
    host_services: list[str] = Field(default_factory=list)
    python_deps: list[str] = Field(default_factory=list)
    python_deps_size_mb: float = Field(default=0.0, ge=0.0, le=5000.0)
    ui_mode: ExtensionUIMode = "declarative"
    entry_backend: str | None = Field(default=None, max_length=120)
    entry_ui: str | None = Field(default=None, max_length=120)
    heavy: bool = False
    heavy_label: str | None = Field(default=None, max_length=80)
    heavy_label_en: str | None = Field(default=None, max_length=80)
    xp_cost: int = Field(default=0, ge=0, le=10_000)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    size_bytes: int = Field(default=0, ge=0)
    tools: list[dict[str, Any]] = Field(default_factory=list)


def required_install_risk(manifest: ExtensionManifest | CatalogEntry) -> Literal["R2", "R3", "R4"]:
    """Compute the mandatory consent gate (R2 or R3) or hard block (R4) for installing an extension."""
    if manifest.max_risk == "R4":
        return "R4"
    if manifest.python_deps:
        return "R3"
    if any(perm in _R3_PERMISSIONS for perm in manifest.permissions):
        return "R3"
    if _RISK_ORDER.get(manifest.max_risk, 0) >= _RISK_ORDER["R2"]:
        return "R3"
    return "R2"


class CatalogEntry(BaseModel):
    """Single extension listing inside catalog/catalog.json."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{1,48}$")
    name: str = Field(..., min_length=2, max_length=120)
    version: str = Field(..., min_length=1, max_length=40)
    category: ExtensionCategory
    description: str = Field(..., min_length=4, max_length=600)
    name_en: str | None = Field(default=None, min_length=2, max_length=120)
    description_en: str | None = Field(default=None, min_length=4, max_length=600)
    min_aether_version: str = Field(default="1.0.0", min_length=1, max_length=40)
    max_risk: ExtensionRiskLevel = "R0"
    permissions: list[ExtensionPermission] = Field(default_factory=list)
    host_services: list[str] = Field(default_factory=list)
    python_deps: list[str] = Field(default_factory=list)
    python_deps_size_mb: float = Field(default=0.0, ge=0.0, le=5000.0)
    ui_mode: ExtensionUIMode = "declarative"
    entry_backend: str | None = Field(default=None, max_length=120)
    entry_ui: str | None = Field(default=None, max_length=120)
    heavy: bool = False
    heavy_label: str | None = Field(default=None, max_length=80)
    heavy_label_en: str | None = Field(default=None, max_length=80)
    xp_cost: int = Field(default=0, ge=0, le=10_000)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    size_bytes: int = Field(default=0, ge=0)
    package_file: str | None = Field(default=None, max_length=300)
    package_url: str | None = Field(default=None, max_length=500)
    installable: bool = True
    builtin_plugin_id: str | None = Field(default=None, max_length=60)
    external_bridge: dict[str, Any] | None = None


class CatalogIndex(BaseModel):
    """Root schema of catalog.json."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    generated_at: str = ""
    extensions: list[CatalogEntry] = Field(default_factory=list)


class ExtensionSourceRecord(BaseModel):
    """Catalog source entry (local repository/cache or optional HTTPS index)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    kind: Literal["local", "https"]
    url: str
    enabled: bool = True
    builtin: bool = False
    created_at: str = ""


class InstallPreview(BaseModel):
    """First-step install preview shown in the Permission Card modal before user confirms."""

    model_config = ConfigDict(extra="forbid")

    extension_id: str
    name: str
    version: str
    category: ExtensionCategory
    description: str
    max_risk: ExtensionRiskLevel
    required_consent: Literal["R2", "R3"]
    permissions: list[ExtensionPermission]
    host_services: list[str]
    python_deps: list[str]
    python_deps_size_mb: float
    ui_mode: ExtensionUIMode
    heavy: bool
    heavy_label: str | None
    sha256: str
    size_bytes: int
    source: str
    warnings: list[str] = Field(default_factory=list)


class InstalledExtensionRecord(BaseModel):
    """Installed extension state returned by /api/extensions/installed."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    description: str = ""
    category: ExtensionCategory = "productivity"
    version: str
    status: ExtensionStatus
    enabled: bool
    installed_at: str
    source: str
    sha256: str
    install_path: str
    granted_permissions: list[str] = Field(default_factory=list)
    venv_path: str | None = None
    error_message: str | None = None
    ui_mode: ExtensionUIMode = "declarative"
    max_risk: ExtensionRiskLevel = "R0"
    entry_backend: str | None = None
    entry_ui: str | None = None
    heavy: bool = False
    heavy_label: str | None = None
    python_deps: list[str] = Field(default_factory=list)
    xp_cost: int = 0
    update_available: bool = False
    latest_version: str | None = None
