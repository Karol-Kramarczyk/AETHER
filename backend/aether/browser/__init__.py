"""AETHER 1.2 Local Browser Agent package (isolated Playwright + strict SSRF R4 protection)."""

from aether.browser.adapter import (
    PLAYWRIGHT_BINARY_INSTALL_HINT,
    PLAYWRIGHT_PACKAGE_INSTALL_HINT,
    BrowserAdapter,
    PlaywrightBrowserAdapter,
)
from aether.browser.models import (
    MUTATING_BROWSER_ACTIONS,
    READ_ONLY_BROWSER_ACTIONS,
    BrowserAction,
    BrowserActionPreview,
    BrowserAgentArgs,
    BrowserAgentResult,
    BrowserLink,
)
from aether.browser.ssrf import (
    DNSResolver,
    SSRFBlockedError,
    SSRFCheckResult,
    assert_url_ssrf_safe,
    is_blocked_ip,
    normalize_allowed_private_hosts,
    validate_url_ssrf,
)
from aether.browser.tool import (
    build_browser_tools,
    redact_and_truncate,
    redact_browser_args_for_storage,
    redact_browser_text,
    resolve_browser_adapter,
)

__all__ = [
    "BrowserAction",
    "BrowserActionPreview",
    "BrowserAdapter",
    "BrowserAgentArgs",
    "BrowserAgentResult",
    "BrowserLink",
    "DNSResolver",
    "MUTATING_BROWSER_ACTIONS",
    "PLAYWRIGHT_BINARY_INSTALL_HINT",
    "PLAYWRIGHT_PACKAGE_INSTALL_HINT",
    "PlaywrightBrowserAdapter",
    "READ_ONLY_BROWSER_ACTIONS",
    "SSRFBlockedError",
    "SSRFCheckResult",
    "assert_url_ssrf_safe",
    "build_browser_tools",
    "is_blocked_ip",
    "normalize_allowed_private_hosts",
    "redact_and_truncate",
    "redact_browser_args_for_storage",
    "redact_browser_text",
    "resolve_browser_adapter",
    "validate_url_ssrf",
]
