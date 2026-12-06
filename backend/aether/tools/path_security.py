"""Path confinement, secret-file blocking, and safe-extension checks for Windows Control."""

from __future__ import annotations

from pathlib import Path

RESERVED_WINDOWS_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

ALLOWED_WRITE_EXTENSIONS = frozenset(
    {
        ".txt",
        ".md",
        ".json",
        ".csv",
        ".log",
        ".yaml",
        ".yml",
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".html",
        ".css",
    }
)

_SECRET_EXTENSIONS = frozenset({".token", ".key", ".pem", ".pfx", ".p12"})


def _contains_reserved_segment(path: Path) -> bool:
    for part in path.parts:
        base = part.split(".")[0].strip().upper()
        if base in RESERVED_WINDOWS_NAMES:
            return True
    return False


def resolve_within_roots(
    raw_path: str,
    *,
    default_base: Path,
    allowed_roots: tuple[Path, ...],
) -> Path | None:
    """Resolve a user/tool path and verify it stays strictly within allowed_roots."""
    if not raw_path or "\x00" in raw_path:
        return None

    cleaned = raw_path.strip()
    if not cleaned:
        return None

    # Reject UNC/network share paths outright.
    if cleaned.startswith("\\\\") or cleaned.startswith("//"):
        return None

    candidate_input = Path(cleaned)
    if _contains_reserved_segment(candidate_input):
        return None

    try:
        base_resolved = default_base.resolve()
        candidate = (
            candidate_input.resolve()
            if candidate_input.is_absolute()
            else (base_resolved / candidate_input).resolve()
        )
    except OSError:
        return None

    if _contains_reserved_segment(candidate):
        return None

    for root in allowed_roots:
        try:
            root_resolved = root.resolve()
        except OSError:
            continue
        if candidate == root_resolved or candidate.is_relative_to(root_resolved):
            return candidate
    return None


def is_secret_file(path: Path) -> bool:
    """Return True if a filename looks like a secret, token, or private key."""
    name = path.name.lower()
    if name == ".env.example":
        return False
    if name == ".env" or name.startswith(".env."):
        return True
    if name.startswith("id_rsa") or name.startswith("id_ed25519"):
        return True
    if path.suffix.lower() in _SECRET_EXTENSIONS:
        return True
    return False


def has_allowed_write_extension(path: Path) -> bool:
    """Return True if the file extension is on the safe text/code write allowlist."""
    return path.suffix.lower() in ALLOWED_WRITE_EXTENSIONS
