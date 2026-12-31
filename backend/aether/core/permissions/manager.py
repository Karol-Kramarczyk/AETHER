"""Permission Manager enforcing R0-R4 policy, one-time approvals, and trusted sessions."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Sequence

from pydantic import BaseModel

from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import (
    AuthorizationToken,
    RiskLevel,
    ScopeAssessment,
    ToolError,
    ToolExecutionContext,
    ToolScopeViolationError,
    ToolSpec,
    ToolUnavailableError,
    ToolValidationError,
    UnknownToolError,
    max_risk_level,
)
from aether.tools.registry import ToolRegistry


class PermissionDecisionKind(StrEnum):
    """Outcome of evaluating a tool invocation against R0-R4 policy."""

    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


class PermissionDeniedError(Exception):
    """Raised when PermissionManager blocks an operation."""


class ApprovalReplayError(PermissionDeniedError):
    """Raised when an approval is reused, expired, or does not match the operation."""


class ApprovalNotFoundError(Exception):
    """Raised when an approval request id does not exist."""


class ApprovalConflictError(Exception):
    """Raised when an approval request has already been decided or cancelled."""


def canonical_args_sha256(parsed_args: BaseModel) -> str:
    """Compute a deterministic SHA-256 digest of validated tool arguments."""
    canonical = json.dumps(
        parsed_args.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


SCENE_APPROVAL = "scenes.run"


def _scene_sha256(arguments: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(arguments, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AuthorizationResult:
    """Result returned by PermissionManager.evaluate_and_authorize."""

    decision: PermissionDecisionKind
    spec: ToolSpec
    parsed_args: BaseModel
    assessment: ScopeAssessment
    auth_token: AuthorizationToken | None = None
    approval_request: dict[str, Any] | None = None


class PermissionManager:
    """Authoritative security gate enforcing README.md §10 (R0-R4)."""

    def __init__(
        self,
        store: SQLiteStore,
        registry: ToolRegistry,
        *,
        session_id_provider: Callable[[], str] | None = None,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._registry = registry
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))
        self._gate_secret = secrets.token_hex(32)
        self._lock = threading.Lock()
        self._issued_tokens: dict[str, tuple[str, str]] = {}
        self._approval_waiters: dict[str, threading.Event] = {}
        # (task, step) -> (tool, digest of arguments, approved risk); given by one consent for a whole scene.
        self._scene_grants: dict[tuple[str, str], tuple[str, str, RiskLevel]] = {}

    def _current_session_id(self) -> str | None:
        sid = self._session_id_provider()
        return sid if sid != "uninitialized" else None

    def _sign_token(self, token_id: str, tool_name: str, args_sha256: str) -> str:
        payload = f"{token_id}:{tool_name}:{args_sha256}".encode("utf-8")
        return hmac.new(self._gate_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    def _issue_token(self, tool_name: str, parsed_args: BaseModel) -> AuthorizationToken:
        token_id = str(uuid.uuid4())
        digest = canonical_args_sha256(parsed_args)
        sig = self._sign_token(token_id, tool_name, digest)
        with self._lock:
            self._issued_tokens[token_id] = (tool_name, digest)
        return AuthorizationToken(
            token_id=token_id,
            tool_name=tool_name,
            arguments_sha256=digest,
            gate_signature=sig,
        )

    def verify_and_burn_token(
        self, token: AuthorizationToken, tool_name: str, parsed_args: BaseModel
    ) -> None:
        """Validate a single-use capability token and immediately burn it."""
        digest = canonical_args_sha256(parsed_args)
        expected_sig = self._sign_token(token.token_id, tool_name, digest)
        if not hmac.compare_digest(token.gate_signature, expected_sig):
            self._store.record_security_event(
                decision="blocked_bypass",
                reason=f"Odrzucono próbę wywołania narzędzia '{tool_name}' z nieprawidłowym podpisem autoryzacji.",
                session_id=self._current_session_id(),
                tool_name=tool_name,
            )
            raise PermissionDeniedError("Nieprawidłowy token autoryzacji narzędzia.")

        with self._lock:
            issued = self._issued_tokens.pop(token.token_id, None)

        if issued is None or issued != (tool_name, digest):
            self._store.record_security_event(
                decision="blocked_replay",
                reason=f"Odrzucono ponowne użycie lub podmianę tokenu autoryzacji dla '{tool_name}'.",
                session_id=self._current_session_id(),
                tool_name=tool_name,
            )
            raise ApprovalReplayError("Token autoryzacji został już użyty lub nie pasuje do operacji.")

    def get_r1_auto_allow(self) -> bool:
        """Read user policy for automatic execution of low-risk R1 tools."""
        raw = self._store.get_setting("permissions.r1_auto_allow", "true")
        return (raw or "true").lower() == "true"

    def set_r1_auto_allow(self, enabled: bool) -> bool:
        """Persist user policy for R1 tools (never affects R2, R3, or R4)."""
        self._store.set_setting("permissions.r1_auto_allow", "true" if enabled else "false")
        self._store.record_security_event(
            decision="policy_updated",
            reason=f"Użytkownik ustawił automatyczne wykonywanie R1 na: {'włączone' if enabled else 'wyłączone'}.",
            session_id=self._current_session_id(),
            risk_level=RiskLevel.R1.value,
        )
        return enabled

    def register_approval_waiter(self, approval_id: str) -> threading.Event:
        """Register an event signaled when the user decides on an approval request."""
        ev = threading.Event()
        with self._lock:
            self._approval_waiters[approval_id] = ev
        return ev

    def unregister_approval_waiter(self, approval_id: str) -> None:
        with self._lock:
            self._approval_waiters.pop(approval_id, None)

    def evaluate_and_authorize(
        self,
        *,
        tool_name: str,
        raw_args: dict[str, Any],
        ctx: ToolExecutionContext,
        task_id: str | None,
        step_id: str | None,
    ) -> AuthorizationResult:
        """Validate tool & arguments, enforce R0-R4 policy, and issue token or approval request."""
        session_id = self._current_session_id()
        try:
            spec, parsed_args, assessment = self._registry.validate_and_assess(
                tool_name, raw_args, ctx
            )
        except UnknownToolError as exc:
            self._store.record_security_event(
                decision="blocked_unknown_tool",
                reason=str(exc),
                session_id=session_id,
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
            )
            raise
        except ToolValidationError as exc:
            self._store.record_security_event(
                decision="blocked_validation",
                reason=str(exc),
                session_id=session_id,
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
            )
            raise
        except ToolScopeViolationError as exc:
            self._store.record_security_event(
                decision="blocked_scope",
                reason=str(exc),
                session_id=session_id,
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
            )
            raise
        except ToolUnavailableError as exc:
            self._store.record_security_event(
                decision="blocked_unavailable",
                reason=str(exc),
                session_id=session_id,
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
            )
            raise

        # Strictly monotonic risk escalation: assessment may raise risk (e.g. R2 -> R3), never lower it.
        risk = max_risk_level(spec.risk_level, assessment.effective_risk_level)
        effective_reversible = (
            spec.reversible
            if assessment.reversible_override is None
            else assessment.reversible_override
        )
        effective_sends_data_externally = (
            spec.sends_data_externally
            if assessment.sends_data_externally_override is None
            else assessment.sends_data_externally_override
        )

        # R4: unconditionally blocked in base version (README.md §10.1).
        if risk == RiskLevel.R4:
            reason = (
                f"Zablokowano przez Permission Manager: narzędzie '{spec.name}' ma poziom R4 "
                "(operacje krytyczne i administracyjne są domyślnie niedostępne)."
            )
            self._store.record_security_event(
                decision="blocked_r4",
                reason=reason,
                session_id=session_id,
                task_id=task_id,
                step_id=step_id,
                tool_name=spec.name,
                risk_level=risk.value,
            )
            raise PermissionDeniedError(reason)

        if not assessment.require_explicit_approval:
            # R0: automatic read-only within validated scope.
            if risk == RiskLevel.R0:
                self._store.record_security_event(
                    decision="allowed",
                    reason=f"Automatycznie dozwolone (R0 — odczyt) dla '{spec.name}'.",
                    session_id=session_id,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name=spec.name,
                    risk_level=risk.value,
                )
                return AuthorizationResult(
                    decision=PermissionDecisionKind.ALLOW,
                    spec=spec,
                    parsed_args=parsed_args,
                    assessment=assessment,
                    auth_token=self._issue_token(spec.name, parsed_args),
                )

            # R1: automatic only if user setting r1_auto_allow is enabled.
            if risk == RiskLevel.R1 and self.get_r1_auto_allow():
                self._store.record_security_event(
                    decision="allowed",
                    reason=f"Automatycznie dozwolone zgodnie z ustawieniem R1 dla '{spec.name}'.",
                    session_id=session_id,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name=spec.name,
                    risk_level=risk.value,
                )
                return AuthorizationResult(
                    decision=PermissionDecisionKind.ALLOW,
                    spec=spec,
                    parsed_args=parsed_args,
                    assessment=assessment,
                    auth_token=self._issue_token(spec.name, parsed_args),
                )

            # R2: allowed without prompt ONLY if an active TrustedSession explicitly covers tool & scope.
            if risk == RiskLevel.R2 and self._matches_active_trusted_session(spec.name, assessment.scope_path):
                self._store.record_security_event(
                    decision="allowed_trusted_session",
                    reason=f"Dozwolone w ramach aktywnej sesji zaufanej (R2) dla '{spec.name}'.",
                    session_id=session_id,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name=spec.name,
                    risk_level=risk.value,
                )
                return AuthorizationResult(
                    decision=PermissionDecisionKind.ALLOW,
                    spec=spec,
                    parsed_args=parsed_args,
                    assessment=assessment,
                    auth_token=self._issue_token(spec.name, parsed_args),
                )

        # The user has already agreed to exactly this step on the consent card of a scene.
        with self._lock:
            grant = self._scene_grants.pop((task_id or "", step_id or ""), None)
        if (
            grant is not None
            and grant[:2] == (spec.name, canonical_args_sha256(parsed_args))
            and max_risk_level(risk, grant[2]) is grant[2]
        ):
            self._store.record_security_event(
                decision="allowed_scene",
                reason=f"Dozwolone zgodą na całą scenę ({risk.value}) dla '{spec.name}'.",
                session_id=session_id,
                task_id=task_id,
                step_id=step_id,
                tool_name=spec.name,
                risk_level=risk.value,
            )
            return AuthorizationResult(
                decision=PermissionDecisionKind.ALLOW,
                spec=spec,
                parsed_args=parsed_args,
                assessment=assessment,
                auth_token=self._issue_token(spec.name, parsed_args),
            )

        # Explicit approval required: R3 (always), require_explicit_approval=True (always),
        # R2 (without matching trusted session), or R1 (when auto-allow disabled).
        approval_id = str(uuid.uuid4())
        digest = canonical_args_sha256(parsed_args)
        stored_args = parsed_args.model_dump(mode="json")
        if spec.name in {"windows.ui_automation", "computer.type_text"} and isinstance(stored_args.get("text"), str):
            from aether.tools.ui_automation import redact_ui_text

            stored_args["text"], _ = redact_ui_text(stored_args["text"])
        elif spec.name == "browser.agent":
            from aether.browser.tool import redact_browser_args_for_storage

            stored_args = redact_browser_args_for_storage(stored_args)
        approval = self._store.create_approval_request(
            approval_id=approval_id,
            task_id=task_id,
            step_id=step_id,
            tool_name=spec.name,
            operation_summary=spec.title,
            target_resources=list(assessment.target_resources),
            expected_effect=assessment.expected_effect,
            risk_level=risk.value,
            reversible=effective_reversible,
            sends_data_externally=effective_sends_data_externally,
            arguments=stored_args,
            arguments_sha256=digest,
        )
        if assessment.action_preview is not None:
            approval["action_preview"] = dict(assessment.action_preview)
        self._store.record_security_event(
            decision="approval_requested",
            reason=f"Wymagana zgoda użytkownika ({risk.value}) dla '{spec.name}'.",
            session_id=session_id,
            task_id=task_id,
            step_id=step_id,
            tool_name=spec.name,
            risk_level=risk.value,
        )
        return AuthorizationResult(
            decision=PermissionDecisionKind.REQUIRE_APPROVAL,
            spec=spec,
            parsed_args=parsed_args,
            assessment=assessment,
            approval_request=approval,
        )

    # -- one consent for a whole scene ---------------------------------------------------------

    def request_scene_approval(
        self, *, title: str, steps: Sequence[dict[str, Any]], ctx: ToolExecutionContext, task_id: str
    ) -> dict[str, Any] | None:
        """One approval that lists every step, or None when no step needs consent.

        Only steps that are possible now are covered. An R4 step is never covered: it is refused when its turn comes.
        """
        covered: list[dict[str, Any]] = []
        lines: list[str] = []
        highest, reversible, external, needed = RiskLevel.R0, True, False, False
        for step in steps:
            try:
                spec, args, found = self._registry.validate_and_assess(step["tool_name"], step["tool_args"], ctx)
            except ToolError as exc:
                lines.append(f"{step['title']} · pominięty: {exc}")
                continue
            risk = max_risk_level(spec.risk_level, found.effective_risk_level)
            if risk is RiskLevel.R4:
                lines.append(f"{step['title']} · R4, zablokowany")
                continue
            lines.append(f"{step['title']} · {risk.value}")
            highest = max_risk_level(highest, risk)
            reversible = reversible and (spec.reversible if found.reversible_override is None else found.reversible_override)
            external = external or (
                spec.sends_data_externally
                if found.sends_data_externally_override is None else found.sends_data_externally_override
            )  # fmt: skip
            alone = not found.require_explicit_approval and (
                risk is RiskLevel.R0
                or (risk is RiskLevel.R1 and self.get_r1_auto_allow())
                or (risk is RiskLevel.R2 and self._matches_active_trusted_session(spec.name, found.scope_path))
            )
            needed = needed or not alone
            covered.append(
                {"step_id": step["id"], "tool": spec.name, "arguments_sha256": canonical_args_sha256(args), "risk": risk.value}
            )
        if not needed:
            return None
        arguments = {"steps": covered}
        approval = self._store.create_approval_request(
            approval_id=str(uuid.uuid4()),
            task_id=task_id,
            step_id=steps[0]["id"],
            tool_name=SCENE_APPROVAL,
            operation_summary=title,
            target_resources=lines,
            expected_effect="Jedna zgoda na wszystkie kroki sceny. Krok, którego nie da się wykonać, zostanie pominięty.",
            risk_level=highest.value,
            reversible=reversible,
            sends_data_externally=external,
            arguments=arguments,
            arguments_sha256=_scene_sha256(arguments),
        )
        self._store.record_security_event(
            decision="approval_requested",
            reason=f"Wymagana jedna zgoda ({highest.value}) na kroki sceny: {len(covered)}.",
            session_id=self._current_session_id(),
            task_id=task_id,
            step_id=steps[0]["id"],
            tool_name=SCENE_APPROVAL,
            risk_level=highest.value,
        )
        return approval

    def grant_scene_steps(self, approval_id: str, *, task_id: str) -> None:
        """Use the consent up. Each step still gets its own single-use token, only for the approved arguments."""
        consumed = self._store.consume_approval_request(approval_id)
        if (
            consumed is None
            or consumed["task_id"] != task_id
            or consumed["tool_name"] != SCENE_APPROVAL
            or not hmac.compare_digest(consumed["arguments_sha256"], _scene_sha256(consumed["arguments"]))
        ):
            self._store.record_security_event(
                decision="blocked_replay",
                reason=f"Odrzucono próbę ponownego lub nieautoryzowanego użycia zgody na scenę '{approval_id}'.",
                session_id=self._current_session_id(),
                task_id=task_id,
                tool_name=SCENE_APPROVAL,
            )
            raise ApprovalReplayError("Zgoda na scenę jest nieaktywna lub została już wykorzystana.")
        with self._lock:
            for step in consumed["arguments"]["steps"]:
                self._scene_grants[task_id, step["step_id"]] = (
                    step["tool"], step["arguments_sha256"], RiskLevel(step["risk"]),
                )  # fmt: skip

    def revoke_scene_grants(self, task_id: str) -> None:
        """The scene has ended or was stopped: unused consent is worth nothing any more."""
        with self._lock:
            self._scene_grants = {key: value for key, value in self._scene_grants.items() if key[0] != task_id}

    def _matches_active_trusted_session(self, tool_name: str, scope_path: str) -> bool:
        now_iso = self._now_provider().isoformat()
        active = self._store.get_active_trusted_session(now_iso=now_iso)
        if not active:
            return False
        if tool_name not in active["allowed_tools"]:
            return False
        stored_roots = [part.strip() for part in active["scope_path"].split(";") if part.strip()]
        for raw_root in stored_roots:
            try:
                session_root = Path(raw_root).resolve()
                requested = Path(scope_path).resolve()
                if requested == session_root or requested.is_relative_to(session_root):
                    return True
            except OSError:
                if raw_root == scope_path:
                    return True
        return False

    def decide_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Record an explicit user approval or denial and wake any waiting task."""
        existing = self._store.get_approval_request(approval_id)
        if existing is None:
            raise ApprovalNotFoundError(f"Prośba o zgodę '{approval_id}' nie istnieje.")
        if existing["status"] != "pending":
            raise ApprovalConflictError(
                f"Prośba o zgodę '{approval_id}' została już rozstrzygnięta ({existing['status']})."
            )

        updated = self._store.decide_approval_request(
            approval_id,
            approved=approved,
            reason=reason,
        )
        if updated is None:
            raise ApprovalConflictError("Nie udało się zapisać decyzji dla prośby o zgodę.")

        self._store.record_security_event(
            decision="approval_granted" if approved else "approval_denied",
            reason=(
                f"Użytkownik {'zatwierdził' if approved else 'odrzucił'} operację "
                f"'{updated['tool_name']}' ({updated['risk_level']})."
            ),
            session_id=self._current_session_id(),
            task_id=updated["task_id"],
            step_id=updated["step_id"],
            tool_name=updated["tool_name"],
            risk_level=updated["risk_level"],
        )

        with self._lock:
            waiter = self._approval_waiters.get(approval_id)
        if waiter is not None:
            waiter.set()
        return updated

    def consume_approval_and_issue_token(
        self,
        approval_id: str,
        *,
        task_id: str,
        step_id: str,
        spec: ToolSpec,
        parsed_args: BaseModel,
    ) -> AuthorizationToken:
        """Atomically consume a one-time approval and verify exact scope/argument match."""
        if spec.risk_level == RiskLevel.R4:
            raise PermissionDeniedError("Operacje R4 są zablokowane i nie mogą zostać zatwierdzone.")

        consumed = self._store.consume_approval_request(approval_id)
        if consumed is None:
            self._store.record_security_event(
                decision="blocked_replay",
                reason=f"Odrzucono próbę ponownego lub nieautoryzowanego użycia zgody '{approval_id}'.",
                session_id=self._current_session_id(),
                task_id=task_id,
                step_id=step_id,
                tool_name=spec.name,
                risk_level=spec.risk_level.value,
            )
            raise ApprovalReplayError(
                "Zgoda jest nieaktywna, odrzucona lub została już wykorzystana."
            )

        if consumed.get("risk_level") == RiskLevel.R4.value:
            self._store.record_security_event(
                decision="blocked_r4",
                reason=(
                    f"Odrzucono próbę realizacji zgody '{approval_id}' o poziomie R4 "
                    f"dla narzędzia '{spec.name}'."
                ),
                session_id=self._current_session_id(),
                task_id=task_id,
                step_id=step_id,
                tool_name=spec.name,
                risk_level=RiskLevel.R4.value,
            )
            raise PermissionDeniedError("Operacje R4 są zablokowane i nie mogą zostać zatwierdzone.")

        expected_digest = canonical_args_sha256(parsed_args)
        matches = (
            consumed["task_id"] == task_id
            and consumed["step_id"] == step_id
            and consumed["tool_name"] == spec.name
            and hmac.compare_digest(consumed["arguments_sha256"], expected_digest)
        )
        if not matches:
            self._store.record_security_event(
                decision="blocked_replay",
                reason=(
                    f"Odrzucono niezgodność parametrów lub zakresu dla zgody '{approval_id}' "
                    f"(narzędzie '{spec.name}')."
                ),
                session_id=self._current_session_id(),
                task_id=task_id,
                step_id=step_id,
                tool_name=spec.name,
                risk_level=spec.risk_level.value,
            )
            raise ApprovalReplayError(
                "Zgoda nie odpowiada wykonywanej operacji lub jej parametrom."
            )

        return self._issue_token(spec.name, parsed_args)

    def start_trusted_session(
        self,
        *,
        duration_minutes: int,
        allowed_tools: list[str],
        scope_path: Path | Sequence[Path],
    ) -> dict[str, Any]:
        """Manually activate a time-limited trusted session strictly for R1/R2 tools."""
        if not (1 <= duration_minutes <= 60):
            raise ValueError("Czas trwania sesji zaufanej musi mieścić się między 1 a 60 minutami.")
        if not allowed_tools:
            raise ValueError("Sesja zaufana musi wskazywać co najmniej jedno narzędzie (R1 lub R2).")

        validated_tools: list[str] = []
        for name in allowed_tools:
            spec = self._registry.get(name)
            if spec.risk_level in {RiskLevel.R3, RiskLevel.R4}:
                raise ValueError(
                    f"Sesja zaufana nie może obejmować narzędzia '{name}' o poziomie {spec.risk_level.value} (README §10.4)."
                )
            if spec.risk_level == RiskLevel.R0:
                raise ValueError(
                    f"Narzędzie '{name}' (R0) działa automatycznie i nie wymaga sesji zaufanej."
                )
            if name not in validated_tools:
                validated_tools.append(name)

        now = self._now_provider()
        expires = now + timedelta(minutes=duration_minutes)
        roots = [scope_path] if isinstance(scope_path, Path) else list(scope_path)
        unique_roots: list[str] = []
        for r in roots:
            resolved_str = str(Path(r).resolve())
            if resolved_str not in unique_roots:
                unique_roots.append(resolved_str)
        serialized_scope = ";".join(unique_roots)
        record = self._store.create_trusted_session(
            session_record_id=str(uuid.uuid4()),
            scope_path=serialized_scope,
            allowed_tools=validated_tools,
            expires_at=expires.isoformat(),
        )
        self._store.record_security_event(
            decision="trusted_session_started",
            reason=(
                f"Użytkownik uruchomił sesję zaufaną na {duration_minutes} min "
                f"dla narzędzi: {', '.join(validated_tools)}."
            ),
            session_id=self._current_session_id(),
            risk_level=RiskLevel.R2.value,
        )
        return self._attach_remaining_seconds(record)

    def revoke_trusted_session(self) -> bool:
        """Immediately revoke any active trusted session."""
        revoked = self._store.revoke_active_trusted_session()
        if revoked:
            self._store.record_security_event(
                decision="trusted_session_revoked",
                reason="Użytkownik ręcznie zakończył sesję zaufaną.",
                session_id=self._current_session_id(),
                risk_level=RiskLevel.R2.value,
            )
        return revoked

    def _attach_remaining_seconds(self, record: dict[str, Any]) -> dict[str, Any]:
        now = self._now_provider()
        expires = datetime.fromisoformat(record["expires_at"])
        remaining = max(0, int((expires - now).total_seconds()))
        return {**record, "remaining_seconds": remaining}

    def get_status(self) -> dict[str, Any]:
        """Return current permission policy, active trusted session, and pending approvals."""
        now_iso = self._now_provider().isoformat()
        active_session = self._store.get_active_trusted_session(now_iso=now_iso)
        return {
            "policy": {
                "r0_auto_allow": True,
                "r1_auto_allow": self.get_r1_auto_allow(),
                "r2_requires_approval_or_trusted_session": True,
                "r3_always_requires_approval": True,
                "r4_blocked": True,
            },
            "trusted_session": (
                self._attach_remaining_seconds(active_session) if active_session else None
            ),
            "pending_approvals": self._store.list_pending_approvals(),
            "recent_security_events": self._store.list_security_events(limit=25),
        }
