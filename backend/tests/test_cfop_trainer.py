"""CFOP trainer extension: scramble pool, WCA averages, its own data in SQLite, and the camera behind R2 and the Kill-Switch."""

from __future__ import annotations

import csv
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.camera.adapter import CameraFrame, CaptureConfig, Hand, OpenCVCameraAdapter
from aether.camera.pipeline import CameraPipeline
from aether.config.settings import load_settings
from aether.database.sqlite_store import SQLiteStore
from aether.extensions.cfop_trainer import (
    CfopTrainerService,
    TrainerArgs,
    TrainerError,
    normalize_scramble,
    parse_scrambles,
)
from aether.extensions.installer import compute_file_sha256
from aether.plugins.host.cube import DNF, average
from tests.test_camera_modes import FakeCamera, FakePointer, _make_open_palm

REPO = Path(__file__).resolve().parents[2]
DEFAULT_POOL = REPO / "scripts" / "extension_sources" / "cfop-trainer" / "ll_scrambles.txt"
TOKEN = "aether_cfop_test_token_0123456789"
EXT = "cfop-trainer"
# conftest.py keeps the tests away from the real camera; the one test that needs this method fakes the device instead.
OPEN = OpenCVCameraAdapter.open


@pytest.fixture
def store(tmp_path: Path) -> SQLiteStore:
    store = SQLiteStore(tmp_path / "cfop.db")
    store.initialize()
    return store


def ask(service: CfopTrainerService, **request: Any) -> dict[str, Any]:
    return service.handle(TrainerArgs(request=request))  # type: ignore[arg-type]


# --- scrambles -----------------------------------------------------------------------------------


def test_the_default_pool_has_100_different_scrambles() -> None:
    scrambles, rejected = parse_scrambles(DEFAULT_POOL.read_text("utf-8"))
    assert len(scrambles) == 100 and rejected == []
    assert scrambles[0] == "R U R' U R U2 R' U F R U R' U' F'"  # without its number
    assert scrambles[99] == "L' U2 L U L' U L U2 R U2 R2 U' R2 U' R2 U2 R"


def test_import_formats_and_rejected_lines() -> None:
    text = "\ufeff# my list\r\n1) (R U R’ U’)\r\n\r\nM2 U  Rw2' x'\r\nhello\r\nR U R' U'\r\nR3 U\r\n"
    assert parse_scrambles(text) == (["R U R' U'", "M2 U Rw2 x'"], [5, 7])
    assert parse_scrambles('["R U", 7, "F2"]') == (["R U", "F2"], [2])
    assert parse_scrambles('{"scrambles": ["R U"]}') == (["R U"], [])
    for damaged in ("[", '{"a": 1}', "", "nothing here"):
        with pytest.raises(TrainerError):
            parse_scrambles(damaged)
    assert normalize_scramble("R " * 61) is None


def test_a_round_shows_every_scramble_once_before_it_starts_again(store: SQLiteStore) -> None:
    service = CfopTrainerService(store)
    ask(service, op="import", text=DEFAULT_POOL.read_text("utf-8"))
    seen = []
    for _ in range(100):
        result = ask(service, op="draw")
        assert not result["new_round"]
        seen.append(result["pool"]["current"]["id"])
    assert len(set(seen)) == 100 and result["pool"]["used"] == 100
    again = ask(service, op="draw")
    assert again["new_round"] and again["pool"]["used"] == 1 and again["pool"]["current"]["id"] != seen[-1]
    # Opening the trainer again shows the same scramble and does not use up another one.
    assert ask(service, op="load", mode="ll")["pool"] == again["pool"]


