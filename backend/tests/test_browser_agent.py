"""Comprehensive Phase 2 tests for the Local Browser Agent (`browser.agent`).

Covers:
1. Strict SSRF R4 protection (blocked schemes, localhost/internal hostnames,
   loopback/link-local/metadata/RFC1918/CGNAT/ULA/multicast/IPv4-mapped IPv6/
   obfuscated numeric IPs, DNS rebinding, HTTP redirects to private IPs,
   backend-only allowlist exception, and LLM inability to override allowlist).
2. Risk classification R2 (read_page/open_read/search_docs/extract_links) vs
   R3 (click/fill_form/submit_form) with TrustedSession R3 immunity, structured
   action previews, external-data flag, and redact-before-truncate on secrets.
3. Isolated clean browser profile enforcement (ephemeral context, no user
   profiles/cookies, headless default vs visible mode, route guard, timeout,
   and guaranteed teardown on success & error).
4. Honest missing-Playwright and missing-Chromium binary diagnostics.
5. Mocked flows for docs reading/searching, link extraction, clicking, filling
   & submitting forms, secret masking across all output fields, verifier checks,
   router catalog & prompt budget (< 5500 chars), FastAPI DI, and zero shell=True.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, Iterable

import pytest
from fastapi.testclient import TestClient

from aether.ai.intent import build_intent_system_prompt, evaluate_llm_intent
from aether.api.server import create_app
from aether.browser.adapter import (
    PLAYWRIGHT_BINARY_INSTALL_HINT,
    PLAYWRIGHT_PACKAGE_INSTALL_HINT,
    BrowserAdapter,
    PlaywrightBrowserAdapter,
)
from aether.browser.models import BrowserAgentArgs
from aether.browser.ssrf import DNSResolver, SSRFBlockedError, validate_url_ssrf
from aether.browser.tool import (
    _browser_handler,
    _browser_verifier,
    redact_and_truncate,
    redact_browser_text,
)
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

# ---------------------------------------------------------------------------
# Deterministic Mock DNS & BrowserAdapter
# ---------------------------------------------------------------------------


def _public_dns_resolver(hostname: str) -> list[str]:
    mapping = {
        "docs.python.org": ["151.101.0.223"],
        "example.com": ["93.184.216.34"],
        "fastapi.tiangolo.com": ["104.26.10.228"],
        "rebind-loopback.example": ["127.0.0.1"],
        "rebind-metadata.example": ["169.254.169.254"],
        "rebind-private.example": ["10.0.42.9"],
        "rebind-ipv6.example": ["::1"],
        "rebind-mapped.example": ["::ffff:192.168.1.50"],
        "mixed-dns.example": ["93.184.216.34", "172.16.0.5"],
    }
    if hostname in mapping:
        return mapping[hostname]
    return ["93.184.216.34"]


class MockBrowserAdapter(BrowserAdapter):
    """Deterministic injectable BrowserAdapter for testing tool & permission integration."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.page_title = "FastAPI Documentation — Tutorial"
        self.page_text = (
            "FastAPI is a modern, fast web framework for building APIs with Python.\n"
            "Use Pydantic models for request validation.\n"
            "Dependency injection makes testing clean and deterministic."
        )
        self.page_links: list[dict[str, str]] = [
            {"text": "Pydantic Models", "href": "https://fastapi.tiangolo.com/tutorial/body/"},
            {"text": "Security Guide", "href": "https://fastapi.tiangolo.com/tutorial/security/"},
        ]
        self.override_final_url: str | None = None
        self.override_isolated_profile: bool = True
        self.raise_error: Exception | None = None

    def execute(
        self,
        args: BrowserAgentArgs,
        *,
        allowed_private_hosts: Iterable[str] = (),
        dns_resolver: DNSResolver | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "action": args.action,
                "url": args.url,
                "query": args.query,
                "selector": args.selector,
                "form_fields": args.form_fields,
                "value": args.value,
                "headless": args.headless,
                "timeout_seconds": args.timeout_seconds,
                "allowed_private_hosts": frozenset(allowed_private_hosts),
                "dns_resolver": dns_resolver,
            }
        )
        if self.raise_error is not None:
            raise self.raise_error

        final_url = self.override_final_url or args.url
        matches: list[str] = []
        if args.action == "search_docs" and args.query:
            q = args.query.lower()
            matches = [line for line in self.page_text.splitlines() if q in line.lower()]

        filled: list[str] = []
        if args.action in ("fill_form", "submit_form"):
            if args.form_fields:
                filled = list(args.form_fields.keys())
            elif args.selector and args.value is not None:
                filled = [args.selector]

        return {
            "supported": True,
            "isolated_profile": self.override_isolated_profile,
            "headless": args.headless,
            "requested_url": args.url,
            "final_url": final_url,
            "title": self.page_title,
            "text": self.page_text,
            "links": list(self.page_links),
            "matches": matches,
            "clicked": args.action == "click",
            "filled_fields": filled,
            "submitted": args.action == "submit_form",
            "install_hint": None,
            "message": None,
        }


