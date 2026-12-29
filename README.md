# AETHER 1.0

> **Natywny, osobisty asystent komputerowy dla Windows 11 — działający w tle jako pływająca „kropla szkła”, napędzany przez Google Gemini API, z w 100% lokalnym wykonaniem i systemem bezpieczeństwa R0–R4.**

**Status dokumentu:** główna specyfikacja produktu i punkt odniesienia dla implementacji (AETHER 1.0 — nowa architektura)  
**Platforma docelowa:** Windows 11 (natywna aplikacja desktopowa Tauri 2 + lokalny backend Python/FastAPI)

---

## 1. Wizja i cel

AETHER 1.0 to osobisty operator komputera inspirowany J.A.R.V.I.S.-em. Nie jest stroną internetową otwieraną w przeglądarce ani zwykłym chatbotem — to **lekka, natywna aplikacja Windows 11 działająca stale w tle (System Tray)**, która:

- żyje na pulpicie jako bezramkowy, przezroczysty **Floating Orb („kropla szkła”)** zawsze na wierzchu;
- reaguje na tekst, skrót klawiszowy, hasło wybudzające (**Wake Word**) oraz **podwójne klaśnięcie**;
- widzi ekran na żądanie (**Screen Vision**) i rozpoznaje gesty dłoni z kamery (**HoloDesk**);
- wykonuje realne, wieloetapowe zadania na komputerze (okna, audio, procesy, pliki, terminal, UI Automation, przeglądarka, Sandbox Pythona);
- uczy się nawyków użytkownika (Playbooki) i pozwala łatwo dopisywać własne wtyczki (**Plugin SDK**);
- chroni system lokalnym systemem uprawnień **R0–R4** oraz natychmiastowym **Kill-Switchem (`Ctrl+Alt+F9`)**.

---

## 2. Nadrzędne zasady architektury

| Zasada | Znaczenie |
|---|---|
| **Natywna aplikacja w tle** | AETHER działa jako aplikacja desktopowa **Tauri 2** (WebView2) z ikoną w zasobniku systemowym (System Tray). Zamknięcie okna minimalizuje program do tła, a backend Pythona startuje i zamyka się automatycznie bez widocznego okna terminala. |
| **Gemini-only (0 MB VRAM)** | Warstwa LLM korzysta wyłącznie z **Google Gemini API** (obsługa Free Tier, automatyczny retry/backoff na `HTTP 503`/`429`). Brak lokalnej Ollamy i brak obciążania karty graficznej. |
| **100% lokalne wykonanie i pamięć** | Wszystkie narzędzia, Sandbox `python -I`, baza SQLite, pamięć, Playbooki, walidacja AST oraz `PermissionManager` (R0–R4) działają wyłącznie lokalnie na `127.0.0.1`. |
| **Prywatność i maskowanie sekretów** | Każdy prompt przed wysłaniem do Gemini przechodzi obowiązkowe maskowanie sekretów (`redact_text`). Detekcja Wake Word, klaskania oraz gestów dłoni (MediaPipe/OpenCV) działa **wyłącznie lokalnie na CPU** — obraz z kamery i dźwięk przed wybudzeniem nigdy nie opuszczają komputera. |
| **Autonomia pod kontrolą** | Model AI proponuje plan i narzędzia, ale **nigdy nie decyduje o uprawnieniach**. Politykę R0–R4 egzekwuje lokalny `PermissionManager`, a globalny skrót `Ctrl+Alt+F9` natychmiast zatrzymuje każde działanie. |
| **Skalowalność bez edycji rdzenia** | Dynamiczny filtr Top-K (`tool_retriever.py`, BM25-lite) automatycznie indeksuje wszystkie narzędzia i nowe wtyczki z `ToolRegistry` bez hardcodowania nazw w routerze. |

---

## 3. Główne funkcje AETHER 1.0

### 3.1. Interfejs desktopowy: Floating Orb i UX
- **Floating Orb („drop of glass”):** bezramkowe, przezroczyste, przeciągalne okno *always-on-top* z animacją reagującą na rzeczywiste stany: `sleeping`, `idle`, `listening`, `thinking`, `executing`, `speaking`, `awaiting_approval`, `error`.
- **Jeden główny kafelek zadania:** wysuwa się z Orba podczas pracy, pokazując aktualny krok, postęp, podgląd kodu/akcji, przycisk zgody oraz przycisk zatrzymania.
- **Rozwinięty widok (na żądanie):** trzy zakładki — **Assistant** (czat i polecenia), **Activity** (historia zadań i logi) oraz **Settings** (klucz Gemini API, wybór modelu, głos, wake word, kamera/HoloDesk, Playbooki, wtyczki, autostart).
- **Clipboard Quick Actions:** po skopiowaniu tekstu w dowolnym programie przy kursorze pojawia się dyskretny mikro-pasek (*Popraw*, *Skróć*, *Przetłumacz*, *Wyjaśnij*). Tekst nie jest wysyłany do API, dopóki użytkownik nie kliknie wybranej akcji.
- **System Tray i Autostart:** ikona w zasobniku Windows z szybkim menu (*Pokaż/Ukryj Orba*, *Pauza nasłuchu*, *Ustawienia*, *Zakończ*) oraz opcjonalny autostart z systemem.

