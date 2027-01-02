"""Deterministic builder for AETHER Extension Store local catalog & .aext packages."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGINS_DIR = REPO_ROOT / "plugins"
EXT_SOURCES_DIR = REPO_ROOT / "scripts" / "extension_sources"
CATALOG_DIR = REPO_ROOT / "catalog"
PACKAGES_DIR = CATALOG_DIR / "packages"

# Fixed ZIP timestamp so builds are deterministic across runs.
_ZIP_DT = (2026, 12, 30, 0, 0, 0)

REFLEX_PULSE_HTML = """<!doctype html>
<html lang="pl">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Test refleksu — AETHER Extension</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #07101d;
      --surface: rgba(13, 23, 40, 0.84);
      --border: rgba(196, 181, 253, 0.18);
      --fg: #f0f6fc;
      --muted: #8fa3b8;
      --accent: #9275e8;
      --ok: #10b981;
      --warn: #f59e0b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 16px;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--fg);
      display: flex;
      flex-direction: column;
      gap: 12px;
      min-height: 100vh;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .title { margin: 0; font-size: 15px; font-weight: 600; }
    .sub { margin: 0; font-size: 12px; color: var(--muted); }
    #pad {
      width: 100%;
      min-height: 112px;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: rgba(146, 117, 232, 0.10);
      color: var(--fg);
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      transition: transform 140ms ease, opacity 140ms ease;
    }
    #pad:active { transform: scale(0.99); }
    #pad.wait { background: rgba(245, 158, 11, 0.16); border-color: rgba(245, 158, 11, 0.45); }
    #pad.go { background: rgba(16, 185, 129, 0.24); border-color: rgba(16, 185, 129, 0.65); }
    .stats {
      display: flex;
      gap: 12px;
      font-size: 12px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }
    .stats strong { color: var(--fg); }
    .badge {
      display: inline-block;
      font-size: 11px;
      color: var(--accent);
      border: 1px solid rgba(146, 117, 232, 0.35);
      border-radius: 999px;
      padding: 2px 8px;
      width: fit-content;
    }
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">sandbox_html · R0 · zero session_token</span>
    <h1 class="title">Test refleksu (Reflex Pulse)</h1>
    <p class="sub">Kliknij przycisk, poczekaj aż zmieni kolor na zielony i zareaguj jak najszybciej.</p>
    <button id="pad" type="button">Kliknij, aby rozpocząć</button>
    <div class="stats">
      <span>Ostatni: <strong id="last">—</strong></span>
      <span>Najlepszy: <strong id="best">—</strong></span>
      <span>Próby: <strong id="count">0</strong></span>
    </div>
  </div>
  <script>
    const pad = document.getElementById("pad");
    const lastEl = document.getElementById("last");
    const bestEl = document.getElementById("best");
    const countEl = document.getElementById("count");

    let state = "idle";
    let timer = null;
    let startedAt = 0;
    let bestMs = null;
    let attempts = 0;

    function notifyHost(type, payload) {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({ type, extensionId: "reflex-pulse", payload }, "*");
      }
    }

    pad.addEventListener("click", () => {
      if (state === "idle" || state === "done") {
        state = "wait";
        pad.className = "wait";
        pad.textContent = "Czekaj na zielony sygnał…";
        const delay = 650 + Math.floor(Math.random() * 1400);
        timer = setTimeout(() => {
          state = "go";
          startedAt = performance.now();
          pad.className = "go";
          pad.textContent = "TERAZ! Kliknij!";
        }, delay);
        return;
      }
      if (state === "wait") {
        clearTimeout(timer);
        state = "idle";
        pad.className = "";
        pad.textContent = "Za wcześnie! Kliknij ponownie.";
        notifyHost("aether:ext:notify", { message: "Test refleksu: kliknięto przed sygnałem." });
        return;
      }
      if (state === "go") {
        const ms = Math.max(1, Math.round(performance.now() - startedAt));
        attempts += 1;
        if (bestMs === null || ms < bestMs) bestMs = ms;
        lastEl.textContent = ms + " ms";
        bestEl.textContent = bestMs + " ms";
        countEl.textContent = String(attempts);
        state = "done";
        pad.className = "";
        pad.textContent = ms + " ms — kliknij, aby spróbować ponownie";
        notifyHost("aether:ext:notify", { message: "Wynik testu refleksu: " + ms + " ms" });
      }
    });

    window.addEventListener("message", (event) => {
      if (event.data && event.data.type === "aether:host:pong") {
        pad.setAttribute("data-host-connected", "true");
      }
    });

    notifyHost("aether:ext:ready", { version: "1.0.0" });
    notifyHost("aether:ext:ping", {});
  </script>
