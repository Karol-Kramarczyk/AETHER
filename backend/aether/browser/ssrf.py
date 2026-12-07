"""Strict SSRF protection for the Local Browser Agent (R4 unconditional block).

Enforces:
- Scheme allowlist: strictly ``http`` and ``https`` only (blocks ``file://``,
  ``javascript:``, ``data:``, ``chrome://``, ``about:``, ``ftp://``, etc.).
- Hostname denylist: ``localhost``, ``*.localhost``, ``*.local``, ``*.internal``,
  ``metadata.google.internal``, etc.
- IP literal & DNS resolution verification against loopback, link-local/metadata,
  RFC1918 private, CGNAT, unspecified, multicast, ULA, and IPv4-mapped IPv6 ranges.
- Numeric/octal/hex/short-form IPv4 obfuscation detection (e.g. ``2130706433``,
  ``0x7f000001``, ``127.1``, ``0177.0.0.1``).
- Optional backend-only ``allowed_private_hosts`` exception (NEVER controllable by LLM args).
"""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Callable, Iterable
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

DNSResolver = Callable[[str], list[str]]

ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})

BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata.goog",
        "metadata",
        "instance-data",
        "0.0.0.0",
    }
)

BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (
    ".localhost",
    ".local",
    ".localdomain",
    ".internal",
    ".home.arpa",
    ".lan",
    ".corp",
    ".intranet",
)

_BLOCKED_IPV4_NETWORKS: tuple[tuple[ipaddress.IPv4Network, str], ...] = (
    (ipaddress.ip_network("0.0.0.0/8"), "unspecified"),
    (ipaddress.ip_network("10.0.0.0/8"), "private_rfc1918"),
    (ipaddress.ip_network("100.64.0.0/10"), "cgnat"),
    (ipaddress.ip_network("127.0.0.0/8"), "loopback"),
    (ipaddress.ip_network("169.254.0.0/16"), "link_local_metadata"),
    (ipaddress.ip_network("172.16.0.0/12"), "private_rfc1918"),
    (ipaddress.ip_network("192.0.0.0/24"), "ietf_protocol"),
    (ipaddress.ip_network("192.0.2.0/24"), "documentation"),
    (ipaddress.ip_network("192.168.0.0/16"), "private_rfc1918"),
    (ipaddress.ip_network("198.18.0.0/15"), "benchmark"),
    (ipaddress.ip_network("198.51.100.0/24"), "documentation"),
    (ipaddress.ip_network("203.0.113.0/24"), "documentation"),
    (ipaddress.ip_network("224.0.0.0/4"), "multicast"),
    (ipaddress.ip_network("240.0.0.0/4"), "reserved"),
)

_BLOCKED_IPV6_NETWORKS: tuple[tuple[ipaddress.IPv6Network, str], ...] = (
    (ipaddress.ip_network("::/128"), "unspecified"),
    (ipaddress.ip_network("::1/128"), "loopback"),
    (ipaddress.ip_network("fc00::/7"), "ula_private"),
    (ipaddress.ip_network("fe80::/10"), "link_local"),
    (ipaddress.ip_network("ff00::/8"), "multicast"),
    (ipaddress.ip_network("fec0::/10"), "site_local"),
    (ipaddress.ip_network("2001:db8::/32"), "documentation"),
)

_NUMERIC_IPV4_PART_RE = re.compile(r"^(?:0x[0-9a-fA-F]+|0[0-7]*|[1-9][0-9]*)$")


class SSRFBlockedError(Exception):
    """Raised when a URL, DNS resolution, or redirect target violates SSRF R4 policy."""

    def __init__(self, reason: str, *, code: str = "ssrf_blocked") -> None:
        super().__init__(reason)
        self.code = code


class SSRFCheckResult(BaseModel):
    """Structured result of evaluating a URL against AETHER SSRF R4 policy."""

    model_config = ConfigDict(extra="forbid")

    allowed: bool
    normalized_url: str | None = None
    host: str | None = None
    resolved_ips: list[str] = Field(default_factory=list)
    blocked_reason: str | None = None
    blocked_code: str | None = None


def normalize_hostname(host: str) -> str:
    """Normalize a hostname to lowercase without brackets or trailing DNS root dot."""
    cleaned = host.strip().lower()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    return cleaned.rstrip(".")


def normalize_allowed_private_hosts(hosts: Iterable[str] | None) -> frozenset[str]:
    """Normalize backend-configured explicit private host allowlist entries."""
    if not hosts:
        return frozenset()
    result: set[str] = set()
    for raw in hosts:
        norm = normalize_hostname(str(raw))
        if norm:
            result.add(norm)
    return frozenset(result)


def _parse_c_numeric_part(part: str) -> int:
    lower = part.lower()
    if lower.startswith("0x"):
        return int(lower, 16)
    if len(lower) > 1 and lower.startswith("0"):
        return int(lower, 8)
    return int(lower, 10)


