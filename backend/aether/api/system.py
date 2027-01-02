"""System control endpoints: Global Kill-Switch, Desktop/Tray settings, and Clipboard Quick Actions."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from typing import Any, Callable, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from aether.api.security import require_session_token
from aether.api.tool_runs import run_from_button
from aether.browser.adapter import abort_active_browser_sessions
from aether.config.logging_setup import redact_text
from aether.core.autostart import AutostartError, AutostartService
from aether.core.clipboard_history import ClipboardHistory
from aether.core.language import LanguageChoice
from aether.core.xp_stats import ClientXPSource
from aether.extensions.host_bridge import SETTING_ORB_EYE_STYLE, SETTING_ORB_SKIN, OrbEyeStyle, OrbSkin
from aether.core.quick_context import classify
from aether.core.tasks.computer_commands import single_step_plan
from aether.core.tasks.manager import TaskConflictError
from aether.core.tasks.models import TaskPlan
from aether.core.updates import RELEASES_URL, UpdateCheckError
from aether.sandbox.runner import terminate_active_sandbox_processes
from aether.core.vault import MAX_CONTENT
from aether.tools.daily import CLIPBOARD_ACTION_NAMES, MAX_CLIPBOARD_CHARS, ClipboardAction

router = APIRouter(
    prefix="/api/v1/system",
    tags=["system"],
    dependencies=[Depends(require_session_token)],
)

SETTING_AUTOSTART = "desktop.autostart_enabled"
SETTING_CLIPBOARD_QUICK_ACTIONS = "desktop.clipboard_quick_actions_enabled"
SETTING_FLOATING_ALWAYS_ON_TOP = "desktop.floating_orb_always_on_top"
SETTING_MINIMIZE_TO_TRAY = "desktop.minimize_to_tray"
SETTING_COMMAND_BAR_SHORTCUT = "desktop.command_bar_shortcut"
SETTING_CLIPBOARD_HISTORY = "desktop.clipboard_history_enabled"

SETTING_CLIPBOARD_PRIVATE_LOG = "desktop.clipboard_private_log"
SETTING_ORB_WIDGET = "desktop.orb_widget_enabled"
SETTING_ORB_EYES = "desktop.orb_eyes_enabled"
SETTING_ORB_CONTEXT_BARS = "desktop.orb_context_bars_enabled"
SETTING_ORB_LIVE_CAPTIONS = "desktop.orb_live_captions_enabled"
SETTING_UI_SOUNDS = "desktop.ui_sounds_enabled"
SETTING_AUTO_DND_FULLSCREEN = "desktop.auto_dnd_fullscreen"
SETTING_ORB_SIDE = "desktop.orb_panel_side"
SETTING_THEME = "desktop.theme"
SETTING_ACCENT = "desktop.accent"

Theme = Literal["obsidian-glass", "obsidian-matte"]
DEFAULT_THEME: Theme = "obsidian-glass"  # also replaces the themes of older versions
OrbPanelSide = Literal["right", "left"]
Accent = Literal["theme", "violet", "ice", "emerald", "graphite"]
SETTING_MIC_SHORTCUT = "desktop.mic_shortcut"
SETTING_SCENE_SHORTCUT = "desktop.scene_shortcut"
SETTING_CONTEXT_SHORTCUT = "desktop.context_shortcut"
# The shell registers only these, so the interface can never take an arbitrary key away from Windows.
GlobalShortcut = Literal[
    "Ctrl+Shift+M", "Ctrl+Alt+M", "Ctrl+Alt+N", "Ctrl+Alt+E", "Ctrl+Alt+G", "Ctrl+Alt+Q", "Ctrl+Shift+E", "Ctrl+Alt+F8", "F8",
    "disabled",
]
DEFAULT_MIC_SHORTCUT: GlobalShortcut = "Ctrl+Shift+M"
FIXED_SHORTCUTS = {"Ctrl+Alt+F9": "Kill-Switch", "Ctrl+Shift+Space": "Push-to-Talk"}
CommandBarShortcut = Literal["Alt+P", "Ctrl+Alt+P", "Ctrl+Alt+A", "Ctrl+Alt+Space", "disabled"]
DEFAULT_COMMAND_BAR_SHORTCUT: CommandBarShortcut = "Alt+P"


class DesktopSettingsModel(BaseModel):
    """Persisted non-secret native desktop, Floating Orb, and Clipboard settings."""

    model_config = ConfigDict(extra="forbid")

    autostart_enabled: bool = False
    clipboard_quick_actions_enabled: bool = False
    floating_orb_always_on_top: bool = True
    minimize_to_tray: bool = True
    command_bar_shortcut: CommandBarShortcut = DEFAULT_COMMAND_BAR_SHORTCUT
    clipboard_history_enabled: bool = False
    clipboard_private_log: bool = False
    orb_widget_enabled: bool = False
    orb_eyes_enabled: bool = True
    orb_context_bars_enabled: bool = True
    orb_live_captions_enabled: bool = True
    ui_sounds_enabled: bool = True
    auto_dnd_fullscreen: bool = True
    mic_shortcut: GlobalShortcut = DEFAULT_MIC_SHORTCUT
    scene_shortcut: GlobalShortcut = "disabled"
    context_shortcut: GlobalShortcut = "disabled"
    orb_panel_side: OrbPanelSide = "right"
    theme: Theme = DEFAULT_THEME
    accent: Accent = "theme"
    # Read-only here: changed by the Orb Forge extension.
    orb_skin: OrbSkin = "default"
    orb_eye_style: OrbEyeStyle = "classic"


class DesktopSettingsUpdateRequest(BaseModel):
    """Partial update payload for desktop settings."""

    model_config = ConfigDict(extra="forbid")

    autostart_enabled: bool | None = None
    clipboard_quick_actions_enabled: bool | None = None
    floating_orb_always_on_top: bool | None = None
    minimize_to_tray: bool | None = None
    command_bar_shortcut: CommandBarShortcut | None = None
    clipboard_history_enabled: bool | None = None
    clipboard_private_log: bool | None = None
    orb_widget_enabled: bool | None = None
    orb_eyes_enabled: bool | None = None
    orb_context_bars_enabled: bool | None = None
    orb_live_captions_enabled: bool | None = None
    ui_sounds_enabled: bool | None = None
    auto_dnd_fullscreen: bool | None = None
    mic_shortcut: GlobalShortcut | None = None
    scene_shortcut: GlobalShortcut | None = None
    context_shortcut: GlobalShortcut | None = None
    orb_panel_side: OrbPanelSide | None = None
    theme: Theme | None = None
    accent: Accent | None = None


class KillSwitchResponse(BaseModel):
    """Structured audit response returned by POST /api/v1/system/kill-switch."""

    model_config = ConfigDict(extra="forbid")

    triggered: bool = True
    orb_state: Literal["idle"] = "idle"
    cancelled_tasks: list[str]
    killed_sandbox_processes: int
    aborted_browser_sessions: int
    voice_stopped: bool
    camera_stopped: bool
    timestamp: str


class ClipboardMonitorResponse(BaseModel):
    """Privacy-safe local clipboard change probe (never calls Gemini API)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    has_text: bool
    sequence_hash: str | None = None
    char_count: int = 0
    preview: str | None = None


