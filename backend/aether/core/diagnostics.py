"""Real environment and hardware diagnostics for AETHER."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aether.database.sqlite_store import SQLiteStore


@dataclass(frozen=True, slots=True)
class ToolCheck:
    """Result of probing a local tool or runtime."""

    name: str
    available: bool
    version: str | None = None
    path: str | None = None
    details: str | None = None


def _run_probe(cmd: list[str], timeout: float = 2.5) -> tuple[bool, str]:
    """Run a short read-only version probe without shell interpolation."""
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=timeout,
            check=False,
        )
        output = (completed.stdout or completed.stderr or "").strip()
        first_line = output.splitlines()[0].strip() if output else ""
        return completed.returncode == 0, first_line
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def check_python() -> ToolCheck:
    """Report the active Python interpreter running the backend."""
    arch = platform.architecture()[0]
    return ToolCheck(
        name="python",
        available=True,
        version=f"{platform.python_version()} ({arch})",
        path=sys.executable,
    )


def check_command_tool(name: str, executable: str, args: list[str]) -> ToolCheck:
    """Probe an external CLI tool if present on PATH."""
    resolved = shutil.which(executable)
    if not resolved:
        return ToolCheck(name=name, available=False, details="Not found on PATH")
    ok, output = _run_probe([resolved, *args])
    return ToolCheck(
        name=name,
        available=ok,
        version=output if ok and output else None,
        path=resolved,
        details=None if ok else (output or "Probe failed"),
    )


def check_gpu() -> ToolCheck:
    """Probe NVIDIA GPU availability via nvidia-smi without failing if absent."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return ToolCheck(name="gpu", available=False, details="nvidia-smi not found")
    ok, output = _run_probe(
        [smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"]
    )
    if not ok or not output:
        return ToolCheck(
            name="gpu",
            available=False,
            path=smi,
            details=output or "Unable to query GPU",
        )
    return ToolCheck(name="gpu", available=True, version=output, path=smi)


def check_webview2() -> ToolCheck:
    """Check presence of Microsoft Edge WebView2 Runtime on Windows."""
    if os.name != "nt":
        return ToolCheck(name="webview2", available=False, details="Windows only")
    candidates = (
        Path(r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application"),
        Path(r"C:\Program Files\Microsoft\EdgeWebView\Application"),
    )
    for path in candidates:
        if path.exists():
            return ToolCheck(name="webview2", available=True, path=str(path))
    return ToolCheck(name="webview2", available=False, details="Runtime directory not found")


def check_voice_components(voice_engine: Any = None) -> list[ToolCheck]:
    """Report real speaker, microphone, STT, TTS, and wake detectors without activating hardware."""
    if voice_engine is None:
        from aether.voice.audio_input import LocalAudioInput
        from aether.voice.audio_output import LocalAudioOutput
        from aether.voice.stt import FasterWhisperSTTEngine
        from aether.voice.neural_tts import NeuralTTSEngine
        from aether.voice.wake_word import OpenWakeWordAdapter

        audio_in, audio_out = LocalAudioInput(), LocalAudioOutput()
        status: dict[str, Any] = {
            "audio_input_available": audio_in.device_available,
            "audio_input_device": audio_in.device_name,
            "audio_input_reason": audio_in.availability_reason(),
            "audio_output_available": audio_out.device_available,
            "audio_output_device": audio_out.device_name,
            "audio_output_reason": audio_out.availability_reason(),
            "stt_engine": FasterWhisperSTTEngine().capability().model_dump(),
            "tts_engine": NeuralTTSEngine().capability().model_dump(),
            "wake_word_engine": OpenWakeWordAdapter().capability().model_dump(),
        }
    else:
        status = voice_engine.get_status()

    mic_ok = bool(status.get("audio_input_available"))
    speaker_ok = bool(status.get("audio_output_available"))
    monitoring = bool(status.get("wake_monitor_active"))
    mic_state = "nasłuchuje lokalnie wybudzenia" if monitoring else "wyłączony do czasu użycia"

    def engine_check(name: str, capability: dict[str, Any] | None) -> ToolCheck:
        cap = capability or {}
        ok = bool(cap.get("available"))
        return ToolCheck(
            name=name,
            available=ok,
            version=str(cap.get("name")) if ok else None,
            details=cap.get("reason"),
        )

    def opt_in_check(name: str, *, ready: bool, enabled: bool, details: str | None) -> ToolCheck:
        state = ("włączony" if enabled else "wyłączony") if ready else None
        return ToolCheck(name=name, available=ready, version=state, details=details)

    standby = status.get("standby") or {}
    paused = status.get("wake_monitor_reason")
    return [
        ToolCheck(
            name="voice_speaker",
            available=speaker_ok,
            version=status.get("audio_output_device") if speaker_ok else None,
            details="Domyślny głośnik Windows" if speaker_ok else status.get("audio_output_reason"),
        ),
        engine_check("voice_tts", status.get("tts_engine")),
        ToolCheck(
            name="voice_microphone",
            available=mic_ok,
            version=status.get("audio_input_device") if mic_ok else None,
            details=f"Mikrofon dostępny ({mic_state})"
            if mic_ok
            else status.get("audio_input_reason") or "Brak wykrytego sterownika/mikrofonu",
        ),
        engine_check("voice_stt", status.get("stt_engine")),
        opt_in_check(
            "wake_word",
            ready=bool(standby.get("available")) and mic_ok,
            enabled=bool(standby.get("enabled")),
            details=paused or standby.get("reason") or (None if mic_ok else "Brak mikrofonu"),
        ),
        opt_in_check(
            "double_clap",
            ready=mic_ok,
            enabled=bool(status.get("double_clap_enabled")),
            details=(paused or "Lokalny detektor CPU, bez dodatkowych pakietów") if mic_ok else "Brak mikrofonu",
        ),
    ]


def check_camera(camera_pipeline: Any = None) -> list[ToolCheck]:
    """Report AetherSpace and Hand Steering readiness without opening the camera."""
    from aether.config import features as feature_flags

    if camera_pipeline is not None:
        reason, mode = camera_pipeline.availability_reason(), camera_pipeline.mode
    else:
        from aether.camera.adapter import OpenCVCameraAdapter

        reason, mode = OpenCVCameraAdapter().availability_reason(), None
    space_check = (
        ToolCheck(
            name="aether_space",
            available=reason is None,
            version=("włączony" if mode == "aether_space" else "wyłączony") if reason is None else None,
            details=reason or "Podgląd i śledzenie dłoni gotowe (CPU). Kamerę włączasz ręcznie.",
        )
        if feature_flags.ENABLE_AETHER_SPACE
        else ToolCheck(
            name="aether_space",
            available=False,
            version=None,
            details="Wyłączone flagą funkcji (pojawi się w kolejnej aktualizacji).",
        )
    )
    steering_check = ToolCheck(
        name="hand_steering",
        available=reason is None,
        version=("włączony" if mode == "hand_steering" else "wyłączony") if reason is None else None,
        details=reason or "Gesty poza oknem AR gotowe (CPU). Tryb włączasz ręcznie.",
    )
    return [space_check, steering_check]


def check_gemini(ai_engine: Any) -> ToolCheck:
    """Report whether Gemini is configured (no network request, never the key itself)."""
    configured = bool(ai_engine.is_api_key_configured())
    return ToolCheck(
        name="gemini_api",
        available=configured,
        version=ai_engine.get_configured_model() if configured else None,
        details="Klucz API zapisany lokalnie. Połączenie sprawdzisz w AI / Gemini."
        if configured
        else "Brak klucza API — dodaj go w Ustawienia → AI / Gemini.",
    )


def check_vision_components(vision_service: Any = None) -> list[ToolCheck]:
    """Report real on-demand Vision capture & OCR availability without capturing any frame."""
    if vision_service is not None:
        st = vision_service.get_status()
        return [
            ToolCheck(
                name="vision_capture",
                available=bool(st.get("capture_available")),
                version=str(st.get("capture_engine")) if st.get("capture_available") else None,
                details=st.get("capture_reason") or "Przechwytywanie na żądanie gotowe (bez nagrywania w tle)",
            ),
            ToolCheck(
                name="vision_ocr",
                available=bool(st.get("ocr_available")),
                version=str(st.get("ocr_engine")) if st.get("ocr_available") else None,
                details=st.get("ocr_reason") or "Lokalny silnik OCR gotowy",
            ),
        ]

    from aether.vision.capture import LocalScreenCapture
    from aether.vision.ocr import LocalOCREngine

    cap = LocalScreenCapture()
    ocr = LocalOCREngine()
    cap_ok = cap.is_available()
    ocr_ok = ocr.is_available()
    return [
        ToolCheck(
            name="vision_capture",
            available=cap_ok,
            version=cap.engine_name if cap_ok else None,
            details=cap.availability_reason() or "Przechwytywanie na żądanie gotowe (bez nagrywania w tle)",
        ),
        ToolCheck(
            name="vision_ocr",
            available=ocr_ok,
            version=ocr.engine_name if ocr_ok else None,
            details=ocr.availability_reason() or "Lokalny silnik OCR gotowy",
        ),
    ]


def collect_diagnostics(
    store: SQLiteStore,
    *,
    voice_engine: Any = None,
    vision_service: Any = None,
    plugin_manager: Any = None,
    camera_pipeline: Any = None,
    ai_engine: Any = None,
) -> dict[str, Any]:
    """Collect real, non-fabricated diagnostics about the local environment."""
    npm_exec = "npm.cmd" if os.name == "nt" else "npm"
    voice_checks = check_voice_components(voice_engine)
    vision_checks = check_vision_components(vision_service)
    discovered_plugins, enabled_plugins = (
        plugin_manager.get_counts() if plugin_manager is not None else (0, 0)
    )
    plugin_check = ToolCheck(
        name="plugins",
        available=True,
        version=f"{enabled_plugins}/{discovered_plugins} aktywnych",
        details=(
            f"Wykryte rozszerzenia: {discovered_plugins}, aktywne: {enabled_plugins} "
            "(wymagają walidacji, testów i jawnej akceptacji)."
        ),
    )
    checks = [
        check_python(),
        check_command_tool("git", "git", ["--version"]),
        check_command_tool("node", "node", ["--version"]),
        check_command_tool("npm", npm_exec, ["--version"]),
        check_gpu(),
        check_webview2(),
        *voice_checks,
        *vision_checks,
        *check_camera(camera_pipeline),
        *([check_gemini(ai_engine)] if ai_engine is not None else []),
        plugin_check,
    ]
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "readiness": {
            "core_backend": True,
            "voice_stt": any(c.name == "voice_stt" and c.available for c in checks),
            "voice_tts": any(c.name == "voice_tts" and c.available for c in checks),
            "vision_capture": any(c.name == "vision_capture" and c.available for c in checks),
            "vision_ocr": any(c.name == "vision_ocr" and c.available for c in checks),
        },
        "plugins": {
            "discovered": discovered_plugins,
            "enabled": enabled_plugins,
        },
        "database": store.get_stats(),
        "tools": [asdict(c) for c in checks],
    }