### 3.2. Aktywacja głosowa: Wake Word, Klaskanie i Conversation Mode
- **Wake Word (lokalny):** opcjonalne nasłuchiwanie hasła wybudzającego (np. *„Wake up Aether”* / *„Hey Aether”*) przez lekki, lokalny silnik (np. `openWakeWord`, <2% CPU, 0 MB VRAM).
- **Podwójne klaśnięcie (Double Clap):** lokalny detektor dwóch krótkich impulsów akustycznych z mikrofonu wybudzający Orba do trybu nasłuchiwania.
- **Push-to-Talk i Conversation Mode:** aktywacja kliknięciem Orba lub skrótem klawiszowym; po odpowiedzi AETHER nasłuchuje dalej w ramach sesji aż do jej zakończenia.
- **Prywatność:** przed wybudzeniem audio jest przetwarzane wyłącznie lokalnie w pamięci RAM (brak nagrywania na dysk, brak wysyłki do chmury). W Ustawieniach można całkowicie wyłączyć mikrofon, Wake Word lub detektor klaśnięć.

### 3.3. Oczy: HoloDesk (Kamera + Gesty) i Screen Vision
- **HoloDesk (sterowanie gestami dłoni):** opcjonalny tryb wykorzystujący lokalną kamerę (USB lub telefon jako kamera) oraz **MediaPipe Hands + OpenCV** na CPU. Rozpoznaje gesty dłoni, np.:
  - *Otwarta dłoń (stop)* — natychmiastowe zatrzymanie/pauza;
  - *Uszczypnięcie (pinch)* — aktywacja / zatwierdzenie / przesuwanie Orba;
  - *Przesunięcie dłonią (swipe)* — przełączanie okien lub ukrycie/pokazanie HUD-a;
  - *Kciuk w górę / w dół* — szybkie zatwierdzenie lub odrzucenie zgody (dla R2; R3 zawsze wymaga kliknięcia).
- **Screen Vision (pokazywanie ekranu):** przechwytywanie ekranu lub aktywnego okna na żądanie (*„Co mam teraz na ekranie?”*, *„Wyjaśnij ten błąd”*) przez `mss` i analiza w **Gemini Vision** (z twardą blokadą R4 dla okien Incognito, bankowości i menedżerów haseł).

### 3.4. Sterowanie komputerem i narzędzia (Rdzeń lokalny)
- **Deep Windows Control:** zarządzanie oknami (`windows.windows`), mikser audio per-aplikacja (`windows.audio`), lista i zamykanie procesów z blokadą R4 (`windows.processes`), schowek z maskowaniem (`windows.clipboard`), diagnostyka sieci/GPU (`windows.net_gpu_diag`), uruchamianie aplikacji (`windows.launch_app`).
- **Windows UI Automation (`windows.ui_automation`):** odczyt drzewa dostępności (`R2`), kontrolowane kliknięcia i wpisywanie (`R3`), dopasowanie po procesie i aliasach PL/EN (`Notatnik` ↔ `Notepad`), blokada R4 dla okien wrażliwych.
- **Ephemeral Python Sandbox (`sandbox.run_ephemeral_script`):** walidacja AST + izolowany podproces `python -I` bez sieci, limit czasu i wyjścia, podgląd kodu przed uruchomieniem.
- **Lokalny Agent Przeglądarkowy (`browser.agent`):** izolowany, czysty profil Playwright z ochroną SSRF (`R4`).
- **Pliki, Terminal i Git:** kontrolowany odczyt/zapis plików w workspace, allowlista poleceń terminala i szybki status Git.

