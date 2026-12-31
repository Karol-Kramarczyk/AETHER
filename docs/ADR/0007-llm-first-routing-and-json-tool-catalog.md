# ADR-0007: LLM-first routing with a structured JSON tool catalog

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/tools/models.py`, `backend/aether/tools/registry.py`, `backend/aether/tools/builtin.py`, `backend/aether/tools/windows_control.py`, `backend/aether/ai/intent.py`, `backend/aether/ai/engine.py`, `backend/aether/ai/routing/router.py`, `backend/aether/api/commands.py`, `backend/aether/api/tasks.py`, `backend/aether/api/permissions.py`

## Context

In Stage 7 ([ADR-0006](0006-stage7-memory-hybrid-routing-and-hud.md)) routing worked in a deterministic, then hybrid order: `RuleBasedTaskPlanner` had priority, and the local LLM ran only for phrases that the planner did not recognize and received just a flattened text list of tools. This approach limited the understanding of colloquial Polish commands and of multi-step planning, and it could also hide the model's contextual interpretation.

## Architecture decisions

1. **Structured JSON tool catalog in `ToolRegistry`**:
   - `ToolSpec` was extended (in a backward-compatible way) with `short_description` and colloquial Polish `examples`.
   - `ToolRegistry.build_tool_catalog(...)` and `ToolRegistry.export_tool_catalog_json(...)` generate a JSON object for every tool with `name`, `short_description`, `examples`, `args_schema` (from `spec.args_model.model_json_schema()`) and an informational `risk_level`.
   - By default, the catalog passed to the LLM leaves out critical `R4` tools and tools that are not available in the current context.
   - Added the authenticated endpoint `GET /api/v1/tools/catalog` (next to the backward-compatible `GET /api/v1/tools`).
2. **True LLM-first routing (`POST /api/v1/commands/route` + `POST /api/v1/tasks`)**:
   - When an AI provider (such as Ollama) is available, **all user commands go to the LLM first**, together with the structured JSON tool catalog (`num_ctx=3072`, `temperature=0.0`, `format="json"`).
   - The model returns a JSON decision: a single tool (`intent: "tool"`), a multi-step plan (`intent: "plan"`, at most 6 steps with a sequential `depends_on`) or ordinary chat (`intent: "chat"`).
   - `POST /api/v1/tasks` consumes the validated plan from a short cache (TTL 60 s) before it turns to the deterministic planner.
3. **Strict R0–R4 security limits and a safe fallback**:
   - Every tool proposal from the LLM goes through `evaluate_llm_intent`: a check that the tool exists in `ToolRegistry`, the `R4` block, rejection of attempts to change or lower `risk_level` or to pass flags that bypass permissions (`bypass_approval`, `auto_approve` and so on), strict Pydantic validation (`extra="forbid"`) and scope validation (`scope_validator`).
   - The execution of every step still goes through the full control of `PermissionManager` (R0–R4, one-time consents, trusted session, one-time capability token) and an independent check of the result in `ToolRegistry`.
   - When Ollama is unavailable, a timeout or HTTP error occurs, or the model returns invalid JSON, the router safely falls back to the deterministic `RuleBasedTaskPlanner` (`source: "deterministic_fallback"`), or to chat or an honest offline message (`offline_fallback`).

## Consequences

- Full backward compatibility of the `/api/v1/commands/route` contract (`route`, `source`, `reason`, `tool_name` + the optional `tool_names`, `step_count`, `rejected_tool`).
- No new external dependencies, full isolation on `127.0.0.1` and no way for the LLM to bypass permissions.

## Optimization update (4 GB of VRAM / `qwen2.5:3b`)

- Added a separate, ultra-compact tool catalog for the router prompt (`ToolRegistry.build_router_tool_catalog` / `export_router_tool_catalog_json`: only `name`, a one-sentence description `desc`, minimal `args` and 1–2 colloquial examples) and 4 short few-shot JSON examples (3 tools + 1 chat), which cut the prompt from ~10.6 KB to ~4.5 KB.
- Tuned the router call in Ollama for the GTX 1650 SUPER (4 GB of VRAM): `format="json"`, `temperature=0.0`, `num_ctx=2048`, `num_predict=160`, `keep_alive="15m"`. Removed redundant `/api/tags` queries and added a 60-second cache for the `nvidia-smi` probe.
- Unambiguous ready-made commands (the example buttons and explicit syntax) take a fast path without an LLM call. For colloquial Polish phrases (for example “open Notepad”, “how much RAM do I have and what CPU?” or “check the Git status in the repository”), safe normalization and a deterministic fallback were added, which also work when the small model returns `chat` or invalid JSON, without weakening the Pydantic validation, `ToolRegistry` and `PermissionManager` (R0–R4).
- Added local telemetry of the routing time (ms, the path `llm_router` / `deterministic_fallback` / `chat`, the selected tool) in the backend logs (`aether.ai.routing`), with automatic masking of secrets.