class ClipboardQuickActionRequest(BaseModel):
    """Explicit user-clicked Clipboard Quick Action request."""

    model_config = ConfigDict(extra="forbid")

    action: ClipboardAction
    text: str | None = Field(default=None, max_length=MAX_CLIPBOARD_CHARS)
    history_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


def _read_bool_setting(store: Any, key: str, default: bool) -> bool:
    raw = store.get_setting(key, "true" if default else "false")
    if raw is None:
        return default
    return str(raw).strip().lower() == "true"


def _push_to_talk(store: Any) -> str:
    return (store.get_setting("voice.push_to_talk_shortcut", "") or "").strip()


def shortcut_owners(store: Any, command_bar: str, mic: str, scene: str, context: str) -> list[tuple[str, str]]:
    """Every global shortcut with the name of its action, the most important first."""
    owners = [
        *FIXED_SHORTCUTS.items(), (_push_to_talk(store), "Push-to-Talk"), (command_bar, "Pasek poleceń Orba"),
        (mic, "Wyciszenie mikrofonu"), (scene, "Scena"), (context, "Szybkie akcje schowka przy Orbie"),
    ]  # fmt: skip
    return [(keys, name) for keys, name in owners if keys and keys != "disabled"]


def shortcut_collision(owners: list[tuple[str, str]]) -> str | None:
    seen: dict[str, str] = {}
    for keys, name in owners:
        other = seen.setdefault(keys.replace(" ", "").lower(), name)
        if other != name:
            return f"Skrót {keys} jest już zajęty: {other}. Wybierz inny."
    return None


