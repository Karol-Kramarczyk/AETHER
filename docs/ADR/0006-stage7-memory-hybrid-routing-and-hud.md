# ADR-0006: Stage 7 — Memory System, session recovery, hybrid LLM routing and a HUD around the Orb

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/core/memory/`, `backend/aether/ai/intent.py`, `backend/aether/api/memory.py`, `backend/aether/api/commands.py`, `backend/aether/database/sqlite_store.py`, `apps/desktop/src/components/OrbHudStage.tsx`, `SessionRecoveryCard.tsx`, `MemorySettingsCard.tsx`

## Context

Stage 7 implements the requirements of sections 8 and 20 (Stage 7) of the project specification, which [README.md](../../README.md) held at the time, and two additional usability improvements:
1. **Hybrid understanding of natural commands (Part A)**: a local Ollama model recognizes natural phrases (for example “open Notepad” or “how much RAM do I have?”, said in Polish) without weakening the deterministic path or the R0–R4 security limits.
2. **HUD mechanics around the central Orb (Part B)**: the task tile appears in one of 4 slots around the AETHER sphere, with a single, light SVG connecting line in the palette `#101114`/`#191A20`/`#F2F2F5`/`#9275E8`.
3. **Local memory and session recovery (Part C)**: user, project, system and task memory in SQLite (v6), and a single question after startup about resuming the last interrupted task.

## Architecture decisions

1. **Hybrid intent routing (`HybridIntentPlanner`)**:
   - The fast deterministic path in `RuleBasedTaskPlanner` always has priority (0 ms, no GPU load).
   - When the deterministic planner does not recognize a command and the local Ollama responds, `HybridIntentPlanner` calls `generate_intent_completion` in `format: "json"` mode (`temperature=0.0`, `num_ctx<=2048`) with the catalog of available R0–R3 tools from `ToolRegistry`.
   - The JSON result goes through strict Pydantic validation (`LLMIntentClassification` + `spec.args_model.model_validate`), with R4 tools blocked and a short server-side cache (TTL 60 s), so `/commands/route` and `/tasks` do not query Ollama twice.
   - Every tool call that comes from an LLM intent goes through the full path of `PermissionManager` (R0–R4, consents, allowlists) and `ToolRegistry` + `verifier`. Invalid JSON, a `"chat"` intent or a missing Ollama result in a safe fallback.
2. **SQLite v5 -> v6 and `MemoryManager`**:
   - The `memory_entries` table stores entries in the `user`, `project` and `system` categories with an explicit `source`, a `confirmed` flag (which separates confirmed facts from inferences) and `verified_at` (to detect outdated data, `is_stale`).
   - Saving secrets (passwords, tokens, API keys, `Bearer`) is blocked (`MemoryValidationError` -> HTTP 422), and `redact_text` additionally redacts the content.
   - When the backend starts, `prepare_startup_session_recovery` moves interrupted tasks that have steps to the `paused` state and marks **only the single newest one** with the flag `recovery_pending = 1`. Before a resume, `verify_environment_for_resume` runs a non-invasive check of `workspace_dir`, `project_root`, the Git branch and status (`shell=False`, no destructive operations), the result files and the availability of tools.
3. **Light HUD layout (`OrbHudStage`)**:
   - A 3-column Grid layout (`>= 1024px`) places `TaskTile` in one of 4 slots (`top-left`, `top-right`, `bottom-left`, `bottom-right`) in the left or right wing, `AetherOrb` in the center column and `CommandInput` in a separate row below, which guarantees that the elements do not overlap.
   - A `ResizeObserver` recalculates the single SVG line (`#9275E8`) without continuous animation loops, with a responsive vertical fallback in narrower windows.

## Consequences

- No additional external dependencies.
- Full local isolation is kept (`127.0.0.1`), with no secrets in the Memory System or in the frontend.
- A foundation for Stage 8 (Voice Engine) and for further extensions of the project context.
