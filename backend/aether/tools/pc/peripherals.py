"""windows.peripherals: monitors, Bluetooth and USB devices, and pages of Windows settings from a fixed list."""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import Field, field_validator

from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolSpec
from aether.tools.pc.common import Action, Args, allow, deny, pc_tool, report, services

SettingsPage = Literal[
    "ms-settings:sound", "ms-settings:bluetooth", "ms-settings:display", "ms-settings:network", "ms-settings:powersleep",
    "ms-settings:windowsupdate", "ms-settings:privacy-microphone", "ms-settings:appsfeatures",
]  # fmt: skip
SETTINGS_PAGES: tuple[str, ...] = get_args(SettingsPage)


class PeripheralsArgs(Args):
    action: Literal["list_peripherals", "open_windows_settings"] = Field(..., description="Akcja.")
    page: SettingsPage | None = Field(
        None,
        description="Strona ustawień Windows z listy dozwolonych.",
        json_schema_extra={"router_hint": "|".join(page.split(":")[1] for page in SETTINGS_PAGES)},
    )

    @field_validator("page", mode="before")
    @classmethod
    def _short_name(cls, value: Any) -> Any:
        """The router writes "sound"; only a page from the list becomes a full address."""
        return f"ms-settings:{value}" if isinstance(value, str) and f"ms-settings:{value}" in SETTINGS_PAGES else value


def _plan(args: PeripheralsArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "list_peripherals":
        return allow("Odczyt monitorów oraz urządzeń Bluetooth i USB.", "urządzenia")
    return allow("Otwarcie strony ustawień Windows.", args.page) if args.page else deny("Podaj stronę ustawień z listy dozwolonych.")


def _list(_args: PeripheralsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    monitors, devices = pc.system.monitors(), pc.system.devices()
    primary, secondary = pc.say("główny", "primary"), pc.say("dodatkowy", "secondary")
    on, off = pc.say("połączone", "connected"), pc.say("sparowane", "paired")
    screens = [
        {"name": item.name, "width": item.rect[2] - item.rect[0], "height": item.rect[3] - item.rect[1],
         "refresh_hz": item.refresh_hz, "primary": item.primary}
        for item in monitors
    ]  # fmt: skip
    lines = [
        f"{item['name']} · {item['width']}×{item['height']} · {item['refresh_hz'] or '?'} Hz · {primary if item['primary'] else secondary}"
        for item in screens
    ]
    for item in devices:
        battery = f" · {item['battery']}%" if item["battery"] is not None else ""
        kind = "Bluetooth" if item["kind"] == "bluetooth" else "USB"
        lines.append(f"{item['name']} · {kind} · {on if item['connected'] else off}{battery}")
    bluetooth = sum(item["kind"] == "bluetooth" for item in devices)
    text = f"Monitory: {len(screens)}. Bluetooth: {bluetooth}. USB: {len(devices) - bluetooth}."
    return report(text, lines, monitors=screens, devices=devices)


def _open(args: PeripheralsArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    services(ctx).system.open_settings(str(args.page))
    return report("Otwarto ustawienia Windows.", page=args.page)


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {"list_peripherals": Action(RiskLevel.R0, _plan, _list), "open_windows_settings": Action(RiskLevel.R1, _plan, _open)},
            args_model=PeripheralsArgs,
            name="windows.peripherals",
            title="Urządzenia i ustawienia Windows",
            description=(
                "Monitory z rozdzielczością i odświeżaniem oraz urządzenia Bluetooth i USB z baterią, jeśli Windows ją zna (R0); "
                "otwarcie strony ustawień Windows z zamkniętej listy (R1)."
            ),
            short_description="Monitory, Bluetooth, USB, bateria pada; otwórz ustawienia Windows",
            examples=("jakie urządzenia są podłączone", "otwórz ustawienia bluetooth", "ile baterii ma pad", "open sound settings"),
            tags=("bluetooth", "usb", "monitor", "bateria", "ustawienia windows", "devices", "settings"),
        ),
    )
