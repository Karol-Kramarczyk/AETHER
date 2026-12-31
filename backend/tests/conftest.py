"""Shared fixtures: tests must never play sound, open the microphone/camera, need Windows voices, or use the network."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _headless_media(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_network(*_args: object) -> bytes:
        raise ConnectionError("Edge TTS jest wyłączone w testach.")

    def no_input() -> None:
        raise AssertionError("Testy nie mogą sterować prawdziwą myszą.")

    def no_device(_direction: str) -> tuple[None, None, str]:
        return None, None, "Brak urządzenia audio (testy)."

    monkeypatch.setattr("aether.voice.audio_input.find_default_device", no_device)
    monkeypatch.setattr("aether.voice.audio_output.find_default_device", no_device)
    monkeypatch.setattr("aether.core.language.installer_language", lambda: None)
    monkeypatch.setattr("aether.core.language.system_language", lambda: "pl")
    monkeypatch.setattr("aether.core.language.polish_computer", lambda: False)
    monkeypatch.setattr("aether.voice.whisper_model.hugging_face_copies", lambda: ())
    monkeypatch.setattr("aether.voice.tts.LocalTTSEngine._installed_voices", lambda self: [])
    monkeypatch.setattr("aether.voice.supertonic_tts.PACKAGE_CACHE_DIRS", ())
    monkeypatch.setattr("aether.voice.neural_tts.NeuralTTSEngine._fetch_mp3", no_network)
    monkeypatch.setattr("aether.camera.adapter.OpenCVCameraAdapter.open", lambda self, config: False)
    monkeypatch.setattr("aether.computer.backend.Win32Backend._user32", staticmethod(no_input))
    monkeypatch.setattr("aether.hand_steering.pointer.WindowsPointer._user32", staticmethod(no_input))
    # Windows tools: no program is started, nothing in the registry, sound or settings changes, no real folders are read.
    def no_windows(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Testy nie mogą zmieniać prawdziwego Windows.")

    system = "aether.tools.pc.system.PcSystem"
    for name in ("_run", "_spawn", "_open", "_library", "_registry_write", "_audio", "user_folders", "recycle_bin"):
        monkeypatch.setattr(f"{system}.{name}", no_windows)
    monkeypatch.setattr(f"{system}.start_menu", lambda self: [])
    monkeypatch.setattr(f"{system}.app_paths", lambda self: [])
    monkeypatch.setattr(f"{system}.store_apps", lambda self: [])
