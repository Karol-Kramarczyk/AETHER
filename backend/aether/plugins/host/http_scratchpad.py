"""Manual HTTP requests with the same address guard as the rest of AETHER.

A request is prepared in memory first. Consent, task history and logs only ever see its reference, method, host and
size, so a token typed into a header is never stored. Redirects are shown, not followed.
"""

from __future__ import annotations

import ipaddress
import json
import re
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from aether.browser.ssrf import is_blocked_ip
from aether.config.logging_setup import redact_text
from aether.config.secret_scan import looks_like_secret
from aether.plugins.host.netguard import Resolver, _checked_address
from aether.tools.models import ToolExecutionError

Method = Literal["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
MAX_RESPONSE = 512 * 1024
MAX_SHOWN = 60_000
TIMEOUT_SECONDS = 10.0
_OWN_PORTS = frozenset({8765, 5173, 1420, 1421})
_LOCAL = tuple(
    ipaddress.ip_network(net) for net in ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,80}$")
_SECRET_HEADER = re.compile(r"auth|cookie|token|secret|key|password|session|signature|credential", re.IGNORECASE)
_MANAGED_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "upgrade", "te", "trailer", "proxy-authorization"}
)
_HIDDEN = "••••••"


@dataclass(frozen=True, slots=True)
class Prepared:
    method: str
    url: str
    headers: dict[str, str]
    body: str


def parse_headers(text: str) -> dict[str, str]:
    """``Nazwa: wartość`` in each line."""
    headers: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        name, colon, value = line.partition(":")
        name, value = name.strip(), value.strip()
        if not colon or not _HEADER_NAME.match(name) or not value.isprintable():
            raise ToolExecutionError(f"Nieprawidłowy nagłówek: {name[:40] or '(pusty)'}. Format: Nazwa: wartość.")
        if name.lower() in _MANAGED_HEADERS:
            raise ToolExecutionError(f"Nagłówek {name} ustawia sam AETHER.")
        headers[name] = value
    if len(headers) > 40:
        raise ToolExecutionError("Najwyżej 40 nagłówków.")
    return headers


def mask_headers(headers: Any) -> list[dict[str, str]]:
    return [
        {"name": name, "value": _HIDDEN if _SECRET_HEADER.search(name) or looks_like_secret(value) else value[:500]}
        for name, value in headers.items()
    ]


def _shown_url(url: str) -> str:
    """Address without values of the query, which often carry keys."""
    parts = urlsplit(url)
    query = "&".join(f"{item.split('=', 1)[0]}=…" for item in parts.query.split("&") if item)
    return redact_text(f"{parts.scheme}://{parts.netloc}{parts.path}" + (f"?{query}" if query else ""))[:300]


