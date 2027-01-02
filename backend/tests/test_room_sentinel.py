"""Room Sentinel extension: only LAN cameras, only people, no repeated alerts, and nothing left after the Kill-Switch."""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.extensions import room_sentinel
from aether.extensions.room_sentinel import (
    AlertGate,
    LanAddress,
    MjpegCamera,
    Person,
    PersonDetector,
    RoomSentinel,
    SentinelArgs,
    SentinelConfig,
    SentinelError,
    parse_lan_url,
    resolve_lan,
    split_mjpeg,
)

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

REPO = Path(__file__).resolve().parents[2]
MODEL = REPO / "scripts" / "extension_sources" / "room-sentinel" / "model" / "person.onnx"
TOKEN = "aether_sentinel_test_token_0123456789"
EXT = "room-sentinel"
CAMERA = "http://192.168.1.50:8080/video"
HOST = "192.168.1.50:8080"
SOMEBODY = [Person(0.8, (0.2, 0.1, 0.5, 0.9))]


# --- addresses -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        CAMERA, "http://192.168.1.50", "rtsp://user:pass@10.0.0.7:8554/live?x=1", "http://172.16.0.1/video",
        "http://172.31.255.255/video", "http://127.0.0.1:8080/video", "http://phone.local:8080/video", "http://My-Phone.LOCAL/video",
    ],
)  # fmt: skip
def test_home_network_addresses_are_accepted(url: str) -> None:
    assert parse_lan_url(url, ("http", "rtsp")).host in url.lower()


@pytest.mark.parametrize(
    "url",
    [
        "http://8.8.8.8/video", "rtsp://1.1.1.1/live", "http://example.com/video", "http://192.168.1.50.example.com/",
        "http://172.15.0.1/", "http://172.32.0.1/", "http://192.169.0.1/", "http://11.0.0.1/", "http://169.254.1.1/",
        "http://127.0.0.2/", "http://0.0.0.0/", "http://localhost/", "http://phone.local.example.com/", "http://local/",
        "http://.local/", "http://192.168.1.50@8.8.8.8/", "http://8.8.8.8#@192.168.1.50/", "http://8.8.8.8\\@192.168.1.50/",
        "http://3232235826/", "http://0300.0250.1.50/", "http://0xc0.0xa8.1.50/", "http://192.168.306/", "http://192.168.1.050/",
        "http://[::1]/", "http://[::ffff:192.168.1.50]/", "http://192.168.1.50:0/", "http://192.168.1.50:99999/",
        "http://192.168.1.50/a b", "http://192.168.1.50/\r\nX: 1", "ftp://192.168.1.50/", "file:///c:/video", "192.168.1.50:8080", "",
    ],
)  # fmt: skip
def test_every_other_address_is_refused(url: str) -> None:
    with pytest.raises(SentinelError):
        parse_lan_url(url, ("http", "rtsp"))


def _names(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    found = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 0)) for address in addresses]
    monkeypatch.setattr(room_sentinel.socket, "getaddrinfo", lambda *args, **kwargs: found)


def test_a_local_name_must_point_to_the_home_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _names(monkeypatch, "192.168.1.50")
    assert resolve_lan("phone.local") == "192.168.1.50"
    for addresses in (["8.8.8.8"], ["192.168.1.50", "8.8.8.8"], []):
        _names(monkeypatch, *addresses)
        with pytest.raises(SentinelError):
            resolve_lan("phone.local")


# --- alerts --------------------------------------------------------------------------------------


def test_one_frame_is_not_enough() -> None:
    gate = AlertGate()
    seen = [True, False, True, False, False, True, True]
    assert [gate.update(person, now, 20) for now, person in enumerate(seen)] == [False] * 6 + [True]


def test_a_reconnect_does_not_join_two_single_frames() -> None:
    gate = AlertGate()
    assert not gate.update(True, 0, 20)
    gate.forget_pictures()
    assert not gate.update(True, 1, 20)


