# ADR-0003: Stage 4 — Tool Registry, Permission Manager (R0–R4), one-time consents and trusted sessions

- **Status:** Implemented in Stage 4
- **Date:** 2026-12-06
- **Context:** the project specification, which [README.md](../../README.md) held at the time (sections 9, 10, 19.3 and 20), and [ADR-0001](0001-stage1-runtime-and-backend.md)

## 1. Goal and security assumptions

Stage 4 introduces a central **Tool Registry** and a **Permission Manager** that enforces the risk levels **R0–R4** before every tool run. In line with §10 of the specification:
- Neither the language model nor a tool is an authorization mechanism. They cannot lower a risk level or grant themselves permissions.
- Tools get no direct access to the SQLite database or to `PermissionManager`.
- Every user consent is bound to exactly one specific operation and its parameters (protection against replay and against swapped arguments).

## 2. Architecture

1. **`ToolRegistry` (`backend/aether/tools/models.py`, `registry.py`, `builtin.py`):**
   - Every tool is registered as an immutable `ToolSpec` (`frozen=True`) with a Pydantic argument model (`ConfigDict(extra="forbid")`), a scope validator (`scope_validator`), an availability check (`availability_check`), a handler and an independent result verifier (`verifier`).
   - Tools receive only a limited `ToolExecutionContext` (the `workspace_notes` working folder, the host and port, and read-only diagnostic callbacks).
   - `ToolRegistry.execute(...)` requires a one-time, cryptographically signed `AuthorizationToken`, which only `PermissionManager` issues and which is burned immediately (`verify_and_burn_token`).
2. **`PermissionManager` (`backend/aether/core/permissions/manager.py`):**
   - Enforces the exact **R0–R4** definitions from §10.1 of the specification:
     - **R0**: automatic reading within the allowed scope;
     - **R1**: automatic only when the user's setting allows it (`permissions.r1_auto_allow`), otherwise it needs consent;
     - **R2**: needs the user's consent, unless an active **trusted session** covers exactly this tool and its scope;
     - **R3**: **always** needs a separate, unambiguous consent from the user (never covered by a trusted session);
     - **R4**: **always blocked** in the basic version (`PermissionDeniedError`).
   - **Protection against replay and swapped parameters:** an `ApprovalRequest` in SQLite stores `arguments_sha256` (a digest of the canonical JSON of the validated arguments), `task_id`, `step_id` and `tool_name`. The atomic operation `consume_approval_request` (`UPDATE ... WHERE status = 'approved' AND consumed_at IS NULL`) guarantees that a consent is used only once.
   - **Trusted session (`TrustedSession`):** started only by the user, by hand, for 1–60 minutes and for selected `R1`/`R2` tools in a limited scope (`workspace_notes`). It expires automatically, can be revoked at once, is visible in the UI and is recorded in `security_events`.
3. **SQLite v4 (`backend/aether/database/sqlite_store.py`):**
   - A safe `v3 -> v4` migration adds the `approval_requests`, `trusted_sessions` and `security_events` tables and the `tool_name` / `tool_args_json` columns in `task_steps`, and keeps all existing data.
4. **Scope of the built-in tools in Stage 4:**
   - Instead of premature, unrestricted control of Windows (Stage 5), Stage 4 delivers controlled diagnostic tools (`system.health_check`, `system.collect_diagnostics`, `tools.list_registered`: R0), operations on notes strictly inside the working folder `%LOCALAPPDATA%\AETHER\data\workspace_notes` (`notes.list`: R1, `notes.save`: R2, `notes.delete`: R3) and the `system.elevated_maintenance` guard (R4).
