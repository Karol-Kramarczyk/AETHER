# Changelog

All notable changes to **AETHER** are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [Unreleased]

Planned for 1.1.0.

### Added

- **Room Sentinel** (`room-sentinel`): a spare phone in your home network becomes a camera that warns you when somebody comes. AETHER reads its MJPEG or RTSP stream, finds only people with a small model on your CPU, says *Someone is coming.* with a local voice and shows a small picture by the Orb.
  - The threshold, the time between alerts, the checked frames per second, the spoken words, Do Not Disturb and a silent mode can be set in its panel, which also has a live preview and the last 10 detections.
  - Only addresses in the home network are accepted, for the camera and for the optional webhook. Pictures stay in RAM. Installing needs R3 consent and every start needs R2. `Ctrl+Alt+F9` cuts the connection and removes the pictures.
- **Instant answers** in `Ctrl+K` and in the command bars of the Orb: math with `+ - * / ^ %` and parentheses, units (length, mass, data, temperature, time) and colors (`HEX`, `RGB`, `HSL`) with a swatch. They are counted on your computer by a small parser without `eval`. `Enter` or a click copies the result.
- **Quick clipboard actions by the Orb:** translate between Polish and English, fix the style and grammar, shorten, explain simply, or save to the Note Vault. The answer appears by the Orb with *Copy* and *Open*. The four AI actions need R2 consent and the text is masked first. Saving a note uses no AI.
- **Check for updates** in *Settings → General and Orb → About*. It compares your version with the newest GitHub release, only after a click and without sending any data about you.
- **Cube trainer 1.1.0:** an SVG chart of the last 50 solves with the current `Ao12`, the best time and `DNF` marks, separate for each mode, and a searchable 2-Look OLL and PLL cheat sheet.
- **Orb Forge 1.1.0:** the preview is now the real hexagonal Orb, built from the same code and styles as the app, with a button for each of the 11 states.

### Changed

- The clipboard shortcut opens the new menu instead of analyzing the text right away.

### Fixed

- Eight labels stayed in Polish in the English interface.
- The title of a note cut the closing bracket of `[REDACTED]`.

## [1.0.0] - 2026-12-31

### Orb and interface (Tauri 2 + React 19)

- A floating hexagonal Orb in a frameless window that stays on top and can be dragged anywhere, with a system tray menu.
- **11 Orb looks** with one fixed order of priority: `muted` > `blocked` > `consent` > `listening` > `thinking` > `speaking` > `success` > `music` > `focus` > `sleep` > `idle`. A light runs around the thinking Orb, a small shield marks a waiting consent, a note marks music (also in Do Not Disturb) and a crescent marks focus time.
- Short, light transitions for messages, consent cards, views, buttons and Orb bars. They use only `transform` and `opacity` (the thinking Orb also uses SVG `stroke-dashoffset`), pause in a hidden window and respect `prefers-reduced-motion`.
- Orb context bars for volume, timers, music, computer status and longer tasks.
- Automatic Do Not Disturb in full-screen games and apps.
- Two themes: *Obsidian Glass* and *Obsidian Matte*, which has no blur and suits graphics cards with 4 GB of VRAM.
- A violet accent by default, in the colors of the Orb and the website. Settings offer four more.
- A small core (under 500 kB of JavaScript in the main file) with views that load on demand.
- **English and Polish**, chosen in Settings, in the installer or by the language of Windows.

### Safety (R0–R4) and local-first privacy

- Every tool and extension goes through the Tool Registry and the Permission Manager (`R0`–`R4`), with a hard `R4` block for sensitive windows and Windows system processes.
- The local backend listens only on `127.0.0.1`, with a session token kept in Rust memory, `Host` validation, CSRF protection and empty `localStorage` and `sessionStorage`.
- Mandatory masking of secrets (`redact_text`) before anything goes to Google Gemini, and a global Kill-Switch: `Ctrl+Alt+F9`.
- Audit Center (`/audit`) with **persistent Undo in SQLite v15**. It covers folder tidy-ups and window layouts, works after a restart, checks the saved data before use and keeps the newest 20 entries.

### “Hey AETHER” and voice

- **Two-stage local speech recognition** (`faster-whisper` on the CPU, `int8`, no `torch`): the optional small `tiny` model listens for the wake phrase, and the multilingual `small` model transcribes commands. Without `tiny`, `small` does both.
- Interrupting AETHER in the middle of a sentence (barge-in) and Echo Guard, which ignores its own voice from the speakers.
- Free local voice **Supertonic 3**, with Windows SAPI5 as a fallback, and optional Gemini TTS, Edge Neural, ElevenLabs, Piper and an XTTS-v2 bridge.
- Numbers, units and abbreviations read as words in English and Polish, with your own pronunciation map.
- One microphone mute for Windows and AETHER: a button on the bar and the Orb, `/mute` and `Ctrl+Shift+M`.

### Windows 11 operator and everyday tools

- 13 local Windows 11 tools: programs, windows and layouts on many monitors, volume per program, power, ports, ZIP, folder tidy-ups, cleaning of temporary files and more. The most common commands work without AI, in English and Polish.
- The formal *Protocol* personality by default, and your own instructions for the AI, which always stay below the R0–R4 rules.
- Scenes with one consent for all steps, routines, resource watchers and window layouts.
- Timers and Pomodoro (`/timer`), Note Vault with full-text search (`/note`), scratchpad (`/karteczka`), Color Picker and ruler (`/pick`), resource HUD (`/hud`) and daily report (`/briefing`).
- Conversations use Google Gemini. A local Ollama model can answer the same question for comparison.

### Extension Store (`.aext`)

- 16 ready extensions, including 4 **Ultra** ones unlocked with XP. 13 of them run in an isolated `sandbox_html` frame, and 3 are panels that load on demand.
- **3x3x3 Cube Trainer (CFOP)** (`cfop-trainer`): a pool of 100 last layer scrambles with import, full 20-move scrambles with a cube net, a keyboard timer with `+2`, `DNF` and CFOP splits, averages, CSV and JSON export, and an optional camera start that works locally after R2 consent.
- SHA-256 checksums, a permission card before every installation, and installation one by one or many at once.

### Documentation

- README, project website, technical documentation, architecture decision records and banners in English. The website can also be switched to Polish.
- MIT License.

### Known limits

- The Windows installer does not contain the Python backend. The app starts it from the project folder.
- Older `sandbox_html` extensions have an English description in the Store, but their content is still in Polish.
- The ready-made scenes have Polish names, for example `Tryb Programowania`. You can add your own scenes with English names.
