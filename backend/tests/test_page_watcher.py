"""Page Watcher (`page-watcher.aext`): Shopify variants, JSON-LD/text/price rules, strict SSRF, no-spam, Kill-Switch."""

from __future__ import annotations

import json
import random
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.database.sqlite_store import CURRENT_SCHEMA_VERSION, SQLiteStore
from aether.extensions.page_watcher import (
    AddRuleOp,
    CheckNowOp,
    ConfigOp,
    PageWatcher,
    PageWatcherArgs,
    PageWatcherError,
    ResumeRuleOp,
    evaluate_html_page,
    evaluate_shopify_json,
    parse_shopify_target,
    validate_public_https_url,
)

REPO = Path(__file__).resolve().parents[2]
TOKEN = "aether_page_watcher_test_token_0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PUBLIC_DNS = lambda host: ["93.184.216.34"]  # noqa: E731


def _make_watcher(
    tmp_path: Path,
    *,
    handler: Any,
    webhook_handler: Any = None,
    dns_resolver: Any = PUBLIC_DNS,
    startup_delay_seconds: float = 0.01,
) -> tuple[PageWatcher, list[tuple[str, str]], list[httpx.Request]]:
    store = SQLiteStore(tmp_path / "pw.db")
    store.initialize()
    secrets = SecretStore(tmp_path / "secrets")
    said: list[tuple[str, str]] = []
    webhook_posts: list[httpx.Request] = []

    def _wh(request: httpx.Request) -> httpx.Response:
        webhook_posts.append(request)
        if webhook_handler is not None:
            return webhook_handler(request)
        return httpx.Response(200, text="ok")

    watcher = PageWatcher(
        store,
        secrets,
        is_extension_enabled=lambda: True,
        speak=lambda text, lang: said.append((text, lang)),
        quiet=lambda: False,
        language=lambda: "pl",
        voice_enabled=lambda: True,
        http_transport=httpx.MockTransport(handler),
        webhook_transport=httpx.MockTransport(_wh),
        dns_resolver=dns_resolver,
        rng=random.Random(42),
        startup_delay_seconds=startup_delay_seconds,
    )
    return watcher, said, webhook_posts


# --- 1. SSRF protection -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/products/widget",
        "https://127.0.0.1/products/widget",
        "https://127.0.0.2:443/products/widget",
        "https://192.168.1.50/products/widget",
        "https://10.0.0.1/products/widget",
        "https://172.16.0.10/products/widget",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/products/widget",
        "https://localhost/products/widget",
        "https://printer.local/products/widget",
        "https://user:pass@example.com/products/widget",
        "file:///c:/windows/win.ini",
        "",
    ],
)
def test_ssrf_blocks_http_local_and_private_urls(url: str) -> None:
    with pytest.raises(PageWatcherError):
        validate_public_https_url(url, dns_resolver=PUBLIC_DNS)


@pytest.mark.parametrize("bad_ip", ["127.0.0.1", "10.1.2.3", "172.16.5.9", "192.168.0.1", "169.254.169.254", "::1"])
def test_ssrf_blocks_dns_resolving_to_private_or_loopback(bad_ip: str) -> None:
    with pytest.raises(PageWatcherError):
        validate_public_https_url("https://rebind.example/products/item", dns_resolver=lambda _h: [bad_ip])


def test_ssrf_accepts_public_https_url() -> None:
    target = validate_public_https_url(
        "https://shop.example/products/aurora-keycap?variant=54996857389398",
        dns_resolver=PUBLIC_DNS,
    )
    assert target.host == "shop.example"
    assert target.resolved_ips == ("93.184.216.34",)