def _global_shortcuts(store: Any, command_bar: str) -> dict[str, Any]:
    """Saved shortcuts; one that repeats an earlier one (e.g. from an old backup) stays unassigned."""
    chosen: dict[str, Any] = {}
    for field, key, default in (
        ("mic", SETTING_MIC_SHORTCUT, DEFAULT_MIC_SHORTCUT), ("scene", SETTING_SCENE_SHORTCUT, "disabled"),
        ("context", SETTING_CONTEXT_SHORTCUT, "disabled"),
    ):  # fmt: skip
        saved = store.get_setting(key, default)
        saved = saved if saved in get_args(GlobalShortcut) else default
        attempt = {"mic": "disabled", "scene": "disabled", "context": "disabled"} | chosen | {field: saved}
        chosen[field] = "disabled" if shortcut_collision(shortcut_owners(store, command_bar, **attempt)) else saved
    return {f"{field}_shortcut": keys for field, keys in chosen.items()}


def load_desktop_settings(store: Any) -> DesktopSettingsModel:
    shortcut = store.get_setting(SETTING_COMMAND_BAR_SHORTCUT, DEFAULT_COMMAND_BAR_SHORTCUT)
    if shortcut not in get_args(CommandBarShortcut):
        shortcut = DEFAULT_COMMAND_BAR_SHORTCUT
    theme = store.get_setting(SETTING_THEME)
    accent = store.get_setting(SETTING_ACCENT, "theme")
    side = store.get_setting(SETTING_ORB_SIDE, "right")
    skin = store.get_setting(SETTING_ORB_SKIN, "default")
    eyes = store.get_setting(SETTING_ORB_EYE_STYLE, "classic")
    if theme is None and accent == "violet":
        accent = "theme"  # saved before themes existed, when violet was simply the default look
    return DesktopSettingsModel(
        autostart_enabled=_read_bool_setting(store, SETTING_AUTOSTART, False),
        clipboard_quick_actions_enabled=_read_bool_setting(
            store, SETTING_CLIPBOARD_QUICK_ACTIONS, False
        ),
        floating_orb_always_on_top=_read_bool_setting(
            store, SETTING_FLOATING_ALWAYS_ON_TOP, True
        ),
        minimize_to_tray=_read_bool_setting(store, SETTING_MINIMIZE_TO_TRAY, True),
        command_bar_shortcut=shortcut,
        **_global_shortcuts(store, shortcut),
        clipboard_history_enabled=_read_bool_setting(store, SETTING_CLIPBOARD_HISTORY, False),
        clipboard_private_log=_read_bool_setting(store, SETTING_CLIPBOARD_PRIVATE_LOG, False),
        orb_widget_enabled=_read_bool_setting(store, SETTING_ORB_WIDGET, False),
        orb_eyes_enabled=_read_bool_setting(store, SETTING_ORB_EYES, True),
        orb_context_bars_enabled=_read_bool_setting(store, SETTING_ORB_CONTEXT_BARS, True),
        orb_live_captions_enabled=_read_bool_setting(store, SETTING_ORB_LIVE_CAPTIONS, True),
        ui_sounds_enabled=_read_bool_setting(store, SETTING_UI_SOUNDS, True),
        auto_dnd_fullscreen=_read_bool_setting(store, SETTING_AUTO_DND_FULLSCREEN, True),
        orb_panel_side=side if side in get_args(OrbPanelSide) else "right",
        theme=theme if theme in get_args(Theme) else DEFAULT_THEME,
        accent=accent if accent in get_args(Accent) else "theme",
        orb_skin=skin if skin in get_args(OrbSkin) else "default",
        orb_eye_style=eyes if eyes in get_args(OrbEyeStyle) else "classic",
    )


