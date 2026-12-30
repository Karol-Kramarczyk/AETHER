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


_STATUSES = {3: "stopped", 4: "playing", 5: "paused"}
_COMMANDS = {
    "play_pause": "try_toggle_play_pause_async", "next": "try_skip_next_async", "previous": "try_skip_previous_async",
    "stop": "try_stop_async",
}  # fmt: skip


async def _session() -> Any:
    from winrt.windows.media.control import (  # type: ignore[import-not-found]
        GlobalSystemMediaTransportControlsSessionManager as Manager,
    )

    return (await Manager.request_async()).get_current_session()


async def _details() -> dict[str, Any] | None:
    session = await _session()
    if session is None:
        return None
    playback, media = session.get_playback_info(), await session.try_get_media_properties_async()
    status = _STATUSES.get(int(playback.playback_status), "stopped") if playback is not None else "stopped"
    source = str(session.source_app_user_model_id or "").split("!")[0].split("_")[0].removesuffix(".exe")
    return {"title": (media.title or "")[:200], "artist": (media.artist or "")[:200], "status": status, "source": source[:80]}


async def _command(action: str) -> bool | None:
    session = await _session()
    return None if session is None else bool(await getattr(session, _COMMANDS[action])())


def details() -> dict[str, Any] | None:
    """Title, artist, status and program of the current player; None when nothing plays or it cannot be read."""
    if not installed():
        return None
    try:
        return asyncio.run(asyncio.wait_for(_details(), _TIMEOUT_SECONDS))
    except Exception:
        return None


def control(action: str) -> bool | None:
    """Ask the current player directly. False when it refused, None when there is no player to ask."""
    if not installed():
        return None
    try:
        return asyncio.run(asyncio.wait_for(_command(action), _TIMEOUT_SECONDS))
    except Exception:
        return None
