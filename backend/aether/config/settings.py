"""Validated configuration for the AETHER local backend."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_AI_MODEL = "qwen2.5:3b"
DEFAULT_ALLOWED_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)


def default_data_dir() -> Path:
    """Return the platform-appropriate local application data directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "AETHER" / "data"
    return Path.home() / ".local" / "share" / "AETHER" / "data"


def generate_session_token() -> str:
    """Generate a cryptographically random per-session token."""
    return secrets.token_urlsafe(32)


def default_project_root() -> Path:
    """Return the repository root directory by default."""
    return Path(__file__).resolve().parents[3]


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings for the AETHER local backend."""

    host: str
    port: int
    data_dir: Path
    db_path: Path
    session_token: str
    allowed_origins: tuple[str, ...]
    log_level: str = "INFO"
    ollama_url: str = DEFAULT_OLLAMA_URL
    default_ai_model: str = DEFAULT_AI_MODEL
    workspace_dir: Path | None = None
    project_root: Path | None = None

    def __post_init__(self) -> None:
        if self.host != "127.0.0.1":
            raise ValueError(
                f"Backend host must be '127.0.0.1' for local isolation, got {self.host!r}"
            )
        if not (1 <= self.port <= 65535):
            raise ValueError(f"Port must be between 1 and 65535, got {self.port}")
        if not self.session_token or len(self.session_token) < 16:
            raise ValueError("Session token must be at least 16 characters long")
        for origin in self.allowed_origins:
            if origin == "*":
                raise ValueError("Wildcard '*' is not allowed in allowed_origins")


def load_settings(
    *,
    host: str | None = None,
    port: int | None = None,
    data_dir: Path | None = None,
    session_token: str | None = None,
    allowed_origins: tuple[str, ...] | None = None,
    log_level: str | None = None,
    workspace_dir: Path | None = None,
    project_root: Path | None = None,
) -> Settings:
    """Load and validate settings from explicit overrides or environment variables."""
    resolved_host = (host if host is not None else os.environ.get("AETHER_BACKEND_HOST", DEFAULT_HOST)).strip()
    raw_port = port if port is not None else int(os.environ.get("AETHER_BACKEND_PORT", str(DEFAULT_PORT)))

    if data_dir is not None:
        resolved_data_dir = Path(data_dir)
    elif env_data_dir := os.environ.get("AETHER_DATA_DIR"):
        resolved_data_dir = Path(env_data_dir)
    else:
        resolved_data_dir = default_data_dir()

    resolved_token = session_token or os.environ.get("AETHER_SESSION_TOKEN") or generate_session_token()

    if allowed_origins is not None:
        resolved_origins = allowed_origins
    elif env_origins := os.environ.get("AETHER_ALLOWED_ORIGINS"):
        resolved_origins = tuple(o.strip() for o in env_origins.split(",") if o.strip())
    else:
        resolved_origins = DEFAULT_ALLOWED_ORIGINS

    resolved_log_level = (log_level or os.environ.get("AETHER_LOG_LEVEL", "INFO")).upper()
    resolved_ollama_url = os.environ.get("AETHER_OLLAMA_URL", DEFAULT_OLLAMA_URL).strip()
    resolved_ai_model = os.environ.get("AETHER_AI_MODEL", DEFAULT_AI_MODEL).strip()

    if workspace_dir is not None:
        resolved_workspace_dir = Path(workspace_dir)
    elif env_ws := os.environ.get("AETHER_WORKSPACE_DIR"):
        resolved_workspace_dir = Path(env_ws)
    else:
        resolved_workspace_dir = resolved_data_dir / "workspace"

    if project_root is not None:
        resolved_project_root = Path(project_root)
    elif env_proj := os.environ.get("AETHER_PROJECT_ROOT"):
        resolved_project_root = Path(env_proj)
    else:
        resolved_project_root = default_project_root()

    return Settings(
        host=resolved_host,
        port=raw_port,
        data_dir=resolved_data_dir,
        db_path=resolved_data_dir / "aether.db",
        session_token=resolved_token,
        allowed_origins=resolved_origins,
        log_level=resolved_log_level,
        ollama_url=resolved_ollama_url,
        default_ai_model=resolved_ai_model,
        workspace_dir=resolved_workspace_dir,
        project_root=resolved_project_root,
    )
