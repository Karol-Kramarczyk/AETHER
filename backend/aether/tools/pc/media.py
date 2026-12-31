"""windows.media_capture: what is playing, the player's buttons and one-time reading of text from a window."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from aether.computer.safety import window_problem
from aether.config.logging_setup import redact_text
from aether.core import media_info
from aether.core.tasks.computer_commands import ACTIVE_WINDOW, fold
from aether.tools.deep_windows import resolve_platform_adapter
from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolExecutionError, ToolSpec
from aether.tools.pc.common import Action, Args, allow, critical, deny, pc_tool, report, services
from aether.tools.ui_automation import classify_sensitive_window
from aether.vision.ocr import LocalOCREngine

_MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
_LOGIN_PROBLEM = "To okno logowania lub haseł."


class MediaArgs(Args):
    action: Literal["media_now_playing", "media_control", "capture_window_text"] = Field(..., description="Akcja.")
    command: Literal["play_pause", "next", "previous", "stop"] | None = Field(None, description="Przycisk odtwarzacza.")
    window: str | None = Field(None, min_length=1, max_length=160, description="Okno do odczytu; puste = aktywne.")
    copy_text: bool = Field(False, description="Skopiuj odczytany tekst do schowka.")


def _plan_now(_args: MediaArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return allow("Odczyt tytułu i stanu odtwarzacza.", "odtwarzacz")


def _now(_args: MediaArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, state = services(ctx), media_info.details()
    if state is None:
        return report("Brak aktywnego odtwarzacza.", status=None)
    words = {
        "playing": pc.say("odtwarzanie", "playing"), "paused": pc.say("pauza", "paused"),
        "stopped": pc.say("zatrzymane", "stopped"),
    }  # fmt: skip
    title = " — ".join(part for part in (state["artist"], state["title"]) if part) or "?"
    lines = [title, " · ".join(part for part in (words[state["status"]], state["source"]) if part)]
    return report(f"Odtwarzacz: {redact_text(title)}.", lines, **state)


def _plan_control(args: MediaArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    if args.command is None:
        return deny("Podaj przycisk: odtwórz lub pauza, następny, poprzedni albo stop.")
    return allow("Sterowanie odtwarzaczem.", args.command)


def _control(args: MediaArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    command = str(args.command)
    accepted = media_info.control(command)
    if accepted is False:
        raise ToolExecutionError("Odtwarzacz odrzucił polecenie.")
    if accepted is None:
        # Players that do not report themselves to Windows still listen to the media keys.
        if ctx.computer is None:
            raise ToolExecutionError("Brak aktywnego odtwarzacza.")
        with ctx.computer.run() as run:
            run.tap_media(_MEDIA_KEYS[command])
        return report("Wysłano klawisz multimedialny. Brak odtwarzacza, który potwierdziłby wynik.", confirmed=False)
    return report("Odtwarzacz przyjął polecenie.", confirmed=True)


def _capture_window(args: MediaArgs, ctx: ToolExecutionContext) -> Any:
    name = (args.window or ACTIVE_WINDOW).strip()
    backend = ctx.computer.backend
    if fold(name) in {fold(ACTIVE_WINDOW), "active window"}:
        return backend.user_window()
    return ctx.computer.find_window(name, wait=1.0)


def _refusal(window: Any) -> str | None:
    """Passwords, banks and private windows are never read. Terminals may be: reading runs nothing."""
    if classify_sensitive_window(window_title=window.title, process_name=window.process_name).blocked:
        return "To okno jest wrażliwe (hasła, bank, tryb prywatny lub zabezpieczenia Windows)."
    return _LOGIN_PROBLEM if window_problem(window) == _LOGIN_PROBLEM else None


def _plan_capture(args: MediaArgs, ctx: ToolExecutionContext) -> ScopeAssessment:
    if ctx.computer is None:
        return deny("To narzędzie działa tylko w Windows.")
    window = _capture_window(args, ctx)
    if window is None:
        return deny("Nie znaleziono okna do odczytu.", args.window or ACTIVE_WINDOW)
    label = redact_text(window.title)[:80] or window.process_name
    if problem := _refusal(window):
        return critical(problem, window.process_name)
    return allow("Jednorazowy odczyt tekstu z okna na tym komputerze. Obraz nie jest zapisywany ani wysyłany.", label)


def _capture(args: MediaArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc, window = services(ctx), _capture_window(args, ctx)
    if window is None:
        raise ToolExecutionError("Nie znaleziono okna do odczytu.")
    if problem := _refusal(window):  # the window may have changed since the plan
        ctx.computer.on_blocked(f"Zablokowano (R4): {problem}")
        raise ToolExecutionError(f"Zablokowano (R4): {problem}")
    engine = LocalOCREngine()
    if not engine.is_available():
        raise ToolExecutionError("Brak lokalnego silnika OCR. Zainstaluj Tesseract.")
    result = engine.extract_text(pc.system.capture_window(window.hwnd))
    text = redact_text(result.text.strip())
    if not text:
        return report("W oknie nie znaleziono tekstu.", chars=0, copied=False)
    copied = args.copy_text and bool(resolve_platform_adapter(ctx).write_clipboard(text).get("written"))
    where = " Tekst jest w schowku." if copied else ""
    masked = " Dane wrażliwe zamaskowano." if text != result.text.strip() else ""
    summary = f"Odczytano tekst z okna {window.process_name}. Znaki: {len(text)}.{where}{masked}"
    return report(summary, text[:20_000].splitlines(), chars=len(text), copied=copied)


def _check_capture(args: MediaArgs, output: dict[str, Any], _ctx: ToolExecutionContext) -> str | None:
    if redact_text(output.get("content", "")) != output.get("content", ""):
        return "Wynik zawiera niezamaskowany sekret."
    return "Nie udało się skopiować tekstu do schowka." if args.copy_text and output["chars"] and not output["copied"] else None


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {
                "media_now_playing": Action(RiskLevel.R0, _plan_now, _now),
                "media_control": Action(RiskLevel.R1, _plan_control, _control),
                "capture_window_text": Action(RiskLevel.R1, _plan_capture, _capture, _check_capture),
            },
            args_model=MediaArgs,
            name="windows.media_capture",
            title="Odtwarzacz i tekst z okna",
            description=(
                "Podaje, co jest odtwarzane (R0), steruje odtwarzaczem i jednorazowo odczytuje tekst z okna lokalnym OCR "
                "bez zapisu obrazu (R1)."
            ),
            short_description="Co teraz gra, sterowanie odtwarzaczem, tekst z okna (OCR)",
            examples=("co teraz gra", "skopiuj tekst z aktywnego okna", "następny utwór", "what is playing"),
            tags=("muzyka", "utwór", "odtwarzacz", "ocr", "tekst z okna", "now playing"),
            timeout_seconds=40.0,
        ),
    )
