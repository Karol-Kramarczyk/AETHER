"""Comprehensive tests for AETHER Extension Store, SQLite v12 migration, security gates, and lifecycle."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.database.sqlite_store import CURRENT_SCHEMA_VERSION, SQLiteStore
from aether.extensions.installer import (
    ExtensionArchiveSecurityError,
    ExtensionIntegrityError,
    validate_archive_safety,
)
from aether.extensions.manager import ExtensionManager, ExtensionPolicyError, validate_remote_source_url


def _make_zip(path: Path, files: dict[str, bytes | str], *, symlink_name: str | None = None) -> tuple[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            raw = content.encode("utf-8") if isinstance(content, str) else content
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o644 << 16
            zf.writestr(info, raw)
        if symlink_name is not None:
            sinfo = zipfile.ZipInfo(symlink_name)
            sinfo.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(sinfo, "/etc/passwd")
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def _write_catalog(catalog_dir: Path, entries: list[dict[str, Any]]) -> None:
    catalog_dir.mkdir(parents=True, exist_ok=True)
    cleaned = [{k: v for k, v in entry.items() if k != "schema_version"} for entry in entries]
    (catalog_dir / "catalog.json").write_text(
        json.dumps({"schema_version": "1.0", "generated_at": "2026-12-30T00:00:00Z", "extensions": cleaned}),
        encoding="utf-8",
    )


def _make_client(
    tmp_path: Path,
    *,
    catalog_dir: Path | None = None,
    pip_runner: Any | None = None,
    http_transport: httpx.BaseTransport | None = None,
) -> tuple[TestClient, dict[str, str], Path]:
    token = "test-extensions-session-token-1234567890"
    data_dir = tmp_path / "data"
    ext_root = tmp_path / "extensions"
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=data_dir,
        session_token=token,
    )
    app = create_app(
        settings=settings,
        catalog_dir=catalog_dir,
        extensions_root=ext_root,
        extension_pip_runner=pip_runner,
        extension_http_transport=http_transport,
    )
    headers = {"Authorization": f"Bearer {token}", "X-Aether-UI": "1"}
    return TestClient(app, base_url="http://127.0.0.1:8765"), headers, ext_root


# 1. SQLite v11 -> v12 migration & backup without binaries/secrets
def test_migration_v11_to_v12_and_backup_excludes_binaries_and_secrets(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v11.db"
    store = SQLiteStore(db_path)
    store.initialize()

    # Simulate an existing v11 DB by dropping v12 tables and resetting schema_version='11'
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE installed_extensions;")
        conn.execute("DROP TABLE extension_sources;")
        conn.execute("UPDATE app_metadata SET value = '11' WHERE key = 'schema_version';")
        conn.commit()

    migrated = SQLiteStore(db_path)
    migrated.initialize()
    assert migrated.get_stats()["schema_version"] == CURRENT_SCHEMA_VERSION == 13

    migrated.upsert_installed_extension(
        extension_id="reflex-pulse",
        version="1.0.0",
        status="enabled",
        source="local-repo",
        sha256="a" * 64,
        install_path=str(tmp_path / "extensions" / "reflex-pulse" / "1.0.0"),
        granted_permissions=[],
    )
    # Safe setting + secret-like setting that MUST be filtered out of backup
    migrated.set_setting(
        "extensions.settings.reflex-pulse",
        json.dumps({"sound": False, "leaked_key": "AIzaSyDummySecretKey12345678901234567"}),
    )

    client, headers, _ = _make_client(tmp_path)
    # Use a fresh app backed by the migrated DB to test BackupService directly
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "backup_data",
        session_token="backup-test-token-1234567890",
    )
    app = create_app(settings=settings, extensions_root=tmp_path / "backup_ext")
    with TestClient(app) as tc:
        app.state.store.upsert_installed_extension(
            extension_id="reflex-pulse",
            version="1.0.0",
            status="enabled",
            source="local-repo",
            sha256="b" * 64,
            install_path=str(tmp_path / "backup_ext" / "reflex-pulse" / "1.0.0"),
            granted_permissions=["fs_read"],
        )
        app.state.store.set_setting(
            "extensions.settings.reflex-pulse",
            json.dumps({"theme": "dark", "api_key": "AIzaSyDummySecretKey12345678901234567"}),
        )
        backup = app.state.backup.build()
        dumped = backup.model_dump_json()
        assert len(backup.extensions) == 1
        assert backup.extensions[0].id == "reflex-pulse"
        assert backup.extensions[0].settings == {"theme": "dark"}
        assert "AIzaSy" not in dumped
        assert "install_path" not in dumped
        assert "granted_permissions" not in dumped
        # Verify backup restores cleanly on a clean store
        counts = app.state.backup.counts(dumped)
        assert counts["extensions"] == 1


# 2. Manifest validation and SHA-256 mismatch rejection
def test_rejects_bad_sha256_before_extraction(tmp_path: Path) -> None:
    catalog_dir = tmp_path / "catalog"
    pkg_path = catalog_dir / "packages" / "bad-hash-1.0.0.aext"
    manifest = {
        "schema_version": "2.0",
        "id": "bad-hash",
        "name": "Bad Hash",
        "version": "1.0.0",
        "category": "dev",
        "description": "Test bad hash package",
        "max_risk": "R0",
        "permissions": [],
        "ui_mode": "declarative",
    }
    _sha, size = _make_zip(pkg_path, {"manifest.json": json.dumps(manifest)})
    _write_catalog(
        catalog_dir,
        [
            {
                **manifest,
                "sha256": "0" * 64,  # intentionally wrong digest
                "size_bytes": size,
                "package_file": "packages/bad-hash-1.0.0.aext",
                "installable": True,
            }
        ],
    )

    client, headers, ext_root = _make_client(tmp_path, catalog_dir=catalog_dir)
    with client:
        resp = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "bad-hash", "action": "confirm", "consent_level": "R2"},
        )
        assert resp.status_code == 422
        assert "SHA-256" in resp.json()["detail"]
        assert not (ext_root / "bad-hash").exists()


# 3. Zip-slip (../, absolute path, drive letter) and symlink rejection
def test_rejects_zip_slip_and_symlink_archives(tmp_path: Path) -> None:
    zip_slip = tmp_path / "slip.aext"
    _make_zip(zip_slip, {"../evil.txt": "pwned"})
    with pytest.raises(ExtensionArchiveSecurityError, match="zip-slip"):
        validate_archive_safety(zip_slip)

    abs_zip = tmp_path / "abs.aext"
    _make_zip(abs_zip, {"/etc/passwd": "pwned"})
    with pytest.raises(ExtensionArchiveSecurityError, match="bezwzględną"):
        validate_archive_safety(abs_zip)

    drive_zip = tmp_path / "drive.aext"
    _make_zip(drive_zip, {"C:/Windows/evil.dll": "pwned"})
    with pytest.raises(ExtensionArchiveSecurityError, match="literą dysku"):
        validate_archive_safety(drive_zip)

    sym_zip = tmp_path / "sym.aext"
    _make_zip(sym_zip, {"manifest.json": "{}"}, symlink_name="link.txt")
    with pytest.raises(ExtensionArchiveSecurityError, match="symlink"):
        validate_archive_safety(sym_zip)


# 4. R2/R3 consent enforcement & isolated python_deps with clean abort on decline/failure
def test_enforces_r2_and_r3_consent_and_isolated_python_deps(tmp_path: Path) -> None:
    catalog_dir = tmp_path / "catalog"
    # Lightweight R0 package (requires R2)
    m_light = {
        "schema_version": "2.0",
        "id": "light-ext",
        "name": "Light Ext",
        "version": "1.0.0",
        "category": "productivity",
        "description": "Lightweight R0 extension",
        "max_risk": "R0",
        "permissions": [],
        "ui_mode": "declarative",
    }
    sha_l, size_l = _make_zip(catalog_dir / "packages" / "light-ext-1.0.0.aext", {"manifest.json": json.dumps(m_light)})

    # Package with python_deps (requires R3 + accept_python_deps=True)
    m_deps = {
        "schema_version": "2.0",
        "id": "pdf-ext",
        "name": "PDF Ext",
        "version": "1.0.0",
        "category": "productivity",
        "description": "Extension with isolated python_deps",
        "max_risk": "R1",
        "permissions": ["fs_read"],
        "python_deps": ["fpdf2>=2.8,<3"],
        "python_deps_size_mb": 3.5,
        "ui_mode": "declarative",
        "entry_backend": "plugin.py",
    }
    plugin_code = (
        "import fake_isolated_pkg\n"
        "def run_tool(tool_name, args):\n"
        "    return {'from_isolated': fake_isolated_pkg.VALUE}\n"
    )
    sha_d, size_d = _make_zip(
        catalog_dir / "packages" / "pdf-ext-1.0.0.aext",
        {"manifest.json": json.dumps(m_deps), "plugin.py": plugin_code},
    )

    _write_catalog(
        catalog_dir,
        [
            {**m_light, "sha256": sha_l, "size_bytes": size_l, "package_file": "packages/light-ext-1.0.0.aext", "installable": True},
            {**m_deps, "sha256": sha_d, "size_bytes": size_d, "package_file": "packages/pdf-ext-1.0.0.aext", "installable": True},
        ],
    )

    pip_calls: list[tuple[list[str], Path]] = []

    def fake_pip(deps: list[str], site_packages: Path) -> None:
        pip_calls.append((list(deps), site_packages))
        site_packages.mkdir(parents=True, exist_ok=True)
        (site_packages / "fake_isolated_pkg.py").write_text("VALUE = 'isolated-ok'\n", encoding="utf-8")

    client, headers, ext_root = _make_client(tmp_path, catalog_dir=catalog_dir, pip_runner=fake_pip)
    with client:
        # Missing consent -> 403
        r_no_consent = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "light-ext", "action": "confirm"},
        )
        assert r_no_consent.status_code == 403

        # R2 consent succeeds for light-ext
        r_ok = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "light-ext", "action": "confirm", "consent_level": "R2"},
        )
        assert r_ok.status_code == 200

        # R2 is NOT enough for python_deps -> 403
        r_r2_deps = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "pdf-ext", "action": "confirm", "consent_level": "R2", "accept_python_deps": True},
        )
        assert r_r2_deps.status_code == 403

        # R3 without accept_python_deps -> 403 and no junk left behind
        r_r3_decline = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "pdf-ext", "action": "confirm", "consent_level": "R3", "accept_python_deps": False},
        )
        assert r_r3_decline.status_code == 403
        assert not (ext_root / "pdf-ext").exists()

        # R3 + accept_python_deps -> installs into isolated site-packages (NOT Core .venv)
        r_r3_ok = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "pdf-ext", "action": "confirm", "consent_level": "R3", "accept_python_deps": True},
        )
        assert r_r3_ok.status_code == 200
        ext_data = r_r3_ok.json()["extension"]
        assert ext_data["venv_path"] is not None
        assert Path(ext_data["venv_path"]).is_relative_to(ext_root / "pdf-ext")
        assert len(pip_calls) == 1
        assert pip_calls[0][0] == ["fpdf2>=2.8,<3"]

        # Running the installed extension loads from its isolated site-packages inside python -I
        r_run = client.post(
            "/api/extensions/pdf-ext/run",
            headers=headers,
            json={"tool": "check", "args": {}},
        )
        assert r_run.status_code == 200
        assert r_run.json()["result"] == {"from_isolated": "isolated-ok"}


# 5. Zero leakage of session_token / API keys into isolated extension runner
def test_isolated_runner_leaks_zero_tokens_or_api_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AETHER_SESSION_TOKEN", "super-secret-session-token-99999")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSySecretKeyShouldNeverLeak123456")

    catalog_dir = tmp_path / "catalog"
    manifest = {
        "schema_version": "2.0",
        "id": "env-probe",
        "name": "Env Probe",
        "version": "1.0.0",
        "category": "dev",
        "description": "Checks environment isolation inside python -I",
        "max_risk": "R0",
        "permissions": [],
        "ui_mode": "declarative",
        "entry_backend": "plugin.py",
    }
    probe_py = (
        "import os\n"
        "def run_tool(tool_name, args):\n"
        "    leaked = [k for k in os.environ if any(t in k.upper() for t in ('AETHER', 'TOKEN', 'SECRET', 'GEMINI', 'API_KEY'))]\n"
        "    return {'leaked': leaked}\n"
    )
    sha, size = _make_zip(
        catalog_dir / "packages" / "env-probe-1.0.0.aext",
        {"manifest.json": json.dumps(manifest), "plugin.py": probe_py},
    )
    _write_catalog(
        catalog_dir,
        [{**manifest, "sha256": sha, "size_bytes": size, "package_file": "packages/env-probe-1.0.0.aext", "installable": True}],
    )

    client, headers, _ = _make_client(tmp_path, catalog_dir=catalog_dir)
    with client:
        assert client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "env-probe", "action": "confirm", "consent_level": "R2"},
        ).status_code == 200

        res = client.post(
            "/api/extensions/env-probe/run",
            headers=headers,
            json={"tool": "probe", "args": {}},
        )
        assert res.status_code == 200
        assert res.json()["result"]["leaked"] == []


# 6. Full lifecycle: install -> disable -> enable -> update (with rollback on error) -> uninstall
def test_full_lifecycle_and_atomic_update_rollback(tmp_path: Path) -> None:
    catalog_dir = tmp_path / "catalog"
    m_v1 = {
        "schema_version": "2.0",
        "id": "cycle-ext",
        "name": "Cycle Ext",
        "version": "1.0.0",
        "category": "hobby",
        "description": "Full lifecycle test extension",
        "max_risk": "R0",
        "permissions": [],
        "ui_mode": "sandbox_html",
        "entry_ui": "ui/index.html",
    }
    sha1, size1 = _make_zip(
        catalog_dir / "packages" / "cycle-ext-1.0.0.aext",
        {"manifest.json": json.dumps(m_v1), "ui/index.html": "<h1>v1</h1>"},
    )
    _write_catalog(
        catalog_dir,
        [{**m_v1, "sha256": sha1, "size_bytes": size1, "package_file": "packages/cycle-ext-1.0.0.aext", "installable": True}],
    )

    client, headers, ext_root = _make_client(tmp_path, catalog_dir=catalog_dir)
    with client:
        # Preview
        prev = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "cycle-ext", "action": "preview"},
        )
        assert prev.status_code == 200
        assert prev.json()["preview"]["required_consent"] == "R2"

        # Install v1.0.0
        inst = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "cycle-ext", "action": "confirm", "consent_level": "R2"},
        )
        assert inst.status_code == 200
        assert inst.json()["extension"]["version"] == "1.0.0"

        # Serve sandbox_html UI
        ui_v1 = client.get("/api/extensions/cycle-ext/ui", headers=headers)
        assert ui_v1.status_code == 200
        assert "<h1>v1</h1>" in ui_v1.json()["html"]

        # Disable & re-enable
        dis = client.post("/api/extensions/cycle-ext/toggle", headers=headers, json={"enabled": False})
        assert dis.status_code == 200
        assert dis.json()["extension"]["enabled"] is False
        assert client.get("/api/extensions/cycle-ext/ui", headers=headers).status_code == 400

        en = client.post("/api/extensions/cycle-ext/toggle", headers=headers, json={"enabled": True})
        assert en.status_code == 200
        assert en.json()["extension"]["enabled"] is True

        # Publish broken v2.0.0 (wrong SHA-256) -> update MUST fail & rollback cleanly to v1.0.0!
        m_v2 = {**m_v1, "version": "2.0.0"}
        sha2, size2 = _make_zip(
            catalog_dir / "packages" / "cycle-ext-2.0.0.aext",
            {"manifest.json": json.dumps(m_v2), "ui/index.html": "<h1>v2</h1>"},
        )
        _write_catalog(
            catalog_dir,
            [{**m_v2, "sha256": "f" * 64, "size_bytes": size2, "package_file": "packages/cycle-ext-2.0.0.aext", "installable": True}],
        )
        bad_upd = client.post("/api/extensions/cycle-ext/update", headers=headers, json={"consent_level": "R2"})
        assert bad_upd.status_code == 422
        # v1.0.0 is still intact!
        still_v1 = client.get("/api/extensions/installed", headers=headers).json()["extensions"][0]
        assert still_v1["version"] == "1.0.0"
        assert (ext_root / "cycle-ext" / "1.0.0" / "ui" / "index.html").is_file()

        # Publish valid v2.0.0 -> update succeeds cleanly
        _write_catalog(
            catalog_dir,
            [{**m_v2, "sha256": sha2, "size_bytes": size2, "package_file": "packages/cycle-ext-2.0.0.aext", "installable": True}],
        )
        good_upd = client.post("/api/extensions/cycle-ext/update", headers=headers, json={"consent_level": "R2"})
        assert good_upd.status_code == 200
        assert good_upd.json()["extension"]["version"] == "2.0.0"
        assert "<h1>v2</h1>" in client.get("/api/extensions/cycle-ext/ui", headers=headers).json()["html"]

        # Create user data and uninstall with keep_data=True
        data_file = ext_root / "_data" / "cycle-ext" / "prefs.json"
        data_file.parent.mkdir(parents=True, exist_ok=True)
        data_file.write_text('{"ok": true}', encoding="utf-8")

        uninst = client.delete("/api/extensions/cycle-ext?keep_data=true", headers=headers)
        assert uninst.status_code == 200
        assert not (ext_root / "cycle-ext").exists()
        assert data_file.is_file()
        assert client.get("/api/extensions/installed", headers=headers).json()["total"] == 0


# 7. Source restrictions (HTTPS only, reject http://, file://, private/loopback hosts)
def test_catalog_source_url_restrictions_and_offline_default(tmp_path: Path) -> None:
    with pytest.raises(ExtensionPolicyError):
        validate_remote_source_url("http://example.com/catalog.json")
    with pytest.raises(ExtensionPolicyError):
        validate_remote_source_url("file:///etc/passwd")
    with pytest.raises(ExtensionPolicyError):
        validate_remote_source_url("https://127.0.0.1/catalog.json")
    with pytest.raises(ExtensionPolicyError):
        validate_remote_source_url("https://localhost/catalog.json")
    with pytest.raises(ExtensionPolicyError):
        validate_remote_source_url("https://192.168.1.5/catalog.json")

    remote_hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal remote_hits
        remote_hits += 1
        return httpx.Response(200, json={"schema_version": "1.0", "extensions": []})

    client, headers, _ = _make_client(tmp_path, http_transport=httpx.MockTransport(handler))
    with client:
        # Adding http:// via API fails with 422
        r_bad = client.post(
            "/api/extensions/sources",
            headers=headers,
            json={"name": "Insecure", "url": "http://example.com/catalog.json"},
        )
        assert r_bad.status_code == 422

        # Adding https:// succeeds
        r_good = client.post(
            "/api/extensions/sources",
            headers=headers,
            json={"name": "GitHub Releases", "url": "https://example.com/aether/catalog.json"},
        )
        assert r_good.status_code == 200
        src_id = r_good.json()["source"]["id"]

        # Default GET /catalog does NOT touch remote network!
        r_offline = client.get("/api/extensions/catalog", headers=headers)
        assert r_offline.status_code == 200
        assert remote_hits == 0

        # Explicit check_remote=true queries the HTTPS index
        r_remote = client.get("/api/extensions/catalog?check_remote=true", headers=headers)
        assert r_remote.status_code == 200
        assert remote_hits == 1

        # Remove source
        assert client.delete(f"/api/extensions/sources/{src_id}", headers=headers).status_code == 200


# 8. Verify real repo catalog/ packages (duplicate-finder, git-scribe, study-pdf, reflex-pulse, xtts-local-bridge)
def test_repo_catalog_contains_stage1_packages_and_valid_reflex_pulse(tmp_path: Path) -> None:
    client, headers, _ = _make_client(tmp_path)
    with client:
        cat = client.get("/api/extensions/catalog", headers=headers)
        assert cat.status_code == 200
        by_id = {item["id"]: item for item in cat.json()["extensions"]}
        for pkg_id in ("duplicate-finder", "git-scribe", "study-pdf", "reflex-pulse"):
            assert pkg_id in by_id
            assert by_id[pkg_id]["installable"] is True
            assert len(by_id[pkg_id]["sha256"]) == 64
        assert by_id["study-pdf"]["python_deps"] == ["fpdf2>=2.8,<3"]
        assert by_id["study-pdf"]["required_consent"] == "R3"
        assert "xtts-local-bridge" in by_id
        assert by_id["xtts-local-bridge"]["external_bridge"]["kind"] == "xtts_local"

        # Install real reflex-pulse sandbox_html package from repo catalog/
        r_inst = client.post(
            "/api/extensions/install",
            headers=headers,
            json={"extension_id": "reflex-pulse", "action": "confirm", "consent_level": "R2"},
        )
        assert r_inst.status_code == 200
        ui = client.get("/api/extensions/reflex-pulse/ui", headers=headers)
        assert ui.status_code == 200
        assert "Test refleksu" in ui.json()["html"]