</body>
</html>
"""


# id → English name, description and, where there is one, the label of a heavy module.
_ENGLISH_TEXTS: dict[str, tuple[str, ...]] = {
    "duplicate-finder": ("Duplicate Finder", "Finds identical files by SHA-256 in a chosen folder and moves the extra copies to a quarantine after R2 consent."),
    "git-scribe": ("Git Scribe", "Drafts commit messages and change summaries from a local Git repository (read only)."),
    "study-pdf": ("Study PDF", "Turns notes into printable study cards in PDF.", "Needs fpdf2 (isolated)"),
    "reflex-pulse": ("Reflex Test", "Measures your reaction time in milliseconds in an isolated window without access to the session token."),
    "dev-monitor": ("Ports & Processes", "Local listening ports, top RAM/CPU/GPU VRAM users and safe process termination (R3, with a hard R4 block for Windows processes)."),
    "offline-inspector": ("Offline Inspector (JSON / Diff / JWT / Hash)", "Four fully local tabs: JSON validation and formatting, line-by-line diff, Base64/JWT/Unix decoder and SHA-256/SHA-1/MD5."),
    "regex-cron-lab": ("RegEx & Cron Lab", "Regular expression tester protected from backtracking (250 ms Web Worker) and a cron builder with a description and the next 5 runs."),
    "arcade-timer": ("Mini Timer (ao5/ao12) + orb-arcade", "A precise timer (hold Space, ao5/ao12, SVG chart) and orb-arcade, a light 60 fps skill game."),
    "ear-circle": ("Ear Trainer & Circle of Fifths", "An interactive circle of fifths with chord progressions (I–V–vi–IV, ii–V–I) and an interval quiz in Web Audio, without samples."),
    "maker-calc": ("Maker Calculator", "Scale and dimensions (mm/cm/in/px DPI), material and electricity cost, and an SVG QR code generator, all offline."),
    "blitz-notes": ("60-second Notes Blitz", "A 60-second review sprint from pasted term — definition pairs, with missed cards repeated and export to Markdown and printable HTML."),
    "cfop-trainer": ("3x3x3 Cube Trainer (CFOP)", "Last layer training from a pool of 100 scrambles and full solves: WCA timer, CFOP stages, Ao5, Ao12 and Ao50, a progress chart, a 2-Look cheat sheet, and start and stop with your hands in front of the camera. It asks for the camera at the first use."),
    "room-sentinel": ("Room Sentinel", "A spare phone in your home Wi-Fi network becomes a camera: AETHER finds only people, on this computer, says “Someone is coming.” and shows a small picture by the Orb. The picture stays in the memory of this computer, and addresses outside the home network are blocked."),
    "page-watcher": ("Page Watcher", "Watches product pages (Shopify variants, JSON-LD, text and price rules) right after PC startup and in the background: shows a card by the floating Orb, speaks your own local TTS alert and optionally sends a push notification to your phone via ntfy.sh."),
    "ultra-orb-forge": ("Orb Forge", "Four Orb skins (Obsidian Eclipse, Cryo Prism, Solar Ember, Ghost Violet) and an eye style, with a live preview of all 11 states. Only colours change, so the graphics card does no extra work."),
    "ultra-command-center": ("PC Command Center", "Live processor, memory, graphics card and disk charts plus the Focus, Game and Work modes. Programs are closed only after R3 consent."),
    "ultra-second-brain": ("Second Brain", "A map of links between your notes, scratchpad and conversations, with topic search and summaries. Built on this computer after R2 consent."),
    "ultra-macro-studio": ("Macro Studio", "A visual macro builder: sound, daily brief, programs, websites and a timer in one chain, with a step preview and consent before it runs."),
    "xtts-local-bridge": ("XTTS-v2 Local Bridge", "A light status and settings bridge to an external voice clone server on 127.0.0.1:8770. No torch or XTTS in the Basic core.", "External XTTS-v2 server (0 MB in Core)"),
    "aether-space": ("AetherSpace (AR and hand gestures)", "An AR scene with a live camera, hand skeleton and floating windows on the CPU (0 MB VRAM). Loaded only when needed.", "Needs mediapipe"),
    "gcode-inspector": ("G-code Inspector", "Print time, filament use, model size and layer preview for G-code (read only)."),
    "music-chord-lab": ("Chord Lab", "Chords, scales, progressions and the circle of fifths with Web Audio playback."),
    "metronome-studio": ("Metronome Studio", "A precise metronome with tap tempo, subdivisions and accents."),
    "speed-scramble": ("Speedcubing & Timer", "WCA scrambles, a cube timer and Ao5 and Ao12 statistics."),
    "sqlite-inspector": ("SQLite Inspector", "Browse tables and run safe SELECT queries in local SQLite databases."),
    "http-scratchpad": ("HTTP Scratchpad", "Single HTTP requests with headers, response time and JSON preview."),
    "regex-log-tailer": ("Log Viewer (Regex)", "The end of a log file with a regex filter and an error counter."),
    "qr-barcode-lab": ("QR & Barcode Generator", "Create QR codes (text, Wi-Fi, contact card) and EAN-13 codes and save them."),
    "net-pulse": ("NetPulse (Network Diagnostics)", "Network adapters, DNS response time and connection checks."),
    "markdown-studio": ("Markdown Studio", "A Markdown editor with preview, table of contents and export."),
    "notes-quickpad": ("Quick Notes", "Local notes with tags, pinning, trash and .md export."),
    "habit-streak": ("Habits & Streaks", "Track daily habits, streaks and a progress calendar."),
    "flashcard-deck": ("Flashcards (Spaced Repetition)", "Flashcard decks with spaced repetition and CSV and Markdown import."),
    "focus-tracker": ("Focus Tracker", "Deep work sessions linked to a timer and daily statistics."),
    "cron-date-lab": ("Dates, Time Zones & Cron", "Date differences, working days, time zones, cron schedules and countdowns."),
    "file-organizer": ("File Organizer", "Preview a tidy folder, move files after R2 consent and undo safely."),
}


def _english(ext_id: str) -> dict[str, str]:
    return dict(zip(("name_en", "description_en", "heavy_label_en"), _ENGLISH_TEXTS[ext_id]))


def _write_deterministic_zip(dest: Path, files: dict[str, bytes]) -> tuple[str, int]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_name in sorted(files):
            info = zipfile.ZipInfo(rel_name, date_time=_ZIP_DT)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            # Git may check a text file out with CRLF, which must not change the SHA-256. A model must stay as it is.
            data = files[rel_name]
            zf.writestr(info, data if rel_name.endswith(".onnx") else data.replace(b"\r\n", b"\n"))
    raw = dest.read_bytes()
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _package_from_plugin(
    *,
    plugin_id: str,
    category: str,
    max_risk: str,
    permissions: list[str],
    python_deps: list[str] | None = None,
    python_deps_size_mb: float = 0.0,
    heavy: bool = False,
    heavy_label: str | None = None,
) -> dict[str, Any]:
    src_dir = PLUGINS_DIR / plugin_id
    legacy_manifest = json.loads((src_dir / "manifest.json").read_text(encoding="utf-8"))
    plugin_py = (src_dir / "plugin.py").read_bytes()

    ext_manifest: dict[str, Any] = {
        "schema_version": "2.0",
        "id": legacy_manifest["id"],
        "name": legacy_manifest["name"],
        "version": legacy_manifest["version"],
        "category": category,
        "description": legacy_manifest["description"],
        "min_aether_version": "1.0.0",
        "max_risk": max_risk,
        "permissions": permissions,
        "host_services": legacy_manifest.get("permissions", {}).get("host_services", []),
        "python_deps": list(python_deps or []),
        "python_deps_size_mb": python_deps_size_mb,
        "ui_mode": "builtin_lazy",
        "entry_backend": "plugin.py",
        "entry_ui": None,
        "heavy": heavy,
        "heavy_label": heavy_label,
        "tools": legacy_manifest.get("tools", []),
    }

    pkg_name = f"{plugin_id}-{ext_manifest['version']}.aext"
    pkg_path = PACKAGES_DIR / pkg_name
    sha256, size_bytes = _write_deterministic_zip(
        pkg_path,
        {
            "manifest.json": json.dumps(ext_manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            "plugin.py": plugin_py,
        },
    )

    return {
        "id": ext_manifest["id"],
        "name": ext_manifest["name"],
        "version": ext_manifest["version"],
        "category": ext_manifest["category"],
        "description": ext_manifest["description"],
        "min_aether_version": ext_manifest["min_aether_version"],
        "max_risk": ext_manifest["max_risk"],
        "permissions": ext_manifest["permissions"],
        "host_services": ext_manifest["host_services"],
        "python_deps": ext_manifest["python_deps"],
        "python_deps_size_mb": ext_manifest["python_deps_size_mb"],
        "ui_mode": ext_manifest["ui_mode"],
        "entry_backend": ext_manifest["entry_backend"],
        "entry_ui": None,
        "heavy": ext_manifest["heavy"],
        "heavy_label": ext_manifest["heavy_label"],
        "sha256": sha256,
        "size_bytes": size_bytes,
        "package_file": f"packages/{pkg_name}",
        "installable": True,
        "builtin_plugin_id": plugin_id,
    }


def _package_reflex_pulse() -> dict[str, Any]:
    ext_manifest: dict[str, Any] = {
        "schema_version": "2.0",
        "id": "reflex-pulse",
        "name": "Test refleksu",
        "version": "1.0.0",
        "category": "hobby",
        "description": "Mini-rozszerzenie sandbox_html w stylu Smoked Glass: mierzy czas reakcji w milisekundach bez dostępu do session_token ani DOM hosta.",
        "min_aether_version": "1.0.0",
        "max_risk": "R0",
        "permissions": [],
        "host_services": [],
        "python_deps": [],
        "python_deps_size_mb": 0.0,
        "ui_mode": "sandbox_html",
        "entry_backend": None,
        "entry_ui": "ui/index.html",
        "heavy": False,
        "heavy_label": None,
        "tools": [],
    }
    pkg_name = "reflex-pulse-1.0.0.aext"
    pkg_path = PACKAGES_DIR / pkg_name
    sha256, size_bytes = _write_deterministic_zip(
        pkg_path,
        {
            "manifest.json": json.dumps(ext_manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            "ui/index.html": REFLEX_PULSE_HTML.encode("utf-8"),
        },
    )
    return {
        "id": ext_manifest["id"],
        "name": ext_manifest["name"],
        "version": ext_manifest["version"],
        "category": ext_manifest["category"],
        "description": ext_manifest["description"],
        "min_aether_version": ext_manifest["min_aether_version"],
        "max_risk": ext_manifest["max_risk"],
        "permissions": ext_manifest["permissions"],
        "host_services": [],
        "python_deps": [],
        "python_deps_size_mb": 0.0,
        "ui_mode": "sandbox_html",
        "entry_backend": None,
        "entry_ui": "ui/index.html",
        "heavy": False,
        "heavy_label": None,
        "sha256": sha256,
        "size_bytes": size_bytes,
        "package_file": f"packages/{pkg_name}",
        "installable": True,
        "builtin_plugin_id": None,
    }


def _lazy_builtin_entry(
    *,
    ext_id: str,
    name: str,
    category: str,
    description: str,
    max_risk: str,
    permissions: list[str],
    heavy: bool = False,
    heavy_label: str | None = None,
    python_deps: list[str] | None = None,
    python_deps_size_mb: float = 0.0,
    builtin_plugin_id: str | None = None,
    external_bridge: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": ext_id,
        "name": name,
        "version": "1.0.0",
        "category": category,
        "description": description,
        "min_aether_version": "1.0.0",
        "max_risk": max_risk,
        "permissions": permissions,
        "host_services": [],
        "python_deps": list(python_deps or []),
        "python_deps_size_mb": python_deps_size_mb,
        "ui_mode": "builtin_lazy",
        "entry_backend": None,
        "entry_ui": None,
        "heavy": heavy,
        "heavy_label": heavy_label,
        "sha256": None,
        "size_bytes": 0,
        "package_file": None,
        "installable": False,
        "builtin_plugin_id": builtin_plugin_id,
        "external_bridge": external_bridge,
    }


def _with_shared(html: bytes, src_dir: Path) -> bytes:
    """Put the shared stylesheet and script, and the extension's own parts, into its single page."""
    shared = EXT_SOURCES_DIR / "_shared"
    for marker, part in (
        (b"/*{{ULTRA_CSS}}*/", shared / "ultra.css"),
        (b"/*{{ULTRA_JS}}*/", shared / "ultra.js"),
        (b"/*{{LOGIC_JS}}*/", src_dir / "ui" / "logic.js"),
        (b"{{LL_SCRAMBLES}}", src_dir / "ll_scrambles.txt"),
    ):
        if marker in html:
            html = html.replace(marker, part.read_bytes().rstrip())
    if b"{{ORB_CSS}}" in html:
        html = html.replace(b"/*{{ORB_CSS}}*/", _orb_css())
        # Inside a script "</" could end it too early.
        html = html.replace(b"/*{{ORB_JSON}}*/null", (shared / "orb.json").read_bytes().strip().replace(b"</", b"<\\/"))
    return html


