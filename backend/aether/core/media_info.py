"""What is playing now, read from Windows (SMTC). Without the optional winrt package only the title is missing."""

from __future__ import annotations

import asyncio
import importlib.util
from typing import Any

_UNKNOWN = {"available": False, "title": None, "artist": None, "playing": None}
_PLAYING = 4  # GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING
_TIMEOUT_SECONDS = 1.5


def installed() -> bool:
    try:
        return importlib.util.find_spec("winrt.windows.media.control") is not None
    except (ImportError, ValueError):
        return False


async def _read() -> dict[str, Any]:
    from winrt.windows.media.control import (  # type: ignore[import-not-found]
        GlobalSystemMediaTransportControlsSessionManager as Manager,
    )

    session = (await Manager.request_async()).get_current_session()
    if session is None:
        return {**_UNKNOWN, "available": True}
    playback = session.get_playback_info()
    media = await session.try_get_media_properties_async()
    return {
        "available": True, "title": (media.title or None) and media.title[:200],
        "artist": (media.artist or None) and media.artist[:200],
        "playing": playback is not None and int(playback.playback_status) == _PLAYING,
    }  # fmt: skip


def now_playing() -> dict[str, Any]:
    """Never raises: the buttons work with media keys even when the title cannot be read."""
    if not installed():
        return dict(_UNKNOWN)
    try:
        return asyncio.run(asyncio.wait_for(_read(), _TIMEOUT_SECONDS))
    except Exception:
        return dict(_UNKNOWN)
