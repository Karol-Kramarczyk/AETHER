"""Supertonic 3: the free default voice. It runs on the CPU, offline, once the user has downloaded the model."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from aether.voice.cloud_tts import change_tempo
from aether.voice.models import VoiceProfile
from aether.voice.neural_tts import NEURAL_SAMPLE_RATE, trim_silence
from aether.voice.tts import SPEECH_CANCEL, SpeechCancelled, level_speech

MODEL_SAMPLE_RATE = 44100
# In the order shown in Settings: the default voice, the second favourite, then the rest.
SUPERTONIC_VOICES: dict[str, str] = {
    "M1": "M1 — męski, energiczny (domyślny)",
    "M5": "M5 — męski, ciepły i niski",
    "M2": "M2 — męski, głęboki i poważny",
    "M3": "M3 — męski, zdecydowany",
    "M4": "M4 — męski, łagodny",
    "F1": "F1 — kobiecy, spokojny",
    "F2": "F2 — kobiecy, pogodny",
    "F3": "F3 — kobiecy, lektorski",
    "F4": "F4 — kobiecy, wyrazisty",
    "F5": "F5 — kobiecy, delikatny",
}
_REVISION = "724fb5abbf5502583fb520898d45929e62f02c0b"
_BASE_URL = f"https://huggingface.co/Supertone/supertonic-3/resolve/{_REVISION}"
# Pinned size and SHA-256 of every file of the model.
MODEL_FILES: dict[str, tuple[int, str]] = {
    "onnx/duration_predictor.onnx": (3_700_147, "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db"),
    "onnx/text_encoder.onnx": (36_416_150, "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff"),
    "onnx/vector_estimator.onnx": (256_534_781, "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c"),
    "onnx/vocoder.onnx": (101_424_195, "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba"),
    "onnx/tts.json": (8_253, "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09"),
    "onnx/unicode_indexer.json": (277_676, "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f"),
    "voice_styles/F1.json": (292_046, "bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2"),
    "voice_styles/F2.json": (292_423, "7c722c6a72707b1a77f035d67f0d1351ba187738e06f7683e8c72b1df3477fc6"),
    "voice_styles/F3.json": (290_794, "12f6ef2573baa2defa1128069cb59f203e3ab67c92af77b42df8a0e3a2f7c6ab"),
    "voice_styles/F4.json": (291_808, "c2fa764c1225a76dfc3e2c73e8aa4f70d9ee48793860eb34c295fff01c2e032b"),
    "voice_styles/F5.json": (291_479, "45966e73316415626cf41a7d1c6f3b4c70dbc1ba2bee5c1978ef0ce33244fc8d"),
    "voice_styles/M1.json": (291_748, "e35604687f5d23694b8e91593a93eec0e4eca6c0b02bb8ed69139ab2ea6b0a5b"),
    "voice_styles/M2.json": (292_055, "b76cbf62bac707c710cf0ae5aba5e31eea1a6339a9734bfae33ab98499534a50"),
    "voice_styles/M3.json": (290_198, "ea1ac35ccb91b0d7ecad533a2fbd0eec10c91513d8951e3b25fbba99954e159b"),
    "voice_styles/M4.json": (291_522, "ca8eefad4fcd989c9379032ff3e50738adc547eeb5e221b82593a6d7b3bac303"),
    "voice_styles/M5.json": (291_469, "dd22b92740314321f8ae11c5e87f8dd60d060f15dd3a632b5adf77f471f77af2"),
    "LICENSE": (15_007, "0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f"),
}
MODEL_BYTES = sum(size for size, _ in MODEL_FILES.values())
MODEL_MB = 400
# Where the supertonic package itself keeps the model; a complete copy is used instead of downloading it again.
PACKAGE_CACHE_DIRS: tuple[Path, ...] = (Path.home() / ".cache" / "supertonic3",)
_FREE_SPACE_MARGIN = 200 * 1024 * 1024
_CHUNK = 1024 * 256
_STEPS = 5
_THREADS = 3  # leaves one core of a four-core processor to the interface and the speaker
_MIN_SPEED, _MAX_SPEED = 0.7, 2.0
_QUOTES = str.maketrans({"„": '"', "”": '"', "“": '"', "«": '"', "»": '"', "’": "'", "‘": "'", "…": "...", "\u00a0": " "})


class SupertonicError(RuntimeError):
    """A user-facing reason why Supertonic cannot speak."""


@functools.lru_cache(maxsize=1)
def _package_found() -> bool:
    return importlib.util.find_spec("supertonic") is not None


def to_pcm16(wave: Any) -> bytes:
    """float32 at 44.1 kHz -> PCM16 mono at ``NEURAL_SAMPLE_RATE``, in memory."""
    import numpy as np

    samples = np.nan_to_num(np.asarray(wave, dtype=np.float64).reshape(-1), posinf=0.0, neginf=0.0)
    if not samples.size:
        return b""
    # 44100 : 24000 = 147 : 80. The silent padding keeps the ends from wrapping into each other.
    length = -(-(samples.size + 2048) // 147) * 147
    spectrum = np.fft.rfft(samples, length)
    out_length = length // 147 * 80
    kept = spectrum[: out_length // 2 + 1].copy()
    edge = kept.size // 50
    kept[-edge:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, edge))
    out = np.fft.irfft(kept, out_length) * (out_length / length)
    out = out[: round(samples.size * NEURAL_SAMPLE_RATE / MODEL_SAMPLE_RATE)]
    return np.clip(np.rint(out * 32767), -32768, 32767).astype("<i2").tobytes()


class SupertonicTTS:
    id = "supertonic"
    label = "Supertonic 3"

    def __init__(
        self,
        model_dir: Path,
        *,
        transport: httpx.BaseTransport | None = None,
        factory: Callable[[Path], Any] | None = None,
    ) -> None:
        self._dir = model_dir
        self._transport = transport
        self._factory = factory
        self._lock = threading.Lock()
        self._model_lock = threading.Lock()
        self._model: Any = None
        self._styles: dict[str, Any] = {}
        self._found: Path | None = None
        self._download: dict[str, Any] | None = None

    def package_installed(self) -> bool:
        return self._factory is not None or _package_found()

    def _complete(self, folder: Path) -> bool:
        try:
            return all((folder / name).stat().st_size == size for name, (size, _) in MODEL_FILES.items())
        except OSError:
            return False

    def model_dir(self) -> Path | None:
        """The folder with a complete model, if there is one."""
        if self._found is None:
            self._found = next((path for path in (self._dir, *PACKAGE_CACHE_DIRS) if self._complete(path)), None)
        return self._found

    def ready(self) -> bool:
        return self.package_installed() and (self._factory is not None or self.model_dir() is not None)

    def voices(self) -> list[VoiceProfile]:
        """Selectable before the download too: until then a Windows voice reads and the choice stays saved."""
        if not self.package_installed():
            return []
        return [
            VoiceProfile(id=f"supertonic:{voice}", name=f"{label} · Supertonic 3", language="pl-PL", engine=self.id)
            for voice, label in SUPERTONIC_VOICES.items()
        ]

    def status(self) -> dict[str, Any]:
        with self._lock:
            download = dict(self._download) if self._download else None
        return {
            "installed": self.package_installed(),
            "ready": self.ready(),
            "size_mb": MODEL_MB,
            "downloading": download is not None and download["error"] is None,
            "percent": download["percent"] if download else None,
            "error": download["error"] if download else None,
        }

    # -- download ----------------------------------------------------------------------------

    def start_download(self) -> None:
        """Download the model from Hugging Face in the background (an explicit click only)."""
        if not self.package_installed():
            raise ValueError("Pakiet supertonic nie jest zainstalowany w backend\\.venv.")
        with self._lock:
            if self.ready() or (self._download and self._download["error"] is None):
                return
            self._download = {"percent": 0, "error": None}
        threading.Thread(target=self._download_quietly, name="aether-supertonic", daemon=True).start()

    def _download_quietly(self) -> None:
        try:
            self.download()
            with self._lock:
                self._download = None
        except Exception as exc:
            reason = str(exc) if isinstance(exc, SupertonicError) else "Pobieranie nie powiodło się. Sprawdź internet."
            with self._lock:
                self._download = {"percent": None, "error": reason}

    def download(self) -> None:
        """Files that are already complete are kept, so a broken download continues where it stopped."""
        self._dir.mkdir(parents=True, exist_ok=True)
        missing = {name: spec for name, spec in MODEL_FILES.items() if not self._intact(name)}
        needed = sum(size for size, _ in missing.values())
        if shutil.disk_usage(self._dir).free < needed + _FREE_SPACE_MARGIN:
            raise SupertonicError(f"Za mało miejsca na dysku. Głos zajmuje około {MODEL_MB} MB.")
        total = MODEL_BYTES
        done = total - needed
        with httpx.Client(transport=self._transport, timeout=30.0, follow_redirects=True) as client:
            for name, (size, expected) in missing.items():
                target = self._dir / name
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_name(target.name + ".part")
                digest, received = hashlib.sha256(), 0
                try:
                    with client.stream("GET", f"{_BASE_URL}/{name}") as response, part.open("wb") as out:
                        response.raise_for_status()
                        for chunk in response.iter_bytes(_CHUNK):
                            received += len(chunk)
                            if received > size:
                                break
                            out.write(chunk)
                            digest.update(chunk)
                            with self._lock:
                                if self._download:
                                    self._download["percent"] = min(99, (done + received) * 100 // total)
                    if received != size or digest.hexdigest() != expected:
                        raise SupertonicError("Pobrany plik głosu jest uszkodzony. Spróbuj ponownie.")
                    os.replace(part, target)
                    done += size
                finally:
                    part.unlink(missing_ok=True)

    def _intact(self, name: str) -> bool:
        size, expected = MODEL_FILES[name]
        path = self._dir / name
        if not path.is_file() or path.stat().st_size != size:
            return False
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == expected

    # -- speech ------------------------------------------------------------------------------

    def _load(self) -> Any:
        """Call with the model lock held. The model stays in memory after the first sentence."""
        if self._model is None:
            folder = self.model_dir()
            if self._factory is not None:
                self._model = self._factory(folder or self._dir)
            elif folder is None:
                raise SupertonicError("Głos Supertonic 3 nie jest jeszcze pobrany.")
            else:
                from supertonic import TTS  # type: ignore[import-not-found]

                self._model = TTS(
                    model="supertonic-3", model_dir=str(folder), auto_download=False, intra_op_num_threads=_THREADS
                )
        return self._model

    def warm_up(self) -> None:
        """Load the model in the background so that the next sentence starts at once."""

        def load() -> None:
            try:
                with self._model_lock:
                    self._load()
            except Exception:
                pass  # the same problem is reported by the first sentence

        if self.ready() and self._model is None:
            threading.Thread(target=load, name="aether-supertonic-load", daemon=True).start()

    def synthesize(self, text: str, voice: str, speech_rate: float, language: str) -> bytes:
        """PCM16 mono at ``NEURAL_SAMPLE_RATE``. Nothing is written to disk or sent anywhere."""
        if voice not in SUPERTONIC_VOICES:
            raise SupertonicError("Nieznany głos Supertonic.")
        if not self.ready():
            raise SupertonicError("Głos Supertonic 3 nie jest jeszcze pobrany.")
        cancel = SPEECH_CANCEL.get()
        speed = min(_MAX_SPEED, max(_MIN_SPEED, speech_rate))
        # Sentences are prepared in parallel, but the processor is faster with one at a time.
        with self._model_lock:
            if cancel is not None and cancel.is_set():
                raise SpeechCancelled
            model = self._load()
            if voice not in self._styles:
                self._styles[voice] = model.get_voice_style(voice)
            wave, _duration = model.synthesize(
                _speakable(model, text),
                voice_style=self._styles[voice],
                total_steps=_STEPS,
                speed=speed,
                lang="en" if language == "en" else "pl",
            )
        pcm = level_speech(trim_silence(to_pcm16(wave)))
        if not pcm:
            raise SupertonicError("Supertonic nie zwrócił dźwięku.")
        return change_tempo(pcm, speech_rate / speed)


def _speakable(model: Any, text: str) -> str:
    """The model refuses a sentence with a character it does not know, so such characters are left out."""
    cleaned = text.translate(_QUOTES)
    processor = getattr(getattr(model, "model", None), "text_processor", None)
    if processor is not None:
        valid, unknown = processor.validate_text(cleaned)
        if not valid:
            cleaned = "".join(" " if char in set(unknown) else char for char in cleaned)
    if not any(char.isalnum() for char in cleaned):
        raise SupertonicError("W tym zdaniu nie ma nic do przeczytania.")
    return cleaned
