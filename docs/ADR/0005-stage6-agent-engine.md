# ADR-0005: Stage 6 — Agent Engine, multi-step tasks, pause/resume and limited self-repair

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/core/tasks/`, `backend/aether/database/sqlite_store.py`, `backend/aether/api/tasks.py`, `apps/desktop/src/`

Section numbers (§) refer to the project specification, which [README.md](../../README.md) held at the time.

## Context

Stages 2–5 delivered basic task orchestration, the AI Engine (Ollama), the Tool Registry and the R0–R4 Permission Manager with the Windows Control tools. To meet the requirements of Stage 6 (§5.2, §6, §18, §20), the system needed:
1. Multi-step planning with explicit dependencies between steps, and with the intent (`intent`), the execution (`tool_name`/`tool_args`), the result (`result`) and the verification of the success condition (`verification`) kept separate.
2. A status of the parent task (`TaskStatus`) that is derived deterministically, only from the step statuses (`pending`, `ready`, `running`, `waiting_for_approval`, `completed`, `failed`, `skipped`, `cancelled`) and from confirmed verification.
3. A safe pause, the context persisted in SQLite, and a safe resume that does not repeat steps that modify the system.
4. Limited self-repair of errors (§18: at most 1 attempt with changed conditions + another verification + the error report from §18.4).

## Architecture decisions

1. **SQLite schema migration v4 -> v5**:
   - The `tasks` table was extended with `execution_context_json`, `error_report_json` and `paused_at`.
   - The `task_steps` table was extended with `intent`, `success_condition`, `depends_on_json`, `mutates_state`, `output_key`, `condition_type`, `verification_json` and `repair_json`.
   - When the backend restarts, `mark_interrupted_tasks_failed` marks only interrupted active tasks (`pending`, `planning`, `running`, `waiting_for_approval`) as failed, and keeps cleanly paused tasks (`paused`) in SQLite.
2. **Deterministic `derive_task_status` function**:
   - `TaskStatus.COMPLETED` can be derived only when the list of steps is not empty and every step has `status == "completed"` and `verification["verified"] is True`. Missing verification forces `TaskStatus.FAILED`.
3. **Safe pause and resume (`POST /pause`, `POST /resume`)**:
   - A pause takes effect at a safe point: before the handler of a step starts (or during `waiting_for_approval`, which cancels the unused consent and moves the step back to `ready`), or atomically after the current step has finished and has been verified.
   - On resume, steps with the `completed` status are skipped and never run again (this protects against duplicated writes/appends and against starting an app twice).
4. **Limited self-repair (§18, `recovery.py`)**:
   - A fixed limit, `MAX_REPAIR_ATTEMPTS_PER_STEP = 1`.
   - A hard ban on repairs after permission errors, a refused consent, an R4 block, a violation of the path scope or allowlist, and validation errors.
   - An enforced invariant, `repaired_args != resolved_args`: the system never repeats an identical command without changing the conditions.
   - Every repair call goes through `PermissionManager` and `ToolRegistry`. If it fails, the task stops, the following steps get the `skipped` status, and the user receives a structured `TaskErrorReport` (§18.4).
5. **A single `TaskTile` and the `paused` state of the sphere**:
   - The whole multi-step flow (including R2/R3 consents for later steps, the Pause / Resume / Stop buttons, the §18.4 error report and separate Intent/Execution/Verification/Result details) is shown consistently on one main tile.

## Consequences

- No additional external dependencies.
- Full backward compatibility with existing SQLite databases (automatic migration v1..v4 -> v5) and with the tests of Stages 1–5.
- In Stage 7 (Memory System), the saved task context and the `paused` state will be able to feed the mechanism that recovers the last task after the app restarts.
