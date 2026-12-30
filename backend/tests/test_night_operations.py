"""Timers and Pomodoro, the vault of notes, briefing, HUD, Audit Center and the bars by the Orb. Everything on fakes."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.computer.backend import AppWindow, Window
from aether.config.secret_scan import looks_like_secret, mask_secrets
from aether.config.settings import load_settings
from aether.core import audit, orbital
from aether.core.briefing import Briefing
from aether.core.hud import Hud, Telemetry
from aether.core.tasks.reminder_commands import plan_reminder_command
from aether.core.timers import Cycle, TimerService, announcement, overdue_report
from aether.core.vault import Vault, guess_kind, plan_vault_command
from aether.database.sqlite_store import SQLiteStore
from aether.tools.models import RiskLevel, ToolExecutionError
from test_computer_control import FakeDesktop, Rig
from test_pc_tools import FakePc

TOKEN = "aether_computer_test_token_0123456789"  # the same as in Rig
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
SECRET = "sk-" + "a1B2" * 10


@pytest.fixture
def store(tmp_path: Path) -> SQLiteStore:
    made = SQLiteStore(tmp_path / "aether.db")
    made.initialize()
    return made


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Rig]:
    monkeypatch.setattr("aether.core.hud._gpu_temperature", lambda: 51)
    monkeypatch.setattr("aether.plugins.host.dev_ports.development_servers", lambda: [{"port": 5173, "process": "node.exe", "pid": 7}])
    app = create_app(
        load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "ws", session_token=TOKEN),
        computer_backend=FakeDesktop(), pc_system=FakePc(tmp_path), task_step_delay_seconds=0.0,
    )  # fmt: skip
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=HEADERS) as client:
        yield Rig(client, app.state.tool_context.computer.backend, app)


# -- timers and Pomodoro ---------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class Timers:
    """A service without its thread; ``tick`` does what the thread would do."""

    def __init__(self, store: SQLiteStore, clock: Clock) -> None:
        self.clock, self.dnd, self.said, self.overdue = clock, False, [], []
        self.service = TimerService(store, clock=clock)
        self.service.on_due = lambda item: self.said.append((announcement(item), self.dnd))
        self.service.on_overdue = lambda items: self.overdue.append(overdue_report(items))
        self.service.read_dnd = lambda: self.dnd
        self.service.set_dnd = lambda enabled: setattr(self, "dnd", enabled)

    def tick(self, seconds: float) -> None:
        self.clock.now += seconds
        self.service.deliver(self.service.fire_due())


def test_a_pause_keeps_the_time_that_is_left_also_after_a_restart(store: SQLiteStore) -> None:
    clock = Clock()
    timers = Timers(store, clock)
    made = timers.service.create("timer", "Nauka", clock.now + 600)
    timers.clock.now += 100
    assert timers.service.pause(made["reminder_id"]) and not timers.service.pause(made["reminder_id"])
    timers.tick(5000)
    assert timers.said == [] and timers.service.active() == []
    again = Timers(store, clock)
    assert [(item["remaining"], item["paused"]) for item in again.service.running()] == [(500, True)]
    assert again.service.resume(made["reminder_id"])
    again.tick(499)
    assert again.said == []
    again.tick(2)
    assert again.said == [("Czas minął. Timer: Nauka.", False)]


def test_pomodoro_goes_through_its_rounds_and_gives_dnd_back(store: SQLiteStore) -> None:
    timers = Timers(store, Clock())
    timers.service.start_pomodoro(Cycle(work_minutes=25, break_minutes=5, rounds=2, dnd=True))
    assert timers.dnd
    with pytest.raises(ValueError, match="już trwa"):
        timers.service.start_pomodoro(Cycle())
    timers.tick(25 * 60 + 1)
    assert timers.said == [("Runda 1 z 2 ukończona. Przerwa: 5 min.", False)], "said when it is allowed to speak"
    assert timers.service.due() == [], "a phase in the middle needs no confirmation"
    timers = Timers(store, timers.clock)  # restart during the break
    timers.tick(5 * 60)
    assert timers.said == [("Koniec przerwy. Runda 2 z 2: 25 min.", False)] and timers.dnd
    timers.tick(25 * 60)
    assert timers.said[-1] == ("Pomodoro ukończone. Rundy: 2.", False) and not timers.dnd
    assert timers.service.running() == [] and len(timers.service.due()) == 1


def test_a_cancelled_pomodoro_restores_only_the_own_dnd(store: SQLiteStore) -> None:
    timers = Timers(store, Clock())
    timers.dnd = True
    timers.service.start_pomodoro(Cycle(dnd=True))
    assert timers.service.cancel() == 1 and timers.dnd, "it was on before"
    timers.dnd = False
    timers.service.start_pomodoro(Cycle(dnd=True))
    assert timers.service.cancel() == 1 and not timers.dnd


def test_terms_missed_while_off_make_one_report(store: SQLiteStore) -> None:
    timers = Timers(store, Clock())
    for name, seconds in (("Nauka", 60), ("Pranie", 120)):
        timers.service.create("timer", name, timers.clock.now + seconds)
    timers.service.start_pomodoro(Cycle(dnd=True))
    timers.tick(24 * 3600)
    assert timers.said == [] and len(timers.overdue) == 1 and not timers.dnd
    assert timers.overdue[0].startswith("Zaległe terminy: 3. Nauka, ") and "Pomodoro" in timers.overdue[0]
    assert timers.service.running() == [], "rounds are not made up for"
    assert overdue_report(timers.service.due(), english=True).startswith("Overdue: 3. ")


@pytest.mark.parametrize(
    ("kind", "text", "polish", "english"),
    [
        ("timer", "Nauka", "Czas minął. Timer: Nauka.", "Time elapsed. Timer: Nauka."),
        ("timer", "Czas minął", "Czas minął.", "Time elapsed."),
        ("reminder", "leki", "Przypomnienie: leki", "Reminder: leki"),
    ],
)
def test_reports_when_time_is_up(kind: str, text: str, polish: str, english: str) -> None:
    item = {"kind": kind, "text": text}
    assert (announcement(item), announcement(item, english=True)) == (polish, english)


@pytest.mark.parametrize(
    ("command", "args"),
    [
        ("ustaw timer na 25m: nauka", {"action": "set_timer", "in_seconds": 1500, "text": "nauka"}),
        ("Ustaw timer na 10 minut.", {"action": "set_timer", "in_seconds": 600}),
        ("set a timer for 10 minutes called Study", {"action": "set_timer", "in_seconds": 600, "text": "Study"}),
        ("ile zostało czasu?", {"action": "list"}),
        ("how much time is left", {"action": "list"}),
        ("włącz pomodoro", {"action": "pomodoro"}),
        ("pomodoro 50/10 dnd", {"action": "pomodoro", "work_minutes": 50, "break_minutes": 10, "dnd": True}),
        ("wstrzymaj timer", {"action": "pause"}),
        ("anuluj timer nauka", {"action": "cancel", "text": "nauka"}),
        ("remind me to call mum at 17:30", {"action": "create", "text": "call mum", "at": "17:30"}),
    ],
)
def test_timer_phrases_need_no_ai(command: str, args: dict[str, Any]) -> None:
    plan = plan_reminder_command(command)
    assert plan is not None and plan.steps[0].tool_name == "reminders.manage" and plan.steps[0].tool_args == args


def test_timers_through_the_application(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    spoken: list[str] = []
    voice, service = rig.app.state.voice_engine, rig.app.state.reminder_service
    voice.update_settings(voice_enabled=True)
    monkeypatch.setattr(voice, "speak", lambda text, **_options: spoken.append(text))
    set_task = rig.run("ustaw timer na 25m: nauka")
    timer_id = service.active()[0]["id"]
    assert set_task["orbital_widget"] == {"kind": "timer", "timer_id": timer_id}
    assert set_task["result"]["summary"].endswith("nauka: 25 min 0 s.") or "nauka" in set_task["result"]["summary"]
    listed = rig.client.post(f"/api/v1/reminders/{timer_id}/pause").json()
    assert (listed["active"], listed["paused"][0]["id"]) == ([], timer_id)
    assert rig.client.post(f"/api/v1/reminders/{timer_id}/pause").status_code == 404
    assert rig.client.post(f"/api/v1/reminders/{timer_id}/resume").json()["active"][0]["total_seconds"] == 1500
    levels = {
        action: rig.app.state.tool_registry.validate_and_assess("reminders.manage", {"action": action}, rig.app.state.tool_context)[2]
        for action in ("list", "cancel", "pomodoro")
    }
    assert [scope.effective_risk_level for scope in levels.values()] == [RiskLevel.R0, RiskLevel.R1, RiskLevel.R1]
    # In "Do not disturb" there is only an entry in the Activity Center.
    rig.client.put("/api/v1/notifications/dnd", json={"enabled": True})
    service.on_due({**service.active()[0], "late": False})
    assert spoken == [] and rig.client.get("/api/v1/notifications").json()["items"][0]["text"] == "Czas minął. Timer: nauka."
    rig.client.put("/api/v1/notifications/dnd", json={"enabled": False})
    service.on_due({**service.active()[0], "late": False})
    assert spoken == ["Czas minął. Timer: nauka."]


# -- vault -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "gone", "kept"),
    [
        (f"klucz API: {SECRET}", SECRET, "klucz API"),
        ("hasło: Kwiatek123! do routera", "Kwiatek123!", "do routera"),
        ("postgres://admin:tajne99@localhost/db", "tajne99", "localhost/db"),
        ("karta 4242 4242 4242 4242 ważna", "4242 4242", "ważna"),
        ("-----BEGIN PRIVATE KEY-----\nabc\ndef\n-----END PRIVATE KEY-----\nkoniec", "abc", "koniec"),
    ],
)
def test_secrets_are_masked_and_the_rest_of_the_note_stays(text: str, gone: str, kept: str) -> None:
    masked, count = mask_secrets(text)
    assert gone not in masked and kept in masked and count >= 1 and looks_like_secret(text)


@pytest.mark.parametrize("text", ["docker compose up -d", "zobacz https://github.com/a/b/commit/0123456789abcdef0123456789abcdef01234567"])
def test_ordinary_notes_are_left_alone(text: str) -> None:
    assert mask_secrets(text) == (text, 0)


def test_vault_finds_notes_by_beginnings_of_words_and_without_accents(store: SQLiteStore) -> None:
    vault = Vault(store)
    vault.save("ffmpeg -i wejście.mp4 -crf 23 wyjście.mp4", "Kompresja wideo", "ffmpeg media")
    vault.save("Przepis na żurek z białą kiełbasą", tags="kuchnia")
    vault.save("W żurku ważny jest zakwas, a ffmpeg nie pomoże", "Zakwas")
    assert [note["title"] for note in vault.search("zurek")] == ["Przepis na żurek z białą kiełbasą"]
    assert [note["title"] for note in vault.search("ffmpeg")] == ["Kompresja wideo", "Zakwas"], "title and tags weigh more"
    assert vault.search('" OR 1=1 --') == [] and vault.search("  ") == []
    assert [note["title"] for note in vault.list(tag="kuchnia")] == ["Przepis na żurek z białą kiełbasą"]


def test_vault_changes_pins_and_deletes_together_with_the_index(store: SQLiteStore) -> None:
    vault = Vault(store)
    first = vault.save("- [ ] mleko\n- [x] chleb", "Zakupy")["note"]
    assert first["kind"] == "checklist" and guess_kind("def f():\n    return 1") == "snippet"
    vault.save("druga")
    changed = vault.save("- [x] mleko", "Zakupy", pinned=True, note_id=first["id"])["note"]
    assert changed["pinned"] and vault.list()[0]["id"] == first["id"]
    assert vault.search("chleb") == [] and len(vault.search("mleko")) == 1
    assert vault.delete(first["id"]) and vault.search("mleko") == [] and not vault.delete(first["id"])
    with pytest.raises(ToolExecutionError):
        vault.save("x", note_id=999)


def test_a_secret_never_reaches_the_database(rig: Rig, tmp_path: Path) -> None:
    saved = rig.client.post("/api/v1/vault", json={"content": f"token={SECRET}\nserwer testowy"}).json()["result"]
    assert saved["masked"] == 1 and "zamaskowane miejsca: 1" in saved["summary"]
    done = rig.run(f"zapisz w skarbcu: klucz api: {SECRET} do testów")
    assert done["status"] == "completed", done["error"]
    assert "do testów" in rig.app.state.vault.list()[0]["content"]
    files = list((tmp_path / "data").rglob("*.db*"))
    assert files and not any(SECRET.encode() in path.read_bytes() for path in files)


def test_vault_tools_keep_their_risk_levels(rig: Rig, tmp_path: Path) -> None:
    levels = {tool: rig.app.state.tool_registry.get(f"vault.{tool}").risk_level for tool in ("save", "search", "list", "delete", "export_markdown")}
    assert levels == {"save": RiskLevel.R1, "search": RiskLevel.R0, "list": RiskLevel.R0, "delete": RiskLevel.R2, "export_markdown": RiskLevel.R1}
    note = rig.client.post("/api/v1/vault", json={"content": "docker ps", "tags": "docker"}).json()["result"]["note"]
    found = rig.run("szukaj w skarbcu docker")
    assert found["result"]["notes"][0]["id"] == note["id"]
    task = rig.client.delete(f"/api/v1/vault/{note['id']}").json()["task"]
    waiting = rig.wait(task["id"], "waiting_for_approval")
    assert rig.app.state.vault.get(note["id"]) is not None, "nothing is deleted before consent"
    rig.client.post(f"/api/v1/permissions/approvals/{waiting['pending_approval']['id']}/decide", json={"approved": True, "decision": "approve"})
    rig.wait(task["id"], "completed", "failed")
    assert rig.app.state.vault.get(note["id"]) is None


def test_export_writes_a_new_file_in_a_user_folder(rig: Rig, tmp_path: Path) -> None:
    assert rig.client.post("/api/v1/vault/export", json={}).status_code == 422, "nothing to export"
    rig.client.post("/api/v1/vault", json={"content": "echo ```x```\n", "kind": "snippet", "title": "Kod"})
    result = rig.client.post("/api/v1/vault/export", json={"folder": "Pulpit"}).json()["result"]
    path = Path(result["path"])
    assert path.is_relative_to(tmp_path) and "## Kod" in path.read_text(encoding="utf-8")
    assert "````" in path.read_text(encoding="utf-8"), "the fence is longer than the one inside"
    assert rig.client.post("/api/v1/vault/export", json={"folder": "C:/Windows"}).status_code == 422


def test_vault_phrases() -> None:
    plan = plan_vault_command(f"zapisz w skarbcu: Hasło: {SECRET}")
    assert plan is not None and SECRET not in json.dumps(plan.steps[0].tool_args)
    assert plan_vault_command("search my vault for Regex").steps[0].tool_args == {"query": "Regex"}  # type: ignore[union-attr]
    assert plan_vault_command("pokaż skarbiec").steps[0].tool_name == "vault.list"  # type: ignore[union-attr]
    assert plan_vault_command("co to jest skarbiec") is None


# -- briefing and HUD ------------------------------------------------------------------------


def _briefing(**changes: Any) -> Briefing:
    readers: dict[str, Any] = {
        "load": lambda: {"cpu_percent": 12.0, "ram_percent": 45.0, "gpu_temperature_c": 51, "disk_free_gb": 120.4},
        "timers": lambda: [{"text": "Nauka", "remaining": 600.0}], "microphone": lambda: {"muted": True},
        "ports": lambda: [{"port": 5173, "process": "node.exe"}], "git": lambda: {"branch": "main", "changes": 3},
    }  # fmt: skip
    return Briefing(**{**readers, **changes})


def test_briefing_reads_everything_at_once_and_speaks_two_sentences() -> None:
    def slow(value: Any) -> Any:
        return lambda: (time.sleep(0.2), value)[1]

    started = time.monotonic()
    report = _briefing(timers=slow([]), microphone=slow({"muted": False}), git=slow({"branch": "x", "changes": 0})).build()
    assert time.monotonic() - started < 0.55, "readers run in parallel"
    assert report["spoken"] == "Status systemu: procesor 12%, pamięć 45%, GPU 51°C. Aktywne timery: 0, wolne miejsce: 120 GB."
    assert [section["title"] for section in report["sections"]] == [
        "System", "Dysk systemowy", "Timery i przypomnienia", "Mikrofon", "Porty programistyczne", "Repozytorium",
    ]  # fmt: skip
    english = _briefing(language=lambda: "en").build()
    assert english["spoken"].startswith("System status: processor 12%") and "branch main, changed files: 3" in english["content"]


def test_briefing_names_missing_data_instead_of_guessing() -> None:
    def broken() -> Any:
        raise OSError("no git")

    report = _briefing(git=broken, load=broken).build()
    assert report["sections"][0]["text"] == report["sections"][-1]["text"] == "brak danych"
    late = _briefing(git=lambda: time.sleep(0.4), wait_seconds=0.1).build()
    assert late["sections"][-1]["text"] == "brak danych" and late["sections"][3]["text"] == "wyciszony"


def test_briefing_command_and_its_bar(rig: Rig) -> None:
    done = rig.run("zrób briefing")
    assert done["status"] == "completed" and done["orbital_widget"]["kind"] == "telemetry"
    assert "5173 node.exe" in done["result"]["content"]


def test_hud_reads_only_when_asked(rig: Rig) -> None:
    first = rig.client.get("/api/v1/system/hud").json()
    assert set(first) == {"at", "load", "processes", "ports", "microphone", "timers"}
    assert first["load"]["gpu_temperature_c"] == 51 and len(first["processes"]) <= 5
    assert first["ports"] == [{"port": 5173, "process": "node.exe", "pid": 7}]
    assert TestClient(rig.app, base_url="http://127.0.0.1:8765").get("/api/v1/system/hud").status_code == 401


def test_telemetry_compares_with_the_previous_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    times = iter([(1000.0, 500.0), (1000.0, 500.0), (2000.0, 750.0), (2000.01, 750.0)])
    monkeypatch.setattr(Telemetry, "_cpu_times", staticmethod(lambda: next(times)))
    monkeypatch.setattr("aether.core.hud._gpu_temperature", lambda: None)
    telemetry = Telemetry()
    assert telemetry.load()["cpu_percent"] is None, "nothing to compare with yet"
    assert telemetry.load()["cpu_percent"] == 75.0
    assert telemetry.load()["cpu_percent"] == 75.0, "too short a span keeps the last value"


def test_hud_asks_for_ports_rarely() -> None:
    asked, now = [], [0.0]
    hud = Hud(Telemetry(), ports=lambda: asked.append(1) or [], microphone=dict, timers=list, clock=lambda: now[0])
    monotonic = [hud._ports.get() for _ in range(5)]
    now[0] = 10.0
    hud._ports.get()
    assert monotonic == [[]] * 5 and len(asked) == 2


# -- Audit Center ----------------------------------------------------------------------------


def test_audit_filters_by_risk_and_counts_without_showing_secrets(rig: Rig) -> None:
    store = rig.app.state.store
    store.record_security_event(decision="blocked_r4", reason=f"Próba z token={SECRET}", tool_name="windows.dev_ops", risk_level="R4")
    rig.client.post("/api/v1/vault", json={"content": f"token={SECRET}"})
    rig.run("zrób briefing")
    found = rig.client.get("/api/v1/system/audit").json()
    assert found["blocked_r4"] == 1 and found["levels"]["R4"] == 1 and found["levels"]["R0"] >= 1
    assert found["masked_secrets"] >= 1 and SECRET not in json.dumps(found)
    assert [event["id"] for event in found["events"]] == sorted((event["id"] for event in found["events"]), reverse=True)
    only = rig.client.get("/api/v1/system/audit?risk=R4").json()["events"]
    assert [event["tool_name"] for event in only] == ["windows.dev_ops"]
    assert rig.client.get("/api/v1/system/audit?risk=R9").status_code == 422


def test_window_layout_can_be_undone_once(rig: Rig) -> None:
    assert rig.client.get("/api/v1/system/audit").json()["undo"] == []
    assert rig.client.post("/api/v1/system/audit/undo", json={"id": "layout"}).status_code == 422
    service, desktop, placed = rig.app.state.workspace_service, rig.desktop, []
    windows = [AppWindow(Window(31, "Plan.txt - Notatnik", "notepad.exe", rect=(10, 20, 300, 400)), "normal")]
    desktop.app_windows = lambda: windows
    desktop.place = lambda hwnd, rect, state: placed.append((hwnd, tuple(rect), state))
    service.remember()
    windows[0] = AppWindow(Window(31, "Plan.txt - Notatnik", "notepad.exe", rect=(0, 0, 960, 1040)), "normal")
    assert rig.client.get("/api/v1/system/audit").json()["undo"] == [{"id": "layout", "risk": "R1", "target": "1"}]
    result = rig.client.post("/api/v1/system/audit/undo", json={"id": "layout"}).json()["result"]
    assert placed == [(31, (10, 20, 300, 400), "normal")] and "Okna na dawnych miejscach: 1" in result["summary"]
    assert any(event["tool_name"] == "windows.workspaces" and event["risk_level"] == "R1" for event in audit.events(rig.app.state.store))
    assert rig.client.post("/api/v1/system/audit/undo", json={"id": "layout"}).status_code == 422


def test_undoing_moved_files_still_needs_consent(rig: Rig, tmp_path: Path) -> None:
    class Organizer:
        undone = False

        def undo(self, _ref: str) -> dict[str, int]:
            self.undone = True
            return {"moved": 2}

    organizer = Organizer()
    rig.app.state.tool_context.pc.hold("undo", "", (str(tmp_path / "Pobrane"), organizer, "ref"))
    assert rig.client.get("/api/v1/system/audit").json()["undo"] == [{"id": "files", "risk": "R2", "target": "Pobrane"}]
    task = rig.client.post("/api/v1/system/audit/undo", json={"id": "files"}).json()["task"]
    waiting = rig.wait(task["id"], "waiting_for_approval")
    assert waiting["pending_approval"]["risk_level"] == "R2" and not organizer.undone


# -- bars by the Orb -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tool", "args", "output", "kind"),
    [
        ("windows.hardware_net", {"action": "top_processes"}, {"done": True}, "telemetry"),
        ("system.briefing", {}, {"telemetry": {"cpu_percent": 5}}, "telemetry"),
        ("windows.audio", {"action": "set"}, {"supported": True, "volume": 40, "muted": False}, "audio"),
        ("windows.audio_mixer", {"action": "set_app_volume"}, {"program": "spotify", "volume": 40}, "audio"),
        ("computer.media", {"action": "next"}, {"done": True}, "media"),
        ("reminders.manage", {"action": "set_timer"}, {"timer_id": "x"}, "timer"),
        ("reminders.manage", {"action": "cancel"}, {"done": True}, None),
        ("windows.audio", {"action": "set"}, {"supported": False}, None),
        ("vault.search", {"query": "x"}, {"notes": []}, None),
        ("computer.open_url", {"url": "https://example.com"}, {"done": True}, None),
        ("windows.hardware_net", {"action": "network_status"}, {"done": True}, None),
        ("windows.audio", {"action": "set"}, {"dry_run": True, "volume": 1}, None),
    ],
)
def test_only_measurable_results_have_a_bar(tool: str, args: dict[str, Any], output: dict[str, Any], kind: str | None) -> None:
    found = orbital.widget_for(tool, args, output)
    assert (found and found["kind"]) == kind


def test_progress_bar_names_the_current_step() -> None:
    steps = [
        {"title": "Głośność", "status": "completed", "tool_name": "windows.audio"},
        {"title": "Uruchomienie: code", "status": "running", "tool_name": "windows.launch_app"},
        {"title": "Układ", "status": "pending", "tool_name": "workspace.restore"},
    ]
    assert orbital.for_task({"status": "running", "steps": steps}) == {
        "kind": "task_progress", "label": "Uruchomienie: code", "step": 2, "total": 3,
    }  # fmt: skip
    assert orbital.for_task({"status": "running", "steps": steps[1:2]}) is None, "one quick step needs no bar"
    assert orbital.for_task({"status": "waiting_for_approval", "steps": steps}) is None
    assert orbital.for_task({"status": "failed", "steps": steps}) is None and orbital.for_task(None) is None


def test_the_slider_uses_the_mixer_tools(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[dict[str, Any]] = []

    class Adapter:
        platform_name = "fake"

        def audio_control(self, **wanted: Any) -> dict[str, Any]:
            asked.append(wanted)
            return {"supported": True, "platform": "fake", "volume": wanted.get("volume") or 60, "muted": wanted["action"] == "mute", "app_name": None}

    monkeypatch.setattr("aether.api.operations.resolve_platform_adapter", lambda _ctx: Adapter())
    monkeypatch.setattr("aether.tools.deep_windows.resolve_platform_adapter", lambda _ctx: Adapter())
    assert rig.client.get("/api/v1/orbital/audio").json() == {"volume": 60, "muted": False, "microphone_muted": False}
    assert rig.client.post("/api/v1/orbital/audio", json={"volume": 40}).json()["result"]["volume"] == 40
    assert asked[-1]["action"] == "set" and asked[-1]["volume"] == 40
    assert rig.client.post("/api/v1/orbital/audio", json={"muted": True}).json()["result"]["muted"] is True
    assert rig.client.post("/api/v1/orbital/audio", json={"volume": 40, "muted": True}).status_code == 422
    assert rig.client.get("/api/v1/orbital/telemetry").json()["gpu_temperature_c"] == 51


def test_context_bars_are_on_by_default_and_kept(rig: Rig) -> None:
    assert rig.client.get("/api/v1/system/desktop-settings").json()["orb_context_bars_enabled"] is True
    rig.client.post("/api/v1/system/desktop-settings", json={"orb_context_bars_enabled": False})
    assert rig.client.get("/api/v1/system/desktop-settings").json()["orb_context_bars_enabled"] is False


def test_only_development_servers_are_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    from aether.plugins.host import dev_ports

    names = ["node.exe", "python3.13.exe", "OneDrive.Sync.Service.exe", "SteelSeriesGG.exe", "postgres.exe", None]
    rows = [{"port": 3000 + at, "process": name, "pid": at, "protected": None} for at, name in enumerate(names)]
    monkeypatch.setattr(dev_ports, "list_ports", lambda: {"ports": rows})
    assert [row["process"] for row in dev_ports.development_servers()] == ["node.exe", "python3.13.exe", "postgres.exe"]