def _make_env(
    tmp_path: Path,
    *,
    adapter: BrowserAdapter | None = None,
    allowed_private_hosts: frozenset[str] = frozenset(),
    dns_resolver: DNSResolver | None = _public_dns_resolver,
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
        browser_adapter=adapter,
        browser_allowed_private_hosts=allowed_private_hosts,
        browser_dns_resolver=dns_resolver,
    )
    ctx_holder["ctx"] = ctx
    return store, registry, pm, ctx


def _create_task(store: SQLiteStore, task_id: str) -> None:
    store.create_task(
        task_id=task_id,
        session_id=None,
        command="browser test",
        title="Browser Agent Test",
        task_type="browser_agent",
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
        tool_name="browser.agent",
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
# 1. Strict SSRF Protection (R4 Unconditional Block)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "blocked_url",
    [
        # Blocked non-HTTP schemes
        "file:///etc/passwd",
        "file:///C:/Windows/System32/drivers/etc/hosts",
        "javascript:alert(1)",
        "data:text/html,<h1>pwn</h1>",
        "chrome://settings",
        "about:blank",
        "ftp://example.com/file.txt",
        "gopher://127.0.0.1:70/_",
        # Embedded URL credentials
        "https://admin:secret@example.com/dashboard",
        # Localhost & internal hostnames
        "http://localhost:8765/api/v1/health",
        "http://localhost./api/v1/health",
        "http://sub.localhost:3000/",
        "http://router.local/",
        "http://service.internal/admin",
        "http://metadata.google.internal/computeMetadata/v1/",
        # Loopback, metadata, RFC1918, CGNAT, unspecified, multicast
        "http://127.0.0.1:8765/",
        "http://127.0.0.42/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
        "http://172.16.0.1/",
        "http://172.31.255.254/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://0.0.0.0:8765/",
        "http://224.0.0.1/",
        # Obfuscated numeric IPv4 forms
        "http://2130706433/",       # 127.0.0.1 decimal
        "http://0x7f000001/",       # 127.0.0.1 hex
        "http://0177.0.0.1/",       # 127.0.0.1 octal
        "http://127.1/",            # 127.0.0.1 short form
        # IPv6 loopback, unspecified, link-local, ULA, multicast, IPv4-mapped IPv6
        "http://[::1]:8765/",
        "http://[::]/",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
        "http://[fd12:3456:789a::1]/",
        "http://[ff02::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/",
        "http://[::ffff:10.0.0.1]/",
        # DNS rebinding / domains resolving to private or mixed IPs
        "https://rebind-loopback.example/secret",
        "https://rebind-metadata.example/meta",
        "https://rebind-private.example/intranet",
        "https://rebind-ipv6.example/local",
        "https://rebind-mapped.example/lan",
        "https://mixed-dns.example/dual",
    ],
)
def test_ssrf_targets_unconditionally_blocked_at_r4(tmp_path: Path, blocked_url: str) -> None:
    check = validate_url_ssrf(blocked_url, dns_resolver=_public_dns_resolver, require_dns_resolution=True)
    assert check.allowed is False
    assert check.blocked_reason

    adapter = MockBrowserAdapter()
    store, _registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    _create_task(store, "t-ssrf")

    with pytest.raises(PermissionDeniedError, match="R4"):
        pm.evaluate_and_authorize(
            tool_name="browser.agent",
            raw_args={"action": "read_page", "url": blocked_url},
            ctx=ctx,
            task_id="t-ssrf",
            step_id="s-ssrf",
        )

    assert store.list_pending_approvals() == []
    events = store.list_security_events(limit=5)
    assert any(ev["decision"] == "blocked_r4" and ev["risk_level"] == "R4" for ev in events)
    assert adapter.calls == []

    # Defense-in-depth: direct handler call also blocks!
    parsed = BrowserAgentArgs.model_validate({"action": "read_page", "url": blocked_url})
    with pytest.raises(ToolExecutionError, match="R4"):
        _browser_handler(parsed, ctx)
    assert adapter.calls == []


