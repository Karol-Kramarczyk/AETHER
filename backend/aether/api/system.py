"""System control endpoints: Global Kill-Switch, Desktop/Tray settings, and Clipboard Quick Actions."""

from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Protocol, get_args

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from aether.ai.providers.base import AIProviderError, ChatMessage, GenerationOptions
from aether.api.security import require_session_token
from aether.browser.adapter import abort_active_browser_sessions
from aether.config.logging_setup import redact_text
from aether.sandbox.runner import terminate_active_sandbox_processes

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

CommandBarShortcut = Literal["Ctrl+Alt+O", "Ctrl+Alt+A", "Ctrl+Alt+Space", "disabled"]
DEFAULT_COMMAND_BAR_SHORTCUT: CommandBarShortcut = "Ctrl+Alt+O"

ClipboardActionType = Literal["fix", "shorten", "translate", "explain"]

_CLIPBOARD_ACTION_PROMPTS: dict[ClipboardActionType, str] = {
    "fix": (
        "Popraw pisownię, gramatykę, interpunkcję i styl poniższego tekstu. "
        "Zachowaj oryginalny sens i język. Zwróć wyłącznie poprawiony tekst bez zbędnego wstępu."
    ),
    "shorten": (
        "Skróć i streść poniższy tekst w zwięzłych, czytelnych punktach po polsku, "
        "zachowując najważniejsze fakty."
    ),
    "translate": (
        "Przetłumacz poniższy tekst: jeśli jest po polsku, przetłumacz naturalnie na angielski; "
        "jeśli jest w innym języku, przetłumacz naturalnie na polski. Zwróć samo tłumaczenie."
    ),
    "explain": (
        "Wyjaśnij jasno i zwięźle po polsku znaczenie poniższego tekstu lub fragmentu kodu."
    ),
}


class AutostartAdapter(Protocol):
    """Injectable adapter for Windows Startup registration."""

    def set_enabled(self, enabled: bool) -> bool: ...


class NoOpAutostartAdapter:
    """Safe default adapter used in dev/tests (never touches Windows Registry)."""

    def __init__(self) -> None:
        self.last_enabled: bool | None = None

    def set_enabled(self, enabled: bool) -> bool:
        self.last_enabled = bool(enabled)
        return self.last_enabled


class Win32RegistryAutostartAdapter:
    """Windows HKCU\\...\\Run autostart manager for packaged desktop builds."""

    RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
    VALUE_NAME = "AETHER"

    def __init__(self, executable_path: Path | None = None) -> None:
        self._executable = executable_path or Path(sys.executable)

    def set_enabled(self, enabled: bool) -> bool:
        if os.name != "nt":
            return False
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            self.RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                winreg.SetValueEx(key, self.VALUE_NAME, 0, winreg.REG_SZ, f'"{self._executable}"')
            else:
                try:
                    winreg.DeleteValue(key, self.VALUE_NAME)
                except FileNotFoundError:
                    pass
        return bool(enabled)


class DesktopSettingsModel(BaseModel):
    """Persisted non-secret native desktop, Floating Orb, and Clipboard settings."""

    model_config = ConfigDict(extra="forbid")

    autostart_enabled: bool = False
    clipboard_quick_actions_enabled: bool = False
    floating_orb_always_on_top: bool = True
    minimize_to_tray: bool = True
    command_bar_shortcut: CommandBarShortcut = DEFAULT_COMMAND_BAR_SHORTCUT


class DesktopSettingsUpdateRequest(BaseModel):
    """Partial update payload for desktop settings."""

    model_config = ConfigDict(extra="forbid")

    autostart_enabled: bool | None = None
    clipboard_quick_actions_enabled: bool | None = None
    floating_orb_always_on_top: bool | None = None
    minimize_to_tray: bool | None = None
    command_bar_shortcut: CommandBarShortcut | None = None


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

    action: ClipboardActionType
    text: str | None = Field(default=None, max_length=12000)


class ClipboardQuickActionResponse(BaseModel):
    """Result of an explicit Clipboard Quick Action processed via Gemini API."""

    model_config = ConfigDict(extra="forbid")

    action: ClipboardActionType
    result: str
    model: str
    redacted: bool


def _read_bool_setting(store: Any, key: str, default: bool) -> bool:
    raw = store.get_setting(key, "true" if default else "false")
    if raw is None:
        return default
    return str(raw).strip().lower() == "true"


def load_desktop_settings(store: Any) -> DesktopSettingsModel:
    shortcut = store.get_setting(SETTING_COMMAND_BAR_SHORTCUT, DEFAULT_COMMAND_BAR_SHORTCUT)
    if shortcut not in get_args(CommandBarShortcut):
        shortcut = DEFAULT_COMMAND_BAR_SHORTCUT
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
    )


def _read_local_clipboard_text(request: Request) -> str:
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
    cancelled_tasks = task_manager.cancel_all_active_tasks(
        reason="Globalny Kill-Switch (Ctrl+Alt+F9)"
    )
    killed_sandbox = terminate_active_sandbox_processes()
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
    if payload.autostart_enabled is not None:
        adapter: AutostartAdapter = getattr(
            request.app.state, "autostart_adapter", NoOpAutostartAdapter()
        )
        adapter.set_enabled(payload.autostart_enabled)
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

    sid = getattr(request.app.state, "session_id", None)
    store.record_event(
        event_type="desktop_settings_updated",
        source="aether.system",
        message="Zaktualizowano ustawienia trybu natywnego / Floating Orb / Schowka.",
        session_id=sid if sid and sid != "uninitialized" else None,
    )
    return load_desktop_settings(store).model_dump()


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


@router.post("/clipboard/quick-action", response_model=ClipboardQuickActionResponse)
async def execute_clipboard_quick_action(
    payload: ClipboardQuickActionRequest,
    request: Request,
) -> dict[str, Any]:
    """Run an explicit user-clicked Clipboard Quick Action via Gemini API with mandatory redact_text."""
    raw_text = (
        payload.text if payload.text is not None else _read_local_clipboard_text(request)
    ).strip()
    if not raw_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Schowek nie zawiera tekstu do przetworzenia.",
        )

    ai_engine = request.app.state.ai_engine
    if not ai_engine.is_api_key_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Klucz API Google Gemini nie jest skonfigurowany. Dodaj go w Settings → AI / Gemini.",
        )

    safe_text = ai_engine.redact_for_cloud(raw_text[:12000])
    was_redacted = safe_text != raw_text[:12000]
    system_instruction = _CLIPBOARD_ACTION_PROMPTS[payload.action]
    model = ai_engine.get_configured_model()

    try:
        res = await ai_engine.provider.generate(
            [
                ChatMessage(role="system", content=system_instruction),
                ChatMessage(role="user", content=safe_text),
            ],
            model=model,
            options=GenerationOptions(temperature=0.2, num_predict=1024),
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return ClipboardQuickActionResponse(
        action=payload.action,
        result=res.content.strip(),
        model=res.model or model,
        redacted=was_redacted,
    ).model_dump()