def test_stars_limit_the_round_and_survive_an_import(store: SQLiteStore) -> None:
    service = CfopTrainerService(store)
    pool = ask(service, op="import", text="R U\nR F\nR L\nR B")["pool"]
    with pytest.raises(TrainerError):
        ask(service, op="draw", starred_only=True)
    for item in pool["items"][1:3]:
        ask(service, op="star", id=item["id"], starred=True)
    drawn = [ask(service, op="draw", starred_only=True)["pool"]["current"]["scramble"] for _ in range(4)]
    assert set(drawn[:2]) == set(drawn[2:]) == {"R F", "R L"}
    imported = ask(service, op="import", text="R L\nR D")
    assert [(i["scramble"], i["starred"]) for i in imported["pool"]["items"]] == [("R L", True), ("R D", False)]
    order = [ask(service, op="draw", order="listed")["pool"]["current"]["scramble"] for _ in range(3)]
    assert order == ["R L", "R D", "R L"]


# --- times ---------------------------------------------------------------------------------------


def test_averages_drop_the_best_and_worst_and_know_dnf() -> None:
    assert average([1000, 1100, 1200, 1300], 5) is None
    assert average([900, 1000, 1100, 1200, 9000], 5) == 1100
    assert average([900, 1000, 1100, 1200, DNF], 5) == 1100
    assert average([900, 1000, 1100, DNF, DNF], 5) == DNF
    assert average([500, *[1000] * 10, DNF], 12) == 1000
    assert average([500, *[1000] * 9, DNF, DNF], 12) == DNF
    # Ao50 leaves out three on each side.
    assert average([1, 2, 3, *[1000] * 44, DNF, DNF, DNF], 50) == 1000
    assert average([1, 2, 3, *[1000] * 43, DNF, DNF, DNF, DNF], 50) == DNF


def test_penalties_statistics_and_separate_modes(store: SQLiteStore) -> None:
    service = CfopTrainerService(store)
    for centiseconds in (1000, 1100, 1200, 1300, 1400):
        session = ask(service, op="save", mode="ll", centiseconds=centiseconds, scramble="R U R'")["session"]
    assert (session["best"], session["ao5"], session["ao12"], session["mean"]) == ("10.00", "12.00", None, "12.00")
    first, last = session["solves"][-1]["id"], session["solves"][0]["id"]
    # 10.00 + 2 = 12.00, so the middle three are 12, 12 and 13.
    session = ask(service, op="penalty", id=first, penalty="+2")["session"]
    assert (session["best"], session["ao5"]) == ("11.00", "12.33")
    session = ask(service, op="penalty", id=last, penalty="dnf")["session"]
    assert (session["ao5"], session["mean"], session["solves"][0]["time"]) == ("12.33", "12.00", "DNF")
    session = ask(service, op="penalty", id=first, penalty="dnf")["session"]
    assert (session["ao5"], session["best"]) == ("DNF", "11.00")
    session = ask(service, op="penalty", id=first, penalty="none")["session"]
    assert session["best"] == "10.00"  # a penalty never changes the measured time

    assert ask(service, op="load", mode="full")["session"]["count"] == 0
    full = ask(service, op="save", mode="full", centiseconds=6512, scramble="R U F", splits=[900, 4000, 5200])["session"]
    assert full["count"] == 1 and full["best"] == "1:05.12" and full["solves"][0]["splits"] == [900, 4000, 5200]
    session = ask(service, op="delete", id=first)["session"]
    assert session["mode"] == "ll" and session["count"] == 4 and session["ao5"] is None
    with pytest.raises(TrainerError):
        ask(service, op="delete", id=first)


def test_the_chart_gets_numbers_with_penalties_and_none_for_dnf(store: SQLiteStore) -> None:
    service = CfopTrainerService(store)
    for index in range(11):
        penalty = {3: "+2", 5: "dnf"}.get(index, "none")
        session = ask(service, op="save", mode="full", centiseconds=1000, penalty=penalty, scramble="R U")["session"]
    assert session["ao12_value"] is None  # too few solves
    assert [solve["value"] for solve in session["solves"]][::-1] == [1000, 1000, 1000, 1200, 1000, None, *[1000] * 5]
    session = ask(service, op="save", mode="full", centiseconds=1000, scramble="R U")["session"]
    assert (session["ao12_value"], session["ao12"]) == (1020, "10.20")
    session = ask(service, op="save", mode="full", centiseconds=1000, penalty="dnf", scramble="R U")["session"]
    assert (session["ao12_value"], session["ao12"]) == (None, "DNF")
    json.dumps(session, allow_nan=False)  # what the page gets must be real JSON
    assert ask(service, op="load", mode="ll")["session"]["solves"] == []


