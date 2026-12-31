# ADR-0002: Stage 3 — Local AI Engine, Ollama adapter, command routing and SQLite v3

- **Status:** Implemented in Stage 3
- **Date:** 2026-12-06
- **Context:** the project specification, which [README.md](../../README.md) held at the time (sections 4.2, 12, 17 and 20), and [ADR-0001](0001-stage1-runtime-and-backend.md)

## 1. Hardware context and assumptions

The target machine runs Windows 11 Pro on an AMD Ryzen 3 3200G (4C/4T) with 16 GB of RAM and an NVIDIA GTX 1650 SUPER (4 GB of VRAM).

Overriding requirements from the specification:
- **Local-first** mode: basic operation needs no cloud and no paid API.
- A missing AI runtime (such as Ollama) or a model that has not been downloaded must not block the start of the app or deterministic system tasks.
- At most one light, quantized model is loaded at a time, with explicit reporting of the VRAM budget.

## 2. Architecture decisions

1. **Common `AIProvider` contract (`backend/aether/ai/providers/base.py`):**
   - Defines one interface (`health_check`, `capabilities`, `list_models`, `generate`, `stream`, `close`) that does not depend on a specific engine, so an alternative local runtime or an optional cloud adapter can be added later.
2. **`OllamaProvider` adapter limited to the loopback (`backend/aether/ai/providers/ollama.py`):**
   - Communicates through `httpx.AsyncClient` (moved from the `dev` dependencies to the main dependencies in `backend/pyproject.toml`, with no new external packages).
   - `validate_local_ollama_url` rejects addresses other than `127.0.0.1` / `localhost` / `::1`, which prevents data from being sent off the computer by accident.
   - Supports both full generation (`/api/chat`, `stream: false`) and NDJSON streaming (`/api/chat`, `stream: true`), with explicit error mapping (`ProviderUnavailableError`, `ModelNotFoundError`).
3. **Models chosen for 4 GB of VRAM, with explicit licenses (`backend/aether/ai/routing/router.py`):**
   - `ModelRouter` checks that the configured model is available and compares the file size with a safe VRAM budget (about 82% of the VRAM detected with `nvidia-smi`, or a threshold of 3.4 GB). It issues a warning when layers are at risk of moving to CPU RAM.
   - Recommended candidates for 4 GB of VRAM (Q4_K_M quantization):
     - `qwen2.5:1.5b` (~1.0 GB, **Apache-2.0**): the lightest one, with a permissive license;
     - `qwen2.5:3b` (~1.9 GB, **Qwen Research License, non-commercial**): the default candidate for the Polish language benchmark;
     - `llama3.2:3b` (~2.0 GB, **Llama 3.2 Community License**): the 3B alternative.
4. **Central command routing in the backend (`backend/aether/api/commands.py`):**
   - The `POST /api/v1/commands/route` endpoint is the single source of truth. If `TaskManager` recognizes a deterministic task (for example “Run system diagnostics”, said in Polish), the command goes to `task`. Otherwise, if the local AI provider responds, it goes to `chat`. When the AI provider is unavailable, it goes to `task`, which honestly reports that the command is not supported instead of pretending to be AI.
   - The frontend (`App.tsx`) does not duplicate the planner's list of commands.
5. **Atomic saving of conversation turns and the SQLite v3 migration (`backend/aether/database/sqlite_store.py`, `backend/aether/ai/engine.py`):**
   - The `v2 -> v3` migration safely adds the `conversations` and `messages` tables without touching `sessions`, `events`, `tasks` and `task_steps`.
   - `AIEngine.chat_stream` saves the user's message and the assistant's answer in SQLite only after it has a complete, non-empty answer. An interrupted stream (`AbortController`) or an SSE error (`event: error`) leaves no orphaned messages in the database or in the UI state.
6. **SSE streaming through the existing Vite proxy (`backend/aether/api/ai.py`):**
   - The `POST /api/v1/ai/chat/stream` endpoint returns `text/event-stream` (`event: meta`, `token`, `done`, `error`), so the authorization token still stays only in the Node/Vite process (no `VITE_*` and no tokens in a WebSocket URL).

## 3. Known limits of Stage 3

- The **Ollama** service is currently not installed on the development machine. The `OllamaProvider` adapter, NDJSON/SSE streaming, routing and error handling were tested automatically against a local HTTP transport (`httpx.MockTransport`) and live against the backend and the Vite proxy without Ollama. A full benchmark with a live `ollama serve` process requires installing Ollama by hand and downloading a model (for example `ollama pull qwen2.5:1.5b` or `ollama pull qwen2.5:3b`).
- In Stage 3 the AI model has no access to system tools or to the R0–R4 permissions (Stages 4 and 5). The system prompt forbids it to simulate operations on the computer.
