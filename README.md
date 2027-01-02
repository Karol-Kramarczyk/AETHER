<div align="center">

<a href="https://karol-kramarczyk.github.io/AETHER/"><img src="docs/assets/hero-banner.svg" alt="AETHER 1.0: a local-first operator for Windows 11 with offline voice and R0–R4 safety levels" width="100%" /></a>

<h3>An assistant for Windows 11 that handles small things right away and asks first when it matters.</h3>

<a href="https://karol-kramarczyk.github.io/AETHER/"><img src="https://img.shields.io/badge/Live_Website_%26_Docs-7B3FE4?style=for-the-badge" alt="Live Website &amp; Docs" /></a>

<img src="https://img.shields.io/badge/version-1.0.0-7B3FE4?style=flat-square&labelColor=14131B" alt="Version 1.0.0" />
<img src="https://img.shields.io/badge/Tauri_2-React_19-7B3FE4?style=flat-square&labelColor=14131B" alt="Tauri 2 and React 19" />
<img src="https://img.shields.io/badge/languages-EN_%2B_PL-7B3FE4?style=flat-square&labelColor=14131B" alt="Languages: English and Polish" />
<img src="https://img.shields.io/badge/telemetry-none-7B3FE4?style=flat-square&labelColor=14131B" alt="No telemetry" />

<br />

