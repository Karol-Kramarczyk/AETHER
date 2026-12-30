"""Network overview: interfaces of this computer, a DNS test and TCP connect times to hosts from the settings.

No packets are crafted, no program is started, and each host is tried on one fixed port, so this cannot scan ports.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from aether.browser.ssrf import is_blocked_ip
from aether.tools.models import ToolExecutionError

PORTS = (443, 80, 53)
TIMEOUT_SECONDS = 2.0
HISTORY = 40
_LAN = tuple(ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_HOST = re.compile(r"^(?P<host>[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?)(?::(?P<port>\d{1,5}))?$")
_VIRTUAL = re.compile(r"loopback|vethernet|virtualbox|vmware|bluetooth|isatap|teredo", re.IGNORECASE)


def parse_host(value: str) -> tuple[str, int]:
    match = _HOST.match(value.strip())
    if match is None:
        raise ValueError("podaj nazwę albo adres IPv4, np. dns.google:443")
    port = int(match["port"] or 443)
    if port not in PORTS:
        raise ValueError(f"dozwolone porty: {', '.join(map(str, PORTS))}")
    if match["host"].lower() == "localhost" or address_problem(match["host"], literal_only=True):
        raise ValueError("ten adres jest zablokowany")
    return match["host"].lower(), port


def address_problem(address: str, *, literal_only: bool = False) -> bool:
    """Public addresses and the home network are fine; loopback, link-local and metadata addresses are not."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return not literal_only
    if ip.version == 4 and any(ip in net for net in _LAN):
        return False
    return is_blocked_ip(address)[0]


def interfaces() -> dict[str, Any]:
    import psutil

    stats, found = psutil.net_if_stats(), []
    for name, addresses in psutil.net_if_addrs().items():
        state = stats.get(name)
        ips = [
            item.address for item in addresses
            if item.family == socket.AF_INET and not item.address.startswith(("127.", "169.254."))
        ]  # fmt: skip
        if state is None or not state.isup or not ips:
            continue
        found.append({"name": name, "ips": ips, "speed_mbps": state.speed or None, "virtual": bool(_VIRTUAL.search(name))})
    # The route Windows would pick; connecting a datagram socket sends nothing.
    active = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            active = probe.getsockname()[0]
    except OSError:
        pass
    for item in found:
        item["active"] = active in item["ips"]
    found.sort(key=lambda item: (not item["active"], item["virtual"], item["name"]))
    first = next((item for item in found if item["active"]), None)
    return {
        "interfaces": found,
        "online": first is not None,
        "summary": f"Aktywne połączenie: {first['name']} ({active})." if first else "Brak aktywnego połączenia sieciowego.",
    }


class NetPulse:
    def __init__(
        self,
        resolver: Callable[[str], list[str]],
        connect: Callable[..., socket.socket] = socket.create_connection,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._resolver = resolver
        self._connect = connect
        self._clock = clock
        self._history: dict[str, deque[float | None]] = {}

    def _measure(self, entry: str) -> dict[str, Any]:
        result: dict[str, Any] = {"host": entry, "address": None, "dns_ms": None, "connect_ms": None, "error": None}
        try:
            host, port = parse_host(entry)
        except ValueError as exc:
            return result | {"error": str(exc)}
        started = self._clock()
        try:
            addresses = self._resolver(host)
        except OSError:
            return result | {"error": "DNS nie zna tej nazwy albo nie odpowiada"}
        result["dns_ms"] = round((self._clock() - started) * 1000, 1)
        # IPv4 first: a home connection without IPv6 would look broken otherwise.
        address = next(iter(sorted(addresses, key=lambda item: ":" in item)), None)
        if address is None or address_problem(address):
            return result | {"error": "nazwa prowadzi do zablokowanego adresu"}
        result["address"] = address
        started = self._clock()
        try:
            self._connect((address, port), timeout=TIMEOUT_SECONDS).close()
        except OSError:
            return result | {"error": "brak odpowiedzi"}
        return result | {"connect_ms": round((self._clock() - started) * 1000, 1)}

    def measure(self, hosts: list[str]) -> dict[str, Any]:
        if not hosts:
            raise ToolExecutionError("Najpierw podaj hosty w ustawieniach wtyczki.")
        with ThreadPoolExecutor(max_workers=6) as pool:
            rows = list(pool.map(self._measure, hosts))
        self._history = {host: past for host, past in self._history.items() if host in hosts}
        for row in rows:
            past = self._history.setdefault(row["host"], deque(maxlen=HISTORY))
            past.append(row["connect_ms"])
            row["history"] = list(past)
        good = [row["connect_ms"] for row in rows if row["connect_ms"] is not None]
        text = f"Odpowiada {len(good)} z {len(rows)} hostów" + (f", najszybszy w {min(good):.0f} ms." if good else ".")
        return {"hosts": rows, "summary": text}