def _read_local_clipboard_text(request: Any) -> str:
    """Read plain text from local clipboard using injectable reader or deep_windows_adapter."""
    custom_reader: Callable[[], str] | None = getattr(request.app.state, "clipboard_reader", None)
    if callable(custom_reader):
        return str(custom_reader() or "")

    tool_ctx = getattr(request.app.state, "tool_context", None)
    adapter = getattr(tool_ctx, "deep_windows_adapter", None) if tool_ctx is not None else None
    if adapter is not None and hasattr(adapter, "read_clipboard"):
        try:
            res = adapter.read_clipboard()
            if isinstance(res, dict):
                return str(res.get("text") or "")
        except Exception:
            return ""

    if os.name == "nt":
        try:
            import win32clipboard  # type: ignore[import-not-found]
            import win32con  # type: ignore[import-not-found]

            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                    return str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or "")
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            return ""
    return ""


@router.post("/kill-switch", response_model=KillSwitchResponse)
def trigger_kill_switch(request: Request) -> dict[str, Any]:
    """Global Kill-Switch (Ctrl+Alt+F9): halt tasks, sandbox, Playwright, voice, camera, and reset Orb."""
    store = request.app.state.store
    task_manager = request.app.state.task_manager
    voice_engine = request.app.state.voice_engine
    tool_ctx = getattr(request.app.state, "tool_context", None)

    # Covers AetherSpace and Hand Steering alike; the release is confirmed once everything else stopped.
    camera_pipeline = request.app.state.camera_pipeline
    camera_pipeline.request_stop()
    request.app.state.room_sentinel.stop(clear=True)
    request.app.state.page_watcher.stop(clear=True)
    if tool_ctx is not None and tool_ctx.computer is not None:
        tool_ctx.computer.emergency_stop()
    request.app.state.region_picker.cancel()
    cancelled_tasks = task_manager.cancel_all_active_tasks(
        reason="Globalny Kill-Switch (Ctrl+Alt+F9)"
    )
    killed_sandbox = terminate_active_sandbox_processes()
    request.app.state.dev_operator.stop()
    browser_adapter = getattr(tool_ctx, "browser_adapter", None) if tool_ctx is not None else None
    aborted_browsers = abort_active_browser_sessions(browser_adapter)

    voice_stopped = False
    try:
        if hasattr(voice_engine, "emergency_stop"):
            voice_engine.emergency_stop()
        else:
            voice_engine.stop_session()
        voice_stopped = True
    except Exception:
        voice_stopped = False

    camera_stopped = camera_pipeline.stop()

    ts = datetime.now(timezone.utc).isoformat()
    sid = getattr(request.app.state, "session_id", None)
    resolved_sid = sid if sid and sid != "uninitialized" else None
    store.record_security_event(
        session_id=resolved_sid,
        task_id=cancelled_tasks[0] if cancelled_tasks else None,
        step_id=None,
        tool_name="system.kill_switch",
        risk_level="R0",
        decision="kill_switch_triggered",
        reason=(
            f"Globalny Kill-Switch (Ctrl+Alt+F9): anulowano {len(cancelled_tasks)} zadań, "
            f"zatrzymano {killed_sandbox} podprocesów sandboxa i {aborted_browsers} sesji przeglądarki."
        ),
    )

    return KillSwitchResponse(
        triggered=True,
        orb_state="idle",
        cancelled_tasks=cancelled_tasks,
        killed_sandbox_processes=killed_sandbox,
        aborted_browser_sessions=aborted_browsers,
        voice_stopped=voice_stopped,
        camera_stopped=camera_stopped,
        timestamp=ts,
    ).model_dump()


class SystemMetricsResponse(BaseModel):
    """Live local load; ``None`` means the value cannot be measured on this computer."""

    model_config = ConfigDict(extra="forbid")

    cpu_percent: float | None = None
    ram_percent: float | None = None
    ram_used_gb: float | None = None
    ram_total_gb: float | None = None
    backend_ram_mb: float | None = None


