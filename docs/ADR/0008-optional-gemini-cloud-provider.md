# ADR-0008: Optional Google AI Studio / Gemini API cloud provider

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/config/secrets.py`, `backend/aether/config/logging_setup.py`, `backend/aether/ai/providers/gemini.py`, `backend/aether/ai/engine.py`, `backend/aether/api/ai.py`, `backend/aether/api/server.py`

## Context

According to §3.3, §8.8, §10.7 and §12.3 of the project specification, which [README.md](../../README.md) held at the time, AETHER is a **local-first** assistant, but it allows an optional cloud provider to be connected through the common `AIProvider` interface when the user deliberately turns it on and configures their own API key (for example Google AI Studio / Gemini).

## Architecture decisions

1. **Safe storage of API keys outside the repository and outside SQLite (`SecretStore`)**:
   - The `backend/aether/config/secrets.py` module uses the system credential store (`keyring`) when it is available, or a secure local file in the app's data folder (`settings.data_dir / "secrets" / "secrets.json"`), outside the repository, with `0o600` permissions (POSIX).
   - The API key never reaches the SQLite database, logs, HTTP responses or the frontend.
   - `logging_setup.py` was extended with automatic redaction of Google keys (`AIza...`), the `x-goog-api-key` header and `?key=` parameters.
2. **`GeminiProvider` adapter that follows the `AIProvider` contract**:
   - Implements `generate()`, `stream()` (SSE `?alt=sse`), `list_models()`, `health_check()`, `capabilities()` and `close()` against `https://generativelanguage.googleapis.com/v1beta`.
   - The API key is passed only in the `x-goog-api-key` HTTP header (never in the URL).
   - Errors 401/403 (wrong key), 429 (limit/quota) and 404 (missing model), a timeout and a missing network connection are mapped to clear messages in Polish that do not leak the secret.
3. **Off by default, with explicit information about external transmission**:
   - The cloud is **off by default** (`cloud_enabled=False`, `active_provider="ollama"`). Missing configuration or cloud errors do not block the local Ollama or the deterministic planner.
   - SQLite stores only non-secret preferences (`ai.active_provider`, `ai.cloud.gemini.enabled`, `ai.cloud.gemini.model`).
   - Activating `active_provider="gemini"` requires the cloud to be turned on and a saved key (otherwise `POST /api/v1/ai/cloud/config` returns HTTP 400). Deleting the key or turning the cloud off returns to `ollama` at once.
   - The responses of `GET /api/v1/ai/status` and `POST /api/v1/ai/chat` and the SSE events of `POST /api/v1/ai/chat/stream` return the explicit fields `provider`, `is_cloud` and `cloud_notice`, and LLM-first routing keeps the full Pydantic + `ToolRegistry` + `PermissionManager` (R0–R4) validation.

## Consequences

- No new required external dependencies (the optional `keyring` is detected dynamically, and communication uses the existing `httpx`).
- Full backward compatibility of the existing `/api/v1/ai/*` endpoints.
