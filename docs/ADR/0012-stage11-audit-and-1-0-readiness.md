# ADR-0012: Stage 11 — Security audit, stabilization and AETHER 1.0 readiness

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/api/security.py`, `backend/aether/config/logging_setup.py`, `backend/tests/test_security_audit_1_0.py`, `docs/DEVELOPMENT.md`, `docs/SECURITY.md`, `README.md`

Section numbers (§) refer to the project specification, which [README.md](../../README.md) held at the time.

## Context

Stage 11 closes the implementation cycle of AETHER 1.0. It requires a full security audit (all 10 points of §19.3), verification of the isolation of all new endpoints from Phases 1–5, consistent installation and security documentation, and an honest update of the stage statuses and the AETHER 1.0 checklist in `README.md`.

## Audit results and actions taken

1. **Audit of API endpoints and runtime mechanisms**:
   - Verified that all routers (`tasks`, `ai`, `commands`, `permissions`, `plugins`, `memory`, `voice`, `vision`) as well as `/api/v1/status` and `/api/v1/diagnostics` require the session token (`require_session_token`).
   - Verified that there is no `shell=True`, `eval()`, `exec()` or listening on `0.0.0.0` anywhere in the code of the backend and the plugins.
   - Hardened `LocalIsolationMiddleware` (`backend/aether/api/security.py`) to reject requests with the `Sec-Fetch-Site: cross-site` header (HTTP 403), in addition to the validation of `Host` and `Origin`.
   - Extended `backend/aether/config/logging_setup.py` with explicit masking of the `X-AETHER-Token` header.
2. **Audit test suite `backend/tests/test_security_audit_1_0.py`**:
   - Added 10 dedicated tests that map 1:1 to the security requirements of §19.3 (R0–R4, trusted session, shell injection block, plugin isolation and tamper detection, loopback + auth + Host + CSRF for the 18 new endpoints from Phases 1–5, task cancellation and masking of secrets).
3. **Documentation and honest reporting of the hardware status**:
   - Created `docs/DEVELOPMENT.md` (installation on Windows 11 and Linux/CI, configuration of Ollama and Gemini, tests, clearing data and uninstalling) and `docs/SECURITY.md` (the R0–R4 matrix, isolation, privacy of Voice/Vision, an explicit limitation of plugin isolation).
   - Updated `README.md` (header, §20, §21) with a clear distinction between automated tests verified in a Linux/cloud environment (with hardware mocks) and items that need a final manual check on the target Windows 11 hardware (GTX 1650 SUPER, microphone/speakers, OS screenshots, the Windows installer).

## Consequences

- No known critical vulnerabilities in the audited architecture of the local backend and extensions.
- Full transparency for the user about the scope of the automated tests and the remaining hardware verification steps on Windows 11.
