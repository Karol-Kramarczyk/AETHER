"""Update checker: version order, what is asked and what may be opened. GitHub is never really asked here."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import partial
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from aether import __version__
from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.updates import LATEST_RELEASE_URL, RELEASES_URL, UpdateChecker, UpdateCheckError, is_newer, semver_key
from test_computer_control import FakeDesktop

TOKEN = "aether_updates_test_token_0123456789"
INSTALLER = f"{RELEASES_URL}/download/v1.2.0/AETHER_1.2.0_x64-setup.exe"


def release(tag: str = "v1.2.0", **changes: object) -> dict[str, object]:
    assets = [
        {"name": "checksums.txt", "browser_download_url": f"{RELEASES_URL}/download/v1.2.0/checksums.txt"},
        {"name": "AETHER_1.2.0_x64-setup.exe", "browser_download_url": INSTALLER},
    ]
    return {"tag_name": tag, "html_url": f"{RELEASES_URL}/tag/{tag}", "assets": assets, **changes}


def checker(answer: Callable[[httpx.Request], httpx.Response], current: str = "1.0.0") -> UpdateChecker:
    return UpdateChecker(current, client=partial(httpx.Client, transport=httpx.MockTransport(answer)))


def replies(body: object, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _request: httpx.Response(status, json=body)


def test_versions_are_ordered_as_in_semver() -> None:
    ordered = ["0.9.10", "1.0.0-alpha", "1.0.0-rc.2", "1.0.0-rc.10", "1.0.0", "v1.0.1", "1.2", "1.10.0", "2.0.0-beta+7", "2.0.0"]
    assert sorted(reversed(ordered), key=semver_key) == ordered
    assert is_newer("v1.10.0", "1.9.9") and not is_newer("v1.0.0", "1.0.0") and not is_newer("0.9.9", "1.0.0")
    assert not is_newer("1.0.0+build.5", "1.0.0"), "build data does not make a version newer"
    for wrong in ("", "latest", "1", "1.x.0", "1.0.0; rm"):
        with pytest.raises(ValueError):
            semver_key(wrong)


def test_a_newer_release_leads_to_its_installer_and_nothing_about_the_user_is_sent() -> None:
    asked: list[httpx.Request] = []
    found = checker(lambda request: (asked.append(request), httpx.Response(200, json=release()))[1]).check()
    assert found == {
        "current": "1.0.0", "latest": "1.2.0", "update_available": True, "download_url": INSTALLER, "installer": True,
    }  # fmt: skip
    [request] = asked
    assert (request.method, str(request.url), request.content) == ("GET", LATEST_RELEASE_URL, b"")
    assert request.headers["user-agent"] == "AETHER" and "1.0.0" not in str(request.headers)
    assert not {"authorization", "cookie", "referer"} & set(request.headers)
    assert request.extensions["timeout"] == {"connect": 4.0, "read": 4.0, "write": 4.0, "pool": 4.0}


def test_the_same_version_no_release_and_foreign_links() -> None:
    assert checker(replies(release()), current="1.2.0").check()["update_available"] is False
    nothing = checker(replies({"message": "Not Found"}, 404)).check()
    assert nothing["latest"] is None and nothing["download_url"] is None
    foreign = [{"name": "setup.exe", "browser_download_url": "https://example.com/setup.exe"}]
    found = checker(replies(release(assets=foreign))).check()
    assert found["download_url"] == f"{RELEASES_URL}/tag/v1.2.0" and found["installer"] is False
    assert checker(replies(release(assets=None, html_url="file:///C:/x.exe"))).check()["download_url"] == RELEASES_URL


def test_failures_are_told_in_plain_words() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network", request=request)

    cases = (
        (slow, "4 sekund"), (offline, "internet"), (replies({}, 403), "ogranicza"), (replies({}, 500), "internet"),
        (replies([]), "nieoczekiwaną"), (replies(release("nightly")), "porównać"),
        (lambda _request: httpx.Response(200, text="<html>"), "internet"),
    )  # fmt: skip
    for answer, words in cases:
        with pytest.raises(UpdateCheckError, match=words):
            checker(answer).check()


def test_endpoints_need_the_token_and_open_only_the_found_installer(tmp_path: Path) -> None:
    desktop = FakeDesktop()
    app = create_app(load_settings(data_dir=tmp_path / "data", session_token=TOKEN), computer_backend=desktop)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        path = "/api/v1/system/update-check"
        assert client.post(path).status_code == 401
        client.headers["Authorization"] = f"Bearer {TOKEN}"
        app.state.update_checker = checker(replies(release("v99.0.0")), current=__version__)
        found = client.post(path).json()
        assert (found["current"], found["update_available"]) == (__version__, True)
        assert client.post(f"{path}/open", json={"url": "https://example.com"}).status_code == 200
        assert desktop.urls == [INSTALLER]
        app.state.update_checker = checker(replies({}, 403))
        assert client.post(path).status_code == 502 and "ogranicza" in json.dumps(client.post(path).json(), ensure_ascii=False)
