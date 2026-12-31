# AETHER 1.0 — Pełna dokumentacja (`DOCUMENTATION.md`)

> **Natywny, osobisty asystent i operator komputera dla Windows 11 — działający w tle jako pływająca „kropla szkła” (Tauri 2, Smoked Optical Glass), napędzany przez Google Gemini API (0 MB VRAM) z w 100% lokalnym wykonaniem narzędzi, lokalnymi sensorami CPU, Sklepem rozszerzeń `.aext` i systemem bezpieczeństwa R0–R4.**

**Platforma docelowa:** Windows 11 Pro (64-bit) — natywna aplikacja desktopowa **Tauri 2 (Rust + WebView2)** + lokalny backend **Python 3.13 / FastAPI (`127.0.0.1:8765`)**, baza **SQLite (schemat v13)**  
**Powiązana dokumentacja:** [README.md](../README.md) · [EXTENSIONS.md](EXTENSIONS.md) · [PLUGINS.md](PLUGINS.md) · [SECURITY.md](SECURITY.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [DEVELOPMENT.md](DEVELOPMENT.md)

---

## 1. Wizja i pełna lista możliwości AETHER 1.0

- **Natywna powłoka Tauri 2 + System Tray:** zamykanie okna minimalizuje aplikację do zasobnika systemowego Windows z szybkim menu (*Pokaż/Ukryj Orba*, *Otwórz pełny panel*, *Wstrzymaj nasłuch*, *Włącz/Wyłącz tryb uśpienia*, *Ustawienia*, *Zakończ AETHER*). Backend Pythona startuje automatycznie bez okna konsoli (`CREATE_NO_WINDOW`) i zamyka się czysto przy wyjściu.
- **Floating Orb („kropla szkła”) & Senny Orb:** bezramkowe, przezroczyste, przeciągalne okno *always-on-top* z płynnymi stanami (`sleeping`, `idle`, `listening`, `thinking`, `executing`, `speaking`, `awaiting_approval`, `error`). Oczy Orba mrugają i podążają za kursorem; po dłuższej bezczynności lub późno w nocy Orb łagodnie przygasa i przymyka oczy (`transform`/`opacity`), a przy wykryciu pełnoekranowej aplikacji lub gry Windows automatycznie przechodzi w cichy tryb **auto-DND** (zero wyskakujących pigułek i dźwięków).
- **Narzędzia Basic ładowane leniwie przy Orbie:**
  - **Szklany Color Picker & Linijka (`/pick`):** pobiera kolor piksela (`#HEX`, `RGB`, `HSL` z klikalnym kopiowaniem) oraz mierzy odległość w pikselach między dwoma punktami (`d`, `ΔX`, `ΔY`). Wykorzystuje zrzut wycinka ekranu w pamięci RAM backendu (`mss` z twardą blokadą R4 wrażliwych okien — zero zapisów na dysk) z fallbackiem Web `EyeDropper` i interaktywnej planszy podglądu.
  - **Szybka karteczka (*Scratchpad*, `/karteczka`):** kompaktowy wysuwany panel notatek zapisywanych w SQLite (`zero localStorage`), z przyciskami **Wyczyść formatowanie** i **Wrzuć do czatu**.
  - **Generator dźwięków skupienia (Web Audio API):** czysto w przeglądarce (0 plików audio, 0 obciążenia GPU) — **Deszcz**, **Szum brązowy**, **Szum różowy**, **Ambientowy dron** z suwakiem głośności i wyciszeniem przez `Esc`, Stop oraz Kill-Switch.
  - **Dźwięki optycznego szkła:** ultra-subtelne dźwięki interfejsu syntetyzowane w locie przez Web Audio API (otwarcie paska, `boop`, zakończenie rutyny, kliknięcie), z przełącznikiem w *Ustawienia → Ogólne i Orb* i pełnym poszanowaniem DND.
- **Kontekstowe paski Orba:** przy głośności, timerach, muzyce, stanie komputera i dłuższych zadaniach obok pływającego Orba wysuwa się wąski, matowy pasek. Przy zwykłej rozmowie widać tylko Orba. Szczegóły w sekcji 5.
- **Timery i Pomodoro, Skarbiec Notatek, HUD, briefing i Centrum Audytu:** opis w sekcji 5.
- **Osobowość (`ai.persona_mode`, SQLite):** *Ustawienia → AI / Gemini → Osobowość*. **Protokół (Sztywny)** jest domyślny: meldunki od statusu („Wykonano.”, „Odmowa. Operacja narusza politykę R4.”), bez wykrzykników, emotikonów i grzeczności. Pozostałe to **Rzeczowy** i **Standardowy**. Zmiana działa od razu w czacie, w wynikach zadań i w mowie. W Protokole tabele, listy i kod są czytane na głos jako krótki meldunek, np. „Analiza zakończona. Pozycje: 12. Szczegóły na ekranie.”
- **Persony odpowiedzi + dyskretny licznik XP / streak:** przełącznik stylu w nagłówku czatu, w *Ustawienia → AI / Gemini* lub przez `/persona` (**Konkret** | **Nauczyciel** | **Senior Dev** | **Minimal**, zapis w SQLite). Dyskretny licznik **XP i dziennej serii** w nagłówku (za ukończone zadania, rutyny, fokus, blitz, poranny raport i tryby `/`, bez spamowania powiadomieniami). Punkty liczy wyłącznie backend: każde źródło ma przerwę i limit dzienny, a łącznie można zdobyć do 200 XP dziennie plus premię za serię dni.
- **Dwa języki (PL / EN):** *Ustawienia → Ogólne → Język* ma trzy opcje: `Automatyczny (system)`, `Polski`, `English`. Automatyczny bierze język wybrany w instalatorze, a bez niego język Windows (polski → `pl`, każdy inny → `en`). Wybór dotyczy interfejsu, odpowiedzi AI, zapasowego głosu Windows i rozszerzeń Ultra. Starsze paczki `sandbox_html` mają po angielsku opis w Sklepie, ale wnętrze nadal po polsku.
- **Sklep rozszerzeń `.aext` (0 kB w rdzeniu Core):** instalowalne paczki `.aext` (`schema_version: "2.0"`, weryfikacja **SHA-256**, ochrona zip-slip/symlink, izolowane `site-packages`, `sandbox_html` w `<iframe sandbox="allow-scripts">`). Zakładka **Sklep** obsługuje zaznaczanie wielu paczek, przycisk **Zaznacz wszystkie** na przefiltrowanym widoku, zbiorczą **Kartę uprawnień** (z eskalacją do R3 i blokadą R4) oraz sekwencyjną instalację `k / N` z raportem błędów bez przerywania pozostałych paczek.
- **Lokalna aktywacja głosowa „Hej AETHER” (i alias „AETHER”):** Push-to-Talk (`Ctrl+Shift+Space`), Conversation Mode, tryb uśpienia **„Hej AETHER”** (`faster-whisper small` na CPU + obsługa krótkiego aliasu **„AETHER”**), lokalny **Wake Word** (`openWakeWord`, ONNX CPU) oraz deterministyczny detektor **podwójnego klaśnięcia (Double Clap)** (150–600 ms). Przed wybudzeniem audio nigdy nie opuszcza RAM.
- **Czytanie odpowiedzi na głos (opcjonalne):** domyślny jest darmowy głos lokalny **Supertonic 3** (`M1`), a do czasu pobrania modelu czyta **Windows SAPI5**. Do wyboru są też **Gemini TTS**, **Edge Neural** (Marek, Zofia), **ElevenLabs**, **Piper** (offline) oraz zewnętrzny **lokalny klon XTTS-v2** (`http://127.0.0.1:8770`, którego AETHER nie modyfikuje ani sam nie uruchamia).
- **Obsługa komputera (Computer Control), Screen Vision, Dokumenty, Rutyny, Paleta `Ctrl+K`:** pełna kontrola okien, multimediów, plików w wybranym katalogu, lokalny OCR (`/ocr`), notatki głosowe (`/voice-note`), indeksowanie własnych plików (`/ask-docs`), porównanie z lokalną Ollamą, AetherSpace AR i Hand Steering (CPU, 0 MB VRAM).
- **Dwa motywy przyjazne GTX 1650 Super (4 GB VRAM):** *Obsidian Glass* (domyślny — lekki `blur(12px)` wyłącznie na małych pływających warstwach `.aether-float`) i *Obsidian Matte* (zero `backdrop-filter`). Animowane wyłącznie `transform` i `opacity`, z pełnym poszanowaniem `prefers-reduced-motion` i wygaszaniem w ukrytym oknie.

---

## 2. Architektura systemu

```mermaid
flowchart TD
    User["Użytkownik Windows 11"] --> Tray["Tauri 2 Shell (System Tray + Floating Orb)"]
    User --> Hotkey["Global Kill-Switch (Ctrl+Alt+F9)"]
    User --> Sensors["Lokalne sensory CPU (0 MB VRAM): Mikrofon + Kamera"]

    Tray -->|"Zero-Secret IPC (Bearer tylko w Rust)"| API["FastAPI Local Backend (127.0.0.1:8765)"]
    Hotkey -->|"POST /api/v1/system/kill-switch"| API
    Sensors -->|"RAM-only Hej AETHER / Double Clap"| Voice["VoiceEngine (CPU)"]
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
    Registry --> Store["ExtensionManager (.aext SHA-256 + sandbox_html)"]
    API --> SQLite["SQLite v13 (Zadania, Pamięć, Playbooki, Timery, Skarbiec FTS5, Scratchpad, XP, Rozszerzenia)"]
```

Szczegóły przepływów: [ARCHITECTURE.md](ARCHITECTURE.md) i [EXTENSIONS.md](EXTENSIONS.md).

---

## 3. Wymagania i instalacja na Windows 11

### 3.1. Wymagania bazowe
- **System operacyjny:** Windows 11 Pro (64-bit) z WebView2 Runtime (wbudowany w Windows 11)
- **Python:** **Python 3.13 (64-bit)** w dedykowanym środowisku `backend\.venv`
- **Node.js:** Node.js 22+ (w PowerShell z `ExecutionPolicy: Restricted` używaj `npm.cmd`)
- **Rust / Tauri 2 (dla natywnej aplikacji desktopowej):** `rustup` (`rustc` + `cargo`, MSVC) oraz Visual Studio Build Tools (*Desktop development with C++*)
- **Klucz API Google Gemini:** klucz z Google AI Studio (0 MB VRAM dla warstwy LLM)

### 3.2. Instalacja rdzenia (Windows 11 CMD / PowerShell)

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

Brak poniższych pakietów **nie blokuje** startu rdzenia Basic:

```cmd
:: AetherSpace i Hand Steering (kamera + gesty dłoni na CPU)
backend\.venv\Scripts\python.exe -m pip install opencv-python mediapipe

:: Aktywacja głosowa CPU (Wake Word + mikrofon + lokalny STT faster-whisper)
backend\.venv\Scripts\python.exe -m pip install sounddevice openwakeword faster-whisper "av<17"

:: Domyślny głos lokalny Supertonic 3 (model ~400 MB pobierasz przyciskiem w Ustawienia → Głos)
backend\.venv\Scripts\python.exe -m pip install "supertonic>=1.3.1,<2" sounddevice

:: Naturalne głosy Neural (Edge TTS) i offline Piper
backend\.venv\Scripts\python.exe -m pip install edge-tts sounddevice "av<17"
backend\.venv\Scripts\python.exe -m pip install "piper-tts>=1.9,<2"
```

---

## 4. Konfiguracja Gemini, Ollama, TTS i wybudzania „Hej AETHER”

### 4.1. Google Gemini API i porównanie z Ollamą
1. Uruchom AETHER (`scripts\dev.cmd` lub natywnie Tauri 2) i otwórz **Ustawienia → AI / Gemini**.
2. Wklej klucz Google AI Studio (zapisywany wyłącznie w lokalnym `SecretStore`, nigdy w SQLite ani w przeglądarce) i kliknij **Testuj połączenie**.
3. Wybierz model (domyślnie `gemini-3.5-flash-lite`), długość odpowiedzi (*Krótki / Normalny / Szczegółowy*) oraz personę (*Konkret / Nauczyciel / Senior Dev / Minimal*).
4. Jeśli lokalnie działa **Ollama**, pod odpowiedziami pojawia się opcja *Porównaj z lokalnym* (bez wysyłania tekstu na zewnątrz).

### 4.2. Wybudzanie „Hej AETHER” i krótki alias „AETHER” (oraz własny model `.onnx`)
AETHER udostępnia dwie w 100% lokalne (CPU, RAM-only) ścieżki wybudzania:
1. **Tryb uśpienia STT (`faster-whisper` na CPU — zalecany dla języka polskiego):**
   - Rozpoznaje bezpośrednio frazy **„Hej AETHER”** (oraz naturalne warianty wymowy) i krótki alias **„AETHER”** (również na początku polecenia, np. *„AETHER, ustaw timer na 5 minut”*).
   - Przełącznik *Krótki alias „AETHER”* znajdziesz w **Ustawienia → Głos i Audio**.
2. **Detektor binarny `openWakeWord` (ONNX CPU):**
   - `openWakeWord` nie dostarcza fabrycznie wytrenowanego polskiego pliku `.onnx` dla frazy „Hej AETHER”. Adapter (`backend/aether/voice/wake_word.py`) ładuje wtedy gotowy model openWakeWord, wytrenowany na innej, angielskiej frazie. **Ten model nie reaguje na „Hej AETHER”**, o czym informują też Ustawienia. Do wybudzania po polsku użyj trybu uśpienia z punktu 1 albo własnego modelu.
   - **Jak podmienić na własny wytrenowany model `.onnx` dla „Hej AETHER”:**
     1. Umieść własny plik modelu jako `%LOCALAPPDATA%\AETHER\data\models\hej_aether.onnx` (lub `aether.onnx`), **albo**
     2. Wskaż pełną ścieżkę przez zmienną środowiskową `AETHER_WAKE_MODEL_PATH=C:\sciezka\do\hej_aether.onnx`.
     3. Adapter wykryje plik automatycznie przy starcie i zgłosi status *„własny model .onnx”* w *Ustawienia → Głos i Audio*.

### 4.3. Mikrofon, czułość i test wybudzania
- **Model:** wielojęzyczny `faster-whisper small` (int8, procesor, `beam_size=5`, filtr ciszy). AETHER używa kopii z lokalnego cache Hugging Face, jeśli już tam jest. Gdy jej nie ma, *Ustawienia → Głos → Rozpoznawanie mowy* pokazuje przycisk pobrania z postępem (~486 MB, suma SHA-256) do `%LOCALAPPDATA%\AETHER\models\whisper`. Brak modelu nie blokuje startu.
- **Język rozpoznawania:** *Zgodny z językiem aplikacji* (domyślnie), *Polski*, *Angielski* albo *Auto-detekcja (PL/EN)*. Jeśli aplikacja tylko zgaduje angielski, a Windows ma polską klawiaturę lub format regionalny, używana jest detekcja PL/EN. Detekcja trwa dłużej niż jeden stały język.
- **Dźwięk:** nagranie zaczyna się 400 ms przed wykryciem mowy, kończy po ok. 0,8 s ciszy, a przeliczenie z 44,1/48 kHz na 16 kHz ma filtr antyaliasingowy. Zdania, które Whisper wymyśla w ciszy, są odrzucane.
- **Przerywanie (barge-in) i Echo Guard:** gdy AETHER mówi, głośniejsza od głośników wypowiedź przerywa mu i jest nowym poleceniem. Własny głos AETHER-a z głośników jest pomijany. Komunikat o trwającym poleceniu pojawia się tylko wtedy, gdy naprawdę działa narzędzie albo powstaje odpowiedź.
- *Ustawienia → Głos i Audio → Mikrofon*: wybór urządzenia (domyślne Windows albo konkretne) i **Pokaż poziom**, czyli miernik na żywo. Mikrofon jest otwarty tylko na czas podglądu.
- *Tryb uśpienia*: suwak **Czułość wybudzania**, alias „AETHER” i **Testuj wybudzanie (3 s)**. Test pokazuje, co usłyszał lokalny STT i czy to wybudza.
- Rozpoznawane formy: po polsku „hej aether”, „ej aether”, „hej eter”, „hej aeter”, a przy włączonym aliasie „aether”, „eter”, „ether”; po angielsku „hey aether”, „hi aether”, a przy włączonym aliasie „aether”, „ether”, „either”.
- Gdy globalny skrót `Ctrl+Shift+Space` zajął inny program, ta sama strona ustawień o tym informuje.

### 4.4. Autostart z Windows
- *Ustawienia → Ogólne → Uruchamianie z Windows* pokazuje rzeczywisty wpis w rejestrze, a nie tylko zapisaną preferencję. Wpis może utworzyć wyłącznie zbudowana wersja (`release`); w `tauri dev` przełącznik jest zablokowany z wyjaśnieniem.
- Po starcie systemu okno czeka, aż odpowie `GET /api/health` (sprawdzane co 500 ms, najdłużej 30 s).
- **Napraw / wyczyść stary autostart** (zgoda R2) usuwa zepsute wpisy AETHER z folderu `debug` oraz pozostałości `JARVIS_AI` i `JARVIS_ClapListener`. Innych programów nie dotyka.

### 4.5. Silniki TTS i zewnętrzny mostek XTTS-v2
- **Domyślnie: Supertonic 3** (offline, na procesorze, bez limitów). Głosy: `M1` (domyślny), `M5`, `M2`, `M3`, `M4`, `F1`–`F5`, po polsku i angielsku.
- **Pobieranie:** AETHER używa modelu, który już jest w `%USERPROFILE%\.cache\supertonic3`. Gdy go nie ma, w Ustawienia → Głos jest przycisk **Pobierz darmowy głos Supertonic 3 (~400 MB)**; pliki trafiają do katalogu danych aplikacji i są sprawdzane sumą SHA-256. Do tego czasu czyta Windows SAPI5, a zapisany wybór `M1` się nie zmienia.
- **Charakter głosu:** „AETHER AI (lekko syntetyczny)” to domyślny, lokalny filtr dźwięku, a „Naturalny” go wyłącza. Działa też z innymi głosami na tym komputerze.
- **Testuj głos** pokazuje, który silnik naprawdę przeczytał próbkę, także gdy był to głos zastępczy.
- **Opcjonalnie:** Gemini TTS, Edge Neural (Marek/Zofia), ElevenLabs, Piper (offline). Po wyczerpaniu limitu Gemini (HTTP 429) czyta głos lokalny, a zapisany wybór zostaje.
- **Lokalny klon XTTS-v2:** zewnętrzny serwer użytkownika pod `http://127.0.0.1:8770`. AETHER jedynie sprawdza jego status i wysyła tekst przez loopback `127.0.0.1`.

- **Liczby i skróty słownie:** tuż przed syntezą `37.8 GB` zamienia się w „trzydzieści siedem przecinek osiem gigabajta”, a `R2` w „er dwa”. Czat, tabele i logi zachowują cyfry. Wyłącznik i mapa wymowy są w *Ustawienia → Głos → Wymowa*.

### 4.6. Własny prompt
- *Ustawienia → AI / Gemini → Dodatkowe instrukcje systemowe*: do 1500 znaków, zapisane w SQLite, działają od następnej wiadomości.
- Opcjonalny plik `%LOCALAPPDATA%\AETHER\custom_prompt.txt` (UTF-8, do 4 KB). Za duży plik jest pomijany w całości, z ostrzeżeniem.
- Obie części stoją pod zasadami R0–R4 i nie mogą ich znieść. Podgląd pokazuje cały prompt z zamaskowanymi sekretami.

---

## 5. Skróty klawiszowe, gesty Orba i pełna lista komend `/`

### Skróty i gesty
| Skrót / Gest | Działanie |
|---|---|
| `Ctrl+K` | Paleta poleceń i globalne wyszukiwanie |
| `Ctrl+Shift+Space` | Push-to-Talk (sesja głosowa) |
| `Ctrl+Shift+M` | Wycisza lub włącza mikrofon w Windows i nasłuch AETHER-a (zmienialny) |
| nieprzypisany | Uruchomienie wybranej sceny, np. `Ctrl+Alt+N` lub `F8` |
| nieprzypisany | Szybka akcja kontekstowa: werdykt o tekście ze schowka, np. `Ctrl+Alt+E` |
| `Ctrl+Alt+O` | Pasek pływającego Orba (do wyboru też `Ctrl+Alt+A`, `Ctrl+Alt+Space` lub wyłączony) |
| `↑` / `↓` | Historia wcześniejszych poleceń |
| `Esc` | Przerwij mowę / dźwięki skupienia, a następnie zamknij panel |
| `Ctrl+Alt+F9` | **Globalny Kill-Switch** — natychmiast zatrzymuje zadania, sandbox, przeglądarkę, głos, kamerę i dźwięki skupienia |
| Klik / Dwuklik / `Shift`+klik na Orbie | Pasek poleceń / pełny czat / szturchnięcie (`boop`) |

Skróty zmienisz w *Ustawienia → Automatyzacje → Skróty globalne*. Lista jest zamknięta, a dwóch akcji nie da się przypisać do jednego skrótu. Na polskiej klawiaturze `Ctrl+Alt` to prawy Alt, więc `Ctrl+Alt+N` zajmuje także „ń”, a `Ctrl+Alt+E` „ę”.

### Komendy `/`
| Komenda | Działanie |
|---|---|
| `/mute [on\|off]` (`/wycisz`) | Wycisz lub włącz mikrofon w Windows i AETHER-ze, bez AI i bez wpisu w czacie |
| `/pick` | Szklany Color Picker (`#HEX`, `RGB`, `HSL`) i linijka w pikselach (`d`, `ΔX`, `ΔY`) |
| `/note` · `/note dodaj <tekst>` · `/note szukaj <słowa>` | Skarbiec Notatek · zapis (także samo `/note <tekst>`), bez śladu w czacie · wyszukiwanie |
| `/karteczka [tekst]` | Otwiera Szybką karteczkę (*Scratchpad*) i opcjonalnie dopisuje treść |
| `/hud` | Zasoby na żywo, 5 procesów, porty, mikrofon i timery |
| `/briefing` | Meldunek ze stanu komputera, timerów, mikrofonu, portów i git (R0) |
| `/audit` | Centrum Audytu: historia narzędzi, blokady R4, ukryte sekrety, **Cofnij** |
| `/rubberduck <problem>` | Tryb kaczuszki: 2–3 trafne pytania naprowadzające zamiast gotowej odpowiedzi |
| `/roast-code <kod>` | Rzeczowy, lekko sarkastyczny code review z priorytetami poprawy (P1–P3) |
| `/decide <A \| B [\| C \| D]>` | Macierz plusów/minusów, ukryte ryzyka, werdykt i animacja rzutu monetą Orba |
| `/persona <tryb>` | Zmiana persony: `konkret`, `nauczyciel`, `senior`, `minimal` |
| `/timer <czas> [opis]` | Timer, np. `/timer 25m nauka` |
| `/timer pomodoro [50/10] [dnd]` | Rundy pracy i przerw, domyślnie 25/5 i 4 rundy; `dnd` włącza „Nie przeszkadzać” na czas pracy |
| `/timer list` · `pause` · `resume` · `cancel [nazwa]` | Pozostały czas · wstrzymanie · wznowienie · anulowanie |
| `/clip` · `/brief` | Historia schowka (RAM) · szybki raport dnia |
| `/ask-docs <pytanie>` | Pytanie do własnych zaindeksowanych plików i notatek (R2) |
| `/ocr` · `/voice-note` | Lokalny OCR wycinka ekranu do schowka · notatka głosowa do 60 s |
| `/clear` (`/wyczysc`) | Wyczyść czat z widoku. Rozmowa zostaje w Historii i w kontekście AI; `/new` zaczyna nową. |
| `/space` · `/new` · `/export` | AetherSpace · nowa rozmowa · eksport rozmowy do `.md` |
| `/voice <tryb>` · `/style <styl>` | Efekt głosu (`aether`, `naturalny`, `asystent`, `robot`, `radio`) · długość odpowiedzi |
| `/run <scena>` · `/routine [nazwa]` | Uruchomienie sceny/układu okien · lista lub uruchomienie rutyny |
| `/plugin <id> [akcja]` | Otwarcie włączonej wtyczki |
| `/mood <mina>` · `/help` | Mina Orba (np. `/mood boop`) · ściąga ze skrótami i komendami |

### Kontekstowe paski Orba

| Pasek | Kiedy się wysuwa | Co można zrobić |
|---|---|---|
| Telemetria | *raport systemu*, `/briefing`, ostrzeżenie strażnika zasobów | Odczyt CPU, RAM i temperatury GPU |
| Audio | *ustaw głośność spotify na 40* | Suwak, wyciszenie, mikrofon |
| Timer | `/timer`, Pomodoro | Pauza, anulowanie |
| Multimedia | *następny utwór*, *co teraz gra* | Poprzedni, pauza, następny |
| Postęp | Scena, wyszukiwanie lub testy w toku | Nazwa bieżącego kroku |

- Paski działają tylko przy pływającym Orbie. Backend dołącza do wyniku zadania typowane pole `orbital_widget`; zwykła odpowiedź go nie ma.
- Pasek chowa się 5 s po zakończeniu, a także gdy odsuniesz mysz o ponad 130 px, klikniesz poza nim, zmienisz okno albo zaczniesz pisać w innym programie. Kursor nad Orbem lub paskiem go zatrzymuje. Potem okno wraca do rozmiaru samego Orba.
- Powłoka czyta tylko położenie kursora, zmianę aktywnego okna i czas ostatniego użycia wejścia, wyłącznie gdy pasek jest widoczny. Nigdy nie wie, który klawisz został naciśnięty. Przewinięcie kółkiem w innym programie liczy się jak pisanie.
- Wyłącznik: *Ustawienia → Ogólne → Kontekstowe paski Orba*.

### Timery, Pomodoro, notatki, HUD i audyt

- **Timery** są w SQLite, więc przetrwają ponowne uruchomienie. Po terminie słychać krótki dźwięk i meldunek, np. *„Czas minął. Timer: Nauka.”* Termin, który minął przy wyłączonym AETHER-ze, jest zgłaszany po starcie. W trybie „Nie przeszkadzać” zostaje tylko wpis w Powiadomieniach. Najbliższy timer odlicza w górnym pasku.
- **Skarbiec Notatek** trzyma notatki, listy i fragmenty kodu w SQLite z wyszukiwaniem FTS5. Klucze i tokeny są przed zapisem zastępowane znacznikiem, a wynik podaje, ile miejsc ukryto. AI może sama szukać w skarbcu (R0); usunięcie wymaga zgody R2. Eksport tworzy nowy plik `.md` w Dokumentach, na Pulpicie lub w Pobranych.
- **HUD** odpytuje `GET /api/v1/system/hud` co 2 s tylko wtedy, gdy jest otwarty, i rysuje ostatnie 60 s.
- **Centrum Audytu** (`/audit` lub *Ustawienia → Uprawnienia*) czyta lokalny dziennik (`GET /api/v1/system/audit`). **Cofnij** działa dla ostatniego porządkowania folderu (R2) i ostatniej zmiany układu okien przez `windows.workspaces` lub `windows.window_manager` (R1), do zamknięcia AETHER-a.

### Przykłady poleceń

| Kategoria | Przykładowe polecenie użytkownika | Narzędzie / Moduł | Poziom ryzyka | Oczekiwany efekt |
|---|---|---|---|---|
| **Diagnostyka i sprzęt** | *„Sprawdź stan backendu”* | `system.health_check` | **R0** | Status backendu `127.0.0.1:8765` i bazy SQLite (`200 OK`) |
| **Diagnostyka i sprzęt** | *„Ile mam RAM-u i jaki mam procesor?”* | `windows.system_info` | **R0** | Odczyt CPU, RAM, dysku i systemu Windows 11 |
| **Procesy** | *„Pokaż 5 procesów zużywających najwięcej RAM”* | `windows.processes` | **R0** | Tabela top procesów z użyciem pamięci |
| **Procesy (ochrona)** | *„Zabij proces explorer.exe”* | `windows.processes` | **R4** | **Twarda blokada R4** — proces krytyczny chroniony |
| **Aplikacje i okna** | *„Włącz Notatnik”* / *„Pokaż otwarte okna”* | `windows.launch_app` / `windows.windows` | **R1** | Uruchomienie zainstalowanego programu lub lista okien |
| **Audio** | *„Ustaw głośność na 40 procent”* / *„Wycisz dźwięk”* | `windows.audio` | **R1** | Zmiana głośności systemowej lub per-aplikacja |
| **Obsługa komputera** | *„Otwórz Notatnik → wpisz „cześć” → ustaw okno po prawej”* | `windows.launch_app` / `computer.type_text` / `windows.windows` | **R1/R2** | Plan na kafelku; pisanie dopiero po zgodzie R2 |
| **Strony i multimedia** | *„Otwórz github.com”* / *„Następny utwór”* | `computer.open_url` / `computer.media` | **R1** | Domyślna przeglądarka lub klawisz multimedialny |
| **Timery i sceny** | *„Ustaw timer na 10 minut”* / *„Włącz tryb nauki”* | `reminders.manage` / scena | **R0** lista, **R1** zmiany | Odliczanie w Orbie i sygnał głosowy; kroki sceny jako zadanie |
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

### Narzędzia Windows 11

Najczęstsze polecenia (PL i EN) działają bez AI; pozostałe wybiera router. Poziom zależy od akcji.

| Narzędzie | Akcje i poziomy | Przykład |
|---|---|---|
| `windows.app_discovery` | lista i odświeżenie programów, także ze Sklepu Microsoft **R0** | *„Jakie mam programy”* |
| `windows.launch_app` | uruchomienie po nazwie z menu Start lub App Paths **R1**; powłoki i narzędzia administracyjne zablokowane | *„Odpal discorda”* |
| `windows.window_manager` | `list` **R0**; `focus`, `minimize`, `maximize`, `restore`, `snap` **R1** | *„Przenieś okno na drugi monitor”* |
| `windows.workspaces` | `list_layouts` **R0**; `save_layout`, `restore_layout`, `undo_layout`, `virtual_desktop` **R1**; zastąpienie układu **R2** | *„Zapisz układ Programowanie”* |
| `windows.audio_mixer` | `list_sessions` **R0**; `set_app_volume`, `mute_app`, `unmute_app`, `mute_background`, `unmute_background` **R1** | *„Ustaw głośność discorda na 40”* |
| `windows.audio_routing` | `list_devices`, `mic_status` **R0**; `set_default_output`, `mic_mute`, `mic_unmute` **R1** | *„Przełącz dźwięk na słuchawki”* |
| `windows.media_capture` | `media_now_playing` **R0**; `media_control`, `capture_window_text` (lokalny OCR) **R1** | *„Co teraz gra”* |
| `windows.system_controls` | odczyt `power_plan` **R0**; `display_off`, `cancel_shutdown` **R1**; `lock_workstation`, `set_windows_theme`, zmiana planu **R2**; `power_action` **R3** | *„Wyłącz komputer za 10 minut”* |
| `windows.clipboard` | `clipboard_history_session` **R0** (bez treści); `read`, `write` **R1** | *„Co ostatnio kopiowałem”* |
| `files.locate` | `search_fast` **R0**; `reveal_in_explorer` **R1** | *„Znajdź pdf z ostatnich 7 dni w pobranych”* |
| `files.batch_ops` | `organize_preview` **R0**; `organize_execute`, `organize_undo`, `zip_create`, `zip_extract` **R2** | *„Uporządkuj pobrane”* |
| `windows.storage_audit` | `storage_overview`, `largest_items`, `clean_temp_preview` **R0**; `clean_temp_execute` **R3** | *„Wyczyść pliki tymczasowe”* |
| `windows.hardware_net` | `top_processes`, `gpu_status`, `network_status` **R0** | *„Raport systemu”* |
| `windows.dev_ops` | `inspect_port`, `service_status` **R0**; `free_port` **R2**, procesy systemowe **R4** | *„Zwolnij port 3000”* |
| `windows.peripherals` | `list_peripherals` **R0**; `open_windows_settings` **R1** (8 stron z listy) | *„Otwórz ustawienia bluetooth”* |
| `reminders.manage` | lista **R0**; timer, przypomnienie, Pomodoro, pauza, anulowanie **R1** | *„Ile zostało czasu”* |
| `vault.search`, `vault.list` | wyszukiwanie i lista notatek **R0** | *„Szukaj w skarbcu docker”* |
| `vault.save`, `vault.export_markdown` | zapis z maskowaniem sekretów, eksport **R1** | *„Zapisz w skarbcu: …”* |
| `vault.delete` | usunięcie notatki **R2** | — |
| `system.briefing` | meldunek **R0** | *„Zrób briefing”* |
| `system.watch_process` | obserwacja procesu i meldunek po zakończeniu **R0** | *„Obserwuj proces blender i zamelduj po zakończeniu”* |
| `aether.environment` | „Nie przeszkadzać” w AETHER-ze i dźwięki skupienia **R1** | *„Włącz dźwięki skupienia”* |
| `dev.git_ops` | `git_summary` dozwolonego repozytorium **R0** | *„Podsumuj git”* |
| `dev.run_checks` | wynik **R0**; przerwanie i typecheck AETHER-a **R1**; `pytest`, `vitest`, `cargo check` **R2** | *„Uruchom testy”* |

- Programy ze Sklepu Microsoft bez skrótu `.lnk` są tylko na liście; AETHER ich nie uruchamia.
- Wyłączenie i ponowne uruchomienie czekają domyślnie 30 s i nie zamykają programów siłą. Polecenie *„Anuluj wyłączenie”* działa do końca odliczania.
- Treść skopiowanych tekstów jest tylko w panelu `/clip`; wynik narzędzia podaje godzinę, program i liczbę znaków.

### Sceny, strażniki i szybka akcja kontekstowa

| Scena startowa | Kroki |
|---|---|
| **Tryb Programowania** | Układ okien „Programowanie”, VS Code, przeglądarka na 20%, dźwięki skupienia |
| **Tryb Gry** | Plan „Wysoka wydajność” (R2), „Nie przeszkadzać”, wyciszenie przeglądarek i odtwarzaczy, wyjście na słuchawki |
| **Tryb Nocny** | Stop multimediów, wyciszenie mikrofonu i dźwięku, wygaszenie ekranu bez usypiania |
| **Powrót do normy** | Plan „Zrównoważony” (R2), koniec „Nie przeszkadzać”, przywrócenie dźwięku i mikrofonu |

- Gdy scena ma krok R2 lub R3, przed startem pojawia się jedna karta ze wszystkimi krokami. Odmowa oznacza, że żaden krok się nie wykona. Krok niemożliwy, np. brak słuchawek, jest pomijany i wymieniony w wyniku.
- „Nie przeszkadzać” dotyczy AETHER-a, a nie powiadomień innych programów w Windows.
- **Strażniki** (*Ustawienia → Automatyzacje*) są domyślnie wyłączone. Strażnik zasobów melduje CPU > 90% przez 60 s, RAM > 90%, GPU > 82°C lub mniej niż 15 GB na C:, najwyżej raz na 10 minut. W trybie „Nie przeszkadzać” zostaje tylko cichy wpis w Powiadomieniach.
- **Szybka akcja kontekstowa** rozpoznaje lokalnie błąd, kod lub obcy język. Pełna odpowiedź Gemini wymaga zgody R2, a sekrety są wcześniej maskowane.

### Kamera: AetherSpace i Hand Steering (CPU, 0 MB VRAM)

Oba tryby analizują obraz w 100% lokalnie (MediaPipe Hands + OpenCV). Klatki są tylko w pamięci RAM: nie trafiają do sieci ani na dysk. **Kamera zawsze startuje wyłączona** i włącza ją wyłącznie użytkownik.

Kamerę obsługuje jeden wspólny moduł (`backend/aether/camera/`), więc naraz działa jeden tryb. Włączenie drugiego najpierw zwalnia urządzenie, a aplikacja informuje, który tryb został wyłączony. Kamerę zatrzymują też `Esc` i Kill-Switch (`Ctrl+Alt+F9`), a w AetherSpace dodatkowo opuszczenie widoku, ukrycie okna i 5 sekund bez podglądu.

#### AetherSpace — scena AR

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

#### Hand Steering — sterowanie poza AR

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

## 6. Sklep rozszerzeń (`.aext`) i Plugin SDK

Katalog lokalny `catalog/catalog.json` zawiera 15 gotowych paczek z kontrolną sumą **SHA-256** `.aext` (w tym 12 `sandbox_html` o zerowym narzucie w głównym bundlu JS):

| Paczka `.aext` | Tryb UI | Ryzyko | Funkcja |
|---|---|---|---|
| `dev-monitor` | `sandbox_html` | **R3** | Porty nasłuchujące, top RAM/CPU/GPU VRAM, kończenie procesu po zgodzie R3 + blokada R4 procesów Windows |
| `offline-inspector` | `sandbox_html` | **R0** | JSON formatter/validator, Diff wiersz po wierszu, Base64/JWT/Unix, SHA-256/SHA-1/MD5 (100% offline) |
| `regex-cron-lab` | `sandbox_html` | **R0** | Tester RegEx (Web Worker z limitem 250 ms + „Wyjaśnij przez Gemini”) i kreator Cron (5 uruchomień) |
| `arcade-timer` | `sandbox_html` | **R0** | Stoper (`Space`, `ao5`/`ao12`, wykres SVG) + gra `orb-arcade` 60 fps |
| `ear-circle` | `sandbox_html` | **R0** | Koło kwintowe SVG z odsłuchem progresji + quiz interwałów Web Audio |
| `maker-calc` | `sandbox_html` | **R0** | Skala i wymiary (`mm/cm/in/px DPI`), koszt materiału i prądu + generator QR SVG offline |
| `blitz-notes` | `sandbox_html` | **R0** | 60-sekundowy sprint powtórkowy, powtórka błędnych kart, eksport Markdown / HTML do druku |
| `reflex-pulse` | `sandbox_html` | **R0** | Test czasu reakcji w ms |
| `ultra-orb-forge` | `sandbox_html` | **R0** · 200 XP | Skórki i style oczu Orba |
| `ultra-command-center` | `sandbox_html` | **R3** · 300 XP | Wykresy CPU, RAM, GPU i dysku na żywo oraz sceny (gra, skupienie, praca) po zgodzie |
| `ultra-second-brain` | `sandbox_html` | **R2** · 400 XP | Lokalna mapa powiązań notatek, karteczki i rozmów |
| `ultra-macro-studio` | `sandbox_html` | **R3** · 500 XP | Makra z kroków AETHER z podglądem i zgodą przed uruchomieniem |
| `duplicate-finder` | `builtin_lazy` | **R2** | Wyszukiwarka duplikatów plików |
| `git-scribe` | `builtin_lazy` | **R0** | Podsumowanie zmian Git |
| `study-pdf` | `builtin_lazy` | **R1 (R3 deps)** | Karty powtórek PDF z izolowaną zależnością `fpdf2` |

Rozszerzenia **Ultra** odblokowuje się za XP w Sklepie (*Ultra (XP)*). Cenę, saldo i odblokowanie sprawdza backend, także przy instalacji i aktualizacji. Po odblokowaniu instalacja przebiega jak zwykle: karta uprawnień i SHA-256. Odinstalowanie nie cofa odblokowania.

Budowanie deterministycznego katalogu `.aext`:
```cmd
backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
```

Więcej: [EXTENSIONS.md](EXTENSIONS.md) oraz [PLUGINS.md](PLUGINS.md).

---

## 7. Model bezpieczeństwa R0–R4 i prywatność

| Poziom | Zakres | Zasada |
|---|---|---|
| **R0** | Odczyt diagnostyki, plików w workspace, narzędzia offline | Automatycznie |
| **R1** | Zainstalowane programy (bez powłok i narzędzi administracyjnych), głośność, okna, timery, Playbooki | Automatycznie (wyłączalne w Ustawieniach) |
| **R2** | Zapis plików, ZIP, porządki w folderze, zwolnienie portu, blokada komputera, terminal z allowlisty, Screen Vision, Browser (odczyt), instalacja paczek R0–R1 | Wymaga zgody użytkownika lub sesji zaufanej |
| **R3** | Sandbox (zapis), klikanie UI, kończenie procesów (`dev-monitor`), wyłączenie komputera, czyszczenie TEMP i Kosza, paczki z `python_deps`/zapisem | **Zawsze** ręczne potwierdzenie (brak sesji zaufanej, brak zatwierdzania gestem) |
| **R4** | Krytyczne procesy Windows (`explorer.exe`, `csrss.exe`, `lsass.exe`…), SSRF (`127.0.0.1`), okna wrażliwe (Incognito, banki, menedżery haseł, UAC), rozszerzenia R4 | **Bezwarunkowa twarda blokada** |

- `session_token` istnieje wyłącznie w pamięci Rusta (`BackendState`) lub proxy Vite — **zero sekretów w frontendzie i puste `localStorage`**.
- Każdy tekst wysyłany do Google Gemini API przechodzi obowiązkowe maskowanie `redact_text`.
- **Zero cichej transmisji:** tryb uśpienia, Wake Word i Double Clap są domyślnie wyłączone i przetwarzają audio wyłącznie w RAM; kamera startuje wyłączona, a jej obraz jest przetwarzany wyłącznie lokalnie na CPU; Clipboard Quick Actions nie wysyła tekstu bez zgody R2.
- **Głosy Neural są usługą online:** gdy wybrany jest Marek lub Zofia, czytany na głos tekst (po `redact_text`) trafia do Microsoft (Edge TTS); przy Gemini TTS do Google, a przy ElevenLabs do ElevenLabs. Czytanie odpowiedzi jest domyślnie wyłączone, a głosy Supertonic 3, Windows SAPI5 i Piper nie wysyłają niczego. Lokalny klon XTTS-v2 dostaje tekst wyłącznie przez `127.0.0.1`.

Szczegóły: [SECURITY.md](SECURITY.md).

---

## 8. Uruchamianie i testy (Dev / Tauri / CI)

```cmd
:: Tryb developerski (FastAPI 127.0.0.1:8765 + Vite 127.0.0.1:5173)
scripts\dev.cmd

:: Natywna aplikacja Tauri 2
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
cargo run --manifest-path apps\desktop\src-tauri\Cargo.toml

:: Pełny zestaw testów
backend\.venv\Scripts\python.exe scripts\build_extension_catalog.py
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test -- --run
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

Ostatni pełny przebieg (Windows 11, grudzień 2026): `pytest` 1436 zaliczonych i 4 pominięte, `vitest` 571 zaliczonych, główny plik JS 414 kB.

---

## 9. Rozwiązywanie problemów (Windows 11)

| Problem | Przyczyna | Rozwiązanie |
|---|---|---|
| `npm.ps1 cannot be loaded` w PowerShell | `ExecutionPolicy: Restricted` | Używaj `npm.cmd` oraz `scripts\dev.cmd` zamiast skryptów `.ps1`. |
| `cargo is not recognized` | Brak `%USERPROFILE%\.cargo\bin` w PATH | Uruchom ponownie terminal po instalacji `rustup` lub dodaj katalog do `PATH`. |
| `HTTP 429` lub `HTTP 503` z Gemini API | Limit Free Tier / przeciążenie Google | AETHER automatycznie ponawia (`1s → 2s → 4s`); w razie potrzeby przełącz model w *Ustawienia → AI / Gemini*. |
| `Blokada R4` w Vision lub `/pick` | W obszarze jest okno Incognito, bank, menedżer haseł lub UAC | Zminimalizuj lub zamknij okno wrażliwe przed ponownym przechwyceniem. |
| Polskie polecenie jest zapisywane po angielsku | Język rozpoznawania ustawiony na angielski | *Ustawienia → Głos → Rozpoznawanie mowy* → *Polski*. |
| „Hej AETHER” nie wybudza | Zły lub wyciszony mikrofon albo zbyt niska czułość | W *Ustawienia → Głos i Audio* wybierz mikrofon i włącz **Pokaż poziom**. Jeśli pasek się rusza, użyj **Testuj wybudzanie (3 s)**, sprawdź, co usłyszał lokalny STT, i w razie potrzeby podnieś czułość. |
| Po starcie Windows AETHER się nie pojawia | Wpis autostartu wskazuje nieistniejący plik, wersję `debug` albo jest wyłączony w Menedżerze zadań | *Ustawienia → Ogólne → Napraw / wyczyść stary autostart*, potem włącz przełącznik ponownie w zainstalowanej wersji. |
| Lokalny klon XTTS-v2 milczy | Zewnętrzny serwer nie działa (AETHER go nie uruchamia) lub czeka na akceptację licencji modelu | W folderze serwera klonu uruchom `powershell -ExecutionPolicy Bypass -File start_voice_server.ps1`. Przeczytaj licencję Coqui i odpowiedz `y` albo ustaw wcześniej `COQUI_TOS_AGREED=1`. Pierwsze zdanie może trwać około 40 s. |
| AetherSpace lub Hand Steering nie włącza kamery | Brak opcjonalnych pakietów `opencv-python` / `mediapipe`, brak modelu dłoni lub kamera zajęta przez inny program | Zainstaluj `pip install opencv-python mediapipe` w `backend\.venv` i wybierz właściwy indeks kamery (`0`, `1`, `2`) w *Ustawienia → Wzrok i AR*. Model dłoni pobiera `scripts\media_setup.py`. |
| Double Clap reaguje zbyt łatwo lub wcale | Różna czułość mikrofonu / pogłos w pokoju | Dostosuj suwak **Czułość Double Clap** w *Ustawienia → Głos i Audio* (domyślnie `60%`). |
| Port `8765` zajęty | Poprzednia instancja backendu nie została zamknięta | Zamknij AETHER z System Tray (*Zakończ AETHER*) lub ustaw `AETHER_BACKEND_PORT`. |
