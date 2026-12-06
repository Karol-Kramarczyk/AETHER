"""Local isolation, Host/Origin validation, and Bearer token authentication."""

from __future__ import annotations

import hmac
import logging

from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware

from aether.config.settings import Settings

logger = logging.getLogger("aether.security")
_bearer_scheme = HTTPBearer(auto_error=False)


def build_allowed_hosts(port: int) -> frozenset[str]:
    """Return allowed Host header values for local loopback access."""
    return frozenset(
        {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            "127.0.0.1",
            "localhost",
        }
    )


class LocalIsolationMiddleware(BaseHTTPMiddleware):
    """Reject requests with untrusted Host or Origin headers (DNS rebinding / CSRF defense)."""

    def __init__(self, app, settings: Settings) -> None:
        super().__init__(app)
        self._allowed_hosts = build_allowed_hosts(settings.port)
        self._allowed_origins = frozenset(settings.allowed_origins)

    async def dispatch(self, request: Request, call_next):
        host = request.headers.get("host", "").strip().lower()
        if host not in self._allowed_hosts:
            logger.warning("Rejected request with disallowed Host header: %s", host or "<missing>")
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Disallowed Host header"},
            )

        origin = request.headers.get("origin")
        if origin is not None and origin.strip() not in self._allowed_origins:
            logger.warning("Rejected request with disallowed Origin header: %s", origin)
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Disallowed Origin header"},
            )

        fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
        if fetch_site == "cross-site":
            logger.warning("Rejected cross-site request via Sec-Fetch-Site header")
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Disallowed cross-site request"},
            )

        return await call_next(request)


def require_session_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """Verify the per-session Bearer token in constant time."""
    expected_token: str = request.app.state.settings.session_token
    if credentials is None or credentials.scheme.lower() != "bearer":
        logger.warning("Unauthorized API request to %s (missing Bearer token)", request.url.path)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials",
        )

    if not hmac.compare_digest(credentials.credentials, expected_token):
        logger.warning("Unauthorized API request to %s (invalid token)", request.url.path)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session token",
        )