def test_cooldown_keeps_alerts_apart() -> None:
    gate = AlertGate()
    alerts = [now for now in range(100) if gate.update(True, now, 20)]
    assert alerts == [1, 21, 41, 61, 81]
    # Leaving and coming back does not shorten it either.
    gate = AlertGate()
    alerts = [now for now in range(60) if gate.update(now % 5 != 0, now, 20)]
    assert alerts == [2, 22, 42]


# --- the real detector ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def detector() -> PersonDetector:
    pytest.importorskip("onnxruntime")
    return PersonDetector(MODEL)


def test_light_and_shadow_are_not_people(detector: PersonDetector) -> None:
    height, width = 360, 640
    slope = np.linspace(0, 255, width, dtype=np.uint8)
    pictures = [np.full((height, width, 3), level, np.uint8) for level in (0, 40, 128, 255)]
    pictures.append(np.repeat(np.tile(slope, (height, 1))[..., None], 3, axis=2))
    shadow = np.full((height, width, 3), 200, np.uint8)
    shadow[:, 250:330] = 70  # a dark upright shape
    pictures += [shadow, np.random.default_rng(1).integers(0, 255, (height, width, 3), np.uint8)]
    assert [detector.find(picture, 0.55) for picture in pictures] == [[]] * len(pictures)


class FakeSession:
    """Gives the outputs of the model with one certain object of the wanted class in the middle cell."""

    def __init__(self, kind: int) -> None:
        self.kind = kind

    def get_inputs(self) -> list[Any]:
        return [type("Input", (), {"name": "input.1"})]

    def run(self, _names: Any, feed: dict[str, Any]) -> list[Any]:
        assert feed["input.1"].shape == (1, 3, 416, 416) and feed["input.1"].dtype == np.float32
        outputs = []
        for cells in (52, 26, 13):
            scores = np.zeros((1, cells * cells, 80), np.float32)
            sides = np.full((1, cells * cells, 32), -50, np.float32)
            sides[..., [2, 10, 18, 26]] = 50  # every side two strides away
            if cells == 13:
                scores[0, 3 * 13 + 6, self.kind] = 0.9
            outputs += [scores, sides]
        return outputs


def test_only_the_person_class_counts() -> None:
    picture = np.zeros((208, 416, 3), np.uint8)
    (person,) = PersonDetector(session=FakeSession(0)).find(picture, 0.55)
    # Cell (6, 3) of 32 px: the middle is (207.5, 111.5) and the box reaches 64 px each way, in a 416x208 picture.
    assert person.confidence == 0.9
    assert person.box == pytest.approx((143.5 / 416, 47.5 / 208, 271.5 / 416, 175.5 / 208), abs=0.001)
    for other in (1, 2, 15, 16, 56, 79):  # a bicycle, a car, a cat, a dog, a chair…
        assert PersonDetector(session=FakeSession(other)).find(picture, 0.55) == []


