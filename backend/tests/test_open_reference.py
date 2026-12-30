"""POST /api/demo/open-reference: two fixed pages, the ordinary R1 path, and never a tab opened by a test."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.computer.backend import Win32Backend
from aether.config.settings import load_settings
from test_computer_control import FakeDesktop

TOKEN = "aether_open_reference_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
PATH = "/api/demo/open-reference"


@pytest.fixture
def client(tmp_path: Path) -> Any:
    desktop = FakeDesktop()
    app = create_app(load_settings(data_dir=tmp_path, session_token=TOKEN), computer_backend=desktop)
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        test_client.desktop = desktop
        yield test_client


@pytest.mark.parametrize(
    ("lang", "url"),
    [
        ("pl", "https://pl.wikipedia.org/wiki/Python"),
        ("en", "https://en.wikipedia.org/wiki/Python_(programming_language)"),
    ],
)
def test_opens_the_fixed_page_as_an_audited_r1_action(client: Any, lang: str, url: str) -> None:
    response = client.post(PATH, json={"target": "wikipedia_python", "lang": lang}, headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json() == {"opened": True, "url": url, "risk": "R1", "dry_run": True}
    assert client.desktop.urls == [url]
    events = client.app.state.store.list_security_events(limit=20)
    assert [e["risk_level"] for e in events if e["tool_name"] == "computer.open_url" and e["decision"] == "allowed"] == ["R1"]


@pytest.mark.parametrize(
    "body",
    [
        {"target": "wikipedia_rust", "lang": "pl"},
        {"target": "https://example.com", "lang": "pl"},
        {"target": "wikipedia_python", "lang": "de"},
        {"target": "wikipedia_python", "lang": "pl", "url": "https://example.com"},
        {"url": "https://example.com"},
        {"target": "wikipedia_python"},
    ],
)
def test_rejects_everything_outside_the_allowlist(client: Any, body: dict[str, str]) -> None:
    assert client.post(PATH, json=body, headers=HEADERS).status_code == 422
    assert client.desktop.urls == []


def test_needs_the_session_token(client: Any) -> None:
    assert client.post(PATH, json={"target": "wikipedia_python", "lang": "pl"}).status_code == 401
    assert client.desktop.urls == []


def test_respects_the_r1_policy_of_the_user(client: Any) -> None:
    client.app.state.permission_manager.set_r1_auto_allow(False)
    assert client.post(PATH, json={"target": "wikipedia_python", "lang": "pl"}, headers=HEADERS).status_code == 409
    assert client.desktop.urls == []


def test_the_windows_backend_opens_nothing_in_an_automated_run(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(Win32Backend, "_user32", staticmethod(lambda: None))
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    Win32Backend().open_url("https://example.com")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    monkeypatch.setenv("AETHER_BROWSER_DRY_RUN", "1")
    Win32Backend().open_url("https://example.com")
    assert opened == []
    monkeypatch.delenv("AETHER_BROWSER_DRY_RUN")
    Win32Backend().open_url("https://example.com")
    assert opened == ["https://example.com"]