def _try_parse_obfuscated_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """Detect decimal/hex/octal/short-form IPv4 literals (e.g. 2130706433, 0x7f000001, 0177.0.0.1, 127.1)."""
    parts = host.split(".")
    if not (1 <= len(parts) <= 4):
        return None
    if not all(_NUMERIC_IPV4_PART_RE.match(p) for p in parts):
        return None
    try:
        vals = [_parse_c_numeric_part(p) for p in parts]
    except ValueError:
        return None
    if len(vals) == 1:
        num = vals[0]
        if 0 <= num <= 0xFFFFFFFF:
            return ipaddress.IPv4Address(num)
        return None
    if len(vals) == 2:
        if 0 <= vals[0] <= 0xFF and 0 <= vals[1] <= 0xFFFFFF:
            return ipaddress.IPv4Address((vals[0] << 24) | vals[1])
        return None
    if len(vals) == 3:
        if 0 <= vals[0] <= 0xFF and 0 <= vals[1] <= 0xFF and 0 <= vals[2] <= 0xFFFF:
            return ipaddress.IPv4Address((vals[0] << 24) | (vals[1] << 16) | vals[2])
        return None
    if all(0 <= v <= 0xFF for v in vals):
        return ipaddress.IPv4Address((vals[0] << 24) | (vals[1] << 16) | (vals[2] << 8) | vals[3])
    return None


def _parse_ip_literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    raw = host.strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    # Strip IPv6 zone identifier (e.g. fe80::1%eth0)
    if "%" in raw:
        raw = raw.split("%", 1)[0]
    try:
        return ipaddress.ip_address(raw)
    except ValueError:
        return _try_parse_obfuscated_ipv4(raw)


def classify_ip_address(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> tuple[bool, str | None]:
    """Return ``(blocked, category)`` if ``ip_obj`` is private, loopback, link-local, or non-global."""
    if isinstance(ip_obj, ipaddress.IPv6Address):
        # Unwrap IPv4-mapped IPv6 (e.g. ::ffff:127.0.0.1, ::ffff:169.254.169.254, ::ffff:10.0.0.1)
        if ip_obj.ipv4_mapped is not None:
            inner_blocked, inner_cat = classify_ip_address(ip_obj.ipv4_mapped)
            if inner_blocked:
                return True, f"ipv4_mapped_{inner_cat}"
            return False, None
        # Unwrap 6to4 / Teredo embedded IPv4
        if ip_obj.sixtofour is not None:
            inner_blocked, inner_cat = classify_ip_address(ip_obj.sixtofour)
            if inner_blocked:
                return True, f"sixtofour_{inner_cat}"
        if ip_obj.teredo is not None:
            for embedded in ip_obj.teredo:
                inner_blocked, inner_cat = classify_ip_address(embedded)
                if inner_blocked:
                    return True, f"teredo_{inner_cat}"
        for net, label in _BLOCKED_IPV6_NETWORKS:
            if ip_obj in net:
                return True, label
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
            or not ip_obj.is_global
        ):
            return True, "non_global_ipv6"
        return False, None

    for net, label in _BLOCKED_IPV4_NETWORKS:
        if ip_obj in net:
            return True, label
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        return True, "non_global_ipv4"
    return False, None


def is_blocked_ip(ip_str: str) -> tuple[bool, str | None]:
    """Parse ``ip_str`` and return ``(blocked, category)``."""
    parsed = _parse_ip_literal(ip_str)
    if parsed is None:
        return True, "invalid_ip"
    return classify_ip_address(parsed)


def default_dns_resolver(hostname: str) -> list[str]:
    """Resolve ``hostname`` to unique IP address strings via system ``socket.getaddrinfo``."""
    infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and isinstance(sockaddr[0], str):
            ip_str = sockaddr[0]
            if ip_str not in ips:
                ips.append(ip_str)
    return ips