[Features](#what-aether-does) · [Voice and Orb](#voice-and-orb) · [Architecture](#architecture) · [Try it](#try-it) · [Safety](#safety) · [Quick start](#quick-start) · [Documentation](#documentation)

</div>

## What AETHER does

Say “Hey AETHER” and control Windows 11 without taking your hands off your code. It opens apps, arranges windows, turns Spotify down, frees a busy port and tidies up Downloads.

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>A real operator for Windows 11</h3>
      <p>13 tools that do the job instead of explaining where to click.</p>
      <ul>
        <li>Apps by name, windows and saved layouts across monitors</li>
        <li>Volume for each app and switching the audio output</li>
        <li>Folder tidy-ups, ZIP, large files and TEMP cleanup</li>
        <li>Graphics card, network, ports, services and power</li>
        <li>Scenes with one consent for all their steps, and watchers that keep an eye on resources</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Privacy you can see</h3>
      <p>The code and you decide what is allowed, not the AI model.</p>
      <ul>
        <li>History, notes and settings in a local SQLite database</li>
        <li>Keys and passwords masked before any text reaches Gemini</li>
        <li>An action log in <code>/audit</code>, with Undo for folder tidy-ups and window layouts that survives a restart</li>
        <li>Banks, password managers and Windows processes always blocked</li>
        <li><code>Ctrl+Alt+F9</code> stops tasks, voice and the camera</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a id="voice-and-orb"></a>
      <h3>A voice that stays with you</h3>
      <p>Speech recognition and the default voice run on your computer, without the internet.</p>
      <ul>
        <li>Wake it with “Hey AETHER”, a shortcut or a double clap</li>
        <li>Two-stage recognition: a tiny model for waking up and a more accurate one for commands, in English and Polish</li>
        <li>You can interrupt it mid-sentence</li>
        <li>The Supertonic 3 voice reads numbers and abbreviations as words</li>
        <li><code>Ctrl+Shift+M</code> mutes the microphone in all of Windows</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>An Orb that stays out of the way</h3>
      <p>A floating hexagon with 11 looks. One glance tells you if AETHER is listening, thinking or waiting for your consent.</p>
      <ul>
        <li>A volume, timer or music bar slides out for a moment and hides when you get back to work</li>
        <li>In full-screen games and films the Orb goes quiet</li>
        <li>Status report <code>/briefing</code>, live resources <code>/hud</code> and Pomodoro <code>/timer</code></li>
        <li>Note Vault <code>/note</code> with full-text search</li>
        <li>Two themes: Obsidian Glass and the lighter, blur-free Obsidian Matte</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Only the extensions you want</h3>
      <p>The core stays light, and you pick the rest in the <code>.aext</code> Store.</p>
      <ul>
        <li>17 packages for studying, music, coding and tidying up</li>
        <li>4 Ultra extensions that you unlock with earned XP</li>
        <li>A SHA-256 check and a permission card before every install</li>
        <li>Your own plugins with the Plugin SDK</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>It sees the screen when you ask</h3>
      <p>No recording in the background. Every image or file sent to AI needs your consent.</p>
      <ul>
        <li><code>/ocr</code> copies text from a selected area, offline</li>
        <li><code>/pick</code> reads the color of a pixel and measures distances</li>
        <li><code>/ask-docs</code> answers from your own files</li>
        <li>Hand Steering: camera gesture control analyzed locally in RAM (AetherSpace AR is coming in a future update)</li>
      </ul>
    </td>
  </tr>
</table>

> **What runs locally and what uses the cloud?** Tools, permissions, speech and history stay on your computer, and the most common Windows commands work without AI. Google Gemini handles conversations and complex commands with your own API key, after secrets are masked. If you have Ollama, you can compare an answer with a local model.

## Architecture

<p align="center">
  <img src="docs/assets/architecture-strip.svg" alt="AETHER 1.0 architecture: the light Core Basic, the .aext extension store and the R0–R4 security gate" width="100%" />
</p>

| | AETHER Basic Core | Extension Store `.aext` |
|---|---|---|
| **What it contains** | Chat, Orb, voice, Windows tools, notes, timers and audit | 17 packages, 4 of them Ultra |
| **How it runs** | Tauri 2 and React 19, local FastAPI on `127.0.0.1`, SQLite v15 | 14 packages in an isolated `sandbox_html` frame, 3 as panels loaded on demand |
| **How much it weighs** | Under 500 kB of JS in the main file | 0 kB in the core |
| **What guards it** | Tool Registry and Permission Manager (`R0–R4`) | SHA-256, a permission card and the same `R0–R4` gate |

## Try it

**Say it or type it**

| Command | What happens |
|---|---|
| *“Open Discord”* | The app from your Start menu opens right away |
| *“Move the window to the second monitor”* | The active window changes screens |
| *“Set Spotify volume to 40”* | Only Spotify changes, and a slider appears next to the Orb |
| *“Organize Downloads”* | You get a plan of the moves and approve it with one click |
| *“Free port 3000”* | AETHER shows what is blocking the port and asks for your consent |
| *“Shut down the computer in 30 minutes”* | High risk, so you confirm it separately. *“Cancel shutdown”* takes it back |

**Type `/`**

| Command | What it does |
|---|---|
| `/briefing` · `/hud` | A short report on your computer · live CPU, RAM, GPU and ports |
| `/timer 10m tea` · `/timer pomodoro` | A countdown next to the Orb · 25 minutes of work and a 5-minute break |
| `/note add <text>` · `/note search <words>` | Saves to the Note Vault · searches it |
| `/audit` | What the tools did, what was blocked and what you can undo |
| `/decide React \| Vue \| Svelte` | Pros, cons, risks and a verdict |
| `/rubberduck <problem>` | Questions that lead you to the solution |
| `/pick` · `/clip` | Color picker and ruler · clipboard history (once you turn it on) |
| `/mute` · `/clear` · `/help` | Microphone · clean chat view · cheat sheet with every command |

**Use a shortcut**

| Shortcut | What it does |
|---|---|
| Click · double-click the Orb | Command bar · full chat |
| `Ctrl+K` | Search everywhere, and count: `15% of 240`, `17 mm to in`, `#7B3FE4` |
| `Alt+P` | Command bar of the floating Orb |
| `Ctrl+Shift+Space` | Voice conversation |
| `Ctrl+Shift+M` | Microphone in Windows and listening in AETHER |
| `Ctrl+Alt+E` | Quick actions on the text in your clipboard: translate, fix, shorten, explain or save (optional, you assign the shortcut in Settings) |
| `Ctrl+Alt+F9` | Kill-Switch: stops everything at once |

## Safety

The higher the risk, the harder it is to get through. The AI model can suggest an action, but it cannot give itself consent or lower the risk level.

| Level | When | Example | What AETHER does |
|:---:|---|---|---|
| **R0** | Only reads | Computer status, list of ports | Runs right away |
| **R1** | A small change you can reverse | Volume, windows, timer | Runs right away, and you can turn this off |
| **R2** | Changes files or sends data out | Folder tidy-up, freeing a port, a screenshot for AI | Asks for consent |
| **R3** | High risk | Shutting down, cleaning TEMP | Always asks for a separate, manual confirmation |
| **R4** | Forbidden | Bank windows, password managers, Windows system processes | Blocks it. There is no approve button |

For R2 you can start a time-limited trusted session, although some actions will still ask. The session token exists only in Rust memory, `localStorage` stays empty, and the local backend listens only on `127.0.0.1`. [SECURITY.md](docs/SECURITY.md) describes the full model.

## Quick start

You need Windows 11, Python 3.13 (64-bit) and Node.js 22 or newer. Run the commands in the main folder of the project.

```cmd
:: 1. Backend
py -3.13-64 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Interface
npm.cmd --prefix apps\desktop ci

:: 3. Start
scripts\dev.cmd
```

Open `http://127.0.0.1:5173` and add your Gemini key in **Settings → AI / Gemini**. The key goes to a local secret store, never to the browser or the database. The interface follows the language of Windows, and you can switch between English and Polish in **Settings → General and Orb**.

These three steps start the core. Add voice and Windows control with the commands from the first block below.

<details>
<summary><b>Voice, Windows control and OCR</b></summary>

<br />

```cmd
:: Windows, sound, processes and screenshots
backend\.venv\Scripts\python.exe -m pip install psutil pywin32 pycaw comtypes uiautomation mss pillow

:: Microphone, speech recognition, voices, OCR and gestures
backend\.venv\Scripts\python.exe -m pip install -e "backend[media]"
backend\.venv\Scripts\python.exe scripts\media_setup.py

:: Optional: the small, fast model for “Hey AETHER”
backend\.venv\Scripts\hf.exe download Systran/faster-whisper-tiny

:: OCR engine
winget install tesseract-ocr.tesseract
```

The Supertonic 3 voice (about 400 MB) is one click away in **Settings → Voice and Audio**. Until you download it, the voice built into Windows reads the answers. Listening for “Hey AETHER” is off by default, and you turn it on in the same place. Without the `tiny` model, the main speech model also handles waking up.

None of these packages is required to start the app.

</details>

<details>
<summary><b>Native app and Windows installer</b></summary>

<br />

The floating Orb, the tray icon and the global shortcuts work in the native version. It needs `rustup` (MSVC) and Visual Studio Build Tools with *Desktop development with C++*.

```cmd
:: Development mode
npm.cmd --prefix apps\desktop exec -- tauri dev

:: Installer
npm.cmd --prefix apps\desktop exec -- tauri build
```

You will find the finished files in `apps\desktop\src-tauri\target\release\bundle`. The installer does not contain the Python backend: the app starts it from the project folder, so do not delete that folder or `backend\.venv`.

</details>

<details>
<summary><b>Extension catalog <code>.aext</code></b></summary>

<br />

The finished packages are in the `catalog` folder. After you change their sources, build the catalog again:

```cmd
backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
```

[EXTENSIONS.md](docs/EXTENSIONS.md) describes the package format, and [PLUGINS.md](docs/PLUGINS.md) shows how to write a plugin.

</details>

<details>
<summary><b>Tests</b></summary>

<br />

```cmd
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test -- --run
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

</details>

<br />

<div align="center">

<a id="documentation"></a>
<h2>Documentation</h2>

**[Live Website & Docs: karol-kramarczyk.github.io/AETHER](https://karol-kramarczyk.github.io/AETHER/)**

[Full documentation](docs/DOCUMENTATION.md) · [Extensions](docs/EXTENSIONS.md) · [Plugin SDK](docs/PLUGINS.md) · [Security](docs/SECURITY.md)

[Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Changelog](CHANGELOG.md)

AETHER is released under the [MIT License](LICENSE). Models and voices that you download separately keep their own licenses. The person detection model inside `room-sentinel` (NanoDet-Plus) is under the Apache License 2.0.

<sub>AETHER 1.0 · Windows 11 · No telemetry</sub>

</div>
