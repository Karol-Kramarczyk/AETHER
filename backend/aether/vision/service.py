"""VisionService: strictly on-demand screen/image analysis with hard privacy invariants."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.vision.analyzer import VisionAnalyzer, extract_error_observations
from aether.vision.capture import LocalScreenCapture, ScreenCaptureAdapter, decode_uploaded_image
from aether.vision.models import (
    OBSERVATION_DISCLAIMER,
    OCRResult,
    ScreenCaptureResult,
    VisionAnalysisResponse,
    VisionMode,
    VisionStatusResponse,
)
from aether.vision.ocr import LocalOCREngine, OCREngine


class VisionPolicyError(ValueError):
    """Raised when a Vision request violates privacy/cloud consent policy."""


class VisionService:
    """Coordinates on-demand capture, local OCR, and observation-only analysis.

    Hard privacy invariants (README.md §4.5):
    - ``background_recording`` is ALWAYS ``False`` (no background capture threads or timers).
    - ``cloud_upload_default`` is ALWAYS ``False`` (screenshots/OCR never leave the device by default).
    - Screenshots are NEVER stored in SQLite memory/events or logs.
    - ``save_screenshot`` defaults to ``False``.
    """

    background_recording: bool = False
    cloud_upload_default: bool = False

    def __init__(
        self,
        store: SQLiteStore,
        *,
        capture_adapter: ScreenCaptureAdapter | None = None,
        ocr_engine: OCREngine | None = None,
        analyzer: VisionAnalyzer | None = None,
        ai_engine: Any = None,
        workspace_dir: Path | None = None,
        session_id_provider: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._capture: ScreenCaptureAdapter = capture_adapter or LocalScreenCapture()
        self._ocr: OCREngine = ocr_engine or LocalOCREngine()
        self._analyzer: VisionAnalyzer = analyzer or VisionAnalyzer()
        self._ai_engine = ai_engine
        self._workspace_dir = workspace_dir
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._lock = threading.Lock()
        self._last_analysis_at: str | None = None
        self._last_error: str | None = None

    def _record_event(self, event_type: str, message: str) -> None:
        try:
            sid = self._session_id_provider()
            self._store.record_event(
                event_type=event_type,
                source="aether.vision",
                message=redact_text(message),
                session_id=sid if sid != "uninitialized" else None,
            )
        except Exception:
            pass

    def get_status(self) -> dict[str, Any]:
        """Report honest capture/OCR readiness and privacy guarantees without capturing anything."""
        with self._lock:
            last_at = self._last_analysis_at
            last_err = self._last_error

        status = VisionStatusResponse(
            background_recording=False,
            cloud_upload_default=False,
            capture_available=self._capture.is_available(),
            capture_engine=self._capture.engine_name,
            capture_reason=self._capture.availability_reason(),
            ocr_available=self._ocr.is_available(),
            ocr_engine=self._ocr.engine_name,
            ocr_reason=self._ocr.availability_reason(),
            last_analysis_at=last_at,
            last_error=last_err,
        )
        return status.model_dump()

    def _validate_cloud_policy(self, allow_cloud: bool) -> None:
        if not allow_cloud:
            return
        if self._ai_engine is None:
            raise VisionPolicyError(
                "Wysyłka danych Vision do chmury jest niedostępna (brak skonfigurowanego silnika AI)."
            )
        if not self._ai_engine.is_cloud_enabled() or not self._ai_engine.is_cloud_key_configured():
            raise VisionPolicyError(
                "Wysyłka danych Vision do chmury jest zablokowana: najpierw włącz opcjonalnego "
                "providera chmurowego i skonfiguruj klucz API w Ustawieniach."
            )

    def _save_screenshot_if_requested(
        self, capture: ScreenCaptureResult, analysis_id: str, save_screenshot: bool
    ) -> bool:
        if not save_screenshot or not capture.captured or not capture.image_bytes:
            return False
        if self._workspace_dir is None:
            return False
        ext = "jpg" if capture.mime_type == "image/jpeg" else "png"
        captures_dir = self._workspace_dir / "vision_captures"
        captures_dir.mkdir(parents=True, exist_ok=True)
        target = captures_dir / f"vision_{analysis_id[:12]}.{ext}"
        target.write_bytes(capture.image_bytes)
        return True

    def _run_capture_and_ocr(
        self,
        *,
        image_base64: str | None,
    ) -> tuple[ScreenCaptureResult, OCRResult]:
        if image_base64 is not None and image_base64.strip():
            capture = decode_uploaded_image(image_base64)
        else:
            capture = self._capture.capture_screen()

        if capture.captured and capture.image_bytes:
            ocr = self._ocr.extract_text(capture.image_bytes, mime_type=capture.mime_type)
        else:
            ocr = OCRResult(
                text="",
                confidence=0.0,
                engine=self._ocr.engine_name,
                available=self._ocr.is_available(),
                reason=self._ocr.availability_reason(),
            )
        return capture, ocr

    async def analyze(
        self,
        *,
        prompt: str = "",
        mode: VisionMode = "general",
        image_base64: str | None = None,
        allow_cloud: bool = False,
        save_screenshot: bool = False,
    ) -> dict[str, Any]:
        """Run a single, strictly on-demand screen/image analysis and return structured observations."""
        self._validate_cloud_policy(allow_cloud)

        analysis_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()

        try:
            capture, ocr = self._run_capture_and_ocr(image_base64=image_base64)
            safe_ocr_text = redact_text(ocr.text).strip()
            detected_errors = extract_error_observations(safe_ocr_text)

            ai_explanation: str | None = None
            model_used: str | None = None
            used_cloud = False

            if (
                mode != "ocr_only"
                and safe_ocr_text
                and self._ai_engine is not None
                and hasattr(self._ai_engine, "generate_vision_explanation")
            ):
                sys_prompt, usr_prompt = self._analyzer.build_ai_prompt(
                    safe_ocr_text, mode=mode, user_prompt=prompt
                )
                ai_explanation, model_used, used_cloud = await self._ai_engine.generate_vision_explanation(
                    sys_prompt,
                    usr_prompt,
                    allow_cloud=allow_cloud,
                )

            observations, summary, warning = self._analyzer.build_observations(
                capture=capture,
                ocr=ocr,
                detected_errors=detected_errors,
                mode=mode,
                prompt=prompt,
                ai_explanation=ai_explanation,
            )
            screenshot_saved = self._save_screenshot_if_requested(
                capture, analysis_id, save_screenshot
            )

            response = VisionAnalysisResponse(
                analysis_id=analysis_id,
                timestamp=timestamp,
                mode=mode,
                source=capture.source,
                capture_engine=capture.engine,
                ocr_engine=ocr.engine,
                ocr_text=safe_ocr_text,
                ocr_confidence=round(ocr.confidence, 3),
                observations=observations,
                detected_errors=detected_errors,
                summary=summary,
                disclaimer=OBSERVATION_DISCLAIMER,
                used_cloud=used_cloud,
                screenshot_saved=screenshot_saved,
                model_used=model_used,
                warning=warning,
            )

            with self._lock:
                self._last_analysis_at = timestamp
                self._last_error = warning if not capture.captured else None

            self._record_event(
                "vision_analysis_completed",
                (
                    f"Jednorazowa analiza Vision ({mode}, source={capture.source}, "
                    f"used_cloud={used_cloud}, screenshot_saved={screenshot_saved})"
                ),
            )
            return response.model_dump()
        except Exception as exc:
            with self._lock:
                self._last_error = redact_text(str(exc))
            raise

    def analyze_sync_for_tool(self, mode: VisionMode = "general", prompt: str = "") -> dict[str, Any]:
        """Synchronous strictly-local analysis entrypoint invoked via ToolRegistry (R1, no cloud, no disk save)."""
        analysis_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        capture, ocr = self._run_capture_and_ocr(image_base64=None)
        safe_ocr_text = redact_text(ocr.text).strip()
        detected_errors = extract_error_observations(safe_ocr_text)
        observations, summary, warning = self._analyzer.build_observations(
            capture=capture,
            ocr=ocr,
            detected_errors=detected_errors,
            mode=mode,
            prompt=prompt,
            ai_explanation=None,
        )
        response = VisionAnalysisResponse(
            analysis_id=analysis_id,
            timestamp=timestamp,
            mode=mode,
            source=capture.source,
            capture_engine=capture.engine,
            ocr_engine=ocr.engine,
            ocr_text=safe_ocr_text,
            ocr_confidence=round(ocr.confidence, 3),
            observations=observations,
            detected_errors=detected_errors,
            summary=summary,
            disclaimer=OBSERVATION_DISCLAIMER,
            used_cloud=False,
            screenshot_saved=False,
            model_used=None,
            warning=warning,
        )
        with self._lock:
            self._last_analysis_at = timestamp
            self._last_error = warning if not capture.captured else None
        self._record_event(
            "vision_tool_analysis_completed",
            f"Lokalna analiza Vision przez narzędzie R1 ({mode}, source={capture.source})",
        )
        return response.model_dump()
