<p align="center">
  <img src="docs/assets/hero-banner.svg" alt="AETHER 1.0 — Smoked Optical Glass Desktop Operator" width="100%" />
</p>

<p align="center">
  <strong>Lekki, natywny operator Windows 11 w estetyce Smoked Optical Glass — z lokalnym wykonaniem, Sklepem rozszerzeń <code>.aext</code> i twardą bramką bezpieczeństwa R0–R4.</strong>
</p>

<p align="center">
  <code>Windows 11</code> · <code>Tauri 2</code> · <code>React 19</code> · <code>FastAPI</code> · <code>Python 3.13</code> · <code>SQLite v14</code> · <code>Local-First</code> · <code>R0–R4 Security</code>
</p>

---

### Dlaczego AETHER 1.0?

| Filar | Co dostajesz od razu |
|---|---|
| **Smoked Optical Glass & Senny Orb** | Bezramkowy, przeciągalny Floating Orb w System Tray, dwa motywy (*Obsidian Glass* i bezblurowy *Obsidian Matte* dla 4 GB VRAM), senny tryb nocny/bezczynności oraz automatyczne **auto-DND** podczas pełnoekranowych gier i aplikacji. |
| **AETHER Basic + Extension Store (`.aext`)** | Ultralekki rdzeń (**< 500 kB JS**) z leniwym ładowaniem `/pick` (Color Picker & Linijka), Scratchpadem (`/karteczka`), Skarbcem Notatek (`/note`), Web Audio Ambientem, Personami i XP — rozbudowywany o 15 paczek `.aext`, w tym 4 rozszerzenia **Ultra** odblokowywane za XP (izolowane `sandbox_html` lub panele ładowane na żądanie, weryfikacja SHA-256, instalacja zbiorcza). |
| **Głos „Hej AETHER” & Dźwięki szkła** | Lokalne wybudzanie na CPU (**„Hej AETHER”** + krótki alias **„AETHER”**, Double Clap, `Ctrl+Shift+Space`), **dwustopniowe rozpoznawanie mowy** (szybki profil wybudzania `tiny`/`beam 1` + wielojęzyczny **`faster-whisper small`** do aktywnych komend po polsku i angielsku), przerywanie AETHER-owi w pół zdania, domyślny darmowy głos lokalny **Supertonic 3** (`M1`, bez internetu i limitów; zapasowo Windows SAPI5), opcjonalnie Gemini TTS oraz opcjonalny zewnętrzny mostek XTTS-v2 (0 MB VRAM w rdzeniu). Wybór mikrofonu z miernikiem poziomu na żywo. |
| **Polski i angielski** | Język z wyboru w Ustawieniach, z instalatora albo z Windows. Angielski słownik ładuje się tylko wtedy, gdy jest potrzebny. |
| **Osobowość „Protokół” i 13 narzędzi Windows 11** | Domyślny, formalny styl meldunku (do zmiany w *Ustawienia → AI*). Programy po nazwie, okna i dwa monitory, dźwięk programów, zasilanie, porty, ZIP, porządki w folderze i czyszczenie TEMP — każde polecenie przez bramkę R0–R4. |
| **Paski Orba, timery, notatki, HUD i audyt** | Przy poleceniach o głośności, timerach czy muzyce obok Orba na chwilę wysuwa się wąski pasek, który znika, gdy zajmiesz się czym innym. Do tego Pomodoro, notatki z wyszukiwaniem pełnotekstowym, stan komputera na żywo i historia działań z **trwałym cofaniem w SQLite** (działa także po restarcie). |
| **Prywatność Local-First & Bramka R0–R4** | `session_token` wyłącznie w pamięci Rusta, **puste `localStorage`**, obowiązkowe `redact_text` przed wysłaniem tekstu do Gemini, twarda blokada **R4** okien wrażliwych i procesów Windows oraz globalny Kill-Switch **`Ctrl+Alt+F9`**. |

---

### Szybki start w 3 krokach (Windows 11)

```cmd
:: 1. Utwórz dedykowane środowisko Python 3.13 i zainstaluj backend
py -3.13-64 -m venv backend\.venv && backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

:: 2. Zainstaluj zależności frontendu (PowerShell Restricted -> używaj npm.cmd)
npm.cmd --prefix apps\desktop ci

:: 3. Uruchom AETHER (lokalny FastAPI 127.0.0.1:8765 + UI 127.0.0.1:5173)
scripts\dev.cmd
```

> Klucz Google Gemini API dodasz lokalnie w **Ustawienia → AI / Gemini** (zapisywany wyłącznie w lokalnym magazynie sekretów, nigdy w przeglądarce ani w bazie SQLite).

---

### Architektura: lekki Core Basic + izolowany Sklep `.aext`

