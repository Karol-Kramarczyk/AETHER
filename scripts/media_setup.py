"""Pobiera lokalne modele Wake Word, dłoni (AetherSpace i Hand Steering) i STT (jednorazowo, na wyraźne żądanie).

Uruchom:  backend\\.venv\\Scripts\\python.exe scripts\\media_setup.py
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from aether.config.settings import load_settings  # noqa: E402
from aether.camera.adapter import HAND_MODEL_FILENAME  # noqa: E402
from aether.voice.whisper_model import MODEL_NAME, WhisperModelFiles  # noqa: E402

HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)
HAND_MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"


def setup_hand_model() -> str:
    target = load_settings().data_dir / "models" / HAND_MODEL_FILENAME
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == HAND_MODEL_SHA256:
        return "już pobrany"
    with urllib.request.urlopen(HAND_MODEL_URL, timeout=60) as response:
        data = response.read(64 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != HAND_MODEL_SHA256:
        raise RuntimeError("niezgodna suma SHA-256 — plik odrzucono")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return "pobrano"


def setup_wake_word() -> str:
    from openwakeword import utils
    from aether.voice.wake_word import bundled_openwakeword_model_id

    utils.download_models([bundled_openwakeword_model_id()])
    return "pobrany model wbudowany; „Hej AETHER” rozpoznaje tryb uśpienia albo własny plik hej_aether.onnx"


def setup_stt() -> str:
    files = WhisperModelFiles()
    if files.path() is None:
        files.download()
    return f"gotowy (faster-whisper {MODEL_NAME})"


def main() -> int:
    failed = 0
    for name, step in (("Model dłoni", setup_hand_model), ("Wake Word", setup_wake_word), ("STT", setup_stt)):
        try:
            print(f"{name}: {step()}")
        except Exception as exc:
            failed += 1
            print(f"{name}: BŁĄD — {type(exc).__name__}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
