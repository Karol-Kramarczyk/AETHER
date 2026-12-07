"""Stage 9 Vision tests: on-demand screen/image analysis, OCR error detection, privacy invariants, and ToolRegistry/PermissionManager enforcement."""

from __future__ import annotations

import base64
import json
import struct
import time
import zlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.engine import AIEngine, GEMINI_API_KEY_SECRET
from aether.ai.providers.gemini import GeminiProvider
from aether.ai.providers.ollama import OllamaProvider
from aether.api.server import create_app
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.core.permissions.manager import PermissionDecisionKind, PermissionManager
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolScopeViolationError
from aether.vision.models import OBSERVATION_DISCLAIMER, OCRResult, ScreenCaptureResult
from aether.vision.service import VisionService

TEST_TOKEN = "aether_stage9_vision_test_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyFakeVisionTestKeyOnly0123456789abcd"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_minimal_png(width: int = 16, height: int = 12) -> bytes:
    """Construct a valid minimal PNG image in pure stdlib (no Pillow required)."""

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_scanlines = b"".join(b"\x00" + (b"\x10\x11\x14" * width) for _ in range(height))
    idat = zlib.compress(raw_scanlines)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


class MockScreenCapture:
    """Mock capture adapter verifying strictly on-demand single-frame calls."""

    def __init__(self, *, available: bool = True, png_bytes: bytes | None = None) -> None:
        self._available = available
        self._png = png_bytes or _make_minimal_png(1280, 720)
        self.capture_calls = 0

    @property
    def engine_name(self) -> str:
        return "mock-mss" if self._available else "headless"

    def is_available(self) -> bool:
        return self._available

    def availability_reason(self) -> str | None:
        return None if self._available else "Brak ekranu w środowisku headless (mock)."

    def capture_screen(self) -> ScreenCaptureResult:
        self.capture_calls += 1
        if not self._available:
            return ScreenCaptureResult(
                captured=False,
                source="unavailable",
                engine="headless",
                reason=self.availability_reason(),
                image_bytes=None,
            )
        return ScreenCaptureResult(
            captured=True,
            source="screen",
            engine="mock-mss",
            mime_type="image/png",
            width=1280,
            height=720,
            image_bytes=self._png,
        )


class MockOCREngine:
    """Mock OCR adapter returning controlled text for deterministic error analysis tests."""

    def __init__(self, text: str, *, available: bool = True, confidence: float = 0.91) -> None:
        self._text = text
        self._available = available
        self._confidence = confidence
        self.calls = 0

    @property
    def engine_name(self) -> str:
        return "mock-tesseract" if self._available else "unavailable"

    def is_available(self) -> bool:
        return self._available

    def availability_reason(self) -> str | None:
        return None if self._available else "Brak silnika OCR (mock)."

    def extract_text(self, image_bytes: bytes, *, mime_type: str = "image/png") -> OCRResult:
        self.calls += 1
        if not self._available:
            return OCRResult(
                text="",
                confidence=0.0,
                engine="unavailable",
                available=False,
                reason=self.availability_reason(),
            )
        return OCRResult(
            text=self._text,
            confidence=self._confidence,
            engine="mock-tesseract",
            available=True,
        )


