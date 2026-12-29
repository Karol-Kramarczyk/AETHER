"""PluginManager: discovery, static validation, isolated tests, explicit acceptance, tamper detection, and ToolRegistry binding."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, create_model

from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import CONFIG_MODELS, HostServices
from aether.plugins.host_api import host_request_of
from aether.plugins.models import (
    ISOLATION_NOTICE,
    PluginManifest,
    PluginPermissions,
    PluginRecord,
    PluginStatus,
    PluginTestReport,
    PluginToolManifest,
    PluginToolSummary,
    StaticValidationReport,
)
from aether.plugins.runner import execute_plugin_tool, run_isolated_tests
from aether.plugins.validator import compute_plugin_sha256, validate_plugin_directory
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
    max_risk_level,
)
from aether.tools.registry import ToolRegistry

_STATE_KEY_PREFIX = "plugins.state."

_JSON_TYPE_MAP: dict[str, type[Any]] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


class PluginNotFoundError(LookupError):
    """Raised when a requested plugin_id does not exist."""


class PluginPolicyError(ValueError):
    """Raised when a plugin lifecycle action violates validation, test, acceptance, or tamper rules."""


# The three oldest plugins have no category in their manifests. Writing one there would change the accepted SHA-256
# and switch off a plugin the user already trusts, so the catalogue adds it here.
_CATEGORY_OF_OLD_PLUGINS = {"pomodoro-timer": "productivity", "text-utils": "dev", "workspace-notes": "productivity"}


def _build_dynamic_args_model(plugin_id: str, tool: PluginToolManifest) -> type[BaseModel]:
    """Build a strict Pydantic BaseModel (extra='forbid') from a plugin tool's JSON args_schema."""
    schema = tool.args_schema if isinstance(tool.args_schema, dict) else {}
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required_set = set(schema.get("required") or []) if isinstance(schema.get("required"), list) else set()

    fields: dict[str, Any] = {}
    for prop_name, prop_def in properties.items():
        if not isinstance(prop_name, str) or not prop_name.isidentifier():
            continue
        pdef = prop_def if isinstance(prop_def, dict) else {}
        py_type = _JSON_TYPE_MAP.get(str(pdef.get("type", "string")), Any)
        desc = str(pdef.get("description", "")) if pdef.get("description") else None
        is_req = prop_name in required_set
        if is_req:
            fields[prop_name] = (py_type, Field(..., description=desc))
        else:
            default_val = pdef.get("default", None)
            ann = py_type if default_val is not None else (py_type | None)
            fields[prop_name] = (ann, Field(default=default_val, description=desc))

    safe_cls_name = "".join(part.capitalize() for part in f"{plugin_id}_{tool.name}_args".replace("-", "_").split("_"))
    return create_model(
        safe_cls_name or "PluginToolArgs",
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )


def _tool_risk(manifest: PluginManifest, tool: PluginToolManifest) -> RiskLevel:
    """A tool may be riskier than its plugin, never safer."""
    return max_risk_level(RiskLevel(manifest.risk_level), RiskLevel(tool.risk_level) if tool.risk_level else None)


