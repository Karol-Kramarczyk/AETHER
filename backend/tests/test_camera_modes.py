"""AetherSpace and Hand Steering: one shared camera, clean hand-over, and gesture safety rules."""

from __future__ import annotations

import base64
import threading
import time
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.camera.adapter import CameraFrame, CaptureConfig, Hand
from aether.camera.gestures import HandGestureClassifier, is_fist, is_pointing
from aether.camera.models import CameraDeviceInfo, HandLandmark
from aether.camera.pipeline import CameraPipeline
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.hand_steering.service import HandSteeringService

TOKEN = "aether_camera_test_token_0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SPACE = "/api/v1/aether-space"
STEERING = "/api/v1/hand-steering"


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


def _make_pointing(tip_x: float = 0.5, tip_y: float = 0.3) -> list[HandLandmark]:
    lms = _make_thumb_gesture(up=True)
    lms[6] = HandLandmark(x=0.48, y=0.42)
    lms[7] = HandLandmark(x=0.48, y=0.36)
    lms[8] = HandLandmark(x=tip_x, y=tip_y)
    return lms


class FakeCamera:
    """Behaves like Windows: the device cannot be opened twice, and only its owner may read it."""

    def __init__(self) -> None:
        self.log: list[str] = []
        self.configs: list[CaptureConfig] = []
        self.owner: threading.Thread | None = None
        self.fail: str | None = None
        self.frames = True
        self.hands: list[Hand] = []

    def availability_reason(self) -> str | None:
        return None

    def open_error(self) -> str | None:
        return self.fail

    def list_cameras(self) -> list[CameraDeviceInfo]:
        return [CameraDeviceInfo(index=0, name="Test")]

    def open(self, config: CaptureConfig) -> bool:
        assert self.owner is None, "camera opened while still in use"
        if self.fail:
            return False
        self.owner = threading.current_thread()
        self.configs.append(config)
        self.log.append("open")
        return True

    def read(self) -> CameraFrame | None:
        assert self.owner is threading.current_thread()
        time.sleep(0.005)
        if not self.frames:
            return None
        jpeg = b"jpeg" if self.configs[-1].preview else None
        return CameraFrame(width=960, height=540, hands=self.hands, jpeg=jpeg)

    def close(self) -> None:
        if self.owner is not None:
            self.log.append("release")
        self.owner = None


class FakePointer:
    def __init__(self) -> None:
        self.scrolled: list[int] = []
        self.moves: list[tuple[float, float]] = []
        self.windows: list[tuple[str | None, str | None]] = [("Notatnik", "notepad.exe")]
        self.escape = False

    def scroll(self, amount: int) -> None:
        self.scrolled.append(amount)

    def move_to(self, x: float, y: float) -> None:
        self.moves.append((x, y))

    def target_windows(self) -> list[tuple[str | None, str | None]]:
        return self.windows

    def escape_pressed(self) -> bool:
        return self.escape


