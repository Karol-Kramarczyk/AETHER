"""ToolSpec registration for `sandbox.run_ephemeral_script`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel

from aether.sandbox.models import RunEphemeralScriptArgs, normalize_two_line_summary
from aether.sandbox.runner import execute_ephemeral_script
from aether.sandbox.validator import validate_ephemeral_script
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)
from aether.tools.path_security import resolve_within_roots


def _sandbox_available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return True, None


def _resolve_target_dir(
    args: RunEphemeralScriptArgs,
    ctx: ToolExecutionContext,
) -> Path | None:
    workspace = ctx.effective_workspace_dir()
    allowed_roots = ctx.effective_write_roots()
    if args.working_subdir:
        resolved = resolve_within_roots(
            args.working_subdir,
            default_base=workspace,
            allowed_roots=allowed_roots,
        )
        if resolved is None:
            return None
        if resolved.exists() and not resolved.is_dir():
            return None
        return resolved
    return workspace.resolve()


def _sandbox_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, RunEphemeralScriptArgs)

    workspace_root = str(ctx.effective_workspace_dir().resolve())
    target_dir = _resolve_target_dir(args, ctx)
    if target_dir is None:
        return ScopeAssessment(
            allowed=False,
            scope_path=workspace_root,
            target_resources=(args.working_subdir or workspace_root,),
            expected_effect="Zablokowana próba uruchomienia skryptu poza dozwolonym katalogiem workspace.",
            denial_reason=(
                f"Katalog roboczy '{args.working_subdir}' wykracza poza dozwolony obszar workspace "
                "lub wskazuje na plik zamiast katalogu."
            ),
            require_explicit_approval=True,
        )

    validation = validate_ephemeral_script(args.code, modifies_files=args.modifies_files)
    if not validation.valid:
        details = "; ".join(
            f"[{issue.code}] {issue.message}" + (f" (linia {issue.line})" if issue.line else "")
            for issue in validation.issues[:5]
        )
        return ScopeAssessment(
            allowed=False,
            scope_path=str(target_dir),
            target_resources=(str(target_dir),),
            expected_effect="Skrypt Python został zablokowany przez statyczną walidację bezpieczeństwa AST.",
            denial_reason=f"Walidacja AST zablokowała skrypt sandbox: {details}",
            effective_risk_level=validation.effective_risk_level,
            reversible_override=(validation.effective_risk_level == RiskLevel.R2),
            sends_data_externally_override=False,
            require_explicit_approval=True,
        )

    effective_risk = validation.effective_risk_level
    normalized_summary = normalize_two_line_summary(
        args.summary,
        modifies_files=(effective_risk == RiskLevel.R3),
    )
    if not normalized_summary:
        return ScopeAssessment(
            allowed=False,
            scope_path=str(target_dir),
            target_resources=(str(target_dir),),
            expected_effect="Brak wymaganego podsumowania skryptu.",
            denial_reason="Wymagane jest niepuste dwuliniowe podsumowanie działania skryptu.",
            effective_risk_level=effective_risk,
            require_explicit_approval=True,
        )

    return ScopeAssessment(
        allowed=True,
        scope_path=str(target_dir),
        target_resources=(str(target_dir),),
        expected_effect=normalized_summary,
        effective_risk_level=effective_risk,
        reversible_override=(effective_risk == RiskLevel.R2),
        sends_data_externally_override=False,
        require_explicit_approval=True,
    )


def _sandbox_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, RunEphemeralScriptArgs)

    target_dir = _resolve_target_dir(args, ctx)
    if target_dir is None:
        raise ToolExecutionError(
            "Katalog roboczy wykracza poza dozwolony obszar workspace."
        )

    # Defense-in-depth: re-validate AST immediately prior to execution.
    validation = validate_ephemeral_script(args.code, modifies_files=args.modifies_files)
    if not validation.valid:
        codes = ", ".join(issue.code for issue in validation.issues[:5])
        raise ToolExecutionError(f"Skrypt odrzucony przez walidator AST ({codes}).")

    allow_write = validation.effective_risk_level == RiskLevel.R3
    result = execute_ephemeral_script(
        args.code,
        allowed_root=target_dir,
        allow_write=allow_write,
        timeout_seconds=args.timeout_seconds,
    )

    if result.timed_out:
        raise ToolExecutionError(
            result.error
            or f"Przekroczono limit czasu wykonania skryptu ({args.timeout_seconds} s)."
        )
    if not result.ok:
        raise ToolExecutionError(
            result.error
            or result.stderr.strip()
            or f"Skrypt zakończył się błędem (kod {result.exit_code})."
        )

    return {
        "ok": True,
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "truncated": result.truncated,
        "timed_out": result.timed_out,
        "duration_ms": result.duration_ms,
        "working_dir": result.working_dir,
        "effective_risk_level": validation.effective_risk_level.value,
        "modifies_files": allow_write,
        "summary": args.summary,
    }


def _sandbox_verifier(
    _args: BaseModel,
    output: dict[str, Any],
    ctx: ToolExecutionContext,
) -> VerificationOutcome:
    if output.get("ok") is not True or output.get("exit_code") != 0:
        return VerificationOutcome(False, "Skrypt sandbox nie zakończył się statusem sukcesu (kod 0).")
    if output.get("timed_out") is not False:
        return VerificationOutcome(False, "Skrypt sandbox przekroczył limit czasu.")
    working_dir = output.get("working_dir")
    if not isinstance(working_dir, str) or not working_dir.strip():
        return VerificationOutcome(False, "Brak zweryfikowanego katalogu roboczego sandboxa.")
    resolved = resolve_within_roots(
        working_dir,
        default_base=ctx.effective_workspace_dir(),
        allowed_roots=ctx.effective_write_roots(),
    )
    if resolved is None:
        return VerificationOutcome(False, "Katalog wykonania skryptu znajduje się poza dozwolonym obszarem.")
    return VerificationOutcome(
        True,
        f"Skrypt Python wykonany w izolowanym sandboxie (kod 0, {output.get('duration_ms', 0)} ms).",
    )


def build_sandbox_tools() -> tuple[ToolSpec, ...]:
    """Return built-in Ephemeral Python Sandbox tools for registration in ToolRegistry."""
    return (
        ToolSpec(
            name="sandbox.run_ephemeral_script",
            title="Jednorazowy skrypt Python (Sandbox)",
            description=(
                "Uruchamia jednorazowy skrypt Python w izolowanym podprocesie (-I, bez sieci) "
                "ograniczonym do katalogu roboczego; zawsze wymaga jawnej zgody użytkownika."
            ),
            short_description="Uruchamia skrypt Python w sandboxie.",
            examples=(
                "uruchom skrypt pythona",
                "policz dane w pythonie",
            ),
            tags=(
                "python",
                "skrypt",
                "kod",
                "sandbox",
                "oblicz",
                "policz",
                "przelicz",
                "csv",
                "json",
                "analiza",
                "uruchom",
            ),
            risk_level=RiskLevel.R2,
            args_model=RunEphemeralScriptArgs,
            required_capabilities=frozenset({"sandbox_python_ephemeral"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=35.0,
            scope_validator=_sandbox_scope,
            handler=_sandbox_handler,
            verifier=_sandbox_verifier,
            availability_check=_sandbox_available,
        ),
    )
