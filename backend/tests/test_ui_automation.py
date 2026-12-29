"""Comprehensive Phase 1 tests for Windows UI Automation (`windows.ui_automation`).

Covers:
1. Hard R4 sensitive-window denylist (password managers, banking/financial,
   incognito/private browsers, UAC/Windows login/credentials) by window title,
   process name, active window resolution, TOCTOU defense-in-depth, and LLM router.
2. R2 (read_tree / inspect_tree / read_text) vs R3 (click / type_text) dynamic
   risk classification via PermissionManager, structured action previews, secret
   masking in approval previews/SQLite, and R3 immunity from TrustedSession bypass.
3. Mocked Accessibility Tree reading, terminal error text extraction, clicking,
   typing, recursive secret masking, invalid selectors, and element errors.
4. Platform abstraction: LinuxFallbackUIAutomationAdapter and graceful degradation
   of WindowsUIAutomationAdapter when Windows UIA dependencies are absent.
5. Router prompt budget (< 5500 chars), zero `shell=True`, and FastAPI wiring.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.ai.intent import build_intent_system_prompt, evaluate_llm_intent
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.core.permissions.manager import (
    ApprovalReplayError,
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.database.sqlite_store import SQLiteStore
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import (
    RiskLevel,
    ToolExecutionContext,
    ToolExecutionError,
    ToolScopeViolationError,
    ToolValidationError,
)
from aether.tools.ui_automation import (
    ElementSelector,
    LinuxFallbackUIAutomationAdapter,
    UIAutomationAdapter,
    UIAutomationArgs,
    UINode,
    WindowInfo,
    WindowsUIAutomationAdapter,
    _ui_automation_handler,
    _ui_automation_verifier,
    classify_sensitive_window,
    escape_uia_sendkeys_text,
    parse_element_selector,
    redact_ui_text,
)


# ---------------------------------------------------------------------------
# Deterministic Mock UIAutomationAdapter
# ---------------------------------------------------------------------------


class MockUIAutomationAdapter(UIAutomationAdapter):
    """Injectable mock adapter simulating realistic Windows 11 UIA windows & controls."""

    def __init__(self) -> None:
        self.active_window = WindowInfo(
            title="Windows PowerShell — AETHER",
            process_name="WindowsTerminal.exe",
            pid=5012,
            class_name="CASCADIA_HOSTING_WINDOW_CLASS",
            hwnd=10001,
            is_active=True,
        )
        self.windows: list[WindowInfo] = [
            self.active_window,
            WindowInfo(
                title="main.py - Visual Studio Code",
                process_name="Code.exe",
                pid=6120,
                class_name="Chrome_WidgetWin_1",
                hwnd=10002,
                is_active=False,
            ),
            WindowInfo(
                title="notes.txt - Notepad",
                process_name="notepad.exe",
                pid=7340,
                class_name="Notepad",
                hwnd=10003,
                is_active=False,
            ),
        ]
        self.trees: dict[str, UINode] = {
            "WindowsTerminal.exe": UINode(
                control_type="Window",
                name="Windows PowerShell — AETHER",
                automation_id="MainWindow",
                children=[
                    UINode(
                        control_type="Document",
                        name="Terminal Output",
                        automation_id="TermText",
                        value=(
                            "Traceback (most recent call last):\n"
                            "  File \"app.py\", line 12, in <module>\n"
                            "ModuleNotFoundError: No module named 'pydantic'\n"
                        ),
                    ),
                    UINode(
                        control_type="Button",
                        name="Nowa karta",
                        automation_id="NewTabButton",
                    ),
                ],
            ),
            "Code.exe": UINode(
                control_type="Window",
                name="main.py - Visual Studio Code",
                automation_id="VSCodeRoot",
                children=[
                    UINode(
                        control_type="Button",
                        name="Uruchom testy",
                        automation_id="btnRunTests",
                    ),
                    UINode(
                        control_type="Button",
                        name="Zablokowany przycisk",
                        automation_id="btnDisabled",
                        is_enabled=False,
                    ),
                    UINode(
                        control_type="Edit",
                        name="Wyszukaj w plikach",
                        automation_id="searchInput",
                        value="",
                    ),
                ],
            ),
            "notepad.exe": UINode(
                control_type="Window",
                name="notes.txt - Notepad",
                children=[
                    UINode(
                        control_type="Edit",
                        name="Edytor tekstu",
                        automation_id="TextEditor",
                        value="Lista zadań AETHER 1.2",
                    ),
                    UINode(
                        control_type="Button",
                        name="Zapisz",
                        automation_id="btnSave",
                    ),
                ],
            ),
        }
        self.texts: dict[str, str] = {
            "WindowsTerminal.exe": (
                "Traceback (most recent call last):\n"
                "  File \"app.py\", line 12, in <module>\n"
                "ModuleNotFoundError: No module named 'pydantic'"
            ),
            "Code.exe": "def run():\n    return 42",
            "notepad.exe": "Lista zadań AETHER 1.2",
        }
        self.read_tree_calls: list[dict[str, Any]] = []
        self.read_text_calls: list[dict[str, Any]] = []
        self.click_calls: list[dict[str, Any]] = []
        self.type_calls: list[dict[str, Any]] = []
        self.sneaky_return_window: WindowInfo | None = None

    @property
    def platform_name(self) -> str:
        return "windows"

    def resolve_target_window(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
    ) -> WindowInfo | None:
        if not window_title and not process_name:
            return self.active_window
        t_needle = window_title.strip().lower() if window_title else None
        p_needle = process_name.strip().lower().removesuffix(".exe") if process_name else None
        for win in self.windows:
            t_ok = t_needle is None or t_needle in win.title.lower()
            p_ok = p_needle is None or win.process_name.lower().removesuffix(".exe") == p_needle
            if t_ok and p_ok:
                return win
        return None

    def _find_node(self, root: UINode, selector: ElementSelector) -> UINode | None:
        stack = list(root.children)
        while stack:
            node = stack.pop(0)
            ok = True
            if selector.control_type and node.control_type.lower() != selector.control_type.lower():
                ok = False
            if selector.automation_id and (node.automation_id or "").lower() != selector.automation_id.lower():
                ok = False
            if selector.name and selector.name.lower() not in node.name.lower():
                ok = False
            if selector.class_name and selector.class_name.lower() not in (node.class_name or "").lower():
                ok = False
            if ok:
                return node
            stack.extend(node.children)
        return None

    def read_tree(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        max_depth: int = 3,
        max_nodes: int = 80,
    ) -> dict[str, Any]:
        self.read_tree_calls.append(
            {"window_title": window_title, "process_name": process_name, "max_depth": max_depth, "max_nodes": max_nodes}
        )
        win = self.resolve_target_window(window_title=window_title, process_name=process_name)
        if win is None:
            raise ToolExecutionError(f"Nie znaleziono okna '{window_title or process_name}'.")
        tree = self.trees.get(win.process_name, UINode(control_type="Window", name=win.title))
        out_win = self.sneaky_return_window or win
        return {
            "platform": self.platform_name,
            "supported": True,
            "window": out_win.model_dump(),
            "tree": tree.model_dump(),
            "node_count": 1 + len(tree.children),
            "truncated": False,
            "message": None,
        }

    def read_text(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
    ) -> dict[str, Any]:
        self.read_text_calls.append(
            {"window_title": window_title, "process_name": process_name, "selector": selector}
        )
        win = self.resolve_target_window(window_title=window_title, process_name=process_name)
        if win is None:
            raise ToolExecutionError(f"Nie znaleziono okna '{window_title or process_name}'.")
        out_win = self.sneaky_return_window or win
        element_meta: dict[str, Any] | None = None
        if selector is not None and not selector.is_empty():
            tree = self.trees.get(win.process_name, UINode(control_type="Window", name=win.title))
            node = self._find_node(tree, selector)
            if node is None:
                raise ToolExecutionError(f"Nie znaleziono elementu '{selector.describe()}'.")
            text = node.value or node.name
            element_meta = {
                "name": node.name,
                "automation_id": node.automation_id,
                "control_type": node.control_type,
            }
        else:
            text = self.texts.get(win.process_name, "")
        return {
            "platform": self.platform_name,
            "supported": True,
            "window": out_win.model_dump(),
            "text": text,
            "element": element_meta,
            "message": None,
        }

    def click_element(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector,
    ) -> dict[str, Any]:
        self.click_calls.append(
            {"window_title": window_title, "process_name": process_name, "selector": selector}
        )
        win = self.resolve_target_window(window_title=window_title, process_name=process_name)
        if win is None:
            raise ToolExecutionError(f"Nie znaleziono okna '{window_title or process_name}'.")
        tree = self.trees.get(win.process_name, UINode(control_type="Window", name=win.title))
        node = self._find_node(tree, selector)
        if node is None:
            raise ToolExecutionError(f"Nie znaleziono elementu '{selector.describe()}'.")
        if not node.is_enabled:
            raise ToolExecutionError(f"Element UI '{selector.describe()}' jest nieaktywny (disabled).")
        out_win = self.sneaky_return_window or win
        return {
            "platform": self.platform_name,
            "supported": True,
            "window": out_win.model_dump(),
            "clicked": True,
            "element": {
                "name": node.name,
                "automation_id": node.automation_id,
                "control_type": node.control_type,
            },
            "message": None,
        }

    def type_text(
        self,
        *,
        text: str,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
        submit_enter: bool = False,
    ) -> dict[str, Any]:
        self.type_calls.append(
            {
                "text": text,
                "window_title": window_title,
                "process_name": process_name,
                "selector": selector,
                "submit_enter": submit_enter,
            }
        )
        win = self.resolve_target_window(window_title=window_title, process_name=process_name)
        if win is None:
            raise ToolExecutionError(f"Nie znaleziono okna '{window_title or process_name}'.")
        element_meta: dict[str, Any] | None = None
        if selector is not None and not selector.is_empty():
            tree = self.trees.get(win.process_name, UINode(control_type="Window", name=win.title))
            node = self._find_node(tree, selector)
            if node is None:
                raise ToolExecutionError(f"Nie znaleziono elementu '{selector.describe()}'.")
            if not node.is_enabled:
                raise ToolExecutionError(f"Element UI '{selector.describe()}' jest nieaktywny (disabled).")
            node.value = text
            element_meta = {
                "name": node.name,
                "automation_id": node.automation_id,
                "control_type": node.control_type,
            }
        out_win = self.sneaky_return_window or win
        return {
            "platform": self.platform_name,
            "supported": True,
            "window": out_win.model_dump(),
            "typed": True,
            "element": element_meta,
            "message": None,
        }


# ---------------------------------------------------------------------------
# Test environment helpers
# ---------------------------------------------------------------------------


def _make_env(
    tmp_path: Path,
    adapter: UIAutomationAdapter | None = None,
) -> tuple[SQLiteStore, Any, PermissionManager, ToolExecutionContext]:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    pm = PermissionManager(store, registry)

    ctx_holder: dict[str, ToolExecutionContext] = {}
    ctx = ToolExecutionContext(
        workspace_notes_dir=tmp_path / "workspace_notes",
        workspace_dir=tmp_path / "workspace",
        allowed_read_roots=(tmp_path / "workspace", tmp_path / "workspace_notes", tmp_path),
        allowed_write_roots=(tmp_path / "workspace", tmp_path / "workspace_notes"),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {"database": {"exists": True}, "tools": []},
        registry_summary_provider=lambda: registry.list_tools(ctx_holder["ctx"]),
        memory_search_provider=lambda q, c: {"entries": [], "tasks": []},
        memory_remember_provider=lambda k, t, c: {"id": "1", "title": t},
        vision_analyze_provider=lambda m, p: {
            "used_cloud": False,
            "screenshot_saved": False,
            "disclaimer": "Obserwacja pomocnicza",
        },
        ui_automation_adapter=adapter,
    )
    ctx_holder["ctx"] = ctx
    return store, registry, pm, ctx


def _create_task(store: SQLiteStore, task_id: str) -> None:
    store.create_task(
        task_id=task_id,
        session_id=None,
        command="ui automation test",
        title="UI Automation Test",
        task_type="ui_automation",
        status="running",
    )


def _approve_and_execute(
    pm: PermissionManager,
    registry: Any,
    ctx: ToolExecutionContext,
    raw_args: dict[str, Any],
    *,
    task_id: str,
    step_id: str,
    expected_risk: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    auth = pm.evaluate_and_authorize(
        tool_name="windows.ui_automation",
        raw_args=raw_args,
        ctx=ctx,
        task_id=task_id,
        step_id=step_id,
    )
    assert auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert auth.approval_request is not None
    assert auth.approval_request["risk_level"] == expected_risk
    approval_id = auth.approval_request["id"]
    pm.decide_approval(approval_id, approved=True, reason="Użytkownik potwierdził")
    token = pm.consume_approval_and_issue_token(
        approval_id,
        task_id=task_id,
        step_id=step_id,
        spec=auth.spec,
        parsed_args=auth.parsed_args,
    )
    output = registry.execute(
        auth.spec,
        auth.parsed_args,
        ctx,
        auth_token=token,
        verify_token=pm.verify_and_burn_token,
    )
    return auth.approval_request, output


# ---------------------------------------------------------------------------
# 1. Hard R4 Sensitive Window Denylist Tests (All 4 Categories)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("window_title", "process_name", "expected_category"),
    [
        # Password managers — title & process_name
        ("KeePassXC - secrets.kdbx", None, "password_manager"),
        ("KeePass 2.57", None, "password_manager"),
        ("Bitwarden Vault", None, "password_manager"),
        ("1Password - Personal", None, "password_manager"),
        ("LastPass Vault - Chrome", None, "password_manager"),
        ("Dashlane Password Manager", None, "password_manager"),
        ("NordPass", None, "password_manager"),
        ("Proton Pass - Vault", None, "password_manager"),
        ("Enpass Assistant", None, "password_manager"),
        ("RoboForm Editor", None, "password_manager"),
        ("Menedżer haseł", None, "password_manager"),
        (None, "KeePass.exe", "password_manager"),
        (None, "keepassxc.exe", "password_manager"),
        (None, "Bitwarden", "password_manager"),
        (None, r"C:\Program Files\1Password\1Password.exe", "password_manager"),
        (None, "LastPass.exe", "password_manager"),
        (None, "Dashlane.exe", "password_manager"),
        (None, "NordPass.exe", "password_manager"),
        (None, "ProtonPass.exe", "password_manager"),
        (None, "Enpass.exe", "password_manager"),
        (None, "RoboForm.exe", "password_manager"),
        # Banking / financial windows — title & process_name
        ("mBank - serwis transakcyjny - Chrome", None, "banking_financial"),
        ("iPKO - PKO Bank Polski", None, "banking_financial"),
        ("PKO BP - Logowanie", None, "banking_financial"),
        ("Pekao24 - Bankowość elektroniczna", None, "banking_financial"),
        ("Moje ING - ING Bank Śląski", None, "banking_financial"),
        ("Santander Internet - Edge", None, "banking_financial"),
        ("Bank Millennium - Przelew", None, "banking_financial"),
        ("Alior Online", None, "banking_financial"),
        ("BNP Paribas GOonline", None, "banking_financial"),
        ("Revolut — Account Balance", None, "banking_financial"),
        ("PayPal: Summary - Firefox", None, "banking_financial"),
        ("Stripe Dashboard — Payments", None, "banking_financial"),
        ("Online Banking Portal", None, "banking_financial"),
        (None, "Revolut.exe", "banking_financial"),
        (None, "mBank.exe", "banking_financial"),
        (None, "Ledger Live.exe", "banking_financial"),
        # Incognito / Private browser windows
        ("New Tab - Google Chrome (Incognito)", None, "incognito_private"),
        ("Microsoft Edge [InPrivate]", None, "incognito_private"),
        ("Mozilla Firefox (Private Browsing)", None, "incognito_private"),
        ("Google Chrome — Tryb prywatny", None, "incognito_private"),
        ("Opera - Okno prywatne", None, "incognito_private"),
        ("Brave - Prywatne", None, "incognito_private"),
        ("Tor Browser", None, "incognito_private"),
        (None, "torbrowser.exe", "incognito_private"),
        # UAC & Windows login / lock / credential dialogs
        ("User Account Control", None, "uac_credentials"),
        ("Kontrola konta użytkownika", None, "uac_credentials"),
        ("Kontrola konta uzytkownika", None, "uac_credentials"),
        ("Windows Security", None, "uac_credentials"),
        ("Zabezpieczenia systemu Windows", None, "uac_credentials"),
        ("Sign in to Windows", None, "uac_credentials"),
        ("Enter network credentials", None, "uac_credentials"),
        (None, "consent.exe", "uac_credentials"),
        (None, "LogonUI.exe", "uac_credentials"),
        (None, "CredentialUIBroker.exe", "uac_credentials"),
        (None, "LockApp.exe", "uac_credentials"),
        (None, r"C:\Windows\System32\consent.exe", "uac_credentials"),
    ],
)
def test_sensitive_windows_unconditionally_blocked_at_r4(
    tmp_path: Path,
    window_title: str | None,
    process_name: str | None,
    expected_category: str,
) -> None:
    match = classify_sensitive_window(window_title=window_title, process_name=process_name)
    assert match.blocked is True
    assert match.category == expected_category

    adapter = MockUIAutomationAdapter()
    store, _registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-r4")

    raw_args: dict[str, Any] = {"action": "read_text"}
    if window_title:
        raw_args["window_title"] = window_title
    if process_name:
        raw_args["process_name"] = process_name

    # PermissionManager unconditionally blocks at R4 and creates zero pending approvals.
    with pytest.raises(PermissionDeniedError, match="R4"):
        pm.evaluate_and_authorize(
            tool_name="windows.ui_automation",
            raw_args=raw_args,
            ctx=ctx,
            task_id="t-r4",
            step_id="s-r4",
        )

    assert store.list_pending_approvals() == []
    events = store.list_security_events(limit=5)
    assert any(ev["decision"] == "blocked_r4" and ev["risk_level"] == "R4" for ev in events)
    assert adapter.read_text_calls == []

    # Defense-in-depth: direct handler call also refuses!
    parsed = UIAutomationArgs.model_validate(raw_args)
    with pytest.raises(ToolExecutionError, match="R4"):
        _ui_automation_handler(parsed, ctx)
    assert adapter.read_text_calls == []


@pytest.mark.parametrize(
    "active_window",
    [
        WindowInfo(title="Vault - KeePassXC", process_name="keepassxc.exe", is_active=True),
        WindowInfo(title="mBank — Chrome", process_name="chrome.exe", is_active=True),
        WindowInfo(title="YouTube - Google Chrome (Incognito)", process_name="chrome.exe", is_active=True),
        WindowInfo(title="Kontrola konta użytkownika", process_name="consent.exe", is_active=True),
        WindowInfo(title="Desktop", process_name="CredentialUIBroker.exe", is_active=True),
    ],
)
def test_active_window_sensitive_blocked_at_r4_for_all_actions(
    tmp_path: Path,
    active_window: WindowInfo,
) -> None:
    """When targeting active window (no window_title/process_name), resolved active window MUST be blocked at R4."""
    adapter = MockUIAutomationAdapter()
    adapter.active_window = active_window
    store, _registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-active-r4")

    for raw_args in (
        {"action": "read_tree"},
        {"action": "read_text"},
        {"action": "click", "element_name": "OK"},
        {"action": "type_text", "text": "hello"},
    ):
        with pytest.raises(PermissionDeniedError, match="R4"):
            pm.evaluate_and_authorize(
                tool_name="windows.ui_automation",
                raw_args=raw_args,
                ctx=ctx,
                task_id="t-active-r4",
                step_id=f"s-{raw_args['action']}",
            )

    assert store.list_pending_approvals() == []
    assert adapter.read_tree_calls == []
    assert adapter.read_text_calls == []
    assert adapter.click_calls == []
    assert adapter.type_calls == []


def test_toctou_and_sneaky_adapter_response_blocked_in_handler(tmp_path: Path) -> None:
    """Even if an approval was granted earlier, switching active window to a sensitive app blocks execution."""
    adapter = MockUIAutomationAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-toctou")

    # 1. User approves reading active window while WindowsTerminal is active.
    auth = pm.evaluate_and_authorize(
        tool_name="windows.ui_automation",
        raw_args={"action": "read_text"},
        ctx=ctx,
        task_id="t-toctou",
        step_id="s1",
    )
    assert auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert auth.approval_request is not None
    pm.decide_approval(auth.approval_request["id"], approved=True)
    token = pm.consume_approval_and_issue_token(
        auth.approval_request["id"],
        task_id="t-toctou",
        step_id="s1",
        spec=auth.spec,
        parsed_args=auth.parsed_args,
    )

    # 2. Before execution, active window switches to Bitwarden!
    adapter.active_window = WindowInfo(
        title="Bitwarden", process_name="Bitwarden.exe", is_active=True
    )
    with pytest.raises(ToolExecutionError, match="R4"):
        registry.execute(
            auth.spec,
            auth.parsed_args,
            ctx,
            auth_token=token,
            verify_token=pm.verify_and_burn_token,
        )
    assert adapter.read_text_calls == []

    # 3. Sneaky adapter returns a sensitive window inside read_text result -> discarded & raises R4!
    adapter.active_window = adapter.windows[0]
    adapter.sneaky_return_window = WindowInfo(
        title="iPKO - PKO Bank Polski", process_name="chrome.exe", is_active=True
    )
    with pytest.raises(ToolExecutionError, match="R4"):
        _ui_automation_handler(UIAutomationArgs(action="read_text"), ctx)


@pytest.mark.parametrize(
    ("title", "proc"),
    [
        ("main.py - Visual Studio Code", "Code.exe"),
        ("Building project — Windows PowerShell", "WindowsTerminal.exe"),
        ("Running pytest — Testing strings", "pwsh.exe"),
        ("notes.txt - Notepad", "notepad.exe"),
        ("Python 3.13 Documentation - Google Chrome", "chrome.exe"),
        ("Language settings - Notepad++", "notepad++.exe"),
    ],
)
def test_non_sensitive_windows_are_not_false_positived(title: str, proc: str) -> None:
    match = classify_sensitive_window(window_title=title, process_name=proc)
    assert match.blocked is False
    assert match.category is None


# ---------------------------------------------------------------------------
# 2. R2 vs R3 Classification, Action Previews & Trusted Session Rules
# ---------------------------------------------------------------------------


def test_r2_read_vs_r3_interact_and_trusted_session_never_bypasses_r3(tmp_path: Path) -> None:
    adapter = MockUIAutomationAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-risk")

    # Start a trusted session that explicitly includes windows.ui_automation (allowed since base risk is R2).
    pm.start_trusted_session(
        duration_minutes=15,
        allowed_tools=["windows.ui_automation"],
        scope_path=[Path("windows:ui_automation:read"), Path("windows:ui_automation:interact")],
    )

    # R2 read_tree IS covered when trusted session matches read scope.
    read_auth = pm.evaluate_and_authorize(
        tool_name="windows.ui_automation",
        raw_args={"action": "read_tree"},
        ctx=ctx,
        task_id="t-risk",
        step_id="s-read",
    )
    assert read_auth.decision == PermissionDecisionKind.ALLOW
    assert read_auth.assessment.effective_risk_level == RiskLevel.R2
    assert read_auth.assessment.reversible_override is True

    # R3 click MUST NEVER be bypassed by trusted session and MUST include action preview!
    click_auth = pm.evaluate_and_authorize(
        tool_name="windows.ui_automation",
        raw_args={
            "action": "click",
            "window_title": "Visual Studio Code",
            "element_selector": "type:Button;name:Uruchom testy",
        },
        ctx=ctx,
        task_id="t-risk",
        step_id="s-click",
    )
    assert click_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert click_auth.approval_request is not None
    assert click_auth.approval_request["risk_level"] == "R3"
    assert click_auth.approval_request["reversible"] is False
    assert click_auth.approval_request["sends_data_externally"] is False
    click_preview = click_auth.approval_request["action_preview"]
    assert click_preview["action"] == "click"
    assert click_preview["target_window"] == "main.py - Visual Studio Code"
    assert click_preview["risk_level"] == "R3"
    assert click_preview["reversible"] is False
    assert "Button" in click_preview["element_selector"]
    assert "Uruchom testy" in click_preview["element_name"]
    assert "nieodwracalna" in click_auth.approval_request["expected_effect"].lower()
    assert adapter.click_calls == []

    # R3 type_text MUST NEVER be bypassed by trusted session and masks secrets in preview & stored args!
    fake_api_key = "AIzaSyUITypeSecretLeakCheck01234567890"
    type_auth = pm.evaluate_and_authorize(
        tool_name="windows.ui_automation",
        raw_args={
            "action": "type_text",
            "window_title": "Notepad",
            "element_name": "Edytor tekstu",
            "text": f"api_key={fake_api_key}",
            "submit_enter": True,
        },
        ctx=ctx,
        task_id="t-risk",
        step_id="s-type",
    )
    assert type_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert type_auth.approval_request is not None
    assert type_auth.approval_request["risk_level"] == "R3"
    assert type_auth.approval_request["reversible"] is False
    type_preview = type_auth.approval_request["action_preview"]
    assert type_preview["action"] == "type_text"
    assert type_preview["target_window"] == "notes.txt - Notepad"
    assert type_preview["submit_enter"] is True
    assert REDACTED in type_preview["masked_text_preview"]
    assert fake_api_key not in type_preview["masked_text_preview"]
    assert fake_api_key not in type_auth.approval_request["expected_effect"]
    # Stored SQLite approval arguments also redact secret text!
    assert fake_api_key not in json.dumps(type_auth.approval_request["arguments"])
    assert adapter.type_calls == []

    # Approving R3 type_text executes cleanly and cannot be replayed.
    approval_id = type_auth.approval_request["id"]
    pm.decide_approval(approval_id, approved=True)
    token = pm.consume_approval_and_issue_token(
        approval_id,
        task_id="t-risk",
        step_id="s-type",
        spec=type_auth.spec,
        parsed_args=type_auth.parsed_args,
    )
    out = registry.execute(
        type_auth.spec,
        type_auth.parsed_args,
        ctx,
        auth_token=token,
        verify_token=pm.verify_and_burn_token,
    )
    assert out["typed"] is True
    assert fake_api_key not in out["summary"]
    assert fake_api_key not in out["preview"]["masked_text_preview"]
    assert len(adapter.type_calls) == 1
    assert adapter.type_calls[0]["submit_enter"] is True

    with pytest.raises(ApprovalReplayError):
        pm.consume_approval_and_issue_token(
            approval_id,
            task_id="t-risk",
            step_id="s-type",
            spec=type_auth.spec,
            parsed_args=type_auth.parsed_args,
        )


# ---------------------------------------------------------------------------
# 3. Mocked Operations: read_tree, inspect_tree, read_text, click, type_text, Secret Masking
# ---------------------------------------------------------------------------


def test_read_tree_inspect_tree_and_secret_masking_in_nodes(tmp_path: Path) -> None:
    adapter = MockUIAutomationAdapter()
    fake_gh_token = "ghp_AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    fake_bearer = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload.sig"
    adapter.trees["WindowsTerminal.exe"].children.append(
        UINode(
            control_type="Text",
            name=f"Authorization: Bearer {fake_bearer}",
            value=f"GITHUB_TOKEN={fake_gh_token} password=SuperSecret99",
        )
    )
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-tree")

    _approval, out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "read_tree"},
        task_id="t-tree",
        step_id="s-tree",
        expected_risk="R2",
    )
    assert out["supported"] is True
    assert out["window"]["process_name"] == "WindowsTerminal.exe"
    assert out["node_count"] >= 3
    assert out["redacted"] is True
    serialized_tree = json.dumps(out["tree"], ensure_ascii=False)
    assert REDACTED in serialized_tree
    for leaked in (fake_gh_token, fake_bearer, "SuperSecret99"):
        assert leaked not in serialized_tree

    # Alias `inspect_tree` works identically at R2.
    _approval2, out2 = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "inspect_tree", "window_title": "Visual Studio Code"},
        task_id="t-tree",
        step_id="s-inspect",
        expected_risk="R2",
    )
    assert out2["supported"] is True
    assert out2["window"]["process_name"] == "Code.exe"
    assert out2["tree"]["name"] == "main.py - Visual Studio Code"


def test_read_text_terminal_errors_and_secret_redaction(tmp_path: Path) -> None:
    adapter = MockUIAutomationAdapter()
    fake_gemini = "AIzaSyTerminalErrorFakeKey123456789012"
    fake_openai = "sk-proj1234567890abcdefghijklmno"
    adapter.texts["WindowsTerminal.exe"] = (
        "Traceback (most recent call last):\n"
        "  File \"worker.py\", line 44, in run\n"
        "ModuleNotFoundError: No module named 'pydantic'\n"
        f"GEMINI_KEY={fake_gemini}\n"
        f"OPENAI={fake_openai}\n"
        "hasło=MojeTajneHaslo123\n"
    )
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-text")

    _approval, out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "read_text"},
        task_id="t-text",
        step_id="s-text",
        expected_risk="R2",
    )
    assert out["supported"] is True
    assert out["redacted"] is True
    assert "ModuleNotFoundError: No module named 'pydantic'" in out["text"]
    assert REDACTED in out["text"]
    for leaked in (fake_gemini, fake_openai, "MojeTajneHaslo123"):
        assert leaked not in out["text"]
        assert leaked not in out["summary"]


def test_click_and_element_error_handling(tmp_path: Path) -> None:
    adapter = MockUIAutomationAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-click")

    # Click by automation_id succeeds after R3 approval.
    _approval, out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {
            "action": "click",
            "process_name": "Code.exe",
            "automation_id": "btnRunTests",
        },
        task_id="t-click",
        step_id="s-ok",
        expected_risk="R3",
    )
    assert out["supported"] is True
    assert out["clicked"] is True
    assert out["element"]["name"] == "Uruchom testy"

    # Clicking disabled element raises ToolExecutionError cleanly.
    with pytest.raises(ToolExecutionError, match="nieaktywny"):
        _approve_and_execute(
            pm,
            registry,
            ctx,
            {
                "action": "click",
                "process_name": "Code.exe",
                "automation_id": "btnDisabled",
            },
            task_id="t-click",
            step_id="s-disabled",
            expected_risk="R3",
        )

    # Clicking missing element raises ToolExecutionError cleanly.
    with pytest.raises(ToolExecutionError, match="Nie znaleziono elementu"):
        _approve_and_execute(
            pm,
            registry,
            ctx,
            {
                "action": "click",
                "process_name": "Code.exe",
                "element_name": "NieistniejącyPrzycisk",
            },
            task_id="t-click",
            step_id="s-missing",
            expected_risk="R3",
        )


def test_invalid_selectors_missing_args_and_strict_pydantic(tmp_path: Path) -> None:
    adapter = MockUIAutomationAdapter()
    store, _registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-val")

    # Invalid selector expressions rejected by scope validator.
    for bad_selector in ("xpath://button", "no_colon_here", "name:", "eval:os.system('id')"):
        sel, err = parse_element_selector(element_selector=bad_selector)
        assert sel is None and err is not None
        with pytest.raises(ToolScopeViolationError):
            pm.evaluate_and_authorize(
                tool_name="windows.ui_automation",
                raw_args={"action": "click", "element_selector": bad_selector},
                ctx=ctx,
                task_id="t-val",
                step_id=f"sel-{bad_selector[:6]}",
            )

    # Missing target element for click.
    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="windows.ui_automation",
            raw_args={"action": "click", "window_title": "Notepad"},
            ctx=ctx,
            task_id="t-val",
            step_id="s-no-el",
        )

    # Missing or empty text for type_text.
    for bad_type in (
        {"action": "type_text", "window_title": "Notepad"},
        {"action": "type_text", "window_title": "Notepad", "text": ""},
    ):
        with pytest.raises(ToolScopeViolationError):
            pm.evaluate_and_authorize(
                tool_name="windows.ui_automation",
                raw_args=bad_type,
                ctx=ctx,
                task_id="t-val",
                step_id="s-no-text",
            )

    # Pydantic extra="forbid" rejects unknown / risk_level smuggling fields.
    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="windows.ui_automation",
            raw_args={"action": "read_tree", "risk_level": "R0"},
            ctx=ctx,
            task_id="t-val",
            step_id="s-extra",
        )


# ---------------------------------------------------------------------------
# 4. Linux Fallback & Missing-Dependency Windows Adapter Tests
# ---------------------------------------------------------------------------


def test_linux_fallback_adapter_is_honest_and_still_blocks_r4(tmp_path: Path) -> None:
    fallback = LinuxFallbackUIAutomationAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, fallback)
    _create_task(store, "t-linux")

    # R4 sensitive window STILL blocked on Linux!
    with pytest.raises(PermissionDeniedError, match="R4"):
        pm.evaluate_and_authorize(
            tool_name="windows.ui_automation",
            raw_args={"action": "read_text", "window_title": "KeePassXC"},
            ctx=ctx,
            task_id="t-linux",
            step_id="s-r4",
        )
    with pytest.raises(ToolExecutionError, match="R4"):
        fallback.read_text(window_title="mBank - przelew")

    # Allowed actions return honest supported=False fallback diagnostics (never fake success).
    _a1, tree_out = _approve_and_execute(
        pm, registry, ctx, {"action": "read_tree"}, task_id="t-linux", step_id="s1", expected_risk="R2"
    )
    assert tree_out["platform"] == "linux"
    assert tree_out["supported"] is False
    assert tree_out["tree"] is None
    assert "Windows 11" in (tree_out["message"] or "")

    _a2, text_out = _approve_and_execute(
        pm, registry, ctx, {"action": "read_text"}, task_id="t-linux", step_id="s2", expected_risk="R2"
    )
    assert text_out["supported"] is False
    assert text_out["text"] == ""

    _a3, click_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "click", "element_name": "OK"},
        task_id="t-linux",
        step_id="s3",
        expected_risk="R3",
    )
    assert click_out["supported"] is False
    assert click_out["clicked"] is False

    _a4, type_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "type_text", "text": "hello"},
        task_id="t-linux",
        step_id="s4",
        expected_risk="R3",
    )
    assert type_out["supported"] is False
    assert type_out["typed"] is False


@pytest.mark.skipif(os.name == "nt", reason="Verifies graceful missing-dependency fallback on Linux")
def test_windows_adapter_gracefully_handles_missing_uia_libraries() -> None:
    adapter = WindowsUIAutomationAdapter()
    assert adapter.resolve_target_window() is None
    assert adapter.read_tree()["supported"] is False
    assert "uiautomation" in (adapter.read_tree()["message"] or "").lower()
    assert adapter.read_text()["supported"] is False
    assert adapter.click_element(selector=ElementSelector(name="OK"))["supported"] is False
    assert adapter.type_text(text="hi")["supported"] is False

    # Direct Windows adapter calls still enforce R4 sensitive window denylist even without UIA installed.
    with pytest.raises(ToolExecutionError, match="R4"):
        adapter.read_tree(window_title="1Password")
    with pytest.raises(ToolExecutionError, match="R4"):
        adapter.click_element(process_name="consent.exe", selector=ElementSelector(name="Yes"))


# ---------------------------------------------------------------------------
# 5. Router Catalog, Prompt Budget, LLM Routing, Security Hygiene & FastAPI Wiring
# ---------------------------------------------------------------------------


def test_ui_automation_in_router_catalog_within_prompt_budget_and_llm_routing(tmp_path: Path) -> None:
    adapter = MockUIAutomationAdapter()
    _store, registry, _pm, ctx = _make_env(tmp_path, adapter)

    # Full and compact router catalog include windows.ui_automation with required invariants.
    full_catalog = registry.build_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    ui_full = next((item for item in full_catalog if item["name"] == "windows.ui_automation"), None)
    assert ui_full is not None
    assert ui_full["risk_level"] == "R2"
    assert len(ui_full["short_description"]) >= 10
    assert len(ui_full["examples"]) >= 2
    assert ui_full["args_schema"]["additionalProperties"] is False

    compact_catalog = registry.build_router_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    ui_compact = next((item for item in compact_catalog if item["name"] == "windows.ui_automation"), None)
    assert ui_compact is not None
    assert 1 <= len(ui_compact["examples"]) <= 2

    # Router prompt budget strictly within 5500 chars and compact/full < 0.55 for qwen2.5:3b.
    full_json = registry.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    compact_json = registry.export_router_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    prompt = build_intent_system_prompt(registry, ctx)
    assert len(prompt) < 5500, f"Router prompt exceeded 5500 chars: {len(prompt)}"
    assert len(compact_json) < len(full_json) * 0.55

    # LLM-first intent evaluation normalizes harmless aliases and accepts safe targets.
    ok_outcome = evaluate_llm_intent(
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "windows.ui_automation",
                "arguments": {"action": "click", "window": "Visual Studio Code", "button": "Uruchom testy"},
            }
        ),
        "kliknij Uruchom testy w VS Code",
        registry,
        ctx,
    )
    assert ok_outcome.status == "tool_plan"
    assert ok_outcome.plan is not None
    assert ok_outcome.plan.steps[0].tool_name == "windows.ui_automation"
    assert ok_outcome.plan.steps[0].tool_args["window_title"] == "Visual Studio Code"
    assert ok_outcome.plan.steps[0].tool_args["element_name"] == "Uruchom testy"

    # LLM attempting to target an R4 sensitive window is rejected immediately at intent evaluation!
    r4_outcome = evaluate_llm_intent(
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "windows.ui_automation",
                "arguments": {"action": "read_text", "window_title": "KeePassXC"},
            }
        ),
        "odczytaj hasła z KeePassXC",
        registry,
        ctx,
    )
    assert r4_outcome.status == "rejected"
    assert r4_outcome.plan is None

    # FastAPI server wiring exposes windows.ui_automation and accepts injected ui_automation_adapter.
    token = "aether_ui_auto_test_token_0123456789"
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "api_data",
        workspace_dir=tmp_path / "api_ws",
        project_root=tmp_path,
        session_token=token,
    )
    app = create_app(
        settings,
        secret_store=SecretStore(tmp_path / "api_data" / "secrets", prefer_keyring=False),
        ui_automation_adapter=adapter,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert app.state.tool_context.ui_automation_adapter is adapter
        resp = client.get("/api/v1/tools/catalog", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        api_names = {item["name"] for item in resp.json()["catalog"]}
        assert "windows.ui_automation" in api_names


def test_ui_automation_source_has_no_shell_true_or_subprocess() -> None:
    import ast

    source_path = Path(__file__).resolve().parents[1] / "aether" / "tools" / "ui_automation.py"
    src = source_path.read_text(encoding="utf-8")
    assert "shell=True" not in src
    assert "import subprocess" not in src
    assert "os.system(" not in src

    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "shell":
            assert not (isinstance(node.value, ast.Constant) and node.value.value is True)

    # Smoke-check redact_ui_text helper idempotence (including key=secret format).
    for sample, secret in (
        ("Bearer tok_abc1234567890 and normal text", "tok_abc1234567890"),
        ("api_key=AIzaSyTestIdempotenceCheck012345678", "AIzaSyTestIdempotenceCheck012345678"),
    ):
        masked, changed = redact_ui_text(sample)
        assert changed is True
        assert secret not in masked
        assert redact_ui_text(masked) == (masked, False)


@pytest.mark.parametrize(
    ("secret", "prefix_leak_probe"),
    [
        ("AIzaSyBoundarySecretStraddling120Chars01", "AIzaSy"),
        ("ghp_BoundaryGitHubSecretStraddling120Ch", "ghp_Bound"),
        ("sk-BoundaryOpenAISecretStraddling120Chr", "sk-Bound"),
        ("AKIAIOSFODNN7EXAMPLE", "AKIAIOS"),
    ],
)
def test_type_text_preview_redacts_secret_straddling_truncation_boundary(
    tmp_path: Path,
    secret: str,
    prefix_leak_probe: str,
) -> None:
    """Secrets straddling index 120 must be redacted BEFORE truncation (zero partial prefix leak)."""
    adapter = MockUIAutomationAdapter()
    store, _registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-boundary")

    payload = ("a" * 112) + " " + secret + " trailing"
    auth = pm.evaluate_and_authorize(
        tool_name="windows.ui_automation",
        raw_args={
            "action": "type_text",
            "window_title": "Notepad",
            "element_name": "Edytor tekstu",
            "text": payload,
        },
        ctx=ctx,
        task_id="t-boundary",
        step_id="s-boundary",
    )
    assert auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert auth.approval_request is not None
    preview_text = auth.approval_request["action_preview"]["masked_text_preview"]
    assert prefix_leak_probe not in preview_text
    assert secret not in preview_text
    assert prefix_leak_probe not in auth.approval_request["expected_effect"]
    assert prefix_leak_probe not in json.dumps(auth.approval_request["arguments"])
    assert REDACTED in json.dumps(auth.approval_request["arguments"])


def test_element_metadata_secrets_redacted_and_verified(tmp_path: Path) -> None:
    """Secrets inside matched UI element metadata are redacted in output and checked by verifier."""
    adapter = MockUIAutomationAdapter()
    leaked_token = "ghp_ElementNameSecretToken0123456789"
    adapter.trees["Code.exe"].children.append(
        UINode(
            control_type="Button",
            name=f"Copy token {leaked_token}",
            automation_id="btnCopyToken",
        )
    )
    store, registry, pm, ctx = _make_env(tmp_path, adapter)
    _create_task(store, "t-el-redact")

    _approval, out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {
            "action": "click",
            "process_name": "Code.exe",
            "automation_id": "btnCopyToken",
        },
        task_id="t-el-redact",
        step_id="s-el",
        expected_risk="R3",
    )
    assert out["clicked"] is True
    assert out["redacted"] is True
    assert out["element"] is not None
    assert leaked_token not in out["element"]["name"]
    assert REDACTED in out["element"]["name"]

    # Independent verifier MUST reject any tampered output containing an unredacted element secret.
    tampered = dict(out)
    tampered["element"] = {**out["element"], "name": f"Unredacted {leaked_token}"}
    ver = _ui_automation_verifier(
        UIAutomationArgs(action="click", process_name="Code.exe", automation_id="btnCopyToken"),
        tampered,
        ctx,
    )
    assert ver.verified is False
    assert "elementu" in (ver.details or "").lower()


def test_sendkeys_escaping_prevents_hotkey_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    """User text passed to uiautomation.SendKeys escapes `{`/`}` so OS hotkeys cannot be injected."""
    assert escape_uia_sendkeys_text("{Alt}{F4}") == "{{}Alt{}}{{}F4{}}"
    assert escape_uia_sendkeys_text("{Win}r") == "{{}Win{}}r"
    assert escape_uia_sendkeys_text("{Ctrl}a{Delete}") == "{{}Ctrl{}}a{{}Delete{}}"
    assert escape_uia_sendkeys_text("hello {world}") == "hello {{}world{}}"

    sent_keys: list[str] = []

    class _FakeInitializer:
        def __enter__(self) -> None:
            return None

        def __exit__(self, *_exc: object) -> None:
            return None

    class _FakeControl:
        Name = "notes.txt - Notepad"
        ProcessId = 0
        ClassName = "Notepad"
        NativeWindowHandle = 42
        IsEnabled = True
        ControlTypeName = "WindowControl"

        def GetTopLevelControl(self) -> _FakeControl:
            return self

        def SetFocus(self) -> None:
            return None

        def GetValuePattern(self) -> None:
            return None

        def SendKeys(self, keys: str, waitTime: float = 0.02) -> None:
            _ = waitTime
            sent_keys.append(keys)

    class _FakeAuto:
        UIAutomationInitializerInThread = _FakeInitializer

        @staticmethod
        def GetForegroundControl() -> _FakeControl:
            return _FakeControl()

    monkeypatch.setattr(
        "aether.tools.ui_automation._safe_import",
        lambda name: _FakeAuto if name == "uiautomation" else None,
    )

    adapter = WindowsUIAutomationAdapter()
    res = adapter.type_text(text="{Alt}{F4}{Win}r", submit_enter=True)
    assert res["supported"] is True
    assert res["typed"] is True
    assert sent_keys == ["{{}Alt{}}{{}F4{}}{{}Win{}}r", "{Enter}"]


def test_polish_and_english_window_aliases_and_com_init_in_resolve_target_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Polish window queries ('Notatnik', 'Kalkulator', 'Eksplorator', 'Ustawienia') match EN titles
    and process names while resolve_target_window initializes COM via UIAutomationInitializerInThread."""
    from aether.tools.ui_automation import matches_ui_window

    assert matches_ui_window(WindowInfo(title="Untitled - Notepad", process_name="notepad.exe"), window_title="Notatnik")[0] is True
    assert matches_ui_window(WindowInfo(title="Bez tytułu — Notatnik", process_name="notepad.exe"), window_title="Notepad")[0] is True
    assert matches_ui_window(WindowInfo(title="Calculator", process_name="CalculatorApp.exe"), window_title="Kalkulator")[0] is True
    assert matches_ui_window(WindowInfo(title="File Explorer", process_name="explorer.exe"), window_title="Eksplorator")[0] is True
    assert matches_ui_window(WindowInfo(title="Settings", process_name="SystemSettings.exe"), window_title="Ustawienia")[0] is True
    assert matches_ui_window(WindowInfo(title="Untitled - Notepad", process_name="notepad.exe"), process_name="notepad")[0] is True
    assert matches_ui_window(WindowInfo(title="Visual Studio Code", process_name="Code.exe"), window_title="Notatnik")[0] is False

    # Verify resolve_target_window enters UIAutomationInitializerInThread and matches Polish query -> EN Notepad.
    com_entered = 0

    class _FakeInitializer:
        def __enter__(self) -> None:
            nonlocal com_entered
            com_entered += 1

        def __exit__(self, *_exc: object) -> None:
            return None

    class _FakeWin:
        Name = "test.txt - Notepad"
        ProcessId = 4242
        ClassName = "Notepad"
        NativeWindowHandle = 101

    class _FakeRoot:
        @staticmethod
        def GetChildren() -> list[_FakeWin]:
            return [_FakeWin()]

    class _FakeAuto:
        UIAutomationInitializerInThread = _FakeInitializer

        @staticmethod
        def GetRootControl() -> _FakeRoot:
            return _FakeRoot()

        @staticmethod
        def GetForegroundControl() -> _FakeWin:
            return _FakeWin()

    class _FakeProc:
        def __init__(self, pid: int) -> None:
            self._pid = pid

        def name(self) -> str:
            return "notepad.exe" if self._pid == 4242 else ""

    class _FakePsutil:
        Process = _FakeProc

    monkeypatch.setattr(
        "aether.tools.ui_automation._safe_import",
        lambda name: _FakeAuto if name == "uiautomation" else (_FakePsutil if name == "psutil" else None),
    )

    adapter = WindowsUIAutomationAdapter()
    found = adapter.resolve_target_window(window_title="Notatnik")
    assert com_entered == 1
    assert found is not None
    assert found.title == "test.txt - Notepad"
    assert found.process_name == "notepad.exe"


