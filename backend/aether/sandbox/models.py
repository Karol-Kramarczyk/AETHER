"""Strict Pydantic contracts for the Ephemeral Python Sandbox (Phase 1)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aether.tools.models import RiskLevel

DEFAULT_SANDBOX_SECOND_LINE = "Wykonanie w izolowanym sandboxie Python (-I, bez dostępu do sieci)."
DEFAULT_SANDBOX_WRITE_SECOND_LINE = (
    "Modyfikacja plików wyłącznie w katalogu roboczym (sandbox Python -I, bez sieci)."
)


def normalize_two_line_summary(
    raw_summary: str,
    *,
    modifies_files: bool = False,
) -> str:
    """Normalize a summary string into a clean, mandatory 2-line Polish description."""
    raw_lines = [line.strip() for line in raw_summary.replace("\r\n", "\n").split("\n")]
    non_empty = [line for line in raw_lines if line]
    if not non_empty:
        return ""

    if len(non_empty) >= 2:
        line1 = non_empty[0][:220].strip()
        line2 = " ".join(non_empty[1:])[:220].strip()
        return f"{line1}\n{line2}"

    single = non_empty[0]
    # Split cleanly if two sentences were supplied on a single line.
    if ". " in single:
        first, rest = single.split(". ", 1)
        if first.strip() and rest.strip():
            return f"{first.strip()[:219]}.\n{rest.strip()[:220]}"

    fallback_line2 = (
        DEFAULT_SANDBOX_WRITE_SECOND_LINE if modifies_files else DEFAULT_SANDBOX_SECOND_LINE
    )
    return f"{single[:220]}\n{fallback_line2}"


class RunEphemeralScriptArgs(BaseModel):
    """Typed arguments for `sandbox.run_ephemeral_script`."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(
        ...,
        min_length=1,
        max_length=20000,
        description="Kod skryptu Python do jednorazowego uruchomienia w izolowanym sandboxie.",
    )
    summary: str = Field(
        ...,
        min_length=5,
        max_length=500,
        description="Obowiązkowe dwuliniowe podsumowanie działania skryptu dla użytkownika.",
    )
    modifies_files: bool = Field(
        default=False,
        description="Czy skrypt tworzy lub modyfikuje pliki w katalogu roboczym (wymusza poziom R3).",
    )
    timeout_seconds: int = Field(
        default=10,
        ge=1,
        le=30,
        description="Limit czasu wykonania skryptu w sekundach (1–30).",
    )
    working_subdir: str | None = Field(
        default=None,
        max_length=260,
        description="Opcjonalny podkatalog roboczy wewnątrz dozwolonego katalogu workspace.",
    )

    @field_validator("code")
    @classmethod
    def _validate_non_blank_code(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Kod skryptu Python nie może być pusty.")
        return value

    @field_validator("summary")
    @classmethod
    def _validate_and_normalize_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Podsumowanie skryptu musi mieć co najmniej 5 znaków.")
        return normalize_two_line_summary(cleaned)

    @field_validator("timeout_seconds", mode="before")
    @classmethod
    def _clamp_timeout_seconds(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("timeout_seconds musi być liczbą całkowitą.")
        if isinstance(value, int):
            return max(1, min(30, value))
        return value

    @field_validator("working_subdir")
    @classmethod
    def _clean_working_subdir(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class SandboxAstIssue(BaseModel):
    """Single static AST security issue detected in an ephemeral script."""

    model_config = ConfigDict(extra="forbid")

    severity: Literal["error", "warning"] = "error"
    code: str
    message: str
    line: int | None = None


class SandboxValidationResult(BaseModel):
    """Outcome of static AST security inspection and risk classification."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    issues: list[SandboxAstIssue] = Field(default_factory=list)
    detected_file_modification: bool = False
    effective_risk_level: RiskLevel = RiskLevel.R2


class SandboxExecutionResult(BaseModel):
    """Structured result from executing an ephemeral Python script in an isolated child process."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    truncated: bool = False
    timed_out: bool = False
    duration_ms: int = 0
    working_dir: str = ""
    error: str | None = None
