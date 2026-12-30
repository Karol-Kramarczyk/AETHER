"""Computer Control tools (R1/R2) registered in the Tool Registry."""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from aether.computer.backend import Window
from aether.computer.control import ComputerControl
from aether.computer.safety import GLOBAL_SHORTCUTS, is_own, parse_shortcut, text_problem, window_problem
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)
from aether.tools.path_security import is_secret_file, resolve_within_roots
from aether.tools.ui_automation import classify_sensitive_window, redact_ui_text

INPUT_SCOPE = "computer/input"
MEDIA_KEYS = {
    "play_pause": (0xB3, "Odtwarzanie/pauza"), "next": (0xB0, "Następny utwór"), "previous": (0xB1, "Poprzedni utwór"),
    "stop": (0xB2, "Zatrzymanie odtwarzania"), "volume_up": (0xAF, "Głośniej"), "volume_down": (0xAE, "Ciszej"),
    "mute": (0xAD, "Wyciszenie/przywrócenie dźwięku"),
}  # fmt: skip
_MAX_URL_QUERY = 200


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OpenUrlArgs(_Args):
    url: str = Field(..., min_length=8, max_length=2000, description="Adres http:// lub https://.")


class MediaArgs(_Args):
    action: Literal["play_pause", "next", "previous", "stop", "volume_up", "volume_down", "mute"] = Field(
        ..., description="Klawisz multimedialny."
    )
    times: int = Field(default=1, ge=1, le=10, description="Ile razy nacisnąć (głośność zmienia się o ok. 2%).")


class MouseArgs(_Args):
    action: Literal["click", "double_click", "right_click", "drag", "scroll"] = Field(..., description="Akcja myszy.")
    x: int | None = Field(default=None, ge=-20000, le=20000, description="Piksel ekranu w poziomie.")
    y: int | None = Field(default=None, ge=-20000, le=20000, description="Piksel ekranu w pionie.")
    to_x: int | None = Field(default=None, ge=-20000, le=20000, description="Cel przeciągania w poziomie.")
    to_y: int | None = Field(default=None, ge=-20000, le=20000, description="Cel przeciągania w pionie.")
    amount: int = Field(default=-3, ge=-20, le=20, description="Przewijanie: ujemne w dół, dodatnie w górę.")


class TypeTextArgs(_Args):
    text: str = Field(..., min_length=1, max_length=4000, description="Tekst do wpisania.")
    window: str | None = Field(
        default=None, min_length=2, max_length=160, description="Okno docelowe (nazwa programu lub tytuł)."
    )


class HotkeyArgs(_Args):
    keys: str = Field(..., min_length=1, max_length=40, description="Skrót, np. ctrl+s, ctrl+l, alt+tab, win+d.")
    window: str | None = Field(default=None, min_length=2, max_length=160, description="Okno docelowe.")


class FilesArgs(_Args):
    action: Literal["list", "mkdir", "copy", "move", "rename"] = Field(..., description="Operacja na plikach.")
    path: str = Field(default=".", min_length=1, max_length=400, description="Ścieżka w wybranym katalogu.")
    target: str | None = Field(default=None, min_length=1, max_length=400, description="Cel lub nowa nazwa.")


def _control(ctx: ToolExecutionContext) -> ComputerControl:
    assert isinstance(ctx.computer, ComputerControl)
    return ctx.computer