class PluginManager:
    """Manages plugin discovery, security validation, isolated subprocess execution, and ToolRegistry binding.

    Invariants (README.md §11):
    - Zero self-activation: every new plugin starts disabled (`accepted=False, enabled=False`).
    - Acceptance requires passing BOTH static AST/manifest validation AND isolated subprocess tests
      for the exact current SHA-256.
    - Tampering after acceptance automatically marks `status="tampered"`, disables the plugin,
      and unregisters all its tools from `ToolRegistry`.
    - Enabled plugin tools run strictly inside isolated `python -I` subprocesses via `ToolRegistry`
      and `PermissionManager` (R0–R3; R4/admin are always blocked).
    """

    def __init__(
        self,
        store: SQLiteStore,
        tool_registry: ToolRegistry,
        *,
        plugins_dir: Path,
        session_id_provider: Callable[[], str] | None = None,
        host_services: HostServices | None = None,
    ) -> None:
        self._store = store
        self._registry = tool_registry
        self._host = host_services
        self._plugins_dir = Path(plugins_dir)
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._lock = threading.RLock()
        self._dirs: dict[str, Path] = {}
        self._manifests: dict[str, PluginManifest | None] = {}
        self._records: dict[str, PluginRecord] = {}
        self._registered_tools: dict[str, list[str]] = {}

    @property
    def plugins_dir(self) -> Path:
        """Return the root directory where accepted plugins are installed."""
        return self._plugins_dir

    def _record_security_event(
        self,
        *,
        plugin_id: str,
        risk_level: str,
        decision: str,
        reason: str,
    ) -> None:
        try:
            sid = self._session_id_provider()
            self._store.record_security_event(
                session_id=sid if sid != "uninitialized" else None,
                task_id=None,
                step_id=None,
                tool_name=f"plugin:{plugin_id}",
                risk_level=risk_level,
                decision=decision,
                reason=reason,
            )
        except Exception:
            pass

    def _load_persisted_state(self, plugin_id: str) -> dict[str, Any]:
        raw = self._store.get_setting(f"{_STATE_KEY_PREFIX}{plugin_id}")
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _save_persisted_state(self, record: PluginRecord) -> None:
        payload = {
            "accepted": record.accepted,
            "enabled": record.enabled,
            "accepted_sha256": record.accepted_sha256,
            "tampered": record.tampered,
            "validation": record.validation.model_dump() if record.validation else None,
            "test_report": record.test_report.model_dump() if record.test_report else None,
            "last_error": record.last_error,
        }
        self._store.set_setting(
            f"{_STATE_KEY_PREFIX}{record.id}",
            json.dumps(payload, ensure_ascii=False),
        )

    def _unregister_plugin_tools_locked(self, plugin_id: str) -> None:
        names = self._registered_tools.pop(plugin_id, [])
        for name in names:
            self._registry.unregister(name)

    def _register_plugin_tools_locked(self, plugin_id: str, plugin_dir: Path, manifest: PluginManifest) -> None:
        self._unregister_plugin_tools_locked(plugin_id)
        host = self._host
        services = frozenset(manifest.permissions.host_services)
        registered_names: list[str] = []

        for tool in manifest.tools:
            reg_name = f"plugin.{plugin_id}.{tool.name}"
            args_model = _build_dynamic_args_model(plugin_id, tool)
            tool_name_local = tool.name
            entry_rel = manifest.entrypoint
            pdir = plugin_dir
            net_flag = manifest.permissions.network
            risk = _tool_risk(manifest, tool)

            def _make_scope(t_title: str, t_local: str, t_reg: str, t_risk: RiskLevel):
                def _scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
                    effect = f"Uruchomienie izolowanego narzędzia pluginu '{t_title}' ({t_reg})."
                    denial = None
                    # A tool of a built-in plugin that needs consent says exactly what will happen.
                    if host is not None and services and t_risk not in {RiskLevel.R0, RiskLevel.R1}:
                        detail, denial = host.consent(plugin_id, t_local, args.model_dump())
                        effect = detail or effect
                    return ScopeAssessment(
                        allowed=denial is None,
                        scope_path=f"plugin:{plugin_id}",
                        target_resources=(t_reg,),
                        expected_effect=effect,
                        denial_reason=denial,
                        effective_risk_level=RiskLevel.R4 if denial else None,
                        require_explicit_approval=bool(services) and t_risk not in {RiskLevel.R0, RiskLevel.R1},
                    )

                return _scope

            def _make_handler(p_dir: Path, entry: str, t_local: str, t_reg: str, t_risk: RiskLevel):
                def _handler(parsed_args: BaseModel, _ctx: ToolExecutionContext) -> dict[str, Any]:
                    ok, result, err = execute_plugin_tool(
                        p_dir, entry, t_local, parsed_args.model_dump()
                    )
                    if not ok or result is None:
                        raise ToolExecutionError(
                            err or f"Wykonanie narzędzia pluginu '{t_reg}' nie powiodło się."
                        )
                    try:
                        request = host_request_of(result)
                    except ValueError as exc:
                        raise ToolExecutionError(str(exc)) from exc
                    if request is None:
                        return result
                    if host is None or request[0] not in services:
                        raise ToolExecutionError(f"Plugin '{plugin_id}' nie zadeklarował usługi '{request[0]}'.")
                    return host.call(plugin_id, request[0], request[1], t_risk)

                return _handler

            def _verifier(_args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext) -> VerificationOutcome:
                if not isinstance(output, dict) or not output:
                    return VerificationOutcome(False, "Narzędzie pluginu zwróciło pusty lub niepoprawny wynik.")
                return VerificationOutcome(True, "Wynik izolowanego podprocesu pluginu zweryfikowany.")

            def _available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
                return True, None

            spec = ToolSpec(
                name=reg_name,
                title=f"{manifest.name}: {tool.title}",
                description=f"[Plugin {manifest.id} v{manifest.version}] {tool.short_description}",
                short_description=tool.short_description,
                examples=tuple(tool.examples),
                tags=tuple(tool.tags) if tool.tags else tuple(
                    tok for tok in (plugin_id.replace("-", " "), tool.name.replace("_", " ")) if tok
                ),
                risk_level=risk,
                args_model=args_model,
                required_capabilities=frozenset(manifest.capabilities or [f"plugin:{plugin_id}"]),
                reversible=(risk in {RiskLevel.R0, RiskLevel.R1}),
                sends_data_externally=net_flag,
                timeout_seconds=30.0 if services else 6.0,
                scope_validator=_make_scope(tool.title, tool_name_local, reg_name, risk),
                handler=_make_handler(pdir, entry_rel, tool_name_local, reg_name, risk),
                verifier=_verifier,
                availability_check=_available,
            )
            self._registry.register(spec)
            registered_names.append(reg_name)

        self._registered_tools[plugin_id] = registered_names

    def _build_record_from_dir(self, plugin_dir: Path) -> tuple[PluginManifest | None, PluginRecord]:
        sha256 = compute_plugin_sha256(plugin_dir)
        manifest_path = plugin_dir / "manifest.json"
        raw_data: dict[str, Any] = {}
        manifest: PluginManifest | None = None
        parse_error: str | None = None

        if manifest_path.is_file():
            try:
                loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw_data = loaded
                    manifest = PluginManifest.model_validate(loaded)
            except Exception as exc:
                parse_error = f"Niepoprawny manifest.json: {exc}"
        else:
            parse_error = "Brak pliku manifest.json."

        plugin_id = manifest.id if manifest else str(raw_data.get("id") or plugin_dir.name).strip()
        persisted = self._load_persisted_state(plugin_id)

        accepted = bool(persisted.get("accepted", False))
        enabled = bool(persisted.get("enabled", False))
        accepted_sha256 = persisted.get("accepted_sha256")
        tampered = bool(persisted.get("tampered", False))
        last_error = persisted.get("last_error") or parse_error

        validation: StaticValidationReport | None = None
        if isinstance(persisted.get("validation"), dict):
            try:
                v = StaticValidationReport.model_validate(persisted["validation"])
                if v.sha256 == sha256:
                    validation = v
            except Exception:
                validation = None

        test_report: PluginTestReport | None = None
        if isinstance(persisted.get("test_report"), dict):
            try:
                tr = PluginTestReport.model_validate(persisted["test_report"])
                if tr.sha256 == sha256:
                    test_report = tr
            except Exception:
                test_report = None

        # Tamper detection: if previously accepted and current SHA-256 differs, invalidate immediately!
        if accepted_sha256 and accepted_sha256 != sha256:
            tampered = True
            accepted = False
            enabled = False
            validation = None
            test_report = None
            last_error = (
                "Wykryto modyfikację plików pluginu po akceptacji (niezgodny SHA-256). "
                "Rozszerzenie zostało wyłączone i wymaga ponownej walidacji, testów oraz akceptacji."
            )
            self._unregister_plugin_tools_locked(plugin_id)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=manifest.risk_level if manifest else "R4",
                decision="blocked_tampered",
                reason=last_error,
            )

        status: PluginStatus
        if tampered:
            status = "tampered"
        elif enabled and accepted and manifest is not None:
            # Verify static policy still passes before re-registering previously enabled tools on startup.
            reval_manifest, reval_report = validate_plugin_directory(plugin_dir)
            if reval_manifest is not None and reval_report.passed:
                status = "enabled"
                validation = reval_report
                self._register_plugin_tools_locked(plugin_id, plugin_dir, reval_manifest)
            else:
                enabled = False
                accepted = False
                status = "rejected"
                validation = reval_report
                last_error = "Plugin nie przeszedł ponownej walidacji bezpieczeństwa przy starcie."
                self._unregister_plugin_tools_locked(plugin_id)
        elif accepted:
            status = "accepted"
        elif validation is not None and not validation.passed:
            status = "rejected"
        elif test_report is not None and not test_report.passed:
            status = "rejected"
        elif test_report is not None and test_report.passed and validation is not None and validation.passed:
            status = "tested"
        elif validation is not None and validation.passed:
            status = "validated"
        else:
            status = "disabled"

        tools_summary = (
            [
                PluginToolSummary(
                    name=t.name,
                    registered_name=f"plugin.{manifest.id}.{t.name}",
                    title=t.title,
                    short_description=t.short_description,
                    examples=list(t.examples),
                    risk_level=_tool_risk(manifest, t).value,
                    args_schema=t.args_schema,
                )
                for t in manifest.tools
            ]
            if manifest
            else []
        )

        record = PluginRecord(
            id=plugin_id,
            name=manifest.name if manifest else str(raw_data.get("name") or plugin_id),
            version=manifest.version if manifest else str(raw_data.get("version") or "0.0.0"),
            schema_version=manifest.schema_version if manifest else str(raw_data.get("schema_version") or "unknown"),
            author=manifest.author if manifest else str(raw_data.get("author") or "nieznany"),
            description=manifest.description if manifest else str(raw_data.get("description") or "Niepoprawny manifest pluginu."),
            entrypoint=manifest.entrypoint if manifest else str(raw_data.get("entrypoint") or ""),
            category=(manifest.category or _CATEGORY_OF_OLD_PLUGINS.get(manifest.id)) if manifest else None,
            icon=manifest.icon if manifest else None,
            has_config=manifest is not None and plugin_id in CONFIG_MODELS,
            risk_level=manifest.risk_level if manifest else str(raw_data.get("risk_level") or "R4"),
            capabilities=list(manifest.capabilities) if manifest else [],
            permissions=manifest.permissions if manifest else PluginPermissions(),
            tools=tools_summary,
            status=status,
            accepted=accepted,
            enabled=enabled,
            sha256=sha256,
            accepted_sha256=accepted_sha256,
            tampered=tampered,
            validation=validation,
            test_report=test_report,
            last_error=last_error,
        )
        if tampered:
            self._save_persisted_state(record)
        return manifest, record

    def refresh(self) -> dict[str, Any]:
        """Rescan plugins_dir, detect tampering, and return the current plugin list."""
        with self._lock:
            discovered_ids: set[str] = set()
            if self._plugins_dir.is_dir():
                for child in sorted(self._plugins_dir.iterdir()):
                    if not child.is_dir() or child.name.startswith(".") or child.name == "__pycache__":
                        continue
                    manifest, record = self._build_record_from_dir(child)
                    discovered_ids.add(record.id)
                    self._dirs[record.id] = child
                    self._manifests[record.id] = manifest
                    self._records[record.id] = record

            # Unregister tools for any removed plugin directories.
            for removed_id in list(self._records.keys()):
                if removed_id not in discovered_ids:
                    self._unregister_plugin_tools_locked(removed_id)
                    self._records.pop(removed_id, None)
                    self._dirs.pop(removed_id, None)
                    self._manifests.pop(removed_id, None)

            return self.list_plugins_payload()

    def list_plugins_payload(self) -> dict[str, Any]:
        with self._lock:
            ordered = [self._records[k].model_dump() for k in sorted(self._records.keys())]
            return {
                "plugins": ordered,
                "isolation_notice": ISOLATION_NOTICE,
            }

    def is_enabled(self, plugin_id: str) -> bool:
        record = self._records.get(plugin_id)
        return record is not None and record.enabled

    def get_counts(self) -> tuple[int, int]:
        """Return (discovered_count, enabled_count) for environment diagnostics."""
        with self._lock:
            total = len(self._records)
            enabled = sum(1 for r in self._records.values() if r.enabled)
            return total, enabled

    def _require_plugin_dir_locked(self, plugin_id: str) -> Path:
        if plugin_id not in self._dirs:
            self.refresh()
        pdir = self._dirs.get(plugin_id)
        if pdir is None or not pdir.is_dir():
            raise PluginNotFoundError(f"Nie znaleziono pluginu '{plugin_id}'.")
        return pdir

    def validate_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Run static manifest & AST security validation on a plugin."""
        with self._lock:
            pdir = self._require_plugin_dir_locked(plugin_id)
            manifest, report = validate_plugin_directory(pdir)
            self._manifests[plugin_id] = manifest
            _, base_record = self._build_record_from_dir(pdir)

            if report.passed and manifest is not None:
                new_status: PluginStatus = (
                    "enabled"
                    if base_record.enabled and base_record.accepted_sha256 == report.sha256
                    else ("accepted" if base_record.accepted and base_record.accepted_sha256 == report.sha256 else "validated")
                )
                updated = base_record.model_copy(
                    update={
                        "status": new_status,
                        "sha256": report.sha256,
                        "tampered": False,
                        "validation": report,
                        "last_error": None,
                    }
                )
            else:
                self._unregister_plugin_tools_locked(plugin_id)
                first_msg = report.issues[0].message if report.issues else "Walidacja statyczna nie powiodła się."
                updated = base_record.model_copy(
                    update={
                        "status": "rejected",
                        "accepted": False,
                        "enabled": False,
                        "sha256": report.sha256,
                        "validation": report,
                        "test_report": None,
                        "last_error": first_msg,
                    }
                )

            self._records[plugin_id] = updated
            self._save_persisted_state(updated)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=updated.risk_level,
                decision="plugin_validated" if report.passed else "plugin_validation_rejected",
                reason=(
                    f"Walidacja statyczna pluginu '{plugin_id}' zakończona sukcesem."
                    if report.passed
                    else f"Walidacja statyczna pluginu '{plugin_id}' odrzucona: {updated.last_error}"
                ),
            )
            return updated.model_dump()

    def test_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Run isolated subprocess tests ONLY after static validation has passed for the current SHA-256."""
        with self._lock:
            pdir = self._require_plugin_dir_locked(plugin_id)
            current_sha = compute_plugin_sha256(pdir)
            rec = self._records.get(plugin_id)
            manifest = self._manifests.get(plugin_id)

            if (
                rec is None
                or rec.validation is None
                or not rec.validation.passed
                or rec.validation.sha256 != current_sha
                or manifest is None
            ):
                raise PluginPolicyError(
                    "Przed uruchomieniem testów izolowanych plugin musi przejść aktualną walidację statyczną."
                )

            report = run_isolated_tests(pdir, manifest, current_sha)
            if report.passed:
                new_status: PluginStatus = (
                    "enabled"
                    if rec.enabled and rec.accepted_sha256 == current_sha
                    else ("accepted" if rec.accepted and rec.accepted_sha256 == current_sha else "tested")
                )
                updated = rec.model_copy(
                    update={
                        "status": new_status,
                        "test_report": report,
                        "last_error": None,
                    }
                )
            else:
                self._unregister_plugin_tools_locked(plugin_id)
                failed_chk = next((c for c in report.checks if not c.passed), None)
                err_msg = failed_chk.details if failed_chk else "Testy izolowane pluginu nie powiodły się."
                updated = rec.model_copy(
                    update={
                        "status": "rejected",
                        "accepted": False,
                        "enabled": False,
                        "test_report": report,
                        "last_error": err_msg,
                    }
                )

            self._records[plugin_id] = updated
            self._save_persisted_state(updated)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=updated.risk_level,
                decision="plugin_tested" if report.passed else "plugin_test_failed",
                reason=(
                    f"Testy izolowane pluginu '{plugin_id}' przeszły ({len(report.checks)} sprawdzeń)."
                    if report.passed
                    else f"Testy izolowane pluginu '{plugin_id}' nie powiodły się: {updated.last_error}"
                ),
            )
            return updated.model_dump()

    def accept_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Explicit user acceptance requiring passing static validation AND isolated tests for current SHA-256."""
        with self._lock:
            pdir = self._require_plugin_dir_locked(plugin_id)
            current_sha = compute_plugin_sha256(pdir)
            rec = self._records.get(plugin_id)
            manifest = self._manifests.get(plugin_id)

            if (
                rec is None
                or manifest is None
                or rec.validation is None
                or not rec.validation.passed
                or rec.validation.sha256 != current_sha
            ):
                raise PluginPolicyError(
                    "Nie można zaakceptować pluginu bez pozytywnej, aktualnej walidacji statycznej."
                )

            if (
                rec.test_report is None
                or not rec.test_report.passed
                or rec.test_report.sha256 != current_sha
            ):
                raise PluginPolicyError(
                    "Nie można zaakceptować pluginu bez pozytywnych, aktualnych testów izolowanych."
                )

            updated = rec.model_copy(
                update={
                    "status": "enabled" if rec.enabled else "accepted",
                    "accepted": True,
                    "accepted_sha256": current_sha,
                    "tampered": False,
                    "sha256": current_sha,
                    "last_error": None,
                }
            )
            self._records[plugin_id] = updated
            self._save_persisted_state(updated)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=updated.risk_level,
                decision="plugin_accepted",
                reason=f"Użytkownik zaakceptował plugin '{plugin_id}' (sha256={current_sha[:12]}).",
            )
            return updated.model_dump()

    def enable_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Activate an explicitly accepted plugin and register its tools in ToolRegistry."""
        with self._lock:
            pdir = self._require_plugin_dir_locked(plugin_id)
            current_sha = compute_plugin_sha256(pdir)
            rec = self._records.get(plugin_id)
            manifest = self._manifests.get(plugin_id)

            if rec is None or manifest is None or not rec.accepted or rec.accepted_sha256 != current_sha:
                if rec is not None and rec.accepted_sha256 and rec.accepted_sha256 != current_sha:
                    # Detect tampering right before enable!
                    self._unregister_plugin_tools_locked(plugin_id)
                    tampered_rec = rec.model_copy(
                        update={
                            "status": "tampered",
                            "accepted": False,
                            "enabled": False,
                            "tampered": True,
                            "sha256": current_sha,
                            "last_error": "Wykryto zmianę plików pluginu po akceptacji (niezgodny SHA-256).",
                        }
                    )
                    self._records[plugin_id] = tampered_rec
                    self._save_persisted_state(tampered_rec)
                    self._record_security_event(
                        plugin_id=plugin_id,
                        risk_level=rec.risk_level,
                        decision="blocked_tampered",
                        reason="Zablokowano włączenie zmodyfikowanego pluginu (niezgodny SHA-256).",
                    )
                raise PluginPolicyError(
                    "Aby włączyć plugin, musi on przejść walidację statyczną, testy izolowane oraz jawną akceptację użytkownika dla aktualnej wersji plików."
                )

            self._register_plugin_tools_locked(plugin_id, pdir, manifest)
            updated = rec.model_copy(
                update={
                    "status": "enabled",
                    "enabled": True,
                    "sha256": current_sha,
                    "last_error": None,
                }
            )
            self._records[plugin_id] = updated
            self._save_persisted_state(updated)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=updated.risk_level,
                decision="plugin_enabled",
                reason=f"Włączono plugin '{plugin_id}' i zarejestrowano {len(manifest.tools)} narzędzi w Tool Registry.",
            )
            return updated.model_dump()

    def disable_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Disable a plugin and immediately unregister its tools from ToolRegistry."""
        with self._lock:
            pdir = self._require_plugin_dir_locked(plugin_id)
            current_sha = compute_plugin_sha256(pdir)
            rec = self._records[plugin_id]
            self._unregister_plugin_tools_locked(plugin_id)
            still_accepted = rec.accepted and rec.accepted_sha256 == current_sha
            next_status: PluginStatus = "accepted" if still_accepted else ("tampered" if rec.tampered else "disabled")
            updated = rec.model_copy(
                update={
                    "status": next_status,
                    "enabled": False,
                }
            )
            self._records[plugin_id] = updated
            self._save_persisted_state(updated)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=updated.risk_level,
                decision="plugin_disabled",
                reason=f"Wyłączono plugin '{plugin_id}' i wyrejestrowano jego narzędzia.",
            )
            return updated.model_dump()

    def revoke_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Revoke user acceptance, disable plugin, clear cached reports, and unregister tools."""
        with self._lock:
            self._require_plugin_dir_locked(plugin_id)
            rec = self._records[plugin_id]
            self._unregister_plugin_tools_locked(plugin_id)
            updated = rec.model_copy(
                update={
                    "status": "disabled",
                    "accepted": False,
                    "enabled": False,
                    "accepted_sha256": None,
                    "tampered": False,
                    "validation": None,
                    "test_report": None,
                    "last_error": None,
                }
            )
            self._records[plugin_id] = updated
            self._save_persisted_state(updated)
            self._record_security_event(
                plugin_id=plugin_id,
                risk_level=updated.risk_level,
                decision="plugin_revoked",
                reason=f"Cofnięto akceptację pluginu '{plugin_id}' i usunięto jego narzędzia z Tool Registry.",
            )
            return updated.model_dump()
