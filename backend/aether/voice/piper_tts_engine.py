"""Piper: natural offline Polish voices. A voice is downloaded only when the user asks for it."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import threading
from pathlib import Path
from typing import Any

import httpx

from aether.voice.models import VoiceProfile

_BASE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pl/pl_PL"
PIPER_VOICES: dict[str, str] = {
    "pl_PL-darkman-medium": "Darkman — męski",
    "pl_PL-gosia-medium": "Gosia — kobiecy",
    "pl_PL-mc_speech-medium": "MC Speech — męski",
}
DOWNLOAD_MB = 60
_CHUNK = 1024 * 256
_MIN_MODEL_BYTES = 1024 * 1024


class PiperError(RuntimeError):
    """A user-facing reason why a Piper voice cannot be used."""


class PiperTTS:
    id = "piper"
    label = "Piper"

    def __init__(self, voices_dir: Path, *, transport: httpx.BaseTransport | None = None) -> None:
        self._dir = voices_dir
        self._transport = transport
        self._lock = threading.Lock()
        self._loaded: tuple[str, Any] | None = None
        self._downloads: dict[str, dict[str, Any]] = {}

    @staticmethod
    def package_installed() -> bool:
        return importlib.util.find_spec("piper_tts") is not None

    def _files(self, voice: str) -> tuple[Path, Path]:
        return self._dir / f"{voice}.onnx", self._dir / f"{voice}.onnx.json"

    def installed(self, voice: str) -> bool:
        return voice in PIPER_VOICES and all(path.is_file() for path in self._files(voice))

    def first_installed(self) -> str | None:
        if not self.package_installed():
            return None
        return next((voice for voice in PIPER_VOICES if self.installed(voice)), None)

    def voices(self) -> list[VoiceProfile]:
        """Only downloaded voices can be selected."""
        if not self.package_installed():
            return []
        return [
            VoiceProfile(id=f"piper:{voice}", name=f"{label} (Offline — Piper)", language="pl-PL", engine=self.id)
            for voice, label in PIPER_VOICES.items()
            if self.installed(voice)
        ]

    def catalog(self) -> list[dict[str, Any]]:
        with self._lock:
            downloads = {voice: dict(state) for voice, state in self._downloads.items()}
        return [
            {
                "id": voice,
                "name": label,
                "installed": self.installed(voice),
                "size_mb": DOWNLOAD_MB,
                "downloading": voice in downloads and downloads[voice]["error"] is None,
                "percent": downloads.get(voice, {}).get("percent"),
                "error": downloads.get(voice, {}).get("error"),
            }
            for voice, label in PIPER_VOICES.items()
        ]

    def start_download(self, voice: str) -> None:
        """Download a voice from Hugging Face in the background (an explicit click only)."""
        if voice not in PIPER_VOICES:
            raise ValueError("Nieznany głos Piper.")
        if not self.package_installed():
            raise ValueError("Pakiet piper-tts nie jest zainstalowany w backend\\.venv.")
        with self._lock:
            active = self._downloads.get(voice)
            if self.installed(voice) or (active and active["error"] is None):
                return
            self._downloads[voice] = {"percent": 0, "error": None}
        threading.Thread(target=self._download_quietly, args=(voice,), name="aether-piper", daemon=True).start()

    def _download_quietly(self, voice: str) -> None:
        try:
            self.download(voice)
            with self._lock:
                self._downloads.pop(voice, None)
        except Exception as exc:
            reason = str(exc) if isinstance(exc, PiperError) else "Pobieranie nie powiodło się. Sprawdź internet."
            with self._lock:
                self._downloads[voice] = {"percent": None, "error": reason}

    def download(self, voice: str) -> None:
        speaker, quality = voice.split("-")[1:]
        base = f"{_BASE_URL}/{speaker}/{quality}/{voice}.onnx"
        model, config = self._files(voice)
        self._dir.mkdir(parents=True, exist_ok=True)
        part = model.with_suffix(".onnx.part")
        with httpx.Client(transport=self._transport, timeout=30.0) as client:
            settings = client.get(f"{base}.json", follow_redirects=True)
            settings.raise_for_status()
            json.loads(settings.content)
            # The hub announces the SHA-256 of large files before redirecting to the storage.
            expected = client.head(base).headers.get("x-linked-etag", "").strip('"')
            digest = hashlib.sha256()
            try:
                with client.stream("GET", base, follow_redirects=True) as response, part.open("wb") as out:
                    response.raise_for_status()
                    total = int(response.headers.get("content-length") or 0)
                    done = 0
                    for chunk in response.iter_bytes(_CHUNK):
                        out.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        with self._lock:
                            if voice in self._downloads and total:
                                self._downloads[voice]["percent"] = min(99, done * 100 // total)
                if (total and done != total) or done < _MIN_MODEL_BYTES or (expected and digest.hexdigest() != expected):
                    raise PiperError("Pobrany plik głosu jest uszkodzony. Spróbuj ponownie.")
                config.write_bytes(settings.content)
                os.replace(part, model)
            finally:
                part.unlink(missing_ok=True)

    def synthesize(self, text: str, voice: str, speech_rate: float) -> tuple[bytes, int]:
        """Return PCM16 mono and its sample rate. Everything happens on this computer."""
        if not self.package_installed() or not self.installed(voice):
            raise PiperError("Ten głos Piper nie jest pobrany.")
        from piper_tts import PiperVoice, SynthesisConfig  # type: ignore[import-not-found]

        # The phonemizer is not thread-safe, and sentences are prepared in parallel.
        with self._lock:
            if self._loaded is None or self._loaded[0] != voice:
                self._loaded = (voice, PiperVoice.load(str(self._files(voice)[0])))
            speaker = self._loaded[1]
            pace = float(getattr(speaker.config, "length_scale", None) or 1.0) / speech_rate
            chunks = list(speaker.synthesize(text, SynthesisConfig(length_scale=pace)))
        if not chunks:
            raise PiperError("Piper nie zwrócił dźwięku.")
        return b"".join(chunk.audio_int16_bytes for chunk in chunks), int(chunks[0].sample_rate)
