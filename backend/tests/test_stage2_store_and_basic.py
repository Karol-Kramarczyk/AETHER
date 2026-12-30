"""Stage 2 tests: 7 new .aext packages, dev-monitor R3/R4 gates, slash modes, Personas, XP, Scratchpad, Auto-DND, and Hej AETHER."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.ai.prompts.system import build_chat_system_prompt
from aether.api.server import create_app
from aether.computer.backend import Window
from aether.config.settings import load_settings
from aether.core.window_context import WindowContext
from aether.database.sqlite_store import SQLiteStore
from aether.extensions.installer import compute_file_sha256, validate_archive_safety
from aether.extensions.models import ExtensionManifest, required_install_risk
from aether.voice.standby import matches_wake_phrase
from aether.voice.wake_word import OpenWakeWordAdapter

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "catalog"
TOKEN = "aether_stage2_test_token_0123456789abcdef"
HEADERS = {"Authorization": f"Bearer {TOKEN}", "X-Aether-UI": "1"}

NEW_SEVEN_IDS = (
    "dev-monitor",
    "offline-inspector",
    "regex-cron-lab",
    "arcade-timer",
    "ear-circle",
    "maker-calc",
    "blitz-notes",
)


def _make_client(tmp_path: Path) -> TestClient:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        session_token=TOKEN,
    )
    app = create_app(
        settings=settings,
        catalog_dir=CATALOG_DIR,
        extensions_root=tmp_path / "extensions",
    )
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_seven_new_aext_packages_manifest_sha256_safety_and_risk() -> None:
    catalog = json.loads((CATALOG_DIR / "catalog.json").read_text(encoding="utf-8"))
    by_id = {entry["id"]: entry for entry in catalog["extensions"]}

    for ext_id in NEW_SEVEN_IDS:
        assert ext_id in by_id, f"Missing {ext_id} in catalog.json"
        entry = by_id[ext_id]
        assert entry["installable"] is True
        assert entry["ui_mode"] == "sandbox_html"
        pkg_path = CATALOG_DIR / entry["package_file"]
        assert pkg_path.is_file(), f"Missing package archive {pkg_path}"

        # SHA-256 matches catalog digest
        assert compute_file_sha256(pkg_path) == entry["sha256"]
        # Archive is free of zip-slip, symlinks, and zip bombs
        validate_archive_safety(pkg_path)

        with zipfile.ZipFile(pkg_path, "r") as zf:
            manifest = ExtensionManifest.model_validate(
                json.loads(zf.read("manifest.json").decode("utf-8"))
            )
            assert manifest.schema_version == "2.0"
            assert manifest.id == ext_id
            assert manifest.ui_mode == "sandbox_html"
            assert manifest.entry_ui == "ui/index.html"
            assert "ui/index.html" in zf.namelist()
            if ext_id == "dev-monitor":
                assert manifest.max_risk == "R3"
                assert required_install_risk(manifest) == "R3"
                assert manifest.entry_backend == "plugin.py"
                assert "plugin.py" in zf.namelist()
            else:
                assert manifest.max_risk == "R0"
                assert required_install_risk(manifest) == "R2"
                assert manifest.permissions == []


def test_dev_monitor_snapshot_r3_gate_and_r4_critical_process_denylist(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Install dev-monitor requires R3 consent
        r_deny = client.post(
            "/api/extensions/install",
            json={"extension_id": "dev-monitor", "action": "confirm", "consent_level": "R2"},
            headers=HEADERS,
        )
        assert r_deny.status_code == 403

        r_ok = client.post(
            "/api/extensions/install",
            json={"extension_id": "dev-monitor", "action": "confirm", "consent_level": "R3"},
            headers=HEADERS,
        )
        assert r_ok.status_code == 200

        # R0 snapshot runs without extra confirmation
        snap = client.post(
            "/api/extensions/dev-monitor/run",
            json={"tool": "snapshot", "args": {"limit": 10}},
            headers=HEADERS,
        )
        assert snap.status_code == 200
        res = snap.json()["result"]
        assert "ports" in res and "processes" in res

        # R3 terminate_process without confirmed_risk is rejected (403)
        no_confirm = client.post(
            "/api/extensions/dev-monitor/run",
            json={"tool": "terminate_process", "args": {"pid": 999999, "process_name": "dummy.exe"}},
            headers=HEADERS,
        )
        assert no_confirm.status_code == 403

        # R4 hard block for critical Windows processes even WITH confirmed_risk="R3"
        for crit_pid, crit_name in ((4, "System"), (1234, "explorer.exe"), (2345, "csrss.exe"), (os.getpid(), "python.exe")):
            blocked = client.post(
                "/api/extensions/dev-monitor/run",
                json={
                    "tool": "terminate_process",
                    "args": {"pid": crit_pid, "process_name": crit_name},
                    "confirmed_risk": "R3",
                },
                headers=HEADERS,
            )
            assert blocked.status_code == 403
            assert "R4" in blocked.json()["detail"]


def test_dev_monitor_consent_is_bound_to_the_real_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The page in the sandbox names the process, so a wrong name must not reach another PID."""
    names = {4321: "code.exe", 4322: "lsass.exe"}
    monkeypatch.setattr("aether.extensions.manager.running_process_name", names.get)
    started: list[Any] = []
    monkeypatch.setattr(
        "aether.extensions.manager.execute_plugin_tool",
        lambda *args, **_kwargs: (started.append(args), (True, {"terminated": True}, None))[1],
    )
    with _make_client(tmp_path) as client:
        client.post(
            "/api/extensions/install",
            json={"extension_id": "dev-monitor", "action": "confirm", "consent_level": "R3"},
            headers=HEADERS,
        )

        def kill(pid: int, name: str) -> Any:
            body = {"tool": "terminate_process", "args": {"pid": pid, "process_name": name}, "confirmed_risk": "R3"}
            return client.post("/api/extensions/dev-monitor/run", json=body, headers=HEADERS)

        for pid, name, expected in ((4321, "notepad.exe", "code.exe"), (4321, "", "code.exe"), (4322, "notepad.exe", "R4")):
            refused = kill(pid, name)
            assert refused.status_code == 403 and expected in refused.json()["detail"]
        assert started == []
        assert kill(4321, "Code.exe").status_code == 200 and len(started) == 1


