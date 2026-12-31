# AETHER 1.0 — Architektura Techniczna (`ARCHITECTURE.md`)

Dokument opisuje architekturę warstwową **AETHER 1.0**: natywną powłokę desktopową **Tauri 2**, lokalny backend **FastAPI (`127.0.0.1:8765`)**, warstwę **Google Gemini API** (Gemini-only, 0 MB VRAM), lokalne sensory CPU oraz granice bezpieczeństwa **R0–R4**.

---

## 1. Przegląd warstw systemu

```mermaid
flowchart LR
    subgraph Desktop["Natywna powłoka desktopowa (Tauri 2 · Rust + WebView2)"]
        Tray["System Tray + Close-to-Tray"]
        Orb["Floating Glass Orb + HUD (React/Vite/TS)"]
        Shortcut["Global Kill-Switch (Ctrl+Alt+F9)"]
        Supervisor["BackendSupervisor (CREATE_NO_WINDOW)"]
        IPC["Zero-Secret IPC Proxy (Bearer tylko w Rust)"]
    end

    subgraph Backend["Lokalny Backend Python 3.13 (FastAPI · 127.0.0.1:8765)"]
        SecMW["LocalIsolationMiddleware (Host + Origin + Sec-Fetch-Site + Bearer)"]
        Router["HybridIntentPlanner + Top-K BM25-lite (tool_retriever.py)"]
        Perm["PermissionManager (R0-R4 + Zgody + TrustedSession)"]
        Reg["ToolRegistry (Pydantic extra=forbid + Scope + Verifier)"]
        Tasks["TaskManager + Self-Repair (max 1) + Kill-Switch"]
        Voice["VoiceEngine (PTT + Wake Word + Double Clap CPU)"]
        Camera["CameraPipeline (OpenCV + MediaPipe Hands, CPU): AetherSpace / Hand Steering"]
        Vision["VisionService (mss Screen Vision + R4 Guard)"]
        Plugins["PluginManager + PluginFactory + PluginRunner (python -I)"]
        DB["SQLiteStore (Zadania, Pamięć, Playbooki, Zdarzenia R0-R4)"]
    end

    subgraph Cloud["Chmura LLM (wyłącznie Google Gemini API)"]
        Gemini["GeminiProvider (Text + JSON + Vision, Retry 429/503, redact_text)"]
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

## 2. Cykl życia procesu (Tauri 2 + Python Backend)

1. **Start aplikacji (`apps/desktop/src-tauri/src/lib.rs`):**
   - Rust generuje kryptograficznie losowy token sesyjny (32 bajty z `getrandom`).
   - `spawn_local_backend()` uruchamia `backend\.venv\Scripts\python.exe -m aether --host 127.0.0.1 --port 8765` z `CREATE_NO_WINDOW` na Windows 11 i przekazuje `AETHER_SESSION_TOKEN` wyłącznie przez zmienną środowiskową procesu potomnego.
   - WebView2 ładuje frontend React/Vite. Wszystkie żądania API w trybie Tauri przechodzą przez komendy IPC `aether_api_request` / `aether_api_stream`, gdzie Rust wstrzykuje nagłówek `Authorization: Bearer <token>` — token **nigdy** nie trafia do JavaScriptu ani `localStorage`.
2. **Działanie w tle (System Tray):**
   - Zamknięcie głównego okna (`WindowEvent::CloseRequested`) wywołuje `prevent_close()` i ukrywa okno w zasobniku.
   - Menu zasobnika pozwala przełączać Floating Orba, otwierać pełny panel, wstrzymywać nasłuch, przechodzić do ustawień oraz wykonać pełne wyjście (*Zakończ AETHER*), które zabija proces potomny Pythona (`stop_local_backend`).
3. **Globalny Kill-Switch (`Ctrl+Alt+F9`):**
   - Zarejestrowany przez `tauri-plugin-global-shortcut` (oraz w React jako fallback w trybie dev).
   - Wywołuje `POST /api/v1/system/kill-switch`, który w jednej atomowej ścieżce:
     1. Anuluje wszystkie aktywne/wstrzymane/oczekujące zadania (`TaskManager.cancel_all_active_tasks()`).
     2. Zabija działające podprocesy `python -I` Sandboxa (`terminate_active_sandbox_processes()`).
     3. Zamyka aktywne sesje Playwrighta (`abort_active_browser_sessions()`).
     4. Zatrzymuje sesję głosową, przerywa TTS i resetuje detektory wybudzania (`VoiceEngine.emergency_stop()`).
     5. Zwalnia kamerę niezależnie od trybu (`CameraPipeline.stop()`).
     6. Resetuje stan Orba do `idle` i zapisuje zdarzenie audytowe w SQLite.

---

## 3. Przepływ polecenia (Top-K + Gemini + R0–R4)

```mermaid
sequenceDiagram
    participant U as Użytkownik
    participant UI as Floating Orb / HUD
    participant R as HybridIntentPlanner + tool_retriever
    participant G as GeminiProvider (redact_text)
    participant PM as PermissionManager (R0-R4)
    participant TR as ToolRegistry + Verifier

    U->>UI: Polecenie tekstowe / głosowe
    UI->>R: POST /api/v1/commands/route
    R->>R: Wybór Top-6 narzędzi (BM25-lite, bez hardcodowania)
    R->>G: Prompt JSON (z redact_text, budżet < 5500 zn.)
    G-->>R: {"intent":"tool","tool_name":"...","arguments":{...}}
    R->>PM: Walidacja Pydantic + ScopeAssessment + R0-R4
    alt Wymagana zgoda (R2/R3)
        PM-->>UI: waiting_for_approval (podgląd akcji / kodu)
        U->>UI: Zatwierdź (R2: klik lub thumbs_up; R3: wyłącznie klik)
    end
    PM->>TR: Jednorazowy AuthorizationToken
    TR->>TR: Wykonanie narzędzia + niezależna weryfikacja wyniku
    TR-->>UI: Zweryfikowany rezultat w TaskTile
