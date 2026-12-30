"""Endpoints of the everyday helpers: own files, notifications, window rules, media, statistics, search and backups."""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.ai.local_model import LocalModel, LocalModelError
from aether.api.security import require_session_token
from aether.api.tool_runs import run_or_submit
from aether.core.backup import BackupError
from aether.core.knowledge import MAX_QUESTION, KnowledgeError
from aether.core.media_info import now_playing
from aether.core.tasks.computer_commands import fold, single_step_plan
from aether.core.tasks.manager import TaskConflictError
from aether.core.window_context import ContextRules
from aether.tools.models import ToolError
from aether.vision.region import RegionBlockedError, RegionUnavailableError

router = APIRouter(prefix="/api/v1", tags=["assistant"], dependencies=[Depends(require_session_token)])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FoldersRequest(_Body):
    folders: list[str] = Field(..., max_length=20)


class QuestionRequest(_Body):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION)


class DndRequest(_Body):
    enabled: bool


class MediaRequest(_Body):
    action: Literal["play_pause", "next", "previous"]


class CompareRequest(_Body):
    question: str = Field(..., min_length=1, max_length=4000)
    model: str | None = Field(default=None, max_length=120)


class BackupRequest(_Body):
    content: str = Field(..., min_length=2, max_length=30_000_000)


class ScratchpadRequest(_Body):
    content: str = Field(default="", max_length=20_000)


# -- questions about the user's own files --------------------------------------------------------


@router.get("/knowledge")
def knowledge_status(request: Request) -> dict[str, Any]:
    return request.app.state.knowledge.status()


@router.put("/knowledge/folders")
def set_knowledge_folders(payload: FoldersRequest, request: Request) -> dict[str, Any]:
    """Save the folders the user typed in and start indexing them."""
    knowledge = request.app.state.knowledge
    try:
        knowledge.set_folders(payload.folders)
    except KnowledgeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    knowledge.start_refresh()
    return knowledge.status()


@router.post("/knowledge/refresh")
def refresh_knowledge(request: Request) -> dict[str, Any]:
    request.app.state.knowledge.start_refresh()
    return request.app.state.knowledge.status()


@router.get("/knowledge/search")
def search_knowledge(q: str, request: Request) -> dict[str, Any]:
    """Local only: nothing leaves the computer."""
    return {"fragments": request.app.state.knowledge.search(q[:MAX_QUESTION])}


@router.post("/knowledge/ask", status_code=201)
def ask_knowledge(payload: QuestionRequest, request: Request) -> dict[str, Any]:
    """Pick fragments locally, then ask for consent (R2) before Gemini sees them."""
    state = request.app.state
    if not state.ai_engine.is_api_key_configured():
        raise HTTPException(status_code=400, detail="Dodaj klucz API Google Gemini w Ustawienia → AI / Gemini.")
    try:
        ref = state.knowledge.hold(payload.question)
        plan = single_step_plan("Pytanie do moich plików", "knowledge.ask", {"ref": ref}, mutates=False)
        return {"task": state.task_manager.submit_command(plan.title, resolved_plan=plan)}
    except KnowledgeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TaskConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# -- notifications, Do Not Disturb and window rules ----------------------------------------------


def _notifications(request: Request) -> dict[str, Any]:
    center = request.app.state.notifications
    return {"items": center.list(), "unread": center.unread(), "dnd": request.app.state.window_context.dnd()}


@router.get("/notifications")
def list_notifications(request: Request) -> dict[str, Any]:
    return _notifications(request)


@router.post("/notifications/read")
def read_notifications(request: Request) -> dict[str, Any]:
    request.app.state.notifications.mark_read()
    return _notifications(request)


@router.delete("/notifications")
def clear_notifications(request: Request) -> dict[str, Any]:
    request.app.state.notifications.clear()
    return _notifications(request)


@router.put("/notifications/dnd")
def set_dnd(payload: DndRequest, request: Request) -> dict[str, Any]:
    request.app.state.window_context.set_manual(payload.enabled)
    return request.app.state.window_context.dnd()


@router.get("/context-rules")
def get_context_rules(request: Request) -> dict[str, Any]:
    return {"rules": [rule.model_dump() for rule in request.app.state.window_context.rules()]}


@router.put("/context-rules")
def save_context_rules(payload: ContextRules, request: Request) -> dict[str, Any]:
    request.app.state.window_context.save_rules(payload)
    return get_context_rules(request)


# -- the small panel by the Orb ------------------------------------------------------------------


@router.get("/system/widget")
def widget(request: Request) -> dict[str, Any]:
    try:
        import psutil
    except ImportError:
        cpu = ram = None
    else:
        # The very first reading has nothing to compare with and is always 0.0.
        cpu, ram = psutil.cpu_percent() or None, psutil.virtual_memory().percent
    return {"cpu_percent": cpu, "ram_percent": ram, "media": now_playing(), "dnd": request.app.state.window_context.dnd()}


@router.post("/system/media")
def control_media(payload: MediaRequest, request: Request) -> dict[str, Any]:
    """The same media-key tool (R1) as the spoken command."""
    try:
        return run_or_submit(request.app.state, "computer.media", {"action": payload.action})
    except TaskConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/vision/region/clipboard")
def region_text_to_clipboard(request: Request) -> dict[str, Any]:
    """``/ocr``: choose an area, read it with the local OCR and put the text on the clipboard. Fully offline."""
    state = request.app.state
    try:
        region = state.region_picker.pick()
    except RegionBlockedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RegionUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if region is None:
        return {"cancelled": True, "text": "", "copied": False}
    try:
        found = state.vision_service.analyze_sync_for_tool(mode="ocr_only", target=f"region:{region['ref']}")
    finally:
        state.region_picker.forget()
    if not found["ocr_text"]:
        reason = found.get("ocr_reason") or "Nie znalazłem tekstu w tym obszarze."
        raise HTTPException(status_code=422, detail=reason)
    state.tool_context.computer.backend.set_clipboard(found["ocr_text"])
    return {"cancelled": False, "text": found["ocr_text"], "copied": True}


