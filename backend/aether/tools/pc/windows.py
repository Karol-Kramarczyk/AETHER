"""windows.window_manager and windows.workspaces: windows, monitors, saved layouts and virtual desktops."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from aether.computer.backend import AppWindow, Rect
from aether.computer.safety import is_own
from aether.config.logging_setup import redact_text
from aether.core.tasks.computer_commands import ACTIVE_WINDOW, fold
from aether.tools.deep_windows import short_window_name
from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolExecutionError, ToolSpec
from aether.tools.pc.common import Action, Args, PcServices, allow, deny, pc_tool, report, services, wait_until
from aether.tools.pc.system import Monitor
from aether.tools.ui_automation import classify_sensitive_window

_TOLERANCE_PX = 24
# Full-screen remote desktops and virtual machines take the system shortcuts for themselves.
_REMOTE = frozenset({"mstsc.exe", "msrdc.exe", "vmconnect.exe", "vmware.exe", "virtualboxvm.exe", "teamviewer.exe", "anydesk.exe"})


class WindowManagerArgs(Args):
    action: Literal["list", "focus", "minimize", "maximize", "restore", "snap"] = Field(..., description="Akcja na oknie.")
    window: str | None = Field(None, min_length=1, max_length=160, description="Program lub tytuł; puste = aktywne okno.")
    position: Literal["left", "right", "top", "bottom", "center", "move_next_monitor"] | None = Field(
        None, description="Miejsce dla akcji 'snap'."
    )
    monitor: int | None = Field(None, ge=1, le=16, description="Numer monitora dla 'snap' (1 = główny).")


class WorkspacesArgs(Args):
    action: Literal["save_layout", "list_layouts", "restore_layout", "undo_layout", "virtual_desktop"] = Field(..., description="Akcja.")
    name: str | None = Field(None, min_length=2, max_length=60, description="Nazwa układu okien.")
    desktop: Literal["next", "prev", "new"] | None = Field(None, description="Pulpit wirtualny dla 'virtual_desktop'.")


def _computer(ctx: ToolExecutionContext) -> Any:
    if ctx.computer is None:
        raise ToolExecutionError("To narzędzie działa tylko w Windows.")
    return ctx.computer


def _find(name: str | None, ctx: ToolExecutionContext) -> AppWindow:
    computer = _computer(ctx)
    asked = (name or ACTIVE_WINDOW).strip()
    active = fold(asked) in {fold(ACTIVE_WINDOW), "active window", "aktywne", "to okno"}
    window = computer.backend.user_window() if active else computer.find_window(asked, wait=2.0)
    found = window and next((item for item in computer.backend.app_windows() if item.window.hwnd == window.hwnd), None)
    if not found:
        raise ToolExecutionError(f"Nie znaleziono okna „{asked[:80]}”.")
    if is_own(found.window) and active:
        raise ToolExecutionError("Nie ma innego aktywnego okna.")
    return found


def _state(hwnd: int, ctx: ToolExecutionContext) -> AppWindow | None:
    return next((item for item in _computer(ctx).backend.app_windows() if item.window.hwnd == hwnd), None)


def _title(item: AppWindow) -> str:
    return redact_text(item.window.title)[:80] or item.window.process_name


def _number(pc: PcServices, hwnd: int, monitors: list[Monitor]) -> int:
    handle = pc.system.monitor_of(hwnd)
    return next((index for index, monitor in enumerate(monitors, 1) if monitor.handle == handle), 1)


# -- planning --------------------------------------------------------------------------------


def _plan_list(_args: WindowManagerArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return allow("Odczyt otwartych okien i monitorów.", "okna")


def _plan_window(args: WindowManagerArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    name = (args.window or ACTIVE_WINDOW).strip()
    if args.action == "focus" and not args.window:
        return deny("Podaj nazwę okna.")
    if args.action == "focus" and classify_sensitive_window(window_title=name).blocked:
        return deny("Zablokowano (R4): to okno jest wrażliwe.", name)
    if args.action == "snap" and args.position is None:
        return deny("Podaj miejsce okna: lewo, prawo, góra, dół, środek albo następny monitor.", name)
    effects = {
        "focus": "Przejście do okna.", "minimize": "Minimalizacja okna.", "maximize": "Maksymalizacja okna.",
        "restore": "Przywrócenie okna.", "snap": "Zmiana położenia okna.",
    }  # fmt: skip
    return allow(effects[args.action], name)


# -- windows ---------------------------------------------------------------------------------


def _list(_args: WindowManagerArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, backend = services(ctx), _computer(ctx).backend
    monitors, active = pc.system.monitors(), backend.active_window()
    states = {
        "normal": pc.say("zwykłe", "normal"), "maximized": pc.say("pełny ekran", "maximized"),
        "minimized": pc.say("zminimalizowane", "minimized"),
    }  # fmt: skip
    rows = []
    for item in backend.app_windows():
        window = item.window
        rows.append(
            {"title": _title(item), "process": window.process_name, "pid": window.pid, "state": item.state,
             "monitor": _number(pc, window.hwnd, monitors), "active": active is not None and active.hwnd == window.hwnd}
        )  # fmt: skip
    lines = [
        f"{'▸ ' if row['active'] else ''}{row['title']} · {row['process']} · PID {row['pid']} · monitor {row['monitor']} · "
        f"{states[row['state']]}"
        for row in rows
    ]
    return report(f"Otwarte okna: {len(rows)}. Monitory: {len(monitors)}.", lines, windows=rows, monitors=len(monitors))


def _remember(ctx: ToolExecutionContext) -> None:
    if ctx.workspaces is not None:
        ctx.workspaces.remember()


def _change(args: WindowManagerArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, computer = services(ctx), _computer(ctx)
    item = _find(args.window, ctx)
    window, name = item.window, short_window_name(item.window.title, item.window.process_name)
    if args.action == "focus":
        computer.focus(window)
        return report(f"Aktywne okno: {name}.", hwnd=window.hwnd)
    _remember(ctx)
    if args.action == "minimize":
        computer.backend.minimize(window.hwnd)
        return report(f"Zminimalizowano {name}.", hwnd=window.hwnd, wanted="minimized")
    if args.action == "maximize":
        monitors = pc.system.monitors()
        work = monitors[_number(pc, window.hwnd, monitors) - 1].work
        computer.backend.place(window.hwnd, work if item.state == "minimized" else window.rect, "maximized")
        return report(f"Zmaksymalizowano {name}.", hwnd=window.hwnd, wanted="maximized")
    pc.system.restore_window(window.hwnd)
    return report(f"Przywrócono {name}.", hwnd=window.hwnd, wanted="normal")


def _check_change(_args: WindowManagerArgs, output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    hwnd = output["hwnd"]
    if "wanted" not in output:
        active = _computer(ctx).backend.active_window()
        return None if active is not None and active.hwnd == hwnd else "Windows nie aktywował tego okna."
    done = wait_until(lambda: (now := _state(hwnd, ctx)) is not None and now.state == output["wanted"])
    return None if done else "Okno nie zmieniło stanu. Program mógł to zablokować."


def snap_rect(position: str, work: Rect, size: tuple[int, int]) -> Rect:
    """Where the visible part of the window should be inside the work area (without the taskbar)."""
    left, top, right, bottom = work
    middle_x, middle_y = (left + right) // 2, (top + bottom) // 2
    halves = {
        "left": (left, top, middle_x, bottom), "right": (middle_x, top, right, bottom),
        "top": (left, top, right, middle_y), "bottom": (left, middle_y, right, bottom),
    }  # fmt: skip
    if position in halves:
        return halves[position]
    width, height = min(size[0], right - left), min(size[1], bottom - top)
    x, y = left + (right - left - width) // 2, top + (bottom - top - height) // 2
    return x, y, x + width, y + height


def carry_over(rect: Rect, source: Rect, target: Rect) -> Rect:
    """The same relative place and size on another monitor, never larger than its work area."""
    scale_x = (target[2] - target[0]) / max(1, source[2] - source[0])
    scale_y = (target[3] - target[1]) / max(1, source[3] - source[1])
    width = min(round((rect[2] - rect[0]) * scale_x), target[2] - target[0])
    height = min(round((rect[3] - rect[1]) * scale_y), target[3] - target[1])
    x = min(max(target[0] + round((rect[0] - source[0]) * scale_x), target[0]), target[2] - width)
    y = min(max(target[1] + round((rect[1] - source[1]) * scale_y), target[1]), target[3] - height)
    return x, y, x + width, y + height


def _snap(args: WindowManagerArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, backend = services(ctx), _computer(ctx).backend
    item, monitors = _find(args.window, ctx), pc.system.monitors()
    window, name = item.window, short_window_name(item.window.title, item.window.process_name)
    now = _number(pc, window.hwnd, monitors)
    if args.monitor and args.monitor > len(monitors):
        raise ToolExecutionError(f"Nie ma monitora {args.monitor}. Wykryte monitory: {len(monitors)}.")
    moves_on = args.position == "move_next_monitor"
    if moves_on and len(monitors) < 2:
        raise ToolExecutionError("Wykryto tylko jeden monitor.")
    _remember(ctx)
    number = now % len(monitors) + 1 if moves_on else args.monitor or now
    source, target = monitors[now - 1].work, monitors[number - 1].work
    state = "normal"
    if item.state != "normal":
        if moves_on and item.state == "maximized":
            state = "maximized"
        else:
            pc.system.restore_window(window.hwnd)
            wait_until(lambda: (found := _state(window.hwnd, ctx)) is not None and found.state == "normal")
            window = (_state(window.hwnd, ctx) or item).window
    margins = (0, 0, 0, 0) if state == "maximized" else pc.system.frame_margins(window.hwnd)
    visible = tuple(edge + sign * margin for edge, sign, margin in zip(window.rect, (1, 1, -1, -1), margins, strict=True))
    if state == "maximized":
        place = target
    elif moves_on:
        place = carry_over(visible, source, target)
    else:
        place = snap_rect(str(args.position), target, (visible[2] - visible[0], visible[3] - visible[1]))
    outer = tuple(edge + sign * margin for edge, sign, margin in zip(place, (-1, -1, 1, 1), margins, strict=True))
    backend.place(window.hwnd, outer, state)
    data = {"hwnd": window.hwnd, "rect": list(outer), "monitor": number, "state": state}
    summary = f"Przeniesiono {name} na monitor {number}." if moves_on else f"Ustawiono {name} na monitorze {number}."
    return report(summary, **data)


def _check_snap(args: WindowManagerArgs, output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    pc, wanted = services(ctx), output["rect"]

    def placed() -> bool:
        now = _state(output["hwnd"], ctx)
        if now is None or now.state != output["state"]:
            return False
        monitors = pc.system.monitors()
        if _number(pc, output["hwnd"], monitors) != output["monitor"]:
            return False
        # A program can insist on its own size, so only the corner has to be right.
        corner = args.position in {"left", "right", "top", "bottom"} and output["state"] == "normal"
        return not corner or all(abs(now.window.rect[at] - wanted[at]) <= _TOLERANCE_PX for at in (0, 1))

    return None if wait_until(placed) else "Okno nie stanęło we wskazanym miejscu. Program mógł to zablokować."


# -- layouts and virtual desktops ------------------------------------------------------------


def _layout(ctx: ToolExecutionContext, name: str | None) -> dict[str, Any] | None:
    return next((item for item in ctx.workspaces.list() if fold(item["name"]) == fold(name or "")), None)


def _plan_layout(args: WorkspacesArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if ctx.workspaces is None:
        return deny("Układy okien działają tylko w Windows.")
    if args.action == "list_layouts":
        return allow("Odczyt zapisanych układów okien.", "układy okien")
    if args.action == "undo_layout":
        if not ctx.workspaces.can_undo():
            return deny("Nie ma zmiany układu okien, którą można cofnąć.")
        return allow("Powrót okien na miejsca sprzed ostatniej zmiany.", "okna programów")
    if not args.name:
        return deny("Podaj nazwę układu.")
    known = _layout(ctx, args.name)
    if args.action == "restore_layout":
        return allow("Ułożenie otwartych okien według zapisu. Nic nie zostanie zamknięte.", args.name) if known else deny(
            f"Nie ma układu „{args.name}”.", args.name
        )
    if known:
        return allow(
            "Zastąpienie zapisanego układu obecnym położeniem okien.", args.name, effective_risk_level=RiskLevel.R2,
            reversible_override=False,
        )  # fmt: skip
    return allow("Zapis położenia otwartych okien, bez ich tytułów.", args.name)


def _run_layout(args: WorkspacesArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    from aether.core.workspaces import WorkspaceError, WorkspaceInput

    if args.action == "list_layouts":
        saved = ctx.workspaces.list()
        lines = [f"{item['name']} · {item['window_count']} · {', '.join(item['programs'])}" for item in saved]
        return report(f"Zapisane układy okien: {len(saved)}.", lines, count=len(saved))
    if args.action == "undo_layout":
        return report(f"Cofnięto zmianę układu. Okna na dawnych miejscach: {ctx.workspaces.undo()['placed']}.")
    known = _layout(ctx, args.name)
    if args.action == "save_layout":
        payload = WorkspaceInput(
            name=str(args.name), volume=bool(known and known["volume"] is not None),
            preferences=bool(known and known["preferences"]),
        )  # fmt: skip
        try:
            ctx.workspaces.save(payload, known["id"] if known else None)
        except WorkspaceError as exc:
            raise ToolExecutionError(str(exc)) from exc
        saved = _layout(ctx, args.name)
        return report(f"Zapisano układ {args.name}. Okna: {saved['window_count'] if saved else 0}.")
    if known is None:
        raise ToolExecutionError(f"Nie ma układu „{args.name}”.")
    result = ctx.workspaces.restore(known["id"], wait=False)
    missing = f" Bez okna: {', '.join(result['missing'])}." if result["missing"] else ""
    return report(f"Przywrócono układ {known['name']}. Ułożone okna: {result['placed']}.{missing}")


def _check_layout(args: WorkspacesArgs, _output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    return None if args.action != "save_layout" or _layout(ctx, args.name) else "Układu nie ma w bazie."


def _plan_desktop(args: WorkspacesArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.desktop is None:
        return deny("Podaj pulpit: następny, poprzedni albo nowy.")
    names = {"next": "następny", "prev": "poprzedni", "new": "nowy"}
    return allow("Zmiana pulpitu wirtualnego.", names[args.desktop])


def _run_desktop(args: WorkspacesArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    system = services(ctx).system
    current, count = system.virtual_desktops()
    active = _computer(ctx).backend.active_window()
    if active is not None and active.process_name.lower() in _REMOTE:
        raise ToolExecutionError("Aktywny jest pulpit zdalny albo maszyna wirtualna. Przełącz się na inne okno i powtórz.")
    if (args.desktop == "next" and current == count - 1) or (args.desktop == "prev" and (current == 0 or count == 1)):
        raise ToolExecutionError("Nie ma kolejnego pulpitu w tę stronę.")
    system.switch_desktop(str(args.desktop))
    # Windows writes the new state down after the animation.
    wait_until(lambda: system.virtual_desktops() != (current, count), 2.0)
    now, total = system.virtual_desktops()
    return report(f"Pulpit wirtualny {(now or 0) + 1} z {total}.", before=[current, count])


def _check_desktop(args: WorkspacesArgs, output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    before, count = output["before"]
    now, total = services(ctx).system.virtual_desktops()
    changed = total == count + 1 if args.desktop == "new" else now != before
    return None if changed else "Windows nie zmienił pulpitu wirtualnego."


def build() -> tuple[ToolSpec, ...]:
    change = Action(RiskLevel.R1, _plan_window, _change, _check_change)
    layout = Action(RiskLevel.R1, _plan_layout, _run_layout, _check_layout)
    return (
        pc_tool(
            {
                "list": Action(RiskLevel.R0, _plan_list, _list), "focus": change, "minimize": change, "maximize": change,
                "restore": change, "snap": Action(RiskLevel.R1, _plan_window, _snap, _check_snap),
            },  # fmt: skip
            args_model=WindowManagerArgs,
            name="windows.window_manager",
            title="Okna i monitory",
            description=(
                "Lista okien z programem, PID i monitorem (R0); aktywacja, minimalizacja, maksymalizacja, przywrócenie "
                "i dokowanie okna, także na drugim monitorze (R1)."
            ),
            short_description="Okna: lista, przełącz, zmaksymalizuj, dokuj, drugi monitor",
            examples=("zmaksymalizuj spotify", "daj vs code na drugi monitor", "przypnij okno do góry", "move window to the next monitor"),
            tags=("okno", "monitor", "zmaksymalizuj", "przywróć okno", "góra", "dół", "window", "snap"),
        ),
        pc_tool(
            {
                "save_layout": layout, "list_layouts": Action(RiskLevel.R0, _plan_layout, _run_layout),
                "restore_layout": layout, "undo_layout": layout, "virtual_desktop": Action(RiskLevel.R1, _plan_desktop, _run_desktop, _check_desktop),
            },  # fmt: skip
            args_model=WorkspacesArgs,
            name="windows.workspaces",
            title="Układy okien i pulpity wirtualne",
            description=(
                "Zapisuje i przywraca położenie otwartych okien pod nazwą (R1, zastąpienie istniejącego R2), pokazuje "
                "zapisane układy (R0) i zmienia pulpit wirtualny (R1)."
            ),
            short_description="Zapis i przywrócenie układu okien, pulpity wirtualne",
            examples=("zapisz układ Programowanie", "pokaż zapisane układy", "następny pulpit", "save window layout"),
            tags=("układ okien", "layout", "pulpit wirtualny", "virtual desktop", "zapisz układ"),
        ),
    )
