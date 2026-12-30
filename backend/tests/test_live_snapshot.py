"""POST /api/demo/live-snapshot: real measurements, private windows stay private, nothing is written."""

from __future__ import annotations

import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import default_project_root, load_settings
from aether.core import live_snapshot as module
from aether.core.live_snapshot import app_names, code_audit, redaction_check
from aether.sandbox.validator import validate_ephemeral_script

TOKEN = "aether_live_snapshot_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
WINDOWS = [
    {"title": "main.py — tajny projekt klienta", "process_name": "Code.exe"},
    {"title": "Bank — logowanie, saldo 12 345 zł", "process_name": "chrome.exe"},
    {"title": "Moja baza haseł", "process_name": "KeePassXC.exe"},
    {"title": "Przelew od Jana", "process_name": "msedge.exe"},
    {"title": "AETHER", "process_name": "aether.exe"},
]


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(
        "aether.tools.deep_windows.Win32WindowsPlatformAdapter.list_windows", lambda self: {"windows": WINDOWS}
    )
    app = create_app(load_settings(data_dir=tmp_path, session_token=TOKEN))
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        test_client.db = tmp_path
        yield test_client


def rows(folder: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for path in folder.rglob("*.db"):
        with sqlite3.connect(path) as db:
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                out[f"{path.name}:{table}"] = db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    return out


def test_it_needs_the_session_token(client: Any) -> None:
    assert client.post("/api/demo/live-snapshot").status_code == 401


def test_snapshot_is_real_fast_and_writes_nothing(client: Any) -> None:
    xp = client.get("/api/v1/system/xp", headers=HEADERS)
    before = rows(client.db)
    started = time.monotonic()
    response = client.post("/api/demo/live-snapshot", headers=HEADERS)
    assert time.monotonic() - started < 3.0
    assert response.status_code == 200
    data = response.json()
    assert data["errors"] == {}, data["errors"]
    assert rows(client.db) == before  # no XP, events, tasks, memories or security rows
    assert client.get("/api/v1/system/xp", headers=HEADERS).json() == xp.json()

    system = data["system"]
    assert 0 <= system["cpu_percent"] <= 100 and 0 < system["ram_percent"] <= 100
    assert 0 < system["ram_used_gb"] < system["ram_total_gb"]
    assert system["disk_free_gb"] > 0 and system["processes"] > 5
    assert system["apps"] == ["Visual Studio Code", "Microsoft Edge"]

    audit = data["audit"]
    assert (audit["exit_code"], audit["ast_valid"]) == (0, True)
    assert audit["duration_ms"] > 0
    assert audit["files"]["python"] > 100 and audit["files"]["typescript"] > 50 and audit["files"]["rust"] >= 2
    assert audit["tests"] > 50

    assert data["r4"]["blocked"] is True and data["r4"]["risk"] == "R4"
    assert "R4" in data["r4"]["reason"] and data["r4"]["target"] == "lsass.exe"


def test_private_titles_never_leave_the_computer(client: Any) -> None:
    text = client.post("/api/demo/live-snapshot", headers=HEADERS).text
    for private in ("klienta", "saldo", "haseł", "Jana", "KeePass"):
        assert private not in text


def test_sensitive_windows_are_counted_not_named() -> None:
    names, hidden = app_names(WINDOWS)
    assert "KeePassXC" not in names and hidden >= 1
    many = [{"title": "x", "process_name": f"Program{i}.exe"} for i in range(9)]
    assert app_names(many) == ([f"Program{i}" for i in range(5)], 0)


def test_masking_is_done_by_the_real_shield() -> None:
    result = redaction_check()
    assert "9941" in result["before"] and result["masked"]
    assert "[REDACTED]" in result["after"] and "aether_demo_fake_key" not in result["after"]


def test_audit_matches_git() -> None:
    root = default_project_root()
    if not (root / ".git").exists():
        pytest.skip("brak repozytorium git")

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()

    audit = code_audit(root)
    assert audit["commit"] == git("rev-parse", "HEAD")[:7]
    assert audit["branch"] == (git("branch", "--show-current") or None)
    assert audit["packages"] == audit["verified_packages"] > 0


def test_audit_script_passes_the_ordinary_rules_and_survives_an_empty_folder(tmp_path: Path) -> None:
    checked = validate_ephemeral_script(module.AUDIT_SCRIPT, modifies_files=False)
    assert checked.valid and not checked.detected_file_modification
    empty = code_audit(tmp_path)
    assert empty["branch"] is None and empty["commit"] is None and empty["packages"] == 0


def test_one_broken_or_slow_part_does_not_spoil_the_rest(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_adapter: Any) -> dict[str, Any]:
        raise OSError("licznik")

    monkeypatch.setattr(module, "system_telemetry", broken)
    monkeypatch.setattr(module, "code_audit", lambda _root: time.sleep(4) or {})
    started = time.monotonic()
    data = client.post("/api/demo/live-snapshot", headers=HEADERS).json()
    assert time.monotonic() - started < 3.0
    assert data["system"] is None and data["audit"] is None
    assert data["errors"] == {"system": "OSError", "audit": "timeout"}
    assert data["redaction"]["masked"] and data["r4"]["blocked"]
