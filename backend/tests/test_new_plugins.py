"""Logic and safety limits of the second dozen of built-in plugins."""

from __future__ import annotations

import ast
import json
import os
import runpy
import socket
import sqlite3
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from aether.plugins.host import HostServices, gcode, log_tailer, net_pulse, sqlite_inspector
from aether.plugins.host.flashcards import parse_cards, schedule
from aether.plugins.host.habits import streaks
from aether.plugins.host.netguard import client
from aether.plugins.host.http_scratchpad import HttpScratchpad
from aether.tools.models import RiskLevel, ToolExecutionError
from test_builtin_plugins import ROOT, Hub, host, hub, quick  # noqa: F401

SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def load(plugin_id: str) -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "packages" / "plugin-sdk"))
    try:
        return runpy.run_path(str(ROOT / "plugins" / plugin_id / "plugin.py"))
    finally:
        sys.path.pop(0)


# -- net-pulse -----------------------------------------------------------------------------------


def test_net_pulse_never_starts_programs() -> None:
    tree = ast.parse(Path(net_pulse.__file__).read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert not imported & {"subprocess", "os"}
    assert not any(isinstance(node, ast.keyword) and node.arg == "shell" for node in ast.walk(tree))


def test_net_pulse_measures_only_configured_hosts() -> None:
    calls: list[Any] = []

    class Socket:
        def close(self) -> None: ...

    def connect(address: Any, timeout: float) -> Any:
        calls.append(address)
        if address[0] == "192.168.1.1":
            raise TimeoutError
        return Socket()

    names = {"dobry.example": ["2001:4860:4860::8888", "93.184.216.34"], "router": ["192.168.1.1"], "zly.example": ["127.0.0.1"],
             "meta.example": ["169.254.169.254"]}  # fmt: skip
    pulse = net_pulse.NetPulse(lambda host: names[host], connect)
    rows = pulse.measure(["dobry.example:443", "router:80", "zly.example:443", "meta.example:80"])["hosts"]
    assert calls and set(calls) == {("93.184.216.34", 443), ("192.168.1.1", 80)}
    assert rows[0]["connect_ms"] is not None and rows[0]["history"] == [rows[0]["connect_ms"]]
    assert [row["error"] for row in rows[1:]] == ["brak odpowiedzi"] + ["nazwa prowadzi do zablokowanego adresu"] * 2
    assert len(pulse.measure(["dobry.example:443"])["hosts"][0]["history"]) == 2
    with pytest.raises(ToolExecutionError):
        pulse.measure([])


def test_net_pulse_settings_cannot_describe_a_port_scan(quick: Hub) -> None:
    quick.enable("net-pulse")
    for hosts in (["example.com:22"], ["localhost"], ["127.0.0.1:80"], ["169.254.169.254:80"], ["-x"], ["a.pl:80", "a.pl:443"]):
        quick.configure("net-pulse", 422, hosts=hosts)
    quick.configure("net-pulse", hosts=["192.168.1.1:80", "example.com"])
    status = quick.run("net-pulse", "status")
    assert all("127." not in ip for item in status["interfaces"] for ip in item["ips"])


# -- sqlite-inspector ----------------------------------------------------------------------------


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "dane #1.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE ludzie (id INTEGER PRIMARY KEY, imie TEXT)")
        conn.executemany("INSERT INTO ludzie (imie) VALUES (?)", [(f"osoba {n}",) for n in range(300)])
        conn.execute("CREATE TABLE sekrety (wartosc TEXT)")
        conn.execute("INSERT INTO sekrety VALUES (?)", (SECRET,))
    conn.close()
    return path


