"""Listening TCP ports and, only after consent, ending the program that holds one."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="dev-ports",
    name="Porty deweloperskie",
    description="Pokazuje, które programy zajmują lokalne porty TCP. Program można zakończyć dopiero po Twojej zgodzie (R2).",
    author="AETHER",
    risk_level="R0",
    capabilities=["read_only", "process_control"],
    category="dev",
    icon="plug",
    host_services=["ports.list", "ports.kill"],
)

PORT = {"minimum": 1, "maximum": 65535}


@plugin.tool(
    name="list_ports",
    title="Zajęte porty",
    short_description="Pokazuje zajęte lokalne porty TCP z nazwą programu i numerem procesu.",
    examples=["sprawdź port 8765", "jakie porty są zajęte"],
    tags=["port", "porty", "tcp", "localhost", "proces", "serwer"],
    params={"port": Param("integer", "Numer portu; pusty = wszystkie", required=False, **PORT)},
)
def list_ports(port: int | None) -> dict[str, Any]:
    return host_request("ports.list", port=port)


@plugin.tool(
    name="kill_process",
    title="Zakończ program na porcie",
    short_description="Kończy program, który zajmuje podany port. Zawsze wymaga zgody; proces systemowy i AETHER są chronione.",
    tags=["zakończ", "ubij", "kill", "port", "proces"],
    params={"port": Param("integer", "Numer portu", **PORT), "pid": Param("integer", "Numer procesu (PID)", minimum=1)},
    sample_args={"port": 5173, "pid": 99999},
    risk_level="R2",
)
def kill_process(port: int, pid: int) -> dict[str, Any]:
    return host_request("ports.kill", port=port, pid=pid)


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
