"""Tests for environment diagnostics."""

from __future__ import annotations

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
    assert "3.13" in (tools["python"]["version"] or "")
    assert "64bit" in (tools["python"]["version"] or "")


def test_missing_tool_reports_unavailable_cleanly() -> None:
    result = check_command_tool("missing", "definitely-nonexistent-aether-binary", ["--version"])
    assert result.available is False
    assert result.version is None