@pytest.mark.parametrize("box", [(0.48, 0.45, 0.52, 0.55), (0.0, 0.0, 0.3, 1.0), (0.9, 0.8, 1.0, 1.0), (0.0, 0.0, 1.0, 1.0)])
def test_the_picture_shows_the_person_close(box: tuple[float, float, float, float]) -> None:
    room = np.zeros((720, 1280, 3), np.uint8)
    left, top, right, bottom = (round(part * size) for part, size in zip(box, (1280, 720, 1280, 720), strict=True))
    room[top:bottom, left:right] = 255
    picture = cv2.imdecode(np.frombuffer(room_sentinel._snapshot(room, Person(0.9, box)), np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[1] <= 480
    assert (picture.min(axis=2) > 200).mean() > 0.03  # even a person of 0.4% of the room
    assert room[top:bottom, left:right].min() == 255  # the frame is drawn on a copy


# --- cameras -------------------------------------------------------------------------------------


def _jpeg(level: int = 90) -> bytes:
    return cv2.imencode(".jpg", np.full((90, 160, 3), level, np.uint8))[1].tobytes()


def _multipart(*pictures: bytes, length: bool = True) -> bytes:
    return b"".join(
        b"--frame\r\nContent-Type: image/jpeg\r\n"
        + (b"Content-Length: %d\r\n" % len(picture) if length else b"")
        + b"\r\n" + picture + b"\r\n"
        for picture in pictures
    )  # fmt: skip


@pytest.mark.parametrize("length", [True, False])
@pytest.mark.parametrize("size", [1, 7, 100_000])
def test_mjpeg_is_split_whatever_the_chunks(length: bool, size: int) -> None:
    pictures = [_jpeg(10), _jpeg(120), _jpeg(240)]
    data = _multipart(*pictures, length=length)
    assert list(split_mjpeg(data[i : i + size] for i in range(0, len(data), size))) == pictures


def test_an_endless_picture_is_refused() -> None:
    with pytest.raises(SentinelError):
        list(split_mjpeg(b"\xff\xd8" + b"a" * 1_000_000 if i == 0 else b"a" * 1_000_000 for i in range(20)))
    with pytest.raises(SentinelError):
        list(split_mjpeg(iter([b"Content-Length: 999999999\r\n\r\n\xff\xd8"])))


def test_mjpeg_goes_to_the_checked_address(monkeypatch: pytest.MonkeyPatch) -> None:
    _names(monkeypatch, "192.168.1.50")
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame"}, content=_multipart(_jpeg()))

    camera = MjpegCamera(parse_lan_url("http://me:p%40ss@phone.local:8080/video", ("http",)), transport=httpx.MockTransport(answer))
    (decode,) = camera.frames()
    assert decode().shape == (90, 160, 3)
    assert str(requests[0].url) == CAMERA  # the resolved address, without the login
    assert requests[0].headers["Host"] == "phone.local:8080"
    assert requests[0].headers["Authorization"] == httpx.BasicAuth("me", "p@ss")._auth_header


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(302, headers={"Location": "http://8.8.8.8/video"}),
        httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<html>"),
        httpx.Response(401), httpx.Response(404),
    ],
)  # fmt: skip
def test_mjpeg_refuses_redirects_and_other_pages(answer: httpx.Response) -> None:
    seen: list[str] = []
    transport = httpx.MockTransport(lambda request: (seen.append(request.url.host), answer)[1])
    with pytest.raises(SentinelError):
        list(MjpegCamera(parse_lan_url(CAMERA, ("http",)), transport=transport).frames())
    assert seen == ["192.168.1.50"]


# --- the watch -----------------------------------------------------------------------------------


class FakeCamera:
    """Frames given by the test; ``interrupt`` ends the stream like a closed socket."""

    def __init__(self) -> None:
        self.interrupted = threading.Event()
        self.failure: Exception | None = None

    def frames(self) -> Iterator[Callable[[], Any]]:
        while not self.interrupted.wait(0.002):
            if self.failure:
                raise self.failure
            yield lambda: np.full((90, 160, 3), 90, np.uint8)

    def interrupt(self) -> None:
        self.interrupted.set()


class FakeDetector:
    def __init__(self) -> None:
        self.people: list[Person] = []

    def find(self, _image: Any, threshold: float) -> list[Person]:
        return [person for person in self.people if person.confidence >= threshold]


