"""The built-in plugins: lifecycle, sandbox, permissions, host services and network guards."""

from __future__ import annotations

import ast
import json
import os
import re
import runpy
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import default_project_root, load_settings
from aether.core.reminders import ReminderService
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import HostServices, SentinelConfig, dev_ports, git_pulse, sentinel
from aether.plugins.host.cube import average, show
from aether.plugins.host.focus import FocusService
from aether.plugins.host.netguard import client, fetch_public, lan_address_problem, public_url_problem
from aether.plugins.host.rss import parse_feed
from aether.plugins.host_api import HOST_SERVICES
from aether.plugins.models import PluginTestReport
from aether.plugins.validator import validate_plugin_directory
from aether.tools.models import RiskLevel, ToolExecutionError
from test_computer_control import FakeDesktop, Rig

ROOT = default_project_root()
TOKEN = "aether_computer_test_token_0123456789"
RISKS = {
    "git-pulse": "R0", "dev-ports": "R0", "text-dev-toolkit": "R0", "unit-color-calc": "R0", "weather-openmeteo": "R1",
    "system-sentinel": "R0", "notes-quickpad": "R0", "focus-tracker": "R0", "metronome-studio": "R0",
    "klipper-monitor": "R1", "speed-scramble": "R0", "rss-digest": "R1",
    "net-pulse": "R0", "sqlite-inspector": "R0", "file-organizer": "R0", "qr-barcode-lab": "R0", "music-chord-lab": "R0",
    "gcode-inspector": "R0", "flashcard-deck": "R0", "http-scratchpad": "R0", "habit-streak": "R0",
    "regex-log-tailer": "R0", "cron-date-lab": "R0", "markdown-studio": "R0",
    "duplicate-finder": "R0", "study-pdf": "R0", "git-scribe": "R0",
}  # fmt: skip


