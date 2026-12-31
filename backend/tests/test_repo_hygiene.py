"""Repository hygiene regression tests: no private user paths and no /demo in public docs."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Matches Windows user profile paths with a concrete username (e.g. drive + Users + name).
_WINDOWS_USER_PATH_RE = re.compile(r"(?i)\b[a-z]:[\\/]+users[\\/]+([a-z0-9._-]+)")
_SYNTHETIC_TEST_USERS = frozenset({"test", "jan", "user", "example"})
# Matches /demo or /showcase as standalone tokens in public documentation.
_PUBLIC_DEMO_RE = re.compile(r"(?i)(?<![a-z0-9_./:-])/(?:demo|showcase)(?![a-z0-9_-])")

_BINARY_SUFFIXES = frozenset({
    ".aext",
    ".bin",
    ".dll",
    ".exe",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".onnx",
    ".pdf",
    ".png",
    ".pyc",
    ".sqlite",
    ".svg",
    ".wav",
    ".webp",
    ".woff",
    ".woff2",
    ".zip",
})


def _tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    )
    entries = [part.decode("utf-8", errors="surrogateescape") for part in result.stdout.split(b"\x00") if part]
    return [REPO_ROOT / entry for entry in entries]


def _is_test_file(rel_posix: str) -> bool:
    return (
        rel_posix.startswith("backend/tests/")
        or ".test." in rel_posix
        or rel_posix.endswith("_test.py")
    )


def _public_doc_files(tracked: list[Path]) -> list[Path]:
    docs: list[Path] = []
    for path in tracked:
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel in {"README.md", "CHANGELOG.md"} or rel.startswith("docs/"):
            if path.suffix.lower() in {".md", ".html", ".txt"}:
                docs.append(path)
    return docs


def test_no_hardcoded_windows_user_paths_in_tracked_files() -> None:
    violations: list[str] = []
    for path in _tracked_files():
        if not path.is_file() or path.suffix.lower() in _BINARY_SUFFIXES:
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        is_test = _is_test_file(rel)
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for match in _WINDOWS_USER_PATH_RE.finditer(line):
                username = match.group(1).lower()
                if is_test and username in _SYNTHETIC_TEST_USERS:
                    continue
                violations.append(f"{rel}:{lineno}: {line.strip()[:120]}")
    assert not violations, "Hardcoded Windows user paths found:\n" + "\n".join(violations)


def test_no_demo_or_showcase_mentions_in_public_docs() -> None:
    tracked = _tracked_files()
    violations: list[str] = []
    for path in _public_doc_files(tracked):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _PUBLIC_DEMO_RE.search(line):
                rel = path.relative_to(REPO_ROOT).as_posix()
                violations.append(f"{rel}:{lineno}: {line.strip()[:120]}")
    assert not violations, "Public documentation must not mention /demo or /showcase:\n" + "\n".join(violations)


def test_catalog_has_no_absolute_disk_paths() -> None:
    catalog_path = REPO_ROOT / "catalog" / "catalog.json"
    if not catalog_path.is_file():
        pytest.skip("catalog/catalog.json not present")
    text = catalog_path.read_text(encoding="utf-8")
    assert not re.search(r"(?i)[a-z]:\\\\", text), "Absolute Windows path found in catalog/catalog.json"
    assert '"external_path"' not in text, "Absolute external_path should not be baked into catalog/catalog.json"