class Watch:
    """A sentinel with a fake camera, detector and voice, whose clock runs 100 times faster."""

    def __init__(self, tmp_path: Path) -> None:
        self.store = SQLiteStore(tmp_path / "sentinel.db")
        self.store.initialize()
        self.secrets = SecretStore(tmp_path / "secrets")
        self.cameras: list[FakeCamera] = []
        self.detector = FakeDetector()
        self.said: list[tuple[str, str]] = []
        self.dnd = False
        self.lang = "pl"
        self.posts: list[httpx.Request] = []
        model = tmp_path / "person.onnx"
        model.write_bytes(b"model")
        self.sentinel = RoomSentinel(
            self.store, self.secrets, model_path=lambda: model,
            speak=lambda text, language: self.said.append((text, language)), quiet=lambda: self.dnd, language=lambda: self.lang,
            camera=self._open, detector=lambda path: self.detector,
            webhook_transport=httpx.MockTransport(lambda request: (self.posts.append(request), httpx.Response(200))[1]),
            clock=lambda: time.monotonic() * 100,
        )  # fmt: skip

    def _open(self, address: LanAddress) -> FakeCamera:
        self.cameras.append(FakeCamera())
        return self.cameras[-1]

    def ask(self, op: str, **request: Any) -> dict[str, Any]:
        return self.sentinel.handle(SentinelArgs(request={"op": op, **request}))  # type: ignore[arg-type]

    def start(self, **config: Any) -> None:
        self.ask("config", config={"camera_url": CAMERA, "cooldown": 120} | config)
        self.ask("start", camera=HOST)

    def alert(self) -> dict[str, Any]:
        alert = self.sentinel.wait_for_alert(0, timeout=3)["alert"]
        assert alert is not None
        return alert


@pytest.fixture
def watch(tmp_path: Path) -> Iterator[Watch]:
    watch = Watch(tmp_path)
    yield watch
    watch.sentinel.stop(clear=True, wait=2)


def _wait(condition: Callable[[], Any], seconds: float = 3.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.005)


def test_a_person_gives_one_alert_with_a_picture(watch: Watch) -> None:
    watch.start()
    _wait(lambda: watch.ask("status")["state"] == "watching")
    assert watch.sentinel.wait_for_alert(0, timeout=0.1) == {"watching": True, "alert": None}
    watch.detector.people = SOMEBODY
    alert = watch.alert()
    assert alert["confidence"] == 0.8 and alert["jpeg"].startswith("/9j/")
    _wait(lambda: watch.said)
    assert watch.said == [("Ktoś idzie.", "pl")]
    time.sleep(0.3)  # 30 s of the faster clock, inside the cooldown
    assert len(watch.ask("status")["history"]) == 1 and len(watch.said) == 1


def test_an_uncertain_shape_is_ignored(watch: Watch) -> None:
    watch.detector.people = [Person(0.5, (0, 0, 1, 1))]
    watch.start()
    assert watch.sentinel.wait_for_alert(0, timeout=0.2)["alert"] is None
    watch.ask("config", config={"camera_url": CAMERA, "confidence": 0.45})  # applies without a new start
    assert watch.alert()["confidence"] == 0.5


def test_kill_switch_stops_at_once_and_forgets_the_picture(watch: Watch) -> None:
    watch.detector.people = SOMEBODY
    watch.start(clear_snapshot=False)
    watch.alert()
    watch.ask("frame", after=0)
    thread = watch.sentinel._run.thread  # type: ignore[union-attr]
    watch.sentinel.stop(clear=True)
    status = watch.ask("status")
    assert (status["state"], status["history"], status["marks"]) == ("off", [], [])
    assert watch.sentinel.wait_for_alert(0) == {"watching": False, "alert": None}
    assert watch.ask("frame", after=0)["frame"] is None
    assert watch.cameras[-1].interrupted.is_set()
    thread.join(1)
    assert not thread.is_alive() and len(watch.cameras) == 1
    assert watch.ask("status")["history"] == [], "a late frame came back"


def test_kill_switch_wins_over_a_frame_being_checked(watch: Watch) -> None:
    checking, go_on = threading.Event(), threading.Event()

    def find(_image: Any, _threshold: float) -> list[Person]:
        checking.set()
        go_on.wait(3)
        return SOMEBODY

    watch.detector.find = find  # type: ignore[method-assign]
    watch.start()
    assert checking.wait(3)
    thread = watch.sentinel._run.thread  # type: ignore[union-attr]
    watch.sentinel.stop(clear=True)
    go_on.set()
    thread.join(2)
    assert not thread.is_alive()
    assert watch.ask("status")["history"] == [] and watch.said == []