def test_new_session_keeps_the_record_and_the_export(store: SQLiteStore) -> None:
    service = CfopTrainerService(store, clock=lambda: 1_800_000_000.0)
    with pytest.raises(TrainerError):
        ask(service, op="export", format="csv")
    ask(service, op="save", mode="ll", centiseconds=812, penalty="+2", scramble="R U")
    ask(service, op="save", mode="full", centiseconds=5000, penalty="dnf", scramble="F2", splits=[1000])
    session = ask(service, op="new_session", mode="ll")["session"]
    assert (session["count"], session["best"], session["record"]) == (0, None, "10.12")
    table = ask(service, op="export", format="csv")
    rows = list(csv.DictReader(io.StringIO(table["content"])))
    assert table["filename"].endswith(".csv")
    assert [(r["mode"], r["result"], r["penalty"]) for r in rows] == [("ll", "10.12", "+2"), ("full", "DNF", "dnf")]
    data = json.loads(ask(service, op="export", format="json")["content"])
    assert data["solves"][1]["splits_seconds"] == [10.0] and data["solves"][0]["solved_at"].startswith("2027-01-15")


# --- package, host bridge and camera -------------------------------------------------------------


def test_the_package_matches_its_sources_and_checksum() -> None:
    entries = json.loads((REPO / "catalog" / "catalog.json").read_text("utf-8"))["extensions"]
    entry = next(item for item in entries if item["id"] == EXT)
    package = REPO / "catalog" / entry["package_file"]
    assert compute_file_sha256(package) == entry["sha256"] and package.stat().st_size == entry["size_bytes"]
    with zipfile.ZipFile(package) as archive:
        page = archive.read("ui/index.html").decode("utf-8")
    assert "{{" not in page and "backdrop-filter" not in page
    assert "localStorage" not in page and "sessionStorage" not in page and "getUserMedia" not in page
    logic = (REPO / "scripts" / "extension_sources" / EXT / "ui" / "logic.js").read_text("utf-8").rstrip()
    assert logic in page and DEFAULT_POOL.read_text("utf-8").rstrip() in page


@pytest.fixture
def camera() -> FakeCamera:
    camera = FakeCamera()
    camera.hands = [Hand(landmarks=_make_open_palm(0.5, 0.6))]
    return camera


@pytest.fixture
def client(tmp_path: Path, camera: FakeCamera) -> Any:
    settings = load_settings(data_dir=tmp_path / "data", session_token=TOKEN, project_root=tmp_path)
    app = create_app(
        settings=settings, extensions_root=tmp_path / "extensions", catalog_dir=REPO / "catalog", camera_adapter=camera
    )
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        body = {"extension_id": EXT, "action": "confirm", "consent_level": "R3"}
        assert client.post("/api/extensions/install", json=body).status_code == 200
        yield client


def act(client: TestClient, action: str, args: dict[str, Any], **more: Any) -> Any:
    return client.post(f"/api/extensions/{EXT}/host-action", json={"action": action, "args": args, **more})


def test_camera_needs_r2_once_and_switching_off_takes_the_consent_back(client: TestClient, camera: FakeCamera) -> None:
    start = {"op": "start"}
    assert act(client, "camera", start, preview=True).json()["risk"] == "R2"
    assert act(client, "camera", start).status_code == 403
    assert act(client, "camera", {"op": "frame"}).json()["result"]["running"] is False
    assert camera.log == []  # nothing opened the device before the consent

    assert act(client, "camera", start, confirmed_risk="R2").json()["result"]["running"] is True
    frame = act(client, "camera", {"op": "frame"}).json()["result"]["frame"]
    assert frame["jpeg"] and len(frame["hands"]) == 1 and len(frame["hands"][0]) == 2
    assert act(client, "camera", {"op": "stop"}).json()["result"]["running"] is False
    assert camera.log == ["open", "release"]

    assert act(client, "camera", start, preview=True).json()["risk"] == "R0"
    assert act(client, "camera", start | {"hands": False}).json()["result"]["running"] is True
    assert [config.num_hands for config in camera.configs] == [2, 0]
    act(client, "camera", {"op": "stop"})
    for enabled in (False, True):
        client.post(f"/api/extensions/{EXT}/toggle", json={"enabled": enabled})
    assert act(client, "camera", start).status_code == 403


