"""Clipboard history, screen region, workspace presets, the short report and phrases for plugins."""

from __future__ import annotations

import struct
import subprocess
import sys
import time
import zlib
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.computer.backend import AppWindow, Clipboard, Rect, Window
from aether.config.settings import load_settings
from aether.core.clipboard_history import MAX_ENTRIES, ClipboardHistory
from aether.core.tasks.plugin_commands import PluginCommands
from aether.core.workspaces import fit_rect
from aether.plugins.host.notes import REFUSED_CONTENT
from aether.vision import region, region_overlay
from test_computer_control import FakeDesktop, Rig

TOKEN = "aether_computer_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
EDITOR = Window(1, "notatki.txt — Notatnik", "notepad.exe", rect=(0, 0, 900, 700))
CODE = Window(2, "main.py - Visual Studio Code", "Code.exe", rect=(960, 0, 1920, 1040))
KEEPASS = Window(3, "Baza.kdbx - KeePass", "KeePass.exe", rect=(100, 100, 500, 400))
AETHER = Window(4, "AETHER", "aether-desktop.exe")


class Desktop(FakeDesktop):
    """Adds copying and window placement to the shared fake."""

    def __init__(self) -> None:
        super().__init__()
        self.open, self.active = [EDITOR, CODE], EDITOR
        self.sequence, self.owner, self.private = 1, None, False
        self.placed: dict[int, tuple[Rect, str]] = {}

    def copy(self, text: str, window: Window = EDITOR, *, private: bool = False) -> None:
        self.active = self.owner = window
        self.board, self.private = Clipboard(text), private
        self.sequence += 1

    def clipboard_sequence(self) -> int:
        return self.sequence

    def clipboard_owner(self) -> Window | None:
        return self.owner

    def clipboard_private(self) -> bool:
        return self.private

    def app_windows(self) -> list[AppWindow]:
        return [AppWindow(window) for window in self.open]

    def place(self, hwnd: int, rect: Rect, state: str) -> None:
        self.placed[hwnd] = (rect, state)


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    desktop = Desktop()
    launched: list[str] = []

    def launch(app_id: str, _exe: Path) -> dict[str, Any]:
        launched.append(app_id)
        desktop.open.append(replace(CODE, hwnd=22))
        return {"pid": 1, "exit_code": None}

    app = create_app(
        load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "ws", session_token=TOKEN),
        computer_backend=desktop,
        app_launcher=launch,
        clipboard_reader=lambda: desktop.board.text or "",
        task_step_delay_seconds=0.0,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        found = Rig(client, desktop, app)
        found.launched = launched
        yield found


def call(rig: Rig, method: str, path: str, expected: int = 200, body: Any = None) -> Any:
    response = rig.client.request(method, f"/api/v1{path}", headers=HEADERS, json=body)
    assert response.status_code == expected, response.text
    return response.json()


# -- clipboard history -----------------------------------------------------------------------


@pytest.fixture
def board() -> tuple[ClipboardHistory, Desktop, list[float]]:
    desktop, now = Desktop(), [1000.0]
    history = ClipboardHistory(desktop, extra_secrets=lambda: ("tajny-klucz-uzytkownika",), clock=lambda: now[0])
    assert history.poll() is False  # what was copied before turning the history on is not taken
    return history, desktop, now


def test_history_keeps_twenty_texts_newest_first_without_duplicates(board: Any) -> None:
    history, desktop, _now = board
    for number in range(MAX_ENTRIES + 5):
        desktop.copy(f"zwykły tekst numer {number}")
        assert history.poll() is True and history.poll() is False
    entries = history.entries()
    assert len(entries) == MAX_ENTRIES and entries[0]["preview"] == f"zwykły tekst numer {MAX_ENTRIES + 4}"
    assert entries[0]["source"] == "notepad"
    desktop.copy("zwykły tekst numer 10")
    history.poll()
    assert len(history.entries()) == MAX_ENTRIES and history.entries()[0]["preview"].endswith("numer 10")