<p align="center">
  <img src="docs/assets/architecture-strip.svg" alt="Architektura AETHER 1.0: Core Basic, Extension Store .aext, Security R0-R4" width="100%" />
</p>

| Warstwa | Zawartość | Koszt w bundlu Core / VRAM |
|---|---|---|
| **AETHER Basic (Core)** | Czat (Gemini + porównanie z Ollamą), Floating Orb, tryby `/rubberduck`, `/roast-code`, `/decide`, `/persona`, `/pick`, Scratchpad `/karteczka`, Skarbiec `/note`, `/timer`, `/hud`, `/briefing`, `/audit`, Ambient Audio, Rutyny, `Ctrl+K`, uprawnienia R0–R4 | **< 500 kB JS** · **0 MB VRAM** |
| **Sklep rozszerzeń (`.aext`)** | `dev-monitor` (R3), `offline-inspector`, `regex-cron-lab`, `arcade-timer`, `ear-circle`, `maker-calc`, `blitz-notes`, `reflex-pulse`, `duplicate-finder`, `git-scribe`, `study-pdf` — suma kontrolna **SHA-256**, instalacja pojedyncza lub zbiorcza (*Zaznacz wszystkie*) | **0 kB w Core JS** (osobna ramka lub leniwy chunk) |

---

### Wypróbuj

| Wpisz lub zrób | Co się stanie |
|---|---|
| Klik / dwuklik na Orbie | Pasek szybkich poleceń / pełny czat |
| `/timer 10m herbata` · `/timer pomodoro` | Timer z odliczaniem przy Orbie i w górnym pasku · praca 25 min, przerwa 5 min |
| `/note dodaj <tekst>` · `/note szukaj <słowo>` | Zapis w lokalnym Skarbcu Notatek · wyszukiwanie |
| `/hud` · `/briefing` · `/audit` | Zasoby na żywo · krótki meldunek · historia narzędzi i cofanie |
| `/pick` | Kolor piksela (`#HEX`, `RGB`, `HSL`) i pomiar odległości w pikselach |
| `/decide React \| Vue \| Svelte` | Plusy, minusy, ryzyka i werdykt |
| `/rubberduck <problem>` | Pytania naprowadzające zamiast gotowej odpowiedzi |
| *raport systemu* · *odpal discorda* · *uporządkuj pobrane* | Odczyt (R0), uruchomienie (R1), plan przeniesień do zatwierdzenia (R2) |
| `/mute` · `Ctrl+Shift+M` | Wycisza mikrofon w całym Windows i nasłuch AETHER-a |
| *tryb gry* · *tryb nocny* · *powrót do normy* | Scena z kilkoma krokami i jedną zgodą na całość |
| `Ctrl+K` · `/help` | Szukanie wszędzie · ściąga ze skrótami i komendami |
| `Ctrl+Alt+F9` | Kill-Switch: zatrzymuje zadania, głos i kamerę |

### Uprawnienia w skrócie

| Poziom | Przykład | Zasada |
|---|---|---|
| **R0–R1** | Odczyt stanu, timer, głośność | Automatycznie |
| **R2** | Zapis pliku, blokada komputera, zwolnienie portu | Twoja zgoda |
| **R3** | Wyłączenie komputera, czyszczenie TEMP | Zawsze osobne, ręczne potwierdzenie |
| **R4** | Procesy Windows, okna banków i menedżerów haseł | Zawsze zablokowane |

### Testy

```cmd
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test -- --run
npm.cmd --prefix apps\desktop run build
cargo check --manifest-path apps\desktop\src-tauri\Cargo.toml
```

Ostatni pełny przebieg (1.0.0 RC, grudzień 2026): `vitest` **572/572** zaliczonych, główny plik JS **414.02 kB**, `cargo check` **0 błędów i 0 ostrzeżeń**, `pytest` (środowisko Linux CI bez pakietów wyłącznie Windows/Supertonic): **1369 zaliczonych**, 4 pominięte (13 testów specyficznych dla Windows/Supertonic wymaga uruchomienia na Windows 11).

---

<p align="center">
  <strong>Dokumentacja:</strong>
  <a href="CHANGELOG.md">Changelog 1.0.0</a> ·
  <a href="docs/DOCUMENTATION.md">Pełna dokumentacja</a> ·
  <a href="docs/EXTENSIONS.md">Sklep rozszerzeń (.aext)</a> ·
  <a href="docs/PLUGINS.md">Plugin SDK</a> ·
  <a href="docs/SECURITY.md">Bezpieczeństwo R0–R4</a> ·
  <a href="docs/ARCHITECTURE.md">Architektura</a> ·
  <a href="docs/DEVELOPMENT.md">Development &amp; Testy</a>
</p>
