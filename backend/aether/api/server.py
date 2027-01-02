"""FastAPI application factory for the AETHER local backend."""

from __future__ import annotations

import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from aether import __version__
from aether.aether_space.service import AetherSpaceService
from aether.ai.custom_prompt import CustomPrompt
from aether.ai.engine import AIEngine, GEMINI_API_KEY_SECRET
from aether.ai.intent import HybridIntentPlanner
from aether.ai.local_model import LocalModel, LocalModelError
from aether.ai.providers.base import AIProvider
from aether.ai.providers.gemini import GeminiProvider
from aether.api.ai import router as ai_router
from aether.api.assistant import router as assistant_router
from aether.api.camera import aether_space_router, hand_steering_router
from aether.api.commands import router as commands_router
from aether.api.computer import SETTING_FILES_ROOT, router as computer_router
from aether.api.memory import router as memory_router
from aether.api.permissions import router as permissions_router
from aether.api.extensions import router as extensions_router
from aether.api.plugins import router as plugins_router
from aether.api.security import LocalIsolationMiddleware, require_session_token
from aether.api.system import (
    _read_local_clipboard_text,
    load_desktop_settings,
    plan_clipboard_action,
    router as system_router,
)
from aether.api.operations import router as operations_router
from aether.api.routines import router as routines_router
from aether.api.tasks import router as tasks_router
from aether.api.tool_runs import run_without_consent
from aether.api.vision import router as vision_router
from aether.api.daily import router as daily_router
from aether.api.documents import DocumentStore
from aether.api.demo import router as demo_router
from aether.api.documents import router as documents_router
from aether.api.voice import router as voice_router
from aether.camera.adapter import CameraAdapter, OpenCVCameraAdapter
from aether.camera.pipeline import CameraPipeline
from aether.computer.backend import ComputerBackend, Win32Backend
from aether.computer.control import ComputerControl
from aether.config import features as feature_flags
from aether.config.logging_setup import configure_logging, redact_text
from aether.config.secrets import SecretStore
from aether.config.settings import Settings, default_project_root, load_settings
from aether.core.autostart import AutostartService
from aether.core.backup import BackupService
from aether.core.brief import BriefService
from aether.core.clipboard_history import ClipboardHistory
from aether.core.dev_operator import DevOperator
from aether.core.diagnostics import collect_diagnostics
from aether.core.environment import Environment
from aether.core.knowledge import KnowledgeBase, KnowledgeError
from aether.core.memory.manager import MemoryManager
from aether.core.memory.playbooks import PlaybookService
from aether.core.notifications import NotificationCenter
from aether.core.permissions.manager import PermissionManager
from aether.core.timers import TimerService, announcement, overdue_report
from aether.core.updates import UpdateChecker
from aether.core.vault import Vault, plan_vault_command
from aether.core.hud import Hud, Telemetry
from aether.core.briefing import Briefing
from aether.core.routines import RoutineService
from aether.core.scenes import SceneService
from aether.core.tasks.computer_commands import fold, plan_computer_command, single_step_plan
from aether.core.tasks.manager import TaskManager
from aether.core.tasks.models import TaskPlan
from aether.core.tasks.operator_commands import plan_operator_command
from aether.core.tasks.pc_commands import PcCommands
from aether.core.tasks.planner import RuleBasedTaskPlanner
from aether.core.tasks.plugin_commands import PluginCommands
from aether.core.tasks.reminder_commands import plan_reminder_command
from aether.core.usage_stats import UsageStats
from aether.core.watchers import Readings, Watchers
from aether.core.window_context import WindowContext
from aether.core.workspaces import WorkspaceService
from aether.core.language import LanguageService
from aether.core.xp_stats import XPService
from aether.extensions.host_bridge import HostBridge
from aether.extensions.page_watcher import EXTENSION_ID as PAGE_WATCHER_ID, PageWatcher
from aether.extensions.room_sentinel import EXTENSION_ID as ROOM_SENTINEL_ID, MODEL_FILE, RoomSentinel
from aether.database.sqlite_store import SQLiteStore
from aether.extensions.manager import (
    ExtensionManager,
    default_extensions_root,
    default_store_cache_dir,
)
from aether.hand_steering.service import HandSteeringService
from aether.plugins.factory import PluginCodeGenerator, PluginFactoryService
from aether.plugins.host import HostServices, dev_ports
from aether.plugins.manager import PluginManager
from aether.tools.builtin import build_default_tool_registry
from aether.tools.daily import ClipboardAI, ClipboardAction
from aether.tools.deep_windows import resolve_platform_adapter
from aether.tools.models import ToolError, ToolExecutionContext, ToolExecutionError
from aether.tools.pc.common import PcServices
from aether.tools.pc.system import PcSystem
from aether.tools.registry import ToolRegistry
from aether.vision.region import RegionPicker
from aether.vision.service import VisionService
from aether.voice.cloud_tts import ELEVENLABS_API_KEY_SECRET, ElevenLabsTTS, GeminiTTS
from aether.voice.controller import MAX_SPOKEN_CHARS, VoiceEngine
from aether.voice.microphone import MicrophoneSwitch
from aether.voice.neural_tts import NeuralTTSEngine
from aether.voice.piper_tts_engine import PiperTTS
from aether.voice.stt import FasterWhisperSTTEngine
from aether.voice.supertonic_tts import SupertonicTTS
from aether.voice.tts import DEFAULT_VOICE_ID
from aether.voice.tts_router import TTSRouter
from aether.voice.whisper_model import MODEL_NAME, WhisperModelFiles
from aether.voice.xtts_local import XttsLocalTTS