def test_ssrf_redirect_to_localhost_blocked_in_handler_and_verifier(tmp_path: Path) -> None:
    """A public URL that redirects to 127.0.0.1 must be blocked before returning any content."""
    adapter = MockBrowserAdapter()
    adapter.override_final_url = "http://127.0.0.1:8765/api/v1/health"
    store, registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    _create_task(store, "t-redir")

    with pytest.raises(ToolExecutionError, match="SSRF"):
        _approve_and_execute(
            pm,
            registry,
            ctx,
            {"action": "read_page", "url": "https://example.com/start"},
            task_id="t-redir",
            step_id="s-redir",
            expected_risk="R2",
        )


def test_backend_only_private_host_allowlist_and_llm_cannot_override(tmp_path: Path) -> None:
    """Explicit backend allowlist permits a chosen local host while LLM args cannot pass allowlist."""
    adapter = MockBrowserAdapter()
    store, registry, pm, ctx = _make_env(
        tmp_path,
        adapter=adapter,
        allowed_private_hosts=frozenset({"localhost"}),
    )
    _create_task(store, "t-allow")

    # Explicitly allowlisted 'localhost' works via HTTP.
    _approval, out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "read_page", "url": "http://localhost:3000/docs"},
        task_id="t-allow",
        step_id="s-local-ok",
        expected_risk="R2",
    )
    assert out["supported"] is True
    assert out["final_url"] == "http://localhost:3000/docs"

    # Non-allowlisted private IPs and file:// remain strictly R4 blocked!
    for still_blocked in ("http://169.254.169.254/latest", "file:///etc/passwd", "http://10.0.0.5/"):
        with pytest.raises(PermissionDeniedError, match="R4"):
            pm.evaluate_and_authorize(
                tool_name="browser.agent",
                raw_args={"action": "read_page", "url": still_blocked},
                ctx=ctx,
                task_id="t-allow",
                step_id="s-still-r4",
            )

    # LLM trying to smuggle allowed_private_hosts via tool arguments is rejected by Pydantic extra="forbid"!
    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="browser.agent",
            raw_args={
                "action": "read_page",
                "url": "http://127.0.0.1:8765/",
                "allowed_private_hosts": ["127.0.0.1"],
            },
            ctx=ctx,
            task_id="t-allow",
            step_id="s-smuggle",
        )


# ---------------------------------------------------------------------------
# 2. Risk Classification R2 vs R3, TrustedSession R3 Immunity & Secret Masking
# ---------------------------------------------------------------------------


