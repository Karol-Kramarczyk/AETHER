"""Safe package verifier, extractor, isolated python_deps installer, and uninstaller."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable

from pydantic import ValidationError

from aether.extensions.models import ExtensionManifest, is_safe_python_dep
from aether.plugins.runner import build_sanitized_plugin_env

MAX_UNPACKED_BYTES = 50 * 1024 * 1024  # 50 MiB hard cap
MAX_ARCHIVE_FILES = 500
PIP_INSTALL_TIMEOUT_SEC = 180.0

PipRunner = Callable[[list[str], Path], None]


class ExtensionInstallError(ValueError):
    """Raised when an extension package fails integrity, safety, or dependency installation checks."""


class ExtensionIntegrityError(ExtensionInstallError):
    """Raised when a package SHA-256 does not match the catalog digest."""


class ExtensionArchiveSecurityError(ExtensionInstallError):
    """Raised when an archive contains zip-slip paths, symlinks, or exceeds size limits."""


def compute_file_sha256(path: Path) -> str:
    """Compute lowercase SHA-256 hex digest of a file using streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_zip_member_path(name: str) -> PurePosixPath:
    """Reject zip-slip traversal, absolute paths, and Windows drive-letter paths."""
    normalized = name.replace("\\", "/")
    if not normalized or normalized.startswith("/") or normalized.startswith("\\"):
        raise ExtensionArchiveSecurityError(f"Archiwum zawiera ścieżkę bezwzględną: {name!r}")
    if len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha():
        raise ExtensionArchiveSecurityError(f"Archiwum zawiera ścieżkę z literą dysku: {name!r}")
    posix = PurePosixPath(normalized)
    if posix.is_absolute() or ".." in posix.parts:
        raise ExtensionArchiveSecurityError(f"Wykryto próbę ucieczki poza katalog (zip-slip): {name!r}")
    if any(part == "" for part in posix.parts):
        raise ExtensionArchiveSecurityError(f"Nieprawidłowa ścieżka w archiwum: {name!r}")
    return posix


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """Detect POSIX symlinks encoded in ZIP external attributes."""
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def validate_archive_safety(
    archive_path: Path,
    *,
    max_unpacked_bytes: int = MAX_UNPACKED_BYTES,
    max_files: int = MAX_ARCHIVE_FILES,
) -> list[zipfile.ZipInfo]:
    """Validate that a ZIP/.aext archive is free of zip-slip, symlinks, and zip-bombs."""
    if not archive_path.is_file():
        raise ExtensionInstallError("Nie znaleziono pliku paczki rozszerzenia.")
    try:
        zf = zipfile.ZipFile(archive_path, "r")
    except zipfile.BadZipFile as exc:
        raise ExtensionArchiveSecurityError("Plik paczki nie jest poprawnym archiwum ZIP/.aext.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise ExtensionArchiveSecurityError(
                f"Paczka zawiera zbyt wiele plików ({len(infos)} > limit {max_files})."
            )
        total_size = 0
        for info in infos:
            if _is_zip_symlink(info):
                raise ExtensionArchiveSecurityError(
                    f"Archiwum zawiera niedozwolone dowiązanie symboliczne (symlink): {info.filename!r}"
                )
            _validate_zip_member_path(info.filename)
            if info.file_size < 0:
                raise ExtensionArchiveSecurityError("Nieprawidłowy rozmiar pliku w archiwum.")
            total_size += info.file_size
            if total_size > max_unpacked_bytes:
                raise ExtensionArchiveSecurityError(
                    f"Rozmiar rozpakowanej paczki przekracza limit ({max_unpacked_bytes // (1024 * 1024)} MB)."
                )
        return infos


