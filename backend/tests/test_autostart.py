"""Windows autostart: no development builds, clean-up of old entries, readiness endpoint. The registry is a mock."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.autostart import (
    AutostartError,
    AutostartService,
    MemoryRunRegistry,
    is_development_path,
    program_of,
)

TOKEN = "aether_autostart_test_token_012345"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
DEBUG_ENTRY = r"C:\Users\x\AETHER\apps\desktop\src-tauri\target\debug\aether-desktop-shell.exe --background"


@pytest.fixture
def release(tmp_path: Path) -> str:
    exe = tmp_path / "Program Files" / "AETHER" / "aether-desktop-shell.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    return str(exe)


@pytest.mark.parametrize(
    ("path", "expected"),
    [(r"C:\a\src-tauri\target\debug\x.exe", True), ("c:/a/TARGET/Debug/x.exe", True),
     (r"C:\a\target\release\x.exe", False), (r"C:\debug\target\x.exe", False)],
)  # fmt: skip
def test_debug_path_is_recognized(path: str, expected: bool) -> None:
    assert is_development_path(path) is expected


def test_program_is_read_from_quoted_and_bare_commands() -> None:
    assert program_of(r'"C:\Program Files\A\a.exe" --background') == r"C:\Program Files\A\a.exe"
    assert program_of(r"C:\Program Files\A\a.exe --background") == r"C:\Program Files\A\a.exe"


def test_release_build_is_registered_quoted_and_hidden(release: str) -> None:
    registry = MemoryRunRegistry()
    service = AutostartService(registry, executable=release)
    assert service.set_enabled(True)["enabled"] is True
    assert registry.values == {"AETHER": f'"{release}" --background'}
    registry.disabled.add("AETHER")
    status = service.status()
    assert status["disabled_in_task_manager"] is True and status["enabled"] is False
    assert service.set_enabled(True)["enabled"] is True
    assert service.set_enabled(False)["enabled"] is False and registry.values == {}


@pytest.mark.parametrize(
    "service",
    [AutostartService(MemoryRunRegistry(), executable=r"C:\x\src-tauri\target\debug\aether-desktop-shell.exe"),
     AutostartService(MemoryRunRegistry(), executable=r"C:\x\aether.exe", development=True),
     AutostartService(MemoryRunRegistry())],
)  # fmt: skip
def test_development_build_and_browser_are_never_written(service: AutostartService) -> None:
    assert service.status()["blocked_reason"]
    with pytest.raises(AutostartError):
        service.set_enabled(True)
    assert service.status()["command"] is None


def test_repair_removes_only_broken_and_legacy_entries(release: str) -> None:
    registry = MemoryRunRegistry(
        {"AETHER": DEBUG_ENTRY, "JARVIS_AI": "pythonw jarvis.py", "JARVIS_ClapListener": "x.vbs", "Steam": "steam.exe"}
    )
    service = AutostartService(registry, executable=release)
    assert {entry["name"] for entry in service.status()["stale"]} == {"AETHER", "JARVIS_AI", "JARVIS_ClapListener"}
    assert service.repair() == ["AETHER", "JARVIS_AI", "JARVIS_ClapListener"]
    assert registry.values == {"Steam": "steam.exe"}
    service.set_enabled(True)
    assert service.repair() == [] and "AETHER" in registry.values
    Path(release).unlink()
    assert "już nie ma" in service.status()["stale"][0]["problem"]


def test_api_blocks_debug_and_repairs_only_with_r2(tmp_path: Path) -> None:
    registry = MemoryRunRegistry({"AETHER": DEBUG_ENTRY, "OneDrive": "x"})
    app = create_app(
        load_settings(data_dir=tmp_path / "data", session_token=TOKEN),
        autostart=AutostartService(registry, executable=DEBUG_ENTRY.removesuffix(" --background")),
    )
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=HEADERS) as client:
        assert client.get("/api/v1/system/autostart").json()["enabled"] is False
        refused = client.post("/api/v1/system/desktop-settings", json={"autostart_enabled": True})
        assert refused.status_code == 409 and "tauri build" in refused.json()["detail"]
        assert client.post("/api/v1/system/autostart/repair", json={}).status_code == 403
        assert "AETHER" in registry.values
        fixed = client.post("/api/v1/system/autostart/repair", json={"confirmed_risk": "R2"}).json()
        assert fixed["removed"] == ["AETHER"] and fixed["stale"] == []
        assert registry.values == {"OneDrive": "x"}


def test_readiness_endpoint_needs_no_token(tmp_path: Path) -> None:
    app = create_app(load_settings(data_dir=tmp_path / "data", session_token=TOKEN))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/v1/system/autostart").status_code == 401