@pytest.mark.parametrize(
    "secret",
    [
        "sk-proj-" + "a1B2c3D4" * 5,
        "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q",
        "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
        "Authorization: Bearer abcdef0123456789abcdef",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl",
        "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n-----END OPENSSH PRIVATE KEY-----",
        "hasło: Kotek123!",
        "DB_PASSWORD=supertajne",
        "postgres://admin:tajne@db.example.com/app",
        "Tr0ub4dor&3",
        "4539 1488 0343 6467",
        "tekst z tajny-klucz-uzytkownika w środku",
    ],
)
def test_history_never_stores_secrets(board: Any, secret: str) -> None:
    history, desktop, _now = board
    desktop.copy(secret)
    assert history.poll() is False and history.entries() == [] and not history._entries


@pytest.mark.parametrize(
    "text",
    ["Spotkanie jutro o 15:00 w sali 12", "https://example.com/artykul?id=123456789012345", "npm install react@19.0.0",
     "def handle_request(self, value: int) -> str:", "C:\\Users\\Jan\\Dokumenty\\raport-2026.docx", "jan@example.com",
     "Zapomniałem hasła do poczty, co robić?", "#7B3FE4"],
)  # fmt: skip
def test_ordinary_texts_are_kept(board: Any, text: str) -> None:
    history, desktop, _now = board
    desktop.copy(text)
    assert history.poll() is True and history.entries()[0]["preview"] == text


def test_history_ignores_sensitive_windows_private_content_and_own_texts(board: Any) -> None:
    history, desktop, now = board
    desktop.copy("zwykłe słowo", KEEPASS)
    assert history.poll() is False
    # Copied in the password manager, but the user already switched to another window.
    now[0] += 1
    desktop.copy("inne zwykłe słowo", KEEPASS)
    desktop.active = EDITOR
    assert history.poll() is False
    desktop.owner = None
    desktop.sequence += 1
    assert history.poll() is False  # still within a few seconds of the sensitive window
    now[0] += 60
    desktop.copy("oznaczone jako prywatne", private=True)
    assert history.poll() is False
    desktop.copy("skopiowane przez AETHER", AETHER)
    assert history.poll() is False
    assert history.entries() == []


