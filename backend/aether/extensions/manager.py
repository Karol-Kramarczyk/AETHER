"""ExtensionManager: offline-first catalog, R0-R4 install/update/uninstall lifecycle, and isolated runner."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Literal
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from aether.config.secret_scan import looks_like_secret
from aether.core.xp_stats import ULTRA_PRICES, XPService
from aether.database.sqlite_store import SQLiteStore
from aether.extensions.cfop_trainer import EXTENSION_ID as CFOP_TRAINER_ID, delete_trainer_data
from aether.extensions.installer import (
    MAX_UNPACKED_BYTES,
    ExtensionArchiveSecurityError,
    ExtensionInstallError,
    ExtensionIntegrityError,
    PipRunner,
    extract_and_install_package,
    safe_remove_dir,
)
from aether.extensions.models import (
    CatalogEntry,
    CatalogIndex,
    ExtensionManifest,
    ExtensionSourceRecord,
    InstalledExtensionRecord,
    InstallPreview,
    compare_versions,
    required_install_risk,
)
from aether.plugins.runner import DEFAULT_PLUGIN_TIMEOUT_SEC, execute_plugin_tool
from aether.tools.deep_windows import is_critical_pid, is_critical_process_name, normalize_process_name

_BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})
_LOCAL_SOURCE_ID = "local-repo"
_STORE_CACHE_SOURCE_ID = "local-cache"
CAMERA_CONSENT_PREFIX = "extensions.camera_consent."


def running_process_name(pid: int) -> str | None:
    """Name of a running process, or None when it is gone or Windows refuses to tell."""
    try:
        import psutil

        return str(psutil.Process(pid).name())
    except Exception:
        return None


class ExtensionNotFoundError(LookupError):
    """Raised when an extension or source does not exist."""


class ExtensionPolicyError(ValueError):
    """Raised when an operation violates R0-R4 consent rules or source URL policy."""


def default_extensions_root(data_dir: Path) -> Path:
    """Return %LOCALAPPDATA%\\AETHER\\extensions on Windows or sibling extensions/ next to data_dir."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data and data_dir.resolve() == (Path(local_app_data) / "AETHER" / "data").resolve():
        return Path(local_app_data) / "AETHER" / "extensions"
    return data_dir.parent / "extensions"


def default_store_cache_dir(data_dir: Path) -> Path:
    """Return %LOCALAPPDATA%\\AETHER\\store_cache on Windows or sibling store_cache/ next to data_dir."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data and data_dir.resolve() == (Path(local_app_data) / "AETHER" / "data").resolve():
        return Path(local_app_data) / "AETHER" / "store_cache"
    return data_dir.parent / "store_cache"


def validate_remote_source_url(url: str) -> str:
    """Allow strictly HTTPS public URLs for remote extension catalogs (block http://, file://, SSRF)."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ExtensionPolicyError(
            "Zdalne źródła katalogu muszą używać wyłącznie protokołu HTTPS (brak http:// ani file://)."
        )
    host = (parsed.hostname or "").strip().lower()
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith(".local"):
        raise ExtensionPolicyError("Niedozwolony host zdalnego źródła katalogu.")
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    ):
        raise ExtensionPolicyError("Adresy prywatne i lokalne są zablokowane dla zdalnych źródeł katalogu.")
    if not parsed.path or parsed.path == "/":
        raise ExtensionPolicyError("Podaj pełny adres HTTPS pliku catalog.json.")
    return cleaned


