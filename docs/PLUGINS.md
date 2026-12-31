# AETHER 1.0: plugin SDK guide

> **Add your own tool to AETHER in a few minutes.** With the small, dependency-free `aether_plugin_sdk` package (`packages/plugin-sdk/`) you write one Python file. AETHER checks it, tests it in isolation and registers it only after you approve it. No core file has to change.

**On this page:**
[1. Structure of a plugin](#1-structure-of-a-plugin) ·
[2. Quick start](#2-quick-start) ·
[3. How plugins are checked and isolated](#3-how-plugins-are-checked-and-isolated) ·
[4. Example in the repository](#4-example-in-the-repository) ·
[5. Built-in plugins](#5-built-in-plugins)

After you turn a plugin on in the **Plugins** view, its tools are registered in the `ToolRegistry`, and the dynamic top-K filter (`tool_retriever.py`) finds them for Gemini.

---

## 1. Structure of a plugin

Each plugin has its own folder, `plugins/<plugin-id>/`:

```text
plugins/
└── pomodoro-timer/
    ├── manifest.json   # Permissions (schema 1.0), risk level R0–R3 and tools
    └── plugin.py       # Tools built with AetherPlugin, and run_tool(tool_name, args)
```

---

## 2. Quick start

### Step 1: write `plugins/my-plugin/plugin.py`

```python
from __future__ import annotations
from typing import Any
from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="my-plugin",
    name="My plugin",
    version="1.0.0",
    description="Converts temperatures. No files and no network (R0).",
    author="Your name",
    risk_level="R0",
    capabilities=("pure_computation",),
)

@plugin.tool(
    name="convert_temp",
    title="Temperature converter",
    short_description="Converts degrees Celsius to Fahrenheit and kelvins.",
    examples=[
        "convert 25 degrees celsius to fahrenheit",
        "how many kelvins is 0 degrees celsius",
    ],
    tags=["temperature", "celsius", "fahrenheit", "kelvin", "converter"],
    params={
        "celsius": Param(
            "number",
            "Temperature in degrees Celsius (-273.15 to 10000).",
            required=True,
            minimum=-273.15,
            maximum=10000,
        ),
    },
    sample_args={"celsius": 20.0},
)
def convert_temp(celsius: float) -> dict[str, Any]:
    fahrenheit = round(celsius * 9.0 / 5.0 + 32.0, 2)
    kelvin = round(celsius + 273.15, 2)
    return {
        "celsius": celsius,
        "fahrenheit": fahrenheit,
        "kelvin": kelvin,
        "summary": f"{celsius} °C = {fahrenheit} °F = {kelvin} K.",
    }

def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Required entry point, called by the isolated PluginRunner (python -I)."""
    return plugin.run(tool_name, args)
```

### Step 2: generate `manifest.json` (schema v1.0)

Run this in the main folder of the repository:

```cmd
backend\.venv\Scripts\python.exe -c "from pathlib import Path; import sys; sys.path.insert(0, 'packages/plugin-sdk'); sys.path.insert(0, 'plugins/my-plugin'); import plugin; plugin.plugin.write_manifest(Path('plugins/my-plugin'))"
```

The SDK writes a correct `manifest.json` with:

- `"schema_version": "1.0"`;
- `"additionalProperties": false` in the `args_schema` of every tool;
- `examples` and `tags`, which BM25-lite in `tool_retriever.py` uses directly, so add phrases in every language you speak to AETHER;
- `sample_args`, which the isolated smoke tests (`python -I`) run.

### Step 3: turn it on

1. Open **Plugins** in the side menu (the *Installed* tab) and click **Reload**.
2. Move the switch on the card of your plugin. AETHER checks the code, runs the tests in isolation and shows what the plugin can do.
3. Click **Accept and turn on**.

To go through the steps one by one, open the details of the card and use **Validate → Test in isolation → Approve → Turn on**.

The tool is now available as `plugin.my-plugin.convert_temp`, and Gemini can choose it. Your consent covers only this version of the files. Any change turns the plugin off until you approve it again.

---

## 3. How plugins are checked and isolated

- **Arguments are checked while running.** `plugin.run(tool_name, args)` rejects unknown tools, extra keys, wrong types (also a `bool` instead of an `int`) and values outside `minimum`, `maximum` or `enum`. The security tests in `PluginRunner` therefore pass without extra work.
- **The AST validator (`backend/aether/plugins/validator.py`)** rejects:
  - `subprocess`, `ctypes`, `winreg`, `eval`, `exec`, `__import__`, `pickle`, `shell=True`, dunder reflection (`__subclasses__`), secrets in the code and imports of `aether.*`;
  - `admin: true` and `risk_level: "R4"`;
  - network modules (`urllib`, `httpx`, `socket`), unless the manifest declares `"network": true`.
- **Isolation with `python -I`.** `PluginRunner` gives the plugin only its own folder and `packages/plugin-sdk`, without the session token and without API keys in the environment. A tool has 5 seconds and 64 KB of output.

More about the limits of this isolation: [SECURITY.md](SECURITY.md#6-plugins).

---

## 4. Example in the repository

See [plugins/pomodoro-timer/plugin.py](../plugins/pomodoro-timer/plugin.py) and [plugins/pomodoro-timer/manifest.json](../plugins/pomodoro-timer/manifest.json). They provide the **R0** tools `plan_session` and `estimate_cycles`.

Built-in plugins that need the system, the database or the network use host services declared in `permissions.host_services`. That list is closed, and your own plugins cannot use it.

---

## 5. Built-in plugins

All 27 are turned off by default. Once turned on, they work in the *Plugins* view, in `Ctrl+K`, with `/plugin <id>` and in a conversation. You enter folders, files and addresses in the settings of the plugin, and the AI cannot change them.

| ID | Category | What it does | Risk |
|---|---|---|---|
| `git-pulse` | Developer | Branch, changes and the latest commits of the repositories you choose | R0 |
| `dev-ports` | Developer | TCP ports in use, and ending a process | R0, ending a process R2 |
| `text-dev-toolkit` | Developer | JSON, Base64, URL, SHA-256, regular expressions, Unix time, a text counter | R0 |
| `unit-color-calc` | Developer | Units, colors and a safe calculator | R0 |
| `sqlite-inspector` | Developer | Tables and `SELECT` queries in databases from the settings | R0, read only |
| `http-scratchpad` | Developer | Single HTTP requests with headers, time and JSON | GET R1, methods that change data R2 (network) |
| `regex-log-tailer` | Developer | The end of a log file with a filter, regular expressions and an error counter | R0, read only |
| `cron-date-lab` | Developer | Date differences, working days, time zones, cron and countdowns | R0 |
| `git-scribe` | Developer | A description of staged changes and commit message ideas (Ollama or rules), without commit or push | R0, Gemini R2 |
| `notes-quickpad` | Productivity | Notes with tags, a trash folder and `.md` export | R0, saving R1 |
| `focus-tracker` | Productivity | Focus sessions and statistics | R0, start and stop R1 |
| `file-organizer` | Productivity | Preview of a folder tidy-up, duplicates, moving and undoing | R0, moving and undoing R2 |
| `qr-barcode-lab` | Productivity | QR codes (text, Wi-Fi, contact card) and EAN-13, copying and saving | R0, saving R1 |
| `flashcard-deck` | Productivity | Flashcards with spaced repetition, CSV and Markdown import | R0, changes R1 |
| `habit-streak` | Productivity | Habits, streaks and a calendar | R0, changes R1 |
| `markdown-studio` | Productivity | A Markdown editor with a preview, table of contents and export | R0, saving R1 |
| `duplicate-finder` | Productivity | Identical files in a folder. Copies go to a quarantine and are never deleted | R0, moving and undoing R2 |
| `study-pdf` | Productivity | A review sheet: text or Markdown on a single A4 page in PDF | R0, saving and opening R1 |
| `weather-openmeteo` | Network | Weather and a forecast from Open-Meteo, without a key | R1 (network) |
| `rss-digest` | Network | Headlines from the feeds you choose, and a summary | R1, Gemini R2 |
| `net-pulse` | Network | Network cards, DNS time and connection time to hosts from the settings | R0, measuring R1 (network) |
| `system-sentinel` | System | Load of the computer and rare warnings next to the Orb | R0 |
| `metronome-studio` | Hobby and Studio | A metronome with Tap Tempo | R0 |
| `klipper-monitor` | Hobby and Studio | State of a 3D printer from Moonraker, read only | R1 (home network) |
| `speed-scramble` | Hobby and Studio | Speedcubing scrambles and a timer, Ao5 and Ao12 | R0, saving R1 |
| `music-chord-lab` | Hobby and Studio | Chords, scales, progressions and the circle of fifths with Web Audio sound | R0 |
| `gcode-inspector` | Hobby and Studio | Time, filament, dimensions, a layer preview and a warning about bed clips | R0, read only |

The `plugins/` folder also has three older examples: `pomodoro-timer` and `workspace-notes` in *Productivity*, and `text-utils` in *Developer*.
