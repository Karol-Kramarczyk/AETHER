"""Routines, the extended brief and the greeting."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core import routines as module
from aether.core.routines import ClockSchedule, IntervalSchedule, RoutineInput, RoutineService, next_run
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import ToolExecutionError

TOKEN = "aether_routines_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
MONDAY = datetime(2026, 12, 28, 7, 0)
BRIEF = {"summary": "Wszystko.", "spoken": "Dzień.", "content": "**Dzień:** ok"}


def test_next_run_of_each_kind() -> None:
    daily = ClockSchedule(kind="daily", time="08:30")
    assert next_run(daily, MONDAY) == datetime(2026, 12, 28, 8, 30)
    assert next_run(daily, datetime(2026, 12, 28, 8, 30)) == datetime(2026, 12, 29, 8, 30)
    weekend = ClockSchedule(kind="weekly", time="06:00", days=[6, 5, 5])
    assert next_run(weekend, MONDAY) == datetime(2027, 1, 2, 6, 0)
    assert next_run(IntervalSchedule(kind="interval", hours=3), MONDAY) == datetime(2026, 12, 28, 10, 0)


class Rig:
    def __init__(self, path: Path) -> None:
        self.now, self.dnd = MONDAY.timestamp(), False
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.told: list[str] = []
        self.said: list[str] = []
        self.result: Any = BRIEF
        self.store = SQLiteStore(path)
        self.store.initialize()
        self.service = RoutineService(
            self.store, run_tool=self._run, quiet=lambda: self.dnd, notify=self.told.append, speak=self.said.append,
            clock=lambda: self.now,
        )  # fmt: skip

    def _run(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((tool, args))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def add(self, action: str = "daily_brief", **changes: Any) -> dict[str, Any]:
        values = {"name": "Rano", "action": action, "schedule": {"kind": "daily", "time": "08:00"}} | changes
        return self.service.create(RoutineInput.model_validate(values))


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path / "t.db")


def test_due_routine_runs_once_shows_one_pill_and_speaks_only_when_asked(rig: Rig) -> None:
    quiet, loud = rig.add(), rig.add(speak=True)
    rig.service.run_due()
    assert not rig.calls
    rig.now += 3600
    rig.service.run_due()
    rig.service.run_due()
    assert rig.calls == [("system.brief", {})] * 2
    assert [alert["text"] for alert in rig.service.alerts()] == ["Twój Dzień gotowy"] * 2
    assert rig.said == ["Dzień."]
    assert rig.service.get(quiet["id"])["last_result"]["content"] == "**Dzień:** ok"
    assert datetime.fromtimestamp(rig.service.get(loud["id"])["next_run_at"]) == datetime(2026, 12, 29, 8, 0)
    for alert in rig.service.alerts():
        rig.service.dismiss(alert["id"])
    assert rig.service.alerts() == []


def test_do_not_disturb_keeps_the_result_but_never_speaks(rig: Rig) -> None:
    item = rig.add(speak=True)
    rig.now, rig.dnd = rig.now + 3600, True
    rig.service.run_due()
    assert rig.service.get(item["id"])["last_result"]["ok"]
    assert rig.said == []


def test_paused_and_missed_routines_do_not_run(rig: Rig) -> None:
    paused, missed = rig.add(), rig.add()
    rig.service.pause(paused["id"])
    rig.now += 26 * 3600  # the computer was off on Monday
    rig.service.run_due()
    assert not rig.calls
    assert datetime.fromtimestamp(rig.service.get(missed["id"])["next_run_at"]) == datetime(2026, 12, 30, 8, 0)
    resumed = rig.service.resume(paused["id"])
    assert resumed["enabled"] and resumed["next_run_at"] > rig.now


def test_nudges_stay_silent_when_there_is_nothing_to_do(rig: Rig) -> None:
    rig.add("flashcard_nudge")
    rig.result = {"due": 0, "summary": "Do powtórki: 0."}
    rig.now += 3600
    rig.service.run_due()
    assert rig.calls and rig.service.alerts() == [] and rig.told == []
    rig.add("habit_reminder", schedule={"kind": "interval", "hours": 1})
    rig.result = {"summary": "x", "habits": [{"name": "Woda", "done_today": False}, {"name": "Ruch", "done_today": True}]}
    rig.now += 3600
    rig.service.run_due()
    assert rig.told == ["Nawyki na dziś: Woda"]


def test_failure_is_told_and_names_the_plugin(rig: Rig) -> None:
    item = rig.add("habit_reminder")
    rig.result = ToolExecutionError("Nieznane narzędzie.")
    done = rig.service.run(item["id"])
    assert done["last_result"]["ok"] is False
    assert "habit-streak" in done["last_result"]["content"]


def test_greeting_is_off_by_default_and_said_once_a_day(rig: Rig) -> None:
    greet = lambda: rig.service.greet(lambda: "Fiszki: 3.")  # noqa: E731
    assert greet() is None
    rig.service.set_greeting(True)
    rig.dnd = True
    assert greet() is None
    rig.dnd = False
    assert greet() == "Dzień dobry. Fiszki: 3."
    assert greet() is None
    rig.now += 36 * 3600
    assert greet().startswith("Dobry wieczór.")
    assert len(rig.said) == 2


def test_damaged_settings_do_not_break_the_service(rig: Rig) -> None:
    rig.store.set_setting(module.SETTING_ITEMS, '[{"id": 1}]')
    assert rig.service.list() == []
    rig.service.run_due()


# -- API -------------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("x", request=request)

    app = create_app(
        load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "ws", session_token=TOKEN),
        tts_transport=httpx.MockTransport(refuse), local_model_transport=httpx.MockTransport(refuse),
    )  # fmt: skip
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=HEADERS) as client:
        yield client


URL = "/api/v1/routines"
NEW = {"name": " Poranek ", "action": "daily_brief", "schedule": {"kind": "weekly", "time": "07:15", "days": [0, 4]}}


def test_crud_pause_and_run_now(client: TestClient) -> None:
    assert client.get(URL, headers={"Authorization": ""}).status_code == 401
    created = client.post(URL, json=NEW)
    assert created.status_code == 201
    item = created.json()["routines"][0]
    path = f"{URL}/{item['id']}"
    assert item["name"] == "Poranek" and item["enabled"]
    for method in ("PATCH", "PUT"):  # the shell forwards only PUT
        changed = client.request(method, path, json={"name": method}).json()["routines"][0]
        assert (changed["name"], changed["schedule"]) == (method, item["schedule"])
    assert client.patch(path, json={"schedule": {"kind": "weekly", "time": "07:15", "days": []}}).status_code == 422
    assert client.post(f"{path}/pause").json()["routines"][0]["enabled"] is False
    assert client.post(f"{path}/resume").json()["routines"][0]["enabled"] is True
    result = client.post(f"{path}/run-now").json()["routines"][0]["last_result"]
    assert result["ok"] and "XTTS: wyłączony" in result["content"] and "Ollama: wyłączona" in result["content"]
    assert client.get("/api/v1/reminders").json()["alerts"] == []  # the user is looking at the result already
    assert client.delete(path).json()["routines"] == []
    restored = client.post(f"{path}/restore").json()["routines"][0]
    assert restored["id"] == item["id"] and restored["last_result"] == result
    assert client.post(f"{path}/restore").status_code == 409
    client.delete(path)
    assert client.delete(path).status_code == client.post(f"{path}/run-now").status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"action": "computer.type_text"}, {"schedule": {"kind": "daily", "time": "24:00"}}, {"tool": "x"},
        {"schedule": {"kind": "interval", "hours": 0}}, {"schedule": {"kind": "weekly", "time": "08:00", "days": [7]}},
        {"name": "  "},
    ],
)  # fmt: skip
def test_only_the_four_safe_actions_and_real_times_are_accepted(client: TestClient, change: dict[str, Any]) -> None:
    assert client.post(URL, json=NEW | change).status_code == 422


def test_every_action_is_at_most_r1_and_never_asks_for_consent(client: TestClient) -> None:
    state = client.app.state
    for plugin in ("habit-streak", "flashcard-deck"):
        for step in ("validate", "test", "accept", "enable"):
            assert client.post(f"/api/v1/plugins/{plugin}/{step}").status_code == 200, plugin
    for tool, args, _title, _plugin in module.ACTIONS.values():
        spec, _parsed, scope = state.tool_registry.validate_and_assess(tool, args, state.tool_context)
        assert spec.risk_level.value in {"R0", "R1"} and not scope.require_explicit_approval
    # A tool that needs consent is refused instead of waiting for it.
    with pytest.raises(ToolExecutionError, match="zgody"):
        state.routines._run_tool("notes.delete", {"filename": "x.txt"})


def test_brief_names_habits_cards_and_the_latest_note(client: TestClient, tmp_path: Path) -> None:
    state = client.app.state
    for plugin in ("habit-streak", "flashcard-deck", "focus-tracker"):
        for step in ("validate", "test", "accept", "enable"):
            client.post(f"/api/v1/plugins/{plugin}/{step}")
    state.host_services.habits.add("Czytanie")
    state.host_services.cards.save("Fizyka", "F=?", "ma")
    state.host_services.focus.start(25, "Matura")
    notes = state.tool_context.workspace_notes_dir
    notes.mkdir(exist_ok=True)
    (notes / "plan.md").write_text("# Powtórzyć optykę\nreszta", encoding="utf-8")
    brief = state.brief.build()
    for text in ("Zostało: Czytanie", "Do powtórki: 1", "Trwa sesja „Matura”", "Ostatnia: plan. Powtórzyć optykę"):
        assert text in brief["content"]
    assert "XTTS" not in brief["spoken"] and "Czytanie" in brief["spoken"]
    (notes / "sekret.txt").write_text("hasło: Tajne12345!", encoding="utf-8")
    future = time.time() + 60
    os.utime(notes / "sekret.txt", (future, future))
    assert "Tajne" not in state.brief.build()["content"]
    assert state.brief.greeting_details() == "Aktywne timery i przypomnienia: 1. Fiszki do powtórki: 1."
