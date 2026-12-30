"""CLI entry point for launching the AETHER local backend."""

from __future__ import annotations

import uvicorn

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.autostart import AutostartService


def main() -> None:
    """Start Uvicorn bound strictly to 127.0.0.1."""
    settings = load_settings()
    app = create_app(settings, autostart=AutostartService.from_environment())
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        access_log=False,
    )


if __name__ == "__main__":
    main()
