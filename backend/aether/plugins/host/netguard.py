"""Network access of the host services: public addresses for feeds, private LAN addresses for the printer.

The name is resolved once and the connection goes to exactly the address that was checked, so a DNS answer that
changes in between (DNS rebinding) cannot lead to a local service. Redirects are followed by hand and every hop
is checked again.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit

import httpx

from aether.browser.ssrf import default_dns_resolver, is_blocked_ip, validate_url_ssrf
from aether.tools.models import ToolExecutionError

TIMEOUT_SECONDS = 5.0
MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
_HEADERS = {"User-Agent": "AETHER-local-assistant", "Accept-Encoding": "gzip, deflate"}
_LAN = tuple(ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_PORTS = frozenset({80, 443, 8080, 8443})

Resolver = Callable[[str], list[str]]


def client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """No proxies or credentials from the environment and no automatic redirects."""
    return httpx.Client(
        transport=transport, timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False, headers=_HEADERS
    )


def public_url_problem(url: str) -> str | None:
    """Checks that need no DNS; used when the user saves an address."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return "Nieprawidłowy adres."
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return "Podaj pełny adres http:// lub https://."
    if parts.username or parts.password:
        return "Adres nie może zawierać loginu ani hasła."
    if port not in _PORTS:
        return f"Port {port} jest niedozwolony."
    if "." not in parts.hostname and ":" not in parts.hostname:
        return "Adresy z sieci lokalnej są zablokowane."
    # Names are resolved and checked again right before every connection.
    check = validate_url_ssrf(url, dns_resolver=lambda _host: ["93.184.216.34"])
    return None if check.allowed else (check.blocked_reason or "Ten adres jest zablokowany.")


def _checked_address(url: str, resolver: Resolver) -> str:
    if problem := public_url_problem(url):
        raise ToolExecutionError(f"Zablokowano adres (ochrona SSRF): {problem}")
    host = urlsplit(url).hostname or ""
    try:
        addresses = resolver(host)
    except OSError as exc:
        raise ToolExecutionError(f"Nie znaleziono serwera {host}.") from exc
    if not addresses or any(is_blocked_ip(address)[0] for address in addresses):
        raise ToolExecutionError(f"Zablokowano adres (ochrona SSRF): {host} prowadzi do sieci lokalnej.")
    return addresses[0]


def fetch_public(http: httpx.Client, url: str, *, resolver: Resolver = default_dns_resolver) -> bytes:
    """GET a public page with a size limit."""
    for _hop in range(MAX_REDIRECTS + 1):
        address = _checked_address(url, resolver)
        parts = urlsplit(url)
        literal = f"[{address}]" if ":" in address else address
        pinned = httpx.URL(url).copy_with(host=literal)
        try:
            with http.stream(
                "GET", pinned, headers={"Host": parts.netloc}, extensions={"sni_hostname": parts.hostname}
            ) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                if response.status_code != 200:
                    raise ToolExecutionError(f"{parts.hostname} odpowiedział kodem {response.status_code}.")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise ToolExecutionError("Odpowiedź serwera jest za duża (limit 2 MB).")
                return bytes(body)
        except httpx.HTTPError as exc:
            raise ToolExecutionError(f"Brak odpowiedzi od {parts.hostname}.") from exc
    raise ToolExecutionError("Za dużo przekierowań.")


def lan_address_problem(address: str) -> str | None:
    """Only a literal private IPv4 address is accepted: no names, loopback, link-local or public addresses."""
    try:
        ip = ipaddress.IPv4Address(address.strip())
    except ValueError:
        return "Podaj adres IP drukarki, np. 192.168.1.50."
    if not any(ip in net for net in _LAN):
        return "Dozwolone są tylko adresy sieci domowej: 10.x.x.x, 172.16–31.x.x lub 192.168.x.x."
    return None
