"""windows.audio_mixer and windows.audio_routing: volume of single programs, output device and microphone."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from aether.core.tasks.computer_commands import fold
from aether.tools.deep_windows import resolve_platform_adapter
from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolExecutionError, ToolSpec
from aether.tools.pc.catalog import match_score
from aether.tools.pc.common import Action, Args, allow, deny, pc_tool, report, services


_BROWSERS = frozenset({"chrome.exe", "firefox.exe", "msedge.exe", "opera.exe", "brave.exe", "vivaldi.exe"})
# What a game does not need. Everything else, above all the game itself and voice chats, keeps its sound.
_PLAYERS = frozenset(
    {"spotify.exe", "vlc.exe", "wmplayer.exe", "microsoft.media.player.exe", "itunes.exe", "applemusic.exe", "tidal.exe",
     "deezer.exe", "foobar2000.exe", "aimp.exe", "winamp.exe", "musicbee.exe", "mpc-hc64.exe", "netflix.exe"}
)  # fmt: skip
_HEADPHONES = ("sluchawk", "headphone", "headset", "earphone", "earbud", "airpod", "buds")


class MixerArgs(Args):
    action: Literal[
        "list_sessions", "set_app_volume", "mute_app", "unmute_app", "mute_background", "unmute_background"
    ] = Field(..., description="Akcja miksera.")
    app: str | None = Field(None, min_length=1, max_length=120, description="Program, np. 'spotify'.")
    percent: int | None = Field(None, ge=0, le=100, description="Głośność programu 0–100.")


class RoutingArgs(Args):
    action: Literal["list_devices", "set_default_output", "mic_status", "mic_mute", "mic_unmute"] = Field(
        ..., description="Akcja na urządzeniach dźwięku."
    )
    device: str | None = Field(None, min_length=2, max_length=120, description="Nazwa głośników lub słuchawek.")


def _plan_mixer(args: MixerArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "list_sessions":
        return allow("Odczyt programów, które używają dźwięku.", "mikser")
    if args.action == "mute_background":
        return allow("Wyciszenie przeglądarek i odtwarzaczy. Gry i rozmowy głosowe bez zmian.", "programy w tle")
    if args.action == "unmute_background":
        return allow("Włączenie dźwięku programom, które AETHER wyciszył w tle.", "programy w tle")
    if not args.app:
        return deny("Podaj nazwę programu.")
    if args.action == "set_app_volume" and args.percent is None:
        return deny("Podaj głośność od 0 do 100.", args.app)
    effects = {
        "set_app_volume": f"Głośność programu: {args.percent}%. Głośność główna bez zmian.",
        "mute_app": "Wyciszenie programu. Głośność główna bez zmian.",
        "unmute_app": "Włączenie dźwięku programu. Głośność główna bez zmian.",
    }
    return allow(effects[args.action], args.app)


def _sessions(ctx: ToolExecutionContext) -> list[dict[str, Any]]:
    """One row per program: browsers keep a session for every tab with sound."""
    pc, rows = services(ctx), {}
    for item in pc.system.audio_sessions():
        name = item["app"] or pc.say("Dźwięki systemowe", "System sounds")
        row = rows.setdefault(name, {**item, "app": name})
        row["active"] = row["active"] or item["active"]
    return sorted(rows.values(), key=lambda row: (not row["active"], row["app"].lower()))


def _program(name: str, ctx: ToolExecutionContext) -> str:
    """The process that plays sound now, found by the name people use; "the browser" is any browser with sound."""
    playing = [str(row["app"]) for row in _sessions(ctx) if row["app"].lower().endswith(".exe")]
    if fold(name).startswith("przegladark") or fold(name) == "browser":
        browser = next((item for item in playing if item.lower() in _BROWSERS), None)
        if browser:
            return browser
    best = max(playing, key=lambda item: match_score(name, item[:-4]), default=None)
    if best is None or not match_score(name, best[:-4]):
        raise ToolExecutionError(f"Program {name[:60]} nie używa teraz dźwięku.")
    return best


def _run_mixer(args: MixerArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    if args.action == "list_sessions":
        rows = _sessions(ctx)
        if not rows:
            return report("Żaden program nie używa teraz dźwięku.", sessions=[])
        muted = pc.say("wyciszony", "muted")
        lines = [f"{row['app']} · {row['volume']}%{f' · {muted}' if row['muted'] else ''}" for row in rows]
        return report(f"Programy z dźwiękiem: {len(rows)}.", lines, sessions=rows)
    if args.action in {"mute_background", "unmute_background"}:
        return _background(args.action == "mute_background", ctx)
    action = {"set_app_volume": "set", "mute_app": "mute", "unmute_app": "unmute"}[args.action]
    program = _program(str(args.app), ctx)
    state = resolve_platform_adapter(ctx).audio_control(action=action, volume=args.percent, app_name=program)
    if not state.get("supported"):
        raise ToolExecutionError("Sterowanie dźwiękiem jest niedostępne: brak biblioteki pycaw.")
    if state["muted"]:
        return report(f"Wyciszono program {program}.", program=program, volume=state["volume"], muted=True)
    return report(f"Głośność programu {program}: {state['volume']}%.", program=program, volume=state["volume"], muted=False)


def _background(mute: bool, ctx: ToolExecutionContext) -> dict[str, Any]:
    """Only programs silenced here get their sound back; one the user muted stays muted."""
    pc = services(ctx)
    playing = {str(row["app"]): row for row in _sessions(ctx)}
    if mute:
        chosen = [name for name, row in playing.items() if name.lower() in _BROWSERS | _PLAYERS and not row["muted"]]
    else:
        chosen = [name for name in playing if name.lower() in pc.muted_programs]
    adapter = resolve_platform_adapter(ctx)
    for name in chosen:
        if not adapter.audio_control(action="mute" if mute else "unmute", app_name=name).get("supported"):
            raise ToolExecutionError("Sterowanie dźwiękiem jest niedostępne: brak biblioteki pycaw.")
        if mute:
            pc.muted_programs.add(name.lower())
    if not mute:
        pc.muted_programs.clear()
    if not chosen:
        text = "Żaden program w tle nie używa dźwięku." if mute else "Nie było programów do przywrócenia."
        return report(text, programs=[])
    names = ", ".join(chosen)
    return report(f"Wyciszono w tle: {names}." if mute else f"Przywrócono dźwięk: {names}.", programs=chosen)


def _check_mixer(args: MixerArgs, output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    if args.action in {"mute_background", "unmute_background"}:
        muted = {row["app"] for row in _sessions(ctx) if row["muted"]}
        wrong = [name for name in output["programs"] if (name in muted) is not (args.action == "mute_background")]
        return f"Program {wrong[0]} nie przyjął zmiany głośności." if wrong else None
    now = resolve_platform_adapter(ctx).audio_control(action="get", app_name=output["program"])
    right = {
        "set_app_volume": abs(now["volume"] - (args.percent or 0)) <= 1, "mute_app": now["muted"], "unmute_app": not now["muted"],
    }[args.action]  # fmt: skip
    return None if right else "Program nie przyjął zmiany głośności."


def _plan_routing(args: RoutingArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.action == "set_default_output" and not args.device:
        return deny("Podaj nazwę głośników lub słuchawek.")
    effects = {
        "list_devices": "Odczyt urządzeń dźwięku.", "set_default_output": "Zmiana domyślnego wyjścia dźwięku.",
        "mic_status": "Odczyt stanu mikrofonu.", "mic_mute": "Wyciszenie mikrofonu w całym systemie, także dla AETHER-a.",
        "mic_unmute": "Włączenie mikrofonu w całym systemie.",
    }  # fmt: skip
    return allow(effects[args.action], args.device or ("mikrofon" if args.action.startswith("mic") else "urządzenia dźwięku"))


def _output(name: str, devices: list[dict[str, Any]]) -> dict[str, Any]:
    outputs = [item for item in devices if item["kind"] == "output"]

    if fold(name) in {"sluchawki", "headphones"}:  # any headphones, whatever their model is called
        worn = [item for item in outputs if any(word in fold(item["name"]) for word in _HEADPHONES)]
        if worn:
            return next((item for item in worn if item["default"]), worn[0])

    def score(item: dict[str, Any]) -> int:
        return 100 if fold(name) in fold(item["name"]) else match_score(name, item["name"])

    best = max(outputs, key=score, default=None)
    if best is None or not score(best):
        raise ToolExecutionError(f"Nie ma urządzenia „{name[:60]}”. Dostępne: {', '.join(item['name'] for item in outputs)}.")
    equal = [item for item in outputs if score(item) == score(best)]
    if len(equal) > 1:
        raise ToolExecutionError(f"Pasuje kilka urządzeń: {', '.join(item['name'] for item in equal)}. Podaj dokładniejszą nazwę.")
    return best


def _run_routing(args: RoutingArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    if args.action == "list_devices":
        devices = pc.system.audio_devices()
        kinds = {"output": pc.say("odtwarzanie", "playback"), "input": pc.say("nagrywanie", "recording")}
        default = pc.say("domyślne", "default")
        lines = [f"{item['name']} · {kinds[item['kind']]}{f' · {default}' if item['default'] else ''}" for item in devices]
        public = [{key: item[key] for key in ("name", "kind", "default")} for item in devices]
        return report(f"Urządzenia dźwięku: {len(devices)}.", lines, devices=public)
    if args.action == "set_default_output":
        device = _output(str(args.device), pc.system.audio_devices())
        if not device["default"]:
            pc.system.set_default_output(device["id"])
        return report(f"Domyślne wyjście dźwięku: {device['name']}.", device=device["name"])
    state = pc.system.microphone({"mic_mute": True, "mic_unmute": False}.get(args.action))
    if state["muted"]:
        return report(f"Mikrofon wyciszony: {state['name']}.", **state)
    return report(f"Mikrofon włączony: {state['name']}. Poziom {state['volume']}%.", **state)


def _check_routing(args: RoutingArgs, output: dict[str, Any], ctx: ToolExecutionContext) -> str | None:
    system = services(ctx).system
    if args.action == "set_default_output":
        now = next((item["name"] for item in system.audio_devices() if item["kind"] == "output" and item["default"]), None)
        return None if now == output["device"] else "Windows nie zmienił domyślnego wyjścia dźwięku."
    return None if system.microphone()["muted"] is (args.action == "mic_mute") else "Mikrofon nie zmienił stanu."


def build() -> tuple[ToolSpec, ...]:
    change = Action(RiskLevel.R1, _plan_mixer, _run_mixer, _check_mixer)
    route = Action(RiskLevel.R1, _plan_routing, _run_routing, _check_routing)
    read = Action(RiskLevel.R0, _plan_routing, _run_routing)
    return (
        pc_tool(
            {
                "list_sessions": Action(RiskLevel.R0, _plan_mixer, _run_mixer), "set_app_volume": change, "mute_app": change,
                "unmute_app": change, "mute_background": change, "unmute_background": change,
            },  # fmt: skip
            args_model=MixerArgs,
            name="windows.audio_mixer",
            title="Głośność programów",
            description="Programy używające dźwięku (R0) oraz głośność i wyciszenie jednego programu bez zmiany głośności głównej (R1).",
            short_description="Głośność i wyciszenie jednego programu",
            examples=("ustaw głośność discorda na 40", "wycisz przeglądarkę", "co teraz używa dźwięku", "mute spotify"),
            tags=("głośność programu", "wycisz program", "sesje audio", "app volume"),
        ),
        pc_tool(
            {"list_devices": read, "set_default_output": route, "mic_status": read, "mic_mute": route, "mic_unmute": route},
            args_model=RoutingArgs,
            name="windows.audio_routing",
            title="Urządzenia dźwięku i mikrofon",
            description="Lista głośników i mikrofonów oraz stan mikrofonu (R0); zmiana domyślnego wyjścia i wyciszenie mikrofonu (R1).",
            short_description="Wybór głośników lub słuchawek, wyciszenie mikrofonu",
            examples=("przełącz dźwięk na słuchawki", "wycisz mikrofon", "jakie mam urządzenia audio", "switch output to headphones"),
            tags=("słuchawki", "głośniki", "mikrofon", "wyjście dźwięku", "headphones", "microphone"),
        ),
    )