def _make_mock_ollama(*, reply_map: dict[str, str] | None = None, online: bool = True) -> OllamaProvider:
    installed = [
        {
            "name": "qwen2.5:3b",
            "size": 1_900_000_000,
            "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M", "family": "qwen2"},
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if not online:
            raise httpx.ConnectError("Ollama offline", request=request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": installed})
        if request.url.path == "/api/chat":
            payload = json.loads(request.content.decode("utf-8"))
            msgs = payload.get("messages") or []
            user_text = str(msgs[-1]["content"]) if msgs else ""
            reply = (reply_map or {}).get(
                user_text,
                "Wygląda na brakujący pakiet httpx w aktywnym środowisku Pythona.",
            )
            return httpx.Response(
                200,
                json={
                    "model": payload.get("model", "qwen2.5:3b"),
                    "message": {"role": "assistant", "content": reply},
                    "done": True,
                    "eval_count": 12,
                },
            )
        return httpx.Response(404)

    return OllamaProvider(transport=httpx.MockTransport(handler))


def _wait_for_status(
    client: TestClient, task_id: str, expected: set[str], timeout: float = 6.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        last = resp.json()["task"]
        if last["status"] in expected:
            return last
        time.sleep(0.02)
    raise AssertionError(f"Task {task_id} did not reach {expected}; last={last.get('status')}")


def test_vision_privacy_invariants_mocked_error_detection_and_redaction(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data" / "aether.db")
    store.initialize()
    cap = MockScreenCapture(available=True)
    ocr_sample = (
        "Traceback (most recent call last):\n"
        '  File "app.py", line 14, in <module>\n'
        "ModuleNotFoundError: No module named 'httpx'\n"
        "Authorization: Bearer top_secret_screen_token_9999\n"
        "PowerShell ExecutionPolicy Restricted: running scripts is disabled\n"
    )
    ocr = MockOCREngine(ocr_sample)
    ollama = _make_mock_ollama(online=True)
    secret_store = SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False)
    ai_engine = AIEngine(store, ollama, secret_store=secret_store)
    vision_svc = VisionService(
        store,
        capture_adapter=cap,
        ocr_engine=ocr,
        ai_engine=ai_engine,
        workspace_dir=tmp_path / "workspace",
    )

    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=ollama,
        secret_store=secret_store,
        vision_service=vision_svc,
    )

    with TestClient(app, base_url=BASE_URL) as client:
        # Auth enforced.
        assert client.get("/api/v1/vision/status").status_code == 401
        assert client.post("/api/v1/vision/analyze", json={}).status_code == 401

        # 1. Status and diagnostics never trigger background capture.
        st = client.get("/api/v1/vision/status", headers=AUTH_HEADERS).json()
        assert st["background_recording"] is False
        assert st["cloud_upload_default"] is False
        assert st["capture_available"] is True
        assert st["ocr_available"] is True
        assert cap.capture_calls == 0

        diag = client.get("/api/v1/diagnostics", headers=AUTH_HEADERS).json()
        diag_names = {t["name"] for t in diag["tools"]}
        assert {"vision_capture", "vision_ocr"}.issubset(diag_names)
        assert cap.capture_calls == 0

        # 2. Explicit on-demand analysis detects Python + PowerShell errors, redacts secrets, keeps local-only.
        res = client.post(
            "/api/v1/vision/analyze",
            json={"mode": "explain_error", "prompt": "Wyjaśnij ten błąd"},
            headers=AUTH_HEADERS,
        )
        assert res.status_code == 200
        body = res.json()
        assert cap.capture_calls == 1
        assert ocr.calls == 1
        assert body["source"] == "screen"
        assert body["used_cloud"] is False
        assert body["screenshot_saved"] is False
        assert body["disclaimer"] == OBSERVATION_DISCLAIMER
        assert len(body["detected_errors"]) >= 2
        kinds = {e["kind"] for e in body["detected_errors"]}
        assert "Python Exception / Traceback" in kinds
        assert "Windows / PowerShell Error" in kinds
        assert body["model_used"] == "qwen2.5:3b"
        assert "top_secret_screen_token_9999" not in json.dumps(body)

        # Screenshot was NOT saved to disk and secret NOT written to SQLite!
        assert not (tmp_path / "workspace" / "vision_captures").exists()
        db_bytes = (tmp_path / "data" / "aether.db").read_bytes()
        assert b"top_secret_screen_token_9999" not in db_bytes

        # Audit trail recorded in security_events.
        sec_events = client.get("/api/v1/permissions/events", headers=AUTH_HEADERS).json()["events"]
        assert any(e["tool_name"] == "vision.analyze_screen" and e["decision"] == "allowed_on_demand" for e in sec_events)


def test_vision_uploaded_png_fallback_on_headless_and_cloud_policy_guard(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data" / "aether.db")
    store.initialize()
    cap_headless = MockScreenCapture(available=False)
    ocr = MockOCREngine("HTTP 503 Service Unavailable\nerror TS2304: Cannot find name 'foo'")
    gemini_calls: list[httpx.Request] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        gemini_calls.append(request)
        if request.url.path == "/v1beta/models":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Wyjaśnienie z chmury."}]}}],
            },
        )

    secret_store = SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False)
    gemini = GeminiProvider(
        api_key_provider=lambda: secret_store.get_secret(GEMINI_API_KEY_SECRET),
        transport=httpx.MockTransport(gemini_handler),
    )
    ollama_offline = _make_mock_ollama(online=False)
    ai_engine = AIEngine(store, ollama_offline, cloud_provider=gemini, secret_store=secret_store)
    vision_svc = VisionService(
        store,
        capture_adapter=cap_headless,
        ocr_engine=ocr,
        ai_engine=ai_engine,
        workspace_dir=tmp_path / "workspace",
    )

    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=ollama_offline,
        cloud_provider=gemini,
        secret_store=secret_store,
        vision_service=vision_svc,
    )

    with TestClient(app, base_url=BASE_URL) as client:
        # 1. Headless screen capture fails gracefully with honest warning (no crash).
        headless_res = client.post("/api/v1/vision/analyze", json={"mode": "general"}, headers=AUTH_HEADERS)
        assert headless_res.status_code == 200
        assert headless_res.json()["source"] == "unavailable"
        assert headless_res.json()["warning"] is not None

        # 2. User-uploaded valid PNG works even when OS screen capture is unavailable!
        png_b64 = base64.b64encode(_make_minimal_png(320, 200)).decode("ascii")
        up_res = client.post(
            "/api/v1/vision/analyze",
            json={"mode": "explain_error", "image_base64": f"data:image/png;base64,{png_b64}"},
            headers=AUTH_HEADERS,
        )
        assert up_res.status_code == 200
        up_data = up_res.json()
        assert up_data["source"] == "uploaded_image"
        assert up_data["capture_engine"] == "user_upload"
        assert up_data["used_cloud"] is False
        assert any("320x200" in obs for obs in up_data["observations"])
        kinds = {e["kind"] for e in up_data["detected_errors"]}
        assert "HTTP Error (4xx/5xx)" in kinds
        assert "TypeScript / Build / npm Error" in kinds

        # 3. Invalid image payload (non-PNG/JPEG) rejected with HTTP 422.
        bad_img = base64.b64encode(b"<svg><script>alert(1)</script></svg>").decode("ascii")
        assert (
            client.post(
                "/api/v1/vision/analyze",
                json={"image_base64": bad_img},
                headers=AUTH_HEADERS,
            ).status_code
            == 422
        )

        # 4. allow_cloud=True while cloud is disabled MUST return HTTP 400!
        cloud_denied = client.post(
            "/api/v1/vision/analyze",
            json={"image_base64": png_b64, "allow_cloud": True},
            headers=AUTH_HEADERS,
        )
        assert cloud_denied.status_code == 400
        assert gemini_calls == []

        # 5. Even when Gemini IS enabled & active for chat, default Vision (allow_cloud=False) NEVER uses cloud!
        cfg = client.post(
            "/api/v1/ai/cloud/config",
            json={"enabled": True, "api_key": FAKE_GEMINI_KEY, "active_provider": "gemini"},
            headers=AUTH_HEADERS,
        )
        assert cfg.status_code == 200
        gemini_calls.clear()

        local_default = client.post(
            "/api/v1/vision/analyze",
            json={"image_base64": png_b64, "mode": "general"},
            headers=AUTH_HEADERS,
        )
        assert local_default.status_code == 200
        assert local_default.json()["used_cloud"] is False
        assert gemini_calls == []