@router.get("/metrics", response_model=SystemMetricsResponse)
def get_system_metrics() -> dict[str, Any]:
    """Read CPU and RAM load for the AetherSpace system monitor."""
    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError:
        return SystemMetricsResponse().model_dump()
    memory = psutil.virtual_memory()
    return SystemMetricsResponse(
        cpu_percent=psutil.cpu_percent(interval=0.2),
        ram_percent=memory.percent,
        ram_used_gb=round((memory.total - memory.available) / 1024**3, 1),
        ram_total_gb=round(memory.total / 1024**3, 1),
        backend_ram_mb=round(psutil.Process().memory_info().rss / 1024**2),
    ).model_dump()


@router.get("/desktop-settings", response_model=DesktopSettingsModel)
def get_desktop_settings(request: Request) -> dict[str, Any]:
    """Return persisted desktop/tray/Floating Orb/Clipboard preferences."""
    return load_desktop_settings(request.app.state.store).model_dump()


@router.post("/desktop-settings", response_model=DesktopSettingsModel)
def update_desktop_settings(
    payload: DesktopSettingsUpdateRequest,
    request: Request,
) -> dict[str, Any]:
    """Update desktop/tray/Floating Orb/Clipboard preferences."""
    store = request.app.state.store
    shortcuts = {
        "command_bar": payload.command_bar_shortcut, "mic": payload.mic_shortcut, "scene": payload.scene_shortcut,
        "context": payload.context_shortcut,
    }  # fmt: skip
    if any(shortcuts.values()):
        saved = load_desktop_settings(store)
        wanted = {name: keys or getattr(saved, f"{name}_shortcut") for name, keys in shortcuts.items()}
        if problem := shortcut_collision(shortcut_owners(store, **wanted)):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)
        for key, keys in (
            (SETTING_MIC_SHORTCUT, payload.mic_shortcut), (SETTING_SCENE_SHORTCUT, payload.scene_shortcut),
            (SETTING_CONTEXT_SHORTCUT, payload.context_shortcut),
        ):  # fmt: skip
            if keys is not None:
                store.set_setting(key, keys)
    if payload.autostart_enabled is not None:
        try:
            _autostart(request).set_enabled(payload.autostart_enabled)
        except AutostartError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        store.set_setting(SETTING_AUTOSTART, "true" if payload.autostart_enabled else "false")
    if payload.clipboard_quick_actions_enabled is not None:
        store.set_setting(
            SETTING_CLIPBOARD_QUICK_ACTIONS,
            "true" if payload.clipboard_quick_actions_enabled else "false",
        )
    if payload.floating_orb_always_on_top is not None:
        store.set_setting(
            SETTING_FLOATING_ALWAYS_ON_TOP,
            "true" if payload.floating_orb_always_on_top else "false",
        )
    if payload.minimize_to_tray is not None:
        store.set_setting(
            SETTING_MINIMIZE_TO_TRAY,
            "true" if payload.minimize_to_tray else "false",
        )
    if payload.command_bar_shortcut is not None:
        store.set_setting(SETTING_COMMAND_BAR_SHORTCUT, payload.command_bar_shortcut)
    for key, value in (
        (SETTING_CLIPBOARD_PRIVATE_LOG, payload.clipboard_private_log),
        (SETTING_ORB_WIDGET, payload.orb_widget_enabled),
        (SETTING_ORB_EYES, payload.orb_eyes_enabled),
        (SETTING_ORB_CONTEXT_BARS, payload.orb_context_bars_enabled),
        (SETTING_ORB_LIVE_CAPTIONS, payload.orb_live_captions_enabled),
        (SETTING_UI_SOUNDS, payload.ui_sounds_enabled),
        (SETTING_AUTO_DND_FULLSCREEN, payload.auto_dnd_fullscreen),
    ):
        if value is not None:
            store.set_setting(key, "true" if value else "false")
    if payload.orb_panel_side is not None:
        store.set_setting(SETTING_ORB_SIDE, payload.orb_panel_side)
    if payload.theme is not None:
        store.set_setting(SETTING_THEME, payload.theme)
    if payload.accent is not None:
        if store.get_setting(SETTING_THEME) is None:
            store.set_setting(SETTING_THEME, load_desktop_settings(store).theme)  # makes this choice explicit
        store.set_setting(SETTING_ACCENT, payload.accent)
    history: ClipboardHistory | None = request.app.state.clipboard_history
    if payload.clipboard_history_enabled is not None and history is not None:
        store.set_setting(SETTING_CLIPBOARD_HISTORY, "true" if payload.clipboard_history_enabled else "false")
        history.set_enabled(payload.clipboard_history_enabled)

    sid = getattr(request.app.state, "session_id", None)
    store.record_event(
        event_type="desktop_settings_updated",
        source="aether.system",
        message="Zaktualizowano ustawienia trybu natywnego / Floating Orb / Schowka.",
        session_id=sid if sid and sid != "uninitialized" else None,
    )
    return load_desktop_settings(store).model_dump()


