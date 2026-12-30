"""What the presentation started with ``/demo`` needs: read-only measurements and one fixed page to open (R1)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from aether.api.security import require_session_token
from aether.api.tool_runs import run_without_consent
from aether.computer.backend import browser_dry_run
from aether.core.permissions.manager import PermissionDeniedError
from aether.core.live_snapshot import live_snapshot
from aether.tools.deep_windows import resolve_platform_adapter
from aether.tools.models import ToolError

router = APIRouter(prefix="/api/demo", tags=["demo"], dependencies=[Depends(require_session_token)])


@router.post("/live-snapshot")
def get_live_snapshot(request: Request) -> dict[str, Any]:
    state = request.app.state
    supertonic = getattr(state.voice_engine.tts_engine, "supertonic", None)
    if supertonic is not None:
        supertonic.warm_up()  # the presentation speaks right after this answer
    return live_snapshot(
        adapter=resolve_platform_adapter(state.tool_context),
        project_root=state.project_root,
        registry=state.tool_registry,
        context=state.tool_context,
    )


# The only pages this endpoint can open. A caller picks an entry and can never pass an address.
REFERENCES = {
    ("wikipedia_python", "pl"): "https://pl.wikipedia.org/wiki/Python",
    ("wikipedia_python", "en"): "https://en.wikipedia.org/wiki/Python_(programming_language)",
}


class OpenReferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: Literal["wikipedia_python"]
    lang: Literal["pl", "en"]


@router.post("/open-reference")
def open_reference(payload: OpenReferenceRequest, request: Request) -> dict[str, Any]:
    """Open the page with the ordinary R1 tool, so the policy decides and the security log keeps a record."""
    url = REFERENCES[(payload.target, payload.lang)]
    try:
        _spec, result = run_without_consent(request.app.state, "computer.open_url", {"url": url})
    except PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(503, "Nie udało się otworzyć przeglądarki.") from exc
    if result is None:
        raise HTTPException(409, "Ustawienia wymagają zgody na działania R1, więc strona nie została otwarta.")
    return {"opened": True, "url": url, "risk": "R1", "dry_run": browser_dry_run()}
