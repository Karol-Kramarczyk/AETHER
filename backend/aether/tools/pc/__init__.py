"""Deep Windows 11 integration: typed tools behind Tool Registry and Permission Manager."""

from __future__ import annotations

from aether.tools.models import ToolSpec


def build_pc_tools() -> tuple[ToolSpec, ...]:
    from aether.tools.pc import apps, audio, controls, files, hardware, media, peripherals, storage, windows

    modules = (apps, windows, audio, media, controls, files, storage, hardware, peripherals)
    return tuple(spec for module in modules for spec in module.build())
