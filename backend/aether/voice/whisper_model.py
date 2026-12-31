"""The Whisper model on disk: where it is and how it is downloaded. It never lies inside the repository."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

MODEL_NAME = "small"
WAKE_MODEL_NAME = "tiny"
_REPOSITORY = "Systran/faster-whisper-small"
_WAKE_REPOSITORY = "Systran/faster-whisper-tiny"
_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
_BASE_URL = f"https://huggingface.co/{_REPOSITORY}/resolve/{_REVISION}"
# Pinned size and SHA-256 of every file of the multilingual model.
MODEL_FILES: dict[str, tuple[int, str]] = {
    "config.json": (2_370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    "tokenizer.json": (2_203_239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    "vocabulary.txt": (459_861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    "model.bin": (483_546_902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
}
_REQUIRED_MODEL_FILENAMES: tuple[str, ...] = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
MODEL_BYTES = sum(size for size, _ in MODEL_FILES.values())
MODEL_MB = round(MODEL_BYTES / 1_000_000)
_FREE_SPACE_MARGIN = 200 * 1024 * 1024
_CHUNK = 1024 * 256


def default_model_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "AETHER" / "models" / "whisper" / MODEL_NAME


def default_wake_model_dir() -> Path:
    override = (os.environ.get("AETHER_WAKE_WHISPER_DIR") or "").strip()
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "AETHER" / "models" / "whisper" / WAKE_MODEL_NAME


def hugging_face_copies() -> tuple[Path, ...]:
    """A complete copy that another program already downloaded is used instead of a second one."""
    hub = os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub"
    return (Path(hub) / f"models--{_REPOSITORY.replace('/', '--')}" / "snapshots" / _REVISION,)


def hugging_face_wake_copies() -> tuple[Path, ...]:
    """Existing local snapshots of faster-whisper-tiny in the Hugging Face cache, if any."""
    hub = os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub"
    snapshots = Path(hub) / f"models--{_WAKE_REPOSITORY.replace('/', '--')}" / "snapshots"
    if not snapshots.is_dir():
        return ()
    return tuple(sorted((p for p in snapshots.iterdir() if p.is_dir()), reverse=True))


class WakeWhisperModelFiles:
    """Locates an optional lightweight local faster-whisper-tiny model for two-stage wake detection."""

    def __init__(self, folder: Path | None = None, *, copies: tuple[Path, ...] | None = None) -> None:
        self._folder = folder or default_wake_model_dir()
        self._copies = hugging_face_wake_copies() if copies is None else copies
        self._found: Path | None = None

    @staticmethod
    def _complete(folder: Path) -> bool:
        try:
            return all((folder / name).is_file() and (folder / name).stat().st_size > 0 for name in _REQUIRED_MODEL_FILENAMES)
        except OSError:
            return False

    def path(self) -> Path | None:
        if self._found is None or not self._complete(self._found):
            self._found = next((folder for folder in (self._folder, *self._copies) if self._complete(folder)), None)
        return self._found


class WhisperModelError(RuntimeError):
    """A user-facing reason why the model could not be downloaded."""


class WhisperModelFiles:
    def __init__(
        self,
        folder: Path | None = None,
        *,
        copies: tuple[Path, ...] | None = None,
        transport: httpx.BaseTransport | None = None,
        files: dict[str, tuple[int, str]] | None = None,
    ) -> None:
        self._folder = folder or default_model_dir()
        self._copies = hugging_face_copies() if copies is None else copies
        self._transport = transport
        self._files = MODEL_FILES if files is None else files
        self._total = sum(size for size, _ in self._files.values())
        self._lock = threading.Lock()
        self._download: dict[str, Any] | None = None
        self._found: Path | None = None
        self.on_ready: Callable[[], object] = lambda: None

    def _complete(self, folder: Path) -> bool:
        try:
            return all((folder / name).stat().st_size == size for name, (size, _) in self._files.items())
        except OSError:
            return False

    def path(self) -> Path | None:
        """The folder with a complete model, or None."""
        if self._found is None or not self._complete(self._found):
            self._found = next((folder for folder in (self._folder, *self._copies) if self._complete(folder)), None)
        return self._found

    def status(self) -> dict[str, Any]:
        with self._lock:
            download = dict(self._download) if self._download else None
        return {
            "ready": self.path() is not None,
            "size_mb": MODEL_MB,
            "downloading": download is not None and download["error"] is None,
            "percent": download["percent"] if download else None,
            "error": download["error"] if download else None,
        }

    def start_download(self) -> None:
        """Download from Hugging Face in the background (an explicit click only)."""
        with self._lock:
            if self.path() is not None or (self._download and self._download["error"] is None):
                return
            self._download = {"percent": 0, "error": None}
        threading.Thread(target=self._download_quietly, name="aether-whisper-download", daemon=True).start()

    def _download_quietly(self) -> None:
        try:
            self.download()
            with self._lock:
                self._download = None
            self.on_ready()
        except Exception as exc:
            reason = str(exc) if isinstance(exc, WhisperModelError) else "Pobieranie nie powiodło się. Sprawdź internet."
            with self._lock:
                self._download = {"percent": None, "error": reason}

    def _intact(self, name: str) -> bool:
        size, expected = self._files[name]
        path = self._folder / name
        if not path.is_file() or path.stat().st_size != size:
            return False
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == expected

    def download(self) -> None:
        """Complete files are kept, so a broken download continues with the next one."""
        self._folder.mkdir(parents=True, exist_ok=True)
        missing = {name: spec for name, spec in self._files.items() if not self._intact(name)}
        needed = sum(size for size, _ in missing.values())
        if shutil.disk_usage(self._folder).free < needed + _FREE_SPACE_MARGIN:
            raise WhisperModelError(f"Za mało miejsca na dysku. Model mowy zajmuje około {MODEL_MB} MB.")
        done = self._total - needed
        with httpx.Client(transport=self._transport, timeout=30.0, follow_redirects=True) as client:
            for name, (size, expected) in missing.items():
                target = self._folder / name
                part = target.with_name(f"{name}.part")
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
                                    self._download["percent"] = min(99, (done + received) * 100 // max(1, self._total))
                    if received != size or digest.hexdigest() != expected:
                        raise WhisperModelError("Pobrany plik modelu mowy jest uszkodzony. Spróbuj ponownie.")
                    os.replace(part, target)
                    done += size
                finally:
                    part.unlink(missing_ok=True)
