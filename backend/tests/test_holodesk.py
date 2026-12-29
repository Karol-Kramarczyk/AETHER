"""Tests for Module 4A: HoloDesk CPU hand-gesture classifier and R2-only approval security."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.permissions.manager import PermissionDecisionKind
from aether.holodesk.classifier import HoloDeskGestureClassifier
from aether.holodesk.models import HandLandmark

TEST_TOKEN = "aether_holodesk_test_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_open_palm(cx: float = 0.5, cy: float = 0.6) -> list[HandLandmark]:
    """21 synthetic landmarks representing an open hand facing the camera."""
    pts = [
        (cx, cy + 0.20),          # 0 WRIST
        (cx - 0.08, cy + 0.14),   # 1 THUMB_CMC
        (cx - 0.13, cy + 0.08),   # 2 THUMB_MCP
        (cx - 0.18, cy + 0.02),   # 3 THUMB_IP
        (cx - 0.23, cy - 0.03),   # 4 THUMB_TIP (abducted)
        (cx - 0.07, cy),          # 5 INDEX_MCP
        (cx - 0.08, cy - 0.09),   # 6 INDEX_PIP
        (cx - 0.09, cy - 0.16),   # 7 INDEX_DIP
        (cx - 0.10, cy - 0.23),   # 8 INDEX_TIP
        (cx, cy - 0.02),          # 9 MIDDLE_MCP
        (cx, cy - 0.12),          # 10 MIDDLE_PIP
        (cx, cy - 0.19),          # 11 MIDDLE_DIP
        (cx, cy - 0.27),          # 12 MIDDLE_TIP
        (cx + 0.07, cy),          # 13 RING_MCP
        (cx + 0.08, cy - 0.09),   # 14 RING_PIP
        (cx + 0.09, cy - 0.16),   # 15 RING_DIP
        (cx + 0.10, cy - 0.23),   # 16 RING_TIP
        (cx + 0.13, cy + 0.03),   # 17 PINKY_MCP
        (cx + 0.15, cy - 0.05),   # 18 PINKY_PIP
        (cx + 0.16, cy - 0.11),   # 19 PINKY_DIP
        (cx + 0.18, cy - 0.17),   # 20 PINKY_TIP
    ]
    return [HandLandmark(x=x, y=y, z=0.0) for x, y in pts]


def _make_pinch() -> list[HandLandmark]:
    lms = _make_open_palm()
    # Bring THUMB_TIP (4) and INDEX_TIP (8) together while middle/ring/pinky stay extended.
    lms[4] = HandLandmark(x=0.41, y=0.44)
    lms[8] = HandLandmark(x=0.42, y=0.44)
    return lms


def _make_thumb_gesture(*, up: bool) -> list[HandLandmark]:
    cx, cy = 0.5, 0.55
    sign = -1.0 if up else 1.0
    pts = [
        (cx, cy + 0.16),          # 0 WRIST
        (cx - 0.05, cy + 0.10),   # 1 THUMB_CMC
        (cx - 0.06, cy + 0.04),   # 2 THUMB_MCP
        (cx - 0.06, cy + 0.04 + sign * 0.08),  # 3 THUMB_IP
        (cx - 0.06, cy + 0.04 + sign * 0.18),  # 4 THUMB_TIP
        # 4 curled fingers (tip closer to wrist than pip)
        (cx - 0.03, cy), (cx - 0.03, cy - 0.06), (cx - 0.03, cy - 0.02), (cx - 0.03, cy + 0.05),
        (cx + 0.01, cy), (cx + 0.01, cy - 0.06), (cx + 0.01, cy - 0.02), (cx + 0.01, cy + 0.05),
        (cx + 0.05, cy), (cx + 0.05, cy - 0.06), (cx + 0.05, cy - 0.02), (cx + 0.05, cy + 0.05),
        (cx + 0.09, cy + 0.02), (cx + 0.09, cy - 0.03), (cx + 0.09, cy + 0.01), (cx + 0.09, cy + 0.06),
    ]
    return [HandLandmark(x=x, y=y, z=0.0) for x, y in pts]


def test_holodesk_classifier_recognizes_all_core_gestures_on_synthetic_landmarks() -> None:
    clf = HoloDeskGestureClassifier(sensitivity=0.65, mirror_horizontal=False)

    assert clf.classify(_make_open_palm(), enforce_cooldown=False).gesture == "open_palm"
    assert clf.classify(_make_open_palm(), enforce_cooldown=False).action == "safe_stop"

    pinch_out = clf.classify(_make_pinch(), enforce_cooldown=False)
    assert pinch_out.gesture == "pinch"
    assert pinch_out.action == "activate_orb"

    up_out = clf.classify(_make_thumb_gesture(up=True), enforce_cooldown=False)
    assert up_out.gesture == "thumbs_up"
    assert up_out.action == "approve_r2"

    down_out = clf.classify(_make_thumb_gesture(up=False), enforce_cooldown=False)
    assert down_out.gesture == "thumbs_down"
    assert down_out.action == "deny_approval"

    # Temporal swipe_right and swipe_left
    clf.reset()
    clf.classify(_make_open_palm(cx=0.25), timestamp_ms=100.0, enforce_cooldown=False)
    swipe_r = clf.classify(_make_open_palm(cx=0.65), timestamp_ms=300.0, enforce_cooldown=False)
    assert swipe_r.gesture == "swipe_right"
    assert swipe_r.action == "show_hud"

    clf.reset()
    clf.classify(_make_open_palm(cx=0.75), timestamp_ms=100.0, enforce_cooldown=False)
    swipe_l = clf.classify(_make_open_palm(cx=0.35), timestamp_ms=300.0, enforce_cooldown=False)
    assert swipe_l.gesture == "swipe_left"
    assert swipe_l.action == "hide_hud"

    # Wrong landmark count -> none
    assert clf.classify([], enforce_cooldown=False).gesture == "none"


def test_holodesk_thumbs_up_approves_r2_but_strictly_blocks_r3_and_thumbs_down_denies(
    tmp_path: Path,
) -> None:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        session_token=TEST_TOKEN,
    )
    app = create_app(settings, task_step_delay_seconds=0.0)

    with TestClient(app, base_url=BASE_URL) as client:
        # HoloDesk is OFF by default.
        st0 = client.get("/api/v1/holodesk/status", headers=AUTH_HEADERS).json()
        assert st0["enabled"] is False
        assert st0["running"] is False

        pm = client.app.state.permission_manager
        ctx = client.app.state.tool_context
        store = client.app.state.store
        store.create_task(
            task_id="t-hd-r2", session_id=None, command="save", title="R2", task_type="t", status="running"
        )

        # 1. Pending R2 approval -> thumbs_up APPROVES it!
        r2_auth = pm.evaluate_and_authorize(
            tool_name="notes.save",
            raw_args={"filename": "ok.txt", "content": "hi"},
            ctx=ctx,
            task_id="t-hd-r2",
            step_id="s-r2",
        )
        assert r2_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
        r2_id = r2_auth.approval_request["id"]

        res_r2 = client.post(
            "/api/v1/holodesk/evaluate-landmarks",
            json={"landmarks": [lm.model_dump() for lm in _make_thumb_gesture(up=True)]},
            headers=AUTH_HEADERS,
        ).json()
        assert res_r2["gesture"] == "thumbs_up"
        assert res_r2["blocked_reason"] is None
        assert store.get_approval_request(r2_id)["status"] == "approved"

        # 2. Pending R3 approval -> thumbs_up MUST BE STRICTLY BLOCKED (stays pending + security event)!
        store.create_task(
            task_id="t-hd-r3", session_id=None, command="del", title="R3", task_type="t", status="running"
        )
        r3_auth = pm.evaluate_and_authorize(
            tool_name="notes.delete",
            raw_args={"filename": "ok.txt"},
            ctx=ctx,
            task_id="t-hd-r3",
            step_id="s-r3",
        )
        assert r3_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
        r3_id = r3_auth.approval_request["id"]

        res_r3 = client.post(
            "/api/v1/holodesk/evaluate-landmarks",
            json={"landmarks": [lm.model_dump() for lm in _make_thumb_gesture(up=True)]},
            headers=AUTH_HEADERS,
        ).json()
        assert res_r3["gesture"] == "thumbs_up"
        assert res_r3["blocked_reason"] is not None
        assert "R3" in res_r3["blocked_reason"]
        assert store.get_approval_request(r3_id)["status"] == "pending"

        events = client.get("/api/v1/permissions/events", headers=AUTH_HEADERS).json()["events"]
        assert any(ev["decision"] == "holodesk_r3_gesture_blocked" for ev in events)

        # 3. thumbs_down safely denies even a pending R3 approval!
        res_deny = client.post(
            "/api/v1/holodesk/evaluate-landmarks",
            json={"landmarks": [lm.model_dump() for lm in _make_thumb_gesture(up=False)]},
            headers=AUTH_HEADERS,
        ).json()
        assert res_deny["gesture"] == "thumbs_down"
        assert store.get_approval_request(r3_id)["status"] == "denied"
