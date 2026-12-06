"""Tests for environment diagnostics."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from aether.core.diagnostics import check_command_tool, collect_diagnostics
from aether.database.sqlite_store import SQLiteStore


def test_collect_diagnostics_reports_real_environment(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()

    diag = collect_diagnostics(store)
    assert diag["readiness"]["core_backend"] is True
    assert diag["database"]["exists"] is True

    tools = {tool["name"]: tool for tool in diag["tools"]}
    assert "python" in tools
    assert tools["python"]["available"] is True
    reported_version = tools["python"]["version"] or ""
    assert sys.version_info >= (3, 12)
    assert f"{sys.version_info.major}.{sys.version_info.minor}" in reported_version
    if os.name == "nt":
        assert "3.13" in reported_version
    assert "64bit" in reported_version


def test_missing_tool_reports_unavailable_cleanly() -> None:
    result = check_command_tool("missing", "definitely-nonexistent-aether-binary", ["--version"])
    assert result.available is False
    assert result.version is None
