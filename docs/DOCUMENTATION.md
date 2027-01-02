# AETHER 1.0 documentation

> **A local-first assistant and computer operator for Windows 11. AETHER lives in the background as a floating hexagonal Orb, runs every tool on your own computer, talks to you through Google Gemini (0 MB of VRAM), and checks each action against the R0–R4 permission levels.**

**Platform:** Windows 11 Pro (64-bit). A native **Tauri 2** desktop app (Rust + WebView2), a local **Python 3.13 / FastAPI** backend on `127.0.0.1:8765` and a **SQLite** database (schema v15).

**See also:** [README](../README.md) · [Live website](https://karol-kramarczyk.github.io/AETHER/) · [Extensions](EXTENSIONS.md) · [Plugin SDK](PLUGINS.md) · [Security](SECURITY.md) · [Architecture](ARCHITECTURE.md) · [Development](DEVELOPMENT.md)

**On this page:**
[1. What AETHER does](#1-what-aether-does) ·
[2. System architecture](#2-system-architecture) ·
[3. Requirements and installation](#3-requirements-and-installation) ·
[4. Gemini, voice and wake-up](#4-gemini-voice-and-wake-up) ·
[5. Everyday use](#5-everyday-use) ·
[6. Extension Store and Plugin SDK](#6-extension-store-and-plugin-sdk) ·
[7. Security and privacy](#7-security-and-privacy) ·
[8. Running and testing](#8-running-and-testing) ·
[9. Troubleshooting](#9-troubleshooting)

---

## 1. What AETHER does

- **Native shell with a system tray (Tauri 2).** Closing the window minimizes AETHER to the Windows tray, which has a short menu: *Show/hide the Orb*, *Open the full panel*, *Pause listening*, *Turn standby on/off*, *Settings*, *Quit AETHER*. The Python backend starts by itself without a console window (`CREATE_NO_WINDOW`) and stops cleanly when you quit.
- **Floating Orb.** A rounded hexagon in a frameless, transparent window that stays on top and can be dragged anywhere. Its eyes blink and follow the pointer. The rim, the eyes and one small corner icon show [11 looks](#orb-looks). When a full-screen app or game is detected, AETHER switches to a quiet **auto-DND** mode: no pop-up pills and no sounds.
- **Small tools next to the Orb, loaded only when you open them:**
  - **Color Picker and ruler (`/pick`):** reads the color of a pixel (`#HEX`, `RGB`, `HSL`, click to copy) and measures the distance between two points in pixels (`d`, `ΔX`, `ΔY`). It uses a screenshot kept only in the backend's memory (`mss`, with a hard R4 block for sensitive windows) and falls back to the browser `EyeDropper`.
  - **Quick scratchpad (`/karteczka`):** a small slide-out note saved in SQLite, never in `localStorage`, with **Clear formatting** and **Send to chat**.
  - **Focus sounds:** **Rain**, **Brown noise**, **Pink noise** and **Ambient drone**, generated live with the Web Audio API, so there are no audio files and no GPU load. `Esc`, *Stop* and the Kill-Switch end them.
  - **Interface sounds:** very quiet clicks synthesized on the fly. They respect Do Not Disturb, and the switch is in *Settings → General and Orb*.
- **Orb context bars.** For volume, timers, music, computer status and longer tasks, a narrow matte bar slides out next to the floating Orb. In an ordinary conversation you only see the Orb. Details: [Orb context bars](#orb-context-bars).
- **Timers and Pomodoro, Note Vault, HUD, briefing and Audit Center.** Details: [Everyday use](#timers-notes-hud-and-audit).
- **Personality** (*Settings → AI / Gemini → Personality*). **Protocol (Formal)** is the default: short reports that start with the status (“Executed.”, “Denied. Operation violates R4 policy.”), without exclamation marks, emoji or pleasantries. The other two are **Concise** and **Natural**. The change applies at once to chat, task results and speech. In Protocol, tables, lists and code are read aloud as a short report, for example “Items: 12. Details are on the screen.”
- **Answer personas and an XP counter.** Choose **Direct**, **Teacher**, **Senior Dev** or **Minimal** in the chat header, in *Settings → AI / Gemini* or with `/persona`. A discreet counter in the header shows XP and the daily streak for finished tasks, routines, focus sessions, the daily brief and the `/` modes. Only the backend awards points: every source has a cooldown and a daily limit, and you can earn up to 200 XP a day plus a streak bonus.
- **Two languages (English and Polish).** *Settings → General and Orb → Language* offers `Automatic (system)`, `Polski` and `English`. Automatic uses the language chosen in the installer, or the language of Windows (Polish → Polish, anything else → English). The choice covers the interface, AI answers, the fallback Windows voice and the Ultra extensions. Older `sandbox_html` packages have an English description in the Store, but their content is still in Polish.
- **Extension Store.** Installable `.aext` packages add 0 kB to the core. Each one is checked with **SHA-256**, and `sandbox_html` packages run in an `<iframe sandbox="allow-scripts">`. You can select many packages at once, review one **combined permissions card** and install them one after another. An error in one package does not stop the rest.
- **Waking up with “Hey AETHER”.** Push-to-Talk (`Ctrl+Shift+Space`), a conversation mode, local standby that listens for **“Hey AETHER”**, an optional openWakeWord detector and a **double clap** (150–600 ms apart). Before AETHER wakes up, audio never leaves RAM.
- **Reading answers aloud (optional).** The default is the free, local **Supertonic 3** voice (`M1`), and **Windows SAPI5** reads until you download it. **Gemini TTS**, **Edge Neural** (Marek, Zofia), **ElevenLabs**, **Piper** (offline) and an external **XTTS-v2 voice clone** on `http://127.0.0.1:8770` are also available.
- **Computer control, screen vision, documents and routines.** Windows, media and files in a chosen folder, local OCR (`/ocr`), voice notes (`/voice-note`), questions to your own files (`/ask-docs`), comparison with a local Ollama model, Hand Steering, and a `Ctrl+K` palette that searches everything (AetherSpace AR is coming in a future update).
- **Two themes for a modest graphics card (GTX 1650 SUPER, 4 GB VRAM).** *Obsidian Glass* is the default and uses a light `blur(12px)` only on small floating layers. *Obsidian Matte* has no `backdrop-filter` at all. Interface animations use only `transform` and `opacity`, plus one SVG line for the thinking Orb. They pause in a hidden window and respect `prefers-reduced-motion`.

---

## 2. System architecture

```mermaid
flowchart TD
    User["Windows 11 user"] --> Tray["Tauri 2 shell (system tray + floating Orb)"]
    User --> Hotkey["Global Kill-Switch (Ctrl+Alt+F9)"]
    User --> Sensors["Local CPU sensors (0 MB VRAM): microphone + camera"]

    Tray -->|"Zero-secret IPC (Bearer only in Rust)"| API["Local FastAPI backend (127.0.0.1:8765)"]
    Hotkey -->|"POST /api/v1/system/kill-switch"| API
    Sensors -->|"RAM only: Hey AETHER / double clap"| Voice["VoiceEngine (CPU, two-stage STT)"]
    Sensors -->|"RAM only: MediaPipe Hands / OpenCV"| Camera["CameraPipeline: Hand Steering (CPU)"]
    Voice --> API
    Camera --> API

    API --> Retriever["Dynamic top-K filter (tool_retriever.py)"]
    Retriever --> Redact["Mandatory secret masking (redact_text)"]
    Redact -->|"HTTPS + x-goog-api-key + retry on 429/503"| Gemini["Google Gemini API (text + JSON + vision)"]

    Gemini -->|"Proposed tool / JSON plan"| Perm["PermissionManager (R0–R4, consents, R4 denylist)"]
    Perm --> Registry["ToolRegistry (Pydantic extra=forbid + verifier)"]

    Registry --> WinTools["Windows control + UI Automation + Screen Vision (mss)"]
    Registry --> Sandbox["Ephemeral Python sandbox (python -I, no network)"]
    Registry --> Browser["Playwright browser agent (isolated profile + SSRF R4)"]
    Registry --> Store["ExtensionManager (.aext SHA-256 + sandbox_html)"]
    API --> SQLite["SQLite v15 (tasks, memory, playbooks, timers, FTS5 vault, scratchpad, XP, extensions, Undo)"]
```

The flows are described in [ARCHITECTURE.md](ARCHITECTURE.md) and [EXTENSIONS.md](EXTENSIONS.md).

---

## 3. Requirements and installation

### 3.1. Requirements

- **Operating system:** Windows 11 Pro (64-bit) with the WebView2 Runtime (built into Windows 11)
- **Python:** **Python 3.13 (64-bit)** in a dedicated `backend\.venv` environment
- **Node.js:** 22 or newer (in PowerShell with `ExecutionPolicy: Restricted`, use `npm.cmd`)
- **Rust and Tauri 2, for the native app:** `rustup` (`rustc` + `cargo`, MSVC) and Visual Studio Build Tools with *Desktop development with C++*
- **Google Gemini API key** from Google AI Studio (the language model uses 0 MB of your VRAM)

### 3.2. Installing the core

```cmd
:: 1. Create a dedicated Python 3.13 environment for the backend
py -3.13-64 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Windows control, screen vision and browser packages
backend\.venv\Scripts\python.exe -m pip install psutil pywin32 pycaw comtypes uiautomation mss pillow playwright
backend\.venv\Scripts\python.exe -m playwright install chromium

:: 3. Frontend dependencies (React + TypeScript + Vite)
npm.cmd --prefix apps\desktop ci
```

### 3.3. Optional local sensors (CPU, 0 MB VRAM)

AETHER starts without any of these packages:

```cmd
:: AetherSpace and Hand Steering (camera + hand gestures on the CPU)
backend\.venv\Scripts\python.exe -m pip install opencv-python mediapipe

:: Voice activation on the CPU (wake word + microphone + local faster-whisper STT)
backend\.venv\Scripts\python.exe -m pip install sounddevice openwakeword faster-whisper "av<17"

:: Optional small model for the fast wake stage (see 4.2)
backend\.venv\Scripts\hf.exe download Systran/faster-whisper-tiny

:: Default local voice Supertonic 3 (you download the ~400 MB model with a button in Settings → Voice and Audio)
backend\.venv\Scripts\python.exe -m pip install "supertonic>=1.3.1,<2" sounddevice

:: Natural Neural voices (Edge TTS) and offline Piper
backend\.venv\Scripts\python.exe -m pip install edge-tts sounddevice "av<17"
backend\.venv\Scripts\python.exe -m pip install "piper-tts>=1.9,<2"
```

> **The Windows installer does not contain the Python backend.** The app starts it from the project folder (`backend\.venv\Scripts\python.exe`), so keep that folder after you install AETHER.

---

## 4. Gemini, voice and wake-up

### 4.1. Google Gemini API and comparing with Ollama

1. Start AETHER (`scripts\dev.cmd` or the native app) and open **Settings → AI / Gemini**.
2. Paste your Google AI Studio key and click **Test connection**. The key is stored only in the local `SecretStore`, never in SQLite or the browser.
3. Choose the model (`gemini-3.5-flash-lite` by default), the reply length (*Short*, *Normal*, *Detailed*) and the persona (*Direct*, *Teacher*, *Senior Dev*, *Minimal*).
4. If **Ollama** runs on your computer, each answer also offers **Compare with local**. Conversations themselves always use Gemini; Ollama only gives you a local answer to compare with, and that text is not sent anywhere.

### 4.2. Waking up with “Hey AETHER”

Both ways of waking up run entirely on your computer (CPU, RAM only) and are off by default.

1. **Standby with two-stage speech recognition (recommended).**
   - AETHER recognizes **“Hey AETHER”** and common ways of pronouncing it, plus the short alias **“AETHER”** at the start of a command, for example *“AETHER, set a timer for 5 minutes”*. The *Short alias “AETHER”* switch is in **Settings → Voice and Audio**.
   - **Stage 1, waking up:** the small `faster-whisper tiny` model (`beam 1`) checks only the first 2.5 seconds of a sentence. It is optional. AETHER looks for it in `%LOCALAPPDATA%\AETHER\models\whisper\tiny` and in the local Hugging Face cache, where the command from [3.3](#33-optional-local-sensors-cpu-0-mb-vram) puts it. Without it, the `small` model also handles waking up.
   - **Stage 2, commands:** the multilingual `faster-whisper small` model (`beam 5`) transcribes what you say next.
   - The *Fast wake (two-stage STT)* switch turns the first stage off.
2. **The `openWakeWord` detector (ONNX on the CPU).**
   - openWakeWord does not ship a model trained for “Hey AETHER”. Without your own model, the adapter (`backend/aether/voice/wake_word.py`) loads a ready one trained on a different English phrase. **That model does not react to “Hey AETHER”**, and Settings say so too. Use standby instead, or your own model.
   - **To use your own `.onnx` model:**
     1. Save it as `%LOCALAPPDATA%\AETHER\data\models\hej_aether.onnx` (or `aether.onnx`), **or**
     2. point the `AETHER_WAKE_MODEL_PATH` environment variable at the full path of the file.
     3. The adapter finds the file at startup and reports a *custom .onnx model* in *Settings → Voice and Audio*.

### 4.3. Microphone, sensitivity and the wake-up test

- **Command model:** multilingual `faster-whisper small` (int8, CPU, `beam_size=5`, silence filter). If a copy is already in your Hugging Face cache, AETHER uses it. Otherwise *Settings → Voice and Audio → Speech recognition* shows a download button with progress (~486 MB, checked with SHA-256), and the files go to `%LOCALAPPDATA%\AETHER\models\whisper`. AETHER starts without the model.
- **Recognition language:** *Same as the application language* (default), *Polish*, *English* or *Auto-detection (PL/EN)*. When the app only guesses English but Windows has a Polish keyboard or regional format, AETHER detects the language of each sentence, which takes a little longer.
- **Sound:** recording starts 400 ms before speech is detected and ends after about 0.8 s of silence. Resampling from 44.1/48 kHz to 16 kHz uses an anti-aliasing filter. Sentences that Whisper invents in silence are rejected.
- **Interrupting (barge-in) and Echo Guard:** while AETHER speaks, a voice louder than the speakers interrupts it and becomes a new command. AETHER ignores its own voice from the speakers.
- *Settings → Voice and Audio → Microphone* lets you choose a device (the Windows default or a specific one) and **Show level**, a live meter. The microphone is open only while the meter is on.
- The standby card has a **Wake-up sensitivity** slider, the “AETHER” alias and **Test wake-up (3 s)**, which shows what the local model heard and whether it would wake AETHER.
- Recognized forms: in English “hey aether” and “hi aether”, plus “aether”, “ether” and “either” with the alias on; in Polish “hej aether”, “ej aether”, “hej eter” and “hej aeter”, plus “aether”, “eter” and “ether” with the alias on.
- If another program has taken the global shortcut `Ctrl+Shift+Space`, the same settings page tells you.

### 4.4. Starting with Windows

- *Settings → General and Orb → Autostart with Windows 11* shows the real registry entry, not just a saved preference. Only a built (`release`) version can create the entry. In `tauri dev` the switch is locked and explains why.
- After Windows starts, the window waits until `GET /api/health` answers (checked every 500 ms, for up to 30 s).
- **Repair / clean up old autostart** (R2 consent) removes broken AETHER entries that point to a `debug` folder and leftovers named `JARVIS_AI` and `JARVIS_ClapListener`. It does not touch other programs.

### 4.5. Voices and the external XTTS-v2 bridge

- **Default: Supertonic 3** (offline, on the CPU, no limits). Voices: `M1` (default), `M2`–`M5` and `F1`–`F5`, in Polish and English.
- **Download:** AETHER uses a model that is already in `%USERPROFILE%\.cache\supertonic3`. If there is none, *Settings → Voice and Audio* shows a button that downloads the voice (~400 MB). The files go to the app's data folder and are checked with SHA-256. Until then Windows SAPI5 reads, and your choice of `M1` stays saved.
- **Voice character:** *AETHER AI (slightly synthetic)* is the default local audio filter, and *Natural* turns it off. It also works with the other voices on this computer.
- **Test the voice** shows which engine really read the sample, including when a fallback voice stepped in.
- **Optional voices:** Gemini TTS, Edge Neural (Marek, Zofia), ElevenLabs and Piper (offline). When the Gemini limit runs out (HTTP 429), a local voice reads instead and your choice stays saved.
- **Local XTTS-v2 voice clone:** your own external server at `http://127.0.0.1:8770`. AETHER only checks its status and sends text over the `127.0.0.1` loopback. It never changes or starts that server.
- **Numbers and abbreviations as words:** right before synthesis, `37.8 GB` becomes “thirty-seven point eight gigabytes” and `R2` becomes “R two”. Chat, tables and logs keep the digits. The switch and the pronunciation map are in *Settings → Voice and Audio → Pronunciation*.

### 4.6. Your own prompt

- *Settings → AI / Gemini → Additional system instructions*: up to 1,500 characters, stored in SQLite, used from the next message on.
- An optional `%LOCALAPPDATA%\AETHER\custom_prompt.txt` file (UTF-8, up to 4 KB). A file that is too large is skipped as a whole, with a warning.
- Both stand below the R0–R4 rules and cannot override them. A preview shows the complete prompt with secrets masked.

---

## 5. Everyday use

### Orb looks

The Orb shows one look at a time. When several apply, the one higher in this table wins.

| Look | When | What you see |
|---|---|---|
| `muted` | The microphone is muted in Windows | Muted colors and a crossed-out microphone |
| `blocked` | An R4 block or an error, for 1.6 s | Soft red rim, `× ×` eyes and one short shake |
| `consent` | An R2 or R3 action waits for your decision | Violet-to-amber rim that pulses slowly, and a small shield |
| `listening` | AETHER hears you | Brighter rim and wide, attentive eyes |
| `thinking` | AETHER works on an answer or a task | One lavender light runs around the edge, and the eyes glance up |
| `speaking` | AETHER reads aloud | The rim follows the voice |
| `success` | A task is done, for 1.2 s | Mint rim, smiling `^ ^` eyes and a slight lift |
| `music` | Another program plays, and the status widget is on. Also in Do Not Disturb and focus time | A calm head-bob, `^ ^` eyes and a small note |
| `focus` | Pomodoro work time, Do Not Disturb or auto-DND | Dimmed indigo rim, dimmed eyes, a small crescent and no motion |
| `sleep` | 10 minutes without any user or voice activity | Tilted, eyes closed, and a slow glow |
| `idle` | Nothing is happening | Calm eyes that blink and follow the pointer |

With `prefers-reduced-motion` the looks stay the same, but nothing moves.

### Shortcuts and gestures

| Shortcut or gesture | What it does |
|---|---|
| `Ctrl+K` | Command palette, global search and instant answers (math, units, colors) |
| `Ctrl+Shift+Space` | Push-to-Talk (voice session) |
| `Ctrl+Shift+M` | Mutes or unmutes the microphone in Windows and listening in AETHER (can be changed) |
| Not assigned | Runs a chosen scene, for example `Ctrl+Alt+N` or `F8` |
| Not assigned | Quick clipboard actions by the Orb, for example `Ctrl+Alt+E`. The clipboard button by the floating Orb opens the same menu |
| `Alt+P` | Command bar of the floating Orb (also `Ctrl+Alt+P`, `Ctrl+Alt+A`, `Ctrl+Alt+Space` or off) |
| `↑` / `↓` | Earlier commands |
| `Esc` | Stops speech or focus sounds, then closes the panel |
| `Ctrl+Alt+F9` | **Global Kill-Switch:** stops tasks, the sandbox, the browser, voice, the camera and focus sounds at once |
| Click / double-click / `Shift`+click the Orb | Command bar / full chat / a friendly poke (`boop`) |

You can change the shortcuts in *Settings → Automations → Global shortcuts*. The list is closed, and one shortcut cannot run two actions. On a Polish keyboard `Ctrl+Alt` equals the right Alt key, so `Ctrl+Alt+N` also takes “ń” and `Ctrl+Alt+E` takes “ę”.

### Slash commands

The commands have the same names in both languages, so a few of them are Polish words.

| Command | What it does |
|---|---|
| `/mute [on\|off]` (`/wycisz`) | Mutes or unmutes the microphone in Windows and AETHER, without AI and without a chat entry |
| `/pick` | Color Picker (`#HEX`, `RGB`, `HSL`) and a ruler in pixels (`d`, `ΔX`, `ΔY`) |
| `/note` · `/note add <text>` · `/note search <words>` | Opens the Note Vault · saves a note without a trace in the chat · searches it |
| `/karteczka [text]` | Opens the quick scratchpad and can add text to it |
| `/hud` | Live resources, 5 top processes, ports, the microphone and timers |
| `/briefing` | A report on the computer, timers, microphone, ports and git (R0) |
| `/audit` | Audit Center: tool history, R4 blocks, hidden secrets and **Undo** |
| `/rubberduck <problem>` | 2–3 guiding questions instead of a ready answer |
| `/roast-code <code>` | A factual, slightly sarcastic code review with priorities (P1–P3) |
| `/decide <A \| B [\| C \| D]>` | Pros and cons, hidden risks, a verdict and a coin flip by the Orb |
| `/persona <mode>` | Changes the persona: `konkret` (Direct), `nauczyciel` (Teacher), `senior`, `minimal` |
| `/timer <time> [label]` | A timer, for example `/timer 25m study` |
| `/timer pomodoro [50/10] [dnd]` | Rounds of work and breaks, 25/5 and 4 rounds by default; `dnd` turns on Do Not Disturb while you work |
| `/timer list` · `pause` · `resume` · `cancel [name]` | Time left · pause · resume · cancel |
| `/clip` · `/brief` | Clipboard history (RAM only) · the daily brief |
| `/ask-docs <question>` | A question to your own indexed files and notes (R2) |
| `/ocr` · `/voice-note` | Local OCR of a screen clip to the clipboard · a voice note of up to 60 s |
| `/clear` (`/wyczysc`) | Clears the chat view. The conversation stays in History and in the AI context; `/new` starts a new one |
| `/new` · `/export` | New conversation · export the conversation to `.md` |
| `/voice <mode>` · `/style <style>` | Voice effect (`aether`, `natural`, `assistant`, `robot`, `radio`) · reply length (`short`, `normal`, `detailed`) |
| `/run <scene>` · `/routine [name]` | Runs a scene or a window layout · lists the routines or runs one |
| `/plugin <id> [action]` | Opens a plugin that is turned on |
| `/mood <face>` · `/help` | Face of the Orb (for example `/mood boop`) · cheat sheet with shortcuts and commands |

### Orb context bars

| Bar | When it slides out | What you can do |
|---|---|---|
| Telemetry | *System report*, `/briefing`, a warning from the resource watcher | Read CPU, RAM and GPU temperature |
| Audio | *Set Spotify volume to 40* | Slider, mute, microphone |
| Timer | `/timer`, Pomodoro | Pause, cancel |
| Media | *What's playing*, media commands | Previous, pause, next |
| Progress | A scene, a search or tests in progress | See the current step |

- The bars work only with the floating Orb. The backend adds a typed `orbital_widget` field to the result of a task; an ordinary answer does not have it.
- A bar hides 5 s after the work ends. It also hides when you move the mouse more than 130 px away, click outside it, switch windows or start typing in another program. It stays while the pointer is over the Orb or the bar. Afterwards the window shrinks back to the Orb.
- The shell reads only the pointer position, changes of the active window and the time of the last input, and only while a bar is visible. It never knows which key was pressed. Scrolling in another program counts as typing.
- To turn the bars off, use *Settings → General and Orb → Orb context bars*.

### Timers, notes, HUD and audit

- **Timers** are stored in SQLite, so they survive a restart. When the time is up you hear a short sound and a message with the name of the timer. A deadline that passed while AETHER was off is reported after the next start. In Do Not Disturb only an entry in Notifications remains. The nearest timer counts down in the top bar.
- **Note Vault** keeps notes, lists and code snippets in SQLite with FTS5 full-text search. Before saving, AETHER replaces keys and tokens with a marker and tells you how many places it hid. The AI can search the vault by itself (R0), but deleting a note needs R2 consent. Export creates a new `.md` file in Documents, on the Desktop or in Downloads.
- **HUD** asks `GET /api/v1/system/hud` every 2 s, only while it is open, and draws the last 60 s.
- **Audit Center** (`/audit` or *Settings → Permissions*) reads the local log (`GET /api/v1/system/audit`).
- **Undo is persistent.** The Audit Center can undo the last folder tidy-up (R2) and the last window layout change made with `windows.workspaces` or `windows.window_manager` (R1). The entries are in the `undo_entries` table of the SQLite v15 database, so Undo also works **after you restart AETHER**. AETHER keeps the newest 20 entries. After you undo one, the previous one becomes available. A layout undo moves only the windows that are still open.

### Example commands

You can type or say all of these. The most common ones work without AI. For the rest, Gemini chooses the tool, and the Permission Manager still decides whether it may run.

| Command | Tool | Risk | Without AI | Result |
|---|---|---|:---:|---|
| *“Backend health”* | `system.health_check` | **R0** | ✓ | Status of the backend on `127.0.0.1:8765` and of SQLite |
| *“System info”* | `windows.system_info` | **R0** | ✓ | CPU, RAM, disk and the version of Windows |
| *“Top processes”* | `windows.hardware_net` | **R0** | ✓ | The programs that use the most CPU and memory |
| *“Kill the process explorer.exe”* | `windows.processes` | **R4** | | **Hard block:** a protected Windows process |
| *“Open Discord”* | `windows.launch_app` | **R1** | ✓ | Starts an installed program |
| *“Show open windows”* | `windows.window_manager` | **R0** | ✓ | A list of windows |
| *“Set the volume to 40 percent”* | `windows.audio` | **R1** | ✓ | Changes the main volume of Windows |
| *“Set Spotify volume to 40”* | `windows.audio_mixer` | **R1** | ✓ | Changes the volume of one program |
| *“Open Notepad, type ‘hello’ and put the window on the right”* | `windows.launch_app`, `computer.type_text`, `windows.windows` | **R1/R2** | | A plan on the task tile; typing starts after R2 consent |
| *“Open github.com”* | `computer.open_url` | **R1** | ✓ | Opens your default browser |
| *“Set a timer for 10 minutes”* | `reminders.manage` | **R1** | ✓ | A countdown next to the Orb and a spoken message |
| *“Correct the text in my clipboard”* | `clipboard.ai_action` | **R2** | | The masked text goes to Gemini after your consent |
| *“Save a file test_aether.txt with the text: works”* | `files.write` | **R2** | | Writes a file in the allowed workspace |
| *“Check the git status of the repository”* | `terminal.run_allowed` | **R2** | | A safe `git status --short --branch`, without a free shell |
| *“Read the text from the open Notepad window”* | `windows.ui_automation` | **R2** | | Matches `Notatnik` and `Notepad` and reads the text |
| *“What is on my screen?”* · *“Explain this error”* | `vision.analyze_screen` | **R2** | | One screenshot goes to Gemini Vision (R4 block for private and bank windows) |
| *“Go to https://docs.python.org/3/library/pathlib.html and summarize it”* | `browser.agent` | **R2** | | Reads the page in an isolated Playwright profile (SSRF to `127.0.0.1` is R4) |
| *“Sum the amount column in data.csv”* | `sandbox.run_ephemeral_script` | **R2/R3** | | A code preview, then an isolated `python -I` without network |
| *“Remember the procedure for running the tests”* | `memory.save_playbook` | **R1** | | Saves the procedure in SQLite, with secrets blocked |
| *“Plan a pomodoro session with 4 cycles”* | `plugin.pomodoro-timer.plan_session` | **R0** | | Focus blocks from the `pomodoro-timer` plugin |
| *“Create a new plugin for converting units”* | `plugins.create_skill` | **R2** | | Generated code, an AST check and `python -I` tests; the plugin starts turned off |

### Windows 11 tools

The level depends on the action. The examples work without AI, in English and in Polish, except the one marked with an asterisk, which Gemini routes.

| Tool | Actions and levels | Example |
|---|---|---|
| `windows.app_discovery` | List and refresh programs, including Microsoft Store apps **R0** | *“List installed apps”* |
| `windows.launch_app` | Start a program by name from the Start menu or App Paths **R1**; shells and admin tools are blocked | *“Open Discord”* |
| `windows.window_manager` | `list` **R0**; `focus`, `minimize`, `maximize`, `restore`, `snap` **R1** | *“Move the window to the second monitor”* |
| `windows.workspaces` | `list_layouts` **R0**; `save_layout`, `restore_layout`, `undo_layout`, `virtual_desktop` **R1**; replacing a layout **R2** | *“Save layout coding”* |
| `windows.audio_mixer` | `list_sessions` **R0**; `set_app_volume`, `mute_app`, `unmute_app`, `mute_background`, `unmute_background` **R1** | *“Set Discord volume to 40”* |
| `windows.audio_routing` | `list_devices`, `mic_status` **R0**; `set_default_output`, `mic_mute`, `mic_unmute` **R1** | *“Switch audio to headphones”* |
| `windows.media_capture` | `media_now_playing` **R0**; `media_control`, `capture_window_text` (local OCR) **R1** | *“What's playing”* |
| `windows.system_controls` | Reading `power_plan` **R0**; `display_off`, `cancel_shutdown` **R1**; `lock_workstation`, `set_windows_theme`, changing the plan **R2**; `power_action` **R3** | *“Shut down the computer in 10 minutes”* |
| `windows.clipboard` | `clipboard_history_session` **R0** (without the text); `read`, `write` **R1** | *“Clipboard history”* |
| `files.locate` | `search_fast` **R0**; `reveal_in_explorer` **R1** | *“Find PDF files from the last 7 days in Downloads”* * |
| `files.batch_ops` | `organize_preview` **R0**; `organize_execute`, `organize_undo`, `zip_create`, `zip_extract` **R2** | *“Organize Downloads”* |
| `windows.storage_audit` | `storage_overview`, `largest_items`, `clean_temp_preview` **R0**; `clean_temp_execute` **R3** | *“Clean temporary files”* |
| `windows.hardware_net` | `top_processes`, `gpu_status`, `network_status` **R0** | *“System report”* |
| `windows.dev_ops` | `inspect_port`, `service_status` **R0**; `free_port` **R2**, for system processes **R4** | *“Free port 3000”* |
| `windows.peripherals` | `list_peripherals` **R0**; `open_windows_settings` **R1** (8 pages from a closed list) | *“Open Bluetooth settings”* |

More tools that work the same way:

| Tool | Actions and levels | Example |
|---|---|---|
| `reminders.manage` | List **R0**; timer, reminder, Pomodoro, pause, cancel **R1** | *“How much time is left”* |
| `vault.search`, `vault.list` | Search and list notes **R0** | `/note search docker` |
| `vault.save`, `vault.export_markdown` | Save with secrets masked, export **R1** | `/note add <text>` |
| `vault.delete` | Delete a note **R2** | In the Note Vault |
| `system.briefing` | A spoken report **R0** | *“Daily briefing”* |
| `system.watch_process` | Watch a process and report when it ends **R0** | *“Watch the process blender and report when it ends”* |
| `aether.environment` | Do Not Disturb in AETHER and focus sounds **R1** | *“Turn on focus sounds”* |
| `dev.git_ops` | `git_summary` of an allowed repository **R0** | *“Git summary for AETHER”* |
| `dev.run_checks` | The result **R0**; stopping and the AETHER typecheck **R1**; `pytest`, `vitest`, `cargo check` **R2** | *“Run the tests”* |

- Microsoft Store apps without a `.lnk` shortcut appear only on the list. AETHER does not start them.
- Shutdown and restart wait 30 s by default and never force programs to close. *“Cancel shutdown”* works until the countdown ends.
- The copied texts themselves are only in the `/clip` panel. The tool returns the time, the program and the number of characters.

### Instant answers

Type a calculation in `Ctrl+K` or in the command bar of the Orb. The result is the first row, and `Enter` or a click copies it. Everything is counted on your computer, offline and without AI.

| Kind | Examples |
|---|---|
| Math: `+ - * / ^ %` and parentheses | `220 * 190`, `(1080 / 9) * 16`, `15% of 240` |
| Length, mass, data, temperature, time | `17 mm to in`, `4096 mb to gb` (1 GB = 1024 MB), `75 c to f` |
| Colors | `#7B3FE4`, `rgb(146, 117, 232)`: a swatch and the other notations (HEX, RGB, HSL) |

Dates and phone numbers are not treated as calculations. To send a calculation to AETHER anyway, choose *Send to AETHER* in `Ctrl+K`.

### Scenes, watchers and quick clipboard actions

A scene is a list of steps that you start with a click, `/run <name>` or a shortcut. The ready-made scenes were created with Polish names. The English interface translates what you see, but you start them by typing or saying the Polish name.

| Ready-made scene | Name to type or say | Steps |
|---|---|---|
| **Programming Mode** | `Tryb Programowania` | The “Programowanie” window layout, VS Code, the browser at 20%, focus sounds |
| **Game Mode** | `Tryb Gry` | High-performance plan (R2), Do Not Disturb, browsers and players muted, sound to headphones |
| **Night Mode** | `Tryb Nocny` | Media stopped, microphone and sound muted, screen off without sleep |
| **Back to Normal** | `Powrót do normy` | Balanced plan (R2), end of Do Not Disturb, sound and microphone back on |

- You can add your own scenes, with English names, in *Settings → Automations → Scenes*.
- When a scene has an R2 or R3 step, one card with all the steps appears before it starts. If you refuse, no step runs. A step that is not possible, for example when there are no headphones, is skipped and listed in the result.
- Do Not Disturb applies to AETHER, not to the notifications of other programs in Windows.
- **Local watchers** (*Settings → Automations*) are off by default. The resource watcher reports CPU above 90% for 60 s, RAM above 90%, GPU above 82 °C or less than 15 GB free on C:, at most once every 10 minutes. In Do Not Disturb only a quiet entry in Notifications remains.
- **Quick clipboard actions** open a small menu by the Orb, without the main window: *Translate (PL ↔ EN)*, *Fix style and grammar*, *Shorten (TL;DR)*, *Explain simply* and *Save to /note*. The type of the text (an error, code, a foreign language) is recognized on your computer. The four AI actions need R2 consent, and secrets are masked first. *Save to /note* works locally and masks secrets too. The answer has the *Copy* and *Open* buttons.

### Camera: Hand Steering (AetherSpace AR coming in a future update)

The camera module analyzes the picture entirely on your computer (MediaPipe Hands + OpenCV, CPU, 0 MB VRAM). Frames stay in RAM and never reach the network or the disk. **The camera always starts turned off**, and only you can turn it on.

One shared module (`backend/aether/camera/`) owns the camera. `Esc` and the Kill-Switch (`Ctrl+Alt+F9`) also stop the camera.

#### AetherSpace AR *(Coming in a future update)*

AetherSpace AR is temporarily disabled in 1.0 behind the central `ENABLE_AETHER_SPACE = false` feature flag while the AR scene is being refined for a future update.

| Planned gesture | What it does in the scene |
|---|---|
| **Pointing with a finger** | Moves the scene cursor and highlights an element |
| **Pinch (thumb + index finger)** | Clicks a button, drags a window by its bar, resizes it by its corner, draws on the Board, rotates a 3D model |
| **Pinch held for about 0.55 s on an empty background** | Radial menu: windows, layouts, dock, skeleton, Wrist HUD, stop the camera (mouse: right-click or hold) |
| **Quick release of a dragged window** | The window glides on and bounces off the edges |
| **Pinch with both hands on one window** | Resizes the window, or zooms a 3D model |
| **Pinch with both hands on an empty background, then apart or together** | Scatters the windows to the sides or brings them back (mouse: *Scatter windows*) |
| **Open palm toward the camera near a side edge** | Wrist HUD: time, status, microphone mute, stop camera (can be turned off) |
| **Open palm anywhere else** | Nothing |

The window layout, drawings, tasks and the 3D model stay only in memory until you close the app. `.stl` and `.obj` files (up to 25 MB and 250,000 triangles) are read locally.

Sending a document to Gemini needs R2 consent, so its *Summarize* button works only with a mouse click.

#### Hand Steering: gestures outside AR

Turn it on in *Settings → Vision and AR*. After a restart of AETHER it is off again. You can change the sensitivity, smoothing, dead zone and the action of each gesture.

| Gesture | Gesture code | Default action |
|---|---|---|
| **Open palm** | `open_palm` | Pauses or resumes a task |
| **Pinch** | `pinch` | Scrolls (hold and move) |
| **Swipe left** | `swipe_left` | Pauses listening |
| **Swipe right** | `swipe_right` | Shows the Orb |
| **Thumbs up** | `thumbs_up` | Nothing |
| **Thumbs down** | `thumbs_down` | Rejects a waiting consent |

As an option, your index finger can move the Windows pointer, but it never clicks. You approve R2 and R3 only by hand. Scrolling and moving the pointer are blocked over sensitive windows (R4).

---

## 6. Extension Store and Plugin SDK

The local catalog (`catalog/catalog.json`) has 17 ready packages with a **SHA-256** checksum. 14 of them are `sandbox_html` pages in an isolated frame. The other 3 are `builtin_lazy` panels that load on demand.

| `.aext` package | UI mode | Risk | What it does |
|---|---|---|---|
| `dev-monitor` | `sandbox_html` | **R3** | Listening ports, top RAM/CPU/GPU VRAM users, ending a process after R3 consent, with an R4 block for Windows processes |
| `offline-inspector` | `sandbox_html` | **R0** | JSON formatter and validator, line-by-line diff, Base64/JWT/Unix, SHA-256/SHA-1/MD5, all offline |
| `regex-cron-lab` | `sandbox_html` | **R0** | RegEx tester (Web Worker with a 250 ms limit) and a cron builder that shows the next 5 runs |
| `cfop-trainer` | `sandbox_html` | **R2** (install: R3) | 3x3x3 cube trainer: last layer and full solves, keyboard timer, `+2`/`DNF`, CFOP splits, `ao5`/`ao12`/`ao50`, a chart of the last 50 solves, a 2-Look OLL and PLL cheat sheet, scramble import, CSV and JSON export, and an optional local camera start after R2 consent |
| `room-sentinel` | `sandbox_html` | **R2** (install: R3) | A phone in the home network as a camera: finds people on your CPU, says it aloud and shows a picture by the Orb |
| `arcade-timer` | `sandbox_html` | **R0** | Stopwatch (`Space`, `ao5`/`ao12`, SVG chart) and the `orb-arcade` game |
| `ear-circle` | `sandbox_html` | **R0** | SVG circle of fifths with chord progressions and an interval quiz in Web Audio |
| `maker-calc` | `sandbox_html` | **R0** | Scale and dimensions (`mm/cm/in/px DPI`), material and electricity cost, offline SVG QR codes |
| `blitz-notes` | `sandbox_html` | **R0** | A 60-second review sprint, repeats of missed cards, export to Markdown and printable HTML |
| `reflex-pulse` | `sandbox_html` | **R0** | Reaction time test in ms |
| `ultra-orb-forge` | `sandbox_html` | **R0** · 200 XP | Skins and eye styles for the Orb, with a preview of all 11 states |
| `ultra-command-center` | `sandbox_html` | **R3** · 300 XP | Live CPU, RAM, GPU and disk charts, and Focus, Game and Work modes after consent |
| `ultra-second-brain` | `sandbox_html` | **R2** · 400 XP | A local map of links between notes, the scratchpad and conversations |
| `ultra-macro-studio` | `sandbox_html` | **R3** · 500 XP | Macros built from AETHER steps, with a preview and consent before they run |
| `duplicate-finder` | `builtin_lazy` | **R2** | Finds duplicate files and moves extra copies to a quarantine |
| `git-scribe` | `builtin_lazy` | **R0** | Summaries of Git changes and commit message drafts |
| `study-pdf` | `builtin_lazy` | **R1** (install: R3) | Printable PDF study cards with an isolated `fpdf2` dependency |

You unlock the 4 **Ultra** extensions with XP in the Store. The backend checks the price, your balance and the unlock, also during installs and updates. After that the installation is the same as for any package: a permission card and SHA-256. Uninstalling does not take the unlock away.

### Room Sentinel

1. Install a camera app on the spare phone, for example *IP Webcam*, and start its server. The phone must be in the same Wi-Fi network.
2. Install *Room Sentinel* in the Store and open it from `Ctrl+K` or the Orb menu.
3. Enter the address the app shows, with `/video` at the end: `http://192.168.1.50:8080/video`. `rtsp://` works too, and so does a login: `http://login:password@address:port/video`.
4. Press **Start** and agree to the connection (R2). AETHER asks at every start, and never starts the watch by itself.

An alert needs a person in 2 checked frames in a row. While somebody stays in view, it comes back after the set number of seconds. If the camera is lost, AETHER tries again after 1, 2, 4 and up to 30 seconds and shows the reason in the panel. The watch also works with the panel closed, but the card by the Orb is not visible when AETHER is hidden in the tray. You still hear the voice.

The optional webhook sends one line of text without the picture, for example to your own [ntfy](https://ntfy.sh) server in the home network: `http://192.168.1.2:8090/topic`.

It needs `onnxruntime` and OpenCV, which are in the `media` group of the backend. This is a small helper, not an alarm system: a dark, blurred or very distant person can be missed.

To build the catalog again, with the same result every time:

```cmd
backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
```

More: [EXTENSIONS.md](EXTENSIONS.md) and [PLUGINS.md](PLUGINS.md).

---

## 7. Security and privacy

| Level | Scope | Rule |
|---|---|---|
| **R0** | Diagnostics, reading files in the workspace, offline tools | Runs automatically |
| **R1** | Installed programs (without shells and admin tools), volume, windows, timers, playbooks | Runs automatically (you can turn this off in Settings) |
| **R2** | Writing files, ZIP, folder tidy-ups, freeing a port, locking the computer, terminal commands from an allowlist, Screen Vision, browser (reading), installing simple packages | Needs your consent or a trusted session |
| **R3** | Sandbox (writing), clicking in other programs, ending processes (`dev-monitor`), shutting down, cleaning TEMP and the Recycle Bin, installing packages that write files, control the system or have Python dependencies | **Always** a manual confirmation (no trusted session, no approval by gesture) |
| **R4** | Critical Windows processes (`explorer.exe`, `csrss.exe`, `lsass.exe`…), SSRF (`127.0.0.1`), sensitive windows (private browsing, banks, password managers, UAC), R4 extensions | **Unconditional hard block** |

- The `session_token` exists only in Rust memory (`BackendState`) or in the Vite proxy. The frontend has **no secrets, and `localStorage` stays empty**.
- Every text sent to the Google Gemini API goes through mandatory masking (`redact_text`).
- **Nothing is sent silently.** Standby, the wake word and the double clap are off by default and process audio only in RAM. The camera starts turned off, and its picture is processed only on your CPU. Quick clipboard actions never send text without R2 consent.
- **Updates are checked only when you click** *Check for updates* in *Settings → General and Orb → About*. AETHER asks GitHub for the newest release, compares the numbers on your computer and downloads nothing by itself.
- **Neural voices are an online service.** When Marek or Zofia is selected, the text to be read (after `redact_text`) goes to Microsoft (Edge TTS). With Gemini TTS it goes to Google, and with ElevenLabs to ElevenLabs. Reading aloud is off by default. Supertonic 3, Windows SAPI5 and Piper send nothing, and the local XTTS-v2 clone gets text only over `127.0.0.1`.

Details: [SECURITY.md](SECURITY.md).

---

## 8. Running and testing

```cmd
:: Development mode (FastAPI on 127.0.0.1:8765 + Vite on 127.0.0.1:5173)
scripts\dev.cmd

:: Native Tauri 2 app (it also starts Vite, so close scripts\dev.cmd first)
npm.cmd --prefix apps\desktop exec -- tauri dev

:: Windows installer
npm.cmd --prefix apps\desktop exec -- tauri build

:: Full set of checks
backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test -- --run
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

Last full run (Windows 11, December 2026): 1,466 backend tests passed and 4 were skipped, all 611 interface tests passed, the type check and `cargo check` ended without errors or warnings, and the main JavaScript file has 425 kB.

---

## 9. Troubleshooting

| Problem | Cause | Solution |
|---|---|---|
| `npm.ps1 cannot be loaded` in PowerShell | `ExecutionPolicy: Restricted` | Use `npm.cmd` and `scripts\dev.cmd` instead of `.ps1` scripts. |
| `cargo is not recognized` | `%USERPROFILE%\.cargo\bin` is not in PATH | Restart the terminal after installing `rustup`, or add the folder to `PATH`. |
| `HTTP 429` or `HTTP 503` from the Gemini API | Free Tier limit or a Google overload | AETHER retries by itself (`1s → 2s → 4s`). If that is not enough, change the model in *Settings → AI / Gemini*. |
| `R4 block` in Screen Vision or `/pick` | A private window, a bank, a password manager or UAC is in the area | Minimize or close the sensitive window and try again. |
| A Polish command is written down in English | The recognition language is set to English | *Settings → Voice and Audio → Speech recognition* → *Polish* or *Auto-detection (PL/EN)*. |
| “Hey AETHER” does not wake it up | Wrong or muted microphone, or low sensitivity | In *Settings → Voice and Audio* choose the microphone and turn on **Show level**. If the bar moves, use **Test wake-up (3 s)**, check what the local model heard and raise the sensitivity if needed. |
| AETHER does not appear after Windows starts | The autostart entry points to a missing file or a `debug` build, or it is disabled in Task Manager | *Settings → General and Orb → Repair / clean up old autostart*, then turn the switch on again in the installed version. |
| The installed app opens but the backend does not start | The project folder or `backend\.venv` was moved or deleted | Restore the project folder and create `backend\.venv` again ([3.2](#32-installing-the-core)). |
| The local XTTS-v2 clone is silent | The external server is not running (AETHER does not start it), or it waits for you to accept the model license | In the folder of the clone server run `powershell -ExecutionPolicy Bypass -File start_voice_server.ps1`. Read the Coqui license and answer `y`, or set `COQUI_TOS_AGREED=1` first. The first sentence can take about 40 s. |
| Hand Steering does not turn on the camera | Missing `opencv-python` or `mediapipe`, no hand model, or the camera is used by another program | Run `backend\.venv\Scripts\python.exe -m pip install opencv-python mediapipe` and choose the right camera index (`0`, `1`, `2`) in *Settings → Vision and camera*. `scripts\media_setup.py` downloads the hand model. |
| The double clap reacts too easily or not at all | Different microphones and room echo | Adjust **Clap sensitivity** in *Settings → Voice and Audio* (`60%` by default). |
| Port `8765` is in use | An earlier backend is still running | Quit AETHER from the system tray (*Quit AETHER*) or set `AETHER_BACKEND_PORT`. |
