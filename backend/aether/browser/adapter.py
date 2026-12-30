"""BrowserAdapter abstraction and isolated Playwright implementation (lazy import).

Guarantees:
- Zero access to user browser profiles, cookies, history, or localStorage:
  every run launches a fresh ephemeral browser context and tears down in ``finally``.
- Never crashes backend startup when ``playwright`` or Chromium binaries are absent;
  returns honest structured diagnostics with concrete installation commands.
- Enforces SSRF validation on initial URL, every intercepted navigation/redirect via
  Playwright route interception, and final URL after actions.
- Zero ``shell`` or ``subprocess`` invocations.
"""

from __future__ import annotations

import importlib
import threading
from abc import ABC, abstractmethod
from typing import Any, Iterable

_ACTIVE_BROWSERS_LOCK = threading.Lock()
_ACTIVE_BROWSERS: set[Any] = set()


def abort_active_browser_sessions(adapter: Any | None = None) -> int:
    """Force-close all active Playwright browser sessions (Global Kill-Switch)."""
    aborted = 0
    if adapter is not None and hasattr(adapter, "abort_active_sessions"):
        try:
            aborted += int(adapter.abort_active_sessions() or 0)
        except Exception:
            pass
    with _ACTIVE_BROWSERS_LOCK:
        browsers = list(_ACTIVE_BROWSERS)
        _ACTIVE_BROWSERS.clear()
    for browser in browsers:
        try:
            browser.close()
            aborted += 1
        except Exception:
            pass
    return aborted

from aether.browser.models import BrowserAgentArgs
from aether.browser.ssrf import DNSResolver, SSRFBlockedError, assert_url_ssrf_safe
from aether.tools.models import ToolExecutionError

PLAYWRIGHT_PACKAGE_INSTALL_HINT = "pip install playwright && python -m playwright install chromium"
PLAYWRIGHT_BINARY_INSTALL_HINT = "python -m playwright install chromium"
_BARE_SEARCH_SELECTORS = frozenset({"q", "query", "search", "s"})
_SEARCH_INPUT_CANDIDATE_SELECTOR = (
    'input[name="q"], input[type="search"], textarea[name="q"], [role="searchbox"]'
)


def _safe_import(module_name: str) -> Any | None:
    """Lazily import an optional library without ever raising on missing packages."""
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


def _is_missing_browser_binary_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "executable doesn't exist",
            "executable does not exist",
            "playwright install",
            "browserType.launch".lower(),
            "please run the following command to download new browsers",
            "failed to launch browser",
        )
    )


def _search_lines_and_links(
    *,
    text: str,
    links: list[dict[str, str]],
    query: str,
    limit: int = 15,
) -> list[str]:
    needle = query.strip().lower()
    if not needle:
        return []
    matches: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        cleaned = " ".join(line.split())
        if not cleaned:
            continue
        if needle in cleaned.lower() and cleaned not in seen:
            seen.add(cleaned)
            matches.append(cleaned[:300])
            if len(matches) >= limit:
                return matches
    for link in links:
        combined = f"{link.get('text', '')} ({link.get('href', '')})".strip()
        if needle in combined.lower() and combined not in seen:
            seen.add(combined)
            matches.append(combined[:300])
            if len(matches) >= limit:
                break
    return matches


class BrowserAdapter(ABC):
    """Abstract injectable browser execution adapter."""

    @abstractmethod
    def execute(
        self,
        args: BrowserAgentArgs,
        *,
        allowed_private_hosts: Iterable[str] = (),
        dns_resolver: DNSResolver | None = None,
    ) -> dict[str, Any]:
        """Run a single isolated browser action and return a raw result dict."""

    def abort_active_sessions(self) -> int:
        """Optionally abort any in-flight browser sessions (Kill-Switch hook)."""
        return 0


