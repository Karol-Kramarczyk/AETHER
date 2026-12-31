"""XP economy, the Ultra gate in the backend, and what Ultra extensions may ask AETHER to do."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.knowledge_graph import build_graph
from aether.core.language import LanguageService
from aether.core.xp_stats import DAILY_LIMIT, SETTING_XP_STATE, ULTRA_PRICES, XPError, XPService
from aether.database.sqlite_store import SQLiteStore
from aether.extensions.host_bridge import ACTIONS

TOKEN = "aether_xp_ultra_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
REPO = Path(__file__).resolve().parents[2]


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0
        self.day = date(2026, 12, 28)

    def service(self, store: SQLiteStore) -> XPService:
        return XPService(store, clock=lambda: self.now, today=lambda: self.day)


@pytest.fixture
def store(tmp_path: Path) -> SQLiteStore:
    store = SQLiteStore(tmp_path / "xp.db")
    store.initialize()
    return store


def make_client(tmp_path: Path, **options: Any) -> TestClient:
    settings = load_settings(data_dir=tmp_path / "data", session_token=TOKEN, project_root=tmp_path)
    app = create_app(
        settings=settings, extensions_root=tmp_path / "extensions", catalog_dir=REPO / "catalog", **options
    )
    return TestClient(app, base_url="http://127.0.0.1:8765", headers=HEADERS)


def give_xp(client: TestClient, points: int) -> None:
    client.app.state.store.set_setting(SETTING_XP_STATE, json.dumps({"xp": points}))  # type: ignore[attr-defined]


def install(client: TestClient, ext_id: str) -> Any:
    return client.post(
        "/api/extensions/install", json={"extension_id": ext_id, "action": "confirm", "consent_level": "R3"}
    )


def test_cooldown_daily_limits_and_streak(store: SQLiteStore) -> None:
    clock = Clock()
    xp = clock.service(store)
    assert xp.award("blitz")["awarded"] == 20
    assert xp.award("blitz") | {"history": 0} == xp.snapshot() | {"awarded": 0, "reason": "cooldown", "history": 0}
    for _ in range(2):
        clock.now += 61
        assert xp.award("blitz")["awarded"] == 20
    clock.now += 61
    assert xp.award("blitz")["reason"] == "daily_limit"

    clock.day, clock.now = date(2026, 12, 29), clock.now + 86_400
    second = xp.award("brief")
    assert (second["awarded"], second["streak_days"]) == (20, 2)  # 10 for the brief and 10 for the second day
    assert [entry["source"] for entry in second["history"][:2]] == ["brief", "streak"]
    clock.day = date(2026, 12, 31)
    assert xp.award("brief")["streak_days"] == 1


def test_one_day_never_gives_more_than_the_limit(store: SQLiteStore) -> None:
    clock = Clock()
    xp = clock.service(store)
    for source in ("focus", "task", "routine", "blitz", "mode", "brief"):
        for _ in range(6):
            clock.now += 700
            xp.award(source)  # type: ignore[arg-type]
    assert xp.snapshot()["xp"] == xp.snapshot()["today_points"] == DAILY_LIMIT


def test_unlocking_spends_once_and_never_goes_below_zero(store: SQLiteStore) -> None:
    xp = Clock().service(store)
    store.set_setting(SETTING_XP_STATE, json.dumps({"xp": 250, "streak_days": 1}))  # as saved before the shop existed
    with pytest.raises(XPError, match="Brakuje 50 XP"):
        xp.unlock("ultra-command-center", 300)
    for _ in range(2):
        state = xp.unlock("ultra-orb-forge", 200)
        assert (state["xp_total"], state["xp_spent"], state["xp_available"]) == (250, 200, 50)
    assert state["unlocked"] == ["ultra-orb-forge"] and state["history"][0]["points"] == -200


def test_damaged_state_is_not_fatal(store: SQLiteStore) -> None:
    for damaged in ("{", "[]", '{"xp": "x", "unlocked": [], "daily": {"counts": null}, "history": 3}'):
        store.set_setting(SETTING_XP_STATE, damaged)
        assert XPService(store).award("blitz")["xp"] == 20


def test_client_cannot_set_points_or_claim_backend_sources(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        for body in ({"source": "blitz", "points": 100}, {"source": "task"}, {"source": "brief"}):
            assert client.post("/api/v1/system/xp/award", json=body).status_code == 422


def test_prices_match_the_catalog_and_the_packages_declare_known_actions() -> None:
    catalog = json.loads((REPO / "catalog" / "catalog.json").read_text("utf-8"))["extensions"]
    ultra = {entry["id"]: entry for entry in catalog if entry.get("xp_cost")}
    assert {key: entry["xp_cost"] for key, entry in ultra.items()} == ULTRA_PRICES
    for entry in ultra.values():
        assert entry["ui_mode"] == "sandbox_html" and set(entry["host_services"]) <= set(ACTIONS)
    assert all(entry["name_en"] and entry["description_en"] for entry in catalog)


def test_ultra_cannot_be_installed_without_xp(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        for ext_id, price in ULTRA_PRICES.items():
            for action in ("preview", "confirm"):
                refused = client.post(
                    "/api/extensions/install", json={"extension_id": ext_id, "action": action, "consent_level": "R3"}
                )
                assert refused.status_code in {400, 403} and str(price) in refused.json()["detail"]
            assert client.post(f"/api/extensions/{ext_id}/unlock").status_code == 409
        assert client.get("/api/extensions/installed").json()["total"] == 0

        give_xp(client, 210)
        assert client.post("/api/extensions/ultra-orb-forge/unlock").json()["xp_available"] == 10
        items = {e["id"]: e for e in client.get("/api/extensions/catalog?category=ultra").json()["extensions"]}
        assert set(items) == set(ULTRA_PRICES)
        assert items["ultra-orb-forge"]["unlocked"] and not items["ultra-macro-studio"]["unlocked"]
        # XP replaces nothing: the consent is still needed.
        no_consent = client.post(
            "/api/extensions/install", json={"extension_id": "ultra-orb-forge", "action": "confirm"}
        )
        assert no_consent.status_code in {400, 403}
        assert install(client, "ultra-orb-forge").status_code == 200
        assert client.post("/api/extensions/reflex-pulse/unlock").status_code == 400


def test_a_foreign_catalog_cannot_make_ultra_free(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        entry = next(
            e
            for e in json.loads((REPO / "catalog" / "catalog.json").read_text("utf-8"))["extensions"]
            if e["id"] == "ultra-orb-forge"
        )
        cache = client.app.state.extension_manager._store_cache_dir  # type: ignore[attr-defined]
        cache.mkdir(parents=True, exist_ok=True)
        fake = {"schema_version": "1.0", "extensions": [entry | {"version": "9.0.0", "xp_cost": 0}]}
        (cache / "catalog.json").write_text(json.dumps(fake), "utf-8")
        assert "200 XP" in install(client, "ultra-orb-forge").json()["detail"]


@pytest.fixture
def ultra(tmp_path: Path) -> Any:
    with make_client(tmp_path) as client:
        give_xp(client, 1400)
        for ext_id in ULTRA_PRICES:
            assert client.post(f"/api/extensions/{ext_id}/unlock").status_code == 200
            assert install(client, ext_id).status_code == 200, ext_id
        yield client


def act(client: TestClient, ext_id: str, action: str, args: dict[str, Any] | None = None, **more: Any) -> Any:
    return client.post(f"/api/extensions/{ext_id}/host-action", json={"action": action, "args": args or {}, **more})


def test_orb_look_is_limited_to_the_list_and_reset_with_the_extension(ultra: TestClient) -> None:
    look = {"skin": "solar-ember", "eyes": "round"}
    assert act(ultra, "ultra-orb-forge", "orb_style", look).json()["result"] == look
    saved = ultra.get("/api/v1/system/desktop-settings").json()
    assert (saved["orb_skin"], saved["orb_eye_style"]) == ("solar-ember", "round")
    assert act(ultra, "ultra-orb-forge", "orb_style", {"skin": "url(x)", "eyes": "round"}).status_code == 403
    assert act(ultra, "ultra-macro-studio", "orb_style", look).status_code == 403  # not declared
    assert act(ultra, "reflex-pulse", "orb_style", look).status_code == 404
    ultra.delete("/api/extensions/ultra-orb-forge")
    assert ultra.get("/api/v1/system/desktop-settings").json()["orb_skin"] == "default"


def test_metrics_and_disabled_extension(ultra: TestClient) -> None:
    reading = act(ultra, "ultra-command-center", "metrics").json()["result"]
    assert 0 <= reading["ram_percent"] <= 100 and "gpu" in reading
    ultra.post("/api/extensions/ultra-command-center/toggle", json={"enabled": False})
    assert act(ultra, "ultra-command-center", "metrics").status_code == 403


def test_steps_need_consent_and_closing_needs_r3(ultra: TestClient) -> None:
    calm = {"title": "Skupienie", "steps": [{"kind": "dnd", "enabled": True}, {"kind": "sound", "preset": "rain"}]}
    preview = act(ultra, "ultra-command-center", "run_steps", calm, preview=True).json()
    assert preview["risk"] == "R2" and preview["steps"][0]["title"] == "Włącz „Nie przeszkadzać”"
    assert act(ultra, "ultra-command-center", "run_steps", calm).status_code == 403
    assert not ultra.app.state.window_context.dnd()["manual"]  # type: ignore[attr-defined]
    done = act(ultra, "ultra-command-center", "run_steps", calm, confirmed_risk="R2").json()
    assert done["result"]["sound"] == "rain" and done["task"] is None
    assert ultra.app.state.window_context.dnd()["manual"]  # type: ignore[attr-defined]

    closing = {"title": "Gra", "steps": [{"kind": "close", "process": "no-such-program-zz.exe"}]}
    assert act(ultra, "ultra-command-center", "run_steps", closing, preview=True).json()["risk"] == "R3"
    assert act(ultra, "ultra-command-center", "run_steps", closing, confirmed_risk="R2").status_code == 403


@pytest.mark.parametrize("name", ["explorer.exe", "csrss", "lsass.exe"])
def test_windows_processes_are_blocked_even_with_r3(ultra: TestClient, name: str) -> None:
    plan = {"title": "x", "steps": [{"kind": "dnd", "enabled": True}, {"kind": "close", "process": name}]}
    refused = act(ultra, "ultra-macro-studio", "run_steps", plan, confirmed_risk="R3")
    assert refused.status_code == 403 and "R4" in refused.json()["detail"]
    assert not ultra.app.state.window_context.dnd()["manual"]  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "step",
    [
        {"kind": "app", "app": "powershell"},
        {"kind": "url", "url": "file:///C:/Windows"},
        {"kind": "url", "url": "javascript:alert(1)"},
        {"kind": "tool", "tool": "sandbox.run"},
        {"kind": "close", "process": "a.exe & del"},
        {"kind": "volume", "volume": 400},
    ],
)
def test_unknown_or_unsafe_steps_are_refused(ultra: TestClient, step: dict[str, Any]) -> None:
    plan = {"title": "x", "steps": [step]}
    assert act(ultra, "ultra-macro-studio", "run_steps", plan, confirmed_risk="R3").status_code == 403


def test_macro_becomes_an_ordinary_task(ultra: TestClient) -> None:
    steps = [{"kind": "brief"}, {"kind": "timer", "minutes": 5, "text": "Herbata"}]
    done = act(ultra, "ultra-macro-studio", "run_steps", {"title": "Rano", "steps": steps}, confirmed_risk="R2").json()
    assert done["task"]["command"] == "Makro: Rano"
    task = ultra.get(f"/api/v1/tasks/{done['task']['id']}").json()
    assert "Szybki raport dnia" in json.dumps(task, ensure_ascii=False)


def test_knowledge_graph_links_by_topic_after_consent(ultra: TestClient) -> None:
    app = ultra.app.state  # type: ignore[attr-defined]
    app.host_services.notes.save("Drukarka Voron wymaga kalibracji ekstrudera")
    app.host_services.notes.save("Kalibracja ekstrudera: 100 mm filamentu")
    app.host_services.notes.save("Przepis na pierogi babci")
    app.store.set_setting("assistant.scratchpad", "Kupić pierogi i twaróg na przepis\n\nhasło: Tajne12345!")
    assert act(ultra, "ultra-second-brain", "knowledge_graph").status_code == 403
    graph = act(ultra, "ultra-second-brain", "knowledge_graph", confirmed_risk="R2").json()["result"]
    assert "Tajne" not in json.dumps(graph, ensure_ascii=False)
    groups: dict[int, set[str]] = {}
    for node in graph["nodes"]:
        groups.setdefault(node["cluster"], set()).add(node["title"].split()[0].rstrip(":"))
    assert {frozenset(group) for group in groups.values()} == {
        frozenset({"Drukarka", "Kalibracja"}),
        frozenset({"Przepis", "Kupić"}),
    }


def test_empty_knowledge_graph(store: SQLiteStore) -> None:
    assert build_graph(store, []) == {"nodes": [], "links": []}


def test_language_order(store: SQLiteStore) -> None:
    def service(installer: str | None, system: str) -> LanguageService:
        return LanguageService(store, installer=lambda: installer, system=lambda: system)  # type: ignore[arg-type,return-value]

    assert service(None, "en").snapshot() == {"choice": "auto", "language": "en", "source": "system"}
    assert service("pl", "en").snapshot()["source"] == "installer"
    assert service("pl", "en").current() == "pl"
    assert service("pl", "pl").choose("en") == {"choice": "en", "language": "en", "source": "user"}
    assert service("pl", "pl").choose("auto")["language"] == "pl"


def test_language_reaches_the_store_voice_and_ai(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        assert client.put("/api/v1/system/language", json={"choice": "de"}).status_code == 422
        assert client.put("/api/v1/system/language", json={"choice": "en"}).json()["language"] == "en"
        names = {e["id"]: e["name"] for e in client.get("/api/extensions/catalog").json()["extensions"]}
        assert names["ultra-second-brain"] == "Second Brain" and names["dev-monitor"] == "Ports & Processes"
        assert install(client, "dev-monitor").status_code == 200
        assert client.get("/api/extensions/installed").json()["extensions"][0]["name"] == "Ports & Processes"
        state = client.app.state  # type: ignore[attr-defined]
        assert state.voice_engine.language() == "en" and state.ai_engine.language() == "en"
        _id, _message, prompt = state.ai_engine._build_prompt_messages("hello", conversation_id="c1")
        assert "Always answer in English" in prompt[0].content


def test_one_off_ai_instructions_follow_the_interface_language():
    from aether.ai.prompts.system import in_language

    assert in_language("Streść po polsku.", "pl") == "Streść po polsku."
    assert "in English" in in_language("Streść po polsku.", "en")


def test_the_packaged_shell_asks_for_an_existing_frame_address():
    import re
    from pathlib import Path

    from aether.api.extensions import router

    source = Path(__file__).resolve().parents[2] / "apps/desktop/src-tauri/src/extension_frame.rs"
    address = re.search(r'\{backend_url\}(/[^"]+)"', source.read_text("utf-8")).group(1)
    assert address.replace("{id}", "{extension_id}") in {route.path for route in router.routes}
