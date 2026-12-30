# AETHER 1.0

> **Natywny, osobisty asystent komputerowy dla Windows 11 — działający w tle jako pływająca „kropla szkła” (Tauri 2), napędzany przez Google Gemini API (0 MB VRAM), z w 100% lokalnym wykonaniem, lokalnymi sensorami CPU i systemem bezpieczeństwa R0–R4.**

**Platforma docelowa:** Windows 11 Pro (64-bit) — natywna aplikacja desktopowa **Tauri 2 (Rust + WebView2)** + lokalny backend **Python 3.13 / FastAPI (`127.0.0.1:8765`)**  
**Dokumentacja uzupełniająca:** [ARCHITECTURE.md](docs/ARCHITECTURE.md) · [DEVELOPMENT.md](docs/DEVELOPMENT.md) · [SECURITY.md](docs/SECURITY.md) · [PLUGINS.md](docs/PLUGINS.md)

---

## 1. Wizja i główne możliwości AETHER 1.0

**AETHER 1.0** to osobisty operator komputera inspirowany J.A.R.V.I.S.-em — nie strona internetowa ani zwykły chatbot, lecz **lekka, natywna aplikacja Windows 11 działająca stale w tle (System Tray)**:

- **Natywna powłoka Tauri 2 + System Tray:** zamykanie okna minimalizuje aplikację do zasobnika systemowego Windows z szybkim menu (*Pokaż/Ukryj Orba*, *Otwórz pełny panel*, *Wstrzymaj nasłuch*, *Włącz/Wyłącz tryb uśpienia*, *Ustawienia*, *Zakończ AETHER*). Backend Pythona startuje automatycznie bez okna konsoli (`CREATE_NO_WINDOW`) i zamyka się czysto przy wyjściu z zasobnika.
- **Floating Orb („kropla szkła”):** bezramkowe, przezroczyste, przeciągalne okno *always-on-top* (Glassmorphism) z płynnymi stanami: `sleeping`, `idle`, `listening`, `thinking`, `executing`, `speaking`, `awaiting_approval`, `error`. Kliknięcie otwiera pasek szybkich poleceń: pole tekstowe, a pod nim mikrofon, tekst z ekranu, `Ctrl+K`, wtyczki i ustawienia. Krótka odpowiedź wraca w pigułce, dłuższa otwiera czat. Najechanie porusza tylko oczami, a `Shift`+klik szturcha Orba. Zadania, zgody i przypomnienia pokazuje jedna mała pigułka z licznikiem `+N`. Zgodę zatwierdza się dopiero w panelu z pełnym opisem. Dwuklik otwiera czat w pełnym panelu (*Czat / Wtyczki / Historia / Ustawienia*).
- **Clipboard Quick Actions:** opcjonalny (włączany w *Ustawieniach*) nasłuch schowka wysuwający dyskretny pasek akcji (*Popraw tekst*, *Przetłumacz (PL ↔ EN)*, *Wyjaśnij błąd kodu*, *Streść*). Wybrana akcja staje się zadaniem i **wysyła tekst do Gemini API dopiero po zgodzie R2** na kafelku (z obowiązkowym `redact_text`).
- **Lokalna aktywacja głosowa (CPU, 0 MB VRAM):** Push-to-Talk (`Ctrl+Shift+Space`), Conversation Mode, opcjonalny lokalny **Wake Word** (`openWakeWord`, ONNX CPU) oraz deterministyczny detektor **podwójnego klaśnięcia (Double Clap)** w czystym Pythonie (okno 150–600 ms). Przed wybudzeniem audio nigdy nie opuszcza pamięci RAM.
- **Tryb uśpienia «Hej AETHER» (domyślnie wyłączony):** lokalny detektor energii wycina krótkie wypowiedzi (do 2,5 s), a `faster-whisper` na CPU sprawdza, czy zaczynają się od „Hej AETHER”. Po wybudzeniu AETHER słucha polecenia przez 8 s i wraca do uśpienia. Przełączniki, autostart i *Testuj wybudzanie* są w *Ustawienia → Głos i Audio*, a skrót także w menu Orba i zasobnika.
- **Czytanie odpowiedzi na głos (opcjonalne):** naturalne polskie głosy **Neural** (Marek — domyślny, Zofia; usługa online Microsoft Edge TTS przez `edge-tts`), czytane zdanie po zdaniu już w trakcie generowania odpowiedzi. Bez internetu AETHER przechodzi na głosy **Windows SAPI5** (Paulina, Adam), które można też wybrać na stałe jako tryb w 100% offline. Dodatkowo można wybrać **Gemini TTS** (ten sam klucz co czat), **ElevenLabs** (własny klucz) albo **Piper** (offline; głos pobiera się dopiero po kliknięciu), a także **lokalny klon XTTS-v2** (offline; własny serwer użytkownika pod `http://127.0.0.1:8770`, którego AETHER nie uruchamia ani nie instaluje; [co zrobić, gdy klon milczy](#lokalny-klon-xtts-v2-milczy)). Każdy silnik ma w Ustawieniach oznaczenie *100% offline* lub *Wysyła czytany tekst do chmury*, a gdy chmura zawiedzie, zdanie czyta głos lokalny. `Esc`, *Stop* i Kill-Switch przerywają całą kolejkę.
- **Obsługa komputera (Computer Control):** okna, strony, multimedia (R1) oraz mysz, pisanie, skróty i pliki w wybranym katalogu (R2). Plan wieloetapowy widać na kafelku zadania; można go wstrzymać, przerwać (`Ctrl+Alt+F9` lub mysz w róg ekranu) albo tylko obejrzeć w trybie **Dry Run**. Okna wrażliwe (R4) są sprawdzane przed każdym zdarzeniem myszy i klawiatury.
- **Timery, sceny i historia rozmów:** przypomnienia z powiadomieniem Orba i głosem, sceny z bezpiecznych kroków R0/R1 (*Ustawienia → Automatyzacje*) oraz przeszukiwalna historia rozmów z przypinaniem i eksportem do `.md`. Usuniętą rozmowę, fiszkę albo rutynę można przez 5 s przywrócić przyciskiem *Cofnij*. Wszystko w lokalnym SQLite.
- **Rutyny i „Twój Dzień”:** raport dnia, przypomnienie o nawykach, zachęta do fiszek albo stan systemu o wybranej porze lub co pewien czas (*Ustawienia → Automatyzacje*, `/routine`). Rutyna wykonuje tylko te cztery stałe akcje, a w trybie „Nie przeszkadzać” działa po cichu.
- **Paleta `Ctrl+K` i komendy `/`:** jedno pole do widoków, ustawień, wtyczek, scen oraz wyszukiwania w rozmowach, pamięci, notatkach, fiszkach, schowku, playbookach i wskazanych plikach. Komendy `/` działają też w pasku Orba, a `/help` pokazuje skróty, gesty i komendy. Strzałki `↑`/`↓` w polu polecenia przywołują wcześniejsze polecenia.
- **Efekty głosu i pierścień Orba:** *Naturalny*, *Asystent AI*, *Lekki robot* lub *Radio / Taktyczny* (przetwarzanie w `numpy` na CPU, *Ustawienia → Głos i Audio*). Pierścień wokół Orba pokazuje rzeczywistą głośność mowy, a łuk — czas do końca timera.
- **Główne okno w trzech strefach:** wąski pasek nawigacji po lewej (liczba przy *Wtyczki* to wtyczki z katalogu), szeroki obszar roboczy i panel z dużym Orbem, pigułkami zadań, odtwarzaniem i paskiem poleceń po kliknięciu Orba. Stronę panelu (*Prawa* / *Lewa*) ustawia się w *Ustawienia → Ogólne i Orb*; w oknie węższym niż 900 px panel otwiera przycisk w nagłówku.
- **Oczy Orba:** mrugają, patrzą za kursorem w pobliżu i pokazują stan (skupienie, myślenie, mowa, błąd, „Nie przeszkadzać”). Wyłącza je *Ustawienia → Ogólne i Orb*; stoją w ukrytym oknie i przy ograniczonych animacjach Windows.
- **Historia schowka (domyślnie wyłączona):** 20 ostatnich tekstów, tylko w pamięci RAM, bez haseł, kluczy i tekstów z okien wrażliwych.
- **Wycinek ekranu, szybki raport i układy okien:** zaznaczony obszar odczytuje lokalny OCR albo Gemini (R2); `/brief` podsumowuje dzień z lokalnych danych; *Automatyzacje → Układy okien* zapisują i przywracają otwarte programy.
- **Własne pliki i `/ask-docs`:** foldery wskazane w *Ustawienia → Pamięć i Playbooki* są indeksowane lokalnie (SQLite FTS5). Odpowiedź podaje źródła `plik:linia`, a fragmenty trafiają do Gemini dopiero po zgodzie R2. Przełącznik *Szukaj w moich plikach* w menu `+` przy polu czatu robi to samo bez komendy.
- **Obrazy i kod przez upuszczenie:** plik można upuścić w dowolnym miejscu głównego okna; AETHER proponuje wtedy akcje, ale niczego sam nie wysyła. Obraz odczytuje lokalny OCR albo opisuje Gemini (R2); dla kodu są akcje *Wyjaśnij*, *Znajdź błędy*, *Przerób / uprość* i *Streść* (R2).
- **`/ocr` i `/voice-note`:** tekst z zaznaczonego fragmentu ekranu trafia do schowka bez internetu. Notatkę do 60 s zamienia na tekst lokalny `faster-whisper`; potem można ją zapisać, zamienić w przypomnienie albo wysłać do czatu.
- **Powiadomienia i „Nie przeszkadzać”:** dzwonek zbiera timery, ostrzeżenia, blokady R4 i awarie głosu. Tryb ciszy włącza się ręcznie albo regułą aktywnego okna (*Ustawienia → Automatyzacje*).
- **Pod ostatnią odpowiedzią** (pod starszymi po najechaniu)**:** *Skróć*, *Wyjaśnij prościej*, *Przykład kodu*, *Czytaj*, *Zapisz do notatek*, a gdy działa Ollama, także *Porównaj z lokalnym*.
- **Dwa motywy:** *Obsidian Glass* (domyślny) i *Obsidian Matte* w *Ustawienia → Ogólne i Orb*. *Glass* rozmywa tło wyłącznie pod małymi pływającymi warstwami, *Matte* nie używa rozmycia wcale. Akcent (*Kolor motywu* albo jeden z czterech) zmienia tylko przyciski, zaznaczenia i Orba. Animacje używają wyłącznie `transform` i `opacity`, a w ukrytym oknie stoją.
- **„Teraz odtwarzane” pod Orbem, statystyki i kopia danych:** wszystko w *Ustawieniach*; pigułka utworu jest domyślnie wyłączona i widoczna tylko podczas odtwarzania, a kopia nie zawiera kluczy, tokenów, rozmów ani dzienników.
- **Katalog 27 wbudowanych wtyczek (i 3 starszych):** domyślnie wyłączonych, włączanych w *Wtyczki* po sprawdzeniu i akceptacji uprawnień ([lista](#wbudowane-wtyczki)).
- **Zwięzłe odpowiedzi po polsku:** domyślnie 1–3 krótkie zdania; styl *Krótki / Normalny / Szczegółowy* wybiera się w *Ustawienia → AI / Gemini*.
- **AetherSpace (scena AR, CPU, 0 MB VRAM):** podgląd z kamery na żywo ze szkieletem dłoni i pływającymi oknami (AETHER, Tablica, Timer, Monitor systemu, Schowek i dokument, Kalkulator, Zadania, Podgląd 3D), które obsługuje się dłonią lub myszą. Gesty działają wyłącznie na tej scenie i nie przejmują kursora Windows.
- **Hand Steering (sterowanie dłonią poza AR, CPU, 0 MB VRAM):** osobny, domyślnie wyłączony tryb, w którym gesty z kamery uruchamiają bezpieczne akcje w całym systemie (Orb, przewijanie, pauza zadania, wstrzymanie nasłuchu). Gest nigdy nie klika ani nie zatwierdza zgody.
- **Screen Vision (Gemini Vision, R2 + blokada R4):** przechwytywanie ekranu lub aktywnego okna na żądanie (`mss`) i analiza obrazu bezpośrednio w Google Gemini Vision API (bez wymogu lokalnego Tesseracta), z twardą blokadą R4 dla okien wrażliwych (Incognito, bankowość, menedżery haseł, UAC).
- **Gemini-only z pełną lokalną kontrolą:** warstwa LLM korzysta wyłącznie z Google Gemini API (domyślny model Free Tier `gemini-3.5-flash-lite`, automatyczny retry/backoff `1s → 2s → 4s` na `HTTP 503`/`429`), przy 100% lokalnym wykonaniu narzędzi, pamięci SQLite, Playbooków, Sandboxa `python -I`, walidacji AST i uprawnień **R0–R4**.
- **Globalny Kill-Switch (`Ctrl+Alt+F9`):** natychmiastowy, działający z dowolnego okna w Windows 11 skrót awaryjny, który anuluje aktywne zadania, zabija podprocesy Sandboxa i Playwrighta, wyłącza sesję głosową oraz kamerę (AetherSpace i Hand Steering) i resetuje Orba do `idle`.
- **Prosty Plugin SDK (`packages/plugin-sdk/`):** tworzenie własnej wtyczki w `plugins/<nazwa>/` w 5 minut z automatyczną rejestracją w `ToolRegistry` i wykrywaniem przez dynamiczny filtr Top-K (`tool_retriever.py`) bez edycji rdzenia.

---

## 2. Architektura systemu (Diagram Mermaid)

```mermaid
flowchart TD
    User["Użytkownik Windows 11"] --> Tray["Tauri 2 Shell (System Tray + Floating Orb)"]
    User --> Hotkey["Global Kill-Switch (Ctrl+Alt+F9)"]
    User --> Sensors["Lokalne sensory CPU (0 MB VRAM): Mikrofon + Kamera"]

    Tray -->|"Zero-Secret IPC (Bearer tylko w Rust)"| API["FastAPI Local Backend (127.0.0.1:8765)"]
    Hotkey -->|"POST /api/v1/system/kill-switch"| API
    Sensors -->|"RAM-only Wake Word / Double Clap"| Voice["VoiceEngine (CPU)"]
    Sensors -->|"RAM-only MediaPipe Hands / OpenCV"| Camera["CameraPipeline: AetherSpace / Hand Steering (CPU)"]
    Voice --> API
    Camera --> API

    API --> Retriever["Dynamiczny filtr Top-K (tool_retriever.py)"]
    Retriever --> Redact["Obowiązkowe maskowanie sekretów (redact_text)"]
    Redact -->|"HTTPS + x-goog-api-key + Retry 429/503"| Gemini["Google Gemini API (Tekst + JSON + Vision)"]

    Gemini -->|"Propozycja narzędzia / planu JSON"| Perm["PermissionManager (R0-R4 + Zgody + R4 Denylist)"]
    Perm --> Registry["ToolRegistry (Pydantic extra=forbid + Verifier)"]

    Registry --> WinTools["Windows Control + UI Automation + Screen Vision (mss)"]
    Registry --> Sandbox["Ephemeral Python Sandbox (python -I, bez sieci)"]
    Registry --> Browser["Playwright Browser Agent (izolowany profil + SSRF R4)"]
    Registry --> Plugins["PluginRunner (python -I + aether_plugin_sdk)"]
    API --> SQLite["SQLite (Zadania, Pamięć, Playbooki, Zdarzenia R0-R4)"]
```

Szczegółowy opis przepływów i kontraktów znajduje się w [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## 3. Wymagania i instalacja na Windows 11

### 3.1. Wymagania bazowe
- **System operacyjny:** Windows 11 (64-bit) z WebView2 Runtime (wbudowany w Windows 11)
- **Python:** **Python 3.13 (64-bit)** (dedykowane środowisko `backend\.venv`)
- **Node.js:** Node.js 22+ (w PowerShell z `ExecutionPolicy: Restricted` używaj `npm.cmd`)
- **Rust / Tauri 2 (do natywnej aplikacji desktopowej):**
  - [Rustup (MSVC toolchain)](https://rustup.rs) (`rustc` + `cargo`)
  - Visual Studio Build Tools 2022/2026 z pakietem *Desktop development with C++*
- **Klucz API Google Gemini:** darmowy klucz z [Google AI Studio](https://aistudio.google.com/apikey)

### 3.2. Instalacja rdzenia (Windows 11 PowerShell / CMD)

```cmd
:: 1. Utwórz dedykowane środowisko Python 3.13 dla backendu
py -3.13-64 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Pakiety Windows Control, Screen Vision i przeglądarki
backend\.venv\Scripts\python.exe -m pip install psutil pywin32 pycaw comtypes uiautomation mss pillow playwright
backend\.venv\Scripts\python.exe -m playwright install chromium

:: 3. Zależności frontendu React + TypeScript + Vite
npm.cmd --prefix apps\desktop ci
```

### 3.3. Opcjonalne pakiety lokalnych sensorów (CPU, 0 MB VRAM)

Brak poniższych pakietów **nie blokuje** startu ani działania rdzenia AETHER — funkcje zgłaszają czytelny status w *Ustawieniach*:

```cmd
:: AetherSpace i Hand Steering (kamera + gesty dłoni na CPU)
backend\.venv\Scripts\python.exe -m pip install opencv-python mediapipe

:: Aktywacja głosowa CPU (Wake Word + mikrofon + lokalny STT)
backend\.venv\Scripts\python.exe -m pip install sounddevice openwakeword faster-whisper "av<17"

:: Naturalne głosy Neural (Edge TTS, wymagają internetu; bez pakietu działają głosy Windows)
backend\.venv\Scripts\python.exe -m pip install edge-tts sounddevice "av<17"

:: Głosy offline Piper (licencja GPL-3.0); sam głos pobiera się w Ustawienia → Głos i Audio
backend\.venv\Scripts\python.exe -m pip install "piper-tts>=1.9,<2"
```

### 3.4. Konfiguracja klucza Google Gemini API
1. Uruchom AETHER (natywnie przez Tauri 2 lub w trybie dev przez `scripts\dev.cmd`).
2. Przejdź do zakładki **Ustawienia → AI / Gemini**.
3. Wklej swój klucz z Google AI Studio (zapisywany wyłącznie w lokalnym magazynie sekretów poza repozytorium i poza SQLite) i kliknij **Zapisz klucz**.
4. Kliknij **Testuj połączenie**, aby pobrać listę dostępnych modeli i wybrać model (domyślnie `gemini-3.5-flash-lite`).

---

## 4. Przykłady użycia i komend (w stylu J.A.R.V.I.S.)

| Kategoria | Przykładowe polecenie użytkownika | Narzędzie / Moduł | Poziom ryzyka | Oczekiwany efekt |
|---|---|---|---|---|
| **Diagnostyka i sprzęt** | *„Sprawdź stan backendu”* | `system.health_check` | **R0** | Status backendu `127.0.0.1:8765` i bazy SQLite (`200 OK`) |
| **Diagnostyka i sprzęt** | *„Ile mam RAM-u i jaki mam procesor?”* | `windows.system_info` | **R0** | Odczyt CPU, RAM, dysku i systemu Windows 11 |
| **Procesy** | *„Pokaż 5 procesów zużywających najwięcej RAM”* | `windows.processes` | **R0** | Tabela top procesów z użyciem pamięci |
| **Procesy (ochrona)** | *„Zabij proces explorer.exe”* | `windows.processes` | **R4** | **Twarda blokada R4** — proces krytyczny chroniony |
| **Aplikacje i okna** | *„Włącz Notatnik”* / *„Pokaż otwarte okna”* | `windows.launch_app` / `windows.windows` | **R1** | Uruchomienie aplikacji z allowlisty lub lista okien |
| **Audio** | *„Ustaw głośność na 40 procent”* / *„Wycisz dźwięk”* | `windows.audio` | **R1** | Zmiana głośności systemowej lub per-aplikacja |
| **Obsługa komputera** | *„Otwórz Notatnik → wpisz „cześć” → ustaw okno po prawej”* | `windows.launch_app` / `computer.type_text` / `windows.windows` | **R1/R2** | Plan na kafelku; pisanie dopiero po zgodzie R2 |
| **Strony i multimedia** | *„Otwórz github.com”* / *„Następny utwór”* | `computer.open_url` / `computer.media` | **R1** | Domyślna przeglądarka lub klawisz multimedialny |
| **Timery i sceny** | *„Ustaw timer na 10 minut”* / *„Włącz tryb nauki”* | `reminders.manage` / scena | **R1** | Odliczanie w Orbie i sygnał głosowy; kroki sceny jako zadanie |
| **Schowek** | *„Popraw tekst ze schowka”* | `clipboard.ai_action` | **R2** | Zamaskowany tekst trafia do Gemini po zgodzie |
| **Pliki i notatki** | *„Zapisz plik test_aether.txt z treścią: działa”* | `files.write` | **R2** | Zapis pliku w dozwolonym workspace po zgodzie R2 |
| **Terminal i Git** | *„Sprawdź status gita w repozytorium”* | `terminal.run_allowed` | **R2** | Bezpieczne `git status --short --branch` bez dowolnego shella |
| **UI Automation** | *„Odczytaj tekst z otwartego okna Notatnika”* | `windows.ui_automation` | **R2** | Dopasowanie PL/EN (`Notatnik` ↔ `Notepad`) + odczyt tekstu |
| **Screen Vision** | *„Co mam teraz na ekranie?”* / *„Wyjaśnij ten błąd”* | `vision.analyze_screen` | **R2** | Jednorazowy zrzut `mss` → Gemini Vision (blokada R4 dla Incognito/banków) |
| **Przeglądarka** | *„Wejdź na https://docs.python.org/3/library/pathlib.html i streść”* | `browser.agent` | **R2** | Odczyt strony w izolowanym profilu Playwright (SSRF R4 dla `127.0.0.1`) |
| **Python Sandbox** | *„Policz sumę kolumny kwota w pliku dane.csv”* | `sandbox.run_ephemeral_script` | **R2/R3** | Podgląd kodu + izolowany `python -I` bez sieci |
| **Playbooki** | *„Zapamiętaj procedurę uruchamiania testów”* | `memory.save_playbook` | **R1** | Zapis procedury w SQLite (z blokadą sekretów) |
| **Wtyczki (SDK)** | *„Zaplanuj sesję pomodoro na 4 cykle”* | `plugin.pomodoro-timer.plan_session` | **R0** | Plan bloków skupienia z wtyczki `pomodoro-timer` |
| **Fabryka Pluginów** | *„Stwórz nowy plugin do konwersji jednostek”* | `plugins.create_skill` | **R2** | Generacja kodu + AST + testy `python -I` (domyślnie wyłączony) |
| **Awaryjne zatrzymanie** | Skrót globalny **`Ctrl+Alt+F9`** | `/api/v1/system/kill-switch` | **R0** | Natychmiastowe zatrzymanie zadań, Sandboxa, Playwrighta, głosu i kamery |

### Komendy `/`

| Komenda | Działanie |
|---|---|
| `/timer <czas> [opis]` | Timer, np. `/timer 10m`; z opisem tworzy przypomnienie (`/timer 10m herbata`) |
| `/clip` · `/brief` | Historia schowka · szybki raport dnia |
| `/ask-docs <pytanie>` | Pytanie do własnych plików i notatek (R2) |
| `/ocr` · `/voice-note` | Tekst z ekranu do schowka · notatka głosowa |
| `/space` · `/new` · `/export` | AetherSpace · nowa rozmowa · zapis rozmowy do `.md` |
| `/voice <tryb>` | Efekt głosu |
| `/style <krotki\|normalny\|szczegolowy>` | Długość odpowiedzi |
| `/run <scena>` | Uruchomienie sceny |
| `/routine [nazwa]` | Lista rutyn albo uruchomienie jednej |
| `/plugin <id> [akcja]` | Otwarcie włączonej wtyczki |
| `/mood <mina>` · `/help` | Mina Orba, np. `/mood boop` · ściąga ze skrótami |

---

## 5. Kamera: AetherSpace i Hand Steering (CPU, 0 MB VRAM)

Oba tryby analizują obraz w 100% lokalnie (MediaPipe Hands + OpenCV). Klatki są tylko w pamięci RAM: nie trafiają do sieci ani na dysk. **Kamera zawsze startuje wyłączona** i włącza ją wyłącznie użytkownik.

Kamerę obsługuje jeden wspólny moduł (`backend/aether/camera/`), więc naraz działa jeden tryb. Włączenie drugiego najpierw zwalnia urządzenie, a aplikacja informuje, który tryb został wyłączony. Kamerę zatrzymują też `Esc` i Kill-Switch (`Ctrl+Alt+F9`), a w AetherSpace dodatkowo opuszczenie widoku, ukrycie okna i 5 sekund bez podglądu.

### AetherSpace — scena AR

Otwierasz ją z górnego paska, z menu Orba, z *Ustawienia → Wzrok i AR* albo poleceniem *„Otwórz AetherSpace”*. Samo otwarcie nie włącza kamery. Każdą czynność można też wykonać myszą.

| Gest | Działanie na scenie |
|---|---|
| **Wskazywanie palcem** | Kursor sceny i podświetlenie elementu |
| **Pinch (kciuk + wskazujący)** | Kliknięcie przycisku, przeciąganie okna za pasek, zmiana rozmiaru za róg, rysowanie na Tablicy, obracanie modelu 3D |
| **Pinch przytrzymany ok. 0,55 s na pustym tle** | Menu promieniowe: okna, układy, dock, szkielet, Wrist HUD, zatrzymanie kamery (mysz: prawy klik lub przytrzymanie) |
| **Szybkie puszczenie przeciąganego okna** | Okno sunie dalej i odbija się od krawędzi |
| **Pinch obiema dłońmi na jednym oknie** | Zmiana rozmiaru okna, a na modelu 3D jego powiększenie |
| **Pinch obiema dłońmi na pustym tle i rozsunięcie / zbliżenie** | Rozrzucenie okien na boki / przywrócenie (mysz: „Rozrzuć okna”) |
| **Otwarta dłoń wnętrzem do kamery przy bocznej krawędzi** | Wrist HUD: godzina, status, wyciszenie mikrofonu, Stop kamery (można wyłączyć) |
| **Otwarta dłoń w pozostałym obszarze** | Brak akcji |

Układ okien, rysunki, zadania i model 3D zostają tylko w pamięci do zamknięcia aplikacji. Pliki `.stl` i `.obj` (do 25 MB i 250 000 trójkątów) są odczytywane lokalnie.

Wysłanie dokumentu do Gemini to zgoda R2, dlatego jego przycisk „Streść” działa tylko po kliknięciu myszą.

### Hand Steering — sterowanie poza AR

Włączasz je w *Ustawienia → Wzrok i AR*; po ponownym uruchomieniu AETHER jest znowu wyłączone. Czułość, wygładzanie, martwą strefę i akcje gestów można zmienić.

| Gest | Kod gestu | Akcja domyślna |
|---|---|---|
| **Otwarta dłoń** | `open_palm` | Pauza lub wznowienie zadania |
| **Pinch** | `pinch` | Przewijanie (trzymaj i przesuwaj) |
| **Machnięcie w lewo** | `swipe_left` | Wstrzymanie nasłuchu |
| **Machnięcie w prawo** | `swipe_right` | Pokazanie Orba |
| **Kciuk w górę** | `thumbs_up` | Brak akcji |
| **Kciuk w dół** | `thumbs_down` | Odrzucenie oczekującej zgody |

Opcjonalnie palec wskazujący może przesuwać kursor Windows, ale nigdy nie klika. Zgody R2 i R3 zatwierdza się wyłącznie ręcznie. Przewijanie i ruch kursora są zablokowane nad oknami wrażliwymi (R4).

---

## 6. Model bezpieczeństwa R0–R4, Kill-Switch i prywatność

| Poziom | Zakres | Zasada egzekwowana przez `PermissionManager` |
|---|---|---|
| **R0 — Odczyt** | Status backendu, informacje systemowe, lista procesów, odczyt dozwolonych plików, wtyczki R0 | Automatycznie w dozwolonym zakresie |
| **R1 — Niskie ryzyko** | Uruchomienie aplikacji z allowlisty, głośność, okna, strony, multimedia, timery, Playbooki | Automatycznie (można wyłączyć `r1_auto_allow` w Ustawieniach) |
| **R2 — Średnie ryzyko** | Zapis plików, terminal z allowlisty, Sandbox (odczyt), Browser (odczyt), UI Auto (odczyt), Screen Vision, mysz/pisanie/skróty (`computer.*`), akcje AI na schowku (zawsze osobna zgoda) | Wymaga jednorazowego potwierdzenia lub aktywnej sesji zaufanej |
| **R3 — Wysokie ryzyko** | Sandbox (zapis), UI Auto (klikanie/wpisywanie), usuwanie notatek, formularze w przeglądarce | **Zawsze** osobne ręczne kliknięcie „Zatwierdź” (brak sesji zaufanej, brak zatwierdzania gestem) |
| **R4 — Krytyczne** | Procesy krytyczne (`explorer.exe`, `csrss.exe`), SSRF (`127.0.0.1`, `169.254.169.254`, `file://`), okna wrażliwe (Incognito, KeePassXC/Bitwarden, banki, UAC), eskalacja uprawnień | **Bezwarunkowa twarda blokada** |

### Gwarancje prywatności AETHER 1.0
- **Maskowanie sekretów (`redact_text`):** każdy tekst wysyłany do Google Gemini API (czat, router, Fabryka Pluginów, Clipboard Quick Actions, prompt Screen Vision) przechodzi obowiązkowe maskowanie tokenów, kluczy `AIza...`, `ghp_...`, `sk-...`, `AKIA...`, JWT i haseł.
- **Zero sekretów w frontendzie:** w trybie Tauri 2 token sesyjny pozostaje wyłącznie w pamięci procesu Rust (`BackendState`) i jest wstrzykiwany po stronie IPC (`aether_api_request`); w trybie Vite dev wstrzykuje go serwer proxy Node.
- **Zero cichej transmisji:** tryb uśpienia, Wake Word i Double Clap są domyślnie wyłączone i przetwarzają audio wyłącznie w RAM; kamera startuje wyłączona, a jej obraz jest przetwarzany wyłącznie lokalnie na CPU; Clipboard Quick Actions nie wysyła tekstu bez zgody R2.
- **Głosy Neural są usługą online:** gdy wybrany jest Marek lub Zofia, czytany na głos tekst (po `redact_text`) trafia do Microsoft (Edge TTS); przy Gemini TTS do Google, a przy ElevenLabs do ElevenLabs. Czytanie odpowiedzi jest domyślnie wyłączone, a głosy Windows SAPI5 i Piper nie wysyłają niczego. Lokalny klon XTTS-v2 dostaje tekst wyłącznie przez `127.0.0.1`.

Więcej szczegółów w [docs/SECURITY.md](docs/SECURITY.md).

---

## 7. Tworzenie własnych wtyczek — Plugin SDK (szybki start w 5 minut)

W katalogu `packages/plugin-sdk/` znajduje się bez-zależnościowy pakiet `aether_plugin_sdk`, który działa natywnie w izolowanym podprocesie `python -I`.

1. Utwórz katalog `plugins/moja-wtyczka/` z plikiem `plugin.py`:

```python
from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="moja-wtyczka",
    name="Moja Wtyczka",
    description="Przykładowe narzędzie R0 dla AETHER.",
    risk_level="R0",
)

@plugin.tool(
    name="hello",
    title="Powitanie",
    short_description="Wita użytkownika po imieniu.",
    examples=["przywitaj Jana", "powiedz cześć Annie"],
    tags=["powitanie", "hello", "cześć"],
    params={"who": Param("string", "Imię użytkownika")},
    sample_args={"who": "AETHER"},
)
def hello(who: str) -> dict:
    return {"greeting": f"Cześć, {who}!", "summary": f"Przywitano {who}."}

def run_tool(tool_name: str, args: dict) -> dict:
    return plugin.run(tool_name, args)
```

2. Wygeneruj `manifest.json` (`plugin.write_manifest(Path("plugins/moja-wtyczka"))`), otwórz **Wtyczki**, kliknij **Odśwież → Waliduj → Testuj → Akceptuj → Włącz**.
3. Narzędzie `plugin.moja-wtyczka.hello` zostanie automatycznie zarejestrowane w `ToolRegistry` i wykrywane przez dynamiczny filtr Top-K (`tool_retriever.py`) bez żadnej edycji kodu rdzenia!

Zobacz pełny przewodnik w [docs/PLUGINS.md](docs/PLUGINS.md) oraz wzorcową wtyczkę [plugins/pomodoro-timer/plugin.py](plugins/pomodoro-timer/plugin.py).

### Wbudowane wtyczki

Wszystkie są domyślnie wyłączone. *Wtyczki → Sprawdź i włącz…* uruchamia walidację i testy, pokazuje uprawnienia i czeka na akceptację. Włączona wtyczka działa z `Ctrl+K`, przez `/plugin` i w rozmowie.

- **Deweloperskie:** `git-pulse`, `dev-ports`, `text-dev-toolkit`, `unit-color-calc`, `sqlite-inspector`, `http-scratchpad`, `regex-log-tailer`, `cron-date-lab`, **`git-scribe`**
- **Produktywność:** `notes-quickpad`, `focus-tracker`, `file-organizer`, `qr-barcode-lab`, `flashcard-deck`, `habit-streak`, `markdown-studio`, **`duplicate-finder`**, **`study-pdf`**
- **Hobby i Studio:** `metronome-studio`, `klipper-monitor`, `speed-scramble`, `music-chord-lab`, `gcode-inspector`
- **Sieć:** `weather-openmeteo`, `rss-digest`, `net-pulse`
- **System:** `system-sentinel`

Pogrubiono 3 najnowsze. Opisy i poziomy ryzyka wszystkich 27 wtyczek są w [docs/PLUGINS.md](docs/PLUGINS.md#5-katalog-wbudowanych-wtyczek).

---

## 8. Uruchamianie i testy

### Tryb developerski (Windows 11)
```cmd
scripts\dev.cmd
```

### Natywna aplikacja desktopowa Tauri 2 (Windows 11)
```cmd
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
cargo run --manifest-path apps\desktop\src-tauri\Cargo.toml
```

### Pełny zestaw testów automatycznych
```cmd
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

---

## 9. Rozwiązywanie problemów (Troubleshooting na Windows 11)

| Problem | Przyczyna | Rozwiązanie |
|---|---|---|
| `npm.ps1 cannot be loaded` w PowerShell | `ExecutionPolicy: Restricted` na Windows 11 | Używaj `npm.cmd` oraz `scripts\dev.cmd` zamiast skryptów `.ps1`. |
| `cargo is not recognized` | `%USERPROFILE%\.cargo\bin` nie dodane do bieżącej sesji PATH | Uruchom ponownie terminal po instalacji `rustup` lub dodaj `$env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"`. |
| Błąd `HTTP 429` lub `HTTP 503` z Gemini API | Chwilowy limit Free Tier lub przeciążenie serwerów Google | AETHER automatycznie ponawia zapytanie (exponential backoff `1s → 2s → 4s`). Jeśli błąd się utrzymuje, wybierz inny model w *Ustawienia → AI / Gemini* (np. `gemini-3.5-flash-lite`). |
| `Blokada R4 (Screen Vision)` | Aktywne okno to przeglądarka Incognito, bank, KeePassXC/Bitwarden lub UAC | Zamknij lub przełącz okno wrażliwe na zwykłe okno przed ponowną analizą ekranu. |
| AetherSpace lub Hand Steering nie włącza kamery | Brak opcjonalnych pakietów `opencv-python` / `mediapipe`, brak modelu dłoni lub kamera zajęta przez inny program | Zainstaluj `pip install opencv-python mediapipe` w `backend\.venv` i wybierz właściwy indeks kamery (`0`, `1`, `2`) w *Ustawienia → Wzrok i AR*. Model dłoni pobiera `scripts\media_setup.py`. |
| „Hej AETHER” nie wybudza | Cichy mikrofon lub inny domyślny mikrofon w Windows | Kliknij *Testuj wybudzanie* w *Ustawienia → Głos i Audio* i sprawdź, co AETHER usłyszał. |
| <a id="lokalny-klon-xtts-v2-milczy"></a>Lokalny klon XTTS-v2 milczy albo mówi głos Windows | Serwer klonu nie działa (AETHER go nie uruchamia) albo czeka na akceptację licencji modelu | Uruchom `start_voice_server.ps1` w folderze serwera klonu: `powershell -ExecutionPolicy Bypass -File start_voice_server.ps1`. Przy pierwszym zdaniu serwer pyta o licencję Coqui: przeczytaj ją i odpowiedz `y` albo ustaw wcześniej `COQUI_TOS_AGREED=1`. Pierwsze zdanie może trwać około 40 s, bo ładuje się model. Stan pokazuje *Ustawienia → Głos i Audio*. |
| Double Clap reaguje zbyt łatwo lub wcale | Różna czułość mikrofonu / pogłos w pokoju | Dostosuj suwak **Czułość Double Clap** w *Ustawienia → Głos i Audio* (domyślnie `60%`). |
| Port `8765` jest zajęty | Poprzednia instancja backendu nie została zamknięta | Zamknij AETHER z ikony w System Tray (*Zakończ AETHER*) lub ustaw `AETHER_BACKEND_PORT`. |