```

---

## 4. Główne moduły backendu (`backend/aether/`)

| Moduł | Ścieżka | Odpowiedzialność |
|---|---|---|
| **AI Engine (Gemini-only)** | `aether/ai/` | `GeminiProvider` (tekst, JSON, Vision `inline_data`, retry `429`/`503`, obowiązkowe `redact_text`), `AIEngine`, `HybridIntentPlanner`, dynamiczny filtr Top-K `tool_retriever.py`. |
| **System & Kill-Switch** | `aether/api/system.py` | `/api/v1/system/kill-switch`, `/api/v1/system/desktop-settings`, `/api/v1/system/clipboard/monitor`, `/api/v1/system/clipboard/quick-action`. |
| **Task & Agent Engine** | `aether/core/tasks/` | Planowanie wieloetapowe, graf zależności kroków, pauza/wznowienie/anulowanie, ograniczona samonaprawa (maks. 1 próba), raportowanie błędów. |
| **Permission Manager** | `aether/core/permissions/` | Egzekwowanie R0–R4, jednorazowe tokeny zdolności, ochrona przed powtórzeniem zgody, sesje zaufane (wyłącznie R2), dziennik zdarzeń bezpieczeństwa. |
| **Windows Control & UI Auto** | `aether/tools/` | Zarządzanie oknami, procesami (z blokadą R4), audio, schowkiem, plikami, terminalem z allowlisty oraz UI Automation z aliasami PL/EN i denylistą R4. |
| **Computer Control** | `aether/computer/`, `aether/api/computer.py` | `Win32Backend` (`SendInput`), reguły R4 (`safety.py`), `ComputerControl` (kontrola przed każdym zdarzeniem, failsafe w rogu ekranu), narzędzia `computer.*`, Dry Run. Testy używają atrapy systemu. |
| **Timery i Pomodoro** | `aether/core/timers.py`, `aether/core/reminders.py` | Stan w SQLite, wznowienie po restarcie, zaległe terminy, pauza, rundy i tryb „Nie przeszkadzać”. |
| **Skarbiec Notatek** | `aether/core/vault.py` | Tabela notatek z indeksem FTS5, maskowanie sekretów przed zapisem, eksport Markdown. |
| **HUD, briefing i audyt** | `aether/core/hud.py`, `briefing.py`, `audit.py`, `aether/api/operations.py` | Pomiar na żądanie, meldunek z odczytów R0, dziennik z filtrem i cofaniem przez zwykłe narzędzia. |
| **Kontekstowe paski Orba** | `aether/core/orbital.py`, `apps/desktop/src/components/orbital/`, `src-tauri/src/orb_window.rs` | `orbital_widget` w odpowiedzi zadania, leniwy pasek i chowanie według uwagi użytkownika (`get_orb_attention`). |
| **Codzienne funkcje** | `aether/core/watchers.py`, `aether/core/scenes.py`, `aether/tools/daily.py`, `aether/api/daily.py` | Strażniki, sceny z kroków R0–R3 z jedną zgodą, akcje AI na schowku; dane w SQLite. |
| **Voice & Wake Engine** | `aether/voice/` | Push-to-Talk, Conversation Mode, `StandbyListener` („Hej AETHER”), STT `faster-whisper small` (`stt.py`, `whisper_model.py`, `resample.py`, filtr halucynacji `stt_text.py`), przerywanie i Echo Guard (`barge_in.py`), normalizacja tekstu przed syntezą (`text_normalizer.py`), `TTSRouter` (Supertonic 3 `M1`/`M5` z filtrem „AETHER AI”, Edge, SAPI5, Piper, lokalny klon XTTS-v2, Gemini, ElevenLabs z lokalnym zapasem), `DoubleClapDetector` (czysty Python, 150–600 ms), `OpenWakeWordAdapter` (CPU ONNX). |
| **Documents** | `aether/documents/`, `aether/api/documents.py` | Lokalny odczyt plików w podprocesie, maskowanie sekretów, pytania do Gemini wyłącznie za zgodą R2. |
| **Camera Pipeline** | `aether/camera/` | Jedyny właściciel kamery: `CameraPipeline` (jeden wątek, przekazanie między trybami, `stop()`), `OpenCVCameraAdapter` (przechwytywanie + 21 landmarks), `HandGestureClassifier`. |
| **AetherSpace** | `aether/aether_space/`, `apps/desktop/src/aetherspace/` | Scena AR: klatka i punkty dłoni w jednym pakiecie (`GET /api/v1/aether-space/frame?after=`), `AetherSpaceWindowRegistry`, `ArStore` (układ okien w RAM), `HandPointerController` (gesty tylko wewnątrz sceny). |
| **Hand Steering** | `aether/hand_steering/` | Gesty poza AR (domyślnie wyłączone): mapa gest → akcja bez zatwierdzania i klikania, `WindowsPointer` (tylko przewijanie i ruch), blokada R4. |
| **Screen Vision** | `aether/vision/` | Jednorazowy zrzut `mss` (ekran lub aktywne okno) + blokada R4 dla okien wrażliwych + analiza w Gemini Vision API. |
| **Sandbox & Browser** | `aether/sandbox/`, `aether/browser/` | Izolowane skrypty `python -I` (AST + brak sieci + kill-switch tracking) oraz izolowany Playwright z blokadą SSRF R4. |
| **Plugins & SDK** | `aether/plugins/`, `packages/plugin-sdk/` | `AetherPlugin` / `Param` SDK, walidator AST, SHA-256 tamper detection, `PluginRunner` (`python -I`), `PluginFactoryService`. |