def test_closing_the_alert_clears_its_picture(watch: Watch) -> None:
    watch.detector.people = SOMEBODY
    watch.start()
    alert = watch.alert()
    assert watch.ask("status")["history"][0]["jpeg"]
    watch.sentinel.close_alert(alert["id"] + 1)  # another one: nothing happens
    assert watch.alert()["id"] == alert["id"]
    marks = watch.ask("status")["marks"]
    watch.sentinel.close_alert(alert["id"])
    status = watch.ask("status")
    assert [(item["id"], item["jpeg"]) for item in status["history"]] == [(alert["id"], None)]
    assert status["marks"] != marks  # so the page removes its copy too


def test_the_picture_can_stay_until_cleared(watch: Watch) -> None:
    watch.detector.people = SOMEBODY
    watch.start(clear_snapshot=False)
    watch.sentinel.close_alert(watch.alert()["id"])
    assert watch.ask("stop")["history"][0]["jpeg"]
    assert watch.ask("clear")["history"] == []


def test_history_keeps_ten(watch: Watch) -> None:
    watch.detector.people = SOMEBODY
    watch.start(cooldown=5, fps=5)
    _wait(lambda: watch.sentinel._next_id >= 12, 10)
    history = watch.ask("stop")["history"]
    assert len(history) == 10 and history[0]["id"] == history[-1]["id"] + 9
    assert sum(item["jpeg"] is not None for item in history) == 1  # only the alert that is still open


def test_dnd_silent_mode_and_own_words(watch: Watch) -> None:
    watch.detector.people = SOMEBODY
    watch.dnd = True
    watch.start()
    watch.alert()  # the card is always shown
    watch.ask("stop")
    assert watch.said == []
    watch.ask("clear")
    watch.start(speak_in_dnd=True, silent=True)
    watch.alert()
    watch.ask("stop")
    assert watch.said == []
    watch.ask("clear")
    watch.lang = "en"
    watch.start(speak_in_dnd=True)
    _wait(lambda: watch.said)
    watch.start(speak_in_dnd=True, phrase="  Mama\n idzie ")
    _wait(lambda: len(watch.said) > 1)
    assert watch.said == [("Someone is coming.", "en"), ("Mama idzie", "en")]


