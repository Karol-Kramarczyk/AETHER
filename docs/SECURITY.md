# AETHER 1.0: security and privacy

> **What AETHER may do on its own, what waits for your consent, and what can leave your computer.** Every tool runs locally. Chat goes to one cloud provider, Google Gemini, after secrets are masked.

**On this page:**
[1. The AI does not grant permissions](#1-the-ai-does-not-grant-permissions) ·
[2. Risk levels](#2-risk-levels-r0r4) ·
[3. Local API and Kill-Switch](#3-local-api-tauri-ipc-and-kill-switch) ·
[4. Secrets](#4-secrets-and-masking) ·
[5. Microphone, camera, screen and files](#5-microphone-camera-screen-and-files) ·
[6. Plugins](#6-plugins)

---

## 1. The AI does not grant permissions

**Gemini** proposes a plan and the parameters of a tool. It **never runs shell commands or code directly**. Every action on your computer must:

1. match a tool that is registered in the `ToolRegistry`;
2. pass strict validation of its typed Pydantic arguments (`ConfigDict(extra="forbid")`);
3. pass the scope check (`scope_validator`), which stops path traversal, secret files, programs that are not allowed, SSRF (R4) and sensitive windows (R4);
4. get a decision and a one-time capability token from the `PermissionManager` (R0–R4);
5. pass a separate check of the result (`verifier`) after it runs.

The AI cannot lower a risk level, skip permissions with a flag, run an `R4` tool or start a trusted session.

---

## 2. Risk levels (R0–R4)

| Level | Scope | Example tools | Rule enforced by the `PermissionManager` |
|---|---|---|---|
| **R0** | Reading, with no change to the system | `system.health_check`, `windows.system_info`, `files.read`, `memory.search`, `vault.search`, `vault.list`, `system.briefing`, the list of timers, the read actions of the tools in [2.1](#21-windows-tools), `R0` plugins | Runs automatically within the allowed scope |
| **R1** | Low risk, easy to reverse | `windows.launch_app`, `windows.windows`, `windows.audio`, `windows.processes` (list), `computer.open_url`, `computer.media`, `reminders.manage` (changes), `vault.save`, `vault.export_markdown`, `windows.workspaces` (including `undo_layout`), `voice.pause_listening`, `memory.save_playbook` | Runs automatically. You can turn this off in *Settings → Permissions* (`r1_auto_allow`) |
| **R2** | Medium risk: writing files, terminal commands, reading a web page or a window, Screen Vision | `files.write`, `notes.save`, `terminal.run_allowed`, `sandbox.run_ephemeral_script` (reading), `browser.agent` (reading), `windows.ui_automation` (reading), `windows.processes` (ending an ordinary program), `vision.analyze_screen`, `computer.mouse`, `computer.type_text`, `computer.hotkey`, `computer.files` (changes), `vault.delete`, `free_port`, folder tidy-ups and ZIP, `clipboard.ai_action` (never in a trusted session) | Needs one confirmation, by click only, **or** an active trusted session |
| **R3** | High risk: changes in other windows and in files, forms on external pages | `notes.delete`, `sandbox.run_ephemeral_script` (`modifies_files=True`), `windows.ui_automation` (`click`, `type_text`), `browser.agent` (`click`, `fill_form`, `submit_form`), `power_action`, `clean_temp_execute` | **Always** needs its own click on *Approve*. A trusted session never covers it, **a hand gesture never approves it**, and one approval cannot be used twice (`ApprovalReplayError`) |
| **R4** | Critical or forbidden | Ending a critical process or freeing its port, OCR or a screenshot of password, bank and private windows, SSRF (`127.0.0.1`, `169.254.169.254`, `file://`), sensitive windows (Incognito, KeePassXC, Bitwarden, banks, UAC), `system.elevated_maintenance` | **Always blocked.** R4 tools are left out of the list the AI sees and are forbidden for plugins |

### 2.1. Windows tools

The code is in `backend/aether/tools/pc/`. All actions with their levels: [DOCUMENTATION.md](DOCUMENTATION.md#windows-11-tools).

- **A level can only go up.** A tool has the base level of its mildest action, and an action can raise it. Tools with the base level R0 never enter a trusted session, so their R2 actions always ask.
- **What runs is what the consent card showed.** The plan (files to move, ZIP entries, files to delete, PID) stays in memory for 15 minutes at most. If the archive, the Recycle Bin or the process changes after your consent, the operation stops.
- **Programs:** only from the Start menu and App Paths. Shells, script hosts, admin tools, programs from the network, programs from the Windows folder (except accessories) and programs that need administrator rights are refused.
- **Processes:** `free_port` on a system process or on a part of AETHER is R4, so it cannot be approved. Protected processes include `csrss`, `lsass`, `wininit`, `services`, `smss`, `winlogon`, `svchost`, `dwm`, `explorer`, `audiodg`, `spoolsv`, `MsMpEng` and `SecurityHealthService`, every PID up to 4 and the backend itself.
- **Files:** Desktop, Documents, Downloads, the project folder and the folder you chose in Settings. Links are resolved before the check. AETHER's own data, keys and system folders are out of reach. Nothing is overwritten.
- **ZIP:** one entry outside the target folder, a link or a reserved name rejects the whole archive. The limits are 5,000 files, 2 GB and a compression ratio of 200. The size is also counted while writing.
- **Cleaning:** only files in `%TEMP%` that are older than 24 hours and unchanged since the preview, or the whole Recycle Bin. It is always R3 and shows the number and size of the files.
- **Text from a window:** one screenshot of one window, kept in RAM, and local OCR. Password, bank and private windows are R4.
- **Network:** the only packet these tools send is a ping to the router in your home network.
- **Windows settings:** eight `ms-settings:` addresses from a closed list.
- **Scenes** contain steps from a closed list of tools. An R4 step cannot be saved or approved. A scene with an R2 or R3 step asks once, before the first step, and the card lists every step. This consent works once and covers exactly the steps and arguments on the card. Each step still goes through the `PermissionManager`.
- **Project checks (`dev.run_checks`)** do not accept commands. There are four fixed checks, started as a list of arguments without a shell, only in an allowed repository and without the session token in the environment. The Kill-Switch stops them.
- **Your own prompt** changes only the style. Permissions are checked in code, so no text in a prompt can lower a risk level.
- **Global shortcuts:** the shell registers only shortcuts from a closed list, so the interface cannot capture an arbitrary key.

### 2.2. A refusal always comes from a real decision

Only the `PermissionManager` (R4) can refuse an action, or you, when you reject an R2 or R3 card. The prompt forbids the model to invent refusals. It answers an unclear command with “Target unspecified. Provide application name or URL.”

### 2.3. Audit Center and Undo

- The Audit Center shows the `security_events` log with an R0–R4 filter, the number of blocked R4 attempts and the number of hidden secrets, without their content.
- **Undo is an ordinary tool.** Moving files back after a folder tidy-up needs R2 consent, and bringing back a window layout is R1. The `PermissionManager` checks both.
- **Undo is persistent.** Its data is stored in the `undo_entries` table of the local database (**SQLite v15**), so it also works after you restart AETHER. AETHER keeps the newest 20 entries. After you undo one, the previous one of the same kind becomes available.
- Saved data is checked again before use. A file goes back only if it stayed inside the same folder and has not changed since the tidy-up, and nothing is overwritten. For a layout, AETHER moves only the windows that are still open.

---

## 3. Local API, Tauri IPC and Kill-Switch

- **Loopback only:** `Settings.__post_init__` rejects every host other than `127.0.0.1`.
- **Zero-secret Tauri IPC:** in the native Tauri 2 app, the random session token (32 bytes) exists only in the memory of the Rust process (`BackendState`), which adds it in the `aether_api_request` and `aether_api_stream` commands. With `scripts\dev.cmd`, only the Node/Vite proxy adds it. The token **never** reaches browser code, `VITE_*`, `localStorage`, `sessionStorage` or the logs.
- **Layers of HTTP protection:** `LocalIsolationMiddleware` checks the `Host` and `Origin` headers (a fixed list of local Vite and Tauri sources, no `*` wildcard) and rejects `Sec-Fetch-Site: cross-site` with HTTP 403. All API endpoints also need `Authorization: Bearer <token>`, compared in constant time (`hmac.compare_digest`). Without the token, `GET /api/health` returns only the status, the service name and the version.
- **Global Kill-Switch (`Ctrl+Alt+F9`):** calls `POST /api/v1/system/kill-switch` at once. It cancels active tasks, ends sandbox subprocesses (`python -I`), project checks and Playwright sessions, stops the voice session, standby, speech and the camera (AetherSpace and Hand Steering), interrupts an action on the computer and returns the Orb to `idle`.

### Computer control

The code is in `backend/aether/computer/`.

- The active window is checked **before every single event** (a click, a character, a key), not only before the task.
- **R4 block:** password managers, banking, private browsing, sign-in windows, UAC and Windows Security, Registry Editor, Task Manager, Settings, terminals, the *Run* window, Start and search, administrator or unknown windows, and the windows of AETHER itself, so it cannot approve its own request.
- **Blocked content and shortcuts:** secrets, destructive commands, `Delete`, `Alt+F4`, `Ctrl+W`, `Ctrl+Alt+*`, `Win+R/X/L`, `Ctrl+Shift+Esc/Enter` and similar ones.
- **Ways to stop it:** the Kill-Switch, *Stop* on the task tile, moving the mouse into a corner of the screen, or taking over the mouse by hand.
- **Dry Run** (*Settings → Permissions*) shows the plan and runs no step.
- File operations work only in the folder you choose. They are off by default.

---

## 4. Secrets and masking

- **Secret store (`backend/aether/config/secrets.py`):** the Gemini API key is kept outside the repository and outside SQLite, in the system `keyring` or in a local `secrets.json` file with `0o600` permissions. It is sent only in the `x-goog-api-key` header, never in the URL (`?key=`).
- **Mandatory masking before every Gemini call:** `GeminiProvider._redact_outbound` and `AIEngine.redact_for_cloud` mask the session token, keys such as `AIza...`, `ghp_...`, `github_pat_...`, `sk-...` and `AKIA...`, PEM private keys, JWT tokens and password patterns before any text goes to Google Gemini.
- **Logs:** a logging filter (`logging_setup.py`) masks secrets before each record is written.

---

## 5. Microphone, camera, screen and files

### Microphone and voice

- **Wake word and double clap** are **off** by default (`wake_word_enabled=False`, `double_clap_enabled=False`). Before AETHER wakes up, sound is processed only in RAM, on your CPU. Nothing is recorded to disk or sent to the cloud.
- **“Hey AETHER” standby** is off by default. The local `faster-whisper tiny` model checks a fragment of speech of up to 2.5 s. When `tiny` is not installed, or the *Fast wake (two-stage STT)* switch is off, `small` does it. The sound and the last recognized phrase stay in RAM. The Kill-Switch and *Pause listening* close the microphone and turn standby off.
- **Commands:** the microphone stream is open only during a session or when a wake-up method is on. Speech is recognized locally (`faster-whisper small`), and the text goes through the same R0–R4 check as a typed command.
- **Microphone meter and wake-up test** run only when you click them. The meter returns only the signal level to the interface, not the sound.
- **Voice notes (`/voice-note`):** the microphone turns on only after the command or a click, for 60 s at most. `Esc` and *Stop* end the recording, and the Kill-Switch discards it. The sound stays in RAM, and the text disappears after 10 minutes unless you save it.
- **Online voices:** the **Neural** voices (Marek and Zofia) send the text to be read to Microsoft (Edge TTS, `edge-tts`). `redact_text` masks secrets first, and the audio is decoded only in RAM. Gemini TTS and ElevenLabs follow the same rules, and their keys exist only in the `SecretStore`.
- **Local voices:** Supertonic 3 (the default), Windows SAPI5 and Piper do not use the internet. Supertonic and Piper only download their model once, after you click. The Supertonic files have a pinned version and SHA-256 checksums.
- **Local XTTS-v2 clone** is your own separate server. The adapter accepts only an `http://127.0.0.1` or `http://localhost` address (with a port), always connects to `127.0.0.1`, and ignores proxies and redirects. AETHER never starts this server.
- Speech starts only when you turn on reading aloud or ask for it. Voice effects and the audio ring work locally, and the interface receives only the volume level, not the sound.

### Camera and gestures

- **AetherSpace and Hand Steering (MediaPipe Hands + OpenCV):** the camera **always starts turned off** and works only after you turn it on. The picture is analyzed on your CPU. The preview goes only to the AETHER window through the authenticated API on `127.0.0.1`, and frames never reach the cloud or the disk.
- One mode uses the camera at a time. `Esc`, the Kill-Switch, changing the mode, leaving the scene and 5 seconds without anyone receiving the preview release the device.
- **Cube trainer (`cfop-trainer`):** the camera is optional and off by default. The first start needs R2 consent. Frames stay in RAM and are never saved. The Kill-Switch, closing the panel and 2.5 seconds without a request for a frame release the device.
- **Room Sentinel (`room-sentinel`)** reads the stream of a camera in the home network, only after R3 consent to install it and R2 consent at every start.
  - **Addresses:** only `192.168.0.0/16`, `10.0.0.0/8`, `172.16.0.0/12`, `127.0.0.1` and `*.local` names, for the camera and the optional webhook. The backend checks them, also after a name is resolved, and connects to exactly the checked address. HTTP connections use no proxy and follow no redirects. RTSP is handled by FFmpeg, so a camera you chose could still point it elsewhere; use only a camera you trust.
  - **Pictures** stay in RAM and in the AETHER window. They never go to the cloud, the disk or the webhook, which gets one line of text. By default, closing an alert removes its picture.
  - **Addresses and passwords** are kept in the `SecretStore`, not in SQLite. The page sees a masked password.
  - **Voice:** always a local one, even if you chose an online voice for AETHER.
  - **Stopping:** the Kill-Switch closes the connection at once and removes every picture and detection. An RTSP connection closes when its current read ends, at most after 5 seconds, and nothing from it is used any more. Turning the extension off, updating or removing it, and closing AETHER stop the watch too.
- **Gestures give no permissions:** no gesture approves an R2–R4 consent or clicks in Windows. At most, a gesture can reject a consent. AetherSpace gestures work only inside the scene. In Hand Steering, scrolling and moving the pointer are blocked over sensitive windows (R4).

### Screen

- **Screen Vision (`vision.analyze_screen`, R2):** no background recording (`background_recording=False`) and no silent saving to disk (`save_screenshot=False`). Before each screenshot of the screen or the active window, AETHER checks the R4 list of sensitive windows (Incognito, password managers, banking, UAC). On a match, it blocks the screenshot before anything is captured or sent.
- **Screen clip:** the same R4 check comes first. The image stays in RAM, OCR works locally, and sending it to Gemini needs R2 consent.
- **`/ocr`:** the same R4 block, a local Tesseract and the clipboard. It does not use Gemini and does not save the image.
- **Orb context bars:** while a bar is visible, the shell reads the pointer position, the state of the mouse button, changes of the active window and the time of the last input (`GetCursorPos`, `GetLastInputInfo`). There is no keyboard hook, and no key is recognized or saved.

### Clipboard

- **Quick clipboard actions** are **off** by default. The local clipboard monitor never sends text to the Gemini API. Text is sent (after the mandatory `redact_text`) only when you choose an action **and** give a separate R2 consent on the task tile. What you approve is exactly what is sent.
  - The menu by the Orb (its button or your shortcut) reads the clipboard once, on your computer, and shows a masked preview. *Save to /note* does not use AI.
- **Clipboard history** is **off** by default. It holds up to 20 texts in the backend's RAM, never on disk or in `localStorage`. Turning it off, *Clear history* and quitting AETHER remove everything.
  - Texts that look like keys, tokens, passwords or card numbers (`config/secret_scan.py`), texts that a program marked as private, and texts copied from an R4 window or up to 5 s after leaving it are **skipped** as a whole, not masked. The filter cannot recognize a password that looks like an ordinary word.
  - An AI action on an entry needs R2 consent. Up to 300 characters of the masked text then stay in the consent log in the local database.
- **Private clipboard consent log:** when you turn it on in *Settings → General and Orb*, the R2 log keeps only the name of the action and the number of characters. Consent is still required.

### Notes, documents and your own files

- **Note Vault:** text is checked before it is saved, and recognized keys, tokens and passwords are replaced with a marker. Notes are kept in the local database without encryption. A note found by the AI can go to Gemini as the result of a tool, after `redact_text`.
- **Second Brain extension:** reading the beginnings of notes, the scratchpad and conversations needs R2 consent. The map is built locally, and content that looks like a secret is skipped.
- **Documents (`/api/v1/documents`):** files are read in an isolated `python -I` subprocess that never runs their content. The text stays in RAM (up to 3 files, 30 minutes). Sending the masked text to Gemini needs `consent_cloud` (R2), and without it the backend returns `403`.
- **Your own files (`/ask-docs`, SQLite FTS5):** only the folders you choose are indexed (up to 10, files up to 1 MB). System folders, `AppData`, `.ssh`, `.env`, keys and files with names that suggest secrets are blocked. A line that looks like a secret reaches neither the index nor the result. Fragments go to Gemini after R2 consent, and they are exactly the ones you were shown. The index stays in the local database and contains the text of the files without encryption.
- **Images and code (drag and drop):** they stay in RAM. OCR works locally, and sending an image or masked code to Gemini needs R2 consent. Secrets inside an image cannot be masked.
- **Dropping a file on the window** sends nothing by itself. The consent for the cloud is not selected by default.
- **`duplicate-finder`** deletes and overwrites nothing. Moving files to the quarantine and back needs R2 consent, and at least one file from each group stays in place.
- **`git-scribe`** runs only fixed commands that read from Git. Lines that look like secrets are replaced before the description, and sending the changes to Gemini needs R2 consent.

### Conversations, routines and backups

- **Undoing a deleted conversation:** the last deleted conversation stays in the backend's RAM for up to 60 s. After that it cannot be restored.
- **Routines** run only four fixed R0/R1 actions. The AI cannot schedule an arbitrary command.
- **Check for updates** runs only after a click. The backend sends one `GET` to `api.github.com` with a 4-second limit and without your version, identifiers or a token. As with every website, GitHub sees your IP address. Only links to the releases of this project can be opened, and the installer is never downloaded or started by AETHER.
- **Notifications:** the text is masked and stays in the local database. Do Not Disturb silences pop-ups and speech, but not consents or blocks.
- **Data backup:** the JSON file is built from a list of allowed fields. It has no keys, tokens, conversations, logs, turned-on plugins or permissions, and entries that look like secrets are skipped. An import deletes nothing and cannot widen permissions. Notes in the file are not encrypted.
- **Comparison with a local model** connects only to Ollama on `127.0.0.1`.

---

## 6. Plugins

The code is in `packages/plugin-sdk/` and `backend/aether/plugins/`.

- A new plugin always starts turned off (`disabled`). To turn it on, it must pass, in this order: **AST and manifest v1.0 validation → isolated `python -I` tests → your approval of its SHA-256 → turning on**.
- Any change to its files after the approval marks the plugin as `tampered` at once, turns it off and removes its tools from the `ToolRegistry`.
- A plugin runs in its own `python -I` subprocess (`shell=False`) with a reduced environment (no `AETHER_SESSION_TOKEN` and no API keys), a 5 s timeout and a 64 KB output limit.
- **Host services (`plugins/host_api.py`):** a built-in plugin gets no processes, database or network of its own. It can ask for a service from a closed list. The backend checks the owner, the manifest you approved and the minimum risk level, which the manifest cannot lower.
- **SSRF protection (`plugins/host/netguard.py`):** RSS connects only to public addresses. A name is resolved once, the connection goes to the checked IP address, and every redirect is checked again (up to 3, 2 MB). Klipper accepts only an IPv4 address in the home network (RFC 1918) and sends only read requests.
- **`dev-ports`** ends a process only after R2 consent. System processes and AETHER itself are protected. The calculator does not use `eval()`.
- **`sqlite-inspector`** opens a file with `mode=ro`, and the SQLite authorizer allows only reading with one `SELECT`. The limits are 200 rows and 5 s. AETHER's own database is not available.
- **`file-organizer`** shows only a preview without consent. After R2 consent it does exactly what the preview showed: it moves files inside the chosen folder and deletes or overwrites nothing. Duplicates are moved, not deleted. **Its last move can be undone only until you quit AETHER.** The persistent Undo from [2.3](#23-audit-center-and-undo) covers *Organize Downloads* and other tidy-ups done with `files.batch_ops`.
- **`http-scratchpad`** uses the SSRF protection and does not follow redirects. The AETHER backend is always blocked, and other `localhost` services need a separate setting. POST, PUT, PATCH and DELETE need R2 consent. The answer to them stays in the local task history, with secrets masked.
- **`regex-log-tailer`** masks secrets, and an expression runs for 2 s at most. **`net-pulse`** checks only the hosts from its settings, each on one port. The Wi-Fi password in **`qr-barcode-lab`** is not saved.
- **Known limit:** an isolated `python -I` subprocess with AST validation does not replace a full OS sandbox or a container against code that is malicious on purpose. Turn on only verified plugins from sources you know.
