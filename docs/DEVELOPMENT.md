# AETHER 1.0 — Przewodnik instalacji, uruchamiania i rozwoju (`DEVELOPMENT.md`)

Dokument opisuje konfigurację środowiska developerskiego na **Windows 11** (oraz w środowiskach CI/Linux), budowanie natywnej aplikacji **Tauri 2**, uruchamianie testów oraz bezpieczne usuwanie danych lokalnych dla **AETHER 1.0 (Gemini-only)**.

---

## 1. Wymagania sprzętowe i narzędziowe

### Windows 11 (środowisko docelowe)
- **System:** Windows 11 Pro (64-bit) z WebView2 Runtime
- **Python:** **Python 3.13 (64-bit)** w dedykowanym środowisku `backend\.venv` (nie modyfikuj globalnych instalacji Pythona)
- **Node.js:** Node.js 22+ oraz `npm.cmd` (przy `ExecutionPolicy: Restricted` w PowerShell zawsze używaj `npm.cmd` i skryptów `.cmd`/`.bat`)
- **Rust / Tauri 2:** `rustup` (`rustc` + `cargo`, toolchain `x86_64-pc-windows-msvc`) oraz Visual Studio Build Tools (*Desktop development with C++*)
- **Klucz AI:** klucz **Google Gemini API** z [Google AI Studio](https://aistudio.google.com/apikey) (brak lokalnego GPU/VRAM wymaganego do LLM — 0 MB VRAM)

### Linux / CI (testy automatyczne bez sprzętu Windows)
- Python 3.12+ (zalecany 3.13), Node.js 22+, Git
- Cały zestaw testów `pytest` i `vitest` działa w 100% bez klucza Gemini API, kamery, mikrofonu, Tesseracta i fizycznego wyświetlacza dzięki wstrzykiwanym mockom i syntetycznym testom sygnału/landmarks.

---

## 2. Instalacja środowiska

### Windows 11 (PowerShell / CMD)

```cmd
:: 1. Środowisko Python 3.13 dla backendu
py -3.13-64 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Pakiety Windows Control, Screen Vision i Playwright
backend\.venv\Scripts\python.exe -m pip install psutil pywin32 pycaw comtypes uiautomation mss pillow playwright
backend\.venv\Scripts\python.exe -m playwright install chromium

:: 3. Zależności frontendu (React + TypeScript + Vite)
npm.cmd --prefix apps\desktop ci
```

### Opcjonalne pakiety lokalnych sensorów CPU (0 MB VRAM)

```cmd
:: Mikrofon, rozpoznawanie mowy, Wake Word, OCR, gesty dłoni i czytanie dokumentów
backend\.venv\Scripts\python.exe -m pip install -e "backend[media]"
backend\.venv\Scripts\python.exe scripts\media_setup.py

:: Silnik OCR (program systemowy); język polski: plik pol.traineddata w folderze tessdata
winget install tesseract-ocr.tesseract

:: Próba na prawdziwym sprzęcie: głośnik, mikrofon, STT, silniki TTS, tryb uśpienia, Wake Word, klaśnięcie, OCR, model dłoni
:: (kamera tylko z flagą --camera, bez sieci z flagą --offline)
backend\.venv\Scripts\python.exe scripts\media_diagnostics.py
```

---

## 3. Uruchamianie aplikacji

### Tryb developerski (web UI + backend przez proxy)
```cmd
scripts\dev.cmd
```
Uruchamia:
- lokalny backend FastAPI **wyłącznie na `http://127.0.0.1:8765`** z jednorazowym losowym tokenem sesyjnym,
- serwer Vite pod adresem `http://127.0.0.1:5173`, gdzie proxy Node wstrzykuje `Authorization: Bearer <token>` po stronie serwera.

### Tryb natywny desktopowy (Tauri 2 · System Tray + Floating Orb + Kill-Switch)
```cmd
:: Zbuduj frontend przed uruchomieniem / sprawdzeniem Tauri
npm.cmd --prefix apps\desktop run build

:: Sprawdź kompilację powłoki Rust (w PowerShell dodaj .cargo\bin jeśli nie ma w PATH)
$env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml

:: Uruchom natywną aplikację desktopową
cargo run --manifest-path apps\desktop\src-tauri\Cargo.toml
```
Tauri 2 automatycznie uruchamia backend Pythona w tle bez okna konsoli (`CREATE_NO_WINDOW`), dodaje ikonę w zasobniku systemowym Windows, rejestruje globalny skrót `Ctrl+Alt+F9` i zatrzymuje backend przy wyborze *Zakończ AETHER* w zasobniku.

---

## 4. Konfiguracja Google Gemini API

1. Otwórz zakładkę **Settings → Gemini API**.
2. Wklej klucz API (przechowywany poza repozytorium i poza SQLite w systemowym `keyring` lub lokalnym pliku z ograniczonymi uprawnieniami `secrets.json`) i kliknij **Zapisz klucz**.
3. Kliknij **Testuj połączenie**, aby pobrać dostępne modele i wybrać aktywny model (domyślnie `gemini-3.5-flash-lite`).
4. Klucz można w dowolnym momencie usunąć przyciskiem **Usuń klucz**.

---

## 5. Uruchamianie testów i kontrola jakości

```cmd
:: Backend (Pytest — w tym Kill-Switch, Double Clap, AetherSpace / Hand Steering, Screen Vision R4, Plugin SDK)
backend\.venv\Scripts\python.exe -m pytest backend\tests -q

:: Frontend (TypeScript, Vitest, produkcyjny build Vite)
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test
npm.cmd --prefix apps\desktop run build

:: Natywna powłoka Rust / Tauri 2
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

---

## 6. Przegląd, czyszczenie danych i odinstalowanie

- **Pamięć, Playbooki i rozmowy:** zarządzalne bezpośrednio w zakładce **Settings** oraz przyciskiem **Wyczyść kontekst** w Assistant.
- **Klucz Gemini API:** przycisk **Usuń klucz** usuwa sekret z lokalnego magazynu.
- **Pełne usunięcie danych lokalnych:**
  1. Zamknij AETHER z zasobnika systemowego (*Zakończ AETHER*).
  2. Usuń katalog danych: `%LOCALAPPDATA%\AETHER` (Windows 11) lub `~/.local/share/AETHER` (Linux).
  3. Usuń ewentualny wpis z systemowego magazynu poświadczeń (`AETHER-Local-Assistant`).
  4. Jeśli włączony był Autostart z Windows, wyłącz go wcześniej w *Settings → Tryb natywny*.
