"""VisionService: strictly on-demand screen/image analysis with hard privacy invariants."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.tools.ui_automation import classify_sensitive_window
from aether.vision.analyzer import VisionAnalyzer, extract_error_observations
from aether.vision.capture import LocalScreenCapture, ScreenCaptureAdapter, decode_uploaded_image
from aether.vision.foreground import find_user_window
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


class VisionSensitiveWindowError(PermissionError):
    """Raised when the active foreground window is on the hard R4 sensitive denylist."""


def detect_foreground_window_info() -> tuple[str | None, str | None]:
    """Return (title, process) of the window the user sees, looking beneath AETHER itself."""
    window = find_user_window()
    return (window.title, window.process_name) if window is not None else (None, None)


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
        foreground_window_provider: Callable[[], tuple[str | None, str | None]] | None = None,
        region_provider: Callable[[str], ScreenCaptureResult] | None = None,
    ) -> None:
        self._store = store
        self._capture: ScreenCaptureAdapter = capture_adapter or LocalScreenCapture()
        self._ocr: OCREngine = ocr_engine or LocalOCREngine()
        self._analyzer: VisionAnalyzer = analyzer or VisionAnalyzer()
        self._ai_engine = ai_engine
        self._workspace_dir = workspace_dir
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._foreground_window_provider = foreground_window_provider or detect_foreground_window_info
        self._region_provider = region_provider
        self._lock = threading.Lock()
        self._last_analysis_at: str | None = None
        self._last_error: str | None = None

    def get_foreground_window(self) -> tuple[str | None, str | None]:
        try:
            return self._foreground_window_provider()
        except Exception:
            return None, None

    def assert_foreground_window_not_sensitive(self) -> None:
        """Hard R4 guard: block capture & Gemini Vision BEFORE touching screen if active window is sensitive."""
        title, proc_name = self.get_foreground_window()
        match = classify_sensitive_window(window_title=title, process_name=proc_name)
        if match.blocked:
            reason = (
                f"Blokada R4 (Screen Vision): aktywne okno jest wrażliwe ({match.reason}). "
                "Zrzut ekranu został natychmiast zablokowany przed przechwyceniem i wysłaniem."
            )
            sid = self._session_id_provider()
            try:
                self._store.record_security_event(
                    session_id=sid if sid != "uninitialized" else None,
                    task_id=None,
                    step_id=None,
                    tool_name="vision.analyze_screen",
                    risk_level="R4",
                    decision="blocked_r4",
                    reason=reason,
                )
            except Exception:
                pass
            raise VisionSensitiveWindowError(reason)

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
        if not self._ai_engine.is_api_key_configured():
            raise VisionPolicyError(
                "Wysyłka danych Vision do Gemini API jest zablokowana: skonfiguruj najpierw "
                "klucz API w Ustawienia → AI / Gemini."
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
        target: str = "screen",
    ) -> tuple[ScreenCaptureResult, OCRResult]:
        if image_base64 is not None and image_base64.strip():
            capture = decode_uploaded_image(image_base64)
        elif target.startswith("region:") and self._region_provider is not None:
            capture = self._region_provider(target.removeprefix("region:"))
        else:
            self.assert_foreground_window_not_sensitive()
            try:
                capture = self._capture.capture_screen(target=target)  # type: ignore[call-arg]
            except TypeError:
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

    def read_text(self, image_base64: str) -> dict[str, Any]:
        """Local OCR of a picture the user dropped in; ``raw_text`` is for checks only and must not be shown."""
        _capture, ocr = self._run_capture_and_ocr(image_base64=image_base64, target="screen")
        return {
            "available": ocr.available, "reason": ocr.reason, "raw_text": ocr.text, "text": redact_text(ocr.text).strip()
        }  # fmt: skip

    async def analyze(
        self,
        *,
        prompt: str = "",
        mode: VisionMode = "general",
        image_base64: str | None = None,
        allow_cloud: bool = False,
        save_screenshot: bool = False,
        target: str = "screen",
    ) -> dict[str, Any]:
        """Run a single, strictly on-demand screen/image analysis and return structured observations."""
        self._validate_cloud_policy(allow_cloud)

        analysis_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()

        try:
            capture, ocr = self._run_capture_and_ocr(image_base64=image_base64, target=target)
            safe_ocr_text = redact_text(ocr.text).strip()
            detected_errors = extract_error_observations(safe_ocr_text)

            ai_explanation: str | None = None
            ai_error: str | None = None
            model_used: str | None = None
            used_cloud = False

            if (
                mode != "ocr_only"
                and allow_cloud
                and capture.captured
                and capture.image_bytes
                and self._ai_engine is not None
                and hasattr(self._ai_engine, "generate_vision_explanation")
            ):
                sys_prompt = (
                    "Jesteś modułem Screen Vision asystenta AETHER na Windows 11. "
                    "Opisz zwięźle i konkretnie po polsku, co widać na zrzucie ekranu "
                    "oraz wyjaśnij ewentualne błędy lub komunikaty. Nie wymyślaj treści niewidocznych na obrazie."
                )
                usr_prompt = (
                    redact_text(prompt).strip()
                    or (
                        "Wyjaśnij błąd widoczny na ekranie i podaj konkretne kroki naprawy."
                        if mode == "explain_error"
                        else "Opisz, co znajduje się teraz na ekranie."
                    )
                )
                if safe_ocr_text:
                    usr_prompt = f"{usr_prompt}\n\nPomocniczy tekst OCR:\n{safe_ocr_text[:2000]}"
                ai_explanation, model_used, used_cloud = await self._ai_engine.generate_vision_explanation(
                    sys_prompt,
                    usr_prompt,
                    allow_cloud=True,
                    image_bytes=capture.image_bytes,
                    mime_type=capture.mime_type,
                )
                if not ai_explanation:
                    ai_error = getattr(self._ai_engine, "last_vision_error", None)

            observations, summary, warning = self._analyzer.build_observations(
                capture=capture,
                ocr=ocr,
                detected_errors=detected_errors,
                mode=mode,
                prompt=prompt,
                ai_explanation=ai_explanation,
                ai_error=ai_error,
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

    def analyze_sync_for_tool(
        self,
        mode: VisionMode = "general",
        prompt: str = "",
        target: str = "screen",
    ) -> dict[str, Any]:
        """Synchronous Screen Vision entrypoint invoked via ToolRegistry (R2, Gemini Vision + R4 guard)."""
        analysis_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        capture, ocr = self._run_capture_and_ocr(image_base64=None, target=target)
        safe_ocr_text = redact_text(ocr.text).strip()
        detected_errors = extract_error_observations(safe_ocr_text)

        ai_explanation: str | None = None
        ai_error: str | None = None
        model_used: str | None = None
        used_cloud = False
        has_vision_ai = self._ai_engine is not None and hasattr(
            self._ai_engine, "generate_vision_explanation_sync"
        )
        if mode != "ocr_only" and has_vision_ai and not self._ai_engine.is_api_key_configured():
            ai_error = "Klucz API Gemini nie jest skonfigurowany (Ustawienia → AI / Gemini)."
        elif mode != "ocr_only" and has_vision_ai and capture.captured and capture.image_bytes:
            sys_prompt = (
                "Jesteś modułem Screen Vision asystenta AETHER na Windows 11. "
                "Opisz zwięźle po polsku, co widać na zrzucie ekranu i wyjaśnij ewentualne błędy."
            )
            usr_prompt = (
                redact_text(prompt).strip()
                or (
                    "Wyjaśnij błąd widoczny na ekranie."
                    if mode == "explain_error"
                    else "Co znajduje się teraz na ekranie?"
                )
            )
            ai_explanation, model_used, used_cloud = self._ai_engine.generate_vision_explanation_sync(
                sys_prompt,
                usr_prompt,
                image_bytes=capture.image_bytes,
                mime_type=capture.mime_type,
            )
            if not ai_explanation:
                ai_error = getattr(self._ai_engine, "last_vision_error", None)

        observations, summary, warning = self._analyzer.build_observations(
            capture=capture,
            ocr=ocr,
            detected_errors=detected_errors,
            mode=mode,
            prompt=prompt,
            ai_explanation=ai_explanation,
            ai_error=ai_error,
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
            screenshot_saved=False,
            model_used=model_used,
            warning=warning,
        )
        with self._lock:
            self._last_analysis_at = timestamp
            self._last_error = warning if not capture.captured else None
        self._record_event(
            "vision_tool_analysis_completed",
            f"Analiza Screen Vision przez narzędzie R2 ({mode}, target={target}, source={capture.source}, used_cloud={used_cloud})",
        )
        return response.model_dump()