def test_kill_switch_releases_the_camera(client: TestClient, camera: FakeCamera) -> None:
    act(client, "camera", {"op": "start"}, confirmed_risk="R2")
    assert camera.owner is not None
    killed = client.post("/api/v1/system/kill-switch").json()
    assert killed["camera_stopped"] is True
    assert camera.owner is None and camera.log == ["open", "release"]
    # The page learns it from its next question, which must not turn the camera on again.
    assert act(client, "camera", {"op": "frame"}).json()["result"] == {"running": False, "error": None, "frame": None}
    assert camera.log == ["open", "release"]


def test_camera_goes_off_when_the_page_stops_asking(
    client: TestClient, camera: FakeCamera, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aether.extensions.cfop_trainer._ABANDONED_AFTER_SECONDS", 0.1)
    act(client, "camera", {"op": "start"}, confirmed_risk="R2")
    deadline = time.monotonic() + 5
    while camera.owner is not None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert camera.log == ["open", "release"]


def test_hand_steering_takes_the_camera_over(client: TestClient, camera: FakeCamera) -> None:
    act(client, "camera", {"op": "start"}, confirmed_risk="R2")
    client.app.state.hand_steering_service._pointer = FakePointer()  # type: ignore[attr-defined]
    status = client.post("/api/v1/hand-steering/start").json()
    assert status["running"] and "Trener CFOP" in status["notice"]
    assert act(client, "camera", {"op": "frame"}).json()["result"]["running"] is False
    assert "Hand Steering" in act(client, "camera", {"op": "start"}).json()["result"]["notice"]


def test_data_goes_through_the_bridge_and_is_removed_with_the_extension(client: TestClient) -> None:
    solve = {"op": "save", "mode": "ll", "centiseconds": 900, "scramble": "R U R'"}
    assert act(client, "cfop_data", {"request": solve}).json()["result"]["session"]["best"] == "9.00"
    for bad in (solve | {"centiseconds": 0}, solve | {"mode": "4x4"}, {"op": "sql"}, solve | {"scramble": "<b>"}):
        assert act(client, "cfop_data", {"request": bad}).status_code == 403
    store = client.app.state.store  # type: ignore[attr-defined]

    def count() -> int:
        with store.transaction() as conn:
            return conn.execute("SELECT COUNT(*) AS n FROM trainer_solves;").fetchone()["n"]

    install = {"extension_id": EXT, "action": "confirm", "consent_level": "R3"}
    client.delete(f"/api/extensions/{EXT}?keep_data=true")
    assert act(client, "cfop_data", {"request": solve}).status_code == 404 and count() == 1
    client.post("/api/extensions/install", json=install)
    client.delete(f"/api/extensions/{EXT}")
    assert count() == 0


def test_preview_without_hands_needs_no_mediapipe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "aether.camera.adapter.importlib.util.find_spec", lambda name: None if name == "mediapipe" else object()
    )
    adapter = OpenCVCameraAdapter(models_dir=tmp_path)
    assert "mediapipe" in (adapter.availability_reason() or "")
    assert adapter.availability_reason(hands=False) is None

    class Capture:
        def isOpened(self) -> bool:  # noqa: N802
            return True

        def release(self) -> None: ...

    monkeypatch.setattr(adapter, "_open_capture", lambda _config: Capture())
    assert OPEN(adapter, CaptureConfig(num_hands=0, preview=True))
    adapter.close()
    assert not OPEN(adapter, CaptureConfig(num_hands=1))
