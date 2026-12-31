# AETHER 1.0: installation and development guide

> **Set up a development environment on Windows 11, run the app, build the installer, test your changes and remove local data.**

**On this page:**
[1. Requirements](#1-requirements) ·
[2. Installation](#2-installation) ·
[3. Running the app](#3-running-the-app) ·
[4. Google Gemini API](#4-google-gemini-api) ·
[5. Tests and quality checks](#5-tests-and-quality-checks) ·
[6. Local data and uninstalling](#6-local-data-and-uninstalling)

---

## 1. Requirements

### Windows 11 (target platform)

- **System:** Windows 11 Pro (64-bit) with the WebView2 Runtime
- **Python:** **Python 3.13 (64-bit)** in a dedicated `backend\.venv` environment. Do not change the global Python installations.
- **Node.js:** 22 or newer, with `npm.cmd`. In PowerShell with `ExecutionPolicy: Restricted`, always use `npm.cmd` and the `.cmd`/`.bat` scripts.
- **Rust and Tauri 2:** `rustup` (`rustc` + `cargo`, the `x86_64-pc-windows-msvc` toolchain) and Visual Studio Build Tools with *Desktop development with C++*
- **AI key:** a **Google Gemini API** key from [Google AI Studio](https://aistudio.google.com/apikey). The language model needs no local GPU (0 MB of VRAM).

### Linux and CI (automated tests without Windows hardware)

- Python 3.13, Node.js 22 or newer, Git
- The `pytest` and `vitest` suites need no Gemini key, camera, microphone, Tesseract or physical display. They use stand-ins and synthetic sound and hand data.

---

## 2. Installation

Run the commands in the main folder of the repository, in CMD or PowerShell:

```cmd
:: 1. Python 3.13 environment for the backend
py -3.13-64 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Windows control, Screen Vision and Playwright packages
backend\.venv\Scripts\python.exe -m pip install psutil pywin32 pycaw comtypes uiautomation mss pillow playwright
backend\.venv\Scripts\python.exe -m playwright install chromium

:: 3. Frontend dependencies (React + TypeScript + Vite)
npm.cmd --prefix apps\desktop ci
```

In PowerShell, leave out the lines that start with `::`. They are CMD comments.

### Optional local sensors (CPU, 0 MB of VRAM)

```cmd
:: Microphone, speech recognition, wake word, OCR, hand gestures and reading documents
backend\.venv\Scripts\python.exe -m pip install -e "backend[media]"
backend\.venv\Scripts\python.exe scripts\media_setup.py

:: Optional small model for the first stage of “Hey AETHER” (without it, the small model does both stages)
backend\.venv\Scripts\hf.exe download Systran/faster-whisper-tiny

:: OCR engine (a system program). For Polish, add pol.traineddata to the tessdata folder
winget install tesseract-ocr.tesseract

:: Test on real hardware: speaker, microphone, STT, voices, standby, wake word, clap, OCR, hand model
:: (the camera only with --camera, no network with --offline)
backend\.venv\Scripts\python.exe scripts\media_diagnostics.py
```

---

## 3. Running the app

### Development mode in the browser

```cmd
scripts\dev.cmd
```

It starts:

- the local FastAPI backend, **only on `http://127.0.0.1:8765`**, with a random session token for this run;
- the Vite server on `http://127.0.0.1:5173`, where the Node proxy adds `Authorization: Bearer <token>` on the server side.

`AETHER_BACKEND_PORT` and `AETHER_UI_PORT` change the ports.

### Native app (system tray, floating Orb and Kill-Switch)

```cmd
:: Start the native app. This also starts Vite, so close scripts\dev.cmd first
npm.cmd --prefix apps\desktop exec -- tauri dev

:: Check only that the Rust shell compiles
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml

:: Build the app and the installer
npm.cmd --prefix apps\desktop exec -- tauri build
```

If PowerShell does not find `cargo`, add it to `PATH` for this window:

```powershell
$env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
```

- Tauri 2 starts the Python backend in the background without a console window (`CREATE_NO_WINDOW`), adds a tray icon, registers the global shortcut `Ctrl+Alt+F9` and stops the backend when you choose *Quit AETHER* in the tray.
- A plain `cargo run` builds the development version, which loads the interface from `http://127.0.0.1:5173`. It works only while the Vite server is running.
- The installer is in `apps\desktop\src-tauri\target\release\bundle`. It does not contain the Python backend: the app starts it from the project folder, so keep that folder and `backend\.venv`.

---

## 4. Google Gemini API

1. Open **Settings → AI / Gemini**.
2. Paste your API key and click **Save key**. It is kept outside the repository and outside SQLite, in the system `keyring` or in a local `secrets.json` file with restricted permissions.
3. Click **Test connection** to load the available models, and choose one (`gemini-3.5-flash-lite` by default).
4. You can remove the key at any time with **Delete key**.

---

## 5. Tests and quality checks

```cmd
:: Backend (pytest)
backend\.venv\Scripts\python.exe -m pytest backend\tests -q

:: Frontend (TypeScript, Vitest, production build with Vite)
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test -- --run
npm.cmd --prefix apps\desktop run build

:: Native Rust / Tauri 2 shell
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

After you change the sources of extensions or built-in plugins, generate their files again:

```cmd
backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
backend\.venv\Scripts\python.exe scripts\build_plugin_manifests.py
```

The main JavaScript file must stay under 500 kB, and `cargo check` must finish without warnings.

---

## 6. Local data and uninstalling

- **Memory and playbooks:** manage them in *Settings → Memory and Playbooks*.
- **Conversations:** delete them in *History*. **New conversation** starts with an empty context.
- **Gemini API key:** **Delete key** in *Settings → AI / Gemini* removes the secret from the local store.
- **Removing all local data:**
  1. If you turned on autostart, turn it off first in *Settings → General and Orb → Autostart with Windows 11*.
  2. Quit AETHER from the system tray (*Quit AETHER*).
  3. Delete the data folder: `%LOCALAPPDATA%\AETHER` (Windows 11) or `~/.local/share/AETHER` (Linux).
  4. Delete the `AETHER-Local-Assistant` entry from the system credential store, if there is one.