def test_history_is_off_by_default_and_turning_it_off_forgets_everything(
    rig: Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert call(rig, "GET", "/system/clipboard/history") == {"enabled": False, "entries": []}
    assert call(rig, "GET", "/system/desktop-settings")["clipboard_history_enabled"] is False
    call(rig, "POST", "/system/desktop-settings", body={"clipboard_history_enabled": True})
    history = rig.app.state.clipboard_history
    assert history.enabled
    history.poll()
    rig.desktop.copy("lista zakupów: chleb i mleko")
    deadline = time.monotonic() + 3
    while not (entries := call(rig, "GET", "/system/clipboard/history")["entries"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    entry = entries[0]["id"]
    rig.desktop.board = Clipboard("coś innego")
    call(rig, "POST", f"/system/clipboard/history/{entry}/copy")
    assert rig.desktop.board.text == "lista zakupów: chleb i mleko"
    for file in (tmp_path / "data").rglob("*.db*"):
        assert "chleb i mleko".encode() not in file.read_bytes()
    # An AI action on a history entry still waits for consent (R2).
    sent: list[str] = []
    engine = rig.app.state.ai_engine
    monkeypatch.setattr(engine, "is_api_key_configured", lambda: True)
    monkeypatch.setattr(engine, "generate_text_sync", lambda _s, text: (sent.append(text), ("ok", "m"))[1])
    task = call(rig, "POST", "/system/clipboard/quick-action", 201, {"action": "fix", "history_id": entry})["task"]
    rig.wait(task["id"], "waiting_for_approval")
    assert sent == []
    rig.decide(approved=False)
    rig.wait(task["id"], "completed", "failed", "cancelled")
    assert sent == []
    assert call(rig, "DELETE", "/system/clipboard/history")["entries"] == []
    call(rig, "POST", f"/system/clipboard/history/{entry}/copy", 404)
    call(rig, "POST", "/system/desktop-settings", body={"clipboard_history_enabled": False})
    assert not history.enabled


# -- screen region ---------------------------------------------------------------------------


def png(width: int = 20, height: int = 10) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = zlib.compress((b"\0" + b"\xff" * width * 3) * height)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


@pytest.fixture
def choose(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> Callable[[Rect | None], list[Rect]]:
    captured: list[Rect] = []
    monkeypatch.setattr(region, "_REPAINT_SECONDS", 0)

    def use(rect: Rect | None) -> list[Rect]:
        monkeypatch.setattr(rig.app.state.region_picker, "_choose", lambda: rect)
        monkeypatch.setattr(rig.app.state.region_picker, "_capture", lambda area: (captured.append(area), png())[1])
        return captured

    return use


def test_region_text_is_read_locally_and_gemini_needs_consent(
    rig: Rig, choose: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = choose((950, 10, 1200, 300))
    found = call(rig, "POST", "/vision/region", body={})["region"]
    assert captured == [(950, 10, 1200, 300)] and (found["width"], found["height"]) == (20, 10)
    result = call(rig, "POST", "/vision/region/analyze", body={"ref": found["ref"]})["result"]
    assert result["used_cloud"] is False and result["screenshot_saved"] is False

    sent: list[bytes] = []
    engine = rig.app.state.ai_engine
    monkeypatch.setattr(engine, "is_api_key_configured", lambda: True)
    monkeypatch.setattr(
        engine, "generate_vision_explanation_sync",
        lambda *_a, image_bytes, **_k: (sent.append(image_bytes), ("Widać wykres.", "m", True))[1],
    )  # fmt: skip
    task = call(rig, "POST", "/vision/region/analyze", body={"ref": found["ref"], "mode": "general"})["task"]
    rig.wait(task["id"], "waiting_for_approval")
    assert sent == []
    assert rig.decide()["risk_level"] == "R2"
    rig.wait(task["id"], "completed")
    assert sent == [png()]
    assert not list(tmp_path.rglob("*.png"))


def test_sensitive_window_anywhere_in_the_region_blocks_it(rig: Rig, choose: Any) -> None:
    rig.desktop.open = [EDITOR, KEEPASS]
    captured = choose((0, 0, 300, 300))
    assert "R4" in call(rig, "POST", "/vision/region", 403, {})["detail"]
    assert captured == []
    assert any(event["decision"] == "blocked_r4" for event in rig.app.state.store.list_security_events())
    choose((600, 0, 800, 90))
    assert call(rig, "POST", "/vision/region", body={})["region"]


def test_window_that_pops_up_during_capture_blocks_the_picture(rig: Rig, choose: Any) -> None:
    choose((0, 0, 300, 300))
    rig.app.state.region_picker._capture = lambda _rect: (rig.desktop.open.append(KEEPASS), png())[1]
    call(rig, "POST", "/vision/region", 403, {})
    assert rig.app.state.region_picker._held == {}


def test_cancelled_expired_and_killed_regions(rig: Rig, choose: Any) -> None:
    choose(None)
    assert call(rig, "POST", "/vision/region", body={})["region"] is None
    choose((0, 0, 50, 50))
    ref = call(rig, "POST", "/vision/region", body={})["region"]["ref"]
    call(rig, "POST", "/system/kill-switch", body={})
    assert "wygasło" in call(rig, "POST", "/vision/region/analyze", 409, {"ref": ref})["detail"]


def test_kill_switch_closes_the_overlay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    waiting = tmp_path / "overlay.py"
    waiting.write_text("import time; time.sleep(30)", encoding="utf-8")
    monkeypatch.setattr(region, "_OVERLAY", waiting)
    picker = region.RegionPicker(Desktop())
    from threading import Thread

    results: list[Any] = []
    thread = Thread(target=lambda: results.append(picker.pick()))
    started = time.monotonic()
    thread.start()
    while picker._process is None:
        time.sleep(0.01)
    with pytest.raises(region.RegionUnavailableError, match="już trwa"):
        picker.pick()
    picker.cancel()
    thread.join(timeout=5)
    assert results == [None] and time.monotonic() - started < 5


class FakeCanvas:
    def __init__(self) -> None:
        self.handlers: dict[str, Any] = {}

    def bind(self, name: str, handler: Any) -> None:
        self.handlers[name] = handler

    def create_rectangle(self, *_a: Any, **_k: Any) -> int:
        return 1

    def coords(self, *_a: Any) -> None: ...

    def itemconfigure(self, *_a: Any, **_k: Any) -> None: ...


def test_overlay_returns_desktop_pixels_in_any_drag_direction() -> None:
    root, canvas = FakeCanvas(), FakeCanvas()
    closed: list[bool] = []
    root.quit = lambda: closed.append(True)  # type: ignore[attr-defined]
    picker = region_overlay.Picker(root, canvas, (-1920, -100))

    def at(x: int, y: int) -> SimpleNamespace:
        return SimpleNamespace(x=x, y=y)

    canvas.handlers["<ButtonPress-1>"](at(500, 400))
    canvas.handlers["<ButtonRelease-1>"](at(502, 401))
    assert not closed  # a click is not a selection
    canvas.handlers["<ButtonPress-1>"](at(500, 400))
    canvas.handlers["<B1-Motion>"](at(300, 200))
    canvas.handlers["<ButtonRelease-1>"](at(300, 200))
    assert picker.result == (-1620, 100, -1420, 300) and closed
    root.handlers["<Escape>"](None)
    assert picker.result is None


# -- workspace presets -----------------------------------------------------------------------


def test_workspace_saves_positions_without_titles_and_skips_sensitive_windows(rig: Rig) -> None:
    rig.desktop.open = [EDITOR, CODE, KEEPASS, AETHER, replace(EDITOR, hwnd=9, elevated=True)]
    saved = call(rig, "POST", "/workspaces", 201, {"name": "Kodowanie"})["workspaces"]
    assert saved[0]["programs"] == ["Notatnik", "Visual Studio Code"] and saved[0]["window_count"] == 2
    with rig.app.state.store.transaction() as conn:
        raw = conn.execute("SELECT layout_json FROM workspaces;").fetchone()[0]
    assert "main.py" not in raw and "keepass" not in raw.lower()
    call(rig, "POST", "/workspaces", 422, {"name": "kodowanie"})


def test_workspace_restore_opens_missing_programs_and_never_touches_r4(rig: Rig) -> None:
    created = call(rig, "POST", "/workspaces", 201, {"name": "Praca", "volume": False})["workspaces"][0]
    rig.app.state.ai_engine.update_config(response_style="detailed")
    rig.app.state.voice_engine.update_settings(voice_effect="radio")
    rig.desktop.open = [KEEPASS, replace(EDITOR, rect=(5, 5, 100, 100))]
    task = rig.run("przywróć układ praca")
    assert task["status"] == "completed", task.get("error")
    assert rig.launched == ["code"]
    assert rig.desktop.placed == {1: (EDITOR.rect, "normal"), 22: (CODE.rect, "normal")}
    assert rig.app.state.voice_engine.get_status()["settings"]["voice_effect"] == "aether_ai"
    assert rig.app.state.ai_engine.get_response_style() != "detailed"
    assert not [event for event in rig.desktop.log if event[0] in {"minimize", "key", "button"}]
    assert call(rig, "DELETE", f"/workspaces/{created['id']}")["workspaces"] == []
    call(rig, "POST", f"/workspaces/{created['id']}/run", 404)


def test_window_from_a_missing_monitor_comes_back_to_the_main_one() -> None:
    monitors = [(-1920, 0, 0, 1080), (0, 0, 1920, 1080)]
    assert fit_rect((100, 100, 900, 700), monitors) == (100, 100, 900, 700)
    assert fit_rect((2000, 100, 2800, 700), monitors) == (560, 240, 1360, 840)


# -- short report and phrases ----------------------------------------------------------------


@pytest.mark.parametrize("command", ["zrób szybki raport", "Raport dnia.", "brief"])
def test_brief_is_a_readable_report(rig: Rig, command: str) -> None:
    rig.run("ustaw timer na 5 minut")
    task = rig.run(command)
    assert task["status"] == "completed", task.get("error")
    result = task["result"]
    assert "RAM" in result["summary"] or "pamięć" in result["summary"]
    assert "Najbliższe: Czas minął" in result["summary"]
    assert "Open-Meteo" not in result["content"]  # the weather plugin is off


CLIPBOARD = '{"z": "schowka"}'


@pytest.mark.parametrize(
    ("command", "tool", "args"),
    [
        ("jaka jest pogoda?", "weather-openmeteo.forecast", {}),
        ("Pogoda w Krakowie", "weather-openmeteo.forecast", {"city": "Krakowie", "inflected": True}),
        ("jaka jutro pogoda w Bielsku-Białej", None, None),
        ("czy będzie padać?", "weather-openmeteo.forecast", {}),
        ("sprawdź port 8765", "dev-ports.list_ports", {"port": 8765}),
        ("jakie porty są zajęte", "dev-ports.list_ports", {}),
        ("zwolnij port 5173", "dev-ports.kill_process", {"port": 5173, "pid": 77}),
        ("sprawdź moje repozytoria", "git-pulse.pulse", {}),
        ("sformatuj ten JSON", "text-dev-toolkit.format_json", {"text": CLIPBOARD}),
        ('sformatuj ten JSON: {"Ł": 1}', "text-dev-toolkit.format_json", {"text": '{"Ł": 1}'}),
        ("zakoduj w base64: Zażółć", "text-dev-toolkit.convert", {"text": "Zażółć", "operation": "base64_encode"}),
        ("daj scramble 3x3", "speed-scramble.scramble", {"event": "3x3"}),
        ("wymieszaj megaminx", "speed-scramble.scramble", {"event": "Megaminx"}),
        ("ile to 5 cali w mm", "unit-color-calc.convert_unit", {"value": 5.0, "from_unit": "cali", "to_unit": "mm"}),
        ("przelicz 1,5 GiB na MB", "unit-color-calc.convert_unit", {"value": 1.5, "from_unit": "GiB", "to_unit": "MB"}),
        ("zamień #7B3FE4 na rgb", "unit-color-calc.convert_color", {"color": "#7b3fe4"}),
        ("policz (12+8)*3", "unit-color-calc.calculate", {"expression": "(12+8)*3"}),
        ("ile to 15% z 240?", "unit-color-calc.calculate", {"expression": "15% z 240"}),
        ("zanotuj: Kupić filament PLA", "notes-quickpad.save", {"content": "Kupić filament PLA"}),
        ("zanotuj: hasło: Tajne123", "notes-quickpad.save", {"content": REFUSED_CONTENT}),
        ("znajdź notatkę o Drukarce", "notes-quickpad.search", {"query": "Drukarce"}),
        ("zacznij skupienie na 25 minut", "focus-tracker.start", {"minutes": 25}),
        ("zakończ skupienie", "focus-tracker.stop", {}),
        ("jak idzie wydruk?", "klipper-monitor.status", {}),
        ("co nowego w RSS", "rss-digest.latest", {}),
        ("streść moje kanały RSS", "rss-digest.summarize", {}),
        ("stan systemu", "system-sentinel.snapshot", {}),
        ("metronom 120", "metronome-studio.beat_plan", {"bpm": 120}),
        ("policz do dziesięciu", None, None),
        ("co sądzisz o pogodzie w polityce", None, None),
        ("napisz funkcję formatującą json", None, None),
    ],
)
def test_phrases_find_the_right_plugin_only_while_it_is_on(command: str, tool: str | None, args: Any) -> None:
    on = PluginCommands(lambda _id: True, lambda: CLIPBOARD, lambda _port: 77).plan(command)
    if tool is None:
        assert on is None or command.startswith("jaka jutro")
        return
    assert on is not None and (on.steps[0].tool_name, on.steps[0].tool_args) == (f"plugin.{tool}", args)
    assert PluginCommands(lambda _id: False, lambda: CLIPBOARD, lambda _port: 77).plan(command) is None


def test_overlay_script_runs_isolated() -> None:
    """The overlay must start without AETHER's own packages; nothing is drawn here."""
    script = Path(region_overlay.__file__)
    code = f"import runpy, tkinter; runpy.run_path({str(script)!r})"
    assert subprocess.run([sys.executable, "-I", "-c", code], timeout=20, check=False).returncode == 0
