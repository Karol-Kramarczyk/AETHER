"""Persistent Audit Center Undo (SQLite v14): survives restarts, enforces 20-entry cap and integrity checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from aether.computer.backend import AppWindow, Window
from aether.core import audit
from aether.core.workspaces import WorkspaceService
from aether.database.sqlite_store import MAX_UNDO_ENTRIES, SQLiteStore
from aether.tools.models import ToolExecutionContext, ToolExecutionError
from aether.tools.pc.common import PcServices
from aether.tools.pc.files import BatchArgs, _organize, _plan_organize, _undo
from aether.tools.pc.system import PcSystem


class _FakePcSystem(PcSystem):
    def __init__(self, downloads: Path) -> None:
        self._downloads = downloads

    def user_folders(self) -> dict[str, Path]:
        return {"downloads": self._downloads, "desktop": self._downloads, "documents": self._downloads}


class _FakeWindowBackend:
    def __init__(self, windows: list[AppWindow]) -> None:
        self._windows = list(windows)
        self.placed: list[tuple[int, tuple[int, int, int, int], str]] = []

    def app_windows(self) -> list[AppWindow]:
        return list(self._windows)

    def place(self, hwnd: int, rect: tuple[int, int, int, int], state: str) -> None:
        self.placed.append((hwnd, rect, state))


def _ctx(tmp_path: Path, pc: PcServices | None = None, workspaces: WorkspaceService | None = None) -> ToolExecutionContext:
    return ToolExecutionContext(
        workspace_notes_dir=tmp_path / "notes",
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {},
        registry_summary_provider=lambda: [],
        pc=pc,
        workspaces=workspaces,
    )


def test_undo_entries_table_caps_at_20_most_recent(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    for i in range(25):
        store.push_undo_entry("files", f"folder-{i}", {"folder": f"folder-{i}", "moves": []})
    entries = store.list_undo_entries(50)
    assert len(entries) == MAX_UNDO_ENTRIES == 20
    assert entries[0]["target"] == "folder-24"
    assert entries[-1]["target"] == "folder-5"


def test_organize_undo_survives_restart_and_validates_integrity(tmp_path: Path) -> None:
    db_path = tmp_path / "aether.db"
    store1 = SQLiteStore(db_path)
    store1.initialize()

    downloads = tmp_path / "Pobrane"
    downloads.mkdir()
    pdf = downloads / "raport.pdf"
    pdf.write_bytes(b"%PDF-1.4 sample")

    pc1 = PcServices(_FakePcSystem(downloads), store=store1)
    ctx1 = _ctx(tmp_path, pc=pc1)

    plan_args = BatchArgs(action="organize_execute", path="Pobrane")
    assessment = _plan_organize(plan_args, ctx1)
    assert assessment.allowed
    out = _organize(plan_args, ctx1)
    assert out["moved"] == 1
    assert not pdf.exists()
    moved_pdf = downloads / "Dokumenty" / "raport.pdf"
    assert moved_pdf.is_file()

    # Simulate a full AETHER restart: new SQLiteStore and fresh PcServices with empty RAM.
    store2 = SQLiteStore(db_path)
    store2.initialize()
    pc2 = PcServices(_FakePcSystem(downloads), store=store2)
    ctx2 = _ctx(tmp_path, pc=pc2)

    undo_items = audit.undoable(ctx2)
    assert any(item["id"] == "files" for item in undo_items)

    undo_args = BatchArgs(action="organize_undo", path="Pobrane")
    assert _plan_organize(undo_args, ctx2).allowed
    restored = _undo(undo_args, ctx2)
    assert "Przywrócone pliki: 1" in restored["summary"]
    assert pdf.is_file()
    assert not moved_pdf.exists()
    assert store2.latest_undo_entry("files") is None


def test_organize_undo_rejects_modified_file_integrity_mismatch(tmp_path: Path) -> None:
    db_path = tmp_path / "aether.db"
    store = SQLiteStore(db_path)
    store.initialize()

    downloads = tmp_path / "Pobrane"
    downloads.mkdir()
    doc = downloads / "notatka.txt"
    doc.write_text("original", encoding="utf-8")

    pc = PcServices(_FakePcSystem(downloads), store=store)
    ctx = _ctx(tmp_path, pc=pc)
    args = BatchArgs(action="organize_execute", path="Pobrane")
    assert _plan_organize(args, ctx).allowed
    _organize(args, ctx)

    # Tamper with the moved file on disk after restart.
    moved = downloads / "Dokumenty" / "notatka.txt"
    moved.write_text("modified-after-move-with-different-size", encoding="utf-8")

    pc_restarted = PcServices(_FakePcSystem(downloads), store=store)
    ctx_restarted = _ctx(tmp_path, pc=pc_restarted)
    with pytest.raises(ToolExecutionError, match="zmienione lub przeniesione"):
        _undo(BatchArgs(action="organize_undo", path="Pobrane"), ctx_restarted)


def test_window_layout_undo_survives_restart_and_skips_reassigned_hwnd(tmp_path: Path) -> None:
    db_path = tmp_path / "aether.db"
    store1 = SQLiteStore(db_path)
    store1.initialize()

    win1 = AppWindow(Window(hwnd=101, title="Notepad", process_name="notepad.exe", rect=(10, 20, 800, 600)), "normal")
    win2 = AppWindow(Window(hwnd=202, title="Code", process_name="code.exe", rect=(100, 100, 1000, 700)), "maximized")
    backend1 = _FakeWindowBackend([win1, win2])
    ws1 = WorkspaceService(
        store1,
        backend1,
        read_volume=lambda: None,
        read_preferences=lambda: {},
        apply_preferences=lambda _: None,
    )
    ws1.remember()
    assert ws1.can_undo() == 2

    # Simulate restart: hwnd 101 is still Notepad, hwnd 202 was reassigned to another app.
    store2 = SQLiteStore(db_path)
    store2.initialize()
    reassigned = AppWindow(Window(hwnd=202, title="Calc", process_name="calc.exe", rect=(0, 0, 300, 300)), "normal")
    backend2 = _FakeWindowBackend([win1, reassigned])
    ws2 = WorkspaceService(
        store2,
        backend2,
        read_volume=lambda: None,
        read_preferences=lambda: {},
        apply_preferences=lambda _: None,
    )

    assert ws2.can_undo() == 2
    assert any(item["id"] == "layout" for item in audit.undoable(_ctx(tmp_path, workspaces=ws2)))

    res = ws2.undo()
    assert res["placed"] == 1
    assert backend2.placed == [(101, (10, 20, 800, 600), "normal")]
    assert ws2.can_undo() == 0
    assert store2.latest_undo_entry("layout") is None
