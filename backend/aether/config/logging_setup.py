"""Logging configuration with automatic secret redaction."""

from __future__ import annotations

import logging
import re
from typing import Iterable

REDACTED = "[REDACTED]"

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        REDACTED,
    ),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-~+/=]+"), rf"\1{REDACTED}"),
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(?:Bearer\s+)?[^\s,;]+"), rf"\1{REDACTED}"),
    (re.compile(r"(?i)(x-aether-token\s*[:=]\s*)['\"]?[^\s,'\";]+['\"]?"), rf"\1{REDACTED}"),
    (re.compile(r"(?i)(x-goog-api-key\s*[:=]\s*)['\"]?[^\s,'\";]+['\"]?"), rf"\1{REDACTED}"),
    (re.compile(r"(?i)([?&]key=)[^\s&#'\"]+"), rf"\1{REDACTED}"),
    (
        re.compile(
            r"(?i)((?:session_)?token|api_?key|secret|password|passwd|has[łl]o)(\s*[:=]\s*)['\"]?[^\s,'\";]+['\"]?"
        ),
        rf"\1\2{REDACTED}",
    ),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), REDACTED),
    (re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b"), REDACTED),
    (re.compile(r"\bsk_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"(?i)(xi-api-key\s*[:=]\s*)['\"]?[^\s,'\";]+['\"]?"), rf"\1{REDACTED}"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        REDACTED,
    ),
)


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Mask known secrets and common secret patterns in a log string."""
    masked = text
    for secret in extra_secrets:
        if secret and len(secret) >= 6:
            masked = masked.replace(secret, REDACTED)

    for pattern, replacement in _SECRET_PATTERNS:
        masked = pattern.sub(replacement, masked)
    return masked


class SecretMaskingFilter(logging.Filter):
    """Logging filter that strips sensitive tokens and secrets from log records."""

    def __init__(self, extra_secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._extra_secrets = tuple(s for s in extra_secrets if s)

    def filter(self, record: logging.LogRecord) -> bool:
        rendered = record.getMessage()
        masked = redact_text(rendered, self._extra_secrets)
        record.msg = masked
        record.args = ()
        return True


def configure_logging(
    level: str = "INFO",
    extra_secrets: Iterable[str] = (),
    stream: object | None = None,
) -> logging.Logger:
    """Configure the 'aether' logger with secret redaction."""
    logger = logging.getLogger("aether")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    # Replace existing handlers to avoid duplicate output across reloads/tests.
    logger.handlers.clear()

    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )
    handler.addFilter(SecretMaskingFilter(extra_secrets=extra_secrets))
    logger.addHandler(handler)
    return logger