def _available(ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return (True, None) if ctx.computer is not None else (False, "Obsługa komputera działa tylko w Windows.")


def _denied(scope: str, target: str, reason: str) -> ScopeAssessment:
    return ScopeAssessment(
        allowed=False, scope_path=scope, target_resources=(target,), expected_effect="Zablokowano.", denial_reason=reason
    )


def _critical(target: str, problem: str) -> ScopeAssessment:
    return ScopeAssessment(
        allowed=False,
        scope_path=INPUT_SCOPE,
        target_resources=(target,),
        expected_effect="Zablokowano.",
        denial_reason=f"Zablokowano (R4): {problem}",
        effective_risk_level=RiskLevel.R4,
    )


def _verified(_args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext) -> VerificationOutcome:
    done = output.get("done") is True
    return VerificationOutcome(done, "Wykonano wszystkie zdarzenia." if done else "Nie potwierdzono wykonania.")


# -- open_url --------------------------------------------------------------------------------


def _url_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, OpenUrlArgs)
    url = args.url.strip()
    try:
        parts = urlsplit(url)
        host, _port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return _denied("computer/url", "url", "Nieprawidłowy adres.")
    if parts.scheme not in {"http", "https"} or not host or any(char.isspace() or ord(char) < 32 for char in url):
        return _denied("computer/url", "url", "Dozwolone są tylko adresy http:// i https://.")
    if parts.username is not None or parts.password is not None or redact_ui_text(url)[1]:
        return _denied("computer/url", host, "Adres zawiera dane logowania lub token.")
    try:
        private = not ipaddress.ip_address(host).is_global
    except ValueError:
        private = "." not in host or host.endswith((".local", ".localhost", ".internal", ".lan"))
    # A local device or a long query could change settings or carry data out, so the user looks at it first.
    risky = private or len(parts.query) > _MAX_URL_QUERY
    return ScopeAssessment(
        allowed=True,
        scope_path="computer/url",
        target_resources=(url[:300],),
        expected_effect=f"Otwarcie {host} w domyślnej przeglądarce.",
        effective_risk_level=RiskLevel.R2 if risky else None,
    )


def _url_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, OpenUrlArgs)
    _control(ctx).backend.open_url(args.url.strip())
    return {"done": True, "summary": f"Otwarto {urlsplit(args.url.strip()).hostname} w przeglądarce."}


# -- media -----------------------------------------------------------------------------------


def _media_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, MediaArgs)
    return ScopeAssessment(
        allowed=True,
        scope_path="computer/media",
        target_resources=(args.action,),
        expected_effect=f"{MEDIA_KEYS[args.action][1]} (klawisz multimedialny).",
    )


def _media_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, MediaArgs)
    code, label = MEDIA_KEYS[args.action]
    with _control(ctx).run() as run:
        for _ in range(args.times):
            run.tap_media(code)
            run.pause(0.03)
    return {"done": True, "summary": f"{label}: wysłano klawisz multimedialny."}


# -- mouse, text, shortcuts ------------------------------------------------------------------


def _key_of(args: BaseModel) -> str:
    return json.dumps(args.model_dump(), sort_keys=True, ensure_ascii=False)


def _input_target(
    args: BaseModel, ctx: ToolExecutionContext, name: str | None
) -> tuple[Window | None, ScopeAssessment | None]:
    """The window that will get the input as of now, or a hard block."""
    control = _control(ctx)
    if name is not None:
        if classify_sensitive_window(window_title=name, process_name=name).blocked:
            return None, _critical("wrażliwe okno", "To okno jest wrażliwe.")
        window = control.find_window(name)
    else:
        window = control.backend.user_window()
    control.remember_target(_key_of(args), window)
    # A named window may be opened by an earlier step; it is checked again right before the action.
    if window is not None and (problem := window_problem(window)):
        return None, _critical("wrażliwe okno", problem)
    return window, None


def _label(window: Window | None, name: str | None) -> str:
    return (window.title[:80] if window else name) or "aktywne okno"


def _mouse_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, MouseArgs)
    control = _control(ctx)
    points = [(args.x, args.y)]
    if args.action == "drag":
        points.append((args.to_x, args.to_y))
    elif args.action == "scroll" and args.x is None and args.y is None:
        points = []
    for x, y in points:
        if x is None or y is None:
            return _denied(INPUT_SCOPE, args.action, "Podaj współrzędne x i y (oraz to_x i to_y dla przeciągania).")
        if not control.on_screen(x, y):
            return _denied(INPUT_SCOPE, args.action, f"Punkt ({x}, {y}) leży poza ekranem.")
        if control.in_corner((x, y)):
            return _denied(INPUT_SCOPE, args.action, "Róg ekranu jest zarezerwowany dla awaryjnego zatrzymania.")
    window, blocked = _input_target(args, ctx, None)
    if blocked:
        return blocked
    if points and (under := control.backend.window_at(*points[0])) is not None:  # type: ignore[arg-type]
        if not is_own(under):
            if problem := window_problem(under):
                return _critical("wrażliwe okno", problem)
            window = under
    names = {
        "click": "Kliknięcie", "double_click": "Dwukrotne kliknięcie", "right_click": "Kliknięcie prawym przyciskiem",
        "drag": "Przeciągnięcie", "scroll": "Przewinięcie",
    }  # fmt: skip
    where = " → ".join(f"({x}, {y})" for x, y in points)
    return ScopeAssessment(
        allowed=True,
        scope_path=INPUT_SCOPE,
        target_resources=(_label(window, None),),
        expected_effect=f"{names[args.action]} {where} w oknie „{_label(window, None)}”.".replace("  ", " "),
    )