def _orb_css() -> bytes:
    """The parts of the app's stylesheet that draw the Orb, so Orb Forge can never show an older one."""
    css = (REPO_ROOT / "apps" / "desktop" / "src" / "index.css").read_text(encoding="utf-8")
    parts = [part.split("*/", 1)[1].split("/* orb-forge:end */", 1)[0] for part in css.split("/* orb-forge:start")[1:]]
    if len(parts) != 2:
        raise ValueError("index.css: expected two parts marked orb-forge:start / orb-forge:end")
    return "\n".join(part.strip() for part in parts).encode("utf-8")


def _package_sandbox_html(
    *,
    ext_id: str,
    name: str,
    category: str,
    description: str,
    max_risk: str = "R0",
    permissions: list[str] | None = None,
    has_backend: bool = False,
    tools: list[dict[str, Any]] | None = None,
    version: str = "1.0.0",
    host_services: list[str] | None = None,
    xp_cost: int = 0,
    extra_files: tuple[str, ...] = (),
) -> dict[str, Any]:
    src_dir = EXT_SOURCES_DIR / ext_id
    ui_html = _with_shared((src_dir / "ui" / "index.html").read_bytes(), src_dir)
    ext_manifest: dict[str, Any] = {
        "schema_version": "2.0",
        "id": ext_id,
        "name": name,
        "version": version,
        "category": category,
        "description": description,
        "min_aether_version": "1.0.0",
        "max_risk": max_risk,
        "permissions": list(permissions or []),
        "host_services": list(host_services or []),
        "python_deps": [],
        "python_deps_size_mb": 0.0,
        "ui_mode": "sandbox_html",
        "entry_backend": "plugin.py" if has_backend else None,
        "entry_ui": "ui/index.html",
        "heavy": False,
        "heavy_label": None,
        "tools": list(tools or []),
    }
    if xp_cost:
        ext_manifest["xp_cost"] = xp_cost
    if xp_cost or host_services:
        ext_manifest |= _english(ext_id)
    files: dict[str, bytes] = {
        "manifest.json": json.dumps(ext_manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        "ui/index.html": ui_html,
    }
    if has_backend:
        files["plugin.py"] = (src_dir / "plugin.py").read_bytes()
    files |= {name: (src_dir / name).read_bytes() for name in extra_files}

    pkg_name = f"{ext_id}-{version}.aext"
    pkg_path = PACKAGES_DIR / pkg_name
    sha256, size_bytes = _write_deterministic_zip(pkg_path, files)
    return {
        "id": ext_manifest["id"],
        "name": ext_manifest["name"],
        "version": ext_manifest["version"],
        "category": ext_manifest["category"],
        "description": ext_manifest["description"],
        "min_aether_version": ext_manifest["min_aether_version"],
        "max_risk": ext_manifest["max_risk"],
        "permissions": ext_manifest["permissions"],
        "host_services": ext_manifest["host_services"],
        "xp_cost": xp_cost,
        "python_deps": [],
        "python_deps_size_mb": 0.0,
        "ui_mode": "sandbox_html",
        "entry_backend": ext_manifest["entry_backend"],
        "entry_ui": "ui/index.html",
        "heavy": False,
        "heavy_label": None,
        "sha256": sha256,
        "size_bytes": size_bytes,
        "package_file": f"packages/{pkg_name}",
        "installable": True,
        "builtin_plugin_id": None,
    }


def build_catalog(voice_clone_dir: str | None = None) -> None:
    resolved_voice_clone_dir = (
        voice_clone_dir if voice_clone_dir is not None else os.environ.get("AETHER_VOICE_CLONE_DIR", "")
    ).strip()
    xtts_external_bridge: dict[str, Any] = {
        "kind": "xtts_local",
        "default_url": "http://127.0.0.1:8770",
        "settings_tab": "voice",
    }
    if resolved_voice_clone_dir:
        xtts_external_bridge["external_path"] = resolved_voice_clone_dir

    extensions: list[dict[str, Any]] = [
        # Stage 1 real installable .aext packages
        _package_from_plugin(
            plugin_id="duplicate-finder",
            category="productivity",
            max_risk="R2",
            permissions=["fs_read", "fs_write"],
        ),
        _package_from_plugin(
            plugin_id="git-scribe",
            category="dev",
            max_risk="R0",
            permissions=["fs_read"],
        ),
        _package_from_plugin(
            plugin_id="study-pdf",
            category="productivity",
            max_risk="R1",
            permissions=["fs_read"],
            python_deps=["fpdf2>=2.8,<3"],
            python_deps_size_mb=3.5,
            heavy=False,
            heavy_label="Wymaga fpdf2 (izolowane)",
        ),
        _package_reflex_pulse(),
        # Stage 2: 7 new sandbox_html .aext packages (0 kB in Core JS bundle)
        _package_sandbox_html(
            ext_id="dev-monitor",
            name="Porty & Procesy",
            category="dev",
            description="Lokalne porty nasłuchujące, top zużycia RAM/CPU/GPU VRAM oraz bezpieczne kończenie procesów (R3 + twarda blokada R4 procesów Windows).",
            max_risk="R3",
            permissions=["os_control", "subprocess"],
            has_backend=True,
            tools=[
                {"name": "snapshot", "description": "Odczyt portów, procesów i zasobów (R0).", "risk_level": "R0"},
                {"name": "terminate_process", "description": "Zakończenie niechronionego procesu po potwierdzeniu R3.", "risk_level": "R3"},
            ],
        ),
        _package_sandbox_html(
            ext_id="offline-inspector",
            name="Inspektor Offline (JSON / Diff / JWT / Hash)",
            category="dev",
            description="4 zakładki 100% lokalnie: walidacja i formatowanie JSON, Diff wiersz po wierszu, dekoder Base64/JWT/Unix oraz SHA-256/SHA-1/MD5.",
            max_risk="R0",
            permissions=[],
        ),
        _package_sandbox_html(
            ext_id="regex-cron-lab",
            name="RegEx & Cron Lab",
            category="dev",
            description="Tester wyrażeń regularnych z ochroną przed backtrackingiem (Web Worker 250 ms) oraz kreator Cron z polskim opisem i 5 najbliższymi uruchomieniami.",
            max_risk="R0",
            permissions=[],
        ),
        _package_sandbox_html(
            ext_id="arcade-timer",
            name="Mini-stoper (ao5/ao12) + orb-arcade",
            category="hobby",
            description="Precyzyjny stoper (przytrzymanie Spacji, ao5/ao12, wykres SVG) oraz lekka gra zręcznościowa orb-arcade w 60 fps.",
            max_risk="R0",
            permissions=[],
        ),
        _package_sandbox_html(
            ext_id="ear-circle",
            name="Trener słuchu & Koło kwintowe",
            category="hobby",
            description="Interaktywne koło kwintowe SVG z odsłuchem progresji (I–V–vi–IV, ii–V–I) oraz quiz rozpoznawania interwałów w Web Audio (zero sampli).",
            max_risk="R0",
            permissions=[],
        ),
        _package_sandbox_html(
            ext_id="maker-calc",
            name="Przelicznik projektowy (Maker Calc)",
            category="hobby",
            description="Skala i wymiary (mm/cm/in/px DPI), koszt materiału i energii elektrycznej (zł/kWh) oraz generator kodów QR SVG w 100% offline.",
            max_risk="R0",
            permissions=[],
        ),
        _package_sandbox_html(
            ext_id="blitz-notes",
            name="60-sekundowy Blitz z notatek",
            category="productivity",
            description="Sprint powtórkowy 60 s z wklejonych par pojęcie — definicja, powtórka błędnych kart oraz eksport do Markdown i HTML do druku.",
            max_risk="R0",
            permissions=[],
        ),
        _package_sandbox_html(
            ext_id="cfop-trainer",
            name="Trener kostki 3x3x3 (CFOP)",
            category="hobby",
            description="Trening ostatniej warstwy z puli 100 scrambli i pełnych ułożeń: stoper WCA, etapy CFOP, Ao5, Ao12 i Ao50, wykres postępu, ściąga 2-Look oraz start i stop dłońmi przed kamerą. O kamerę pyta przy pierwszym użyciu.",
            max_risk="R2",
            permissions=["os_control"],
            host_services=["cfop_data", "camera"],
            version="1.1.0",
        ),
        _package_sandbox_html(
            ext_id="room-sentinel",
            name="Strażnik Korytarza",
            category="system",
            description="Zapasowy telefon w domowej sieci Wi-Fi jako kamera: AETHER wykrywa na tym komputerze tylko ludzi, mówi „Ktoś idzie.” i pokazuje małe zdjęcie przy Orbie. Obraz zostaje w pamięci tego komputera, a adresy spoza sieci domowej są zablokowane.",
            max_risk="R2",
            permissions=["network"],
            host_services=["room_sentinel"],
            extra_files=("model/person.onnx", "model/LICENSE", "model/NOTICE.txt"),
        ),
        _package_sandbox_html(
            ext_id="page-watcher",
            name="Strażnik Stron",
            category="productivity",
            description="Lokalny monitor dostępności produktów i zmian na stronach WWW (Shopify z wariantami, JSON-LD, reguły tekstu i ceny): sprawdza po starcie PC i w tle, wyświetla kartę przy Orbie, czyta własny komunikat TTS i opcjonalnie wysyła powiadomienie push (ntfy.sh).",
            max_risk="R3",
            permissions=["network"],
            host_services=["page_watcher"],
        ),
        # Ultra shelf: the prices are also written in the backend (aether.core.xp_stats.ULTRA_PRICES).
        _package_sandbox_html(
            ext_id="ultra-orb-forge",
            name="Kuźnia Orba",
            category="hobby",
            description="Cztery skórki Orba (Obsidian Eclipse, Cryo Prism, Solar Ember, Ghost Violet) i styl oczu z podglądem wszystkich 11 stanów. Zmienia tylko kolory, więc nie obciąża karty graficznej.",
            max_risk="R0",
            host_services=["orb_style"],
            version="1.1.0",
            xp_cost=200,
        ),
        _package_sandbox_html(
            ext_id="ultra-command-center",
            name="Centrum Dowodzenia PC",
            category="system",
            description="Wykresy procesora, pamięci, karty graficznej i dysku na żywo oraz tryby Skupienie, Gra i Praca. Programy zamyka tylko po zgodzie R3.",
            max_risk="R3",
            permissions=["os_control"],
            host_services=["metrics", "run_steps"],
            xp_cost=300,
        ),
        _package_sandbox_html(
            ext_id="ultra-second-brain",
            name="Drugi Mózg",
            category="productivity",
            description="Mapa powiązań między notatkami, karteczką i historią rozmów z wyszukiwaniem tematów i podsumowaniem. Powstaje na tym komputerze po zgodzie R2.",
            max_risk="R2",
            permissions=["fs_read"],
            host_services=["knowledge_graph"],
            xp_cost=400,
        ),
        _package_sandbox_html(
            ext_id="ultra-macro-studio",
            name="Studio Makr",
            category="productivity",
            description="Wizualny kreator makr: dźwięk, raport dnia, programy, strony i stoper w jednym ciągu, z podglądem kroków i zgodą przed uruchomieniem.",
            max_risk="R3",
            permissions=["os_control"],
            host_services=["run_steps"],
            xp_cost=500,
        ),
        # External local XTTS-v2 bridge card (zero torch in Core)
        _lazy_builtin_entry(
            ext_id="xtts-local-bridge",
            name="XTTS-v2 Local Bridge",
            category="ai_media",
            description="Lekki mostek statusu i konfiguracji do zewnętrznego serwera klonu głosu (%USERPROFILE%\\aether-voice-clone\\ na 127.0.0.1:8770). Zero torch i XTTS w rdzeniu Basic.",
            max_risk="R0",
            permissions=["gpu_optional"],
            heavy=True,
            heavy_label="Zewnętrzny serwer XTTS-v2 (0 MB w Core)",
            external_bridge=xtts_external_bridge,
        ),
        # Heavy AR module (lazy-loaded, disabled from Basic startup)
        _lazy_builtin_entry(
            ext_id="aether-space",
            name="AetherSpace (AR i gesty dłoni)",
            category="ai_media",
            description="Scena AR z kamerą na żywo, szkieletem dłoni i pływającymi oknami na CPU (0 MB VRAM). Ładowana leniwie poza rdzeniem Basic.",
            max_risk="R1",
            permissions=["os_control"],
            heavy=True,
            heavy_label="Wymaga mediapipe",
            python_deps=["mediapipe>=1.5,<2.0", "numpy>=2.0"],
            python_deps_size_mb=145.0,
        ),
        # Remaining optional lazy-loaded modules (Stage 2 migration targets)
        _lazy_builtin_entry(
            ext_id="gcode-inspector",
            name="Inspektor G-code",
            category="hobby",
            description="Czas druku, zużycie filamentu, wymiary modelu i podgląd warstw G-code (tylko odczyt).",
            max_risk="R0",
            permissions=["fs_read"],
            builtin_plugin_id="gcode-inspector",
        ),
        _lazy_builtin_entry(
            ext_id="music-chord-lab",
            name="Laboratorium akordów",
            category="hobby",
            description="Akordy, skale, progresje i koło kwintowe z odsłuchem Web Audio.",
            max_risk="R0",
            permissions=[],
            builtin_plugin_id="music-chord-lab",
        ),
        _lazy_builtin_entry(
            ext_id="metronome-studio",
            name="Metronom Studio",
            category="hobby",
            description="Precyzyjny metronom z Tap Tempo, podziałami i akcentem.",
            max_risk="R0",
            permissions=[],
            builtin_plugin_id="metronome-studio",
        ),
        _lazy_builtin_entry(
            ext_id="speed-scramble",
            name="Speedcubing & Timer",
            category="hobby",
            description="Mieszania WCA, timer kostki oraz statystyki Ao5 i Ao12.",
            max_risk="R1",
            permissions=[],
            builtin_plugin_id="speed-scramble",
        ),
        _lazy_builtin_entry(
            ext_id="sqlite-inspector",
            name="Inspektor SQLite",
            category="dev",
            description="Przegląd tabel i bezpieczne zapytania SELECT w lokalnych bazach SQLite.",
            max_risk="R0",
            permissions=["fs_read"],
            builtin_plugin_id="sqlite-inspector",
        ),
        _lazy_builtin_entry(
            ext_id="http-scratchpad",
            name="Brudnopis HTTP",
            category="dev",
            description="Pojedyncze żądania HTTP z podglądem nagłówków, czasu odpowiedzi i JSON.",
            max_risk="R2",
            permissions=["network"],
            builtin_plugin_id="http-scratchpad",
        ),
        _lazy_builtin_entry(
            ext_id="regex-log-tailer",
            name="Podgląd logów (Regex)",
            category="dev",
            description="Podgląd końca pliku logu z filtrem regex i licznikiem błędów.",
            max_risk="R0",
            permissions=["fs_read"],
            builtin_plugin_id="regex-log-tailer",
        ),
        _lazy_builtin_entry(
            ext_id="qr-barcode-lab",
            name="Generator QR i kodów",
            category="productivity",
            description="Tworzenie kodów QR (tekst, Wi-Fi, wizytówka) i EAN-13 z zapisem.",
            max_risk="R1",
            permissions=["fs_write"],
            builtin_plugin_id="qr-barcode-lab",
        ),
        _lazy_builtin_entry(
            ext_id="net-pulse",
            name="NetPulse (Diagnostyka sieci)",
            category="system",
            description="Karty sieciowe, czas odpowiedzi DNS i kontrola połączenia z hostami.",
            max_risk="R1",
            permissions=["network"],
            builtin_plugin_id="net-pulse",
        ),
        _lazy_builtin_entry(
            ext_id="markdown-studio",
            name="Studio Markdown",
            category="productivity",
            description="Edytor Markdown z podglądem, spisem treści i eksportem.",
            max_risk="R1",
            permissions=[],
            builtin_plugin_id="markdown-studio",
        ),
        _lazy_builtin_entry(
            ext_id="notes-quickpad",
            name="Szybkie notatki",
            category="productivity",
            description="Lokalne notatki z tagami, przypinaniem, koszem i eksportem .md.",
            max_risk="R1",
            permissions=[],
            builtin_plugin_id="notes-quickpad",
        ),
        _lazy_builtin_entry(
            ext_id="habit-streak",
            name="Nawyki i passy",
            category="productivity",
            description="Śledzenie codziennych nawyków, pass i kalendarza postępów.",
            max_risk="R1",
            permissions=[],
            builtin_plugin_id="habit-streak",
        ),
        _lazy_builtin_entry(
            ext_id="flashcard-deck",
            name="Fiszki (Spaced Repetition)",
            category="productivity",
            description="Talie fiszek z powtórkami w odstępach oraz importem CSV i Markdown.",
            max_risk="R1",
            permissions=[],
            builtin_plugin_id="flashcard-deck",
        ),
        _lazy_builtin_entry(
            ext_id="focus-tracker",
            name="Licznik skupienia",
            category="productivity",
            description="Sesje głębokiej pracy powiązane z timerem i dziennymi statystykami.",
            max_risk="R1",
            permissions=[],
            builtin_plugin_id="focus-tracker",
        ),
        _lazy_builtin_entry(
            ext_id="cron-date-lab",
            name="Daty, strefy i Cron",
            category="dev",
            description="Różnice dat, dni robocze, strefy czasowe, harmonogramy cron i odliczanie.",
            max_risk="R0",
            permissions=[],
            builtin_plugin_id="cron-date-lab",
        ),
        _lazy_builtin_entry(
            ext_id="file-organizer",
            name="Porządkowanie plików",
            category="productivity",
            description="Podgląd porządków w folderze, przeniesienie po zgodzie R2 i bezpieczne cofanie.",
            max_risk="R2",
            permissions=["fs_read", "fs_write"],
            builtin_plugin_id="file-organizer",
        ),
    ]

    for entry in extensions:
        entry |= _english(entry["id"])
    catalog = {
        "schema_version": "1.0",
        "generated_at": datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc).isoformat(),
        "extensions": extensions,
    }
    CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    (CATALOG_DIR / "catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Built {len(extensions)} catalog entries ({sum(1 for e in extensions if e['installable'])} .aext packages).")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build AETHER Extension Store catalog and .aext packages.")
    parser.add_argument(
        "--voice-clone-dir",
        default=None,
        help="Optional local path to external XTTS-v2 voice clone server (falls back to AETHER_VOICE_CLONE_DIR).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    build_catalog(voice_clone_dir=args.voice_clone_dir)