def _autostart(request: Request) -> AutostartService:
    return request.app.state.autostart


class AutostartRepairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed_risk: Literal["R2"] | None = None


@router.get("/autostart")
def get_autostart_status(request: Request) -> dict[str, Any]:
    """What Windows will really start, including broken entries left by older versions."""
    return _autostart(request).status()


@router.post("/autostart/repair")
def repair_autostart(payload: AutostartRepairRequest, request: Request) -> dict[str, Any]:
    """Remove broken AETHER entries and the old JARVIS ones; every other program is left alone."""
    store = request.app.state.store
    service = _autostart(request)
    confirmed = payload.confirmed_risk == "R2"
    removed = service.repair() if confirmed else []
    sid = request.app.state.session_id
    store.record_security_event(
        session_id=sid if sid != "uninitialized" else None,
        tool_name="system.autostart_repair",
        risk_level="R2",
        decision="allowed" if confirmed else "denied",
        reason=f"Usunięte wpisy autostartu: {', '.join(removed) or 'brak'}." if confirmed else "Brak potwierdzenia R2.",
    )
    if not confirmed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ta zmiana wymaga potwierdzenia R2.")
    store.set_setting(SETTING_AUTOSTART, "true" if service.status()["enabled"] else "false")
    return {**service.status(), "removed": removed}


@router.get("/clipboard/monitor", response_model=ClipboardMonitorResponse)
def monitor_clipboard(request: Request) -> dict[str, Any]:
    """Lightweight local clipboard change probe. NEVER sends text to Gemini API."""
    cfg = load_desktop_settings(request.app.state.store)
    if not cfg.clipboard_quick_actions_enabled:
        return ClipboardMonitorResponse(enabled=False, has_text=False).model_dump()

    raw_text = _read_local_clipboard_text(request).strip()
    if not raw_text:
        return ClipboardMonitorResponse(enabled=True, has_text=False).model_dump()

    digest = hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest()[:24]
    extra_secrets = (request.app.state.settings.session_token,)
    safe_preview = redact_text(raw_text[:120], extra_secrets=extra_secrets)
    return ClipboardMonitorResponse(
        enabled=True,
        has_text=True,
        sequence_hash=digest,
        char_count=len(raw_text),
        preview=safe_preview,
    ).model_dump()


def plan_clipboard_action(request_state: Any, action: ClipboardAction, raw_text: str) -> TaskPlan:
    """One-step plan that shows the masked text and asks for consent before anything is sent."""
    masked = request_state.ai_engine.redact_for_cloud(raw_text[:MAX_CLIPBOARD_CHARS])
    ref = request_state.tool_context.clipboard_ai.hold(masked)
    title = f"Schowek: {CLIPBOARD_ACTION_NAMES[action]}"
    return single_step_plan(title, "clipboard.ai_action", {"action": action, "text_ref": ref}, mutates=False)


def _clipboard_history(request: Request) -> ClipboardHistory:
    history: ClipboardHistory | None = request.app.state.clipboard_history
    if history is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Historia schowka działa tylko w Windows.")
    return history


def _history_text(request: Request, entry_id: str) -> str:
    text = _clipboard_history(request).text(entry_id)
    if text is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tego tekstu nie ma już w historii.")
    return text


@router.get("/clipboard/history")
def get_clipboard_history(request: Request) -> dict[str, Any]:
    """Short previews of the texts copied since the history was turned on (memory only)."""
    history: ClipboardHistory | None = request.app.state.clipboard_history
    return {"enabled": history is not None and history.enabled, "entries": history.entries() if history else []}


