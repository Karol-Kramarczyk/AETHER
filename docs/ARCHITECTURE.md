# AETHER 1.0: technical architecture

> **How the parts of AETHER fit together:** a native **Tauri 2** desktop shell, a local **FastAPI** backend on `127.0.0.1:8765`, the **Google Gemini API** for chat (0 MB of VRAM), local sensors on the CPU, and the **R0–R4** permission boundary between them.

**On this page:**
[1. Layers](#1-layers) ·
[2. Process life cycle](#2-process-life-cycle) ·
[3. Path of a command](#3-path-of-a-command) ·
[4. Backend modules](#4-backend-modules) ·
[5. Desktop app](#5-desktop-app)

---

## 1. Layers

```mermaid
flowchart LR
    subgraph Desktop["Native desktop shell (Tauri 2 · Rust + WebView2)"]
        Tray["System tray + close to tray"]
        Orb["Floating hexagonal Orb + HUD (React/Vite/TS)"]
        Shortcut["Global Kill-Switch (Ctrl+Alt+F9)"]
        Supervisor["BackendSupervisor (CREATE_NO_WINDOW)"]
        IPC["Zero-secret IPC proxy (Bearer only in Rust)"]
    end

    subgraph Backend["Local Python 3.13 backend (FastAPI · 127.0.0.1:8765)"]
        SecMW["LocalIsolationMiddleware (Host + Origin + Sec-Fetch-Site) + Bearer token"]
        Router["HybridIntentPlanner + top-K BM25-lite (tool_retriever.py)"]
        Perm["PermissionManager (R0–R4 + consents + trusted session)"]
        Reg["ToolRegistry (Pydantic extra=forbid + scope + verifier)"]
        Tasks["TaskManager + self-repair (max 1) + Kill-Switch"]
        Voice["VoiceEngine (PTT + two-stage STT + wake word + double clap, CPU)"]
        Camera["CameraPipeline (OpenCV + MediaPipe Hands, CPU): AetherSpace / Hand Steering"]
        Vision["VisionService (mss Screen Vision + R4 guard)"]
        Plugins["PluginManager + PluginFactory + PluginRunner (python -I)"]
        DB["SQLiteStore, schema v15 (tasks, memory, playbooks, R0–R4 events, persistent Undo, cube trainer)"]
    end

    subgraph Cloud["Cloud LLM (Google Gemini API only)"]
        Gemini["GeminiProvider (text + JSON + vision, retry on 429/503, redact_text)"]
    end

    Orb --> IPC --> SecMW
    Shortcut --> SecMW
    Supervisor -.-> Backend
    SecMW --> Router
    Router --> Gemini
    Router --> Tasks --> Perm --> Reg
    Reg --> Vision --> Gemini
    Reg --> Plugins
    Voice --> DB
    Camera --> Tasks
    Tasks --> DB
```

---

## 2. Process life cycle

1. **Start (`apps/desktop/src-tauri/src/lib.rs`)**
   - Rust generates a cryptographically random session token (32 bytes from `getrandom`).
   - `spawn_local_backend()` starts `backend\.venv\Scripts\python.exe -m aether --host 127.0.0.1 --port 8765` with `CREATE_NO_WINDOW` on Windows 11. It passes `AETHER_SESSION_TOKEN` only in the environment of the child process.
   - WebView2 loads the React/Vite frontend. In Tauri mode every API request goes through the IPC commands `aether_api_request` and `aether_api_stream`, where Rust adds the `Authorization: Bearer <token>` header. The token **never** reaches JavaScript or `localStorage`.
2. **In the background (system tray)**
   - Closing the main window (`WindowEvent::CloseRequested`) calls `prevent_close()` and hides the window in the tray.
   - The tray menu shows or hides the floating Orb, opens the full panel, pauses listening, turns standby on or off and opens Settings. *Quit AETHER* also ends the Python child process (`stop_local_backend`).
3. **Global Kill-Switch (`Ctrl+Alt+F9`)**
   - It is registered by `tauri-plugin-global-shortcut`, with a fallback in React for development mode.
   - It calls `POST /api/v1/system/kill-switch`, which in a single request:
     1. interrupts an action on the computer in progress (`ComputerControl.emergency_stop()`);
     2. cancels all active, paused and waiting tasks (`TaskManager.cancel_all_active_tasks()`);
     3. ends running `python -I` sandbox subprocesses (`terminate_active_sandbox_processes()`) and project checks;
     4. closes active Playwright sessions (`abort_active_browser_sessions()`);
     5. stops the voice session, speech and the wake-up detectors (`VoiceEngine.emergency_stop()`);
     6. releases the camera in every mode (`CameraPipeline.stop()`);
     7. returns the Orb to `idle` and saves an audit event in SQLite.

---

## 3. Path of a command

The most common commands are recognized by local rules and need no AI. For the rest, Gemini proposes a tool, as in the diagram.

```mermaid
sequenceDiagram
    participant U as User
    participant UI as Floating Orb / HUD
    participant R as HybridIntentPlanner + tool_retriever
    participant G as GeminiProvider (redact_text)
    participant PM as PermissionManager (R0–R4)
    participant TR as ToolRegistry + verifier

    U->>UI: Typed or spoken command
    UI->>R: POST /api/v1/commands/route
    R->>R: Choose the top 6 tools (BM25-lite, nothing hard-coded)
    R->>G: JSON prompt (after redact_text, under 5,500 characters)
    G-->>R: {"intent":"tool","tool_name":"...","arguments":{...}}
    R->>PM: Pydantic validation + ScopeAssessment + R0–R4
    alt Consent needed (R2/R3)
        PM-->>UI: waiting_for_approval (preview of the action or code)
        U->>UI: Approve with a click (never by voice or gesture)
    end
    PM->>TR: One-time AuthorizationToken
    TR->>TR: Run the tool + check the result separately
    TR-->>UI: Verified result on the task tile
```

---

## 4. Backend modules

All paths start in `backend/`.

| Module | Path | Responsibility |
|---|---|---|
| **AI engine (Gemini)** | `aether/ai/` | `GeminiProvider` (text, JSON, Vision `inline_data`, retry on `429`/`503`, mandatory `redact_text`), `AIEngine`, `HybridIntentPlanner`, the dynamic top-K filter `tool_retriever.py`, and `local_model.py` for comparing an answer with Ollama. |
| **Task engine** | `aether/core/tasks/` | Multi-step plans, a graph of dependencies between steps, pause, resume and cancel, limited self-repair (1 attempt at most), error reports, and local rules for common commands in Polish and English. |
| **Permission Manager** | `aether/core/permissions/` | R0–R4 rules, one-time capability tokens, protection against reusing a consent, trusted sessions (R2 only), the log of security events. |
| **Windows control and UI Automation** | `aether/tools/` | Windows, processes (with an R4 block), audio, clipboard, files, an allowlisted terminal, and UI Automation with Polish and English aliases and an R4 denylist. |
| **Windows 11 tools** | `aether/tools/pc/` | 13 local tools: programs, windows, window layouts, volume, sound devices, media, system controls, file search, folder tidy-ups and ZIP, disk space, hardware and network, ports and services, devices. |
| **Computer control** | `aether/computer/`, `aether/api/computer.py` | `Win32Backend` (`SendInput`), R4 rules (`safety.py`), `ComputerControl` (a check before every event, failsafe in the corner of the screen), the `computer.*` tools and Dry Run. Tests use a stand-in for the system. |
| **System and Kill-Switch** | `aether/api/system.py` | `/api/v1/system/kill-switch`, `/api/v1/system/desktop-settings`, `/api/v1/system/clipboard/monitor`, `/api/v1/system/clipboard/quick-action`, `/api/v1/system/quick-context` (local verdict for the menu by the Orb), `/api/v1/system/quick-context/note`, `/api/v1/system/update-check` (GitHub Releases, `aether/core/updates.py`). |
| **Database and persistent Undo** | `aether/database/` | `SQLiteStore` (schema v15). The `undo_entries` table keeps the newest 20 folder tidy-ups and window layout changes, so Undo works after a restart. |
| **Timers and Pomodoro** | `aether/core/timers.py`, `aether/core/reminders.py` | State in SQLite, resuming after a restart, overdue deadlines, pause, rounds and Do Not Disturb. |
| **Note Vault** | `aether/core/vault.py` | A table of notes with an FTS5 index, masking of secrets before saving, Markdown export. |
| **HUD, briefing and audit** | `aether/core/hud.py`, `briefing.py`, `audit.py`, `aether/api/operations.py` | Measurements on demand, a report built from R0 reads, and a log with a filter and Undo through ordinary tools. |
| **Orb context bars** | `aether/core/orbital.py`, `apps/desktop/src/components/orbital/`, `apps/desktop/src-tauri/src/orb_window.rs` | `orbital_widget` in the answer of a task, a bar that loads on demand and hides according to the user's attention (`get_orb_attention`). |
| **Daily features** | `aether/core/watchers.py`, `aether/core/scenes.py`, `aether/core/routines.py`, `aether/tools/daily.py`, `aether/api/daily.py` | Resource watchers, scenes with R0–R3 steps and one consent, routines with fixed actions, AI actions on the clipboard. Data is in SQLite. |
| **Voice and wake-up** | `aether/voice/` | See [the voice pipeline](#voice-pipeline). |
| **Documents** | `aether/documents/`, `aether/api/documents.py` | Local reading of files in a subprocess, masking of secrets, questions to Gemini only after R2 consent. |
| **Your own files** | `aether/core/knowledge.py` | The `/ask-docs` index (SQLite FTS5) of the folders you choose. |
| **Camera pipeline** | `aether/camera/` | The only owner of the camera: `CameraPipeline` (one thread, a handover between modes, `stop()`), `OpenCVCameraAdapter` (capture + 21 landmarks), `HandGestureClassifier`. |
| **AetherSpace** | `aether/aether_space/`, `apps/desktop/src/aetherspace/` | The AR scene: a frame and hand points in one packet (`GET /api/v1/aether-space/frame?after=`), `AetherSpaceWindowRegistry`, `ArStore` (window layout in RAM), `HandPointerController` (gestures only inside the scene). |
| **Hand Steering** | `aether/hand_steering/` | Gestures outside AR (off by default): a map from gesture to action that never approves or clicks, `WindowsPointer` (scrolling and moving only), an R4 block. |
| **Screen Vision** | `aether/vision/` | A single `mss` screenshot (the screen or the active window), an R4 block for sensitive windows and analysis in the Gemini Vision API. |
| **Sandbox and browser** | `aether/sandbox/`, `aether/browser/` | Isolated `python -I` scripts (AST check, no network, tracked by the Kill-Switch) and an isolated Playwright with an R4 block for SSRF. |
| **Extension Store** | `aether/extensions/`, `aether/api/extensions.py` | Catalog, SHA-256 check, atomic install and rollback of `.aext` packages, the bridge for host actions, and the services of the cube trainer and Room Sentinel. See [EXTENSIONS.md](EXTENSIONS.md). |
| **Plugins and SDK** | `aether/plugins/`, `packages/plugin-sdk/` | The `AetherPlugin` / `Param` SDK, an AST validator, SHA-256 tamper detection, `PluginRunner` (`python -I`), `PluginFactoryService`. See [PLUGINS.md](PLUGINS.md). |

### Voice pipeline

- **Ways to start:** Push-to-Talk, conversation mode, `StandbyListener` (“Hey AETHER”), `OpenWakeWordAdapter` (ONNX on the CPU) and `DoubleClapDetector` (pure Python, 150–600 ms).
- **Two-stage speech recognition** (`stt.py`, `whisper_model.py`): `faster-whisper tiny` (`beam 1`) checks fragments of up to 2.5 s for the wake phrase, and `faster-whisper small` (`int8`, `beam 5`) transcribes commands. When `tiny` is not installed, `small` does both.
- **Audio:** `resample.py` converts to 16 kHz, and `stt_text.py` filters out sentences that the model invents in silence.
- **Interrupting and Echo Guard** (`barge_in.py`): your voice stops AETHER in the middle of a sentence, and AETHER ignores its own voice from the speakers.
- **Speech:** `text_normalizer.py` writes numbers and abbreviations as words. `TTSRouter` chooses the voice: Supertonic 3 (voice `M1` by default, with the “AETHER AI” filter), Windows SAPI5, Piper, a local XTTS-v2 clone, Edge, Gemini or ElevenLabs, with a local voice as a fallback.

---

## 5. Desktop app

The frontend is in `apps/desktop/src/`.

- **One resolver for the Orb.** `components/orbVisual.ts` turns the state of the app into one of 11 looks, in this order: `muted` > `blocked` > `consent` > `listening` > `thinking` > `speaking` > `success` > `music` > `focus` > `sleep` > `idle`. `blocked` lasts 1.6 s and `success` 1.2 s. The main window and the floating Orb use the same hook. See [Orb looks](DOCUMENTATION.md#orb-looks).
- **Light animations.** The interface animates only `transform` and `opacity`. The only other animated property is `stroke-dashoffset`, for the light that runs around the thinking Orb. Everything pauses in a hidden window and stops with `prefers-reduced-motion`.
- **Two themes.** *Obsidian Glass* blurs only small floating layers. *Obsidian Matte* uses no `backdrop-filter`.
- **Small start.** Views, plugin panels and the English dictionary load on demand. The main JavaScript file stays under 500 kB.
- **Nothing in the browser.** The app keeps `localStorage` and `sessionStorage` empty. Settings, notes and history are in SQLite.