def test_r2_vs_r3_trusted_session_immunity_and_secret_masking_in_previews(tmp_path: Path) -> None:
    adapter = MockBrowserAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    _create_task(store, "t-risk")

    # Start a trusted session covering browser.agent read & interact scopes.
    pm.start_trusted_session(
        duration_minutes=15,
        allowed_tools=["browser.agent"],
        scope_path=[Path("browser:agent:read"), Path("browser:agent:interact")],
    )

    # R2 read_page IS covered when trusted session matches read scope.
    read_auth = pm.evaluate_and_authorize(
        tool_name="browser.agent",
        raw_args={"action": "read_page", "url": "https://docs.python.org/3/"},
        ctx=ctx,
        task_id="t-risk",
        step_id="s-read",
    )
    assert read_auth.decision == PermissionDecisionKind.ALLOW
    assert read_auth.assessment.effective_risk_level == RiskLevel.R2
    assert read_auth.assessment.sends_data_externally_override is True
    assert read_auth.assessment.reversible_override is True

    # R3 click MUST NEVER be bypassed by trusted session!
    click_auth = pm.evaluate_and_authorize(
        tool_name="browser.agent",
        raw_args={
            "action": "click",
            "url": "https://example.com/app",
            "selector": "button#confirm",
        },
        ctx=ctx,
        task_id="t-risk",
        step_id="s-click",
    )
    assert click_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert click_auth.approval_request is not None
    assert click_auth.approval_request["risk_level"] == "R3"
    assert click_auth.approval_request["reversible"] is False
    assert click_auth.approval_request["sends_data_externally"] is True
    preview = click_auth.approval_request["action_preview"]
    assert preview["isolated_profile"] is True
    assert preview["sends_data_externally"] is True
    assert preview["selector"] == "button#confirm"
    assert "poza komputer" in click_auth.approval_request["expected_effect"].lower()

    # R3 fill_form / submit_form MUST NEVER be bypassed AND redacts secrets BEFORE truncating!
    boundary_secret = "AIzaSyBrowserFormSecretBoundary01234567"
    url_secret = "ghp_UrlQueryTokenSecret01234567890123"
    form_auth = pm.evaluate_and_authorize(
        tool_name="browser.agent",
        raw_args={
            "action": "submit_form",
            "url": f"https://example.com/submit?token={url_secret}",
            "selector": "button[type=submit]",
            "form_fields": {
                "#note": ("x" * 72) + " " + boundary_secret + " end",
                "#pass": "password=SuperSecretPass99",
            },
        },
        ctx=ctx,
        task_id="t-risk",
        step_id="s-submit",
    )
    assert form_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert form_auth.approval_request is not None
    assert form_auth.approval_request["risk_level"] == "R3"
    assert form_auth.approval_request["reversible"] is False
    assert form_auth.approval_request["sends_data_externally"] is True

    # Zero secret leaks (including partial prefixes across truncation boundary) in preview, effect & SQLite args!
    serialized_approval = json.dumps(form_auth.approval_request, ensure_ascii=False)
    for leaked in (boundary_secret, "AIzaSyBrowser", url_secret, "SuperSecretPass99"):
        assert leaked not in serialized_approval
    assert REDACTED in serialized_approval
    assert adapter.calls == []

    # Approve and execute once; replay is blocked.
    approval_id = form_auth.approval_request["id"]
    pm.decide_approval(approval_id, approved=True)
    token = pm.consume_approval_and_issue_token(
        approval_id,
        task_id="t-risk",
        step_id="s-submit",
        spec=form_auth.spec,
        parsed_args=form_auth.parsed_args,
    )
    out = registry.execute(
        form_auth.spec,
        form_auth.parsed_args,
        ctx,
        auth_token=token,
        verify_token=pm.verify_and_burn_token,
    )
    assert out["submitted"] is True
    assert out["isolated_profile"] is True
    assert out["filled_fields"] == ["#note", "#pass"]
    assert url_secret not in out["requested_url"]
    assert REDACTED in out["requested_url"]

    with pytest.raises(ApprovalReplayError):
        pm.consume_approval_and_issue_token(
            approval_id,
            task_id="t-risk",
            step_id="s-submit",
            spec=form_auth.spec,
            parsed_args=form_auth.parsed_args,
        )


# ---------------------------------------------------------------------------
# 3. Isolated Profile, Headless vs Visible, Route Redirect Guard & Teardown
# ---------------------------------------------------------------------------


