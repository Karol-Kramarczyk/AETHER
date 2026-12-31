"""Computer Control on a fake desktop: consent, R4 blocks, clipboard, emergency stop, dry run."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.computer.backend import Clipboard, Rect, Win32Backend, Window
from aether.computer.safety import KEY_CODES, parse_shortcut, text_problem, window_problem
from aether.computer.tools import files_root_problem
from aether.config.settings import load_settings
from aether.core.tasks.computer_commands import plan_computer_command
from aether.core.tasks.planner import RuleBasedTaskPlanner

TOKEN = "aether_computer_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
NAMES = {code: name for name, code in KEY_CODES.items()}

NOTEPAD = Window(1, "Bez tytułu — Notatnik", "Notepad.exe", rect=(100, 100, 700, 500))
CODE = Window(2, "main.py - Visual Studio Code", "Code.exe", rect=(700, 100, 1500, 900))
AETHER = Window(3, "AETHER", "aether-desktop.exe", rect=(1500, 100, 1900, 500))
KEEPASS = Window(4, "Hasła - KeePass", "KeePass.exe", rect=(0, 600, 600, 900))


class FakeDesktop:
    """Records events; ``on_event`` lets a test change the desktop in the middle of an action."""

    def __init__(self) -> None:
        self.open = [NOTEPAD, CODE, AETHER]
        self.active: Window | None = AETHER
        self.position = (960, 540)
        self.held: set[Any] = set()
        self.log: list[Any] = []
        self.board = Clipboard("poprzednia treść")
        self.pasted: list[str] = []
        self.urls: list[str] = []
        self.on_event: Callable[[Any], None] = lambda _event: None

    def _event(self, *event: Any) -> None:
        self.log.append(event)
        self.on_event(event)

    def monitors(self) -> list[Rect]:
        return [(0, 0, 1920, 1080)]

    def cursor(self) -> tuple[int, int]:
        return self.position

    def active_window(self) -> Window | None:
        return self.active

    def user_window(self) -> Window | None:
        if self.active is AETHER:
            return next((window for window in self.open if window is not AETHER), None)
        return self.active

    def window_at(self, x: int, y: int) -> Window | None:
        return next((w for w in self.open if w.rect[0] <= x < w.rect[2] and w.rect[1] <= y < w.rect[3]), None)

    def windows(self) -> list[Window]:
        return list(self.open)

    def focus(self, hwnd: int) -> None:
        self.active = next(window for window in self.open if window.hwnd == hwnd)
        self._event("focus", hwnd)

    def minimize(self, hwnd: int) -> bool:
        self._event("minimize", hwnd)
        return True

    def move(self, x: int, y: int) -> None:
        self.position = (x, y)
        self._event("move", x, y)

    def button(self, name: str, down: bool) -> None:
        (self.held.add if down else self.held.discard)(name)
        self._event("button", name, down)

    def wheel(self, amount: int) -> None:
        self._event("wheel", amount)

    def key(self, code: int, down: bool) -> None:
        (self.held.add if down else self.held.discard)(code)
        if down and code == KEY_CODES["v"] and KEY_CODES["ctrl"] in self.held:
            self.pasted.append(self.board.text or "")
        self._event("key", NAMES.get(code, code), down)

    def type_unicode(self, text: str) -> None:
        self._event("text", text)

    def clipboard(self) -> Clipboard:
        return self.board

    def set_clipboard(self, text: str) -> None:
        self.board = Clipboard(text)

    def open_url(self, url: str) -> None:
        self.urls.append(url)

    def release_all(self) -> None:
        self.held.clear()

    def pressed(self) -> list[str]:
        return [event[1] for event in self.log if event[0] == "key" and event[2]]


class Rig:
    def __init__(self, client: TestClient, desktop: FakeDesktop, app: Any) -> None:
        self.client, self.desktop, self.app = client, desktop, app

    def start(self, command: str) -> dict[str, Any]:
        response = self.client.post("/api/v1/tasks", json={"command": command}, headers=HEADERS)
        assert response.status_code == 201, response.text
        return response.json()["task"]

    def wait(self, task_id: str, *statuses: str) -> dict[str, Any]:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            task = self.app.state.task_manager.get_task(task_id)
            if task["status"] in statuses:
                return task
            time.sleep(0.01)
        raise AssertionError(f"{task['status']}: {task.get('error')}")

    def decide(self, approved: bool = True) -> dict[str, Any]:
        deadline = time.monotonic() + 3
        while not (pending := self.app.state.store.list_pending_approvals()):
            assert time.monotonic() < deadline, "no approval was requested"
            time.sleep(0.01)
        url = f"/api/v1/permissions/approvals/{pending[0]['id']}/decide"
        assert self.client.post(url, json={"approved": approved}, headers=HEADERS).status_code == 200
        return pending[0]

    def run(self, command: str, *, approvals: int = 0) -> dict[str, Any]:
        task = self.start(command)
        for _ in range(approvals):
            self.decide()
        return self.wait(task["id"], "completed", "failed", "cancelled")


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    desktop = FakeDesktop()
    launched: list[str] = []

    def launch(app_id: str, _exe: Path) -> dict[str, Any]:
        launched.append(app_id)
        return {"pid": 123, "exit_code": None}

    app = create_app(
        load_settings(data_dir=tmp_path / "data", session_token=TOKEN),
        computer_backend=desktop,
        app_launcher=launch,
        task_step_delay_seconds=0.0,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        yield Rig(client, desktop, app)


# -- rules -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "window",
    [
        KEEPASS,
        Window(9, "mBank — Google Chrome", "chrome.exe"),
        Window(9, "Zaloguj się – Konta Google", "chrome.exe"),
        Window(9, "Sign in to GitHub", "msedge.exe"),
        Window(9, "Kontrola konta użytkownika", "consent.exe"),
        Window(9, "Zabezpieczenia Windows", "SecHealthUI.exe"),
        Window(9, "Edytor rejestru", "regedit.exe"),
        Window(9, "Windows PowerShell", "WindowsTerminal.exe"),
        Window(9, "Uruchamianie", "explorer.exe", class_name="#32770"),
        Window(9, "Wyszukaj", "SearchHost.exe"),
        Window(9, "Instalator", "setup.exe", elevated=True),
        Window(9, "Nieznane", ""),
        None,
    ],
)
def test_sensitive_windows_are_blocked(window: Window | None) -> None:
    assert window_problem(window)


@pytest.mark.parametrize("window", [NOTEPAD, CODE, Window(9, "YouTube - Google Chrome", "chrome.exe")])
def test_ordinary_windows_are_allowed(window: Window) -> None:
    assert window_problem(window) is None


@pytest.mark.parametrize(
    ("raw", "keys"),
    [("Ctrl+S", ["ctrl", "s"]), ("s + control", ["ctrl", "s"]), ("alt+tab", ["alt", "tab"]), ("win+d", ["win", "d"]),
     ("ctrl shift t", ["ctrl", "shift", "t"]), ("enter", ["enter"]), ("ctrl++", ["ctrl", "+"])],
)  # fmt: skip
def test_shortcuts(raw: str, keys: list[str]) -> None:
    if raw == "ctrl++":
        assert parse_shortcut("ctrl+plus") == keys
    else:
        assert parse_shortcut(raw) == keys


@pytest.mark.parametrize(
    "raw",
    ["alt+f4", "f4+alt", "win+r", "win+x", "win+l", "win", "ctrl+alt+delete", "shift+delete", "del", "ctrl+shift+esc",
     "ctrl+shift+enter", "ctrl+w", "ctrl+a+b", "", "ctrl+alt+f9", "ctrl+esc"],
)  # fmt: skip
def test_destructive_shortcuts_are_refused(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_shortcut(raw)


@pytest.mark.parametrize(
    "text",
    ["rm -rf /", "Remove-Item C:\\x -Recurse", "del /s /q C:\\", "format c:", "reg add HKLM\\Software", "shutdown /s",
     "sudo reboot", "powershell -enc AAAA", "git push origin main --force", "hasło: tajne123", "sk-" + "a" * 30, "a\x1bb"],
)  # fmt: skip
def test_destructive_or_secret_text_is_refused(text: str) -> None:
    assert text_problem(text)


@pytest.mark.parametrize("text", ["Zażółć gęślą jaźń 😀", "Format listu: krótki\nDruga linia", "Lista: mleko, chleb"])
def test_ordinary_text_is_allowed(text: str) -> None:
    assert text_problem(text) is None


# -- phrases ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "tool", "args"),
    [
        ("wpisz tekst: Cześć! Jak się masz?", "computer.type_text", {"text": "Cześć! Jak się masz?"}),
        ("Wpisz w oknie Notatnik: zażółć", "computer.type_text", {"text": "zażółć", "window": "Notatnik"}),
        ("otwórz youtube.com", "computer.open_url", {"url": "https://youtube.com"}),
        ("otwórz https://github.com/a", "computer.open_url", {"url": "https://github.com/a"}),
        ("naciśnij ctrl+s", "computer.hotkey", {"keys": "ctrl+s"}),
        ("kliknij dwukrotnie w punkt 400, 300", "computer.mouse", {"action": "double_click", "x": 400, "y": 300}),
        ("przewiń w dół", "computer.mouse", {"action": "scroll", "amount": -5}),
        ("następny utwór", "computer.media", {"action": "next", "times": 1}),
        ("ustaw głośność na 25%", "windows.audio", {"action": "set", "volume": 25}),
        ("ustaw okno po prawej", "windows.windows", {"action": "snap", "title": "aktywne okno", "snap_position": "right"}),
        ("przyciągnij notatnik do lewej", "windows.windows", {"action": "snap", "title": "notatnik", "snap_position": "left"}),
        ("zminimalizuj okno", "windows.windows", {"action": "minimize", "title": "aktywne okno"}),
        ("przełącz się na notatnik", "windows.windows", {"action": "focus", "title": "notatnik"}),
        ("pokaż pulpit", "computer.hotkey", {"keys": "win+d"}),
    ],
)  # fmt: skip
def test_polish_phrases(command: str, tool: str, args: dict[str, Any]) -> None:
    plan = plan_computer_command(command)
    assert plan is not None
    assert (plan.steps[0].tool_name, plan.steps[0].tool_args) == (tool, args)


@pytest.mark.parametrize(
    ("commands", "tool", "args"),
    [
        ("Set the volume to 40 percent|Set volume to 40%|Change the volume to 40|Volume 40|Turn the volume to 40 percent|"
         "Turn the volume down to 40|Raise the volume to 40|Set the system volume to 40|Set my computer's volume to 40|"
         "Set the volume of the computer to 40", "windows.audio", {"action": "set", "volume": 40}),
        ("Mute the volume|Mute the sound|mute my computer|Turn off the sound|turn the volume off", "windows.audio", {"action": "mute"}),
        ("Unmute the volume|unmute sound|Turn the sound back on", "windows.audio", {"action": "unmute"}),
        ("Turn the volume up|Turn up the volume|volume up|Increase the volume", "computer.media", {"action": "volume_up", "times": 5}),
        ("Turn the volume down|Lower the volume|bring down the volume", "computer.media", {"action": "volume_down", "times": 5}),
    ],
)  # fmt: skip
def test_the_main_volume_in_english(commands: str, tool: str, args: dict[str, Any]) -> None:
    for command in commands.split("|"):
        plan = plan_computer_command(command)
        assert plan is not None, command
        assert (plan.steps[0].tool_name, plan.steps[0].tool_args) == (tool, args), command


@pytest.mark.parametrize(
    "command",
    [
        "otwórz raport.pdf", "napisz wiersz o jesieni", "co to jest okno", "ustaw głośność na 900", "set the volume to 900",
        # A change by so much is not a level, and these are about a program, the microphone or nothing in particular.
        "increase the volume by 10 percent", "turn the volume up 10", "set the Spotify volume to 40", "mute Spotify",
        "mute the microphone", "mute", "set the volume",
    ],
)  # fmt: skip
def test_other_phrases_are_left_alone(command: str) -> None:
    assert plan_computer_command(command) is None


def test_chain_works_on_the_app_opened_by_its_first_step() -> None:
    plan = RuleBasedTaskPlanner().plan("Otwórz Notatnik → Wpisz tekst: Cześć → Ustaw okno po prawej")
    assert [step.tool_name for step in plan.steps] == ["windows.launch_app", "computer.type_text", "windows.windows"]
    assert plan.steps[1].tool_args["window"] == "Notatnik"
    assert plan.steps[2].tool_args["title"] == "Notatnik"
    assert [step.depends_on for step in plan.steps] == [(), (0,), (1,)]
    assert len(RuleBasedTaskPlanner().plan("otwórz przeglądarkę, a potem pokaż pulpit").steps) == 2


# -- typing ----------------------------------------------------------------------------------


def test_text_is_typed_only_after_consent_and_the_clipboard_comes_back(rig: Rig) -> None:
    task = rig.start("wpisz tekst: Zażółć gęślą jaźń")
    rig.wait(task["id"], "waiting_for_approval")
    assert rig.desktop.log == []
    approval = rig.decide()
    assert approval["risk_level"] == "R2"
    assert "Notatnik" in approval["expected_effect"]
    done = rig.wait(task["id"], "completed", "failed")
    assert done["status"] == "completed", done["error"]
    assert rig.desktop.pasted == ["Zażółć gęślą jaźń"]
    assert rig.desktop.active is NOTEPAD
    assert rig.desktop.board.text == "poprzednia treść"
    assert not rig.desktop.held


def test_refused_consent_types_nothing(rig: Rig) -> None:
    task = rig.start("wpisz tekst: Test")
    rig.decide(approved=False)
    assert rig.wait(task["id"], "failed", "cancelled")
    assert rig.desktop.log == []


def test_image_on_the_clipboard_is_kept(rig: Rig) -> None:
    rig.desktop.board = Clipboard(None, restorable=False)
    assert rig.run("wpisz tekst: ąę", approvals=1)["status"] == "completed"
    assert ("text", "ąę") in rig.desktop.log
    assert rig.desktop.board == Clipboard(None, restorable=False)


@pytest.mark.parametrize("window", [KEEPASS, Window(9, "mBank", "chrome.exe"), Window(9, "x", "x.exe", elevated=True)])
def test_sensitive_window_blocks_before_any_consent(rig: Rig, window: Window) -> None:
    rig.desktop.open.insert(0, window)
    rig.desktop.active = window
    for command in ("wpisz tekst: Test", "naciśnij enter", "przewiń w dół"):
        done = rig.run(command)
        assert done["status"] == "failed"
        assert "R4" in done["error"]
    assert rig.desktop.log == []
    assert rig.app.state.store.list_pending_approvals() == []


def test_sensitive_window_appearing_mid_action_aborts_the_whole_task(rig: Rig) -> None:
    def popup(event: Any) -> None:
        if event == ("key", "ctrl", True):
            rig.desktop.open.insert(0, KEEPASS)
            rig.desktop.active = KEEPASS

    rig.desktop.on_event = popup
    done = rig.run("wpisz tekst: Test -> naciśnij ctrl+s", approvals=1)
    assert done["status"] == "failed"
    assert "R4" in done["error"]
    assert rig.desktop.pasted == []
    assert not rig.desktop.held
    assert rig.desktop.board.text == "poprzednia treść"
    assert done["steps"][1]["status"] != "completed"
    decisions = [event["decision"] for event in rig.app.state.store.list_security_events(limit=20)]
    assert "blocked_r4" in decisions


def test_other_window_taking_over_stops_typing(rig: Rig) -> None:
    def switch(event: Any) -> None:
        if event == ("key", "ctrl", True):
            rig.desktop.active = CODE

    rig.desktop.on_event = switch
    assert rig.run("wpisz tekst: Test", approvals=1)["status"] == "failed"
    assert rig.desktop.pasted == []


def test_window_switched_between_question_and_consent_gets_nothing(rig: Rig) -> None:
    task = rig.start("wpisz tekst: Test")
    rig.wait(task["id"], "waiting_for_approval")
    rig.desktop.active = CODE
    rig.decide()
    assert "zmieniło się" in rig.wait(task["id"], "failed")["error"]
    assert rig.desktop.pasted == []


# -- mouse and shortcuts ---------------------------------------------------------------------


def test_click_double_click_and_drag(rig: Rig) -> None:
    assert rig.run("kliknij dwukrotnie w punkt 300, 300", approvals=1)["status"] == "completed"
    assert [event for event in rig.desktop.log if event[0] == "button"] == [("button", "left", True), ("button", "left", False)] * 2
    control = rig.app.state.tool_context.computer
    rig.desktop.log.clear()
    with control.run() as run:
        run.drag((200, 200), (400, 300))
    assert rig.desktop.log[1] == ("button", "left", True)
    assert rig.desktop.log[-1] == ("button", "left", False)
    assert rig.desktop.position == (400, 300)


@pytest.mark.parametrize(("point", "reason"), [("1600, 200", "własne okno"), ("5000, 5000", "poza ekranem"), ("0, 0", "Róg")])
def test_forbidden_points(rig: Rig, point: str, reason: str) -> None:
    done = rig.run(f"kliknij w punkt {point}", approvals=1 if reason == "własne okno" else 0)
    assert done["status"] == "failed"
    assert reason in done["error"]
    assert not [event for event in rig.desktop.log if event[0] == "button"]


def test_click_into_a_background_password_manager_is_blocked(rig: Rig) -> None:
    rig.desktop.open.append(KEEPASS)
    assert "R4" in rig.run("kliknij w punkt 300, 700")["error"]


def test_hand_on_the_mouse_stops_dragging(rig: Rig) -> None:
    def grab(event: Any) -> None:
        if event[0] == "move" and event[1] > 300:
            rig.desktop.position = (800, 800)

    rig.desktop.on_event = grab
    with pytest.raises(Exception, match="ręcznie"), rig.app.state.tool_context.computer.run() as run:
        run.drag((200, 200), (400, 300))
    assert not rig.desktop.held


def test_shortcut_and_global_shortcut(rig: Rig) -> None:
    assert rig.run("naciśnij ctrl+s", approvals=1)["status"] == "completed"
    assert rig.desktop.pressed() == ["ctrl", "s"]
    rig.desktop.log.clear()
    assert rig.run("pokaż pulpit", approvals=1)["status"] == "completed"
    assert rig.desktop.log[0] == ("key", "win", True)
    assert "R4" in rig.run("naciśnij alt+f4")["error"]


# -- R1 --------------------------------------------------------------------------------------


def test_low_risk_actions_need_no_consent(rig: Rig) -> None:
    assert rig.run("następny utwór")["status"] == "completed"
    assert rig.run("otwórz example.com")["status"] == "completed"
    assert rig.desktop.urls == ["https://example.com"]
    assert rig.run("zminimalizuj okno")["status"] == "completed"
    assert ("minimize", 1) in rig.desktop.log
    assert "Notatnik" in rig.run("aktywne okno")["result"]["summary"]
    assert rig.run("przełącz się na visual studio code")["status"] == "completed"
    assert rig.desktop.active is CODE


def test_focusing_a_password_manager_is_blocked(rig: Rig) -> None:
    rig.desktop.open.append(KEEPASS)
    assert "R4" in rig.run("przełącz się na keepass")["error"]
    assert "R4" in rig.run("przełącz się na hasła")["error"]
    assert rig.desktop.active is AETHER


def test_addresses(rig: Rig) -> None:
    registry, ctx = rig.app.state.tool_registry, rig.app.state.tool_context

    def risk(url: str) -> str:
        _spec, _args, scope = registry.validate_and_assess("computer.open_url", {"url": url}, ctx)
        return str(scope.effective_risk_level)

    assert risk("https://example.com") == "None"
    for url in ("http://192.168.0.1/reset", "http://localhost:5173", "http://router/", "https://a.pl/?q=" + "x" * 300):
        assert risk(url) == "R2"
    for url in ("file:///C:/x", "javascript:alert(1)", "https://user:pass@a.pl", "ms-settings:privacy", "https://"):
        with pytest.raises(Exception):  # noqa: B017 - validation or scope error, both refuse
            risk(url)


# -- stopping --------------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["kill-switch", "corner", "cancel"])
def test_emergency_stop_in_the_middle_of_typing(rig: Rig, how: str) -> None:
    pressed = threading.Event()
    rig.desktop.on_event = lambda event: pressed.set() if event == ("key", "v", True) else None
    task = rig.start("wpisz tekst: Test -> naciśnij ctrl+s -> naciśnij enter")
    rig.decide()
    assert pressed.wait(3)
    if how == "corner":
        rig.desktop.position = (1919, 0)
    elif how == "cancel":
        assert rig.client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=HEADERS).status_code == 200
    else:
        assert rig.client.post("/api/v1/system/kill-switch", headers=HEADERS).status_code == 200
    done = rig.wait(task["id"], "cancelled", "failed")
    time.sleep(0.1)
    assert "s" not in rig.desktop.pressed()
    assert not rig.desktop.held
    assert rig.desktop.board.text == "poprzednia treść"
    if how == "corner":
        assert "rogu ekranu" in str(done["error"])


def test_corner_cancels_a_task_that_is_still_waiting(rig: Rig) -> None:
    task = rig.start("wpisz tekst: Test")
    rig.wait(task["id"], "waiting_for_approval")
    rig.desktop.position = (0, 1079)
    assert rig.wait(task["id"], "cancelled")
    assert rig.desktop.log == []


# -- dry run, trusted session, files ---------------------------------------------------------


def test_dry_run_shows_the_plan_and_changes_nothing(rig: Rig) -> None:
    saved = rig.client.post("/api/v1/computer/settings", json={"dry_run": True}, headers=HEADERS)
    assert saved.json()["dry_run"] is True
    done = rig.run("otwórz notatnik → wpisz tekst: Test → naciśnij ctrl+s")
    assert done["status"] == "completed"
    assert done["result"]["dry_run"] is True
    assert "nic nie zmieniono" in done["result"]["summary"]
    assert len(done["result"]["step_summaries"]) == 3
    assert rig.desktop.log == []
    rig.desktop.active = KEEPASS
    assert "R4" in rig.run("wpisz tekst: Test")["error"]


def test_trusted_session_covers_only_the_chosen_tool(rig: Rig) -> None:
    payload = {"duration_minutes": 5, "allowed_tools": ["computer.type_text"]}
    assert rig.client.post("/api/v1/permissions/trusted-session", json=payload, headers=HEADERS).status_code == 201
    assert rig.run("wpisz tekst: Test")["status"] == "completed"
    task = rig.start("naciśnij ctrl+s")
    rig.wait(task["id"], "waiting_for_approval")
    rig.decide(approved=False)
    rig.wait(task["id"], "failed", "cancelled")
    rig.desktop.active = KEEPASS
    assert "R4" in rig.run("wpisz tekst: Test")["error"]


def test_files_stay_in_the_chosen_directory(rig: Rig, tmp_path: Path) -> None:
    registry, ctx = rig.app.state.tool_registry, rig.app.state.tool_context

    def do(**args: Any) -> dict[str, Any]:
        spec, parsed, _scope = registry.validate_and_assess("computer.files", args, ctx)
        return spec.handler(parsed, ctx)

    with pytest.raises(Exception, match="wybierz katalog"):
        do(action="list")
    root = tmp_path / "moje"
    root.mkdir()
    (root / "a.txt").write_text("A", encoding="utf-8")
    (root / "b.txt").write_text("B", encoding="utf-8")
    (root / ".env").write_text("X=1", encoding="utf-8")
    ctx.computer.files_root = lambda: root
    if files_root_problem(root):  # pytest's own temporary directory lies in AppData
        import aether.computer.tools as tools

        tools_problem, tools.files_root_problem = tools.files_root_problem, lambda _root: None
    else:
        tools_problem = None
    try:
        assert "a.txt" in do(action="list")["entries"]
        assert do(action="mkdir", path="kopie")["done"]
        assert do(action="copy", path="a.txt", target="kopie")["done"]
        assert do(action="rename", path="a.txt", target="c.txt")["done"]
        assert do(action="move", path="c.txt", target="kopie/c.txt")["done"]
        assert (root / "kopie" / "c.txt").read_text(encoding="utf-8") == "A"
        for bad in (
            {"action": "copy", "path": "b.txt", "target": "kopie/a.txt"},
            {"action": "move", "path": "b.txt", "target": "../poza.txt"},
            {"action": "copy", "path": "../data", "target": "x"},
            {"action": "copy", "path": ".env", "target": "env.txt"},
            {"action": "rename", "path": "b.txt", "target": "kopie/z.txt"},
            {"action": "delete", "path": "b.txt"},
        ):
            with pytest.raises(Exception):  # noqa: B017
                do(**bad)
    finally:
        if tools_problem:
            tools.files_root_problem = tools_problem


def test_system_directories_cannot_be_opened_to_file_operations(rig: Rig) -> None:
    for path in ("C:\\", "C:\\Windows\\System32", str(Path.home()), str(Path.home() / "AppData"), "relatywna", "\\\\pc\\x"):
        assert files_root_problem(Path(path))
        response = rig.client.post("/api/v1/computer/settings", json={"files_root": path}, headers=HEADERS)
        assert response.status_code == 422


def test_the_real_desktop_is_unreachable_from_tests() -> None:
    backend = Win32Backend()
    for touch in (lambda: backend.move(1, 1), lambda: backend.key(0x41, True), lambda: backend.focus(1), backend.cursor,
                  lambda: backend.set_clipboard("x"), lambda: backend.open_url("https://example.com")):  # fmt: skip
        with pytest.raises(AssertionError):
            touch()
