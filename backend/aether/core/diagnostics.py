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


def check_ollama() -> ToolCheck:
    """Check whether Ollama is installed locally (Stage 1 does not require it)."""
    resolved = shutil.which("ollama")
    if not resolved and os.name == "nt":
        candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.is_file():
            resolved = str(candidate)
    if not resolved:
        return ToolCheck(
            name="ollama",
            available=False,
            details="Not installed (optional in Stage 1)",
        )
    ok, output = _run_probe([resolved, "--version"])
    return ToolCheck(
        name="ollama",
        available=ok,
        version=output if ok and output else None,
        path=resolved,
        details=None if ok else (output or "Installed, probe failed"),
    )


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
    """Report real microphone, STT, and TTS availability without activating hardware."""
    if voice_engine is not None:
        status = voice_engine.get_status()
        mic_ok = bool(status.get("audio_input_available"))
        stt = status.get("stt_engine") or {}
        tts = status.get("tts_engine") or {}
        return [
            ToolCheck(
                name="voice_microphone",
                available=mic_ok,
                details="Mikrofon dostępny (domyślnie wyłączony)" if mic_ok else "Brak wykrytego sterownika/mikrofonu",
            ),
            ToolCheck(
                name="voice_stt",
                available=bool(stt.get("available")),
                version=str(stt.get("name")) if stt.get("available") else None,
                details=stt.get("reason"),
            ),
            ToolCheck(
                name="voice_tts",
                available=bool(tts.get("available")),
                version=str(tts.get("name")) if tts.get("available") else None,
                details=tts.get("reason"),
            ),
        ]

    from aether.voice.audio_input import LocalAudioInput
    from aether.voice.stt import FasterWhisperSTTEngine
    from aether.voice.tts import LocalTTSEngine

    audio_in = LocalAudioInput()
    stt_cap = FasterWhisperSTTEngine().capability()
    tts_cap = LocalTTSEngine().capability()
    mic_ok = audio_in.device_available
    return [
        ToolCheck(
            name="voice_microphone",
            available=mic_ok,
            details="Mikrofon dostępny (domyślnie wyłączony)" if mic_ok else audio_in.availability_reason(),
        ),
        ToolCheck(
            name="voice_stt",
            available=stt_cap.available,
            version=stt_cap.name if stt_cap.available else None,
            details=stt_cap.reason,
        ),
        ToolCheck(
            name="voice_tts",
            available=tts_cap.available,
            version=tts_cap.name if tts_cap.available else None,
            details=tts_cap.reason,
        ),
    ]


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
        check_ollama(),
        check_webview2(),
        *voice_checks,
        *vision_checks,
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
            "local_ai": any(c.name == "ollama" and c.available for c in checks),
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
