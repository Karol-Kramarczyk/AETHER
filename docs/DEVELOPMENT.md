# AETHER — Przewodnik instalacji, uruchamiania i rozwoju (`DEVELOPMENT.md`)

Dokument opisuje konfigurację środowiska developerskiego, uruchamianie testów oraz bezpieczne usuwanie danych lokalnych dla projektu **AETHER 1.0**.

---

## 1. Wymagania sprzętowe i systemowe

### Środowisko docelowe (Windows 11)
- **System:** Windows 11 Pro (64-bit)
- **Python:** **Python 3.13 (64-bit)** w dedykowanym środowisku `backend\.venv` (nie modyfikuj innych wersji Pythona w systemie)
- **Node.js:** Node.js 22+ oraz `npm.cmd` (na Windows przy `ExecutionPolicy: Restricted` używaj `npm.cmd` oraz skryptów `.cmd`/`.bat` zamiast `.ps1`)
- **Git:** Git for Windows
- **Opcjonalny lokalny AI runtime:** [Ollama](https://ollama.com) z lekkim modelem dopasowanym do 4 GB VRAM (GTX 1650 SUPER), np.:
  - `ollama pull qwen2.5:1.5b` (~1,0 GB, licencja Apache-2.0)
  - `ollama pull qwen2.5:3b` (~1,9 GB, Qwen Research License — użycie niekomercyjne)

### Środowisko Linux / CI (testy automatyczne bez sprzętu Windows)
- Python 3.12+ (zalecany 3.13), Node.js 22+, Git
- Testy backendu i frontendu działają w pełni bez lokalnej Ollamy, mikrofonu, głośników i ekranu (z użyciem deterministycznych mocków i bezpiecznych fallbacków).

---

## 2. Instalacja środowiska

### Windows 11 (PowerShell / CMD)

```cmd
:: 1. Środowisko Python 3.13 dla backendu
py -3.13 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Zależności frontendu (React + TypeScript + Vite)
npm.cmd --prefix apps\desktop ci
```

### Linux / Cloud / CI

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip
backend/.venv/bin/pip install --ignore-requires-python -e "backend[dev]"
npm --prefix apps/desktop ci
```

---

## 3. Uruchamianie aplikacji

### Windows 11 (zalecane)

```cmd
scripts\dev.cmd
```

Skrypt uruchamia:
- lokalny backend FastAPI **wyłącznie na `http://127.0.0.1:8765`** z jednorazowym, losowym tokenem sesyjnym,
- serwer developerski UI (Vite) pod adresem `http://127.0.0.1:5173`, gdzie proxy Node/Vite wstrzykuje token sesyjny wyłącznie po stronie serwera (nigdy w przeglądarce ani `localStorage`).

---

## 4. Konfiguracja AI (Local-first + opcjonalna chmura)

### Domyślny tryb lokalny (Ollama — bez płatnych API)
1. Zainstaluj i uruchom lokalnie `ollama`.
2. Pobierz lekki model, np. `ollama pull qwen2.5:1.5b`.
3. W zakładce **Settings** w AETHER wybierz model lokalny. Brak Ollamy nie blokuje startu rdzenia aplikacji ani planera deterministycznego.

### Opcjonalny provider chmurowy (Google AI Studio / Gemini API)
- Domyślnie **wyłączony** (`cloud_enabled=False`, `active_provider="ollama"`).
- Aby włączyć: przejdź do **Settings → Opcjonalny provider chmurowy (Google AI Studio / Gemini)**, włącz przełącznik, wklej klucz API (przechowywany poza repozytorium i poza SQLite w systemowym `keyring` lub pliku `0o600` w katalogu danych użytkownika), kliknij **Testuj połączenie**, a następnie przełącz aktywnego providera na `Chmura (Google Gemini)`.
- W dowolnym momencie możesz wrócić do `Lokalny (Ollama)` lub usunąć klucz przyciskiem **Usuń klucz**.

---

## 5. Opcjonalne pakiety dla Voice Engine i Vision

Rdzeń AETHER działa bez dodatkowych zależności ciężkich. Aby włączyć lokalny sprzęt na Windows 11:
- **Voice Engine (Etap 8):** opcjonalnie `sounddevice` (wejście/wyjście audio), `faster-whisper` (lokalny STT), `piper` / `pyttsx3` (lokalny TTS). Gdy brak lokalnych silników, dostępny jest bezpieczny fallback UI (Web Speech API podczas jawnej sesji push-to-talk).
- **Vision (Etap 9):** opcjonalnie `mss` lub `Pillow` (jednorazowy zrzut ekranu na żądanie) oraz `pytesseract` + Tesseract OCR lub `easyocr`. W środowisku bez ekranu działa analiza ręcznie przesłanych obrazów PNG/JPEG.

---

## 6. Uruchamianie testów i kontrola jakości

### Windows 11 (`ExecutionPolicy: Restricted`)
```cmd
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test
npm.cmd --prefix apps\desktop run build
```

### Linux / CI
```bash
backend/.venv/bin/python -m pytest backend/tests -v
npm --prefix apps/desktop run typecheck
npm --prefix apps/desktop test
npm --prefix apps/desktop run build
```

---

## 7. Przegląd, czyszczenie danych i odinstalowanie

### Przegląd i usuwanie danych w aplikacji
- **Pamięć i historia zadań:** w zakładce **Settings → Pamięć** można przeglądać, edytować, usuwać pojedyncze wpisy oraz wyczyścić wybraną kategorię pamięci (`user`, `project`, `system`).
- **Rozmowy:** przycisk **Wyczyść kontekst** w widoku Assistant usuwa bieżącą historię rozmowy z SQLite.
- **Klucz API chmury:** przycisk **Usuń klucz** usuwa klucz z magazynu sekretów i natychmiast wraca do lokalnej Ollamy.
- **Pluginy:** przycisk **Cofnij akceptację** wyłącza plugin, usuwa jego narzędzia z `ToolRegistry` i czyści stan akceptacji.

### Pełne usunięcie danych lokalnych i odinstalowanie
1. Zamknij działającą aplikację AETHER (skrypt `scripts\dev.cmd` / procesy backendu i UI).
2. Usuń katalog danych aplikacji (baza SQLite `aether.db`, notatki robocze `workspace_notes`, `workspace` oraz magazyn sekretów `secrets/`):
   - **Windows 11:** `%LOCALAPPDATA%\AETHER`
   - **Linux:** `~/.local/share/AETHER`
3. Jeśli używałeś systemowego magazynu poświadczeń (`keyring`), usuń wpis usługi `AETHER-Local-Assistant`.
4. Usuń katalog repozytorium z dysku (opcjonalnie usuń także pobrane modele poleceniem `ollama rm <model>`, jeśli nie używasz ich w innych projektach).
