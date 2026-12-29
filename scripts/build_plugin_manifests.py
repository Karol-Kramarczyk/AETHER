"""Regenerate manifest.json of the built-in plugins from their plugin.py (run from the repository root)."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    sys.path.insert(0, str(ROOT / "packages" / "plugin-sdk"))
    for entry in sorted((ROOT / "plugins").glob("*/plugin.py")):
        plugin = runpy.run_path(str(entry)).get("plugin")
        if plugin is not None:  # the oldest plugins have hand-written manifests
            print(plugin.write_manifest(entry.parent).relative_to(ROOT))


if __name__ == "__main__":
    main()