def test_personas_chat_modes_xp_scratchpad_and_extension_state(tmp_path: Path) -> None:
    # Verify system prompt directives for personas and /rubberduck, /roast-code, /decide
    p_duck = build_chat_system_prompt("short", persona="senior_dev", chat_mode="rubberduck")
    assert "Senior Dev" in p_duck and "TRYB KACZUSZKI" in p_duck
    p_roast = build_chat_system_prompt("short", persona="minimal", chat_mode="roast_code")
    assert "Minimal" in p_roast and "ROAST CODE" in p_roast
    p_decide = build_chat_system_prompt("short", persona="nauczyciel", chat_mode="decide")
    assert "Nauczyciel" in p_decide and "TRYB DECYZJI" in p_decide

    with _make_client(tmp_path) as client:
        # Persona persistence in SQLite
        st0 = client.get("/api/v1/ai/status", headers=HEADERS).json()
        assert st0["persona"] == "konkret"
        st1 = client.post("/api/v1/ai/config", json={"persona": "senior_dev"}, headers=HEADERS).json()
        assert st1["persona"] == "senior_dev"

        # XP & Streak
        xp0 = client.get("/api/v1/system/xp", headers=HEADERS).json()
        assert xp0["xp"] == 0 and xp0["level"] == 1
        xp1 = client.post("/api/v1/system/xp/award", json={"source": "blitz"}, headers=HEADERS).json()
        assert xp1["xp"] == 20 and xp1["streak_days"] == 1
        xp2 = client.post("/api/v1/system/xp/award", json={"source": "mode"}, headers=HEADERS).json()
        assert xp2["xp"] == 30 and xp2["counts"]["mode"] == 1

        # Scratchpad persistence in SQLite
        assert client.get("/api/v1/scratchpad", headers=HEADERS).json()["content"] == ""
        saved = client.put("/api/v1/scratchpad", json={"content": "**Notatka** testowa"}, headers=HEADERS)
        assert saved.status_code == 200
        assert client.get("/api/v1/scratchpad", headers=HEADERS).json()["content"] == "**Notatka** testowa"

        # Extension state persistence + secret blocking
        client.post(
            "/api/extensions/install",
            json={"extension_id": "arcade-timer", "action": "confirm", "consent_level": "R2"},
            headers=HEADERS,
        )
        put_ok = client.put(
            "/api/extensions/arcade-timer/state",
            json={"state": {"times": [1234, 1180], "bestArcade": 90}},
            headers=HEADERS,
        )
        assert put_ok.status_code == 200
        assert client.get("/api/extensions/arcade-timer/state", headers=HEADERS).json()["state"]["bestArcade"] == 90

        put_secret = client.put(
            "/api/extensions/arcade-timer/state",
            json={"state": {"leaked": "AIza" + "SyDummySecretKey12345678901234567"}},
            headers=HEADERS,
        )
        assert put_secret.status_code == 422


