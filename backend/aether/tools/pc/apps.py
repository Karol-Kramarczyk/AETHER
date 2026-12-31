"""windows.app_discovery: which programs are installed. Starting them is the job of windows.launch_app."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from aether.core.tasks.computer_commands import fold
from aether.tools.models import RiskLevel, ScopeAssessment, ToolExecutionContext, ToolSpec
from aether.tools.pc.catalog import block_reason, match_score
from aether.tools.pc.common import Action, Args, allow, pc_tool, report, services


class AppDiscoveryArgs(Args):
    action: Literal["list", "refresh"] = Field("list", description="'list' (lista programów) lub 'refresh' (ponowny odczyt).")
    query: str | None = Field(None, min_length=1, max_length=64, description="Fragment nazwy programu.")
    include_store: bool = Field(True, description="Czy dodać aplikacje z Microsoft Store.")


def _plan(args: AppDiscoveryArgs, _ctx: ToolExecutionContext) -> ScopeAssessment:
    return allow("Odczyt listy zainstalowanych programów z menu Start, App Paths i Microsoft Store.", args.query or "programy")


def _run(args: AppDiscoveryArgs, ctx: ToolExecutionContext) -> dict[str, Any]:
    pc = services(ctx)
    if args.action == "refresh":
        pc.catalog.store_apps(refresh=True)
    apps = [app for app in pc.catalog.apps() if block_reason(app.source) is None]
    names = [app.name for app in apps]
    store = pc.catalog.store_apps() if args.include_store else []
    if args.query:
        names = [name for name in names if fold(args.query) in fold(name) or match_score(args.query, name)]
        store = [name for name in store if fold(args.query) in fold(name) or match_score(args.query, name)]
    lines = [*names, *(f"{name} · Microsoft Store" for name in store)]
    summary = f"Znaleziono programów: {len(lines)}."
    if store:
        summary += f" Z Microsoft Store: {len(store)}."
    return report(summary, lines[:300], count=len(lines), apps=names[:200], store_apps=store[:200])


def build() -> tuple[ToolSpec, ...]:
    return (
        pc_tool(
            {"list": Action(RiskLevel.R0, _plan, _run), "refresh": Action(RiskLevel.R0, _plan, _run)},
            args_model=AppDiscoveryArgs,
            name="windows.app_discovery",
            title="Zainstalowane programy",
            description="Lista programów z menu Start, rejestru App Paths i Microsoft Store (R0). Niczego nie uruchamia.",
            short_description="Lista zainstalowanych programów",
            examples=("jakie mam programy", "czy mam zainstalowany discord", "list installed apps"),
            tags=("zainstalowane", "programy", "installed apps", "lista programów"),
        ),
    )