def test_reconnects_and_says_why(watch: Watch, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    pauses: list[float] = []
    real_wait = threading.Event.wait
    monkeypatch.setattr(room_sentinel, "MAX_BACKOFF_SECONDS", 4.0)

    class QuickEvent(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            pauses.append(timeout or 0)
            return real_wait(self, 0.005)

    working = watch._open

    def refusing(address: LanAddress) -> FakeCamera:
        camera = working(address)
        camera.failure = {1: RuntimeError("http://me:secret@192.168.1.50"), 5: None}.get(len(watch.cameras), httpx.ConnectError("no"))
        return camera

    monkeypatch.setattr(watch.sentinel, "_open", refusing)
    new_run = room_sentinel._Run
    monkeypatch.setattr(room_sentinel, "_Run", lambda address, detector: new_run(address, detector, stop=QuickEvent()))
    with caplog.at_level(logging.DEBUG):
        watch.start()
        _wait(lambda: watch.ask("status")["state"] == "watching")
    assert pauses[:4] == [1.0, 2.0, 4.0, 4.0]
    assert "secret" not in caplog.text
    watch.cameras[-1].failure = SentinelError("Kamera odpowiedziała błędem 404. Sprawdź adres.")
    _wait(lambda: watch.ask("status")["error"] == "Kamera odpowiedziała błędem 404. Sprawdź adres.")


def test_another_camera_needs_a_new_start(watch: Watch) -> None:
    watch.start()
    with pytest.raises(SentinelError):
        watch.ask("start", camera="192.168.1.99:8080")
    watch.ask("config", config={"camera_url": CAMERA, "fps": 5})
    assert watch.ask("status")["state"] != "off"
    watch.ask("config", config={"camera_url": "http://192.168.1.51:8080/video"})
    assert watch.ask("status")["state"] == "off" and watch.cameras[0].interrupted.is_set()


def test_two_starts_leave_one_watch(watch: Watch) -> None:
    watch.start()
    first = watch.sentinel._run
    watch.ask("start", camera=HOST)
    first.thread.join(2)  # type: ignore[union-attr]
    assert not first.thread.is_alive() and watch.sentinel._run is not first  # type: ignore[union-attr]


def test_passwords_stay_out_of_the_database_and_the_page(watch: Watch) -> None:
    url = "http://me:p@ss:w0rd@192.168.1.50:8080/video"
    status = watch.ask("config", config={"camera_url": url})
    assert status["config"]["camera_url"] == "http://me:•••@192.168.1.50:8080/video"
    assert "w0rd" not in str(status) and "192.168" not in (watch.store.get_setting(room_sentinel.SETTING_CONFIG) or "")
    watch.ask("config", config=status["config"] | {"fps": 3})  # the page sends the marker back
    assert watch.sentinel.config().camera_url == url and watch.sentinel.config().fps == 3
    with pytest.raises(SentinelError):  # the old password must not go to another device
        watch.ask("config", config={"camera_url": "http://me:•••@192.168.1.66:8080/video"})
    watch.sentinel.delete_data()
    assert watch.sentinel.config() == SentinelConfig()
    assert watch.secrets.get_secret("room_sentinel_camera_url") is None


def test_webhook_is_local_and_sends_only_words(watch: Watch) -> None:
    for url in ("https://ntfy.sh/topic", "http://8.8.8.8/topic", "rtsp://192.168.1.2/topic"):
        with pytest.raises(SentinelError):
            watch.ask("config", config={"camera_url": CAMERA, "webhook_url": url})
    watch.detector.people = SOMEBODY
    watch.start(webhook_url="http://192.168.1.2:8090/hallway")
    _wait(lambda: watch.posts)
    request = watch.posts[0]
    assert str(request.url) == "http://192.168.1.2:8090/hallway" and request.headers["Priority"] == "low"
    assert request.content.decode().startswith("Ktoś idzie. (") and len(request.content) < 40


def test_a_real_stream_is_cut_by_stop(tmp_path: Path) -> None:
    """A real socket on this computer: the camera sends one picture and then goes silent."""
    server = socket.create_server(("127.0.0.1", 0))
    closed = threading.Event()

    def serve() -> None:
        connection, _ = server.accept()
        connection.recv(4096)
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n" + _multipart(_jpeg()))
        try:
            connection.recv(1)  # returns when AETHER hangs up
        except OSError:
            pass
        closed.set()

    threading.Thread(target=serve, daemon=True).start()
    watch = Watch(tmp_path)
    watch.sentinel._open = room_sentinel.open_camera
    port = server.getsockname()[1]
    watch.ask("config", config={"camera_url": f"http://127.0.0.1:{port}/video"})
    watch.ask("start", camera=f"127.0.0.1:{port}")
    _wait(lambda: watch.ask("status")["state"] == "watching")
    thread = watch.sentinel._run.thread  # type: ignore[union-attr]
    before = time.monotonic()
    watch.sentinel.stop(clear=True, wait=3)
    assert not thread.is_alive() and closed.wait(1) and time.monotonic() - before < 1
    server.close()


# --- the installed extension ---------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = load_settings(data_dir=tmp_path / "data", session_token=TOKEN, project_root=tmp_path)
    app = create_app(settings=settings, extensions_root=tmp_path / "extensions", catalog_dir=REPO / "catalog")
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        yield client


def _action(client: TestClient, consent: str | None = None, preview: bool = False, **request: Any) -> httpx.Response:
    body = {"action": "room_sentinel", "args": {"request": request}, "preview": preview, "confirmed_risk": consent}
    return client.post(f"/api/extensions/{EXT}/host-action", json=body)


def _install(client: TestClient) -> None:
    assert client.post("/api/extensions/install", json={"extension_id": EXT, "action": "confirm", "consent_level": "R2"}).status_code == 403
    done = client.post("/api/extensions/install", json={"extension_id": EXT, "action": "confirm", "consent_level": "R3"})
    assert done.status_code == 200, done.text


def test_consents_and_kill_switch_through_the_api(client: TestClient) -> None:
    preview = client.post("/api/extensions/install", json={"extension_id": EXT, "action": "preview"}).json()["preview"]
    assert preview["required_consent"] == "R3"
    assert _action(client, op="status").status_code == 404
    _install(client)

    sentinel: RoomSentinel = client.app.state.room_sentinel  # type: ignore[attr-defined]
    cameras: list[FakeCamera] = []
    sentinel._open = lambda address: (cameras.append(FakeCamera()), cameras[-1])[1]  # type: ignore[assignment]
    fake = FakeDetector()
    fake.people = SOMEBODY
    models: list[Path] = []
    sentinel._new_detector = lambda path: (models.append(path), fake)[1]

    assert _action(client, op="start", camera=HOST).status_code == 403  # no address yet
    refused = _action(client, op="config", config={"camera_url": "http://8.8.8.8/video"})
    assert refused.status_code == 403 and "sieci domowej" in refused.json()["detail"]
    assert _action(client, op="config", config={"camera_url": CAMERA}).status_code == 200
    question = _action(client, preview=True, op="start", camera=HOST).json()
    assert question["risk"] == "R2" and HOST in question["steps"][0]["title"]
    assert _action(client, op="start", camera=HOST).status_code == 403 and not cameras
    assert _action(client, "R2", op="start", camera=HOST).status_code == 200
    assert models[0].read_bytes() == MODEL.read_bytes()

    alert = client.get(f"/api/extensions/{EXT}/alert").json()
    assert alert["watching"] and alert["alert"]["jpeg"]
    assert client.post("/api/v1/system/kill-switch").status_code == 200
    assert cameras[-1].interrupted.is_set()
    assert client.get(f"/api/extensions/{EXT}/alert").json() == {"watching": False, "alert": None}
    assert _action(client, op="status").json()["result"]["history"] == []
    # Every start is asked about again.
    assert _action(client, op="start", camera=HOST).status_code == 403


def test_disabling_and_removing_stop_the_watch(client: TestClient) -> None:
    _install(client)
    sentinel: RoomSentinel = client.app.state.room_sentinel  # type: ignore[attr-defined]
    camera = FakeCamera()
    sentinel._open = lambda address: camera  # type: ignore[assignment]
    sentinel._new_detector = lambda path: FakeDetector()
    _action(client, op="config", config={"camera_url": CAMERA})
    _action(client, "R2", op="start", camera=HOST)
    assert client.post(f"/api/extensions/{EXT}/toggle", json={"enabled": False}).status_code == 200
    assert camera.interrupted.wait(1) and sentinel._run is None
    assert _action(client, op="status").status_code == 403
    assert client.delete(f"/api/extensions/{EXT}?keep_data=true").status_code == 200
    assert sentinel.config().camera_url == CAMERA
    _install(client)
    assert client.delete(f"/api/extensions/{EXT}").status_code == 200
    assert sentinel.config().camera_url == ""


def test_the_alert_needs_the_token(client: TestClient) -> None:
    del client.headers["Authorization"]
    assert client.get(f"/api/extensions/{EXT}/alert").status_code in {401, 403}
    assert client.post(f"/api/extensions/{EXT}/alert/1/close").status_code in {401, 403}


def test_the_voice_never_uses_the_cloud(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = client.app.state.voice_engine  # type: ignore[attr-defined]
    used: list[dict[str, Any]] = []
    monkeypatch.setattr(engine, "speak", lambda text, **options: used.append(options))
    online = next(voice.id for voice in engine.tts_engine.list_voices() if voice.online)
    local = next(voice.id for voice in engine.tts_engine.list_voices() if not voice.online)
    for chosen in (online, local):
        status = engine.get_status()
        status["settings"]["default_voice_id"] = chosen
        monkeypatch.setattr(engine, "get_status", lambda status=status: status)
        client.app.state.room_sentinel._speak("Ktoś idzie.", "pl")  # type: ignore[attr-defined]
    assert [options["voice_id"] for options in used] == ["supertonic:M1", local]
