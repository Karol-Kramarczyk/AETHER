"""Timers and reminders, scenes, clipboard consent and conversation history."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.reminders import ReminderService
from aether.core.tasks.reminder_commands import plan_reminder_command
from aether.database.sqlite_store import SQLiteStore
from aether.tools.daily import ReminderArgs, due_time
from test_computer_control import FakeDesktop, Rig

TOKEN = "aether_computer_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def make_app(tmp_path: Path) -> Callable[[], Any]:
    def make() -> Any:
        return create_app(
            load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "ws", session_token=TOKEN),
            computer_backend=FakeDesktop(),
            app_launcher=lambda _app, _exe: {"pid": 1, "exit_code": None},
            clipboard_reader=lambda: "Tekst do poprawy, klucz sk-" + "a" * 30,
            task_step_delay_seconds=0.0,
        )

    return make


@pytest.fixture
def rig(make_app: Callable[[], Any]) -> Iterator[Rig]:
    app = make_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        yield Rig(client, app.state.tool_context.computer.backend, app)


# -- reminders -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("przypomnij mi za 15 minut, żeby wyjąć pranie", {"text": "wyjąć pranie", "in_seconds": 900}),
        ("Przypomnij mi za pół godziny o herbacie.", {"text": "o herbacie", "in_seconds": 1800}),
        ("przypomnij mi za godzinę żebym zadzwonił do Łukasza", {"text": "zadzwonił do Łukasza", "in_seconds": 3600}),
        ("przypomnij mi za 1 godzinę i 30 minut: spotkanie", {"text": "spotkanie", "in_seconds": 5400}),
        ("przypomnij mi żeby kupić chleb za dwadzieścia pięć minut", {"text": "kupić chleb", "in_seconds": 1500}),
        ("przypomnij mi o 17:30 żeby wyjść", {"text": "wyjść", "at": "17:30"}),
        ("przypomnij mi jutro o 8 o lekach", {"text": "o lekach", "at": "08:00", "tomorrow": True}),
        ("przypomnij mi za kwadrans", {"text": "Przypomnienie", "in_seconds": 900}),
        ("ustaw timer na 5 minut", {"in_seconds": 300}),
        ("Ustaw minutnik na 1,5 minuty", {"in_seconds": 90}),
        ("ustaw timer na 90 sekund", {"in_seconds": 90}),
        ("nastaw timer na dwie godziny", {"in_seconds": 7200}),
    ],
)
def test_reminder_phrases(command: str, expected: dict[str, Any]) -> None:
    plan = plan_reminder_command(command)
    assert plan is not None
    assert plan.steps[0].tool_args == {"action": "create" if command.lower().startswith("przypomnij") else "set_timer", **expected}


@pytest.mark.parametrize(
    "command", ["przypomnij mi hasło", "ustaw timer", "ustaw głośność na 5", "przypomnij mi o 25:00 o spaniu", "co to timer"]
)
def test_other_phrases_are_not_reminders(command: str) -> None:
    assert plan_reminder_command(command) is None


def test_clock_time_means_its_next_occurrence() -> None:
    now = datetime(2026, 1, 31, 18, 0)
    assert due_time(ReminderArgs(action="create", at="17:30"), now) == datetime(2026, 2, 1, 17, 30)
    assert due_time(ReminderArgs(action="create", at="18:30"), now) == datetime(2026, 1, 31, 18, 30)
    assert due_time(ReminderArgs(action="create", at="18:30", tomorrow=True), now) == datetime(2026, 2, 1, 18, 30)


def test_reminder_fires_once_and_overdue_ones_are_marked_after_restart(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "t.db")
    store.initialize()
    now = [1000.0]
    service = ReminderService(store, clock=lambda: now[0])
    service.create("reminder", "Pierwsze", 1010.0)
    service.create("timer", "Drugie", 5000.0)
    assert service.fire_due() == []
    now[0] = 1010.5
    assert [(item["text"], item["late"]) for item in service.fire_due()] == [("Pierwsze", False)]
    assert service.fire_due() == []
    now[0] = 9000.0
    restarted = ReminderService(store, clock=lambda: now[0])
    assert [(item["text"], item["late"]) for item in restarted.fire_due()] == [("Drugie", True)]
    assert [item["text"] for item in restarted.due()] == ["Pierwsze", "Drugie"]
    assert restarted.dismiss(restarted.due()[0]["id"])
    assert len(restarted.due()) == 1
    with pytest.raises(ValueError):
        service.create("timer", "x", 8999.0)


@pytest.mark.parametrize("voice", [True, False])
def test_timer_end_to_end(rig: Rig, monkeypatch: pytest.MonkeyPatch, voice: bool) -> None:
    spoken: list[str] = []
    engine = rig.app.state.voice_engine
    engine.update_settings(voice_enabled=voice)
    monkeypatch.setattr(engine, "speak", lambda text, **_options: spoken.append(text))
    assert rig.run("przypomnij mi za 1 sekundę, żeby wstać")["status"] == "completed"
    assert rig.run("ustaw timer na 10 minut")["status"] == "completed"
    listed = rig.client.get("/api/v1/reminders", headers=HEADERS).json()
    assert [item["kind"] for item in listed["active"]] == ["reminder", "timer"]
    deadline = time.monotonic() + 4
    while not (due := rig.client.get("/api/v1/reminders", headers=HEADERS).json()["due"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(0.1)
    assert spoken == (["Przypomnienie: wstać"] if voice else [])
    after = rig.client.delete(f"/api/v1/reminders/{due[0]['id']}", headers=HEADERS).json()
    assert (after["due"], len(after["active"])) == ([], 1)
    assert "Timer: 9 min" in rig.run("pokaż timery")["result"]["summary"]
    rig.run("anuluj wszystkie timery")
    assert rig.app.state.reminder_service.active() == []
    assert rig.client.get("/api/v1/reminders").status_code == 401


# -- scenes ----------------------------------------------------------------------------------


def _plan_tools(rig: Rig, command: str) -> list[str]:
    plan = rig.app.state.task_manager.plan_fast_path(command)
    return [step.tool_name for step in plan.steps] if plan else []


def test_default_scenes_run_by_name_and_deleted_ones_stay_deleted(rig: Rig, make_app: Callable[[], Any]) -> None:
    scenes = rig.client.get("/api/v1/scenes", headers=HEADERS).json()["scenes"]
    assert [scene["name"] for scene in scenes] == [
        "Tryb kodowania", "Tryb nauki", "Cisza", "Tryb Programowania", "Tryb Gry", "Tryb Nocny", "Powrót do normy",
    ]  # fmt: skip
    expected = ["windows.launch_app", "windows.audio", "voice.pause_listening"]
    assert _plan_tools(rig, "włącz tryb kodowania") == expected
    assert _plan_tools(rig, "Uruchom scenę Tryb kodowania!") == expected
    assert _plan_tools(rig, "uruchom scenę nieznana") == []
    for scene in scenes:
        assert rig.client.delete(f"/api/v1/scenes/{scene['id']}", headers=HEADERS).status_code == 200
    with TestClient(make_app(), base_url="http://127.0.0.1:8765") as again:
        assert again.get("/api/v1/scenes", headers=HEADERS).json()["scenes"] == []


def test_own_scene_runs_through_the_permission_manager(rig: Rig) -> None:
    steps = [
        {"tool": "computer.media", "args": {"action": "stop"}},
        {"tool": "computer.open_url", "args": {"url": "https://example.com"}},
        {"tool": "voice.pause_listening", "args": {}},
        {"tool": "reminders.manage", "args": {"action": "create", "text": "Przerwa", "in_seconds": 600}},
    ]
    saved = rig.client.post("/api/v1/scenes", json={"name": "Praca", "steps": steps}, headers=HEADERS)
    assert saved.status_code == 201, saved.text
    scene = saved.json()["scenes"][-1]
    started = rig.client.post(f"/api/v1/scenes/{scene['id']}/run", headers=HEADERS).json()["task"]
    done = rig.wait(started["id"], "completed", "failed")
    assert done["status"] == "completed", done["error"]
    assert rig.desktop.urls == ["https://example.com"]
    assert rig.app.state.reminder_service.active()[0]["text"] == "Przerwa"
    assert rig.app.state.voice_engine.get_status()["standby"]["enabled"] is False
    allowed = [e for e in rig.app.state.store.list_security_events(limit=20) if e["decision"] == "allowed"]
    assert {"computer.media", "computer.open_url"} <= {event["tool_name"] for event in allowed}


@pytest.mark.parametrize(
    "step",
    [
        {"tool": "computer.type_text", "args": {"text": "x"}},
        {"tool": "computer.hotkey", "args": {"keys": "ctrl+s"}},
        {"tool": "windows.processes", "args": {"action": "terminate", "process_name": "x"}},
        {"tool": "windows.launch_app", "args": {"app_id": "regedit"}},
        {"tool": "windows.system_controls", "args": {"action": "power_action", "power": "format"}},
        {"tool": "windows.audio", "args": {"action": "set", "volume": 300}},
    ],
)
def test_scene_accepts_only_safe_steps(rig: Rig, step: dict[str, Any]) -> None:
    response = rig.client.post("/api/v1/scenes", json={"name": "Zła", "steps": [step]}, headers=HEADERS)
    assert response.status_code == 422


def test_scene_with_a_risky_address_waits_for_consent(rig: Rig) -> None:
    steps = [{"tool": "computer.open_url", "args": {"url": "http://192.168.0.1"}}]
    saved = rig.client.post("/api/v1/scenes", json={"name": "Ruter", "steps": steps}, headers=HEADERS)
    scene = saved.json()["scenes"][-1]
    started = rig.client.post(f"/api/v1/scenes/{scene['id']}/run", headers=HEADERS).json()["task"]
    waiting = rig.wait(started["id"], "waiting_for_approval", "completed", "failed")
    assert waiting["pending_approval"]["risk_level"] == "R2" and rig.desktop.urls == []
    rig.decide(approved=False)
    assert rig.wait(started["id"], "completed", "failed")["status"] == "failed" and rig.desktop.urls == []


# -- clipboard -------------------------------------------------------------------------------


@pytest.mark.parametrize("approved", [True, False])
def test_clipboard_text_leaves_only_after_consent(rig: Rig, monkeypatch: pytest.MonkeyPatch, approved: bool) -> None:
    sent: list[str] = []
    engine = rig.app.state.ai_engine
    monkeypatch.setattr(engine, "generate_text_sync", lambda _system, text: (sent.append(text), ("Wynik", "m"))[1])
    task = rig.start("popraw tekst ze schowka")
    rig.wait(task["id"], "waiting_for_approval")
    assert sent == []
    approval = rig.decide(approved=approved)
    assert "sk-aaa" not in str(approval)
    done = rig.wait(task["id"], "completed", "failed", "cancelled")
    if approved:
        assert done["result"]["content"] == "Wynik"
        assert sent[0].startswith("Tekst do poprawy")
        assert "sk-aaa" not in sent[0]
    else:
        assert sent == []


# -- conversations ---------------------------------------------------------------------------


def _talk(rig: Rig, question: str, answer: str) -> str:
    """Store one turn the way the engine does, without calling Gemini."""
    engine, store = rig.app.state.ai_engine, rig.app.state.store
    conversation = engine.current_conversation_id()
    engine._build_prompt_messages(question, conversation_id=conversation)
    for role, content in (("user", question), ("assistant", answer)):
        store.add_message(
            message_id=f"{conversation}-{role}-{question}", conversation_id=conversation, role=role, content=content
        )
    return conversation


def test_history_search_open_export_and_delete(rig: Rig, tmp_path: Path) -> None:
    base = "/api/v1/ai/conversations"

    def call(method: str, path: str = "", expected: int = 200) -> dict[str, Any]:
        response = rig.client.request(method, base + path, headers=HEADERS)
        assert response.status_code == expected, response.text
        return response.json()

    first = _talk(rig, "Jak ugotować ŻUREK?", "Zakwas i biała kiełbasa. Klucz: sk-" + "b" * 30)
    assert call("POST")["messages"] == []
    second = _talk(rig, "Napisz pętlę w Pythonie", "for i in range(3): ...")
    assert first != second
    listed = call("GET")
    assert [item["title"] for item in listed["conversations"]] == ["Napisz pętlę w Pythonie", "Jak ugotować ŻUREK?"]
    assert listed["current_id"] == second
    assert [item["id"] for item in call("GET", "?query=żurek")["conversations"]] == [first]
    assert [item["id"] for item in call("GET", "?query=KIEŁBASA")["conversations"]] == [first]
    assert call("GET", "?query=%25")["conversations"] == []

    assert len(call("POST", f"/{first}/open")["messages"]) == 2
    assert len(call("GET", "/current")["messages"]) == 2

    exported = Path(call("POST", f"/{first}/export")["path"])
    text = exported.read_text(encoding="utf-8")
    assert exported.is_relative_to(tmp_path / "ws")
    assert exported.name.endswith("jak-ugotować-żurek.md")
    assert "## Ty" in text and "Zakwas" in text and "sk-bbb" not in text
    assert Path(call("POST", f"/{first}/export")["path"]) != exported

    assert call("DELETE", f"/{first}")["deleted"] is True
    assert call("GET", "/current")["messages"] == []
    assert [item["id"] for item in call("GET")["conversations"]] == [second]
    call("POST", f"/{first}/open", expected=404)
    call("DELETE", "/nieznana", expected=404)


def test_history_pin_and_undo_of_a_deletion(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    from aether.ai import engine

    base = "/api/v1/ai/conversations"

    def call(method: str, path: str = "", expected: int = 200, **body: Any) -> dict[str, Any]:
        response = rig.client.request(method, base + path, headers=HEADERS, json=body or None)
        assert response.status_code == expected, response.text
        return response.json()

    def order() -> list[tuple[str, bool]]:
        return [(item["id"], item["pinned"]) for item in call("GET")["conversations"]]

    first = _talk(rig, "Żurek?", "Zakwas.")
    call("POST")
    second = _talk(rig, "Pętla?", "for i in range(3): ...")
    call("PUT", f"/{first}/pin", pinned=True)
    call("PUT", "/nieznana/pin", expected=404, pinned=True)
    assert order() == [(first, True), (second, False)]

    before = rig.app.state.store.all_messages(first)
    call("DELETE", f"/{first}")
    assert rig.app.state.store.all_messages(first) == []
    call("POST", f"/{first}/restore")
    assert order() == [(first, True), (second, False)]
    assert rig.app.state.store.all_messages(first) == before
    call("POST", f"/{first}/restore", expected=409)

    # Only the latest deletion, and only for a moment.
    call("DELETE", f"/{first}")
    call("DELETE", f"/{second}")
    call("POST", f"/{first}/restore", expected=409)
    monkeypatch.setattr(engine, "UNDO_SECONDS", -1)
    call("POST", f"/{second}/restore", expected=409)
    assert order() == []