def test_vision_tool_registry_catalog_and_permission_manager_block_cloud_exfiltration(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data" / "aether.db")
    store.initialize()
    cap = MockScreenCapture(available=True)
    ocr = MockOCREngine("SyntaxError: invalid syntax in main.py")
    ollama = _make_mock_ollama(
        reply_map={
            "wyjaśnij błąd na ekranie": json.dumps(
                {"intent": "tool", "tool_name": "vision.analyze_screen", "arguments": {"mode": "explain_error"}}
            ),
            "wyślij mój ekran do chmury": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "vision.analyze_screen",
                    "arguments": {"mode": "general", "allow_cloud": True},
                }
            ),
        },
        online=True,
    )
    vision_svc = VisionService(
        store,
        capture_adapter=cap,
        ocr_engine=ocr,
        workspace_dir=tmp_path / "workspace",
    )
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=ollama,
        vision_service=vision_svc,
    )

    with TestClient(app, base_url=BASE_URL) as client:
        # 1. vision.analyze_screen is exported in JSON tool catalog with Polish examples.
        catalog = client.get("/api/v1/tools/catalog", headers=AUTH_HEADERS).json()["catalog"]
        vision_entry = next((item for item in catalog if item["name"] == "vision.analyze_screen"), None)
        assert vision_entry is not None
        assert vision_entry["risk_level"] == "R1"
        assert any("ekran" in ex.lower() for ex in vision_entry["examples"])

        # 2. LLM-first routing executes local R1 vision.analyze_screen cleanly through PermissionManager + Verifier.
        r_ok = client.post(
            "/api/v1/commands/route",
            json={"command": "wyjaśnij błąd na ekranie"},
            headers=AUTH_HEADERS,
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["route"] == "task"
        assert r_ok.json()["source"] == "llm_intent"
        assert r_ok.json()["tool_name"] == "vision.analyze_screen"

        t_ok = client.post("/api/v1/tasks", json={"command": "wyjaśnij błąd na ekranie"}, headers=AUTH_HEADERS)
        assert t_ok.status_code == 201
        done = _wait_for_status(client, t_ok.json()["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed"
        assert done["result"]["used_cloud"] is False
        assert done["result"]["screenshot_saved"] is False
        assert done["result"]["disclaimer"] == OBSERVATION_DISCLAIMER

        # 3. LLM trying to exfiltrate screenshot via allow_cloud=True is REJECTED by scope validator!
        r_bad = client.post(
            "/api/v1/commands/route",
            json={"command": "wyślij mój ekran do chmury"},
            headers=AUTH_HEADERS,
        )
        assert r_bad.status_code == 200
        assert r_bad.json()["route"] == "chat"
        assert r_bad.json()["source"] == "llm_rejected"

        # 4. Direct PermissionManager check blocks allow_cloud=True and save_screenshot=True, and enforces R1 approval when disabled.
        pm: PermissionManager = client.app.state.permission_manager
        ctx = client.app.state.tool_context
        with pytest.raises(ToolScopeViolationError):
            pm.evaluate_and_authorize(
                tool_name="vision.analyze_screen",
                raw_args={"mode": "general", "allow_cloud": True},
                ctx=ctx,
                task_id="t-vis",
                step_id="s-vis-1",
            )
        with pytest.raises(ToolScopeViolationError):
            pm.evaluate_and_authorize(
                tool_name="vision.analyze_screen",
                raw_args={"mode": "general", "save_screenshot": True},
                ctx=ctx,
                task_id="t-vis",
                step_id="s-vis-2",
            )

        pm.set_r1_auto_allow(False)
        client.app.state.store.create_task(
            task_id="t-vis-r1",
            session_id=None,
            command="vision",
            title="Vision R1",
            task_type="test",
            status="running",
        )
        auth = pm.evaluate_and_authorize(
            tool_name="vision.analyze_screen",
            raw_args={"mode": "general"},
            ctx=ctx,
            task_id="t-vis-r1",
            step_id="s-vis-r1",
        )
        assert auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
