"""FastAPI application factory for the AETHER local backend."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from aether import __version__
from aether.api.security import LocalIsolationMiddleware, require_session_token
from aether.api.tasks import router as tasks_router
from aether.config.logging_setup import configure_logging
from aether.config.settings import Settings, load_settings
from aether.core.diagnostics import collect_diagnostics
from aether.core.tasks.manager import TaskManager
from aether.database.sqlite_store import SQLiteStore


def create_app(
    settings: Settings | None = None,
    *,
    task_step_delay_seconds: float = 0.15,
) -> FastAPI:
    """Construct and wire the FastAPI application."""
    resolved_settings = settings or load_settings()
    logger = configure_logging(
        level=resolved_settings.log_level,
        extra_secrets=(resolved_settings.session_token,),
    )
    store = SQLiteStore(resolved_settings.db_path)

    app = FastAPI(
        title="AETHER Local Backend",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    task_manager = TaskManager(
        store,
        host=resolved_settings.host,
        port=resolved_settings.port,
        session_id_provider=lambda: app.state.session_id,
        step_delay_seconds=task_step_delay_seconds,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        store.initialize()
        interrupted = store.mark_interrupted_tasks_failed(
            "Zadanie zostało przerwane przed ponownym uruchomieniem backendu."
        )
        session_id = str(uuid.uuid4())
        store.record_session_start(session_id, client_type="backend")
        store.record_event(
            event_type="backend_started",
            source="aether.api",
            message=f"Backend started on {resolved_settings.host}:{resolved_settings.port}",
            session_id=session_id,
        )
        if interrupted > 0:
            store.record_event(
                event_type="tasks_recovered",
                source="aether.tasks",
                message=f"Oznaczono {interrupted} przerwanych zadań jako nieudane",
                session_id=session_id,
            )
        application.state.session_id = session_id
        application.state.started_monotonic = time.monotonic()
        logger.info(
            "AETHER backend initialized on %s:%s (session=%s)",
            resolved_settings.host,
            resolved_settings.port,
            session_id,
        )
        try:
            yield
        finally:
            task_manager.shutdown(timeout=2.0)
            store.record_event(
                event_type="backend_stopped",
                source="aether.api",
                message="Backend stopped cleanly",
                session_id=session_id,
            )
            logger.info("AETHER backend shut down cleanly")

    app.router.lifespan_context = lifespan
    app.state.settings = resolved_settings
    app.state.store = store
    app.state.task_manager = task_manager
    app.state.session_id = "uninitialized"
    app.state.started_monotonic = time.monotonic()

    # CORS is NOT authentication; it only restricts browser origins alongside Host/Bearer checks.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Aether-UI"],
    )
    app.add_middleware(LocalIsolationMiddleware, settings=resolved_settings)
    app.include_router(tasks_router)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("aether.api").error(
            "Unhandled error on %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        """Minimal liveness probe without sensitive environment data."""
        return {
            "status": "ok",
            "service": "aether-backend",
            "version": __version__,
        }

    @app.get("/api/v1/status", dependencies=[Depends(require_session_token)])
    def get_status(request: Request) -> dict[str, Any]:
        """Return authenticated runtime status and recent persisted events."""
        uptime = round(time.monotonic() - request.app.state.started_monotonic, 2)
        return {
            "status": "online",
            "orb_state": task_manager.derive_orb_state(),
            "version": __version__,
            "host": resolved_settings.host,
            "port": resolved_settings.port,
            "session_id": request.app.state.session_id,
            "uptime_seconds": uptime,
            "database": store.get_stats(),
            "recent_events": store.list_recent_events(limit=10),
        }

    @app.get("/api/v1/diagnostics", dependencies=[Depends(require_session_token)])
    def get_diagnostics() -> dict[str, Any]:
        """Return real local environment and hardware diagnostics."""
        store.record_event(
            event_type="diagnostics_checked",
            source="aether.diagnostics",
            message="Environment diagnostics collected",
            session_id=app.state.session_id,
        )
        return collect_diagnostics(store)

    return app
