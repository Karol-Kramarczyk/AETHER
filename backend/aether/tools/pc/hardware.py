"""windows.hardware_net and windows.dev_ops: load, graphics card, network, ports and services."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from aether.ai.protocol import concise_process_spoken_summary
from aether.plugins.host import dev_ports
from aether.plugins.host.net_pulse import interfaces
from aether.tools.deep_windows import _query_nvidia_smi, _query_win32_display_devices, is_critical_process_name
from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolExecutionError, ToolSpec
from aether.tools.pc.common import Action, Args, allow, critical, deny, pc_tool, report, services, size_text

_SERVICES = ("Audiosrv", "AudioEndpointBuilder", "bthserv", "Dhcp", "Dnscache", "NlaSvc", "WlanSvc", "com.docker.service")
_DATABASES = ("postgresql", "mysql", "mariadb", "mssql", "mongodb", "redis")
_NORMAL_LOAD = 85


class HardwareArgs(Args):
    action: Literal["top_processes", "gpu_status", "network_status"] = Field(..., description="Co odczytać.")
    by: Literal["cpu", "ram"] = Field("ram", description="Kolejność procesów.")


class DevOpsArgs(Args):
    action: Literal["inspect_port", "free_port", "service_status"] = Field(..., description="Akcja.")
    port: int | None = Field(None, ge=1, le=65_535, description="Port TCP; puste = lista portów programistycznych.")
    service: str | None = Field(
        None,
        min_length=1,
        max_length=80,
        description="Nazwa lub alias usługi Windows (np. 'spooler', 'Print Spooler', 'wuauserv'); puste = lista głównych usług.",
    )


def _plan_read(args: HardwareArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    effects = {
        "top_processes": "Odczyt obciążenia przez procesy.", "gpu_status": "Odczyt stanu karty graficznej.",
        "network_status": "Odczyt połączenia i ping do routera w sieci domowej.",
    }  # fmt: skip
    return allow(effects[args.action], "ten komputer")


def _processes(args: HardwareArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    system = services(ctx).system
    system.load()  # the first reading only starts the counter
    rows = system.processes()
    processor, memory = system.load()
    key = "cpu" if args.by == "cpu" else "ram_mb"
    top = sorted(rows, key=lambda row: -row[key])[:10]
    lines = [f"{row['name']} · PID {row['pid']} · CPU {row['cpu']:.0f}% · RAM {size_text(row['ram_mb'] * 1024**2)}" for row in top]
    state = "Brak anomalii." if max(processor, memory) < _NORMAL_LOAD else "Obciążenie wysokie."
    english = services(ctx).language() == "en"
    spoken = concise_process_spoken_summary(top, sort_by=args.by, english=english)
    return report(f"Procesor: {processor:.0f}%. Pamięć: {memory:.0f}%. {state}", lines, processes=top, spoken_summary=spoken)


def _gpu(_args: HardwareArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    cards = _query_nvidia_smi()
    if not cards:
        names = [str(item.get("name")) for item in _query_win32_display_devices() or [] if item.get("name")]
        if not names:
            return report("Nie wykryto karty graficznej.", gpus=[])
        return report(f"Karta graficzna: {names[0]}. Temperatura i obciążenie niedostępne.", names, gpus=[])

    def number(value: int | None) -> str:
        return "?" if value is None else str(value)

    card = cards[0]
    used, total = (number(card[key]) for key in ("vram_used_mb", "vram_total_mb"))
    lines = [f"{item['name']} · {number(item['temperature_c'])}°C · {number(item['utilization_percent'])}%" for item in cards]
    text = (
        f"Karta graficzna: {card['name']}. Temperatura: {number(card['temperature_c'])}°C. "
        f"Obciążenie: {number(card['utilization_percent'])}%. VRAM: {used} z {total} MB."
    )
    return report(text, lines if len(cards) > 1 else None, gpus=cards)


def _network(_args: HardwareArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, network = services(ctx), interfaces()
    if not network["online"]:
        return report("Brak aktywnego połączenia sieciowego.", online=False)
    active, gateway, internet = network["interfaces"][0], pc.system.gateway(), pc.system.internet()
    ping = pc.system.ping(gateway) if gateway else None
    reach = {True: "Internet: dostępny.", False: "Internet: niedostępny.", None: "Internet: stan nieznany."}[internet]
    reply = f"Router: {ping} ms." if ping is not None else "Router nie odpowiada na ping."
    lines = [f"{item['name']} · {', '.join(item['ips'])} · {item['speed_mbps'] or '?'} Mb/s" for item in network["interfaces"]]
    text = f"Połączenie: {active['name']}, {active['ips'][0]}. {reach} {reply}"
    return report(text, lines, online=True, internet=internet, ping_ms=ping, interfaces=network["interfaces"])


def _row(port: int) -> dict[str, Any] | None:
    return next(iter(dev_ports.list_ports(port)["ports"]), None)


def _plan_port(args: DevOpsArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "service_status":
        return allow("Odczyt stanu usług Windows.", args.service or "usługi")
    if args.action == "inspect_port":
        return allow("Odczyt programów, które słuchają na portach TCP.", f"port {args.port}" if args.port else "porty")
    if args.port is None:
        return deny("Podaj numer portu.")
    row = _row(args.port)
    if row is None:
        return deny(f"Port {args.port} jest wolny.")
    label = f"{row['process']} (PID {row['pid']})"
    if row["pid"] is None or row["protected"] or is_critical_process_name(row["process"]):
        return critical("proces systemowy albo część AETHER-a nie może zostać zakończona.", label)
    services(ctx).hold("port", str(args.port), row["pid"])
    return allow(f"Zakończenie programu, który zajmuje port {args.port}. Niezapisane dane przepadną.", label, reversible_override=False)


def _inspect(args: DevOpsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    rows = dev_ports.development_ports() if args.port is None else dev_ports.list_ports(args.port)["ports"]
    lines = [f"{row['port']} · {row['process']} · PID {row['pid']} · {row['addresses']} · LISTEN" for row in rows]
    if args.port is None:
        return report(f"Porty programistyczne w użyciu: {len(rows)}.", lines, ports=rows)
    if not rows:
        return report(f"Port {args.port} jest wolny.", ports=[])
    return report(f"Port {args.port}: {rows[0]['process']}, PID {rows[0]['pid']}.", lines, ports=rows)


def _free(args: DevOpsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    port = int(args.port or 0)
    pid = services(ctx).take("port", str(port))
    row = dev_ports.holder(port, pid)  # the same program as on the consent card
    dev_ports.end_process(port, pid)
    return report(f"Zakończono {row['process']}, PID {pid}. Port {port} zwolniony.", pid=pid)


def _check_free(args: DevOpsArgs, output: dict[str, Any], _ctx: ToolExecutionContext) -> str | None:
    row = _row(int(args.port or 0))
    return "Program nadal zajmuje ten port." if row is not None and row["pid"] == output["pid"] else None


def _services(args: DevOpsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    try:
        if args.service:
            query_fn = getattr(pc.system, "query_service", None)
            if callable(query_fn):
                rows = sorted(query_fn(args.service), key=lambda row: row["label"].lower())
            else:
                needle = args.service.strip().lower()
                rows = [
                    row
                    for row in pc.system.services(_SERVICES + (args.service,), _DATABASES)
                    if needle in row["name"].lower() or needle in row["label"].lower()
                ]
        else:
            rows = sorted(pc.system.services(_SERVICES, _DATABASES), key=lambda row: row["label"].lower())
    except OSError as exc:
        raise ToolExecutionError("Windows nie udostępnił listy usług.") from exc
    if args.service and not rows:
        raise ToolExecutionError(f"Nie znaleziono usługi Windows „{args.service}”.")
    words = {"running": pc.say("działa", "running"), "stopped": pc.say("zatrzymana", "stopped")}
    canonical = {"running": "Running", "stopped": "Stopped"}
    lines = [f"{row['label']} ({row['name']}) · {words.get(row['status'], row['status'])}" for row in rows]
    if args.service and len(rows) == 1:
        row = rows[0]
        state_word = words.get(row["status"], row["status"])
        state_canon = canonical.get(row["status"], row["status"])
        summary = (
            f"Service {row['label']} ({row['name']}): {state_word} ({state_canon})."
            if pc.language() == "en"
            else f"Usługa {row['label']} ({row['name']}): {state_word} ({state_canon})."
        )
        spoken = (
            f"Service {row['label']} is {state_word}."
            if pc.language() == "en"
            else f"Usługa {row['label']} {state_word}."
        )
        return report(summary, lines, services=rows, spoken_summary=spoken)
    working = sum(row["status"] == "running" for row in rows)
    return report(f"Usługi: {len(rows)}. Działające: {working}.", lines, services=rows)


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {
                "top_processes": Action(RiskLevel.R0, _plan_read, _processes),
                "gpu_status": Action(RiskLevel.R0, _plan_read, _gpu),
                "network_status": Action(RiskLevel.R0, _plan_read, _network),
            },
            args_model=HardwareArgs,
            name="windows.hardware_net",
            title="Obciążenie, karta graficzna i sieć",
            description=(
                "Dziesięć najcięższych procesów, temperatura i pamięć karty graficznej oraz stan sieci z krótkim pingiem do "
                "routera (R0). Nic nie wysyła do internetu."
            ),
            short_description="Obciążenie procesora i pamięci, stan karty graficznej, stan sieci",
            examples=("raport systemu", "jaka jest temperatura karty graficznej", "czy działa internet", "system load report"),
            tags=("obciążenie", "temperatura", "vram", "ping", "internet", "raport systemu", "system report"),
        ),
        pc_tool(
            {
                "inspect_port": Action(RiskLevel.R0, _plan_port, _inspect),
                "free_port": Action(RiskLevel.R2, _plan_port, _free, _check_free),
                "service_status": Action(RiskLevel.R0, _plan_port, _services),
            },
            args_model=DevOpsArgs,
            name="windows.dev_ops",
            title="Porty i usługi",
            description=(
                "Program na porcie TCP i stan wybranych usług (R0); zwolnienie portu po zgodzie z nazwą i PID (R2). "
                "Procesy systemowe są zablokowane na stałe (R4)."
            ),
            short_description="Kto zajmuje port, zwolnij port, stan usług",
            examples=("co działa na porcie 5173", "zwolnij port 3000", "sprawdź status usługi spooler", "czy docker działa", "which process uses port 8080"),
            tags=("port", "localhost", "usługa", "usługi", "spooler", "status", "docker", "service", "dev server"),
        ),
    )