class HttpScratchpad:
    def __init__(self, http: Callable[[], httpx.Client], resolver: Resolver, own_ports: Callable[[], set[int]]) -> None:
        self._http = http
        self._resolver = resolver
        self._own_ports = own_ports
        self._lock = threading.Lock()
        self._prepared: OrderedDict[str, Prepared] = OrderedDict()

    def _address(self, url: str, allow_local: bool) -> str:
        """The one address to connect to, checked just before the request."""
        try:
            parts = urlsplit(url)
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError as exc:
            raise ToolExecutionError("Nieprawidłowy adres.") from exc
        host = (parts.hostname or "").rstrip(".")
        if parts.scheme not in {"http", "https"} or not host or parts.username or parts.password:
            raise ToolExecutionError("Podaj pełny adres http:// lub https:// bez loginu i hasła.")
        if port in _OWN_PORTS | self._own_ports():
            raise ToolExecutionError(f"Zablokowano (R4): port {port} należy do AETHER-a.")
        if allow_local:
            try:
                addresses = ["127.0.0.1"] if host.lower() == "localhost" else self._resolver(host)
                found = [ipaddress.ip_address(item) for item in addresses]
            except (OSError, ValueError) as exc:
                raise ToolExecutionError(f"Nie znaleziono serwera {host}.") from exc
            plain = [getattr(ip, "ipv4_mapped", None) or ip for ip in found]
            if plain and all(any(ip.version == net.version and ip in net for net in _LOCAL) for ip in plain):
                return str(plain[0])
        address = _checked_address(url, self._resolver)
        if is_blocked_ip(address)[0]:
            raise ToolExecutionError("Zablokowano adres (ochrona SSRF).")
        return address

    def prepare(self, method: Method, url: str, headers: str, body: str, allow_local: bool) -> dict[str, Any]:
        """Check the request and keep it in memory; nothing is sent."""
        url = url.strip()
        if any(ord(char) <= 32 for char in url):
            raise ToolExecutionError("Adres nie może zawierać spacji.")
        parsed = parse_headers(headers)
        if body and method in SAFE_METHODS:
            raise ToolExecutionError(f"Metoda {method} nie wysyła treści.")
        self._address(url, allow_local)
        ref = uuid.uuid4().hex
        with self._lock:
            self._prepared[ref] = Prepared(method, url, parsed, body)
            while len(self._prepared) > 10:
                self._prepared.popitem(last=False)
        needs_consent = method not in SAFE_METHODS
        return {
            "ref": ref, "method": method, "url": _shown_url(url), "headers": mask_headers(parsed),
            "needs_consent": needs_consent, "summary": f"Gotowe do wysłania: {method} {_shown_url(url)}.",
        }  # fmt: skip

    def _get(self, ref: str) -> Prepared:
        with self._lock:
            request = self._prepared.get(ref)
        if request is None:
            raise ToolExecutionError("Żądanie wygasło. Przygotuj je ponownie.")
        return request

    def describe(self, ref: str) -> str:
        request = self._get(ref)
        size = len(request.body.encode("utf-8"))
        return f"Wysłanie {request.method} na adres {_shown_url(request.url)} ({size} B treści, nagłówków: {len(request.headers)})."

    def run(self, ref: str, allow_local: bool, *, changes_data: bool) -> dict[str, Any]:
        request = self._get(ref)
        if (request.method not in SAFE_METHODS) != changes_data:
            raise ToolExecutionError(f"Metoda {request.method} wymaga zgody." if not changes_data else "To żądanie nie wymaga zgody.")
        with self._lock:
            self._prepared.pop(ref, None)
        address = self._address(request.url, allow_local)
        parts = urlsplit(request.url)
        pinned = httpx.URL(request.url).copy_with(host=address)
        started = time.perf_counter()
        body, truncated = bytearray(), False
        try:
            with self._http() as http, http.stream(
                request.method, pinned, headers=request.headers | {"Host": parts.netloc},
                content=request.body.encode("utf-8") or None, timeout=TIMEOUT_SECONDS,
                extensions={"sni_hostname": parts.hostname},
            ) as response:  # fmt: skip
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_RESPONSE or time.perf_counter() - started > TIMEOUT_SECONDS:
                        truncated = True
                        break
        except httpx.HTTPError as exc:
            raise ToolExecutionError(f"Brak odpowiedzi od {parts.hostname} ({type(exc).__name__}).") from exc
        elapsed = round((time.perf_counter() - started) * 1000)
        kind = response.headers.get("content-type", "")
        raw = bytes(body[:MAX_RESPONSE])
        is_json = False
        if b"\x00" in raw[:1024]:
            text = f"[dane binarne, {len(raw)} B]"
        else:
            text = raw.decode(response.encoding or "utf-8", errors="replace")
            try:
                text, is_json = json.dumps(json.loads(text), ensure_ascii=False, indent=2), True
            except (ValueError, RecursionError):
                pass
            text = redact_text(text)
        shown = {"content": f"HTTP {response.status_code} {response.reason_phrase}\n\n{text[:MAX_SHOWN]}"} if changes_data else {}
        return shown | {
            "status": response.status_code, "reason": response.reason_phrase, "ms": elapsed, "url": _shown_url(request.url),
            "headers": mask_headers(response.headers), "body": text[:MAX_SHOWN], "is_json": is_json, "content_type": kind[:120],
            "size": len(raw), "truncated": truncated or len(text) > MAX_SHOWN,
            "summary": f"{request.method} {parts.hostname}: {response.status_code} w {elapsed} ms.",
        }  # fmt: skip