class Recorder:
    """Stands in for the task manager, permission manager and voice engine."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str) -> Callable[..., None]:
        return lambda *args, **kwargs: self.calls.append(name)


def _wait(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    limit = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < limit, "timeout"
        time.sleep(0.005)


@pytest.fixture
def camera() -> FakeCamera:
    return FakeCamera()


@pytest.fixture
def client(tmp_path: Path, camera: FakeCamera, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr("aether.config.features.ENABLE_AETHER_SPACE", True)
    monkeypatch.setattr("aether.api.server.ENABLE_AETHER_SPACE", True, raising=False)
    monkeypatch.setattr("aether.api.camera.ENABLE_AETHER_SPACE", True, raising=False)
    monkeypatch.setattr("aether.api.commands.ENABLE_AETHER_SPACE", True, raising=False)
    monkeypatch.setattr(
        "aether.hand_steering.pointer.WindowsPointer.escape_pressed", lambda self: False
    )
    settings = load_settings(
        data_dir=tmp_path / "data", workspace_dir=tmp_path / "workspace", session_token=TOKEN
    )
    app = create_app(settings, task_step_delay_seconds=0.0, camera_adapter=camera)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=AUTH) as test_client:
        yield test_client


def _steering(tmp_path: Path) -> tuple[HandSteeringService, FakePointer, Recorder, SQLiteStore]:
    store = SQLiteStore(tmp_path / "steering.db")
    store.initialize()
    pointer, recorder = FakePointer(), Recorder()
    service = HandSteeringService(
        store,
        CameraPipeline(store, adapter=FakeCamera()),
        task_manager=recorder,
        permission_manager=recorder,
        voice_engine=recorder,
        pointer=pointer,
    )
    return service, pointer, recorder, store


def _hold(service: HandSteeringService, pose: list[HandLandmark], start: float, ms: int = 900) -> float:
    for offset in range(0, ms, 50):
        service.process_hand(pose, start + offset)
    return start + ms


def test_classifier_recognizes_all_core_gestures() -> None:
    clf = HandGestureClassifier(mirror_horizontal=False)
    for pose, gesture in (
        (_make_open_palm(), "open_palm"),
        (_make_pinch(), "pinch"),
        (_make_thumb_gesture(up=True), "thumbs_up"),
        (_make_thumb_gesture(up=False), "thumbs_down"),
        ([], "none"),
    ):
        assert clf.classify(pose).gesture == gesture
    for start, end, gesture in ((0.25, 0.65, "swipe_right"), (0.75, 0.35, "swipe_left")):
        clf.reset()
        clf.classify(_make_open_palm(cx=start), timestamp_ms=100.0)
        assert clf.classify(_make_open_palm(cx=end), timestamp_ms=300.0).gesture == gesture
    assert is_pointing(_make_pointing()) and not is_pointing(_make_open_palm())
    assert is_fist(_make_thumb_gesture(up=True)) and not is_fist(_make_pinch())


def test_camera_is_off_by_default_and_never_remembered_as_on(client: TestClient, camera: FakeCamera) -> None:
    for prefix in (SPACE, STEERING):
        status = client.get(f"{prefix}/status").json()
        assert status["running"] is False and status["active_mode"] is None
    assert client.get(f"{SPACE}/frame").json() == {"running": False, "error": None, "frame": None}
    for prefix, body in ((SPACE, {"mirror": False}), (STEERING, {"sensitivity": 0.8})):
        assert client.post(f"{prefix}/settings", json=body).json()["running"] is False
        assert client.post(f"{prefix}/settings", json={"enabled": True}).status_code == 422
    assert camera.log == [], "settings must never switch the camera on"
    assert client.get("/api/v1/holodesk/status").status_code == 404


def test_preview_delivers_picture_and_hands_from_the_same_frame(
    client: TestClient, camera: FakeCamera
) -> None:
    fist = _make_thumb_gesture(up=True)
    camera.hands = [Hand(_make_pinch(), "Left"), Hand(_make_open_palm(), "Right"), Hand(fist, "Right")]
    started = client.post(f"{SPACE}/start").json()
    assert started["running"] is True and started["notice"] is None
    first = client.get(f"{SPACE}/frame").json()["frame"]
    assert base64.b64decode(first["jpeg"]) == b"jpeg" and first["width"] == 960
    pinch, palm, closed = first["hands"]
    assert pinch["pinch"] < 0.3 and pinch["open_palm"] is False and len(pinch["landmarks"]) == 21
    assert palm["pinch"] > 0.5 and palm["open_palm"] is True
    assert closed["pinch"] is None, "a fist is not a pinch"
    second = client.get(f"{SPACE}/frame", params={"after": first["seq"]}).json()["frame"]
    assert second["seq"] > first["seq"]

    # A new resolution restarts the capture; the picture never outlives the camera.
    assert client.post(f"{SPACE}/settings", json={"preview_size": "640x360"}).json()["running"] is True
    assert camera.configs[-1].width == 640 and camera.log == ["open", "release", "open"]
    assert client.post(f"{SPACE}/stop").json()["running"] is False
    assert camera.owner is None
    assert client.get(f"{SPACE}/frame").json()["frame"] is None


def test_modes_hand_the_camera_over_without_a_busy_error(client: TestClient, camera: FakeCamera) -> None:
    assert client.post(f"{STEERING}/start").json()["running"] is True
    assert camera.configs[-1].preview is False, "steering needs no picture"

    space = client.post(f"{SPACE}/start").json()
    assert space["running"] is True and "Wyłączono Hand Steering" in space["notice"]
    assert client.get(f"{STEERING}/status").json()["running"] is False
    # Stopping the mode that no longer owns the camera must not affect the new owner.
    client.post(f"{STEERING}/stop")
    assert client.get(f"{SPACE}/status").json()["running"] is True

    steering = client.post(f"{STEERING}/start").json()
    assert steering["running"] is True and "Wyłączono AetherSpace" in steering["notice"]
    assert client.get(f"{SPACE}/frame").json()["running"] is False
    assert camera.log == ["open", "release", "open", "release", "open"]


@pytest.mark.parametrize("prefix", [SPACE, STEERING])
def test_kill_switch_releases_the_camera_in_every_mode(
    client: TestClient, camera: FakeCamera, prefix: str
) -> None:
    client.post(f"{prefix}/start")
    started = time.monotonic()
    result = client.post("/api/v1/system/kill-switch").json()
    assert result["camera_stopped"] is True and camera.owner is None
    assert time.monotonic() - started < 1.0
    assert client.get(f"{prefix}/status").json()["running"] is False


def test_busy_or_silent_camera_is_reported_and_released(
    client: TestClient, camera: FakeCamera, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera.fail = "Kamera 0 jest niedostępna lub zajęta przez inny program."
    status = client.post(f"{SPACE}/start").json()
    assert status["running"] is False and status["error"] == camera.fail

    monkeypatch.setattr("aether.camera.pipeline._NO_FRAMES_SECONDS", 0.1)
    camera.fail, camera.frames = None, False
    assert client.post(f"{SPACE}/start").json()["running"] is True
    _wait(lambda: camera.owner is None)
    assert "przestała przesyłać obraz" in client.get(f"{SPACE}/frame").json()["error"]


def test_camera_turns_itself_off_when_nobody_watches_the_preview(
    client: TestClient, camera: FakeCamera, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aether.aether_space.service._ABANDONED_AFTER_SECONDS", 0.2)
    client.post(f"{SPACE}/start")
    seq = 0
    for _ in range(8):
        time.sleep(0.05)
        frame = client.get(f"{SPACE}/frame", params={"after": seq}).json()["frame"]
        seq = frame["seq"]
    _wait(lambda: camera.owner is None)
    assert client.get(f"{SPACE}/status").json()["error"] == (
        "Kamerę wyłączono, bo podgląd nie był wyświetlany."
    )


def test_steering_runs_bound_actions_once_per_held_pose(tmp_path: Path) -> None:
    service, pointer, recorder, _ = _steering(tmp_path)
    now = _hold(service, _make_open_palm(), 1000.0, ms=300)
    assert recorder.calls == [], "a passing hand must not trigger anything"
    now = _hold(service, _make_open_palm(), now, ms=1500)
    _wait(lambda: recorder.calls == ["interrupt", "pause_active_tasks"])

    service.process_hand(_make_open_palm(cx=0.75), now + 1000)
    service.process_hand(_make_open_palm(cx=0.35), now + 1200)
    assert service.get_status()["last_gesture"]["gesture"] == "swipe_right", "directions are the user's"
    assert service.get_status()["orb_requests"] == 1
    _hold(service, _make_open_palm(cx=0.35), now + 1250, ms=800)
    assert len(recorder.calls) == 2, "the palm that ends a swipe is not a command"
    assert pointer.scrolled == [] and pointer.moves == []


def test_steering_scroll_uses_deadzone_and_never_touches_sensitive_windows(tmp_path: Path) -> None:
    service, pointer, _, _ = _steering(tmp_path)

    def pinch_at(dy: float) -> list[HandLandmark]:
        return [HandLandmark(x=p.x, y=p.y + dy) for p in _make_pinch()]

    now = _hold(service, pinch_at(0), 1000.0)
    now = _hold(service, pinch_at(-0.02), now)
    assert pointer.scrolled == [], "movement inside the deadzone is ignored"
    now = _hold(service, pinch_at(-0.2), now)
    assert pointer.scrolled and all(amount > 0 for amount in pointer.scrolled)

    pointer.scrolled.clear()
    pointer.windows = [("Baza haseł", "KeePassXC.exe")]
    service.process_hand(None, now + 1000)
    now = _hold(service, pinch_at(0), now + 1050)
    _hold(service, pinch_at(-0.2), now)
    assert pointer.scrolled == []
    assert "R4" in service.get_status()["last_gesture"]["blocked_reason"]


def test_cursor_follows_the_finger_only_when_enabled(tmp_path: Path) -> None:
    service, pointer, _, _ = _steering(tmp_path)
    _hold(service, _make_pointing(tip_x=0.4), 1000.0)
    assert pointer.moves == []
    service.update_settings({"cursor_enabled": True, "smoothing": 0.0})
    _hold(service, _make_pointing(tip_x=0.4), 3000.0)
    assert len(pointer.moves) == 1 and pointer.moves[0][0] == pytest.approx(2 / 3), "mirrored, no jitter"


def test_gestures_cannot_approve_and_bindings_are_validated(client: TestClient) -> None:
    state = client.app.state  # type: ignore[attr-defined]
    for number, (tool, args, risk) in enumerate(
        (("notes.save", {"filename": "a.txt", "content": "x"}, "R2"), ("notes.delete", {"filename": "a.txt"}, "R3"))
    ):
        state.store.create_task(
            task_id=f"t{number}", session_id=None, command="c", title=risk, task_type="t", status="running"
        )
        request = state.permission_manager.evaluate_and_authorize(
            tool_name=tool, raw_args=args, ctx=state.tool_context, task_id=f"t{number}", step_id=f"s{number}"
        ).approval_request
        assert request["risk_level"] == risk
        service: HandSteeringService = state.hand_steering_service
        for action in ("none", "show_orb", "pause_listening", "interrupt_speech"):
            service.update_settings({"bindings": {"thumbs_up": action}})
            _hold(service, _make_thumb_gesture(up=True), 100_000.0 * (number + 1))
            service.process_hand(None, 100_000.0 * (number + 1) + 50_000)
        assert state.store.get_approval_request(request["id"])["status"] == "pending"
        _hold(service, _make_thumb_gesture(up=False), 100_000.0 * (number + 1) + 60_000)
        _wait(lambda: state.store.get_approval_request(request["id"])["status"] == "denied")

    for bindings in ({"thumbs_up": "approve"}, {"thumbs_up": "click"}, {"swipe_left": "scroll"}, {"x": "none"}):
        response = client.post(f"{STEERING}/settings", json={"bindings": bindings})
        assert response.status_code == 422, bindings
    saved = client.post(f"{STEERING}/settings", json={"bindings": {"thumbs_up": "show_orb"}}).json()
    assert saved["settings"]["bindings"]["thumbs_up"] == "show_orb"
    assert saved["settings"]["bindings"]["pinch"] == "scroll", "other gestures keep their actions"


def test_escape_pressed_in_any_application_stops_steering(tmp_path: Path) -> None:
    service, pointer, _, _ = _steering(tmp_path)
    assert service.start()["running"] is True
    pointer.escape = True
    _wait(lambda: service.get_status()["active_mode"] is None)
    assert service.get_status()["error"] is None


def test_spoken_command_opens_the_view_but_not_the_camera(client: TestClient, camera: FakeCamera) -> None:
    for command in ("Otwórz AetherSpace", "otwórz eter spejs.", "Pokaż przestrzeń AR"):
        route = client.post("/api/v1/commands/route", json={"command": command}).json()
        assert (route["route"], route["view"]) == ("navigate", "aetherspace"), command
    other = client.post("/api/v1/commands/route", json={"command": "Otwórz AetherSpace i usuń notatki"})
    assert other.json()["route"] != "navigate"
    assert camera.log == []
    assert client.get("/api/v1/system/metrics").json().keys() >= {"cpu_percent", "ram_percent"}