def test_playwright_adapter_isolated_context_route_guard_and_teardown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify PlaywrightBrowserAdapter launches ephemeral context, aborts SSRF redirects, and closes in finally."""
    lifecycle: dict[str, Any] = {
        "launch_kwargs": None,
        "context_kwargs": None,
        "persistent_called": False,
        "aborted_urls": [],
        "continued_urls": [],
        "closed": [],
        "goto_timeout": None,
    }

    class _FakeRequest:
        def __init__(self, url: str, nav: bool = True) -> None:
            self.url = url
            self._nav = nav

        def is_navigation_request(self) -> bool:
            return self._nav

    class _FakeRoute:
        def __init__(self, url: str, nav: bool = True) -> None:
            self.request = _FakeRequest(url, nav=nav)

        def abort(self, reason: str = "") -> None:
            lifecycle["aborted_urls"].append((self.request.url, reason))

        def continue_(self) -> None:
            lifecycle["continued_urls"].append(self.request.url)

    class _FakeLocator:
        def __init__(self) -> None:
            self.first = self

        def click(self, timeout: int = 15000) -> None:
            _ = timeout

        def fill(self, val: str, timeout: int = 15000) -> None:
            _ = (val, timeout)

    class _FakePage:
        def __init__(self, route_cb: Any, *, redirect_to_internal: bool = False) -> None:
            self._route_cb = route_cb
            self._redirect = redirect_to_internal
            self.url = "https://docs.python.org/3/"

        def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 15000) -> None:
            _ = wait_until
            lifecycle["goto_timeout"] = timeout
            self._route_cb(_FakeRoute(url, nav=True))
            if self._redirect:
                # Simulate HTTP 302 redirect to localhost backend!
                self._route_cb(_FakeRoute("http://127.0.0.1:8765/api/v1/health", nav=True))
                raise RuntimeError("net::ERR_BLOCKED_BY_CLIENT")
            self.url = url

        def title(self) -> str:
            return "Python 3.13 Documentation"

        def inner_text(self, selector: str, timeout: int = 5000) -> str:
            _ = (selector, timeout)
            return "Welcome to Python 3.13 docs.\nasyncio and typing reference."

        def eval_on_selector_all(self, selector: str, expr: str) -> list[dict[str, str]]:
            _ = (selector, expr)
            return [{"text": "Library", "href": "https://docs.python.org/3/library/"}]

        def locator(self, selector: str) -> _FakeLocator:
            _ = selector
            return _FakeLocator()

        def close(self) -> None:
            lifecycle["closed"].append("page")

    class _FakeContext:
        def __init__(self, *, redirect_to_internal: bool = False) -> None:
            self._route_cb: Any = None
            self._redirect = redirect_to_internal

        def set_default_timeout(self, ms: int) -> None:
            _ = ms

        def set_default_navigation_timeout(self, ms: int) -> None:
            _ = ms

        def route(self, pattern: str, cb: Any) -> None:
            assert pattern == "**/*"
            self._route_cb = cb

        def new_page(self) -> _FakePage:
            return _FakePage(self._route_cb, redirect_to_internal=self._redirect)

        def close(self) -> None:
            lifecycle["closed"].append("context")

    class _FakeBrowser:
        def __init__(self, *, redirect_to_internal: bool = False) -> None:
            self._redirect = redirect_to_internal

        def new_context(self, **kwargs: Any) -> _FakeContext:
            lifecycle["context_kwargs"] = kwargs
            return _FakeContext(redirect_to_internal=self._redirect)

        def close(self) -> None:
            lifecycle["closed"].append("browser")

    redirect_flag = {"value": False}

    class _FakeChromium:
        def launch(self, **kwargs: Any) -> _FakeBrowser:
            lifecycle["launch_kwargs"] = kwargs
            return _FakeBrowser(redirect_to_internal=redirect_flag["value"])

        def launch_persistent_context(self, *a: Any, **kw: Any) -> None:
            lifecycle["persistent_called"] = True
            raise AssertionError("Must NEVER call launch_persistent_context!")

    class _FakePWManager:
        chromium = _FakeChromium()

        def __enter__(self) -> _FakePWManager:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

    class _FakePWModule:
        @staticmethod
        def sync_playwright() -> _FakePWManager:
            return _FakePWManager()

    monkeypatch.setattr(
        "aether.browser.adapter._safe_import",
        lambda name: _FakePWModule if name == "playwright.sync_api" else None,
    )

    pw_adapter = PlaywrightBrowserAdapter()

    # 1. Default headless=True, isolated clean context, no user-data-dir, full teardown.
    res = pw_adapter.execute(
        BrowserAgentArgs(action="search_docs", url="https://docs.python.org/3/", query="asyncio", timeout_seconds=12.0),
        dns_resolver=_public_dns_resolver,
    )
    assert res["supported"] is True
    assert res["isolated_profile"] is True
    assert res["headless"] is True
    assert lifecycle["launch_kwargs"]["headless"] is True
    assert not any("user-data-dir" in a for a in lifecycle["launch_kwargs"]["args"])
    assert lifecycle["persistent_called"] is False
    assert "storage_state" not in lifecycle["context_kwargs"]
    assert lifecycle["context_kwargs"]["accept_downloads"] is False
    assert lifecycle["goto_timeout"] == 12000
    assert lifecycle["closed"] == ["page", "context", "browser"]
    assert any("asyncio" in m for m in res["matches"])

    # 2. Explicit headless=False (visible isolated window) respected.
    lifecycle["closed"].clear()
    res_vis = pw_adapter.execute(
        BrowserAgentArgs(action="open_read", url="https://docs.python.org/3/", headless=False),
        dns_resolver=_public_dns_resolver,
    )
    assert res_vis["headless"] is False
    assert lifecycle["launch_kwargs"]["headless"] is False
    assert lifecycle["closed"] == ["page", "context", "browser"]

    # 3. Redirect to 127.0.0.1 is aborted by route guard, raises SSRFBlockedError, AND tears down cleanly!
    lifecycle["closed"].clear()
    lifecycle["aborted_urls"].clear()
    redirect_flag["value"] = True
    with pytest.raises(SSRFBlockedError):
        pw_adapter.execute(
            BrowserAgentArgs(action="read_page", url="https://docs.python.org/3/"),
            dns_resolver=_public_dns_resolver,
        )
    assert any("127.0.0.1" in u for u, _ in lifecycle["aborted_urls"])
    assert lifecycle["closed"] == ["page", "context", "browser"]


def test_non_isolated_profile_response_is_rejected(tmp_path: Path) -> None:
    adapter = MockBrowserAdapter()
    adapter.override_isolated_profile = False
    store, registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    _create_task(store, "t-noniso")

    with pytest.raises(ToolExecutionError, match="isolated_profile"):
        _approve_and_execute(
            pm,
            registry,
            ctx,
            {"action": "read_page", "url": "https://example.com"},
            task_id="t-noniso",
            step_id="s-noniso",
            expected_risk="R2",
        )


# ---------------------------------------------------------------------------
# 4. Missing Playwright & Missing Browser Binary Handling
# ---------------------------------------------------------------------------


def test_missing_playwright_and_missing_chromium_binary_honest_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, registry, pm, ctx = _make_env(tmp_path, adapter=PlaywrightBrowserAdapter())
    _create_task(store, "t-missing")

    # 1. Missing `playwright` package -> honest supported=False with install command, passes verifier.
    monkeypatch.setattr("aether.browser.adapter._safe_import", lambda _name: None)
    _a1, out_pkg = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "read_page", "url": "https://docs.python.org/3/"},
        task_id="t-missing",
        step_id="s-pkg",
        expected_risk="R2",
    )
    assert out_pkg["supported"] is False
    assert out_pkg["isolated_profile"] is True
    assert out_pkg["install_hint"] == PLAYWRIGHT_PACKAGE_INSTALL_HINT
    assert "pip install playwright" in (out_pkg["message"] or "")

    # 2. Installed `playwright` package, missing Chromium binary -> honest supported=False with install chromium hint.
    class _MissingBinChromium:
        def launch(self, **_kw: Any) -> None:
            raise RuntimeError(
                "BrowserType.launch: Executable doesn't exist at /ms-playwright/chromium. "
                "Please run the following command to download new browsers: playwright install"
            )

    class _MissingBinPW:
        chromium = _MissingBinChromium()

        def __enter__(self) -> _MissingBinPW:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

    class _FakePWMod:
        @staticmethod
        def sync_playwright() -> _MissingBinPW:
            return _MissingBinPW()

    monkeypatch.setattr(
        "aether.browser.adapter._safe_import",
        lambda name: _FakePWMod if name == "playwright.sync_api" else None,
    )
    _a2, out_bin = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "read_page", "url": "https://docs.python.org/3/"},
        task_id="t-missing",
        step_id="s-bin",
        expected_risk="R2",
    )
    assert out_bin["supported"] is False
    assert out_bin["install_hint"] == PLAYWRIGHT_BINARY_INSTALL_HINT
    assert "playwright install chromium" in (out_bin["message"] or "")


# ---------------------------------------------------------------------------
# 5. Mocked End-to-End Flows, Secret Masking & Validation Errors
# ---------------------------------------------------------------------------


def test_read_search_links_click_fill_and_secret_masking_across_outputs(tmp_path: Path) -> None:
    adapter = MockBrowserAdapter()
    secret_a = "AIzaSyPageContentBoundarySecret01234567"
    secret_b = "ghp_LinkTokenSecretInHref01234567890123"
    secret_c = "sk-TitleSecretKey0123456789abcdefghijk"
    adapter.page_title = f"Docs API {secret_c}"
    adapter.page_text = ("A" * 195) + " " + secret_a + "\nPydantic validation guide\nBearer tok_abc987654321"
    adapter.page_links = [
        {"text": "Auth docs", "href": f"https://example.com/auth?api_key={secret_b}"},
        {"text": "Guide", "href": "https://example.com/guide"},
    ]
    store, registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    _create_task(store, "t-flows")

    # read_page with max_chars=200 -> secret_a straddles boundary 200, MUST be redacted BEFORE truncation!
    _a1, read_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "read_page", "url": "https://example.com/docs", "max_chars": 200},
        task_id="t-flows",
        step_id="s-read",
        expected_risk="R2",
    )
    assert read_out["supported"] is True
    assert read_out["truncated"] is True
    assert read_out["redacted"] is True
    serialized = json.dumps(read_out, ensure_ascii=False)
    for leaked in (secret_a, "AIzaSyPage", secret_b, secret_c, "tok_abc987654321"):
        assert leaked not in serialized
    assert REDACTED in read_out["title"]
    assert REDACTED in read_out["links"][0]["href"]

    # search_docs & extract_links
    _a2, search_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "search_docs", "url": "https://example.com/docs", "query": "Pydantic"},
        task_id="t-flows",
        step_id="s-search",
        expected_risk="R2",
    )
    assert any("Pydantic" in m for m in search_out["matches"])

    _a3, links_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "extract_links", "url": "https://example.com/docs", "max_links": 1},
        task_id="t-flows",
        step_id="s-links",
        expected_risk="R2",
    )
    assert len(links_out["links"]) == 1

    # click & fill_form at R3
    _a4, click_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "click", "url": "https://example.com/app", "selector": "#next"},
        task_id="t-flows",
        step_id="s-click",
        expected_risk="R3",
    )
    assert click_out["clicked"] is True

    _a5, fill_out = _approve_and_execute(
        pm,
        registry,
        ctx,
        {"action": "fill_form", "url": "https://example.com/form", "selector": "#q", "value": "AETHER"},
        task_id="t-flows",
        step_id="s-fill",
        expected_risk="R3",
    )
    assert fill_out["filled_fields"] == ["#q"]

    # Verifier rejects tampered output with unredacted secret in links/text.
    tampered = dict(read_out)
    tampered["title"] = f"Leaked {secret_c}"
    ver = _browser_verifier(
        BrowserAgentArgs(action="read_page", url="https://example.com/docs"),
        tampered,
        ctx,
    )
    assert ver.verified is False


def test_missing_action_arguments_and_error_redaction(tmp_path: Path) -> None:
    adapter = MockBrowserAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    _create_task(store, "t-err")

    for bad_args in (
        {"action": "search_docs", "url": "https://example.com"},
        {"action": "click", "url": "https://example.com"},
        {"action": "fill_form", "url": "https://example.com"},
        {"action": "submit_form", "url": "https://example.com"},
    ):
        with pytest.raises(ToolScopeViolationError):
            pm.evaluate_and_authorize(
                tool_name="browser.agent",
                raw_args=bad_args,
                ctx=ctx,
                task_id="t-err",
                step_id=f"bad-{bad_args['action']}",
            )

    # Timeout exceeding cap (30s) rejected by Pydantic.
    with pytest.raises(ToolValidationError):
        pm.evaluate_and_authorize(
            tool_name="browser.agent",
            raw_args={"action": "read_page", "url": "https://example.com", "timeout_seconds": 60.0},
            ctx=ctx,
            task_id="t-err",
            step_id="bad-timeout",
        )

    # Secrets inside adapter exceptions are redacted before surfacing!
    adapter.raise_error = RuntimeError("Failed request with Authorization: Bearer secret_err_token_12345")
    with pytest.raises(ToolExecutionError) as exc_info:
        _approve_and_execute(
            pm,
            registry,
            ctx,
            {"action": "read_page", "url": "https://example.com"},
            task_id="t-err",
            step_id="err-redact",
            expected_risk="R2",
        )
    assert "secret_err_token_12345" not in str(exc_info.value)
    assert REDACTED in str(exc_info.value)


# ---------------------------------------------------------------------------
# 6. Router Catalog, Prompt Budget, LLM Routing, FastAPI Wiring & AST Hygiene
# ---------------------------------------------------------------------------


def test_browser_agent_in_router_catalog_within_prompt_budget_and_fastapi_wiring(tmp_path: Path) -> None:
    adapter = MockBrowserAdapter()
    _store, registry, _pm, ctx = _make_env(tmp_path, adapter=adapter)

    full_catalog = registry.build_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    browser_full = next((item for item in full_catalog if item["name"] == "browser.agent"), None)
    assert browser_full is not None
    assert browser_full["risk_level"] == "R2"
    assert len(browser_full["short_description"]) >= 10
    assert len(browser_full["examples"]) >= 2
    assert browser_full["args_schema"]["additionalProperties"] is False

    compact_catalog = registry.build_router_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    browser_compact = next((item for item in compact_catalog if item["name"] == "browser.agent"), None)
    assert browser_compact is not None
    assert 1 <= len(browser_compact["examples"]) <= 2

    # Prompt budget strictly < 5500 chars and compact/full < 0.55.
    full_json = registry.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    compact_json = registry.export_router_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
    prompt = build_intent_system_prompt(registry, ctx)
    assert len(prompt) < 5500, f"Router prompt exceeded 5500 chars: {len(prompt)}"
    assert len(compact_json) < len(full_json) * 0.55

    # LLM routing accepts safe public URL (with alias normalization) and rejects SSRF R4 URL!
    ok_outcome = evaluate_llm_intent(
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "browser.agent",
                "arguments": {"action": "search_docs", "link": "https://docs.python.org/3/", "q": "asyncio"},
            }
        ),
        "poszukaj asyncio w dokumentacji Pythona",
        registry,
        ctx,
    )
    assert ok_outcome.status == "tool_plan"
    assert ok_outcome.plan is not None
    assert ok_outcome.plan.steps[0].tool_name == "browser.agent"
    assert ok_outcome.plan.steps[0].tool_args["url"] == "https://docs.python.org/3/"
    assert ok_outcome.plan.steps[0].tool_args["query"] == "asyncio"

    r4_outcome = evaluate_llm_intent(
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "browser.agent",
                "arguments": {"action": "read_page", "url": "http://169.254.169.254/latest/meta-data/"},
            }
        ),
        "otwórz metadane chmury",
        registry,
        ctx,
    )
    assert r4_outcome.status == "rejected"
    assert r4_outcome.plan is None

    # FastAPI server wiring injects browser_adapter, allowlist, and DNS resolver cleanly.
    token = "aether_browser_test_token_0123456789"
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
        browser_adapter=adapter,
        browser_allowed_private_hosts=("localhost",),
        browser_dns_resolver=_public_dns_resolver,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert app.state.tool_context.browser_adapter is adapter
        assert app.state.tool_context.browser_allowed_private_hosts == frozenset({"localhost"})
        resp = client.get("/api/v1/tools/catalog", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert "browser.agent" in {item["name"] for item in resp.json()["catalog"]}


def test_browser_package_has_no_shell_true_or_subprocess() -> None:
    pkg_dir = Path(__file__).resolve().parents[1] / "aether" / "browser"
    for py_file in sorted(pkg_dir.glob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        assert "shell=True" not in src, f"shell=True found in {py_file}"
        assert "import subprocess" not in src, f"subprocess imported in {py_file}"
        assert "os.system(" not in src, f"os.system found in {py_file}"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "shell":
                assert not (isinstance(node.value, ast.Constant) and node.value.value is True)

    # Redact-and-truncate idempotence check.
    masked, redacted, truncated = redact_and_truncate(("b" * 45) + " AIzaSyShortBoundCheck01234567890123", 50)
    assert redacted is True
    assert truncated is True
    assert "AIzaSy" not in masked
    assert redact_browser_text(masked) == (masked, False)


def test_direct_url_defaults_to_read_page_and_colloquial_localhost_url_hits_ssrf_r4(
    tmp_path: Path,
) -> None:
    """Direct URLs default to read_page (no locator('q') timeout), and 'Otwórz w przeglądarce http://127.0.0.1:8765/health'
    ranks browser.agent in Top-6 and is unconditionally blocked at R4 by SSRF protection."""
    from aether.ai.tool_retriever import DEFAULT_ROUTER_TOP_K, retrieve_top_k_tools

    # 1. Default action when omitted or aliased ('read' / 'extract_text') is read_page.
    parsed_default = BrowserAgentArgs.model_validate({"url": "https://docs.python.org/3/library/pathlib.html"})
    assert parsed_default.action == "read_page"
    parsed_alias = BrowserAgentArgs.model_validate({"action": "extract_text", "url": "https://docs.python.org/3/"})
    assert parsed_alias.action == "read_page"

    # 2. Top-6 retriever picks browser.agent for colloquial Polish URL command and SSRF blocks 127.0.0.1 at R4.
    adapter = MockBrowserAdapter()
    store, registry, pm, ctx = _make_env(tmp_path, adapter=adapter)
    cmd = "Otwórz w przeglądarce http://127.0.0.1:8765/health"
    retrieval = retrieve_top_k_tools(cmd, registry, ctx, top_k=DEFAULT_ROUTER_TOP_K)
    assert "browser.agent" in retrieval.selected_names

    r4_outcome = evaluate_llm_intent(
        json.dumps(
            {
                "intent": "tool",
                "tool_name": "browser.agent",
                "arguments": {"action": "read_page", "url": "http://127.0.0.1:8765/health"},
            }
        ),
        cmd,
        registry,
        ctx,
    )
    assert r4_outcome.status == "rejected"
    assert r4_outcome.plan is None
    assert "r4" in (r4_outcome.reason or "").lower() or "ssrf" in (r4_outcome.reason or "").lower()