class ExtensionManager:
    """Manages Extension Store catalog, safe package installation, updates, rollback, and isolated execution."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        catalog_dir: Path,
        extensions_root: Path,
        store_cache_dir: Path,
        session_id_provider: Callable[[], str] | None = None,
        pip_runner: PipRunner | None = None,
        http_transport: httpx.BaseTransport | None = None,
        max_unpacked_bytes: int = MAX_UNPACKED_BYTES,
        xp: XPService | None = None,
        language: Callable[[], str] = lambda: "pl",
    ) -> None:
        self._store = store
        self._xp = xp or XPService(store)
        self._language = language
        self._catalog_dir = Path(catalog_dir)
        self._extensions_root = Path(extensions_root)
        self._extensions_data_root = self._extensions_root / "_data"
        self._store_cache_dir = Path(store_cache_dir)
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._pip_runner = pip_runner
        self._http_transport = http_transport
        self._max_unpacked_bytes = max_unpacked_bytes
        self._lock = threading.RLock()
        self._remote_cache: dict[str, list[tuple[CatalogEntry, str, Path | None]]] = {}
        # Called with (id, delete its data) when an extension is switched off, updated or removed.
        self.on_stopped: Callable[[str, bool], None] = lambda extension_id, delete_data: None

    @property
    def extensions_root(self) -> Path:
        return self._extensions_root

    @property
    def extensions_data_root(self) -> Path:
        return self._extensions_data_root

    def _audit(self, *, extension_id: str, risk_level: str, decision: str, reason: str) -> None:
        try:
            sid = self._session_id_provider()
            self._store.record_security_event(
                session_id=sid if sid != "uninitialized" else None,
                task_id=None,
                step_id=None,
                tool_name=f"extension:{extension_id}",
                risk_level=risk_level,
                decision=decision,
                reason=reason,
            )
        except Exception:
            pass

    def _text(self, item: CatalogEntry | ExtensionManifest, field: str) -> Any:
        """A text of the extension in the language of the interface; Polish is the original."""
        translated = getattr(item, f"{field}_en") if self._language() == "en" else None
        return translated or getattr(item, field)

    # -- XP ----------------------------------------------------------------------------------

    @staticmethod
    def _price(entry: CatalogEntry) -> int:
        return ULTRA_PRICES.get(entry.id, entry.xp_cost)

    def _assert_unlocked(self, entry: CatalogEntry) -> None:
        """Checked here and not in the interface, so no other way of installing gets around it."""
        price = self._price(entry)
        if price and not self._xp.is_unlocked(entry.id):
            self._audit(
                extension_id=entry.id,
                risk_level="R2",
                decision="denied",
                reason="Rozszerzenie Ultra nie zostało odblokowane za XP.",
            )
            raise ExtensionPolicyError(f"To rozszerzenie Ultra trzeba najpierw odblokować za {price} XP.")

    def unlock_extension(self, extension_id: str) -> dict[str, Any]:
        with self._lock:
            entry, _src_id, _base_dir = self._resolve_catalog_entry(extension_id)
            price = self._price(entry)
            if not price:
                raise ExtensionPolicyError("To rozszerzenie nie wymaga XP.")
            return self._xp.unlock(entry.id, price)

    # -- Host services -----------------------------------------------------------------------

    def require_host_service(self, extension_id: str, action: str) -> None:
        """The extension must be installed, switched on, and must have declared the action before it was installed."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            if existing["status"] != "enabled":
                raise ExtensionPolicyError("Najpierw włącz to rozszerzenie.")
            manifest = self._read_installed_manifest(str(existing["install_path"]))
        if manifest is None or action not in manifest.host_services:
            raise ExtensionPolicyError("To rozszerzenie nie ma dostępu do tej akcji.")

    def audit_host_action(self, extension_id: str, risk_level: str, reason: str, *, decision: str = "approved") -> None:
        self._audit(extension_id=extension_id, risk_level=risk_level, decision=decision, reason=reason)

    # -- Sources -----------------------------------------------------------------------------

    def list_sources(self) -> list[ExtensionSourceRecord]:
        """Return built-in local sources plus any user-added remote HTTPS catalog URLs."""
        sources: list[ExtensionSourceRecord] = [
            ExtensionSourceRecord(
                id=_LOCAL_SOURCE_ID,
                name="Katalog lokalny AETHER (offline)",
                kind="local",
                url=str(self._catalog_dir / "catalog.json"),
                enabled=True,
                builtin=True,
            ),
            ExtensionSourceRecord(
                id=_STORE_CACHE_SOURCE_ID,
                name="Lokalna pamięć podręczna Sklepu",
                kind="local",
                url=str(self._store_cache_dir / "catalog.json"),
                enabled=True,
                builtin=True,
            ),
        ]
        for row in self._store.list_extension_sources():
            sources.append(
                ExtensionSourceRecord(
                    id=row["id"],
                    name=row["name"],
                    kind=row["kind"],
                    url=row["url"],
                    enabled=bool(row["enabled"]),
                    builtin=False,
                    created_at=row.get("created_at") or "",
                )
            )
        return sources

    def add_source(self, *, name: str, url: str) -> ExtensionSourceRecord:
        """Add an optional remote HTTPS catalog URL (never polled automatically in background)."""
        clean_name = name.strip()
        if len(clean_name) < 2 or len(clean_name) > 80:
            raise ExtensionPolicyError("Nazwa źródła musi mieć od 2 do 80 znaków.")
        clean_url = validate_remote_source_url(url)
        source_id = f"https-{uuid.uuid4().hex[:10]}"
        row = self._store.upsert_extension_source(
            source_id=source_id,
            name=clean_name,
            kind="https",
            url=clean_url,
            enabled=True,
        )
        self._audit(
            extension_id="store-sources",
            risk_level="R1",
            decision="allowed",
            reason=f"Dodano zdalne źródło katalogu HTTPS: {clean_name}",
        )
        return ExtensionSourceRecord(
            id=row["id"],
            name=row["name"],
            kind="https",
            url=row["url"],
            enabled=bool(row["enabled"]),
            builtin=False,
            created_at=row.get("created_at") or "",
        )

    def remove_source(self, source_id: str) -> bool:
        """Remove a user-added HTTPS catalog source."""
        if source_id in {_LOCAL_SOURCE_ID, _STORE_CACHE_SOURCE_ID}:
            raise ExtensionPolicyError("Nie można usunąć wbudowanego źródła lokalnego.")
        removed = self._store.delete_extension_source(source_id)
        if not removed:
            raise ExtensionNotFoundError(f"Nie znaleziono źródła katalogu '{source_id}'.")
        self._remote_cache.pop(source_id, None)
        self._audit(
            extension_id="store-sources",
            risk_level="R1",
            decision="allowed",
            reason=f"Usunięto źródło katalogu: {source_id}",
        )
        return True

    # -- Catalog loading ---------------------------------------------------------------------

    def _load_local_catalog(self, catalog_dir: Path, source_id: str) -> list[tuple[CatalogEntry, str, Path]]:
        index_path = catalog_dir / "catalog.json"
        if not index_path.is_file():
            return []
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
            parsed = CatalogIndex.model_validate(data)
        except (OSError, json.JSONDecodeError, ValidationError):
            return []
        return [(entry, source_id, catalog_dir) for entry in parsed.extensions]

    def _fetch_remote_catalog(self, source: ExtensionSourceRecord) -> list[tuple[CatalogEntry, str, Path | None]]:
        validate_remote_source_url(source.url)
        with httpx.Client(transport=self._http_transport, timeout=10.0, follow_redirects=False) as client:
            resp = client.get(source.url)
            resp.raise_for_status()
            parsed = CatalogIndex.model_validate(resp.json())
        items = [(entry, source.id, None) for entry in parsed.extensions]
        self._remote_cache[source.id] = items
        return items

    def _collect_catalog_entries(
        self,
        *,
        check_remote: bool = False,
    ) -> tuple[dict[str, tuple[CatalogEntry, str, Path | None]], list[str]]:
        """Merge local repo catalog, store_cache, and (only when requested) remote HTTPS indexes."""
        merged: dict[str, tuple[CatalogEntry, str, Path | None]] = {}
        errors: list[str] = []

        for entry, src_id, base_dir in self._load_local_catalog(self._catalog_dir, _LOCAL_SOURCE_ID):
            merged[entry.id] = (entry, src_id, base_dir)

        for entry, src_id, base_dir in self._load_local_catalog(self._store_cache_dir, _STORE_CACHE_SOURCE_ID):
            prev = merged.get(entry.id)
            if prev is None or compare_versions(entry.version, prev[0].version) >= 0:
                merged[entry.id] = (entry, src_id, base_dir)

        remote_sources = [s for s in self.list_sources() if s.kind == "https" and s.enabled]
        for src in remote_sources:
            items = self._remote_cache.get(src.id, [])
            if check_remote:
                try:
                    items = self._fetch_remote_catalog(src)
                except Exception as exc:
                    errors.append(f"Nie udało się sprawdzić źródła '{src.name}': {exc}")
                    continue
            for entry, src_id, base_dir in items:
                prev = merged.get(entry.id)
                if prev is None or compare_versions(entry.version, prev[0].version) > 0:
                    merged[entry.id] = (entry, src_id, base_dir)

        return merged, errors

    def get_catalog(
        self,
        *,
        query: str | None = None,
        category: str | None = None,
        check_remote: bool = False,
    ) -> dict[str, Any]:
        """Return Store catalog enriched with installation & update status."""
        with self._lock:
            merged, source_errors = self._collect_catalog_entries(check_remote=check_remote)
            installed_map = {row["id"]: row for row in self._store.list_installed_extensions()}
        unlocked = set(self._xp.snapshot()["unlocked"])

        q = (query or "").strip().lower()
        cat = (category or "").strip().lower()
        items: list[dict[str, Any]] = []

        for entry, src_id, _base_dir in merged.values():
            if cat and cat != "all":
                if cat == "heavy":
                    if not entry.heavy:
                        continue
                elif cat == "ultra":
                    if not self._price(entry):
                        continue
                elif entry.category != cat:
                    continue
            if q:
                haystack = " ".join(
                    (entry.id, entry.category, *(str(self._text(entry, name) or "") for name in ("name", "description", "heavy_label")))
                ).lower()
                if q not in haystack:
                    continue

            inst = installed_map.get(entry.id)
            installed = inst is not None
            installed_ver = str(inst["version"]) if inst else None
            update_available = bool(
                installed and installed_ver and compare_versions(entry.version, installed_ver) > 0
            )
            req_consent = required_install_risk(entry)

            items.append(
                {
                    **entry.model_dump(),
                    "name": self._text(entry, "name"),
                    "description": self._text(entry, "description"),
                    "heavy_label": self._text(entry, "heavy_label"),
                    "xp_cost": self._price(entry),
                    "unlocked": not self._price(entry) or entry.id in unlocked,
                    "source": src_id,
                    "installed": installed,
                    "installed_version": installed_ver,
                    "enabled": bool(inst and inst["status"] == "enabled"),
                    "update_available": update_available,
                    "required_consent": req_consent,
                }
            )

        items.sort(key=lambda item: (not item["installable"], item["heavy"], item["name"].lower()))
        return {
            "extensions": items,
            "total": len(items),
            "offline_mode": not check_remote,
            "source_errors": source_errors,
        }

    # -- Installed records -------------------------------------------------------------------

    def _read_installed_manifest(self, install_path: str) -> ExtensionManifest | None:
        manifest_file = Path(install_path) / "manifest.json"
        if not manifest_file.is_file():
            return None
        try:
            return ExtensionManifest.model_validate(json.loads(manifest_file.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, ValidationError):
            return None

    def _build_installed_record(
        self,
        row: dict[str, Any],
        catalog_map: dict[str, tuple[CatalogEntry, str, Path | None]],
    ) -> InstalledExtensionRecord:
        ext_id = str(row["id"])
        manifest = self._read_installed_manifest(str(row["install_path"]))
        cat_tuple = catalog_map.get(ext_id)
        cat_entry = cat_tuple[0] if cat_tuple else None

        latest_version = cat_entry.version if cat_entry else None
        update_available = bool(
            latest_version and compare_versions(latest_version, str(row["version"])) > 0
        )
        described = manifest or cat_entry
        if manifest and cat_entry and not manifest.name_en:  # packages from before translations existed
            described = manifest.model_copy(
                update={f"{f}_en": getattr(cat_entry, f"{f}_en") for f in ("name", "description", "heavy_label")}
            )
        return InstalledExtensionRecord(
            id=ext_id,
            name=self._text(described, "name") if described else ext_id,
            description=self._text(described, "description") if described else "",
            category=(manifest.category if manifest else (cat_entry.category if cat_entry else "productivity")),
            version=str(row["version"]),
            status="enabled" if row["status"] == "enabled" else "disabled",
            enabled=row["status"] == "enabled",
            installed_at=str(row["installed_at"]),
            source=str(row["source"]),
            sha256=str(row["sha256"]),
            install_path=str(row["install_path"]),
            granted_permissions=list(row.get("granted_permissions") or []),
            venv_path=row.get("venv_path"),
            error_message=row.get("error_message"),
            ui_mode=(manifest.ui_mode if manifest else (cat_entry.ui_mode if cat_entry else "declarative")),
            max_risk=(manifest.max_risk if manifest else (cat_entry.max_risk if cat_entry else "R0")),
            entry_backend=(manifest.entry_backend if manifest else None),
            entry_ui=(manifest.entry_ui if manifest else None),
            heavy=(manifest.heavy if manifest else bool(cat_entry and cat_entry.heavy)),
            heavy_label=self._text(described, "heavy_label") if described else None,
            xp_cost=self._price(cat_entry) if cat_entry else ULTRA_PRICES.get(ext_id, 0),
            python_deps=(list(manifest.python_deps) if manifest else (list(cat_entry.python_deps) if cat_entry else [])),
            update_available=update_available,
            latest_version=latest_version,
        )

    def list_installed(self) -> dict[str, Any]:
        with self._lock:
            catalog_map, _ = self._collect_catalog_entries(check_remote=False)
            rows = self._store.list_installed_extensions()
            records = [self._build_installed_record(row, catalog_map).model_dump() for row in rows]
        return {
            "extensions": records,
            "total": len(records),
            "enabled_count": sum(1 for r in records if r["enabled"]),
        }

    # -- Preview / Install / Update / Toggle / Uninstall -------------------------------------

    def _resolve_catalog_entry(self, extension_id: str) -> tuple[CatalogEntry, str, Path | None]:
        merged, _ = self._collect_catalog_entries(check_remote=False)
        found = merged.get(extension_id)
        if found is None:
            raise ExtensionNotFoundError(f"Nie znaleziono rozszerzenia '{extension_id}' w katalogu.")
        return found

    def _resolve_archive_path(
        self,
        entry: CatalogEntry,
        base_dir: Path | None,
    ) -> tuple[Path, Path | None]:
        """Locate local archive or download remote HTTPS archive to a temp file.

        Returns ``(archive_path, temp_dir_to_cleanup_or_none)``.
        """
        if entry.package_file and base_dir is not None:
            candidate = (base_dir / entry.package_file).resolve()
            if not candidate.is_relative_to(base_dir.resolve()) or not candidate.is_file():
                raise ExtensionInstallError(f"Brak pliku paczki rozszerzenia: {entry.package_file}")
            return candidate, None

        if entry.package_url:
            clean_url = validate_remote_source_url(entry.package_url)
            tmp_dir = Path(tempfile.mkdtemp(prefix="aether-ext-dl-"))
            dest = tmp_dir / f"{entry.id}-{entry.version}.aext"
            try:
                with httpx.Client(transport=self._http_transport, timeout=30.0, follow_redirects=False) as client:
                    resp = client.get(clean_url)
                    resp.raise_for_status()
                    if len(resp.content) > self._max_unpacked_bytes:
                        raise ExtensionArchiveSecurityError("Pobierana paczka przekracza maksymalny limit rozmiaru.")
                    dest.write_bytes(resp.content)
                return dest, tmp_dir
            except Exception:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                raise

        raise ExtensionInstallError(
            f"Rozszerzenie '{entry.id}' jest modułem wbudowanym bez osobnej paczki .aext w tym etapie."
        )

    def preview_install(self, extension_id: str) -> InstallPreview:
        """Return manifest, permissions, python_deps, SHA-256, and required consent (R2/R3) before installation."""
        with self._lock:
            entry, src_id, _base_dir = self._resolve_catalog_entry(extension_id)
        if not entry.installable:
            raise ExtensionPolicyError(
                f"Rozszerzenie '{entry.id}' nie jest jeszcze spakowaną paczką instalowalną."
            )
        self._assert_unlocked(entry)
        req_risk = required_install_risk(entry)
        if req_risk == "R4":
            self._audit(
                extension_id=entry.id,
                risk_level="R4",
                decision="blocked",
                reason="Zablokowano próbę instalacji rozszerzenia poziomu R4.",
            )
            raise ExtensionPolicyError("Rozszerzenia poziomu R4 są bezwarunkowo zablokowane.")
        if not entry.sha256:
            raise ExtensionIntegrityError(f"Brak sumy kontrolnej SHA-256 w katalogu dla '{entry.id}'.")

        warnings: list[str] = []
        if entry.python_deps:
            size_hint = f" (~{entry.python_deps_size_mb:.0f} MB)" if entry.python_deps_size_mb > 0 else ""
            warnings.append(
                f"Wymaga instalacji izolowanych zależności Pythona{size_hint} w osobnym folderze rozszerzenia (zgoda R3)."
            )
        if entry.heavy and entry.heavy_label:
            warnings.append(f"Ciężkie rozszerzenie: {self._text(entry, 'heavy_label')}.")

        return InstallPreview(
            extension_id=entry.id,
            name=self._text(entry, "name"),
            version=entry.version,
            category=entry.category,
            description=self._text(entry, "description"),
            max_risk=entry.max_risk,
            required_consent=req_risk,
            permissions=list(entry.permissions),
            host_services=list(entry.host_services),
            python_deps=list(entry.python_deps),
            python_deps_size_mb=entry.python_deps_size_mb,
            ui_mode=entry.ui_mode,
            heavy=entry.heavy,
            heavy_label=self._text(entry, "heavy_label"),
            sha256=entry.sha256,
            size_bytes=entry.size_bytes,
            source=src_id,
            warnings=warnings,
        )

    def _assert_consent(
        self,
        entry: CatalogEntry,
        *,
        consent_level: str | None,
        accept_python_deps: bool,
    ) -> Literal["R2", "R3"]:
        self._assert_unlocked(entry)
        req = required_install_risk(entry)
        if req == "R4":
            self._audit(
                extension_id=entry.id,
                risk_level="R4",
                decision="blocked",
                reason="Odrzucono instalację rozszerzenia o ryzyku R4.",
            )
            raise ExtensionPolicyError("Rozszerzenia poziomu R4 są bezwarunkowo zablokowane.")
        if req == "R3" and consent_level != "R3":
            self._audit(
                extension_id=entry.id,
                risk_level="R3",
                decision="denied",
                reason="Brak wymaganej zgody R3 dla instalacji rozszerzenia.",
            )
            raise ExtensionPolicyError(
                "To rozszerzenie wymaga jawnej zgody poziomu R3 (python_deps, zapis lub ryzyko R2–R3)."
            )
        if req == "R2" and consent_level not in {"R2", "R3"}:
            self._audit(
                extension_id=entry.id,
                risk_level="R2",
                decision="denied",
                reason="Brak wymaganej zgody R2 dla instalacji rozszerzenia.",
            )
            raise ExtensionPolicyError("Instalacja rozszerzenia wymaga jawnego zatwierdzenia karty uprawnień (R2).")
        if entry.python_deps and not accept_python_deps:
            self._audit(
                extension_id=entry.id,
                risk_level="R3",
                decision="denied",
                reason="Użytkownik nie wyraził zgody na instalację izolowanych zależności Pythona.",
            )
            raise ExtensionPolicyError(
                "Wymagana jest jawna zgoda na instalację izolowanych zależności Pythona."
            )
        return req

    def install_extension(
        self,
        extension_id: str,
        *,
        consent_level: str | None,
        accept_python_deps: bool = False,
    ) -> InstalledExtensionRecord:
        """Verify SHA-256, enforce R2/R3 consent, extract safely, install isolated deps, and register in SQLite."""
        with self._lock:
            entry, src_id, base_dir = self._resolve_catalog_entry(extension_id)
            if not entry.installable:
                raise ExtensionPolicyError(
                    f"Rozszerzenie '{entry.id}' nie ma jeszcze paczki instalacyjnej .aext."
                )
            req_risk = self._assert_consent(
                entry,
                consent_level=consent_level,
                accept_python_deps=accept_python_deps,
            )
            if not entry.sha256:
                raise ExtensionIntegrityError(f"Brak sumy kontrolnej SHA-256 dla '{entry.id}'.")

            archive_path, tmp_dl = self._resolve_archive_path(entry, base_dir)
            try:
                manifest, install_dir, venv_dir = extract_and_install_package(
                    archive_path=archive_path,
                    expected_sha256=entry.sha256,
                    expected_id=entry.id,
                    expected_version=entry.version,
                    extensions_root=self._extensions_root,
                    pip_runner=self._pip_runner,
                    max_unpacked_bytes=self._max_unpacked_bytes,
                )
            except (ExtensionIntegrityError, ExtensionArchiveSecurityError) as exc:
                self._audit(
                    extension_id=entry.id,
                    risk_level=req_risk,
                    decision="blocked",
                    reason=str(exc),
                )
                raise
            finally:
                if tmp_dl is not None:
                    shutil.rmtree(tmp_dl, ignore_errors=True)

            row = self._store.upsert_installed_extension(
                extension_id=manifest.id,
                version=manifest.version,
                status="enabled",
                source=src_id,
                sha256=entry.sha256,
                install_path=str(install_dir),
                granted_permissions=list(manifest.permissions),
                venv_path=str(venv_dir) if venv_dir is not None else None,
                error_message=None,
            )
            self._audit(
                extension_id=manifest.id,
                risk_level=req_risk,
                decision="approved",
                reason=f"Zainstalowano rozszerzenie {manifest.id}@{manifest.version} (zgoda {req_risk}).",
            )
            catalog_map, _ = self._collect_catalog_entries(check_remote=False)
            return self._build_installed_record(row, catalog_map)

    def update_extension(
        self,
        extension_id: str,
        *,
        consent_level: str | None,
        accept_python_deps: bool = False,
    ) -> InstalledExtensionRecord:
        """Atomically update an installed extension to the latest catalog version; rollback cleanly on failure."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            entry, src_id, base_dir = self._resolve_catalog_entry(extension_id)
            if compare_versions(entry.version, str(existing["version"])) <= 0:
                raise ExtensionPolicyError(
                    f"Rozszerzenie '{extension_id}' jest już w najnowszej wersji ({existing['version']})."
                )
            req_risk = self._assert_consent(
                entry,
                consent_level=consent_level,
                accept_python_deps=accept_python_deps,
            )
            if not entry.sha256:
                raise ExtensionIntegrityError(f"Brak sumy kontrolnej SHA-256 dla '{entry.id}'.")

            archive_path, tmp_dl = self._resolve_archive_path(entry, base_dir)
            old_install_path = Path(str(existing["install_path"]))
            new_install_dir: Path | None = None
            try:
                manifest, new_install_dir, venv_dir = extract_and_install_package(
                    archive_path=archive_path,
                    expected_sha256=entry.sha256,
                    expected_id=entry.id,
                    expected_version=entry.version,
                    extensions_root=self._extensions_root,
                    pip_runner=self._pip_runner,
                    max_unpacked_bytes=self._max_unpacked_bytes,
                )
                row = self._store.upsert_installed_extension(
                    extension_id=manifest.id,
                    version=manifest.version,
                    status=str(existing["status"]),
                    source=src_id,
                    sha256=entry.sha256,
                    install_path=str(new_install_dir),
                    granted_permissions=list(manifest.permissions),
                    venv_path=str(venv_dir) if venv_dir is not None else None,
                    error_message=None,
                )
            except Exception as exc:
                # Rollback: remove partial new version dir while leaving previous version & DB untouched.
                if new_install_dir is not None and new_install_dir.exists() and new_install_dir != old_install_path:
                    shutil.rmtree(new_install_dir, ignore_errors=True)
                self._audit(
                    extension_id=extension_id,
                    risk_level=req_risk,
                    decision="rollback",
                    reason=f"Aktualizacja {extension_id} do {entry.version} nie powiodła się (rollback do {existing['version']}): {exc}",
                )
                raise
            finally:
                if tmp_dl is not None:
                    shutil.rmtree(tmp_dl, ignore_errors=True)

            self.on_stopped(extension_id, False)
            # Cleanup old version directory after DB commit succeeds.
            if old_install_path.exists() and old_install_path.resolve() != new_install_dir.resolve():
                try:
                    safe_remove_dir(old_install_path, self._extensions_root)
                except Exception:
                    pass

            self._audit(
                extension_id=manifest.id,
                risk_level=req_risk,
                decision="approved",
                reason=f"Zaktualizowano rozszerzenie {manifest.id}: {existing['version']} -> {manifest.version}.",
            )
            catalog_map, _ = self._collect_catalog_entries(check_remote=False)
            return self._build_installed_record(row, catalog_map)

    def toggle_extension(self, extension_id: str, *, enabled: bool) -> InstalledExtensionRecord:
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            next_status = "enabled" if enabled else "disabled"
            if not enabled:
                self._store.set_setting(CAMERA_CONSENT_PREFIX + extension_id, "")
                self.on_stopped(extension_id, False)
            row = self._store.update_installed_extension_status(
                extension_id,
                status=next_status,
                error_message=None,
            )
            assert row is not None
            self._audit(
                extension_id=extension_id,
                risk_level="R1",
                decision=next_status,
                reason=f"Zmieniono stan rozszerzenia '{extension_id}' na {next_status}.",
            )
            catalog_map, _ = self._collect_catalog_entries(check_remote=False)
            return self._build_installed_record(row, catalog_map)

    def uninstall_extension(self, extension_id: str, *, keep_data: bool = False) -> dict[str, Any]:
        """Remove extension files (and isolated site-packages) without touching Core or other extensions."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            self.on_stopped(extension_id, not keep_data)
            ext_dir = self._extensions_root / extension_id
            if ext_dir.exists():
                safe_remove_dir(ext_dir, self._extensions_root)
            if not keep_data:
                data_dir = self._extensions_data_root / extension_id
                if data_dir.exists():
                    safe_remove_dir(data_dir, self._extensions_root)
            self._store.delete_installed_extension(extension_id)
            self._store.set_setting(CAMERA_CONSENT_PREFIX + extension_id, "")
            if extension_id == CFOP_TRAINER_ID and not keep_data:
                delete_trainer_data(self._store)
            if extension_id == "ultra-orb-forge":  # without its editor the look could not be changed back
                self._store.set_setting("desktop.orb_skin", "default")
                self._store.set_setting("desktop.orb_eye_style", "classic")
            self._audit(
                extension_id=extension_id,
                risk_level="R1",
                decision="uninstalled",
                reason=f"Odinstalowano rozszerzenie '{extension_id}' (keep_data={keep_data}).",
            )
        return {"id": extension_id, "uninstalled": True, "keep_data": keep_data}

    # -- Sandbox UI & isolated execution -----------------------------------------------------

    def get_sandbox_ui_html(self, extension_id: str) -> dict[str, Any]:
        """Return safe HTML source for a sandbox_html extension (rendered inside <iframe sandbox='allow-scripts'>)."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            if existing["status"] != "enabled":
                raise ExtensionPolicyError("Najpierw włącz to rozszerzenie.")
            install_dir = Path(str(existing["install_path"])).resolve()
            manifest = self._read_installed_manifest(str(install_dir))
            if manifest is None or manifest.ui_mode != "sandbox_html" or not manifest.entry_ui:
                raise ExtensionPolicyError("To rozszerzenie nie udostępnia widoku sandbox_html.")
            ui_path = (install_dir / manifest.entry_ui).resolve()
            if not ui_path.is_relative_to(install_dir) or not ui_path.is_file():
                raise ExtensionNotFoundError("Nie znaleziono pliku UI rozszerzenia.")
            html = ui_path.read_text(encoding="utf-8")
        return {
            "id": extension_id,
            "name": self._text(manifest, "name"),
            "version": manifest.version,
            "ui_mode": "sandbox_html",
            "html": html,
        }

    def get_extension_state(self, extension_id: str) -> dict[str, Any]:
        """Load non-secret JSON state for an installed extension from SQLite app_metadata (zero localStorage)."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            raw = self._store.get_setting(f"extensions.settings.{extension_id}", "")
        if not raw:
            return {"id": extension_id, "state": {}}
        try:
            parsed = json.loads(raw)
            return {"id": extension_id, "state": parsed if isinstance(parsed, dict) else {}}
        except json.JSONDecodeError:
            return {"id": extension_id, "state": {}}

    def save_extension_state(self, extension_id: str, state: dict[str, Any]) -> dict[str, Any]:
        """Persist non-secret JSON state for an installed extension in SQLite app_metadata (max 32 KB)."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            dumped = json.dumps(state, ensure_ascii=False)
            if len(dumped.encode("utf-8")) > 32768:
                raise ExtensionPolicyError("Stan rozszerzenia przekracza limit 32 KB.")
            if looks_like_secret(dumped):
                raise ExtensionPolicyError("Stan rozszerzenia nie może zawierać sekretów ani tokenów.")
            self._store.set_setting(f"extensions.settings.{extension_id}", dumped)
        return {"id": extension_id, "state": state}

    def run_extension_tool(
        self,
        extension_id: str,
        *,
        tool_name: str,
        args: dict[str, Any],
        confirmed_risk: Literal["R2", "R3"] | None = None,
        timeout_sec: float = DEFAULT_PLUGIN_TIMEOUT_SEC,
    ) -> dict[str, Any]:
        """Execute an installed extension's backend entrypoint in isolated python -I with stripped env and R2/R3/R4 gates."""
        with self._lock:
            existing = self._store.get_installed_extension(extension_id)
            if existing is None:
                raise ExtensionNotFoundError(f"Rozszerzenie '{extension_id}' nie jest zainstalowane.")
            if existing["status"] != "enabled":
                raise ExtensionPolicyError("Najpierw włącz to rozszerzenie.")
            install_dir = Path(str(existing["install_path"])).resolve()
            manifest = self._read_installed_manifest(str(install_dir))
            if manifest is None or not manifest.entry_backend:
                raise ExtensionPolicyError("To rozszerzenie nie zawiera lokalnego backendu Pythona.")
            extra_paths: tuple[Path, ...] = ()
            if existing.get("venv_path"):
                extra_paths = (Path(str(existing["venv_path"])),)

        tool_meta = next((t for t in manifest.tools if isinstance(t, dict) and t.get("name") == tool_name), None)
        tool_risk = str((tool_meta or {}).get("risk_level") or manifest.max_risk)

        # Hard R4 guard for process termination / OS control tools before spawning subprocess.
        if tool_name in {"terminate_process", "kill_process"} or (tool_risk in {"R2", "R3"} and ("pid" in args or "process_name" in args)):
            raw_pid = args.get("pid")
            pid_val = int(raw_pid) if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) else None
            proc_name = str(args.get("process_name") or "")
            # The name comes from the sandboxed page and is what the user saw in the consent, so it must be the real one.
            actual_name = running_process_name(pid_val) if pid_val is not None else None
            if is_critical_pid(pid_val) or is_critical_process_name(proc_name) or is_critical_process_name(actual_name):
                proc_name = actual_name or proc_name
                self._audit(
                    extension_id=extension_id,
                    risk_level="R4",
                    decision="blocked",
                    reason=f"Zablokowano (R4) próbę zakończenia krytycznego procesu ({proc_name or pid_val}).",
                )
                raise ExtensionPolicyError(
                    f"Zablokowano (R4): proces systemowy '{proc_name or pid_val}' jest chroniony."
                )
            if actual_name and normalize_process_name(actual_name) != normalize_process_name(proc_name):
                raise ExtensionPolicyError(
                    f"PID {pid_val} należy teraz do procesu '{actual_name}', a zgoda dotyczyła '{proc_name or 'bez nazwy'}'. "
                    "Odśwież listę i spróbuj ponownie."
                )

        if tool_risk == "R4":
            self._audit(
                extension_id=extension_id,
                risk_level="R4",
                decision="blocked",
                reason=f"Narzędzie '{tool_name}' poziomu R4 jest zablokowane.",
            )
            raise ExtensionPolicyError("Operacje poziomu R4 są bezwarunkowo zablokowane.")
        if tool_risk == "R3" and confirmed_risk != "R3":
            raise ExtensionPolicyError(
                f"Narzędzie '{tool_name}' wymaga jawnego potwierdzenia R3 przed wykonaniem."
            )
        if tool_risk == "R2" and confirmed_risk not in {"R2", "R3"}:
            raise ExtensionPolicyError(
                f"Narzędzie '{tool_name}' wymaga jawnego potwierdzenia R2 przed wykonaniem."
            )

        ok, result, error = execute_plugin_tool(
            install_dir,
            manifest.entry_backend,
            tool_name,
            args,
            timeout_sec=timeout_sec,
            extra_sys_paths=extra_paths,
        )
        if not ok or result is None:
            raise ExtensionInstallError(error or "Wykonanie narzędzia rozszerzenia nie powiodło się.")
        if tool_risk in {"R2", "R3"}:
            self._audit(
                extension_id=extension_id,
                risk_level=tool_risk,
                decision="approved",
                reason=f"Wykonano narzędzie '{tool_name}' po potwierdzeniu {confirmed_risk}.",
            )
        return {"id": extension_id, "tool": tool_name, "result": result}