class Web:
    """Answers instead of the internet and remembers every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answer: Callable[[httpx.Request], httpx.Response] = lambda _request: httpx.Response(404)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answer(request)


class Hub(Rig):
    web: Web

    def enable(self, *ids: str) -> None:
        for plugin_id in ids:
            for step in ("validate", "test", "accept", "enable"):
                response = self.client.post(f"/api/v1/plugins/{plugin_id}/{step}", headers=self.headers)
                assert response.status_code == 200, response.text
                assert response.json()["last_error"] is None

    headers = {"Authorization": f"Bearer {TOKEN}"}

    def run(self, plugin_id: str, tool: str, /, expected: int = 200, **args: Any) -> dict[str, Any]:
        response = self.client.post(
            f"/api/v1/plugins/{plugin_id}/run", headers=self.headers, json={"tool": tool, "args": args}
        )
        assert response.status_code == expected, response.text
        body = response.json()
        return body.get("result", body)

    def configure(self, plugin_id: str, expected: int = 200, **values: Any) -> dict[str, Any]:
        response = self.client.put(f"/api/v1/plugins/{plugin_id}/config", headers=self.headers, json=values)
        assert response.status_code == expected, response.text
        return response.json()


@pytest.fixture
def hub(tmp_path: Path) -> Iterator[Hub]:
    web = Web()
    app = create_app(
        load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "ws", session_token=TOKEN),
        computer_backend=FakeDesktop(),
        plugins_dir=ROOT / "plugins",
        plugin_transport=httpx.MockTransport(web),
        browser_dns_resolver=lambda host: ["10.0.0.5"] if host.startswith("wewnetrzny") else ["93.184.216.34"],
        task_step_delay_seconds=0.0,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as http:
        rig = Hub(http, app.state.tool_context.computer.backend, app)
        rig.web = web
        yield rig


@pytest.fixture
def quick(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> Hub:
    """Skips the isolated smoke tests, which have a test of their own."""
    monkeypatch.setattr(
        "aether.plugins.manager.run_isolated_tests",
        lambda _dir, _manifest, sha: PluginTestReport(passed=True, ran_at="", sha256=sha, duration_ms=0),
    )
    return hub


@pytest.fixture
def host(tmp_path: Path) -> HostServices:
    store = SQLiteStore(tmp_path / "host.db")
    store.initialize()
    return HostServices(
        store, reminders=ReminderService(store), export_dir=tmp_path / "ws", generate_text=lambda _s, text: (text, "m")
    )


# -- catalog and lifecycle -------------------------------------------------------------------


def test_all_plugins_are_off_until_the_user_enables_them(hub: Hub) -> None:
    listed = {item["id"]: item for item in hub.client.get("/api/v1/plugins", headers=hub.headers).json()["plugins"]}
    assert set(RISKS) <= set(listed)
    for plugin_id, risk in RISKS.items():
        record = listed[plugin_id]
        assert (record["status"], record["accepted"], record["enabled"]) == ("disabled", False, False)
        assert record["risk_level"] == risk and record["category"] and record["icon"]
        assert record["permissions"]["filesystem"] == {"read": [], "write": []}
    assert not [name for name in hub.app.state.tool_registry._tools if name.startswith("plugin.")]
    assert hub.run("text-dev-toolkit", "sha256", 404, text="abc")["detail"] == "Najpierw włącz tę wtyczkę."


@pytest.mark.parametrize("plugin_id", RISKS)
def test_plugin_passes_validation_and_isolated_tests(hub: Hub, plugin_id: str) -> None:
    hub.enable(plugin_id)
    entry = ROOT / "plugins" / plugin_id
    sys.path.insert(0, str(ROOT / "packages" / "plugin-sdk"))
    try:
        built = runpy.run_path(str(entry / "plugin.py"))["plugin"].build_manifest()
    finally:
        sys.path.pop(0)
    assert built == json.loads((entry / "manifest.json").read_text(encoding="utf-8")), "uruchom build_plugin_manifests.py"
    registered = {name for name in hub.app.state.tool_registry._tools if name.startswith(f"plugin.{plugin_id}.")}
    assert len(registered) == len(built["tools"])
    hub.client.post(f"/api/v1/plugins/{plugin_id}/disable", headers=hub.headers)
    assert not [name for name in hub.app.state.tool_registry._tools if name.startswith(f"plugin.{plugin_id}.")]


def test_only_the_owner_gets_a_host_service(tmp_path: Path, host: HostServices) -> None:
    foreign = tmp_path / "obca"
    foreign.mkdir()
    (foreign / "plugin.py").write_text("def run_tool(name, args):\n    return {'a': 1}\n", encoding="utf-8")
    manifest = {
        "schema_version": "1.0", "id": "obca", "name": "Obca", "version": "1.0.0", "description": "Obca wtyczka",
        "entrypoint": "plugin.py", "permissions": {"host_services": ["ports.kill"]},
        "tools": [{"name": "go", "title": "Go", "short_description": "Próba"}],
    }  # fmt: skip
    (foreign / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    _, report = validate_plugin_directory(foreign)
    assert not report.passed and "HOST_SERVICE_FORBIDDEN" in {issue.code for issue in report.issues}
    with pytest.raises(ToolExecutionError, match="nie ma dostępu"):
        host.call("obca", "notes.search", {}, RiskLevel.R3)
    with pytest.raises(ToolExecutionError, match="wymaga poziomu R2"):
        host.call("dev-ports", "ports.kill", {"port": 1, "pid": 1}, RiskLevel.R1)
    assert set(host._services) == set(HOST_SERVICES)


# -- offline tools ---------------------------------------------------------------------------


def test_text_toolkit(quick: Hub) -> None:
    quick.enable("text-dev-toolkit")

    def run(tool: str, **args: Any) -> dict[str, Any]:
        return quick.run("text-dev-toolkit", tool, **args)

    assert run("format_json", text='{"b":[1,2]}')["content"] == '{\n  "b": [\n    1,\n    2\n  ]\n}'
    assert run("format_json", text='{ "b": 1 }', minify=True)["content"] == '{"b":1}'
    broken = run("format_json", text='{"b": }')
    assert broken["valid"] is False and broken["line"] == 1
    for text, encoded, scheme in (("zażółć", "emHFvMOzxYLEhw==", "base64"), ("a b&ż", "a%20b%26%C5%BC", "url")):
        assert run("convert", text=text, operation=f"{scheme}_encode")["content"] == encoded
        assert run("convert", text=encoded, operation=f"{scheme}_decode")["content"] == text
    assert run("sha256", text="abc")["content"].startswith("ba7816bf8f01cfea")
    found = run("test_regex", pattern=r"([a-z])(\d+)", text="a1 b22")
    assert found["count"] == 2 and found["matches"][1]["groups"] == ["b", "22"]
    assert run("timestamp", value="1700000000000")["utc"] == "2023-11-14 22:13:20+00:00"
    assert run("timestamp", value="2023-11-14T22:13:20+00:00")["unix"] == 1700000000
    assert run("count_text", text="Ala ma\nkota")["words"] == 3
    quick.run("text-dev-toolkit", "convert", 422, text="%%%", operation="base64_decode")
    quick.run("text-dev-toolkit", "sha256", 422, text="a" * 20001)


def test_catastrophic_regex_is_interrupted(quick: Hub) -> None:
    quick.enable("text-dev-toolkit")
    started = time.monotonic()
    body = quick.run("text-dev-toolkit", "test_regex", 422, pattern=r"(a+)+$", text="a" * 40 + "!")
    assert "limit czasu" in body["detail"] and time.monotonic() - started < 10


def _calculator() -> Any:
    sys.path.insert(0, str(ROOT / "packages" / "plugin-sdk"))
    try:
        return runpy.run_path(str(ROOT / "plugins" / "unit-color-calc" / "plugin.py"))["run_tool"]
    finally:
        sys.path.pop(0)


@pytest.mark.parametrize(
    ("tool", "args", "field", "expected"),
    [
        ("convert_unit", (5, "cali", "mm"), "result", 127),
        ("convert_unit", (1, "GiB", "MB"), "result", 1073.741824),
        ("convert_unit", (1, "GB", "GiB"), "result", 0.931322574615),
        ("convert_unit", (100, "C", "F"), "result", 212),
        ("convert_unit", (36, "km/h", "m/s"), "result", 10),
        ("convert_unit", (1, "lb", "g"), "result", 453.59237),
        ("convert_color", ("#7B3FE4",), "rgb", "rgb(123, 63, 228)"),
        ("convert_color", ("#7b3fe4",), "hsl", "hsl(262, 75%, 57%)"),
        ("convert_color", ("hsl(0, 100%, 50%)",), "hex", "#FF0000"),
        ("convert_color", ("fff",), "hex", "#FFFFFF"),
        ("calculate", ("(12+8)*3",), "result", 60),
        ("calculate", ("2^10 - sqrt(16)",), "result", 1020),
        ("calculate", ("15% z 240",), "result", 36),
        ("calculate", ("1,5 + 1,5",), "result", 3),
    ],
)
def test_units_colors_and_calculator(tool: str, args: tuple[Any, ...], field: str, expected: Any) -> None:
    names = {"convert_unit": ("value", "from_unit", "to_unit"), "convert_color": ("color",), "calculate": ("expression",)}
    result = _calculator()(tool, dict(zip(names[tool], args, strict=True)))
    assert result[field] == (pytest.approx(expected) if isinstance(expected, float) else expected)


@pytest.mark.parametrize(
    "expression",
    ["__import__('os').system('calc')", "().__class__", "open('x')", "9**9**9", "10**400", "1/0", "[1][0]", "lambda: 1",
     "'a'*999", "sqrt.x", "round(1, ndigits=2)", "1 if 1 else 2", "(-8)**0.5"],
)  # fmt: skip
def test_calculator_refuses_everything_but_arithmetic(expression: str) -> None:
    with pytest.raises(ValueError):
        _calculator()("calculate", {"expression": expression})


def test_calculator_source_has_no_eval() -> None:
    tree = ast.parse((ROOT / "plugins" / "unit-color-calc" / "plugin.py").read_text(encoding="utf-8"))
    called = {node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert called.isdisjoint({"eval", "exec", "compile", "__import__"})


def test_metronome_plan(quick: Hub) -> None:
    quick.enable("metronome-studio")
    plan = quick.run("metronome-studio", "beat_plan", bpm=120, meter="6/8")
    assert plan["interval_ms"] == 500 and plan["accents"] == [True] + [False] * 5
    quick.run("metronome-studio", "beat_plan", 422, bpm=241)
    assert quick.configure("metronome-studio", bpm=90, meter="3/4")["values"] == {"bpm": 90, "meter": "3/4"}


def test_scrambles_are_well_formed_and_not_redundant(quick: Hub) -> None:
    quick.enable("speed-scramble")
    faces = {"2x2": ("URF", 10), "3x3": ("UDRLFB", 20)}
    opposite = {"U": "D", "D": "U", "R": "L", "L": "R", "F": "B", "B": "F"}
    for event, (allowed, length) in faces.items():
        moves = quick.run("speed-scramble", "scramble", event=event)["scramble"].split()
        assert len(moves) == length and all(re.fullmatch(rf"[{allowed}]['2]?", move) for move in moves)
        for index, move in enumerate(moves[1:], start=1):
            assert move[0] != moves[index - 1][0]
            if index > 1 and moves[index - 1][0] == opposite[move[0]]:
                assert move[0] != moves[index - 2][0]
    pyraminx = quick.run("speed-scramble", "scramble", event="Pyraminx")["scramble"]
    assert re.fullmatch(r"(?:[ULRB]'? ?){10}(?:[lrbu]'? ?){0,4}", pyraminx)
    lines = quick.run("speed-scramble", "scramble", event="Megaminx")["scramble"].splitlines()
    assert len(lines) == 7 and all(re.fullmatch(r"(?:[RD](?:\+\+|--) ){10}U'?", line) for line in lines)


# -- local data ------------------------------------------------------------------------------


def test_cube_session_averages(quick: Hub) -> None:
    quick.enable("speed-scramble")
    for seconds, penalty in ((10.0, "none"), (12.0, "none"), (11.0, "+2"), (9.0, "none"), (30.0, "dnf")):
        session = quick.run("speed-scramble", "save_time", seconds=seconds, penalty=penalty)
    assert (session["single"], session["best"], session["ao5"], session["ao12"]) == ("DNF", "9.00", "11.67", None)
    assert quick.run("speed-scramble", "undo")["single"] == "9.00"
    assert quick.run("speed-scramble", "undo", whole_session=True)["count"] == 0
    assert quick.run("speed-scramble", "session", event="2x2")["count"] == 0
    inf = float("inf")
    assert show(average([10, 11, 12, inf, inf], 5)) == "DNF" and show(6500) == "1:05.00"


def test_notes_tags_search_pin_trash_and_export(quick: Hub, tmp_path: Path) -> None:
    quick.enable("notes-quickpad")

    def run(tool: str, **args: Any) -> dict[str, Any]:
        return quick.run("notes-quickpad", tool, **args)

    first = run("save", content="Zażółcić gęślą jaźń", tags="Dom, #pilne")["note"]
    run("save", content="Kupić filament PLA")
    assert first["tags"] == ["dom", "pilne"]
    assert [note["id"] for note in run("search", query="zazol gesl")["notes"]] == [first["id"]]
    assert [note["id"] for note in run("search", tag="pilne")["notes"]] == [first["id"]]
    assert run("search", query='" OR *')["notes"] == []
    run("pin", note_id=first["id"])
    assert run("search")["notes"][0]["id"] == first["id"]
    run("save", content="Zmieniona treść", note_id=first["id"])
    assert run("search", query="gesla")["notes"] == [] and len(run("search", query="zmieniona")["notes"]) == 1
    exported = Path(run("export")["path"])
    assert exported.parent == tmp_path / "ws" and "Kupić filament PLA" in exported.read_text(encoding="utf-8")
    run("trash", note_id=first["id"])
    assert len(run("search")["notes"]) == 1 and run("search", trash=True)["notes"][0]["id"] == first["id"]
    run("trash", note_id=first["id"], restore=True)
    assert len(run("search")["notes"]) == 2


@pytest.mark.parametrize(
    "secret",
    ["hasło: Tajne123", "sk-" + "a1B2" * 8, "-----BEGIN RSA PRIVATE KEY-----\nabc", "Bearer abcdef0123456789abcdef"],
)
def test_notes_with_secrets_are_not_stored(quick: Hub, tmp_path: Path, secret: str) -> None:
    quick.enable("notes-quickpad")
    assert "nie zapisano" in quick.run("notes-quickpad", "save", 422, content=f"ważne {secret}")["detail"]
    with sqlite3.connect(tmp_path / "data" / "aether.db") as db:
        assert db.execute("SELECT COUNT(*) FROM plugin_notes;").fetchone()[0] == 0
        assert secret not in "\n".join(db.iterdump())


def test_focus_sessions_follow_the_timer(tmp_path: Path) -> None:
    now = [1_800_000_000.0]
    store = SQLiteStore(tmp_path / "f.db")
    store.initialize()
    reminders = ReminderService(store, clock=lambda: now[0])
    focus = FocusService(store, reminders, clock=lambda: now[0])
    for _day in range(3):
        focus.start(25, "Nauka", break_minutes=5)
        assert focus.running() and focus.stats()["active"]["label"] == "Nauka"
        with pytest.raises(ToolExecutionError, match="już trwa"):
            focus.start(10)
        now[0] += 25 * 60 + 1
        for fired in reminders.fire_due():
            focus.on_timer(fired)
        assert [item["text"] for item in reminders.active()] == ["Koniec przerwy"]
        reminders.cancel()
        assert not focus.running()
        now[0] += 86400 - 25 * 60 - 1
    stats = focus.stats()
    assert (stats["today_minutes"], stats["streak_days"], stats["week_minutes"]) == (0, 3, 75)
    focus.start(50)
    now[0] += 600
    reminders.cancel()  # cancelled at the Orb
    assert not focus.running()
    stats = focus.stats()
    assert stats["today_minutes"] == 10 and stats["recent"][0]["completed"] is False and stats["streak_days"] == 4


# -- git, ports and system -------------------------------------------------------------------


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "-C", str(path), *args],
        check=True, capture_output=True,
    )  # fmt: skip


def test_git_pulse_on_a_real_repository(quick: Hub, tmp_path: Path) -> None:
    repo = tmp_path / "projekt"
    repo.mkdir()
    _git(repo, "init", "-b", "praca")
    for number in range(4):
        (repo / "a.txt").write_text(str(number))
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", f"zmiana {number}")
    (repo / "a.txt").write_text("x")
    (repo / "nowy.txt").write_text("x")
    # A repository must not be able to start programs through its own settings.
    marker = tmp_path / "uruchomiono"
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/bin/sh\ntouch '{marker.as_posix()}'\n")
    _git(repo, "config", "core.fsmonitor", hook.as_posix())
    quick.enable("git-pulse")
    assert "pełną ścieżkę" in quick.configure("git-pulse", 422, repositories=["projekt"])["detail"]
    assert "nie jest repozytorium" in quick.configure("git-pulse", 422, repositories=[str(tmp_path)])["detail"]
    quick.configure("git-pulse", repositories=[str(repo)])
    found = quick.run("git-pulse", "pulse")["repositories"][0]
    assert (found["branch"], found["changes"], found["untracked"], found["has_upstream"]) == ("praca", 2, 1, False)
    assert [commit["subject"] for commit in found["commits"]] == ["zmiana 3", "zmiana 2", "zmiana 1"]
    assert not marker.exists()


def test_git_runs_without_a_shell_and_only_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake(argv: list[str], **options: Any) -> Any:
        calls.append((argv, options))
        return SimpleNamespace(returncode=0, stdout="# branch.head main\n# branch.ab +2 -1\n", stderr="")

    monkeypatch.setattr(git_pulse.subprocess, "run", fake)
    result = git_pulse.pulse([r"C:\repo & calc.exe"], git="git.exe")
    assert result["repositories"][0]["ahead"] == 2 and result["repositories"][0]["behind"] == 1
    for argv, options in calls:
        assert isinstance(argv, list) and options["shell"] is False and argv[2] == r"C:\repo & calc.exe"
        assert {"status", "log"} & set(argv) and not {"fetch", "pull", "push", "commit", "reset"} & set(argv)


@pytest.fixture
def server_process() -> Iterator[tuple[int, subprocess.Popen[str]]]:
    code = "import socket,sys; s=socket.create_server(('127.0.0.1',0)); print(s.getsockname()[1],flush=True); sys.stdin.read()"
    process = subprocess.Popen(
        [getattr(sys, "_base_executable", sys.executable), "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True,
    )  # fmt: skip
    assert process.stdout is not None
    yield int(process.stdout.readline()), process
    process.kill()
    process.wait()


@pytest.mark.parametrize("approved", [True, False])
def test_ending_a_process_needs_consent(
    quick: Hub, server_process: tuple[int, subprocess.Popen[str]], monkeypatch: pytest.MonkeyPatch, approved: bool
) -> None:
    port, process = server_process
    # In the test the server is our own child, which is normally protected.
    monkeypatch.setattr(dev_ports, "protection", lambda _pid, _name, _psutil=None: None)
    quick.enable("dev-ports")
    listed = quick.run("dev-ports", "list_ports", port=port)
    assert listed["ports"][0]["pid"] == process.pid and f"Port {port} zajmuje" in listed["summary"]
    task = quick.run("dev-ports", "kill_process", port=port, pid=process.pid)["task"]
    waiting = quick.wait(task["id"], "waiting_for_approval")
    assert process.poll() is None
    approval = str(waiting)
    assert str(process.pid) in approval and "R2" in approval
    quick.decide(approved=approved)
    quick.wait(task["id"], "completed", "failed", "cancelled")
    assert (process.poll() is not None) is approved


def test_aether_and_system_processes_are_protected(quick: Hub) -> None:
    quick.enable("dev-ports")
    with socket.create_server(("127.0.0.1", 0)) as own:
        port = own.getsockname()[1]
        assert quick.run("dev-ports", "list_ports", port=port)["ports"][0]["protected"] == "część AETHER-a"
        assert "R4" in quick.run("dev-ports", "kill_process", 422, port=port, pid=os.getpid())["detail"]
        with pytest.raises(ToolExecutionError, match="R4"):
            dev_ports.end_process(port, os.getpid())
    assert dev_ports.protection(4, "System") == "proces systemowy"
    assert dev_ports.protection(900, "lsass.exe") == "proces systemowy"


def test_system_snapshot(quick: Hub) -> None:
    quick.enable("system-sentinel")
    data = quick.run("system-sentinel", "snapshot")
    assert 0 < data["ram"]["used_percent"] <= 100 and data["disks"] and 1 <= len(data["top_ram"]) <= 5


def test_sentinel_skips_tiny_service_partitions() -> None:
    sizes = {"C:\\": 500, "D:\\": 0.05}
    fake = SimpleNamespace(
        disk_partitions=lambda all: [SimpleNamespace(device=d, mountpoint=d, opts="rw,fixed", fstype="NTFS") for d in sizes],
        disk_usage=lambda mount: SimpleNamespace(total=sizes[mount] * 1024**3, free=0, percent=100.0),
    )
    assert [disk["disk"] for disk in sentinel._disks(fake)] == ["C:"]


def test_sentinel_warns_after_a_while_and_then_stays_quiet() -> None:
    now, config, muted = [0.0], SentinelConfig(), [False]
    monitor = sentinel.SentinelMonitor(lambda: config, muted=lambda: muted[0], clock=lambda: now[0])

    def feed(seconds: int, **values: Any) -> list[str]:
        kinds = []
        for _ in range(0, seconds, 5):
            sample = sentinel.Sample(**({"cpu": 10, "ram": 50, "disks_free_gb": {"C:": 100.0}} | values))
            kinds += [alert["kind"] for alert in monitor.observe(sample, config)]
            now[0] += 5
        return kinds

    assert feed(10, ram=95) == [] and feed(5) == []
    assert feed(60, ram=95) == ["ram"]
    assert feed(600, ram=95) == []
    assert feed(1800, ram=95) == ["ram"]
    muted[0] = True
    assert feed(10, disks_free_gb={"C:": 3.0}) == []
    muted[0] = False
    assert feed(10, disks_free_gb={"C:": 3.0}) == ["disk"]
    assert feed(60, cpu=99) == [] and feed(100, cpu=99) == ["cpu"]
    alerts = monitor.alerts()
    assert monitor.dismiss(alerts[0]["id"]) and len(monitor.alerts()) == len(alerts) - 1


# -- network ---------------------------------------------------------------------------------


def test_weather_uses_the_city_and_a_cache(quick: Hub) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if "geocoding" in request.url.host:
            known = request.url.params["name"] == "Kraków"
            place = {"name": "Kraków", "country": "Polska", "latitude": 50.06143, "longitude": 19.93658}
            return httpx.Response(200, json={"results": [place]} if known else {})
        hours = [f"2026-01-01T{hour:02d}:00" for hour in range(24)]
        return httpx.Response(200, json={
            "current": {"temperature_2m": -3.4, "apparent_temperature": -8, "relative_humidity_2m": 80, "weather_code": 71,
                        "wind_speed_10m": 12},
            "hourly": {"time": hours, "temperature_2m": [0] * 24, "precipitation_probability": [10] * 24,
                       "weather_code": [3] * 24},
            "daily": {"time": ["a", "b", "c"], "weather_code": [0, 1, 2], "temperature_2m_max": [1, 2, 3],
                      "temperature_2m_min": [-5, -4, -3], "precipitation_probability_max": [40, 0, 0]},
        })  # fmt: skip

    quick.web.answer = answer
    quick.enable("weather-openmeteo")
    assert "ustawieniach" in quick.run("weather-openmeteo", "forecast", 422)["detail"]
    result = quick.run("weather-openmeteo", "forecast", city="Krakowie", inflected=True)
    assert result["current"]["description"] == "śnieg" and len(result["next_24h"]) == 24 and len(result["days"]) == 3
    assert "Open-Meteo" in result["privacy_note"]
    assert {request.url.host for request in quick.web.requests} == {"geocoding-api.open-meteo.com", "api.open-meteo.com"}
    assert quick.web.requests[-1].url.params["latitude"] == "50.06"
    count = len(quick.web.requests)
    assert quick.run("weather-openmeteo", "forecast", city="krakowie", inflected=True)["from_cache"] is True
    assert len(quick.web.requests) == count
    quick.web.answer = lambda _request: httpx.Response(503)
    assert "nie odpowiada" in quick.run("weather-openmeteo", "forecast", 422, city="Gdańsk")["detail"]


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "169.254.169.254", "8.8.8.8", "0.0.0.0", "172.32.0.1", "drukarka.local", "::1", "192.168.1.5/x", "3232235777"],
)
def test_printer_address_must_be_private_lan(address: str) -> None:
    assert lan_address_problem(address)


def test_klipper_is_read_only_and_does_not_leave_the_lan(quick: Hub) -> None:
    status = {
        "print_stats": {"state": "printing", "filename": "kostka.gcode", "print_duration": 3600},
        "virtual_sdcard": {"progress": 0.5}, "extruder": {"temperature": 214.9, "target": 215},
        "heater_bed": {"temperature": 60, "target": 60},
    }  # fmt: skip
    quick.web.answer = lambda _request: httpx.Response(200, json={"result": {"status": status}})
    quick.enable("klipper-monitor")
    quick.configure("klipper-monitor", 422, address="127.0.0.1", port=7125)
    quick.configure("klipper-monitor", address="192.168.1.50", port=7125)
    result = quick.run("klipper-monitor", "status")
    assert (result["state"], result["progress_percent"], result["remaining"]) == ("drukuje", 50.0, "1 h 0 min")
    assert result["temperatures"]["nozzle_c"] == 214.9 and result["file"] == "kostka.gcode" and result["eta"]
    # A printer that redirects elsewhere is not followed.
    quick.web.answer = lambda _request: httpx.Response(302, headers={"location": "http://127.0.0.1:8765/"})
    assert "kodem 302" in quick.run("klipper-monitor", "status", 422)["detail"]
    assert {(r.method, r.url.host, r.url.path) for r in quick.web.requests} == {
        ("GET", "192.168.1.50", "/printer/objects/query")
    }
    # A value planted directly in the database is checked again before the connection.
    store = quick.app.state.store
    store.set_setting("plugins.config.klipper-monitor", json.dumps({"address": "169.254.169.254", "port": 80}))
    assert "SSRF" in quick.run("klipper-monitor", "status", 422)["detail"]


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1/feed", "http://localhost/feed", "http://192.168.1.1/feed", "http://[::1]/feed", "file:///c:/x",
     "http://169.254.169.254/latest", "https://user:pass@example.com/feed", "https://example.com:22/feed", "http://router/x",
     "http://2130706433/", "http://0x7f.1/"],
)  # fmt: skip
def test_feed_address_must_be_public(url: str) -> None:
    assert public_url_problem(url)


def test_feed_redirect_and_dns_cannot_reach_the_local_network() -> None:
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8080/secret"})

    with client(httpx.MockTransport(answer)) as http:
        with pytest.raises(ToolExecutionError, match="SSRF"):
            fetch_public(http, "https://example.com/feed", resolver=lambda _host: ["93.184.216.34"])
        assert seen == ["https://93.184.216.34/feed"]  # the checked address, not a second DNS lookup
        with pytest.raises(ToolExecutionError, match="sieci lokalnej"):
            fetch_public(http, "https://example.com/feed", resolver=lambda _host: ["93.184.216.34", "10.0.0.5"])
    assert len(seen) == 1


FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>Kanał</title>
<item><title>Nowa &amp; ważna</title><link>https://example.com/1</link><description>&lt;b&gt;Opis&lt;/b&gt; sk-{key}</description>
<pubDate>Thu, 01 Jan 2026 10:00:00 GMT</pubDate></item>
<item><title>Starsza</title><link>javascript:alert(1)</link><pubDate>Wed, 31 Dec 2025 10:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_feed_parser_refuses_dtd_and_entities() -> None:
    title, items = parse_feed(FEED.encode())
    assert title == "Kanał" and items[0]["title"] == "Nowa & ważna" and items[1]["link"] == ""
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title><entry><title>T</title><link href="https://e.com/a"/></entry></feed>'
    assert parse_feed(atom)[1][0]["link"] == "https://e.com/a"
    xxe = b'<!DOCTYPE r [<!ENTITY x SYSTEM "file:///c:/windows/win.ini">]><rss><channel><title>&x;</title></channel></rss>'
    bomb = b'<!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><rss><channel><title>&b;</title></channel></rss>'
    for bad in (xxe, bomb, b"<html></html>", b"to nie xml"):
        with pytest.raises(ValueError):
            parse_feed(bad)


@pytest.mark.parametrize("approved", [True, False])
def test_rss_summary_goes_to_gemini_only_after_consent(
    quick: Hub, monkeypatch: pytest.MonkeyPatch, approved: bool
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(
        quick.app.state.ai_engine, "generate_text_sync", lambda _s, text: (sent.append(text), ("Skrót", "m"))[1]
    )
    quick.web.answer = lambda _request: httpx.Response(200, text=FEED)
    quick.enable("rss-digest")
    quick.configure("rss-digest", 422, feeds=["http://192.168.0.1/rss"])
    quick.configure("rss-digest", feeds=["https://example.com/rss", "https://wewnetrzny.example.com/rss"])
    latest = quick.run("rss-digest", "latest")
    assert [item["title"] for item in latest["items"]] == ["Nowa & ważna", "Starsza"]
    assert len(latest["errors"]) == 1 and "SSRF" in latest["errors"][0]
    task = quick.run("rss-digest", "summarize")["task"]
    waiting = str(quick.wait(task["id"], "waiting_for_approval"))
    assert "Gemini" in waiting and sent == []
    quick.decide(approved=approved)
    done = quick.wait(task["id"], "completed", "failed", "cancelled")
    assert bool(sent) is approved
    if approved:
        assert done["result"]["content"] == "Skrót"