def _mouse_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, MouseArgs)
    control = _control(ctx)
    with control.run() as run:
        if args.x is None or args.y is None:
            left, top, right, bottom = run.target(None, control.approved_target(_key_of(args))).rect
            x, y = (left + right) // 2, (top + bottom) // 2
        else:
            x, y = args.x, args.y
        if args.action == "scroll":
            run.scroll(x, y, args.amount)
        elif args.action == "drag":
            assert args.to_x is not None and args.to_y is not None
            run.drag((x, y), (args.to_x, args.to_y))
        else:
            run.click(
                x, y, button="right" if args.action == "right_click" else "left",
                times=2 if args.action == "double_click" else 1,
            )  # fmt: skip
    done = {"scroll": "Przewinięto", "drag": "Przeciągnięto element"}.get(args.action, "Kliknięto")
    return {"done": True, "summary": f"{done} w punkcie ({x}, {y})."}


def _type_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, TypeTextArgs)
    if problem := text_problem(args.text):
        return _critical("tekst", problem)
    window, blocked = _input_target(args, ctx, args.window)
    if blocked:
        return blocked
    preview = args.text if len(args.text) <= 200 else f"{args.text[:200]}… ({len(args.text)} znaków)"
    label = _label(window, args.window)
    return ScopeAssessment(
        allowed=True,
        scope_path=INPUT_SCOPE,
        target_resources=(label,),
        expected_effect=f"Wpisanie w oknie „{label}”: {preview}",
    )


def _type_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, TypeTextArgs)
    control = _control(ctx)
    with control.run() as run:
        window = run.target(args.window, control.approved_target(_key_of(args)))
        run.paste(args.text)
    return {"done": True, "summary": f"Wpisano {len(args.text)} znaków w oknie „{window.title[:80]}”."}


def _hotkey_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, HotkeyArgs)
    try:
        shortcut = "+".join(parse_shortcut(args.keys))
    except ValueError as exc:
        return _critical(args.keys, str(exc))
    if shortcut in GLOBAL_SHORTCUTS:
        label = "cały pulpit"
    else:
        window, blocked = _input_target(args, ctx, args.window)
        if blocked:
            return blocked
        label = _label(window, args.window)
    return ScopeAssessment(
        allowed=True,
        scope_path=INPUT_SCOPE,
        target_resources=(label,),
        expected_effect=f"Naciśnięcie {shortcut} ({label}).",
    )


def _hotkey_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, HotkeyArgs)
    keys = parse_shortcut(args.keys)
    control, shortcut = _control(ctx), "+".join(keys)
    everywhere = shortcut in GLOBAL_SHORTCUTS
    with control.run() as run:
        if not everywhere:
            run.target(args.window, control.approved_target(_key_of(args)))
        run.shortcut(keys, everywhere=everywhere)
        run.pause(0.15)
    return {"done": True, "summary": f"Naciśnięto {shortcut}."}


# -- files -----------------------------------------------------------------------------------


