"""Decides whether a text looks like a secret, so that it is not stored at all (masking is not enough)."""

from __future__ import annotations

import re

from aether.config.logging_setup import redact_text

_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|PGP MESSAGE)"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|proj|ant)?[-_]?[A-Za-z0-9_-]{16,}"),
    re.compile(r"\b(?:gh[pousr]_|github_pat_|glpat-|xox[abprs]-|hf_|npm_|pypi-|AKIA|ASIA|AIza|ya29\.)[A-Za-z0-9_./-]{12,}"),
    re.compile(
        r"(?i)(?:password|passwd|pwd|passphrase|has[lł]o|has[lł]a|pin|cvv|cvc|token|secret|api[ _-]?key|klucz(?: api)?)"
        r"\s*(?:[:=]|to\s|jest\s)\s*\S{3,}"
    ),
    re.compile(r"[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@", re.IGNORECASE),
    re.compile(r"\botpauth://", re.IGNORECASE),
)
_TOKEN = re.compile(r"[A-Za-z0-9+/_=.~-]{24,}")
_HEX = re.compile(r"(?i)[0-9a-f]{32,}")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_CODE_LIKE = re.compile(r"^[A-Za-z_][\w.-]*(?:\([^()]*\))?;?$")
_ORDINARY = re.compile(
    r"^(?:https?://\S+|[\w.+-]+@[\w-]+\.[\w.-]+|[A-Za-z]:\\.*|[.~]{0,2}/\S*|#[0-9A-Fa-f]{3,8}|[\d.,:/-]+)$"
)


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def _classes(text: str) -> int:
    return sum(
        (
            any(c.islower() for c in text),
            any(c.isupper() for c in text),
            any(c.isdigit() for c in text),
            any(not c.isalnum() for c in text),
        )
    )


def _random_token(token: str) -> bool:
    """A long run mixing upper case, lower case and digits, unlike a path, an identifier or a word."""
    if _HEX.fullmatch(token):
        return True
    longest = max(re.split(r"[/._~-]", token), key=len)
    return len(longest) >= 20 and _classes(longest) >= 3 and sum(c.isdigit() for c in longest) >= 2


def looks_like_secret(text: str, *, extra_secrets: tuple[str, ...] = ()) -> bool:
    """Keys, tokens, card numbers and "password: x" anywhere in the text."""
    if redact_text(text, extra_secrets) != text or any(pattern.search(text) for pattern in _PATTERNS):
        return True
    if any(_luhn(re.sub(r"\D", "", match.group())) for match in _CARD.finditer(text)):
        return True
    without_urls = re.sub(r"https?://\S+", " ", text)
    return any(_random_token(match.group()) for match in _TOKEN.finditer(without_urls))


def looks_like_password(text: str) -> bool:
    """A single word that could be a password. Meant for the clipboard, where wrong guesses only skip an entry."""
    word = text.strip()
    if not 6 <= len(word) <= 128 or any(c.isspace() for c in word) or _ORDINARY.match(word):
        return False
    if _CODE_LIKE.match(word) and not (_classes(word.replace("_", "")) >= 3 and any(c.isdigit() for c in word)):
        return False
    return _classes(word) >= 3