@router.delete("/clipboard/history")
def clear_clipboard_history(request: Request) -> dict[str, Any]:
    _clipboard_history(request).clear()
    return get_clipboard_history(request)


@router.post("/clipboard/history/{entry_id}/copy")
def copy_from_clipboard_history(entry_id: str, request: Request) -> dict[str, Any]:
    """Put a text from the history back on the clipboard."""
    request.app.state.tool_context.computer.backend.set_clipboard(_history_text(request, entry_id))
    return {"copied": True}


@router.post("/clipboard/quick-action", status_code=status.HTTP_201_CREATED)
def start_clipboard_quick_action(payload: ClipboardQuickActionRequest, request: Request) -> dict[str, Any]:
    """Start a clipboard action as a task; the text is sent to Gemini only after consent on the TaskTile."""
    if payload.history_id is not None:
        raw_text = _history_text(request, payload.history_id).strip()
    else:
        raw_text = (payload.text if payload.text is not None else _read_local_clipboard_text(request)).strip()
    if not raw_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Schowek nie zawiera tekstu do przetworzenia.",
        )
    if not request.app.state.ai_engine.is_api_key_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Ustawienia → AI / Gemini.",
        )
    plan = plan_clipboard_action(request.app.state, payload.action, raw_text)
    try:
        return {"task": request.app.state.task_manager.submit_command(plan.title, resolved_plan=plan)}
    except TaskConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


def _clipboard_or_400(request: Request) -> str:
    raw = _read_local_clipboard_text(request).strip()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Schowek nie zawiera tekstu do przetworzenia.")
    return raw


@router.post("/quick-context")
def read_quick_context(request: Request) -> dict[str, Any]:
    """What the menu by the Orb shows about the clipboard. Decided here, without AI; nothing is sent anywhere."""
    state = request.app.state
    raw = _clipboard_or_400(request)
    masked = state.ai_engine.redact_for_cloud(raw[:MAX_CLIPBOARD_CHARS])
    verdict = classify(masked, state.language.current())
    return {
        "kind": verdict.kind, "title": verdict.title, "detail": verdict.detail, "preview": " ".join(masked[:160].split()),
        "char_count": len(raw), "ai_ready": state.ai_engine.is_api_key_configured(),
    }  # fmt: skip


@router.post("/quick-context/note")
def save_quick_context_note(request: Request) -> dict[str, Any]:
    """Save the clipboard in the vault of notes. Local, without AI; the vault masks keys and passwords."""
    raw = _clipboard_or_400(request)
    if len(raw) > MAX_CONTENT:
        raise HTTPException(status_code=422, detail="Tekst ze schowka jest za długi na notatkę.")
    return run_from_button(request, "vault.save", {"content": raw})


@router.post("/update-check")
def check_for_updates(request: Request) -> dict[str, Any]:
    """Ask GitHub for the newest release. Runs only after a click in Settings, never by itself."""
    try:
        return request.app.state.update_checker.check()
    except UpdateCheckError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/update-check/open")
def open_release_page(request: Request) -> dict[str, Any]:
    """Open the installer found by the last check in the browser. The address never comes from the page."""
    return run_from_button(request, "computer.open_url", {"url": request.app.state.update_checker.download_url or RELEASES_URL})


class XPAwardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: ClientXPSource


@router.get("/xp")
def get_xp_stats(request: Request) -> dict[str, Any]:
    """Return local XP, level, and daily streak counters from SQLite."""
    return request.app.state.xp_service.snapshot()


@router.post("/xp/award")
def award_xp_stats(payload: XPAwardRequest, request: Request) -> dict[str, Any]:
    """Award local XP for completed focus/blitz/mode sessions."""
    return request.app.state.xp_service.award(payload.source)


class LanguageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: LanguageChoice


@router.get("/language")
def get_language(request: Request) -> dict[str, Any]:
    """The language in use and where it comes from: the user, the installer or Windows."""
    return request.app.state.language.snapshot()


@router.put("/language")
def set_language(payload: LanguageRequest, request: Request) -> dict[str, Any]:
    return request.app.state.language.choose(payload.choice)
