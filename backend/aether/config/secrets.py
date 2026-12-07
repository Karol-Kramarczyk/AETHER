"""Secure local secret storage for optional API keys outside the repository and SQLite."""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

_SAFE_SECRET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_KEYRING_SERVICE_NAME = "AETHER-Local-Assistant"


def _probe_usable_keyring():
    """Return the optional `keyring` module only when a real OS credential backend is active."""
    try:
        import keyring  # type: ignore[import-not-found]
        from keyring.backends import fail  # type: ignore[import-not-found]

        backend = keyring.get_keyring()
        if isinstance(backend, fail.Keyring):
            return None
        # Reject null/plaintext dummy backends if present.
        backend_name = type(backend).__name__.lower()
        if "null" in backend_name or "fail" in backend_name:
            return None
        return keyring
    except Exception:
        return None


def _validate_secret_name(name: str) -> str:
    cleaned = name.strip().lower()
    if not _SAFE_SECRET_NAME_RE.match(cleaned):
        raise ValueError(f"Nieprawidłowa nazwa sekretu: {name!r}")
    return cleaned


class SecretStore:
    """Stores sensitive API keys in OS keyring (if available) or a 0o600 file under user app-data.

    Never writes secrets to SQLite, logs, or repository files.
    """

    def __init__(
        self,
        secrets_dir: Path,
        *,
        prefer_keyring: bool = True,
    ) -> None:
        self._secrets_dir = Path(secrets_dir)
        self._file_path = self._secrets_dir / "secrets.json"
        self._lock = threading.Lock()
        self._keyring = _probe_usable_keyring() if prefer_keyring else None

    @property
    def storage_backend(self) -> str:
        """Return a human-safe identifier of the active secret storage backend."""
        return "os_keyring" if self._keyring is not None else "local_secret_file"

    @property
    def secrets_file_path(self) -> Path:
        """Return the local secret file path (used when OS keyring is unavailable)."""
        return self._file_path

    def _read_file_map(self) -> dict[str, str]:
        if not self._file_path.is_file():
            return {}
        try:
            raw = self._file_path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(k): str(v) for k, v in parsed.items() if isinstance(v, str) and v}
        except (OSError, json.JSONDecodeError):
            return {}
        return {}

    def _write_file_map(self, data: dict[str, str]) -> None:
        self._secrets_dir.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                os.chmod(self._secrets_dir, 0o700)
            except OSError:
                pass

        if not data:
            try:
                if self._file_path.exists():
                    self._file_path.unlink()
            except OSError:
                pass
            return

        payload = json.dumps(data, ensure_ascii=False)
        tmp_path = self._secrets_dir / ".secrets.json.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        mode = 0o600
        fd = os.open(str(tmp_path), flags, mode)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

        if os.name != "nt":
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
        os.replace(tmp_path, self._file_path)
        if os.name != "nt":
            try:
                os.chmod(self._file_path, 0o600)
            except OSError:
                pass

    def get_secret(self, name: str) -> str | None:
        """Retrieve a stored secret value or None if absent."""
        key = _validate_secret_name(name)
        with self._lock:
            if self._keyring is not None:
                try:
                    value = self._keyring.get_password(_KEYRING_SERVICE_NAME, key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
                except Exception:
                    pass
            return self._read_file_map().get(key)

    def has_secret(self, name: str) -> bool:
        """Return True if a non-empty secret is configured for ``name``."""
        return bool(self.get_secret(name))

    def set_secret(self, name: str, value: str) -> None:
        """Persist a secret value safely outside SQLite and the repository."""
        key = _validate_secret_name(name)
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Wartość sekretu nie może być pusta.")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("Klucz API nie może zawierać spacji ani znaków nowej linii.")

        with self._lock:
            if self._keyring is not None:
                try:
                    self._keyring.set_password(_KEYRING_SERVICE_NAME, key, cleaned)
                    return
                except Exception:
                    # Fall back to local 0o600 file if OS keyring raises at runtime.
                    self._keyring = None
            data = self._read_file_map()
            data[key] = cleaned
            self._write_file_map(data)

    def delete_secret(self, name: str) -> bool:
        """Remove a secret from storage; returns True if a secret existed and was deleted."""
        key = _validate_secret_name(name)
        removed = False
        with self._lock:
            if self._keyring is not None:
                try:
                    existing = self._keyring.get_password(_KEYRING_SERVICE_NAME, key)
                    if existing is not None:
                        self._keyring.delete_password(_KEYRING_SERVICE_NAME, key)
                        removed = True
                except Exception:
                    pass
            data = self._read_file_map()
            if key in data:
                del data[key]
                self._write_file_map(data)
                removed = True
        return removed