def test_fullscreen_auto_dnd_and_hej_aether_wake_phrases(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "dnd.db")
    store.initialize()

    class _FakeBackend:
        def __init__(self, win: Window | None) -> None:
            self.win = win

        def user_window(self) -> Window | None:
            return self.win

        def monitors(self) -> list[tuple[int, int, int, int]]:
            return [(0, 0, 1920, 1080)]

    backend = _FakeBackend(Window(1, "Cyberpunk 2077", "Cyberpunk2077.exe", rect=(0, 0, 1920, 1080)))
    ctx = WindowContext(store, backend)  # type: ignore[arg-type]
    ctx.poll()
    dnd = ctx.dnd()
    assert dnd["active"] is True
    assert dnd["auto_fullscreen"] is True

    # Disabling auto_dnd_fullscreen turns off auto-DND
    store.set_setting("desktop.auto_dnd_fullscreen", "false")
    ctx.poll()
    assert ctx.dnd()["active"] is False

    # Hej AETHER + short alias AETHER matching & zero "Jarvis" in wake_word capability
    assert matches_wake_phrase("Hej AETHER") is True
    assert matches_wake_phrase("hej aether, ustaw timer") is True
    assert matches_wake_phrase("AETHER", allow_short_alias=True) is True
    assert matches_wake_phrase("AETHER, otwórz notatnik", allow_short_alias=True) is True
    assert matches_wake_phrase("AETHER", allow_short_alias=False) is False

    adapter = OpenWakeWordAdapter()
    cap = adapter.capability()
    assert "jarvis" not in (cap.reason or "").lower()


def test_wake_word_says_when_its_model_does_not_know_the_phrase(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aether.voice.wake_word.importlib.util.find_spec", lambda _name: object())
    monkeypatch.setattr(OpenWakeWordAdapter, "_models_present", lambda _self: True)
    monkeypatch.setattr(OpenWakeWordAdapter, "_resolve_model_target", lambda _self: "hey_jarvis")
    reason = OpenWakeWordAdapter().capability().reason or ""
    assert "nie zna frazy" in reason and "tryb uśpienia" in reason and "jarvis" not in reason.lower()
    monkeypatch.setattr(OpenWakeWordAdapter, "_resolve_model_target", lambda _self: str(tmp_path / "hej_aether.onnx"))
    assert "własny model" in (OpenWakeWordAdapter().capability().reason or "")