# -- statistics, comparison with a local model, search, backups ----------------------------------


@router.get("/system/usage-stats")
def usage_stats(request: Request) -> dict[str, Any]:
    report = request.app.state.usage_stats.report()
    names = {item["id"]: item["name"] for item in request.app.state.plugin_manager.list_plugins_payload()["plugins"]}
    for item in report["top"]:
        parts = item["name"].split(".")
        if parts[0] == "plugin":
            item["title"] = names.get(parts[1], parts[1])
            continue
        try:
            item["title"] = request.app.state.tool_registry.get(item["name"]).title
        except ToolError:
            item["title"] = item["name"]  # removed since then
    return report


def _local(request: Request) -> LocalModel:
    return request.app.state.local_model


@router.get("/ai/local")
def local_models(request: Request) -> dict[str, Any]:
    return {"models": _local(request).models()}


@router.post("/ai/local/compare")
async def compare_with_local(payload: CompareRequest, request: Request) -> dict[str, Any]:
    """The same question to a model on this computer; nothing is sent outside."""
    models = await run_in_threadpool(_local(request).models)
    model = payload.model or next(iter(models), None)
    if model is None or model not in models:
        raise HTTPException(status_code=409, detail="Nie widzę uruchomionego modelu w Ollamie.")
    try:
        return await run_in_threadpool(_local(request).answer, payload.question, model)
    except LocalModelError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _excerpt(text: str, query: str) -> str:
    text = " ".join(text.split())
    at = max(0, text.lower().find(query.lower()) - 40)
    return ("…" if at else "") + text[at : at + 160] + ("…" if len(text) > at + 160 else "")


@router.get("/search")
def deep_search(q: str, request: Request) -> dict[str, Any]:
    """Everything the palette can find on this computer; each group has at most five results."""
    state, query = request.app.state, " ".join(q.split())[:200]
    if len(query) < 2:
        return {"results": []}
    found: list[dict[str, Any]] = []
    pattern = "%" + re.sub(r"([%_\\])", r"\\\1", query) + "%"
    with state.store.transaction() as conn:
        rows = conn.execute(
            "SELECT m.conversation_id, m.content, c.title FROM messages m JOIN conversations c ON c.id = m.conversation_id "
            "WHERE m.content LIKE ? ESCAPE '\\' ORDER BY m.created_at DESC LIMIT 30;",
            (pattern,),
        ).fetchall()
    seen: set[str] = set()
    for row in rows:
        if row["conversation_id"] not in seen and len(seen) < 5:
            seen.add(row["conversation_id"])
            found.append(
                {"kind": "conversation", "id": row["conversation_id"], "title": row["title"],
                 "detail": _excerpt(row["content"], query)}
            )  # fmt: skip
    host = state.host_services
    if state.plugin_manager.is_enabled("notes-quickpad"):
        for note in host.notes.search(query, limit=5)["notes"]:
            found.append({"kind": "note", "id": str(note["id"]), "title": note["content"].splitlines()[0][:80],
                          "detail": _excerpt(note["content"], query)})  # fmt: skip
    if state.plugin_manager.is_enabled("flashcard-deck"):
        for card in host.cards.search(query, limit=5)["cards"]:
            found.append({"kind": "flashcard", "id": str(card["id"]), "title": card["front"][:80],
                          "detail": f"{card['deck']}: {card['back'][:120]}"})  # fmt: skip
    history = state.clipboard_history
    if history is not None and history.enabled:
        matches = [item for item in history.entries() if fold(query) in fold(history.text(item["id"]) or "")]
        for item in matches[:5]:
            text = history.text(item["id"]) or ""
            found.append({"kind": "clipboard", "id": item["id"], "title": _excerpt(item["preview"], query)[:80],
                          "detail": f"{len(text)} znaków"})  # fmt: skip
    for item in state.knowledge.search(query, limit=5, notes=0):
        found.append({"kind": "document", "id": item["label"], "title": item["label"], "path": item["path"],
                      "line": item["line"], "detail": _excerpt(item["text"], query)})  # fmt: skip
    return {"results": found}


@router.post("/backup/export")
def export_backup(request: Request) -> dict[str, Any]:
    try:
        return request.app.state.backup.export()
    except (OSError, ValidationError) as exc:
        raise HTTPException(status_code=500, detail="Nie udało się zapisać kopii.") from exc


@router.post("/backup/preview")
def preview_backup(payload: BackupRequest, request: Request) -> dict[str, Any]:
    """Check the file and say what is inside; nothing changes."""
    try:
        return {"counts": request.app.state.backup.counts(payload.content)}
    except BackupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/backup/import")
def import_backup(payload: BackupRequest, request: Request) -> dict[str, Any]:
    try:
        return request.app.state.backup.restore(payload.content)
    except BackupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# -- quick scratchpad (SQLite app_metadata, zero localStorage) -----------------------------------


@router.get("/scratchpad")
def get_scratchpad(request: Request) -> dict[str, Any]:
    content = request.app.state.store.get_setting("assistant.scratchpad", "") or ""
    return {"content": content}


@router.put("/scratchpad")
def save_scratchpad(payload: ScratchpadRequest, request: Request) -> dict[str, Any]:
    request.app.state.store.set_setting("assistant.scratchpad", payload.content)
    return {"content": payload.content, "saved": True}
