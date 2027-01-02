# AETHER extensions and the Extension Store

> **How `.aext` packages are built, checked, installed and isolated.** A small core starts fast, and everything else is added only when you want it.

**On this page:**
[1. Package format](#1-package-format) ·
[2. Catalog and sources](#2-catalog-and-sources) ·
[3. Installation and isolation](#3-installation-and-isolation) ·
[4. Bridge for `sandbox_html` pages](#4-bridge-for-sandbox_html-pages) ·
[5. What is in the catalog](#5-what-is-in-the-catalog)

AETHER has two layers:

1. **AETHER core:** the desktop interface with three areas, the floating Orb, chat with Gemini (and an optional comparison with a local Ollama model), voice (Supertonic 3 by default, with Windows SAPI5 as a fallback), R0–R4 permissions, History, routines and the daily brief, Settings, the plugin manager and the Store. The core **does not need** heavy libraries such as `torch`, `XTTS-v2`, `mediapipe`, `opencv-python`, `fpdf2` or `pytesseract`.
2. **Extension Store:** separate, installable packages. Each one has its own manifest, a **SHA-256** checksum, a list of permissions, optional Python dependencies in an isolated folder and a safe type of interface (`declarative`, `sandbox_html` or `builtin_lazy`).

> **Compatibility:** the format works together with the plugins in `plugins/` and the closed list of host services in `backend/aether/plugins/host_api.py`. To write a plugin, start with [PLUGINS.md](PLUGINS.md).

---

## 1. Package format

A package is an ordinary ZIP archive (`.aext` is recommended, `.zip` also works) without symbolic links and without paths that leave the archive.

```text
my-extension-1.0.0.aext (ZIP)
├── manifest.json       # Required: metadata, permissions, dependencies, UI mode
├── plugin.py           # Optional (when entry_backend is set): tools run with python -I
└── ui/
    └── index.html      # Optional (when ui_mode is "sandbox_html"): isolated interface
```

### `manifest.json` (schema `2.0`, also accepts `1.0`)

| Field | Type | Required | Description |
|---|---|---|---|
| `schema_version` | `"2.0"` \| `"1.0"` | no (`"2.0"` by default) | Version of the manifest schema. |
| `id` | `string` (`^[a-z0-9][a-z0-9-]{1,48}$`) | yes | Unique identifier of the extension. |
| `name` | `string` | yes | Name shown in the Store and the plugin manager. |
| `version` | `string` (SemVer) | yes | Version of the package, for example `"1.0.0"`. |
| `category` | `"productivity"` \| `"dev"` \| `"hobby"` \| `"ai_media"` \| `"system"` | yes | Category in the Store. |
| `description` | `string` | yes | Short description for the user. |
| `name_en`, `description_en`, `heavy_label_en` | `string \| null` | no | Texts shown when the app is in English. |
| `min_aether_version` | `string` | no (`"1.0.0"` by default) | Lowest version of the AETHER core that is needed. |
| `max_risk` | `"R0"` \| `"R1"` \| `"R2"` \| `"R3"` \| `"R4"` | no (`"R0"` by default) | Highest risk level of the tools in the package. `R4` is always blocked. |
| `permissions` | `string[]` | no (empty by default) | Declared permissions: `fs_read`, `fs_write`, `network`, `subprocess`, `os_control`, `gpu_optional`. |
| `host_services` | `string[]` | no | Host services the package may ask for. For a `sandbox_html` page these are the actions of the [bridge](#4-bridge-for-sandbox_html-pages). For packages with a built-in panel they come from `backend/aether/plugins/host_api.py`. |
| `python_deps` | `string[]` | no | PyPI packages installed only in the extension's own `site-packages`, never in `backend\.venv`. |
| `python_deps_size_mb` | `number` | no | Estimated size of the Python dependencies in MB, shown on the permission card. |
| `ui_mode` | `"declarative"` \| `"sandbox_html"` \| `"builtin_lazy"` | no (`"declarative"` by default) | How the interface is displayed. |
| `entry_backend` | `string \| null` | no | Path of the Python file in the package, for example `"plugin.py"`. |
| `entry_ui` | `string \| null` | no | Path of the HTML file for `sandbox_html`, for example `"ui/index.html"`. |
| `heavy`, `heavy_label` | `boolean`, `string \| null` | no | Marks a package with heavy dependencies and gives the short label on its card, for example `"Needs mediapipe"`. |
| `xp_cost` | `integer` | no | Price of the unlock in XP. For Ultra packages the price saved in the backend applies. |
| `sha256`, `size_bytes` | `string` (64 hex), `integer` | in the catalog | Checksum and size of the whole archive. |
| `tools` | `object[]` | no | Declaration of tools that follows `PluginToolManifest` (v1.0). |

A manifest with a field that is not on this list is rejected.

---

## 2. Catalog and sources

The catalog, `catalog/catalog.json`, lists the installable packages and the optional modules that are built into AETHER:

```json
{
  "schema_version": "1.0",
  "generated_at": "2026-12-30T00:00:00+00:00",
  "extensions": [
    {
      "id": "my-extension",
      "name": "My extension",
      "name_en": "My extension",
      "version": "1.0.0",
      "category": "productivity",
      "description": "A short description for the Store.",
      "description_en": "A short description for the Store.",
      "min_aether_version": "1.0.0",
      "max_risk": "R0",
      "permissions": [],
      "python_deps": [],
      "python_deps_size_mb": 0,
      "ui_mode": "sandbox_html",
      "entry_backend": null,
      "entry_ui": "ui/index.html",
      "heavy": false,
      "heavy_label": null,
      "package_file": "packages/my-extension-1.0.0.aext",
      "sha256": "<64-hex>",
      "size_bytes": 4096,
      "installable": true
    }
  ]
}
```

- **Local source (default, always on):** `catalog/catalog.json` in the repository and a local cache in `%LOCALAPPDATA%\AETHER\store_cache` (on Linux `~/.local/share/AETHER/store_cache`). It works without the internet.
- **Optional HTTPS sources:** you can add the full address of your own `catalog.json`.
  - **Only** `https://` addresses are accepted. `http://`, `file://`, and local or private addresses are rejected (SSRF protection).
  - **There are no automatic connections in the background.** Remote catalogs are read only when you click **Check for updates**.

---

## 3. Installation and isolation

1. **Checksum before unpacking.** The installer calculates the SHA-256 of the archive and compares it with `catalog.json`. A package that does not match is rejected.
2. **Archive protection**
   - **Zip-slip:** paths with `..`, absolute paths (`/`, `\`) and drive letters (`C:`) are rejected.
   - **Symbolic links** are detected from the POSIX permission bits in the ZIP header and rejected.
   - The limits are **50 MB** after unpacking and 500 files.
3. **Atomic installation**
   - Extensions go only to `%LOCALAPPDATA%\AETHER\extensions\<id>\<version>\` (on Linux `~/.local/share/AETHER/extensions/<id>/<version>/`).
   - A new version is unpacked to a temporary folder and its manifest is checked. Only then does it replace the entry in SQLite. After an error AETHER goes back to the previous version.
4. **Isolated Python dependencies (`python_deps`)**
   - They **never** reach the core environment, `backend\.venv`.
   - They are installed in `<install_path>/site-packages` (`pip install --target`), which only the extension's `python -I` subprocess can use.
   - Without an internet connection or R3 consent the installation stops, and the temporary folder is removed.
5. **Consent before installation.** A permission card always appears first:

   | Package | Consent |
   |---|---|
   | `max_risk` of R0 or R1, without `python_deps`, `subprocess`, `fs_write` and `os_control` | **R2** |
   | `python_deps`, `subprocess`, `fs_write`, `os_control`, or `max_risk` of R2 or R3 | **R3** |
   | `max_risk` of R4 | **Always blocked** |

   When you choose many packages, you see one combined card with the highest level among them. They are installed one after another, and an error in one does not stop the rest.
6. **No access to secrets.** The Python part of an extension runs in an isolated process (`python -I`) with a reduced environment, without `AETHER_SESSION_TOKEN`, `GEMINI_API_KEY` and other secrets, and with a hard timeout. A tool of level R2 or R3 needs your consent each time, whatever consent you gave during installation.

---

## 4. Bridge for `sandbox_html` pages

The page runs in an `<iframe sandbox="allow-scripts">` without `allow-same-origin`. In the built app it loads from `http://aether-ext.localhost/<id>` with its own CSP that allows inline code only and **no network**. The page never receives the `session_token` and cannot read the AETHER window. It can only send `postMessage` messages from this list:

| Message from the page | What it does |
|---|---|
| `aether:ext:ready` | Says that the page is ready. AETHER answers with `aether:host:init` |
| `aether:ext:ping` | Tests the connection (`aether:host:pong`) |
| `aether:ext:notify` | Shows a short text above the page (up to 200 characters) |
| `aether:ext:load_state`, `aether:ext:save_state` | Reads or saves the state of the extension in SQLite (`aether:host:state_loaded`) |
| `aether:ext:send_to_chat` | Passes a question to the chat (up to 1,000 characters) |
| `aether:ext:export_file` | Offers a file to save: `.md`, `.html`, `.svg`, `.txt`, `.json` or `.csv` |
| `aether:ext:award_xp` | Reports a finished activity (`blitz`, `focus` or `mode`). The backend decides about the points |
| `aether:ext:run_tool` | Asks to run a tool declared in the manifest. The backend checks it with R0–R4 (`aether:host:tool_result`) |
| `aether:ext:host_action` | Asks for a host action (`aether:host:action_result`) |

`aether:host:init` carries the language (`pl` or `en`), the theme, the saved state and the look of the Orb. AETHER sends it again when you change the language.

**Host actions** come from a closed list and work only for extensions that declared them in `host_services`:

| Action | Level | What it does |
|---|---|---|
| `metrics` | R0 | Reads the load of the CPU, RAM, GPU and disk |
| `orb_style` | R0 | Changes the skin and eyes of the Orb |
| `knowledge_graph` | R2 | Builds a local map of links between notes, the scratchpad and conversations |
| `run_steps` | R2, or R3 when it closes programs | Runs up to 10 steps as an ordinary AETHER task |
| `cfop_data` | R0 | Saves and reads the solves and scrambles of the cube trainer in SQLite |
| `camera` | R2 for the first start, then R0 | Turns the local camera on and off, and passes preview frames and palm positions to the cube trainer |
| `room_sentinel` | R2 for every start, otherwise R0 | Watches a camera in the home network and finds people; also settings, preview frames and the list of detections |
| `page_watcher` | R2 when adding a page or enabling monitoring, otherwise R0 | Watches public HTTPS product pages (Shopify variants, JSON-LD, text and price rules) with local TTS, Orb alerts and optional ntfy push |

The first camera start asks for R2 consent, and AETHER remembers the answer for that extension. Turning the extension off or uninstalling it clears the consent. The page never opens the camera itself.

Room Sentinel is asked about at every start. The question names the address of the camera, and the backend refuses the start if that address changed in the meantime. A new camera address also stops the watch.

From R2 up, the question is shown by the AETHER window, not by the page. The backend sets the risk level, each step still goes through the `PermissionManager`, and R4 is blocked.

---

## 5. What is in the catalog

The catalog has 36 entries: **18 installable packages** and 18 optional modules that are built into AETHER and load on demand (`installable: false`).

| Package | Name | UI mode | Highest tool risk | Consent to install |
|---|---|---|---|---|
| `duplicate-finder` | Duplicate Finder | `builtin_lazy` | R2 | R3 |
| `git-scribe` | Git Scribe | `builtin_lazy` | R0 | R2 |
| `study-pdf` | Study PDF | `builtin_lazy` | R1 | R3 (`fpdf2`) |
| `reflex-pulse` | Reflex Test | `sandbox_html` | R0 | R2 |
| `dev-monitor` | Ports & Processes | `sandbox_html` | R3 | R3 |
| `offline-inspector` | Offline Inspector (JSON / Diff / JWT / Hash) | `sandbox_html` | R0 | R2 |
| `regex-cron-lab` | RegEx & Cron Lab | `sandbox_html` | R0 | R2 |
| `cfop-trainer` | 3x3x3 Cube Trainer (CFOP) | `sandbox_html` | R2 | R3 |
| `room-sentinel` | Room Sentinel | `sandbox_html` | R2 | R3 |
| `page-watcher` | Page Watcher | `sandbox_html` | R3 | R3 |
| `arcade-timer` | Mini Timer (ao5/ao12) + orb-arcade | `sandbox_html` | R0 | R2 |
| `ear-circle` | Ear Trainer & Circle of Fifths | `sandbox_html` | R0 | R2 |
| `maker-calc` | Maker Calculator | `sandbox_html` | R0 | R2 |
| `blitz-notes` | 60-second Notes Blitz | `sandbox_html` | R0 | R2 |
| `ultra-orb-forge` | Orb Forge (Ultra, 200 XP) | `sandbox_html` | R0 | R2 |
| `ultra-command-center` | PC Command Center (Ultra, 300 XP) | `sandbox_html` | R3 | R3 |
| `ultra-second-brain` | Second Brain (Ultra, 400 XP) | `sandbox_html` | R2 | R3 |
| `ultra-macro-studio` | Macro Studio (Ultra, 500 XP) | `sandbox_html` | R3 | R3 |

- The four **Ultra** packages are unlocked with XP. The backend checks the price, your balance and the unlock, also during installs and updates.
- What each package does: [DOCUMENTATION.md](DOCUMENTATION.md#6-extension-store-and-plugin-sdk).
- Sources of the `sandbox_html` pages are in `scripts/extension_sources/` (the page of Reflex Test is inside the build script). This command builds the packages and the catalog again, with the same result every time:

  ```cmd
  backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
  ```

- `room-sentinel` contains a person detection model: NanoDet-Plus from the [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet), under the Apache License 2.0. Its license and origin are in `model/` in the package.
- `xtts-local-bridge` is a card that shows the status of your own XTTS-v2 server. The core contains no `torch`.

### Roadmap (not part of 1.0.0)

The plan is to move the built-in optional modules out of the core and into separate `.aext` packages, keeping their data in SQLite. AetherSpace and OCR would become packages with isolated dependencies (`mediapipe`, `opencv-python`, `pytesseract`). No date is set.