def test_ssrf_blocks_redirect_to_local_network(tmp_path: Path) -> None:
    def _redirect(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret"})

    watcher, _, _ = _make_watcher(tmp_path, handler=_redirect)
    with pytest.raises(PageWatcherError):
        watcher.probe_url("https://shop.example/item")


# --- 2. Shopify /products/<handle>.js exact variant matching ------------------------------------


def test_shopify_variant_parser_matches_exact_variant_id_and_transitions_sold_out_to_in_stock(
    tmp_path: Path,
) -> None:
    url = "https://shop.example/products/mechanical-kit?variant=54996857389398"
    parsed = parse_shopify_target(url)
    assert parsed is not None
    assert parsed.js_url == "https://shop.example/products/mechanical-kit.js"
    assert parsed.variant_id == "54996857389398"

    stock_state = {"available": False}

    def _shopify_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://shop.example/products/mechanical-kit.js"
        payload = {
            "title": "Mechanical Kit Pro",
            "currency": "PLN",
            "available": True,  # other variant is available, target variant starts sold out
            "price": 49900,
            "variants": [
                {"id": 11111111111111, "title": "Silver", "available": True, "price": 49900},
                {
                    "id": 54996857389398,
                    "title": "Obsidian Violet",
                    "available": stock_state["available"],
                    "price": 54900,
                },
            ],
        }
        return httpx.Response(200, json=payload)

    watcher, said, webhook_posts = _make_watcher(tmp_path, handler=_shopify_handler)
    watcher.save_user_config(speak_in_dnd=True, webhook_url="https://ntfy.sh/aether-stock-test")

    rule_id = watcher.add_rule(
        AddRuleOp(
            op="add",
            url=url,
            name="Mój Kit",
            mode="auto",
            interval_minutes=5,
            tts_phrase="Wariant Obsidian Violet jest już dostępny!",
        )
    )
    # 1st check: target variant 54996857389398 is sold out (even though another variant is available)
    row = watcher.check_rule(rule_id)
    assert row is not None
    assert row["status"] == "out_of_stock"
    assert row["detected_variant"] == "Obsidian Violet"
    assert row["detected_price"] == "549.00 PLN"
    assert said == []
    assert watcher.status()["alert"] is None

    # 2nd check: target variant flips to available -> triggers alert, custom TTS, and ntfy push ONCE
    stock_state["available"] = True
    row2 = watcher.check_rule(rule_id)
    assert row2 is not None
    assert row2["status"] == "triggered"
    assert said == [("Wariant Obsidian Violet jest już dostępny!", "pl")]
    alert = watcher.status()["alert"]
    assert alert is not None
    assert alert["title"] == "Mój Kit"
    assert alert["variant"] == "Obsidian Violet"
    assert alert["price"] == "549.00 PLN"
    assert alert["url"] == url

    # Wait briefly for async webhook thread
    deadline = time.monotonic() + 2.0
    while not webhook_posts and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(webhook_posts) == 1
    assert webhook_posts[0].headers["Click"] == url
    assert "Obsidian Violet" in webhook_posts[0].content.decode("utf-8")
    assert "549.00 PLN" in webhook_posts[0].content.decode("utf-8")

    # 3rd check: NO SPAM after triggered!
    row3 = watcher.check_rule(rule_id)
    assert row3 is not None and row3["status"] == "triggered"
    assert len(said) == 1

    # Re-arm ("Obserwuj ponownie") resets status to pending and allows alerting again
    watcher.resume_rule(rule_id)
    assert watcher.list_rules()[0]["status"] == "pending"


def test_shopify_without_variant_checks_product_available() -> None:
    res = evaluate_shopify_json({"title": "Desk Mat", "available": True, "price": 12900, "variants": []})
    assert res is not None and res.matched is True and res.price == "129.00"
    res2 = evaluate_shopify_json({"title": "Desk Mat", "available": False, "price": 12900, "variants": []})
    assert res2 is not None and res2.matched is False and res2.status == "out_of_stock"


# --- 3. General HTML fallback: JSON-LD, text rules, price rule, and 403/429 backoff -------------


def test_jsonld_text_and_price_fallbacks() -> None:
    html_in = """
    <html><head><title>Słuchawki Studio</title>
    <script type="application/ld+json">
    {"@context":"https://schema.org","@type":"Product","name":"Studio Pro",
     "offers":{"@type":"Offer","price":"299.00","priceCurrency":"PLN","availability":"https://schema.org/InStock"}}
    </script></head><body><p>Dodaj do koszyka</p></body></html>
    """
    html_out = html_in.replace("InStock", "OutOfStock").replace("Dodaj do koszyka", "Wyprzedane")

    r_in = evaluate_html_page(html_in, mode="auto")
    assert r_in.matched is True and r_in.title == "Studio Pro" and r_in.price == "299.00 PLN"

    r_out = evaluate_html_page(html_out, mode="auto")
    assert r_out.matched is False and r_out.status == "out_of_stock"

    assert evaluate_html_page(html_in, mode="text_appeared", match_text="Dodaj do koszyka").matched is True
    assert evaluate_html_page(html_out, mode="text_appeared", match_text="Dodaj do koszyka").matched is False
    assert evaluate_html_page(html_out, mode="text_disappeared", match_text="Wyprzedane").matched is False
    assert evaluate_html_page(html_in, mode="text_disappeared", match_text="Wyprzedane").matched is True
    assert evaluate_html_page(html_in, mode="price_below", max_price=300.0).matched is True
    assert evaluate_html_page(html_in, mode="price_below", max_price=250.0).matched is False


def test_antibot_403_sets_blocked_status_and_backoff(tmp_path: Path) -> None:
    watcher, said, _ = _make_watcher(
        tmp_path,
        handler=lambda _req: httpx.Response(403, text="Attention Required! | Cloudflare"),
    )
    rule_id = watcher.add_rule(AddRuleOp(op="add", url="https://store.example/item", mode="auto"))
    row = watcher.check_rule(rule_id)
    assert row is not None
    assert row["status"] == "blocked"
    assert row["backoff_until"] is not None and row["backoff_until"] > time.time()
    assert row["consecutive_blocks"] == 1
    assert said == []


# --- 4. Startup check, Kill-Switch, Store R3 install & HostBridge R2 consent --------------------


def test_startup_check_and_kill_switch_stop_worker_immediately(tmp_path: Path) -> None:
    checked = threading.Event()

    def _handler(_req: httpx.Request) -> httpx.Response:
        checked.set()
        return httpx.Response(
            200,
            json={"title": "GPU Card", "available": True, "price": 199900, "variants": []},
        )

    watcher, said, _ = _make_watcher(tmp_path, handler=_handler, startup_delay_seconds=0.02)
    watcher.add_rule(AddRuleOp(op="add", url="https://shop.example/products/gpu-card", mode="auto"))
    assert watcher.start_if_enabled() is True
    assert checked.wait(timeout=2.0), "Startup background worker should check active rules right away"
    deadline = time.monotonic() + 2.0
    while watcher.status()["alert"] is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert watcher.status()["alert"] is not None
    assert len(said) == 1

    # Kill-Switch stops worker and clears Orb alert immediately
    watcher.stop(clear=True, wait=1.0)
    assert watcher.is_watching() is False
    assert watcher.status()["alert"] is None


def test_store_requires_r3_install_and_host_bridge_requires_r2_on_add_and_kill_switch_halts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aether.extensions.page_watcher.assert_url_ssrf_safe", lambda url, **kw: type(
        "Res", (), {"allowed": True, "host": "shop.example", "resolved_ips": ["93.184.216.34"]}
    )())
    settings = load_settings(
        data_dir=tmp_path / "data", workspace_dir=tmp_path / "workspace", session_token=TOKEN
    )
    app = create_app(settings, task_step_delay_seconds=0.0, catalog_dir=REPO / "catalog")
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert app.state.store.get_stats()["schema_version"] == CURRENT_SCHEMA_VERSION == 16

        # 1. Install preview requires R3 consent
        preview = client.post(
            "/api/extensions/install",
            json={"extension_id": "page-watcher", "action": "preview"},
        )
        assert preview.status_code == 200
        assert preview.json()["preview"]["required_consent"] == "R3"

        # Confirm install with R3
        installed = client.post(
            "/api/extensions/install",
            json={"extension_id": "page-watcher", "action": "confirm", "consent_level": "R3"},
        )
        assert installed.status_code == 200

        # 2. HostBridge preview requires R2 for adding a page, and R0 for status
        r2_preview = client.post(
            "/api/extensions/page-watcher/host-action",
            json={
                "action": "page_watcher",
                "preview": True,
                "args": {"request": {"op": "add", "url": "https://shop.example/products/item"}},
            },
        )
        assert r2_preview.status_code == 200
        assert r2_preview.json()["risk"] == "R2"

        r0_preview = client.post(
            "/api/extensions/page-watcher/host-action",
            json={"action": "page_watcher", "preview": True, "args": {"request": {"op": "status"}}},
        )
        assert r0_preview.status_code == 200
        assert r0_preview.json()["risk"] == "R0"

        # 3. Kill-Switch endpoint stops page_watcher cleanly
        app.state.page_watcher.start_background(initial_delay=10.0)
        assert app.state.page_watcher.is_watching() is True
        ks = client.post("/api/v1/system/kill-switch")
        assert ks.status_code == 200
        assert app.state.page_watcher.is_watching() is False
