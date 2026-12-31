# ADR-0011: Stage 10 — Plugin system (manifest v1.0, AST validation, isolated subprocess and approval)

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/plugins/`, `backend/aether/api/plugins.py`, `backend/aether/tools/registry.py`, `backend/aether/core/diagnostics.py`, `backend/aether/api/server.py`, `plugins/text-utils/`, `plugins/workspace-notes/`

## Context

§11 and Stage 10 (§20) of the project specification, which [README.md](../../README.md) held at the time, require a modular extension system in which plugins cannot activate themselves, have no access to internal databases or permission settings, and must pass a versioned manifest, static validation, isolated tests and the user's explicit approval before activation.

## Architecture decisions

1. **Versioned manifest v1.0 and static AST validation (`validator.py`)**:
   - The Pydantic schema `PluginManifest` (`schema_version: "1.0"`, `id`, `entrypoint`, `capabilities`, `permissions`, `risk_level`, `tools`).
   - The validator unconditionally rejects `permissions.admin=true`, `risk_level="R4"`, path traversal in `entrypoint`, a missing `run_tool(tool_name, args)`, dangerous modules and calls (`subprocess`, `ctypes`, `winreg`, `eval`, `exec`, `compile`, `__import__`, `importlib`, `pickle`, `os.system`, `shutil.rmtree`), undeclared network modules (`socket`, `urllib`, `http`, `httpx`, `requests`) with `network=false`, and every import of internal `aether.*` modules.
   - A deterministic `SHA-256` digest is computed from `manifest.json` and all `.py` files of the plugin.
2. **Isolated subprocess (`runner.py`) and honest information about the limits of isolation**:
   - Plugin tools run only through `subprocess.run([sys.executable, "-I", ...], shell=False)` with a reduced environment without `AETHER_SESSION_TOKEN` or API keys, with a time limit (5 s) and an output limit (64 KB), and communicate only through JSON (stdin/stdout).
   - In line with §11.3 of the specification, the API returns an explicit `isolation_notice`, which says that a Python subprocess does not replace a full OS-level sandbox for untrusted code.
3. **Strict life cycle without self-activation (`PluginManager`)**:
   - Every newly discovered plugin starts as `disabled` (`accepted=False`, `enabled=False`).
   - Order of transitions: `validate` -> `test` (smoke + negative security tests + an `env` isolation test) -> `accept` (for the current `SHA-256`) -> `enable` (dynamic registration in `ToolRegistry` as `plugin.<id>.<tool>` under the full control of `PermissionManager`).
   - A file changed after approval is detected automatically by the `SHA-256` mismatch, which marks the plugin as `tampered`, turns it off and unregisters its tools at once (`ToolRegistry.unregister`).
4. **Two safe example plugins, off by default**:
   - `plugins/text-utils` (R0: `text_stats`, `format_json`) and `plugins/workspace-notes` (R0: `extract_todos`), without file, network or administrator permissions.

## Consequences

- The life cycle of plugins is fully auditable in `security_events` and visible in diagnostics.
- No new external dependencies; all R0–R4 security limits are kept.