def files_root_problem(root: Path) -> str | None:
    """Why this directory cannot be opened to file operations, or None when it can."""
    if not root.is_absolute() or str(root).startswith("\\\\") or not root.is_dir():
        return "Podaj pełną ścieżkę istniejącego katalogu na tym komputerze."
    root = root.resolve()
    if root == Path(root.anchor) or root == Path.home().resolve() or root in Path.home().resolve().parents:
        return "Wybierz konkretny podkatalog, a nie cały dysk lub profil użytkownika."
    system = [os.environ.get(name) for name in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")]
    for raw in filter(None, system):
        if root.is_relative_to(Path(raw).resolve()):
            return "To katalog systemowy."
    if any(part.lower() == "appdata" or part.startswith(".") for part in root.parts):
        return "Katalogi AppData i ukryte są niedostępne."
    return None


def _file_paths(args: FilesArgs, root: Path) -> tuple[Path, Path | None] | str:
    """Resolved source and target inside the root, or the reason to refuse."""
    source = resolve_within_roots(args.path, default_base=root, allowed_roots=(root,))
    if source is None:
        return "Ścieżka wychodzi poza wybrany katalog."
    if args.action == "list":
        return (source, None) if source.is_dir() else "Nie ma takiego katalogu."
    if args.action == "mkdir":
        return (source, None) if not source.exists() else "Taki katalog już istnieje."
    if not args.target:
        return "Podaj cel operacji (target)."
    if args.action == "rename":
        if Path(args.target).name != args.target:
            return "Nowa nazwa nie może zawierać ścieżki."
        target = resolve_within_roots(args.target, default_base=source.parent, allowed_roots=(root,))
    else:
        target = resolve_within_roots(args.target, default_base=root, allowed_roots=(root,))
        if target is not None and target.is_dir():
            target = target / source.name
    if target is None or source == root.resolve():
        return "Ścieżka wychodzi poza wybrany katalog."
    if not source.exists():
        return "Plik źródłowy nie istnieje."
    if is_secret_file(source) or is_secret_file(target):
        return "Pliki z kluczami i hasłami są niedostępne."
    if source.is_dir() and args.action == "copy":
        return "Kopiować można tylko pojedyncze pliki."
    if target.exists():
        return "Plik docelowy już istnieje — nadpisywanie jest zablokowane."
    if source.is_dir() and target.is_relative_to(source):
        return "Nie można przenieść katalogu do niego samego."
    if not target.parent.is_dir():
        return "Katalog docelowy nie istnieje."
    return source, target


def _files_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, FilesArgs)
    root = _control(ctx).files_root()
    if root is None:
        return _denied(
            "computer/files", args.path, "Najpierw wybierz katalog dla operacji na plikach w Ustawienia → Uprawnienia."
        )
    if problem := files_root_problem(root):
        return _denied("computer/files", args.path, problem)
    paths = _file_paths(args, root)
    if isinstance(paths, str):
        return _denied(str(root), args.path, paths)
    source, target = paths
    names = {"list": "Lista", "mkdir": "Utworzenie", "copy": "Kopia", "move": "Przeniesienie", "rename": "Zmiana nazwy"}
    return ScopeAssessment(
        allowed=True,
        scope_path=str(root.resolve()),
        target_resources=tuple(str(path) for path in paths if path is not None),
        expected_effect=f"{names[args.action]}: {source.name}" + (f" → {target}" if target else "") + ".",
        effective_risk_level=None if args.action == "list" else RiskLevel.R2,
    )


def _files_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, FilesArgs)
    root = _control(ctx).files_root()
    paths = _file_paths(args, root) if root is not None else "Nie wybrano katalogu."
    if isinstance(paths, str):
        raise ToolExecutionError(paths)
    source, target = paths
    if args.action == "list":
        names = sorted(
            (f"{item.name}/" if item.is_dir() else item.name for item in source.iterdir()), key=str.casefold
        )
        return {"done": True, "entries": names[:200], "summary": f"{source.name}: {len(names)} elementów."}
    if args.action == "mkdir":
        source.mkdir(parents=True)
        return {"done": source.is_dir(), "summary": f"Utworzono katalog {source.name}."}
    assert target is not None
    if args.action == "copy":
        with source.open("rb") as reader, target.open("xb") as writer:  # "x" never overwrites
            shutil.copyfileobj(reader, writer)
        return {"done": target.is_file(), "path": str(target), "summary": f"Skopiowano {source.name}."}
    source.rename(target)  # on Windows this fails when the target exists
    return {
        "done": target.exists() and not source.exists(),
        "path": str(target),
        "summary": f"{'Zmieniono nazwę' if args.action == 'rename' else 'Przeniesiono'}: {source.name} → {target.name}.",
    }


def _spec(**fields: Any) -> ToolSpec:
    return ToolSpec(
        **{
            "reversible": True, "sends_data_externally": False, "timeout_seconds": 20.0, "verifier": _verified,
            "availability_check": _available, **fields,
        }
    )  # fmt: skip


