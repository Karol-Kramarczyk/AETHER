# ADR-0010: Stage 9 — Vision (one-time screen analysis on demand)

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/vision/`, `backend/aether/api/vision.py`, `backend/aether/tools/builtin.py`, `backend/aether/tools/models.py`, `backend/aether/ai/engine.py`, `backend/aether/core/diagnostics.py`, `backend/aether/api/server.py`

## Context

§4.5 and Stage 9 (§20) of the project specification, which [README.md](../../README.md) held at the time, define the Vision module as a tool for a one-time reading of a screenshot on demand, for OCR and for explaining errors, with hard privacy guarantees: no screen recording in the background, no sending of screenshots to the cloud by default and no saving of screenshots to disk by default.

## Architecture decisions

1. **Modular architecture of `backend/aether/vision/`**:
   - `capture.py`: `ScreenCaptureAdapter` + a lazy `LocalScreenCapture` (`mss`/`Pillow`, with an honest headless fallback when there is no `DISPLAY`/`Wayland`) and a strict validator of uploaded `PNG`/`JPEG` images (`decode_uploaded_image`, a limit of 10 MB, a check of binary signatures). No threads or timers in the background.
   - `ocr.py`: `OCREngine` + a lazy `LocalOCREngine` (`pytesseract`+`tesseract` / `easyocr`, with an honest `available=False` when the package is missing).
   - `analyzer.py`: deterministic recognition of typical errors (Python traceback, HTTP 4xx/5xx, Windows/PowerShell, TypeScript/npm), redaction of secrets (`redact_text`) and an optional contextual explanation from local AI, always presented as an observation with an explicit disclaimer (`OBSERVATION_DISCLAIMER`).
   - `service.py`: `VisionService` with the invariants `background_recording=False`, `cloud_upload_default=False` and `save_screenshot=False` by default.
2. **Hard cloud boundary and control in `ToolRegistry` / `PermissionManager` (R0–R4)**:
   - Registered the `vision.analyze_screen` tool (`R1`, with Polish examples in the JSON catalog), whose scope validator (`_vision_analyze_scope`) unconditionally rejects `allow_cloud=True` and `save_screenshot=True`: the LLM can never send a screenshot to the cloud or save it to disk.
   - In `AIEngine.generate_vision_explanation(..., allow_cloud=False)`, Vision analysis stays 100% local by default even when Gemini is active in the chat (it uses only the local Ollama or the deterministic analyzer).
   - An explicit `allow_cloud=True` on `POST /api/v1/vision/analyze` requires a cloud provider that is turned on and configured (otherwise HTTP 400 + a `blocked_policy` entry in `security_events`).
3. **Authenticated API and diagnostics**:
   - `GET /api/v1/vision/status` and `POST /api/v1/vision/analyze` (audited in `security_events`).
   - `core/diagnostics.py` reports `vision_capture` and `vision_ocr` without taking a screenshot.

## Consequences

- No mandatory heavy graphics libraries. The analysis of an uploaded PNG/JPEG image is fully functional and can be tested with mocks in a headless environment.