def validate_url_ssrf(
    url: str,
    *,
    allowed_private_hosts: Iterable[str] | None = None,
    dns_resolver: DNSResolver | None = None,
    require_dns_resolution: bool = False,
) -> SSRFCheckResult:
    """Validate ``url`` against strict AETHER SSRF R4 rules (scheme, host, IP, and DNS).

    ``allowed_private_hosts`` MUST originate strictly from backend configuration /
    ``ToolExecutionContext``, never from LLM tool arguments.
    """
    raw = (url or "").strip()
    if not raw:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="empty_url",
            blocked_reason="Adres URL nie może być pusty.",
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return SSRFCheckResult(
            allowed=False,
            blocked_code="control_chars",
            blocked_reason="Adres URL zawiera niedozwolone znaki sterujące.",
        )

    try:
        parsed = urlparse(raw)
    except ValueError as exc:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="invalid_url",
            blocked_reason=f"Niepoprawny adres URL: {exc}",
        )

    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="blocked_scheme",
            blocked_reason=(
                f"Zablokowano schemat URL '{scheme or '(brak)'}' (R4 — SSRF). "
                "Dozwolone są wyłącznie adresy http:// i https://."
            ),
        )

    if parsed.username or parsed.password:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="embedded_credentials",
            blocked_reason=(
                "Zablokowano adres URL zawierający osadzone poświadczenia (user:pass@host) "
                "ze względów bezpieczeństwa (R4 — SSRF)."
            ),
        )

    raw_host = parsed.hostname
    if not raw_host:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="missing_host",
            blocked_reason="Adres URL musi zawierać poprawną nazwę hosta.",
        )

    # Validate port explicitly if present.
    try:
        _ = parsed.port
    except ValueError:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="invalid_port",
            blocked_reason="Adres URL zawiera nieprawidłowy numer portu.",
        )

    host = normalize_hostname(raw_host)
    if not host:
        return SSRFCheckResult(
            allowed=False,
            blocked_code="missing_host",
            blocked_reason="Adres URL nie zawiera prawidłowego hosta.",
        )

    allowlist = normalize_allowed_private_hosts(allowed_private_hosts)
    explicitly_allowed = host in allowlist

    # 1. Explicit private/local hostname denylist (unless explicitly allowlisted by backend config).
    if not explicitly_allowed:
        if host in BLOCKED_HOSTNAMES or any(host.endswith(suf) for suf in BLOCKED_HOST_SUFFIXES):
            return SSRFCheckResult(
                allowed=False,
                host=host,
                blocked_code="blocked_hostname",
                blocked_reason=(
                    f"Zablokowano dostęp do hosta lokalnego/wewnętrznego '{host}' (R4 — ochrona SSRF)."
                ),
            )

    # 2. Direct IP literal (including IPv4-mapped IPv6 and decimal/hex/octal obfuscations).
    ip_literal = _parse_ip_literal(host)
    if ip_literal is not None:
        if not explicitly_allowed:
            blocked, category = classify_ip_address(ip_literal)
            if blocked:
                return SSRFCheckResult(
                    allowed=False,
                    host=host,
                    resolved_ips=[str(ip_literal)],
                    blocked_code=f"blocked_ip:{category}",
                    blocked_reason=(
                        f"Zablokowano adres IP '{ip_literal}' ({category}) w ramach ochrony SSRF (R4)."
                    ),
                )
        return SSRFCheckResult(
            allowed=True,
            normalized_url=raw,
            host=host,
            resolved_ips=[str(ip_literal)],
        )

    # 3. DNS resolution verification (prevents DNS rebinding / domains resolving to internal IPs).
    if explicitly_allowed:
        return SSRFCheckResult(
            allowed=True,
            normalized_url=raw,
            host=host,
            resolved_ips=[],
        )

    resolver = dns_resolver or default_dns_resolver
    try:
        resolved_ips = list(resolver(host))
    except OSError as exc:
        if require_dns_resolution or dns_resolver is not None:
            return SSRFCheckResult(
                allowed=False,
                host=host,
                blocked_code="dns_resolution_failed",
                blocked_reason=(
                    f"Nie udało się zweryfikować adresu DNS dla hosta '{host}' ({exc}) — "
                    "połączenie zablokowane (fail-closed SSRF)."
                ),
            )
        return SSRFCheckResult(
            allowed=True,
            normalized_url=raw,
            host=host,
            resolved_ips=[],
        )

    if not resolved_ips:
        if require_dns_resolution or dns_resolver is not None:
            return SSRFCheckResult(
                allowed=False,
                host=host,
                blocked_code="dns_empty",
                blocked_reason=f"Host '{host}' nie zwrócił żadnego adresu IP w DNS (fail-closed SSRF).",
            )
        return SSRFCheckResult(
            allowed=True,
            normalized_url=raw,
            host=host,
            resolved_ips=[],
        )

    for ip_str in resolved_ips:
        blocked, category = is_blocked_ip(ip_str)
        if blocked:
            return SSRFCheckResult(
                allowed=False,
                host=host,
                resolved_ips=resolved_ips,
                blocked_code=f"dns_blocked_ip:{category}",
                blocked_reason=(
                    f"Zablokowano host '{host}': rekord DNS wskazuje na chroniony adres IP "
                    f"'{ip_str}' ({category}, ochrona SSRF R4)."
                ),
            )

    return SSRFCheckResult(
        allowed=True,
        normalized_url=raw,
        host=host,
        resolved_ips=resolved_ips,
    )


def assert_url_ssrf_safe(
    url: str,
    *,
    allowed_private_hosts: Iterable[str] | None = None,
    dns_resolver: DNSResolver | None = None,
    require_dns_resolution: bool = False,
) -> SSRFCheckResult:
    """Validate ``url`` and raise ``SSRFBlockedError`` if SSRF policy denies access."""
    check = validate_url_ssrf(
        url,
        allowed_private_hosts=allowed_private_hosts,
        dns_resolver=dns_resolver,
        require_dns_resolution=require_dns_resolution,
    )
    if not check.allowed:
        raise SSRFBlockedError(
            check.blocked_reason or "Adres URL został zablokowany przez ochronę SSRF (R4).",
            code=check.blocked_code or "ssrf_blocked",
        )
    return check
