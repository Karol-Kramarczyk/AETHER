"""Central feature flags for AETHER 1.0."""

from __future__ import annotations

import os

# AetherSpace AR is kept in the codebase and temporarily disabled by default until a future update.
ENABLE_AETHER_SPACE: bool = os.environ.get("AETHER_ENABLE_AETHER_SPACE", "").strip().lower() in {"1", "true", "yes"}