def test_sqlite_inspector_reads_tables_and_rows(database: Path) -> None:
    inspector = sqlite_inspector.SqliteInspector(())
    known = [str(database)]
    tables = inspector.tables(known, known[0])["tables"]
    assert [table["name"] for table in tables] == ["ludzie", "sekrety"]
    assert tables[0]["columns"][0] == {"name": "id", "type": "INTEGER", "key": True}
    result = inspector.query(known, known[0], "SELECT * FROM ludzie -- komentarz")
    assert (result["columns"], len(result["rows"]), result["truncated"]) == (["id", "imie"], 200, True)
    assert SECRET not in json.dumps(inspector.query(known, known[0], "SELECT * FROM sekrety"))


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO ludzie (imie) VALUES ('x')", "UPDATE ludzie SET imie = 'x'", "DELETE FROM ludzie", "DROP TABLE ludzie",
        "ATTACH DATABASE 'inna.db' AS inna", "PRAGMA journal_mode = DELETE", "VACUUM", "CREATE TABLE x (y)",
        "WITH a AS (SELECT 1) INSERT INTO ludzie (imie) SELECT 'x' FROM a", "WITH a AS (SELECT 1) DELETE FROM ludzie",
        "SELECT 1; DELETE FROM ludzie", "/* SELECT */ DELETE FROM ludzie", "SELECT load_extension('x')",
        "SELECT * FROM pragma_journal_mode('delete')", "",
    ],
)  # fmt: skip
def test_sqlite_inspector_refuses_everything_but_reading(database: Path, sql: str) -> None:
    before = database.read_bytes()
    with pytest.raises(ToolExecutionError):
        sqlite_inspector.SqliteInspector(()).query([str(database)], str(database), sql)
    assert database.read_bytes() == before