class PlaywrightBrowserAdapter(BrowserAdapter):
    """Playwright Chromium adapter enforcing ephemeral isolated contexts and SSRF route guards."""

    def _missing_playwright_response(self, args: BrowserAgentArgs) -> dict[str, Any]:
        return {
            "supported": False,
            "isolated_profile": True,
            "headless": args.headless,
            "requested_url": args.url,
            "final_url": None,
            "title": None,
            "text": None,
            "truncated": False,
            "links": [],
            "matches": [],
            "clicked": False,
            "filled_fields": [],
            "submitted": False,
            "install_hint": PLAYWRIGHT_PACKAGE_INSTALL_HINT,
            "message": (
                "Biblioteka 'playwright' nie jest zainstalowana w środowisku backendu (.venv). "
                f"Zainstaluj ją poleceniem: `{PLAYWRIGHT_PACKAGE_INSTALL_HINT}`."
            ),
        }

    def _missing_binary_response(self, args: BrowserAgentArgs) -> dict[str, Any]:
        return {
            "supported": False,
            "isolated_profile": True,
            "headless": args.headless,
            "requested_url": args.url,
            "final_url": None,
            "title": None,
            "text": None,
            "truncated": False,
            "links": [],
            "matches": [],
            "clicked": False,
            "filled_fields": [],
            "submitted": False,
            "install_hint": PLAYWRIGHT_BINARY_INSTALL_HINT,
            "message": (
                "Przeglądarka Chromium dla Playwright nie jest pobrana. "
                f"Uruchom: `{PLAYWRIGHT_BINARY_INSTALL_HINT}`."
            ),
        }

    def execute(
        self,
        args: BrowserAgentArgs,
        *,
        allowed_private_hosts: Iterable[str] = (),
        dns_resolver: DNSResolver | None = None,
    ) -> dict[str, Any]:
        # Pre-flight SSRF check (fail-closed DNS before launching browser).
        assert_url_ssrf_safe(
            args.url,
            allowed_private_hosts=allowed_private_hosts,
            dns_resolver=dns_resolver,
            require_dns_resolution=True,
        )

        pw_mod = _safe_import("playwright.sync_api")
        if pw_mod is None or not hasattr(pw_mod, "sync_playwright"):
            return self._missing_playwright_response(args)

        timeout_ms = int(min(30.0, max(2.0, args.timeout_seconds)) * 1000)
        ssrf_violation: list[SSRFBlockedError] = []

        with pw_mod.sync_playwright() as pw:
            browser = None
            context = None
            page = None
            try:
                try:
                    # Strictly ephemeral launch: NEVER launch_persistent_context, NEVER user-data-dir.
                    browser = pw.chromium.launch(
                        headless=args.headless,
                        args=[
                            "--no-first-run",
                            "--no-default-browser-check",
                            "--disable-extensions",
                            "--disable-sync",
                        ],
                    )
                    with _ACTIVE_BROWSERS_LOCK:
                        _ACTIVE_BROWSERS.add(browser)
                except Exception as exc:
                    if _is_missing_browser_binary_error(exc):
                        return self._missing_binary_response(args)
                    raise ToolExecutionError(f"Nie udało się uruchomić izolowanej przeglądarki: {exc}") from exc

                # Fresh, clean isolated browser context: zero cookies, zero history, zero user storage.
                context = browser.new_context(
                    ignore_https_errors=False,
                    accept_downloads=False,
                    service_workers="block",
                )
                context.set_default_timeout(timeout_ms)
                context.set_default_navigation_timeout(timeout_ms)

                def _ssrf_route_guard(route: Any) -> None:
                    req_url = str(getattr(route.request, "url", "") or "")
                    try:
                        assert_url_ssrf_safe(
                            req_url,
                            allowed_private_hosts=allowed_private_hosts,
                            dns_resolver=dns_resolver,
                            require_dns_resolution=True,
                        )
                    except SSRFBlockedError as exc:
                        is_doc = getattr(route.request, "is_navigation_request", lambda: False)()
                        if is_doc and not ssrf_violation:
                            ssrf_violation.append(exc)
                        route.abort("blockedbyclient")
                        return
                    route.continue_()

                context.route("**/*", _ssrf_route_guard)
                page = context.new_page()

                try:
                    page.goto(args.url, wait_until="domcontentloaded", timeout=timeout_ms)
                except Exception as exc:
                    if ssrf_violation:
                        raise ssrf_violation[0] from exc
                    if "timeout" in str(exc).lower():
                        raise ToolExecutionError(
                            f"Przekroczono limit czasu ({args.timeout_seconds:.1f} s) ładowania strony."
                        ) from exc
                    raise ToolExecutionError(f"Błąd ładowania strony: {exc}") from exc

                if ssrf_violation:
                    raise ssrf_violation[0]

                final_url = str(page.url or args.url)
                assert_url_ssrf_safe(
                    final_url,
                    allowed_private_hosts=allowed_private_hosts,
                    dns_resolver=dns_resolver,
                    require_dns_resolution=True,
                )

                clicked = False
                filled_fields: list[str] = []
                submitted = False
                fallback_read = False
                fallback_query: str | None = None
                fallback_message: str | None = None

                if args.action == "click":
                    assert args.selector is not None
                    page.locator(args.selector).first.click(timeout=timeout_ms)
                    clicked = True
                elif args.action in ("fill_form", "submit_form"):
                    fields_to_fill: dict[str, str] = {}
                    if args.form_fields:
                        fields_to_fill.update(args.form_fields)
                    elif args.selector and args.value is not None:
                        fields_to_fill[args.selector] = args.value

                    bare_search_only = bool(fields_to_fill) and all(
                        k.strip().lower() in _BARE_SEARCH_SELECTORS for k in fields_to_fill
                    )
                    if bare_search_only:
                        candidate_loc = page.locator(_SEARCH_INPUT_CANDIDATE_SELECTOR)
                        count_fn = getattr(candidate_loc, "count", None)
                        matched_count = count_fn() if callable(count_fn) else 0
                        search_val = next(iter(fields_to_fill.values()), "")
                        if matched_count and matched_count > 0:
                            candidate_loc.first.fill(search_val, timeout=min(timeout_ms, 4000))
                            filled_fields.append(_SEARCH_INPUT_CANDIDATE_SELECTOR)
                            if args.action == "submit_form":
                                candidate_loc.first.press("Enter", timeout=min(timeout_ms, 4000))
                                submitted = True
                        else:
                            # Page has no search box matching bare 'q'/'search' — avoid a 15s timeout
                            # and fall back cleanly to extracting the loaded page text directly.
                            fallback_read = True
                            fallback_query = search_val
                            fallback_message = (
                                "Na stronie nie znaleziono pola wyszukiwania — "
                                "odczytano bezpośrednio treść tekstową strony."
                            )
                    else:
                        for field_sel, field_val in fields_to_fill.items():
                            page.locator(field_sel).first.fill(field_val, timeout=timeout_ms)
                            filled_fields.append(field_sel)

                        if args.action == "submit_form":
                            if args.selector:
                                page.locator(args.selector).first.click(timeout=timeout_ms)
                            elif filled_fields:
                                page.locator(filled_fields[-1]).first.press("Enter", timeout=timeout_ms)
                            submitted = True

                if ssrf_violation:
                    raise ssrf_violation[0]

                final_url = str(page.url or final_url)
                assert_url_ssrf_safe(
                    final_url,
                    allowed_private_hosts=allowed_private_hosts,
                    dns_resolver=dns_resolver,
                    require_dns_resolution=True,
                )

                title = str(page.title() or "")
                raw_text = ""
                try:
                    raw_text = str(page.inner_text("body", timeout=min(timeout_ms, 5000)) or "")
                except Exception:
                    raw_text = ""

                raw_links: list[dict[str, str]] = []
                if args.action in ("open_read", "read_page", "search_docs", "extract_links"):
                    try:
                        extracted = page.eval_on_selector_all(
                            "a[href]",
                            """els => els.slice(0, 120).map(a => ({
                                text: (a.innerText || a.textContent || '').trim().slice(0, 160),
                                href: a.href || a.getAttribute('href') || ''
                            }))""",
                        )
                        if isinstance(extracted, list):
                            for item in extracted[: args.max_links]:
                                if isinstance(item, dict) and item.get("href"):
                                    raw_links.append(
                                        {
                                            "text": str(item.get("text") or "").strip(),
                                            "href": str(item.get("href") or "").strip(),
                                        }
                                    )
                    except Exception:
                        raw_links = []

                matches = (
                    _search_lines_and_links(text=raw_text, links=raw_links, query=args.query or "")
                    if args.action == "search_docs"
                    else (
                        _search_lines_and_links(text=raw_text, links=raw_links, query=fallback_query or "")
                        if fallback_read and fallback_query
                        else []
                    )
                )

                return {
                    "supported": True,
                    "isolated_profile": True,
                    "headless": args.headless,
                    "requested_url": args.url,
                    "final_url": final_url,
                    "title": title,
                    "text": raw_text,
                    "links": raw_links,
                    "matches": matches,
                    "clicked": clicked,
                    "filled_fields": filled_fields,
                    "submitted": submitted,
                    "fallback_read": fallback_read,
                    "install_hint": None,
                    "message": fallback_message,
                }
            finally:
                if page is not None:
                    try:
                        page.close()
                    except Exception:
                        pass
                if context is not None:
                    try:
                        context.close()
                    except Exception:
                        pass
                if browser is not None:
                    try:
                        browser.close()
                    except Exception:
                        pass