def default_pip_runner(deps: list[str], site_packages_dir: Path) -> None:
    """Install python_deps into an isolated site-packages folder (never into Core backend/.venv)."""
    site_packages_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-user",
        "--disable-pip-version-check",
        "--target",
        str(site_packages_dir),
        *deps,
    ]
    env = build_sanitized_plugin_env()
    # Keep PATH and SSL/proxy hints only if standard OS certs are needed; never pass AETHER tokens/keys.
    for safe_key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "SSL_CERT_FILE", "SSL_CERT_DIR"):
        if val := os.environ.get(safe_key):
            env[safe_key] = val
    try:
        completed = subprocess.run(
            cmd,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=PIP_INSTALL_TIMEOUT_SEC,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtensionInstallError(
            "Przekroczono limit czasu instalacji zależności Pythona. Sprawdź połączenie z internetem."
        ) from exc
    except OSError as exc:
        raise ExtensionInstallError(f"Nie udało się uruchomić instalatora pip: {exc}") from exc

    if completed.returncode != 0:
        err_tail = (completed.stderr or completed.stdout or "").strip().splitlines()
        summary = err_tail[-1] if err_tail else f"kod wyjścia {completed.returncode}"
        raise ExtensionInstallError(
            f"Instalacja izolowanych zależności Pythona nie powiodła się: {summary[:220]}"
        )


def install_isolated_python_deps(
    deps: list[str],
    site_packages_dir: Path,
    *,
    pip_runner: PipRunner | None = None,
) -> Path:
    """Validate PEP 508 specifiers and install them into an isolated directory."""
    cleaned: list[str] = []
    for raw in deps:
        spec = raw.strip()
        if not is_safe_python_dep(spec):
            raise ExtensionInstallError(f"Niedozwolona specyfikacja zależności Pythona: {raw!r}")
        cleaned.append(spec)
    runner = pip_runner or default_pip_runner
    runner(cleaned, site_packages_dir)
    return site_packages_dir


def safe_remove_dir(path: Path, allowed_root: Path) -> None:
    """Safely remove a directory only when strictly inside allowed_root."""
    root = allowed_root.resolve()
    target = path.resolve()
    if target == root or not target.is_relative_to(root):
        raise ExtensionInstallError("Próba usunięcia katalogu spoza dozwolonego obszaru rozszerzeń.")
    if target.exists():
        shutil.rmtree(target)


def extract_and_install_package(
    *,
    archive_path: Path,
    expected_sha256: str,
    expected_id: str,
    expected_version: str,
    extensions_root: Path,
    pip_runner: PipRunner | None = None,
    max_unpacked_bytes: int = MAX_UNPACKED_BYTES,
) -> tuple[ExtensionManifest, Path, Path | None]:
    """Verify SHA-256, unpack safely into staging, install isolated deps, and commit atomically.

    Returns ``(manifest, install_dir, venv_site_packages_dir_or_none)``.
    On any error, removes staging files without touching existing versions.
    """
    actual_sha256 = compute_file_sha256(archive_path)
    if actual_sha256.lower() != expected_sha256.lower():
        raise ExtensionIntegrityError(
            f"Niezgodna suma kontrolna SHA-256 paczki '{expected_id}' "
            f"(oczekiwano {expected_sha256[:12]}…, otrzymano {actual_sha256[:12]}…)."
        )

    infos = validate_archive_safety(archive_path, max_unpacked_bytes=max_unpacked_bytes)

    ext_parent = (extensions_root / expected_id).resolve()
    if not ext_parent.is_relative_to(extensions_root.resolve()):
        raise ExtensionArchiveSecurityError("Nieprawidłowy identyfikator rozszerzenia.")
    ext_parent.mkdir(parents=True, exist_ok=True)

    staging_dir = ext_parent / f".staging-{expected_version}-{uuid.uuid4().hex[:8]}"
    final_dir = ext_parent / expected_version
    backup_dir: Path | None = None

    try:
        staging_dir.mkdir(parents=True, exist_ok=False)
        staging_resolved = staging_dir.resolve()

        with zipfile.ZipFile(archive_path, "r") as zf:
            unpacked_so_far = 0
            for info in infos:
                rel = _validate_zip_member_path(info.filename)
                dest = (staging_resolved / Path(*rel.parts)).resolve()
                if not dest.is_relative_to(staging_resolved):
                    raise ExtensionArchiveSecurityError(f"Zip-slip wykryty podczas rozpakowania: {info.filename!r}")
                if info.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest.open("wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        unpacked_so_far += len(chunk)
                        if unpacked_so_far > max_unpacked_bytes:
                            raise ExtensionArchiveSecurityError("Przekroczono limit rozmiaru podczas rozpakowania.")
                        dst.write(chunk)

        manifest_path = staging_resolved / "manifest.json"
        if not manifest_path.is_file():
            raise ExtensionInstallError("Paczka rozszerzenia nie zawiera wymaganego pliku manifest.json.")
        try:
            raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest = ExtensionManifest.model_validate(raw_manifest)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise ExtensionInstallError(f"Nieprawidłowy manifest.json w paczce: {exc}") from exc

        if manifest.id != expected_id:
            raise ExtensionInstallError(
                f"Identyfikator w manifeście ({manifest.id!r}) nie zgadza się z katalogiem ({expected_id!r})."
            )
        if manifest.version != expected_version:
            raise ExtensionInstallError(
                f"Wersja w manifeście ({manifest.version!r}) nie zgadza się z katalogiem ({expected_version!r})."
            )
        if manifest.max_risk == "R4":
            raise ExtensionInstallError("Rozszerzenia o poziomie ryzyka R4 są bezwarunkowo blokowane.")

        if manifest.entry_backend:
            backend_entry = (staging_resolved / manifest.entry_backend).resolve()
            if not backend_entry.is_relative_to(staging_resolved) or not backend_entry.is_file():
                raise ExtensionInstallError("Plik entry_backend z manifestu nie istnieje w paczce.")

        if manifest.entry_ui:
            ui_entry = (staging_resolved / manifest.entry_ui).resolve()
            if not ui_entry.is_relative_to(staging_resolved) or not ui_entry.is_file():
                raise ExtensionInstallError("Plik entry_ui z manifestu nie istnieje w paczce.")

        venv_rel: Path | None = None
        if manifest.python_deps:
            site_packages_staging = staging_resolved / "site-packages"
            install_isolated_python_deps(manifest.python_deps, site_packages_staging, pip_runner=pip_runner)
            venv_rel = Path("site-packages")

        # Atomic swap into final_dir with rollback support if replacing same version.
        if final_dir.exists():
            backup_dir = ext_parent / f".backup-{expected_version}-{uuid.uuid4().hex[:8]}"
            final_dir.rename(backup_dir)

        staging_dir.rename(final_dir)

        if backup_dir is not None and backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)

        final_venv = (final_dir / venv_rel) if venv_rel is not None else None
        return manifest, final_dir, final_venv
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        if backup_dir is not None and backup_dir.exists() and not final_dir.exists():
            backup_dir.rename(final_dir)
        raise