def build_computer_tools() -> tuple[ToolSpec, ...]:
    return (
        _spec(
            name="computer.open_url",
            title="Otwarcie strony w przeglądarce",
            description="Otwiera adres http(s) w domyślnej przeglądarce użytkownika, także stronę z wynikami wyszukiwania.",
            short_description="Otwiera stronę lub wyniki wyszukiwania w przeglądarce",
            examples=("otwórz youtube.com", "search for lofi music in the browser"),
            tags=("strona", "strone", "url", "link", "www", "com", "przegladarka", "otworz", "browser", "page",
                  "search", "wyszukaj", "internet", "google"),
            risk_level=RiskLevel.R1,
            args_model=OpenUrlArgs,
            required_capabilities=frozenset({"open_url"}),
            sends_data_externally=True,
            scope_validator=_url_scope,
            handler=_url_handler,
        ),
        _spec(
            name="computer.media",
            title="Klawisze multimedialne",
            description="Play/pauza, następny lub poprzedni utwór, głośniej, ciszej i wyciszenie.",
            short_description="Sterowanie muzyką i głośnością",
            examples=("następny utwór", "zatrzymaj muzykę"),
            tags=("muzyka", "muzyke", "utwor", "piosenka", "pauza", "odtwarzaj", "nastepny", "poprzedni", "glosniej"),
            risk_level=RiskLevel.R1,
            args_model=MediaArgs,
            required_capabilities=frozenset({"media_keys"}),
            scope_validator=_media_scope,
            handler=_media_handler,
        ),
        _spec(
            name="computer.mouse",
            title="Mysz: klik, przeciąganie i przewijanie",
            description="Klika, przeciąga lub przewija w punkcie (x, y) ekranu, po zgodzie R2.",
            short_description="Klik/przewijanie w punkcie ekranu",
            examples=("kliknij w punkt 400, 300", "przewiń w dół"),
            tags=("kliknij", "klik", "mysz", "przewin", "przeciagnij", "scroll", "punkt"),
            risk_level=RiskLevel.R2,
            args_model=MouseArgs,
            required_capabilities=frozenset({"mouse_input"}),
            reversible=False,
            scope_validator=_mouse_scope,
            handler=_mouse_handler,
        ),
        _spec(
            name="computer.type_text",
            title="Wpisywanie tekstu",
            description="Wpisuje tekst (z polskimi znakami) w wskazanym lub aktywnym oknie, po zgodzie R2.",
            short_description="Wpisuje tekst w oknie programu",
            examples=("wpisz tekst: Cześć!", "wpisz w notatniku: lista zakupów"),
            tags=("wpisz", "napisz", "tekst", "wklej", "notatnik", "pisz"),
            risk_level=RiskLevel.R2,
            args_model=TypeTextArgs,
            required_capabilities=frozenset({"keyboard_input"}),
            reversible=False,
            scope_validator=_type_scope,
            handler=_type_handler,
        ),
        _spec(
            name="computer.hotkey",
            title="Skrót klawiszowy",
            description="Naciska skrót, np. ctrl+s, ctrl+l, alt+tab lub win+d, po zgodzie R2.",
            short_description="Naciska skrót klawiszowy",
            examples=("naciśnij ctrl+s", "pokaż pulpit"),
            tags=("nacisnij", "skrot", "klawisz", "ctrl", "alt", "enter", "pulpit"),
            risk_level=RiskLevel.R2,
            args_model=HotkeyArgs,
            required_capabilities=frozenset({"keyboard_input"}),
            reversible=False,
            scope_validator=_hotkey_scope,
            handler=_hotkey_handler,
        ),
        _spec(
            name="computer.files",
            title="Pliki w wybranym katalogu",
            description="Lista (R1), nowy katalog, kopia, przeniesienie i zmiana nazwy (R2) w katalogu użytkownika.",
            short_description="Kopiuje/przenosi pliki użytkownika",
            examples=("skopiuj plik raport.pdf do archiwum", "utwórz katalog zdjęcia"),
            tags=("skopiuj", "przenies", "katalog", "folder", "nazwe", "plik"),
            risk_level=RiskLevel.R1,
            args_model=FilesArgs,
            required_capabilities=frozenset({"user_files"}),
            scope_validator=_files_scope,
            handler=_files_handler,
        ),
    )