def test_sqlite_inspector_always_opens_read_only(database: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[tuple[str, bool]] = []
    real = sqlite3.connect

    def connect(target: str, **options: Any) -> sqlite3.Connection:
        opened.append((target, options.get("uri", False)))
        return real(target, **options)

    monkeypatch.setattr(sqlite_inspector.sqlite3, "connect", connect)
    monkeypatch.setattr(sqlite_inspector, "_authorize", lambda *_args: sqlite3.SQLITE_OK)
    inspector = sqlite_inspector.SqliteInspector(())
    with pytest.raises(ToolExecutionError, match="readonly"):  # even without the other lock
        inspector.query([str(database)], str(database), "WITH a AS (SELECT 1) DELETE FROM ludzie")
    assert opened and all(target.endswith("?mode=ro") and uri for target, uri in opened)


def test_sqlite_inspector_stops_endless_queries(database: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sqlite_inspector, "TIMEOUT_SECONDS", 0.2)
    endless = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT count(*) FROM n"
    with pytest.raises(ToolExecutionError, match="przerwano"):
        sqlite_inspector.SqliteInspector(()).query([str(database)], str(database), endless)


def test_sqlite_inspector_blocks_own_database_and_unlisted_files(quick: Hub, database: Path) -> None:
    quick.enable("sqlite-inspector")
    own = quick.app.state.settings.db_path
    windows = Path(os.environ.get("SystemRoot", "C:/Windows")) / "x.db"
    for path in (own, windows, database.parent / "hasła.db", "dane.db", r"\\serwer\x.db"):
        quick.configure("sqlite-inspector", 422, databases=[str(path)])
    assert "ustawieniach" in quick.run("sqlite-inspector", "query", 422, database=str(database), sql="SELECT 1")["detail"]
    saved = quick.configure("sqlite-inspector", databases=[str(database)])["values"]["databases"]
    assert quick.run("sqlite-inspector", "query", database=saved[0], sql="SELECT 1 AS a")["rows"] == [[1]]


# -- file-organizer ------------------------------------------------------------------------------


@pytest.fixture
def mess(tmp_path: Path) -> Path:
    folder = tmp_path / "Pobrane"
    folder.mkdir()
    for name, text in {
        "a.jpg": "obraz", "b.jpg": "obraz", "c.pdf": "pdf", "d.xyz": "inne", "hasła.txt": "x", "film.mp4.part": "x",
    }.items():  # fmt: skip
        (folder / name).write_text(text, encoding="utf-8")
        os.utime(folder / name, (1_700_000_000 + ord(name[0]), 1_700_000_000 + ord(name[0])))
    (folder / "Obrazy").mkdir()
    (folder / "Obrazy" / "a.jpg").write_text("starszy plik", encoding="utf-8")
    return folder


def snapshot(folder: Path) -> dict[str, str]:
    return {str(path.relative_to(folder)): path.read_text(encoding="utf-8") for path in folder.rglob("*") if path.is_file()}


def test_file_organizer_previews_then_moves_after_consent_and_can_undo(quick: Hub, mess: Path) -> None:
    quick.enable("file-organizer")
    folder = quick.configure("file-organizer", folders=[str(mess)])["values"]["folders"][0]
    before = snapshot(mess)
    plan = quick.run("file-organizer", "preview", folder=folder, collect_duplicates=True)
    assert snapshot(mess) == before, "the preview must not change anything"
    assert plan["duplicates"] == [["a.jpg", "b.jpg"]] and plan["skipped"] == 2
    assert {move["name"]: move["to"] for move in plan["moves"]} == {
        "a.jpg": "Obrazy/a (2).jpg", "b.jpg": "Duplikaty/b.jpg", "c.pdf": "Dokumenty/c.pdf", "d.xyz": "Inne/d.xyz"
    }  # fmt: skip

    task = quick.run("file-organizer", "move", ref=plan["plan"])["task"]
    approval = quick.decide()
    assert approval["risk_level"] == "R2" and "Nic nie zostanie usunięte" in approval["expected_effect"]
    done = quick.wait(task["id"], "completed", "failed")
    assert done["status"] == "completed", done.get("error")
    after = snapshot(mess)
    assert sorted(after.values()) == sorted(before.values()), "every file still exists"
    assert after[str(Path("Obrazy/a.jpg"))] == "starszy plik" and str(Path("Duplikaty/b.jpg")) in after

    offered = quick.run("file-organizer", "preview")["undo"]
    assert offered == {"ref": done["result"]["undo"], "count": len(plan["moves"]), "folder": folder}
    task = quick.run("file-organizer", "undo", ref=offered["ref"])["task"]
    quick.decide()
    quick.wait(task["id"], "completed")
    assert snapshot(mess) == before and quick.run("file-organizer", "preview")["undo"] is None


def test_file_organizer_refusal_and_changes_leave_files_alone(quick: Hub, mess: Path) -> None:
    quick.enable("file-organizer")
    folder = quick.configure("file-organizer", folders=[str(mess)])["values"]["folders"][0]
    plan = quick.run("file-organizer", "preview", folder=folder)
    before = snapshot(mess)
    task = quick.run("file-organizer", "move", ref=plan["plan"])["task"]
    quick.decide(False)
    quick.wait(task["id"], "cancelled", "failed")
    assert snapshot(mess) == before

    (mess / "c.pdf").write_text("zmieniony po podglądzie", encoding="utf-8")
    result = quick.app.state.host_services.files.move(plan["plan"])
    assert result["failed"] == ["c.pdf"] and (mess / "c.pdf").exists()


def test_file_organizer_has_no_code_that_deletes() -> None:
    source = (ROOT / "backend/aether/plugins/host/file_organizer.py").read_text(encoding="utf-8")
    called = {node.func.attr for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert not called & {"unlink", "remove", "rmdir", "rmtree", "replace", "write_text", "write_bytes"}


def test_file_organizer_refuses_system_folders(quick: Hub) -> None:
    quick.enable("file-organizer")
    for folder in (os.environ.get("SystemRoot", "C:/Windows"), str(Path.home()), Path.home().anchor, str(Path.home() / ".ssh")):
        quick.configure("file-organizer", 422, folders=[folder])


# -- qr-barcode-lab ------------------------------------------------------------------------------


def test_codes_are_readable_by_an_independent_decoder() -> None:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    lab = load("qr-barcode-lab")

    def picture(rows: list[str], scale: int) -> Any:
        dots = np.array([[255 * (value == "0") for value in row] for row in rows], np.uint8)
        dots = np.repeat(dots, 60, 0) if len(rows) == 1 else dots
        return np.pad(np.kron(dots, np.ones((scale, scale), np.uint8)), 40, constant_values=255)

    qr = cv2.QRCodeDetector()
    for text, level in (("https://example.com/a?b=1", "L"), ("Zażółć gęślą jaźń", "M"), ("x" * 150, "Q"), ("AETHER", "H")):
        assert qr.detectAndDecode(picture(lab["encode"](text, "qr", level)["rows"], 6))[0] == text
    wifi = lab["wifi"]('Dom;1', 'ha:s"ło\\', "WPA", False, "M")
    assert "ha:s" not in json.dumps({key: value for key, value in wifi.items() if key != "rows"})
    assert qr.detectAndDecode(picture(wifi["rows"], 6))[0] == 'WIFI:T:WPA;S:Dom\\;1;P:ha\\:s\\"ło\\\\;;'
    card = qr.detectAndDecode(picture(lab["vcard"]("Jan Kowalski", "+48 123", "", "", "", "M")["rows"], 6))[0]
    assert "N:Kowalski;Jan" in card and "TEL:+48 123" in card
    bars = lab["encode"]("590123412345", "ean13", "M")
    assert bars["payload"] == "5901234123457"
    detector = cv2.barcode.BarcodeDetector()  # reads only some sizes, but never reads a wrong code as this one
    assert "5901234123457" in {detector.detectAndDecode(picture(bars["rows"], scale))[0] for scale in (1, 2, 3)}
    with pytest.raises(ValueError, match="kontrolna"):
        lab["ean13"]("5901234123450")


def test_code_is_saved_but_never_with_a_wifi_password(quick: Hub, tmp_path: Path) -> None:
    quick.enable("qr-barcode-lab")
    paths = [Path(path) for path in quick.run("qr-barcode-lab", "save", content="https://example.com")["paths"]]
    assert {path.suffix for path in paths} == {".svg", ".png"} and all(path.is_relative_to(tmp_path / "ws") for path in paths)
    assert paths[0].read_text(encoding="utf-8").startswith("<svg")
    assert "hasło" in quick.run("qr-barcode-lab", "save", 422, content="WIFI:T:WPA;S:x;P:tajne;;")["detail"]
    quick.run("qr-barcode-lab", "wifi", ssid="Dom", password="tajneHaslo99")
    assert b"tajneHaslo99" not in b"".join(p.read_bytes() for p in quick.app.state.settings.db_path.parent.glob("*.db*"))


# -- music-chord-lab -----------------------------------------------------------------------------


def test_chords_scales_and_circle() -> None:
    lab = load("music-chord-lab")
    expected = {"dur": "C E G", "mol": "C D# G", "7": "C E G A#", "maj7": "C E G B", "sus2": "C D G", "sus4": "C F G",
                "dim": "C D# F#", "aug": "C E G#"}  # fmt: skip
    assert {quality: " ".join(lab["chord"]("C", quality)["notes"]) for quality in expected} == expected
    assert all(60 <= note < 84 for root in lab["NOTES"] for note in lab["chord"](root, "maj7")["midi"])
    assert all(60 <= note < 84 for root in lab["NOTES"] for note in lab["scale"](root, "durowa")["midi"])
    assert lab["scale"]("A", "molowa naturalna")["notes"] == ["A", "B", "C", "D", "E", "F", "G"]
    assert [chord["name"] for chord in lab["progression"]("G", "I–V–vi–IV")["chords"]] == ["G", "D", "Em", "C"]
    keys = lab["circle"]()["keys"]
    assert [key["major"] for key in keys[:4]] == ["C", "G", "D", "A"] and keys[0]["minor"] == "Am"
    assert keys[1]["signs"] == 1 and keys[11] == {"major": "F", "minor": "Dm", "signs": -1}


# -- gcode-inspector -----------------------------------------------------------------------------

GCODE = """;FLAVOR:Marlin
M140 S60
M109 S205
G28 ; home
G90
M82
G1 Z0.2 F1200
G1 X10 Y10 F6000
G1 X{x} Y10 E5 F1500
G1 X{x} Y{y} E10
G2 X10 Y{y} I-5 J0 E12
G92 E0
G1 Z0.4
G1 X10 Y10 E4
M104 S0
"""


def test_gcode_is_measured_and_checked_against_the_bed(tmp_path: Path) -> None:
    inspector = gcode.GcodeInspector(())
    limits = {"bed_x": 220, "bed_y": 220, "height": 250, "clip_margin": 10}
    (tmp_path / "ok.gcode").write_text(GCODE.format(x=20, y=30), encoding="utf-8")
    good = inspector.inspect(str(tmp_path), "ok.gcode", **limits)
    assert good["box"]["x"] == [10, 20] and good["box"]["z"] == [0.2, 0.4] and 30 <= good["box"]["y"][1] <= 35
    assert (good["layer_count"], good["nozzle"], good["bed"], good["filament_mm"]) == (2, [205], [60], 16)
    assert good["warnings"] == [] and good["seconds"] > 0 and good["time_source"] == "szacunek"

    (tmp_path / "duzy.gcode").write_text(GCODE.format(x=230, y=215), encoding="utf-8")
    texts = " ".join(inspector.inspect(str(tmp_path), "duzy.gcode", **limits)["warnings"])
    assert "X do 230" in texts and "klips" in texts
    assert inspector.inspect(str(tmp_path), "duzy.gcode", **(limits | {"bed_x": 300, "bed_y": 300}))["warnings"] == []

    layer = inspector.layer(str(tmp_path), "ok.gcode", 1)
    assert layer["z"] == 0.2 and layer["segments"][0] == [10, 10, 20, 10]
    for name in ("../ok.gcode", "brak.gcode"):
        with pytest.raises(ToolExecutionError):
            inspector.inspect(str(tmp_path), name, **limits)


def test_gcode_reads_the_slicer_comments_and_relative_moves(tmp_path: Path) -> None:
    text = "; estimated printing time (normal mode) = 1h 2m 3s\n; filament used [mm] = 1234.5\nG91\nM83\nG1 X-5 Y5 E1\nG1 X10 E1\n"
    (tmp_path / "p.gcode").write_text(text, encoding="utf-8")
    parsed = gcode.parse(tmp_path / "p.gcode")
    assert (parsed["seconds"], parsed["time_source"], parsed["filament_mm"]) == (3723, "slicer", 1234)
    assert parsed["box"]["x"] == [-5, 5]
    assert any("poza stół" in item for item in gcode.bed_warnings(parsed, 220, 220, 250, 0))


# -- flashcard-deck ------------------------------------------------------------------------------


def test_schedule_grows_with_good_answers_and_resets_after_a_mistake() -> None:
    ease, days, reps = 2.5, 0.0, 0
    seen = []
    for _ in range(4):
        ease, days, reps = schedule(ease, days, reps, "good")
        seen.append(days)
    assert seen == [1.0, 3.0, 7.5, 18.75]
    worse, soon, zero = schedule(ease, days, reps, "again")
    assert worse < ease and soon < 0.01 and zero == 0
    assert schedule(1.3, 5, 3, "again")[0] == 1.3
    order = [schedule(2.5, 10, 3, grade)[1] for grade in ("again", "hard", "good", "easy")]
    assert order == sorted(order)


def test_cards_are_imported_studied_and_counted(host: HostServices) -> None:
    now = [time.time()]
    host.cards._clock = lambda: now[0]
    result = host.cards.import_cards("Angielski", 'pytanie;odpowiedź\nkot;cat\n"pies; duży";dog\nkot;kitty\nhasło;' + SECRET, "csv")
    assert (result["added"], result["skipped"]) == (2, 2)
    assert parse_cards("# Stolica Francji\nParyż\n\n- 2+2 :: 4\n## Bez odpowiedzi\n", "markdown") == [
        ("2+2", "4"), ("Stolica Francji", "Paryż")
    ]  # fmt: skip
    first = host.cards.study("Angielski")
    assert first["left"] == 2 and first["card"]["front"] == "kot"
    host.cards.review(first["card"]["id"], "good")
    assert host.cards.study()["card"]["back"] == "dog"
    host.cards.review(host.cards.study()["card"]["id"], "again")
    assert host.cards.study()["card"] is None
    overview = host.cards.overview()
    assert (overview["today"], overview["streak_days"], overview["remembered_percent"], overview["due"]) == (2, 1, 50, 0)
    now[0] += 11 * 60
    assert host.cards.study()["card"]["back"] == "dog"
    with pytest.raises(ToolExecutionError, match="już takie"):
        host.cards.save("Angielski", "kot", "inaczej")
    with pytest.raises(ToolExecutionError, match="hasło"):
        host.cards.save("", "klucz", SECRET)


# -- http-scratchpad -----------------------------------------------------------------------------


def scratchpad(answer: Any, resolver: Any = lambda _host: ["93.184.216.34"]) -> tuple[HttpScratchpad, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    transport = httpx.MockTransport(handle)
    return HttpScratchpad(lambda: client(transport), resolver, lambda: {9123}), seen


def test_request_is_sent_to_the_checked_address_and_secrets_are_hidden() -> None:
    pad, seen = scratchpad(
        lambda _r: httpx.Response(200, json={"imię": "Ala", "klucz": SECRET}, headers={"Set-Cookie": "sesja=1", "X-Info": "ok"})
    )
    ready = pad.prepare("GET", "https://api.example.com/v1?key=tajne", f"Authorization: Bearer {SECRET}\nAccept: */*", "", False)
    assert not seen and SECRET not in json.dumps(ready) and "tajne" not in json.dumps(ready)
    result = pad.run(ready["ref"], False, changes_data=False)
    assert seen[0].url.host == "93.184.216.34" and seen[0].headers["host"] == "api.example.com"
    assert seen[0].headers["authorization"] == f"Bearer {SECRET}"
    assert result["status"] == 200 and result["is_json"] and '"imię": "Ala"' in result["body"]
    assert SECRET not in json.dumps(result) and "sesja=1" not in json.dumps(result)
    with pytest.raises(ToolExecutionError, match="wygasło"):
        pad.run(ready["ref"], False, changes_data=False)


@pytest.mark.parametrize("allow_local", [False, True])
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8765/api/v1/health", "http://localhost:8765", "http://localhost.:8765", "http://[::1]:8765/", "http://127.0.0.1:9123/",
        "http://127.0.0.1:5173", "http://169.254.169.254/latest/meta-data", "http://[::ffff:169.254.169.254]/", "http://100.100.100.200/",
        "http://metadata.example/", "http://0.0.0.0/", "ftp://example.com", "http://user:pass@example.com", "http://2130706433:8765/",
    ],
)  # fmt: skip
def test_scratchpad_never_reaches_aether_or_cloud_metadata(url: str, allow_local: bool) -> None:
    def resolver(name: str) -> list[str]:
        if name == "metadata.example":
            return ["169.254.169.254"]
        try:
            return [socket.gethostbyname(name)] if name.isdigit() else [name]
        except OSError:
            return ["127.0.0.1"]

    pad, seen = scratchpad(lambda _r: httpx.Response(200), resolver)
    with pytest.raises(ToolExecutionError):
        pad.prepare("GET", url, "", "", allow_local)
    assert not seen


def test_local_services_need_the_setting_and_dns_changes_are_caught() -> None:
    answers = iter([["93.184.216.34"], ["127.0.0.1"]])
    pad, seen = scratchpad(lambda _r: httpx.Response(200, text="ok"), lambda _host: next(answers))
    ready = pad.prepare("GET", "http://rebind.example/", "", "", False)
    with pytest.raises(ToolExecutionError, match="SSRF"):
        pad.run(ready["ref"], False, changes_data=False)
    pad, seen = scratchpad(lambda _r: httpx.Response(200, text="ok"), lambda host: [host])
    with pytest.raises(ToolExecutionError):
        pad.prepare("GET", "http://127.0.0.1:3000/", "", "", False)
    ready = pad.prepare("GET", "http://localhost:3000/", "", "", True)
    assert pad.run(ready["ref"], True, changes_data=False)["body"] == "ok" and len(seen) == 1


def test_changing_methods_need_consent_and_tokens_stay_out_of_the_database(quick: Hub) -> None:
    quick.enable("http-scratchpad")
    quick.web.answer = lambda _request: httpx.Response(302, headers={"Location": "http://127.0.0.1:8765/"}, text="tresc-po-zgodzie")
    ready = quick.run("http-scratchpad", "prepare", method="POST", url="https://api.example.com/x", headers=f"X-Api-Key: {SECRET}", body='{"a":1}')
    assert ready["needs_consent"] is True
    assert "zgody" in quick.run("http-scratchpad", "fetch", 422, ref=ready["ref"])["detail"]
    task = quick.run("http-scratchpad", "send", ref=ready["ref"])["task"]
    assert not quick.web.requests
    approval = quick.decide()
    assert approval["risk_level"] == "R2" and "POST" in approval["expected_effect"] and "7 B" in approval["expected_effect"]
    done = quick.wait(task["id"], "completed", "failed")
    assert done["result"]["status"] == 302 and len(quick.web.requests) == 1, "redirects are not followed"
    assert done["result"]["content"].startswith("HTTP 302") and "tresc-po-zgodzie" in done["result"]["content"]
    # Without consent there is no task, so the reply exists only in the panel.
    quick.web.answer = lambda _request: httpx.Response(200, text="tresc-pobrana")
    ready = quick.run("http-scratchpad", "prepare", url="https://api.example.com/y")
    assert quick.run("http-scratchpad", "fetch", ref=ready["ref"])["body"] == "tresc-pobrana"
    stored = b"".join(p.read_bytes() for p in quick.app.state.settings.db_path.parent.glob("*.db*"))
    assert SECRET.encode() not in stored
    assert b"tresc-pobrana" not in stored


def test_headers_cannot_be_smuggled() -> None:
    pad, _seen = scratchpad(lambda _r: httpx.Response(200))
    for headers in ("Host: 127.0.0.1", "Content-Length: 5", "bez dwukropka", "X y: 1"):
        with pytest.raises(ToolExecutionError):
            pad.prepare("GET", "https://example.com", headers, "", False)
    with pytest.raises(ToolExecutionError):
        pad.prepare("GET", "https://example.com", "", "treść", False)


# -- habit-streak --------------------------------------------------------------------------------


def test_streaks_survive_the_start_of_a_day() -> None:
    today = date(2026, 3, 10)
    days = [date(2026, 3, day) for day in (1, 2, 3, 4, 8, 9)]
    assert streaks(days, today) == (2, 4)
    assert streaks([*days, today], today) == (3, 4)
    assert streaks(days, date(2026, 3, 11)) == (0, 4) and streaks([], today) == (0, 0)


def test_habits_are_checked_by_name_and_hidden_without_losing_history(quick: Hub) -> None:
    quick.enable("habit-streak")
    habit = quick.run("habit-streak", "add", name="Czytanie książek")["habits"][0]
    done = quick.run("habit-streak", "check", name="czytanie")["habits"][0]
    assert done["done_today"] and done["current_streak"] == 1
    assert quick.run("habit-streak", "check", habit_id=habit["id"], done=False)["habits"][0]["total"] == 0
    quick.run("habit-streak", "check", 422, habit_id=habit["id"], day="2999-01-01")
    quick.run("habit-streak", "add", 422, name="czytanie KSIĄŻEK")
    task = quick.start("odhacz nawyk czytanie")
    assert quick.wait(task["id"], "completed", "failed", "awaiting_approval")["status"] == "completed"
    assert quick.run("habit-streak", "archive", habit_id=habit["id"])["habits"] == []
    assert quick.run("habit-streak", "archive", habit_id=habit["id"], restore=True)["habits"][0]["total"] == 1


# -- regex-log-tailer ----------------------------------------------------------------------------


def write_log(folder: Path) -> str:
    path = folder / "aplikacja.log"
    path.write_text(
        f"2026-03-10 09:00:00 ERROR stary błąd\n2026-03-10 11:30:00 INFO start\n2026-03-10 11:40:00 WARN mało miejsca\n"
        f"2026-03-10 11:50:00 ERROR nie działa token={SECRET}\n  File x.py, line 3\n2026-03-10 11:55:00 DEBUG koniec\n" + "a" * 40 + "!\n",
        encoding="utf-8",
    )
    return str(path.resolve())


def test_log_is_filtered_counted_and_masked(tmp_path: Path) -> None:
    path = write_log(tmp_path)
    tailer = log_tailer.LogTailer((), now=lambda: datetime(2026, 3, 10, 12, 0))
    result = tailer.tail([path], path, "", False, "", 200, 60)
    assert [line["level"] for line in result["lines"]] == ["ERROR", "INFO", "WARN", "ERROR", "ERROR", "DEBUG", None]
    assert (result["errors_in_window"], result["warnings_in_window"], result["window_from_dates"]) == (1, 1, True)
    assert SECRET not in json.dumps(result)
    assert tailer.tail([path], path, SECRET[:20], False, "", 200, 60)["matched"] == 0, "hidden text cannot be searched"
    assert tailer.tail([path], path, "DZIAŁA", False, "ERROR", 200, 60)["matched"] == 1
    assert tailer.tail([path], path, r"\d\d:(30|40)", True, "", 200, 60)["matched"] == 2
    with pytest.raises(ToolExecutionError, match="ustawieniach"):
        tailer.tail([], path, "", False, "", 200, 60)


def test_catastrophic_pattern_is_stopped() -> None:
    started = time.monotonic()
    with pytest.raises(ToolExecutionError, match="zbyt długo"):
        log_tailer.regex_lines(r"(a+)+$", ["a" * 40 + "!"], seconds=1.0)
    assert time.monotonic() - started < 6
    for pattern in ("(", "x" * 201):
        with pytest.raises(ToolExecutionError):
            log_tailer.regex_lines(pattern, ["x"])


# -- cron-date-lab -------------------------------------------------------------------------------


def test_dates_and_workdays() -> None:
    lab = load("cron-date-lab")
    result = lab["difference"]("2024-01-31", "29.02.2024", True)
    assert (result["days"], result["months"], result["rest_days"]) == (29, 1, 0)
    assert lab["difference"]("2026-12-21", "2026-12-28", True)["workdays"] == 3  # 24 and 25 December are holidays
    assert lab["difference"]("2026-12-21", "2026-12-28", False)["workdays"] == 5
    assert lab["easter"](2026) == date(2026, 4, 5)
    assert lab["add_workdays"]("2026-04-03", 1, True)["date"] == "2026-04-07"
    assert "13:00" in lab["convert_time"]("2026-01-05 14:00", "Europe/Warsaw", "UTC")["to"]
    with pytest.raises(ValueError, match="strefy"):
        lab["convert_time"]("", "Mars/Baza", "UTC")


def test_cron_finds_the_next_runs() -> None:
    lab = load("cron-date-lab")
    now = datetime(2026, 1, 2, 10, 0, tzinfo=lab["zone"]("Europe/Warsaw"))  # Friday

    def runs(text: str, count: int = 3) -> list[str]:
        return [f"{run:%m-%d %H:%M}" for run in lab["cron_runs"](text, "Europe/Warsaw", count, now)]

    assert runs("0 9 * * 1-5") == ["01-05 09:00", "01-06 09:00", "01-07 09:00"]
    assert runs("*/30 10 * * *") == ["01-02 10:30", "01-03 10:00", "01-03 10:30"]
    assert runs("0 0 13 * fri") == ["01-09 00:00", "01-13 00:00", "01-16 00:00"]  # either field is enough
    assert runs("@monthly", 1) == ["02-01 00:00"]
    first = lab["cron_runs"]("30 2 29 3 *", "Europe/Warsaw", 1, now)[0]
    assert first.year == 2027, "02:30 on 29 March 2026 does not exist"
    for wrong in ("* * * *", "60 * * * *", "5-1 * * * *", "*/0 * * * *", "a * * * *"):
        with pytest.raises(ValueError):
            runs(wrong)


# -- markdown-studio -----------------------------------------------------------------------------


def test_documents_are_saved_restored_and_exported(quick: Hub, tmp_path: Path) -> None:
    quick.enable("markdown-studio")
    content = "# Tytuł\n\n<script>alert(1)</script> zażółć\n"
    saved = quick.run("markdown-studio", "save", title="Plan: 2026/Q1", content=content)
    assert quick.run("markdown-studio", "open", doc_id=saved["id"])["content"] == content
    path = Path(quick.run("markdown-studio", "export", doc_id=saved["id"])["path"])
    assert path.is_relative_to(tmp_path / "ws") and path.read_text(encoding="utf-8") == content
    quick.run("markdown-studio", "trash", doc_id=saved["id"])
    assert quick.run("markdown-studio", "list")["documents"] == []
    quick.run("markdown-studio", "trash", doc_id=saved["id"], restore=True)
    assert len(quick.run("markdown-studio", "list")["documents"]) == 1
    assert "hasło" in quick.run("markdown-studio", "save", 422, content=f"klucz {SECRET}")["detail"]


def test_spoken_commands_reach_the_new_plugins(quick: Hub) -> None:
    quick.enable("music-chord-lab", "cron-date-lab", "flashcard-deck", "qr-barcode-lab")
    planned = {
        "akord A mol": "plugin.music-chord-lab.chord", "ile dni do 2027-01-01": "plugin.cron-date-lab.difference",
        "sprawdź cron 0 9 * * 1-5": "plugin.cron-date-lab.cron", "ucz mnie fiszek": "plugin.flashcard-deck.study",
        "zrób kod qr z https://example.com": "plugin.qr-barcode-lab.encode",
    }  # fmt: skip
    for phrase, tool in planned.items():
        done = quick.wait(quick.start(phrase)["id"], "completed", "failed")
        assert done["status"] == "completed", (phrase, done.get("error"))
        assert done["steps"][0]["tool_name"] == tool


def test_risk_of_services_cannot_be_lowered(host: HostServices) -> None:
    for plugin_id, service in (("file-organizer", "files.move"), ("http-scratchpad", "http.send")):
        with pytest.raises(ToolExecutionError, match="R2"):
            host.call(plugin_id, service, {"ref": "0" * 32}, RiskLevel.R1)
    with pytest.raises(ToolExecutionError, match="dostępu"):
        host.call("habit-streak", "http.fetch", {"ref": "0" * 32}, RiskLevel.R1)
