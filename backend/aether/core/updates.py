"""Is there a newer AETHER on GitHub? Asked only when the user clicks; nothing about the user or the computer is sent."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import httpx

REPOSITORY = "https://github.com/Karol-Kramarczyk/AETHER"
LATEST_RELEASE_URL = "https://api.github.com/repos/Karol-Kramarczyk/AETHER/releases/latest"
RELEASES_URL = f"{REPOSITORY}/releases"
TIMEOUT_SECONDS = 4.0

_SEMVER = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
_INSTALLER = re.compile(r"\.(?:exe|msi)$", re.IGNORECASE)


class UpdateCheckError(RuntimeError):
    """The version on GitHub is not known; the message is shown to the user."""


def semver_key(version: str) -> tuple[Any, ...]:
    """Sorts as in SemVer 2.0: 1.1.0-rc.2 < 1.1.0-rc.10 < 1.1.0. Raises ValueError for anything else."""
    match = _SEMVER.match(version.strip())
    if match is None:
        raise ValueError(f"Not a version: {version[:40]}")
    major, minor, patch, pre = match.groups()
    # Numbers come before words, and a version without a suffix after all of its candidates.
    parts = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in (pre or "").split(".") if part)
    return int(major), int(minor), int(patch or 0), pre is None, parts


def is_newer(latest: str, current: str) -> bool:
    return semver_key(latest) > semver_key(current)


def _release_link(value: object) -> str | None:
    """Only addresses of this project's releases may be opened, whatever the answer contains."""
    return value if isinstance(value, str) and value.startswith(f"{RELEASES_URL}/") else None


class UpdateChecker:
    def __init__(self, current: str, *, client: Callable[..., httpx.Client] = httpx.Client) -> None:
        self._current = current
        self._client = client
        # What the "download" button opens; the page never passes an address.
        self.download_url: str | None = None

    def check(self) -> dict[str, Any]:
        release = self._latest_release()
        if release is None:
            self.download_url = None
            return {"current": self._current, "latest": None, "update_available": False, "download_url": None, "installer": False}
        latest = str(release.get("tag_name") or "")
        try:
            newer = is_newer(latest, self._current)
        except ValueError as exc:
            raise UpdateCheckError("GitHub podał numer wersji, którego nie da się porównać.") from exc
        assets = release.get("assets")
        files = [
            link
            for asset in (assets if isinstance(assets, list) else [])
            if isinstance(asset, dict) and _INSTALLER.search(str(asset.get("name") or ""))
            and (link := _release_link(asset.get("browser_download_url")))
        ]  # fmt: skip
        self.download_url = files[0] if files else _release_link(release.get("html_url")) or RELEASES_URL
        return {
            "current": self._current, "latest": latest.removeprefix("v"), "update_available": newer,
            "download_url": self.download_url, "installer": bool(files),
        }  # fmt: skip

    def _latest_release(self) -> dict[str, Any] | None:
        """None when the project has no release yet."""
        try:
            with self._client(timeout=TIMEOUT_SECONDS) as client:
                # GitHub refuses requests without a User-Agent; this one says nothing about the version or the system.
                answer = client.get(
                    LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "AETHER"}
                )
            if answer.status_code == 404:
                return None
            if answer.status_code in {403, 429}:
                raise UpdateCheckError("GitHub chwilowo ogranicza liczbę zapytań. Spróbuj za godzinę.")
            answer.raise_for_status()
            release = answer.json()
        except httpx.TimeoutException as exc:
            raise UpdateCheckError("GitHub nie odpowiedział w ciągu 4 sekund.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise UpdateCheckError("Nie udało się połączyć z GitHubem. Sprawdź internet.") from exc
        if not isinstance(release, dict):
            raise UpdateCheckError("GitHub zwrócił nieoczekiwaną odpowiedź.")
        return release