_ASK_FILES = re.compile(
    r"^(?:zapytaj (?:moje|moich) (?:pliki|plików|dokumenty|dokumentów)|(?:poszukaj|szukaj|sprawdź) w moich (?:plikach|dokumentach))"
    r"(?: o)?[:,]?\s+(?P<question>\S.{2,})$",
    re.IGNORECASE,
)
_CLIPBOARD_PHRASES: dict[str, ClipboardAction] = {
    "popraw": "fix", "przetlumacz": "translate", "stresc": "shorten", "wyjasnij": "explain"
}  # fmt: skip


def create_app(
    settings: Settings | None = None,
    *,
    task_step_delay_seconds: float = 0.15,
    ai_provider: AIProvider | None = None,
    secret_store: SecretStore | None = None,
    voice_engine: VoiceEngine | None = None,
    vision_service: VisionService | None = None,
    camera_adapter: CameraAdapter | None = None,
    plugins_dir: Path | None = None,
    plugin_code_generator: PluginCodeGenerator | None = None,
    tool_registry: ToolRegistry | None = None,
    app_launcher: Callable[[str, Path], dict[str, Any]] | None = None,
    deep_windows_adapter: Any | None = None,
    ui_automation_adapter: Any | None = None,
    browser_adapter: Any | None = None,
    browser_allowed_private_hosts: frozenset[str] | tuple[str, ...] = (),
    browser_dns_resolver: Any | None = None,
    autostart: AutostartService | None = None,
    language_service: LanguageService | None = None,
    clipboard_reader: Callable[[], str] | None = None,
    tts_transport: httpx.BaseTransport | None = None,
    plugin_transport: httpx.BaseTransport | None = None,
    computer_backend: ComputerBackend | None = None,
    pc_system: PcSystem | None = None,
    watcher_readings: Readings | None = None,
    local_model_transport: httpx.BaseTransport | None = None,
    catalog_dir: Path | None = None,
    extensions_root: Path | None = None,
    extension_pip_runner: Any | None = None,
    extension_http_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """Construct and wire the FastAPI application."""
    resolved_settings = settings or load_settings()
    logger = configure_logging(
        level=resolved_settings.log_level,
        extra_secrets=(resolved_settings.session_token,),
    )
    store = SQLiteStore(resolved_settings.db_path)
    language = language_service or LanguageService(store)

    app = FastAPI(
        title="AETHER Local Backend",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    resolved_registry = tool_registry or build_default_tool_registry()
    workspace_dir = resolved_settings.workspace_dir or (resolved_settings.data_dir / "workspace")
    workspace_notes_dir = resolved_settings.data_dir / "workspace_notes"
    project_root = resolved_settings.project_root or Path.cwd()
    resolved_plugins_dir = Path(plugins_dir) if plugins_dir is not None else (default_project_root() / "plugins")
    workspace_dir.mkdir(parents=True, exist_ok=True)

    memory_holder: dict[str, MemoryManager] = {}
    playbook_holder: dict[str, PlaybookService] = {}
    vision_holder: dict[str, VisionService] = {}
    camera_holder: dict[str, CameraPipeline] = {}
    ai_holder: dict[str, AIEngine] = {}
    plugin_holder: dict[str, PluginManager] = {}
    plugin_factory_holder: dict[str, PluginFactoryService] = {}
    resolved_secret_store = secret_store or SecretStore(resolved_settings.data_dir / "secrets")

    def _redact_for_cloud(text: str) -> str:
        return ai_holder["engine"].redact_for_cloud(text) if "engine" in ai_holder else redact_text(text)

    def _beside_data(*parts: str) -> Path:
        """Next to the "data" folder, where the user finds it easily: %LOCALAPPDATA%\\AETHER\\..."""
        data_dir = resolved_settings.data_dir
        return (data_dir.parent if data_dir.name == "data" else data_dir).joinpath(*parts)

    resolved_voice_engine = voice_engine or VoiceEngine(
        store,
        tts_engine=TTSRouter(
            base=NeuralTTSEngine(redact=_redact_for_cloud),
            supertonic=SupertonicTTS(resolved_settings.data_dir / "models" / "supertonic-3", transport=tts_transport),
            gemini=GeminiTTS(store, resolved_secret_store.get_secret, redact=_redact_for_cloud, transport=tts_transport),
            elevenlabs=ElevenLabsTTS(
                store, resolved_secret_store.get_secret, redact=_redact_for_cloud, transport=tts_transport
            ),
            piper=PiperTTS(resolved_settings.data_dir / "models" / "piper", transport=tts_transport),
            xtts=XttsLocalTTS(store, transport=tts_transport),
            language=language.current,
        ),
        session_id_provider=lambda: app.state.session_id,
        language=language.current,
        speech_language=language.speech,
        expects_polish=language.expects_polish,
        stt_engine=FasterWhisperSTTEngine(WhisperModelFiles(_beside_data("models", "whisper", MODEL_NAME))),
        redact=_redact_for_cloud,
    )

    notifications = NotificationCenter(store)
    usage = UsageStats(store)
    xp_service = XPService(store)
    store.on_r4_block = lambda reason: notifications.add("security", reason)

    def _on_tool_executed(name: str) -> None:
        usage.tool(name)
        if name == "windows.audio_routing":
            microphone.sync()  # a tool or a scene may have just muted the microphone
        if name == "system.brief":
            xp_service.award("brief")

    resolved_registry.on_executed = _on_tool_executed
    for engine in {resolved_voice_engine.tts_engine, getattr(resolved_voice_engine.tts_engine, "base", None)}:
        if hasattr(engine, "on_fallback"):
            engine.on_fallback = lambda text: notifications.add("voice", text, quiet_seconds=600)

    reminder_service = TimerService(store)
    telemetry = Telemetry()
    vault = Vault(store, lambda: _collect_extra_secrets())

    def _report_time(polish: str, english: str) -> None:
        """An entry in the Activity Center; outside "Do not disturb" also a short tone and one spoken sentence."""
        store.record_event(
            event_type="reminder_due", source="aether.timers", message="Minął termin", session_id=app.state.session_id
        )
        notifications.add("timer", polish)
        if window_context.quiet():
            return
        if load_desktop_settings(store).ui_sounds_enabled:
            time.sleep(resolved_voice_engine.play_timer_sound())
        _speak_quietly(english if language.current() == "en" else polish)

    def _on_overdue(items: list[dict[str, Any]]) -> None:
        for item in items:
            host_services.focus.on_timer(item)
        _report_time(overdue_report(items), overdue_report(items, english=True))

    local_model = LocalModel(local_model_transport)

    def _describe_locally(system: str, text: str) -> tuple[str, str] | None:
        """A description from Ollama, or None when it is off or too slow; never the cloud."""
        models = local_model.models()
        if not models:
            return None
        try:
            reply = local_model.answer(text, models[-1], system=system, seconds=100.0, as_json=True)
        except LocalModelError:
            return None
        return reply["answer"], reply["model"]

    host_services = HostServices(
        store,
        reminders=reminder_service,
        export_dir=workspace_dir,
        generate_text=lambda system, text: ai_holder["engine"].generate_text_sync(system, text),
        transport=plugin_transport,
        dns_resolver=browser_dns_resolver,
        sentinel_enabled=lambda: plugin_holder["manager"].is_enabled("system-sentinel"),
        protected=(resolved_settings.data_dir,),
        own_ports=lambda: {resolved_settings.port},
        describe_locally=_describe_locally,
        notes_dir=workspace_notes_dir,
    )
    host_services.monitor.on_alert = lambda text: notifications.add("system", text)

    def _on_reminder_due(reminder: dict[str, Any]) -> None:
        if host_services.focus.on_timer(reminder):
            xp_service.award("focus")
        _report_time(announcement(reminder), announcement(reminder, english=True))

    reminder_service.on_due = _on_reminder_due
    reminder_service.on_overdue = _on_overdue

    computer: ComputerControl | None = None
    if computer_backend is not None or Win32Backend.available():

        def _files_root() -> Path | None:
            raw = store.get_setting(SETTING_FILES_ROOT, "")
            return Path(raw) if raw else None

        computer = ComputerControl(computer_backend or Win32Backend(), files_root=_files_root)

    def _plugin_enabled(plugin_id: str) -> bool:
        return plugin_holder["manager"].is_enabled(plugin_id)

    window_context = WindowContext(
        store,
        computer.backend if computer else None,
        focus_label=lambda: host_services.focus.active_label() if _plugin_enabled("focus-tracker") else None,
        distractors=lambda: host_services.config("focus-tracker").distractors,
        notify=lambda text: notifications.add("focus", text),
    )
    knowledge = KnowledgeBase(
        store,
        protected=(resolved_settings.data_dir,),
        notes_enabled=lambda: _plugin_enabled("notes-quickpad"),
        generate=lambda system, text: ai_holder["engine"].generate_text_sync(system, text),
        redact=_redact_for_cloud,
    )

    def _read_volume() -> int | None:
        try:
            return resolve_platform_adapter(tool_context).audio_control(action="get").get("volume")
        except Exception:
            return None

    def _apply_preferences(saved: dict[str, Any]) -> None:
        ai_holder["engine"].update_config(response_style=saved.get("response_style"))
        try:
            resolved_voice_engine.update_settings(
                default_voice_id=saved.get("voice_id"), voice_effect=saved.get("voice_effect")
            )
        except ValueError:
            resolved_voice_engine.update_settings(voice_effect=saved.get("voice_effect"))  # the voice was removed

    def _read_preferences() -> dict[str, Any]:
        voice = resolved_voice_engine.get_status()["settings"]
        return {
            "response_style": ai_holder["engine"].get_response_style(), "voice_id": voice["default_voice_id"],
            "voice_effect": voice["voice_effect"],
        }  # fmt: skip

    workspace_service = WorkspaceService(
        store,
        computer.backend if computer else None,
        read_volume=_read_volume,
        read_preferences=_read_preferences,
        apply_preferences=_apply_preferences,
    )
    region_picker = RegionPicker(
        computer.backend if computer else None,
        on_blocked=lambda reason: store.record_security_event(
            decision="blocked_r4", reason=reason, session_id=app.state.session_id, risk_level="R4",
            tool_name="vision.analyze_screen",
        ),
    )  # fmt: skip
    clipboard_history = (
        ClipboardHistory(computer.backend, extra_secrets=lambda: _collect_extra_secrets()) if computer else None
    )
    # Outside Windows, and in contexts without these services, the Windows tools report that they are unavailable.
    pc_services = (
        PcServices(
            pc_system,
            protected=(resolved_settings.data_dir,),
            clipboard_history=clipboard_history,
            language=language.current,
            store=store,
        )
        if pc_system is not None or Win32Backend.available()
        else None
    )
    microphone = MicrophoneSwitch(resolved_voice_engine, lambda: pc_services.system if pc_services else None)
    environment = Environment(window_context.set_manual, window_context.quiet)
    reminder_service.set_dnd = window_context.set_manual
    reminder_service.read_dnd = lambda: window_context.dnd()["manual"]

    def _speak_quietly(text: str) -> None:
        if resolved_voice_engine.get_status()["settings"]["voice_enabled"]:
            resolved_voice_engine.speak(text[:MAX_SPOKEN_CHARS], wait=False)

    def _speak_offline(text: str, spoken_language: str) -> None:
        """With the chosen voice if it works without the internet, otherwise with the default local one."""
        chosen = resolved_voice_engine.get_status()["settings"]["default_voice_id"]
        offline = any(voice.id == chosen and not voice.online for voice in resolved_voice_engine.tts_engine.list_voices())
        resolved_voice_engine.speak(
            text, voice_id=chosen if offline else DEFAULT_VOICE_ID, wait=False, language=spoken_language
        )

    watchers = Watchers(
        store,
        quiet=window_context.quiet,
        notify=lambda text: notifications.add("system", text),
        speak=_speak_quietly,
        language=language.current,
        readings=watcher_readings,
    )
    host_services.monitor.superseded = lambda: watchers.config().resources
    dev_operator = DevOperator(
        lambda: [project_root, *(Path(path) for path in host_services.config("git-pulse").repositories)],
        own=project_root,
        report=watchers.report,
    )
    brief = BriefService(
        store, reminder_service, host_services, _plugin_enabled,
        xtts=getattr(resolved_voice_engine.tts_engine, "xtts", None), ollama=local_model, notes_dir=workspace_notes_dir,
    )  # fmt: skip
    hud = Hud(
        telemetry, ports=dev_ports.development_servers, microphone=microphone.state, timers=reminder_service.running
    )
    briefing = Briefing(
        load=lambda: telemetry.load(settle=True), timers=reminder_service.running, microphone=microphone.state,
        ports=dev_ports.development_servers, git=lambda: dev_operator.git_summary(None), language=language.current,
    )  # fmt: skip
    tool_context = ToolExecutionContext(
        workspace_notes_dir=workspace_notes_dir,
        host=resolved_settings.host,
        port=resolved_settings.port,
        diagnostics_provider=lambda: collect_diagnostics(
            store,
            voice_engine=resolved_voice_engine,
            vision_service=vision_holder.get("service"),
            plugin_manager=plugin_holder.get("manager"),
            camera_pipeline=camera_holder.get("pipeline"),
            ai_engine=ai_holder.get("engine"),
        ),
        registry_summary_provider=lambda: resolved_registry.list_tools(tool_context),
        workspace_dir=workspace_dir,
        allowed_read_roots=(workspace_dir, workspace_notes_dir, project_root),
        allowed_write_roots=(workspace_dir, workspace_notes_dir),
        app_launcher=app_launcher,
        memory_search_provider=lambda q, cat: memory_holder["manager"].search_memory_and_tasks(q, cat),
        memory_remember_provider=lambda key, title, content: memory_holder["manager"].create_or_upsert_entry(
            category="user",
            key=key,
            title=title,
            content=content,
            source="user_explicit",
            confirmed=True,
        ),
        playbook_save_provider=lambda trigger, steps, avoid: playbook_holder["service"].save_playbook(
            trigger_pattern=trigger,
            steps=steps,
            avoid_errors=avoid,
        ),
        playbook_list_provider=lambda q: playbook_holder["service"].list_playbooks(query=q),
        playbook_delete_provider=lambda pb_id: playbook_holder["service"].delete_playbook(pb_id),
        plugin_factory_generate_provider=lambda goal, name: plugin_factory_holder[
            "service"
        ].generate_plugin_sync(
            goal=goal,
            plugin_name=name,
        ).model_dump(),
        vision_analyze_provider=lambda mode, prompt, target="screen": vision_holder[
            "service"
        ].analyze_sync_for_tool(mode=mode, prompt=prompt, target=target),
        vision_foreground_window_provider=lambda: vision_holder["service"].get_foreground_window(),
        deep_windows_adapter=deep_windows_adapter,
        ui_automation_adapter=ui_automation_adapter,
        browser_adapter=browser_adapter,
        browser_allowed_private_hosts=frozenset(browser_allowed_private_hosts),
        browser_dns_resolver=browser_dns_resolver,
        computer=computer,
        reminders=reminder_service,
        clipboard_ai=ClipboardAI(lambda system, text: ai_holder["engine"].generate_text_sync(system, text)),
        pause_listening_provider=resolved_voice_engine.pause_listening,
        brief=brief,
        workspaces=workspace_service,
        knowledge=knowledge,
        pc=pc_services,
        environment=environment,
        watchers=watchers,
        dev=dev_operator,
        vault=vault,
        briefing=briefing,
    )
    tool_context.clipboard_ai.private_log = lambda: load_desktop_settings(store).clipboard_private_log
    memory_manager = MemoryManager(
        store,
        project_root=project_root,
        workspace_dir=workspace_dir,
        tool_registry=resolved_registry,
        tool_context=tool_context,
        session_id_provider=lambda: app.state.session_id,
        extra_secrets=(resolved_settings.session_token,),
    )
    memory_holder["manager"] = memory_manager
    playbook_service = PlaybookService(
        store,
        session_id_provider=lambda: app.state.session_id,
        extra_secrets=(resolved_settings.session_token,),
    )
    playbook_holder["service"] = playbook_service

    def _on_task_finished(task: dict[str, Any]) -> None:
        if (task.get("result") or {}).get("dry_run"):
            return
        memory_manager.record_task_outcome(task)
        playbook_service.learn_from_completed_task(task)
        if task.get("status") == "completed":
            xp_service.award("task")

    permission_manager = PermissionManager(
        store,
        resolved_registry,
        session_id_provider=lambda: app.state.session_id,
    )
    plugin_manager = PluginManager(
        store,
        resolved_registry,
        plugins_dir=resolved_plugins_dir,
        session_id_provider=lambda: app.state.session_id,
        host_services=host_services,
    )
    plugin_holder["manager"] = plugin_manager
    scene_service = SceneService(store, resolved_registry, tool_context)

    def _run_routine_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        """The usual permission check; a routine never gets more than R1 and never asks for consent."""
        _spec, result = run_without_consent(app.state, name, args)
        if result is None:
            raise ToolExecutionError("To działanie wymaga Twojej zgody, więc rutyna go nie wykona.")
        return result

    routines = RoutineService(
        store,
        run_tool=_run_routine_tool,
        quiet=window_context.quiet,
        notify=lambda text: (notifications.add("routine", text), xp_service.award("routine")),
        speak=_speak_quietly,
        language=language.current,
    )

    def _apply_imported(saved: dict[str, str]) -> None:
        resolved_voice_engine.update_settings(
            speech_rate=float(saved["voice.speech_rate"]) if "voice.speech_rate" in saved else None,
            volume=float(saved["voice.volume"]) if "voice.volume" in saved else None,
            voice_effect=saved.get("voice.effect"),
        )

    backup = BackupService(
        store,
        host_services,
        scenes=scene_service,
        playbooks=playbook_service,
        context=window_context,
        directory=workspace_dir,
        on_imported=_apply_imported,
    )

    def _plan_clipboard_command(command: str) -> TaskPlan | None:
        """"popraw tekst ze schowka", "stresc schowek": the same consent as with the buttons."""
        words = fold(command).split()
        if len(words) not in {2, 3, 4} or words[-1] not in {"schowka", "schowek"}:
            return None
        action = _CLIPBOARD_PHRASES.get(words[0])
        text = _read_local_clipboard_text(SimpleNamespace(app=app)).strip() if action else ""
        return plan_clipboard_action(app.state, action, text) if action and text else None

    def _plan_knowledge_question(command: str) -> TaskPlan | None:
        """"zapytaj moje pliki o …": the same consent as ``/ask-docs``."""
        match = _ASK_FILES.match(command.strip())
        if match is None or not ai_holder["engine"].is_api_key_configured():
            return None
        try:
            ref = knowledge.hold(match["question"])
        except KnowledgeError:
            return None
        return single_step_plan("Pytanie do moich plików", "knowledge.ask", {"ref": ref}, mutates=False)

    def _port_holder(port: int) -> int | None:
        try:
            found = dev_ports.list_ports(port)["ports"]
        except ToolError:
            return None
        return found[0]["pid"] if len(found) == 1 else None

    plugin_commands = PluginCommands(
        _plugin_enabled, lambda: _read_local_clipboard_text(SimpleNamespace(app=app)), _port_holder
    )
    task_manager = TaskManager(
        store,
        host=resolved_settings.host,
        port=resolved_settings.port,
        session_id_provider=lambda: app.state.session_id,
        tool_registry=resolved_registry,
        permission_manager=permission_manager,
        tool_context=tool_context,
        planner=RuleBasedTaskPlanner(
            (
                plan_computer_command, plan_reminder_command, plugin_commands.plan, workspace_service.plan_command,
                scene_service.plan_command, plan_operator_command, plan_vault_command, _plan_clipboard_command, _plan_knowledge_question,
                PcCommands(pc_services).plan,
            )  # fmt: skip
        ),
        step_delay_seconds=task_step_delay_seconds,
        on_task_finished=_on_task_finished,
        formal=lambda: "engine" in ai_holder and ai_holder["engine"].get_persona_mode() == "protocol",
        task_guard=computer.guard_task if computer else None,
        on_cancel=computer.emergency_stop if computer else None,
    )
    if computer is not None:
        computer.on_failsafe = task_manager.cancel_all_active_tasks
        computer.on_blocked = lambda reason: store.record_security_event(
            decision="blocked_r4", reason=reason, session_id=app.state.session_id, risk_level="R4"
        )

    def _collect_extra_secrets() -> tuple[str, ...]:
        secrets: list[str] = [resolved_settings.session_token]
        for name in (GEMINI_API_KEY_SECRET, ELEVENLABS_API_KEY_SECRET):
            key = resolved_secret_store.get_secret(name)
            if key:
                secrets.append(key)
        return tuple(secrets)

    resolved_provider = ai_provider or GeminiProvider(
        api_key_provider=lambda: resolved_secret_store.get_secret(GEMINI_API_KEY_SECRET),
        extra_secrets_provider=_collect_extra_secrets,
    )
    if isinstance(resolved_provider, GeminiProvider):
        resolved_provider.on_request = usage.gemini_request
        resolved_provider.on_tokens = usage.gemini_tokens
    ai_engine = AIEngine(
        store,
        resolved_provider,
        session_id_provider=lambda: app.state.session_id,
        memory_context_provider=memory_manager.build_prompt_context,
        default_model=resolved_settings.default_ai_model,
        secret_store=resolved_secret_store,
        extra_secrets_provider=_collect_extra_secrets,
    )
    resolved_vision_service = vision_service or VisionService(
        store,
        ai_engine=ai_engine,
        workspace_dir=workspace_dir,
        session_id_provider=lambda: app.state.session_id,
        region_provider=region_picker.picture,
    )
    vision_holder["service"] = resolved_vision_service
    camera_pipeline = CameraPipeline(
        store,
        adapter=camera_adapter or OpenCVCameraAdapter(models_dir=resolved_settings.data_dir / "models"),
        session_id_provider=lambda: app.state.session_id,
    )
    camera_holder["pipeline"] = camera_pipeline
    aether_space_service = AetherSpaceService(store, camera_pipeline) if feature_flags.ENABLE_AETHER_SPACE else None
    hand_steering_service = HandSteeringService(
        store,
        camera_pipeline,
        task_manager=task_manager,
        permission_manager=permission_manager,
        voice_engine=resolved_voice_engine,
        session_id_provider=lambda: app.state.session_id,
    )
    ai_holder["engine"] = ai_engine
    ai_engine.style_override = window_context.response_style
    ai_engine.language = language.current
    ai_engine.custom_prompt = CustomPrompt(store, _beside_data())
    intent_planner = HybridIntentPlanner(
        ai_engine=ai_engine,
        tool_registry=resolved_registry,
        tool_context=tool_context,
        playbook_hints_provider=playbook_service.build_router_hint_block,
    )
    plugin_factory = PluginFactoryService(
        store,
        plugin_manager,
        staging_dir=resolved_settings.data_dir / "plugin_factory_staging",
        ai_engine=ai_engine,
        code_generator=plugin_code_generator,
        session_id_provider=lambda: app.state.session_id,
        extra_secrets_provider=_collect_extra_secrets,
    )
    plugin_factory_holder["service"] = plugin_factory

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        store.initialize()
        recovered = store.prepare_startup_session_recovery(
            "Zadanie zostało przerwane przed ponownym uruchomieniem backendu."
        )
        session_id = str(uuid.uuid4())
        store.record_session_start(session_id, client_type="backend")
        store.record_event(
            event_type="backend_started",
            source="aether.api",
            message=f"Backend started on {resolved_settings.host}:{resolved_settings.port}",
            session_id=session_id,
        )
        if recovered > 0:
            store.record_event(
                event_type="tasks_recovered",
                source="aether.tasks",
                message=f"Przygotowano {recovered} przerwanych zadań do bezpiecznego odzyskania sesji",
                session_id=session_id,
            )
        application.state.session_id = session_id
        application.state.started_monotonic = time.monotonic()
        try:
            plugin_manager.refresh()
        except Exception:
            pass
        try:
            plugin_factory.reload_candidates()
        except Exception:
            pass
        try:
            memory_manager.refresh_project_memory()
        except Exception:
            pass
        logger.info(
            "AETHER backend initialized on %s:%s (session=%s)",
            resolved_settings.host,
            resolved_settings.port,
            session_id,
        )
        ai_engine.bind_event_loop()
        scene_service.seed()
        reminder_service.start()
        host_services.monitor.start()
        window_context.start()
        routines.start()
        watchers.start()
        microphone.start()
        if knowledge.folders():
            knowledge.start_refresh()
        if clipboard_history is not None:
            clipboard_history.set_enabled(load_desktop_settings(store).clipboard_history_enabled)
        try:
            resolved_voice_engine.resume_wake_monitor()
        except Exception:
            logger.warning("Wake monitor could not be started")
        page_watcher.start_if_enabled(initial_delay=5.0)
        try:
            yield
        finally:
            camera_pipeline.stop()
            room_sentinel.stop(clear=True, wait=1.0)
            page_watcher.stop(clear=True, wait=1.0)
            reminder_service.stop()
            host_services.monitor.stop()
            window_context.stop()
            routines.stop()
            watchers.stop()
            microphone.stop()
            dev_operator.stop()
            knowledge.stop()
            region_picker.cancel()
            if clipboard_history is not None:
                clipboard_history.set_enabled(False)
            if pc_services is not None and pc_services.power_timer is not None:
                pc_services.power_timer.cancel()  # the consent was given to this running AETHER
            resolved_voice_engine.shutdown()
            task_manager.shutdown(timeout=2.0)
            await ai_engine.close()
            store.record_event(
                event_type="backend_stopped",
                source="aether.api",
                message="Backend stopped cleanly",
                session_id=session_id,
            )
            logger.info("AETHER backend shut down cleanly")

    app.router.lifespan_context = lifespan
    app.state.settings = resolved_settings
    app.state.project_root = project_root
    app.state.vault = vault
    app.state.hud = hud
    app.state.telemetry = telemetry
    app.state.store = store
    app.state.secret_store = resolved_secret_store
    app.state.tool_registry = resolved_registry
    app.state.tool_context = tool_context
    app.state.permission_manager = permission_manager
    resolved_catalog_dir = (
        Path(catalog_dir) if catalog_dir is not None else (default_project_root() / "catalog")
    )
    resolved_extensions_root = (
        Path(extensions_root)
        if extensions_root is not None
        else default_extensions_root(resolved_settings.data_dir)
    )
    extension_manager = ExtensionManager(
        store,
        catalog_dir=resolved_catalog_dir,
        extensions_root=resolved_extensions_root,
        store_cache_dir=default_store_cache_dir(resolved_settings.data_dir),
        session_id_provider=lambda: app.state.session_id,
        pip_runner=extension_pip_runner,
        http_transport=extension_http_transport,
        xp=xp_service,
        language=language.current,
    )

    def _sentinel_model() -> Path | None:
        installed = store.get_installed_extension(ROOM_SENTINEL_ID)
        return Path(str(installed["install_path"])) / MODEL_FILE if installed else None

    def _extension_stopped(extension_id: str, delete_data: bool) -> None:
        if extension_id == ROOM_SENTINEL_ID:
            room_sentinel.delete_data() if delete_data else room_sentinel.stop(clear=True)
        elif extension_id == PAGE_WATCHER_ID:
            page_watcher.delete_data() if delete_data else page_watcher.stop(clear=True)

    def _page_watcher_enabled() -> bool:
        row = store.get_installed_extension(PAGE_WATCHER_ID)
        return bool(row and row.get("status") == "enabled")

    room_sentinel = RoomSentinel(
        store,
        resolved_secret_store,
        model_path=_sentinel_model,
        speak=_speak_offline,
        quiet=window_context.quiet,
        language=language.current,
        voice_enabled=lambda: resolved_voice_engine.get_status()["settings"]["voice_enabled"],
    )
    page_watcher = PageWatcher(
        store,
        resolved_secret_store,
        is_extension_enabled=_page_watcher_enabled,
        speak=_speak_offline,
        quiet=window_context.quiet,
        language=language.current,
        voice_enabled=lambda: resolved_voice_engine.get_status()["settings"]["voice_enabled"],
    )
    extension_manager.on_stopped = _extension_stopped
    app.state.room_sentinel = room_sentinel
    app.state.page_watcher = page_watcher
    app.state.plugin_manager = plugin_manager
    app.state.plugin_factory = plugin_factory
    app.state.extension_manager = extension_manager
    app.state.host_bridge = HostBridge(app.state, extension_manager)
    app.state.language = language
    app.state.host_services = host_services
    app.state.notifications = notifications
    app.state.usage_stats = usage
    app.state.xp_service = xp_service
    app.state.window_context = window_context
    app.state.microphone = microphone
    app.state.environment = environment
    app.state.watchers = watchers
    app.state.dev_operator = dev_operator
    app.state.knowledge = knowledge
    app.state.backup = backup
    app.state.local_model = local_model
    app.state.brief = brief
    app.state.routines = routines
    app.state.workspace_service = workspace_service
    app.state.region_picker = region_picker
    app.state.clipboard_history = clipboard_history
    app.state.pc_services = pc_services
    app.state.memory_manager = memory_manager
    app.state.playbook_service = playbook_service
    app.state.task_manager = task_manager
    app.state.ai_engine = ai_engine
    app.state.intent_planner = intent_planner
    app.state.reminder_service = reminder_service
    app.state.scene_service = scene_service
    app.state.voice_engine = resolved_voice_engine
    app.state.vision_service = resolved_vision_service
    app.state.camera_pipeline = camera_pipeline
    app.state.aether_space_service = aether_space_service
    app.state.hand_steering_service = hand_steering_service
    app.state.document_store = DocumentStore()
    app.state.autostart = autostart or AutostartService()
    app.state.clipboard_reader = clipboard_reader
    app.state.update_checker = UpdateChecker(__version__)
    app.state.session_id = "uninitialized"
    app.state.started_monotonic = time.monotonic()

    # CORS is NOT authentication; it only restricts browser origins alongside Host/Bearer checks.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Aether-UI"],
    )
    app.add_middleware(LocalIsolationMiddleware, settings=resolved_settings)
    app.include_router(tasks_router)
    app.include_router(ai_router)
    app.include_router(assistant_router)
    app.include_router(commands_router)
    app.include_router(computer_router)
    app.include_router(daily_router)
    app.include_router(operations_router)
    app.include_router(routines_router)
    app.include_router(permissions_router)
    app.include_router(plugins_router)
    app.include_router(extensions_router)
    app.include_router(memory_router)
    app.include_router(voice_router)
    app.include_router(vision_router)
    app.include_router(aether_space_router)
    app.include_router(hand_steering_router)
    app.include_router(system_router)
    app.include_router(documents_router)
    app.include_router(demo_router)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("aether.api").error(
            "Unhandled error on %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    @app.get("/api/health")
    @app.get("/health")
    def health() -> dict[str, Any]:
        """Minimal liveness probe without sensitive environment data."""
        return {
            "status": "ok",
            "service": "aether-backend",
            "version": __version__,
        }

    @app.get("/api/v1/health", dependencies=[Depends(require_session_token)])
    def api_health() -> dict[str, Any]:
        """Authenticated backend and SQLite health check matching system.health_check."""
        db_stats = store.get_stats()
        return {
            "status": "ok" if db_stats.get("exists") else "degraded",
            "service": "aether-backend",
            "version": __version__,
            "host": resolved_settings.host,
            "port": resolved_settings.port,
            "database_exists": bool(db_stats.get("exists")),
            "sqlite_version": db_stats.get("sqlite_version"),
            "database": db_stats,
        }

    @app.get("/api/v1/status", dependencies=[Depends(require_session_token)])
    def get_status(request: Request) -> dict[str, Any]:
        """Return authenticated runtime status and recent persisted events."""
        uptime = round(time.monotonic() - request.app.state.started_monotonic, 2)
        orb_state = task_manager.derive_orb_state()
        if orb_state == "idle":
            voice_state = resolved_voice_engine.get_status()["state"]
            if voice_state == "listening":
                orb_state = "listening"
        return {
            "status": "online",
            "orb_state": orb_state,
            "version": __version__,
            "host": resolved_settings.host,
            "port": resolved_settings.port,
            "session_id": request.app.state.session_id,
            "uptime_seconds": uptime,
            "database": store.get_stats(),
            "recent_events": store.list_recent_events(limit=10),
        }

    @app.get("/api/v1/diagnostics", dependencies=[Depends(require_session_token)])
    def get_diagnostics() -> dict[str, Any]:
        """Return real local environment and hardware diagnostics."""
        store.record_event(
            event_type="diagnostics_checked",
            source="aether.diagnostics",
            message="Environment diagnostics collected",
            session_id=app.state.session_id,
        )
        return collect_diagnostics(
            store,
            voice_engine=resolved_voice_engine,
            vision_service=resolved_vision_service,
            plugin_manager=plugin_manager,
            camera_pipeline=camera_pipeline,
            ai_engine=ai_engine,
        )

    return app