### 3.5. Pamięć Proceduralna i System Wtyczek (Plugin SDK)
- **Playbooki (SQLite):** zapamiętywanie stałych reguł i procedur użytkownika (`memory.save_playbook`, `list`, `delete`) z blokadą zapisu sekretów.
- **Plugin SDK (łatwe dopisywanie wtyczek):** każda wtyczka to jeden folder w `plugins/<nazwa>/` zawierający prosty plik `manifest.json` (wersja 1.0, poziom ryzyka, uprawnienia) oraz `plugin.py`. Nowe wtyczki są wykrywane automatycznie przez `ToolRegistry` i dynamiczny filtr Top-K bez modyfikacji kodu rdzenia.
- **Samonaprawiająca się Fabryka Pluginów (`plugins.create_skill`):** generowanie kodu wtyczki i testów `pytest` przez Gemini, walidacja AST, izolowane testy `python -I` (do 3 prób samonaprawy) i instalacja w stanie wyłączonym (`enabled=false`) do ręcznej akceptacji użytkownika.

---

## 4. Bezpieczeństwo, poziomy ryzyka R0–R4 i Kill-Switch

| Poziom | Zakres | Zasada zgody |
|---|---|---|
| **R0 — Odczyt** | Status, system info, odczyt dozwolonych plików, lista procesów. | Automatycznie. |
| **R1 — Niskie ryzyko** | Uruchomienie aplikacji, głośność, okna, zapis Playbooka. | Automatycznie w granicach narzędzia. |
| **R2 — Średnie ryzyko** | Zapis pliku, Sandbox (odczyt), Browser (odczyt), UI Auto (odczyt), Screen Vision. | Wymaga potwierdzenia użytkownika (lub aktywnej, ograniczonej czasowo sesji zaufanej). |
| **R3 — Wysokie ryzyko** | Sandbox (zapis), UI Auto (klikanie/wpisywanie), instalacja/usuwanie, wysyłanie danych. | Zawsze osobne, wyraźne potwierdzenie. |
| **R4 — Krytyczne** | Procesy krytyczne (`explorer.exe`, `csrss.exe`), SSRF (`127.0.0.1`), okna Incognito/hasła, eskalacja uprawnień. | **Twarda blokada** — niedostępne. |

- **Globalny Kill-Switch (`Ctrl+Alt+F9`):** działa z poziomu każdego programu w Windows 11. Natychmiast przerywa aktywne zadanie, zabija podproces Sandboxa/Playwrighta, wyłącza aktywną sesję głosową/HoloDesk i przywraca stan `idle`.
- **Izolacja sieciowa:** lokalny backend FastAPI nasłuchuje wyłącznie na `127.0.0.1` z tokenem sesyjnym.

---

## 5. Architektura i stos technologiczny

- **Desktop Runtime:** **Tauri 2** (Rust) — natywne okno, przezroczysty Floating Orb (*always-on-top*), System Tray, globalne skróty (`Ctrl+Alt+F9`), automatyczne zarządzanie cyklem życia backendu Pythona.
- **Frontend UI:** React + TypeScript + Vite + Tailwind CSS + Framer Motion.
- **Local Backend:** Python 3.12+ + FastAPI (`127.0.0.1`) + SQLite + Pydantic.
- **AI Engine:** wyłącznie **Google Gemini API** (tekst, JSON tool-calling, Vision) z retry/backoff (`503`/`429`) i obowiązkowym `redact_text`.
- **Lokalne sensory (CPU, 0 MB VRAM):** `openWakeWord` + detektor klaśnięć (`sounddevice`), `MediaPipe Hands` + `OpenCV` (HoloDesk), `mss` (Screen Vision).
- **Testy:** Pytest (backend), Vitest + `tsc --noEmit` + `vite build` (frontend), `cargo check` (Tauri).

---

## 6. Zasady pracy dla agenta Antigravity

1. **Źródło prawdy:** Niniejszy plik `README.md` jest aktualną specyfikacją **AETHER 1.0**.
2. **Gałęzie i PR:** Wszystkie zmiany wprowadzaj na dedykowanych gałęziach roboczych (nigdy bezpośrednio na `main`).
3. **Brak pozornej funkcjonalności:** Nie oznaczaj funkcji jako gotowej, jeśli nie ma realnej implementacji i testów. Dla modułów zależnych od sprzętu (kamera, mikrofon, Win32) dostarczaj działające adaptery Windows 11 oraz czyste fallbacki/mocki do testów automatycznych (CI/Linux).
4. **Bezpieczeństwo ponad wszystko:** Nie omijaj `ToolRegistry`, `PermissionManager` (R0–R4) ani `redact_text`. Nie zapisuj sekretów w kodzie ani logach.
5. **Weryfikacja:** Po każdym etapie uruchamiaj pełny zestaw testów (`pytest`, `tsc --noEmit`, `vitest`, `vite build`, skan sekretów) i raportuj dokładne wyniki.