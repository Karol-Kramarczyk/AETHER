# AETHER 1.0 — Architektura bezpieczeństwa i prywatności (`SECURITY.md`)

Dokument opisuje model bezpieczeństwa, granice uprawnień **R0–R4**, ochronę sekretów oraz gwarancje prywatności systemu **AETHER 1.0 (Gemini-only, Tauri 2)**.

---

## 1. Podstawowa zasada: AI nie jest mechanizmem autoryzacji

Model **Google Gemini API** proponuje plan i parametry narzędzia, ale **nigdy nie wykonuje bezpośrednio poleceń powłoki ani kodu**. Każde działanie systemowe musi:
1. zostać zamapowane na jawnie zarejestrowane narzędzie w `ToolRegistry`;
2. przejść ścisłą walidację typowanych argumentów Pydantic (`ConfigDict(extra="forbid")`);
3. przejść walidację zakresu zasobów (`scope_validator`, ochrona przed path traversal, plikami sekretów, niezatwierdzonymi aplikacjami, blokada SSRF R4 i okien wrażliwych R4);
4. uzyskać decyzję oraz jednorazowy token zdolności z `PermissionManager` (R0–R4);
5. przejść niezależną weryfikację rezultatu (`verifier`) po wykonaniu.

Model AI nie może samodzielnie obniżać poziomu ryzyka, przekazywać flag omijających uprawnienia, uruchamiać narzędzi `R4` ani włączać sesji zaufanej.

---

## 2. Macierz poziomów ryzyka (R0–R4)

| Poziom | Zakres | Przykładowe narzędzia | Egzekwowana polityka w `PermissionManager` |
|---|---|---|---|
| **R0** | Odczyt bez zmian w systemie | `system.health_check`, `windows.system_info`, `windows.processes` (odczyt), `files.read`, `memory.search`, `vault.search`, `vault.list`, `system.briefing`, lista timerów, odczyty narzędzi z sekcji 2.1, wtyczki `R0` | Automatycznie w dozwolonym zakresie |
| **R1** | Niskie ryzyko, odwracalne | `windows.launch_app`, `windows.windows`, `windows.audio`, `computer.open_url`, `computer.media`, `reminders.manage` (zmiany), `vault.save`, `vault.export_markdown`, `windows.workspaces` (`undo_layout`), `voice.pause_listening`, `memory.save_playbook` | Automatycznie (można wyłączyć `r1_auto_allow` w Settings) |
| **R2** | Średnie ryzyko (zapis, terminal CLI, odczyt przeglądarki/UI, Screen Vision) | `files.write`, `notes.save`, `terminal.run_allowed`, `sandbox.run_ephemeral_script` (odczyt), `browser.agent` (odczyt), `windows.ui_automation` (odczyt), `vision.analyze_screen`, `computer.mouse`, `computer.type_text`, `computer.hotkey`, `computer.files` (zmiany), `vault.delete`, `free_port`, porządkowanie i ZIP, `clipboard.ai_action` (nigdy z sesji zaufanej) | Wymaga jednorazowego potwierdzenia użytkownika (wyłącznie ręczny klik) **albo** aktywnej sesji zaufanej |
| **R3** | Wysokie ryzyko (modyfikacja UI/plików/zewnętrzne formularze) | `notes.delete`, `sandbox.run_ephemeral_script` (`modifies_files=True`), `windows.ui_automation` (`click`/`type_text`), `browser.agent` (`click`/`fill_form`/`submit_form`), `power_action`, `clean_temp_execute` | **Zawsze** wymaga osobnego, ręcznego kliknięcia „Zatwierdź”. Nigdy sesja zaufana; **nigdy gest dłoni**; blokada replay (`ApprovalReplayError`) |
| **R4** | Krytyczne / zabronione | Zakończenie procesu krytycznego i `free_port` na jego porcie, OCR i zrzut okien haseł, banków i trybu prywatnego, SSRF (`127.0.0.1`, `169.254.169.254`, `file://`), okna wrażliwe (Incognito, KeePassXC/Bitwarden, banki, UAC), `system.elevated_maintenance` | **Bezwarunkowo zablokowane** — wykluczone z katalogu narzędzi LLM i zabronione dla wtyczek |

### 2.1. Narzędzia Windows (`backend/aether/tools/pc/`)

Pełna lista akcji i poziomów: [DOCUMENTATION.md](DOCUMENTATION.md#narzędzia-windows-11).

- **Poziom można tylko podnieść.** Narzędzie ma poziom bazowy najłagodniejszej akcji, a akcja go podnosi. Narzędzia z poziomem bazowym R0 nie trafiają do sesji zaufanej, więc ich akcje R2 zawsze pytają.
- **Wykonywane jest to, co było na karcie zgody.** Plan (lista przeniesień, wpisy ZIP, pliki do usunięcia, PID) jest trzymany w pamięci najwyżej 15 minut. Zmiana archiwum, Kosza lub procesu po zgodzie przerywa operację.
- **Programy:** tylko z menu Start i App Paths. Powłoki, hosty skryptów, narzędzia administracyjne, programy z sieci, z katalogu Windows (poza akcesoriami) i wymagające administratora są odrzucane.
- **Procesy:** `free_port` na procesie systemowym lub części AETHER-a to R4 bez możliwości zgody. Chronione są m.in. `csrss`, `lsass`, `wininit`, `services`, `smss`, `winlogon`, `svchost`, `dwm`, `explorer`, `audiodg`, `spoolsv`, `MsMpEng` i `SecurityHealthService`, każdy PID do 4 oraz sam backend.
- **Pliki:** Pulpit, Dokumenty, Pobrane, folder projektu i folder wskazany w ustawieniach. Linki są rozwiązywane przed sprawdzeniem; dane AETHER-a, klucze i foldery systemowe są niedostępne. Nic nie jest nadpisywane.
- **ZIP:** jeden wpis poza folderem docelowym, link lub nazwa zastrzeżona odrzuca całe archiwum. Limity: 5000 plików, 2 GB, stosunek kompresji 200. Rozmiar jest liczony także podczas zapisu.
- **Czyszczenie:** tylko pliki z `%TEMP%` starsze niż 24 godziny i niezmienione od podglądu albo cały Kosz, zawsze R3 z liczbą i rozmiarem.
- **Tekst z okna:** jeden zrzut jednego okna w RAM i lokalny OCR; okna haseł, banków i prywatne to R4.
- **Sieć:** jedyny wysyłany pakiet to ping do routera w sieci domowej.
- **Ustawienia Windows:** osiem adresów `ms-settings:` z zamkniętej listy.
- **Zgoda na scenę** jest jednorazowa i obejmuje dokładnie kroki i argumenty z karty. Każdy krok i tak przechodzi przez Permission Manager; R4 nie da się dodać do sceny ani zatwierdzić.
- **Testy projektu (`dev.run_checks`)** nie przyjmują poleceń. Są cztery stałe zestawy, uruchamiane jako lista argumentów bez powłoki, tylko w dozwolonym repozytorium i bez tokenu sesji w środowisku. Kill-Switch je przerywa.
- **Własny prompt** zmienia tylko styl. Uprawnienia sprawdza kod, więc żaden tekst w promptcie nie obniży poziomu ryzyka.
- **Skróty globalne:** powłoka rejestruje tylko skróty z zamkniętej listy, więc interfejs nie może przejąć dowolnego klawisza.

### 2.2. „Odmowa” tylko z prawdziwej decyzji

Odmowę zgłasza wyłącznie `PermissionManager` (R4) albo użytkownik, który odrzucił R2/R3. Prompt zabrania modelowi wymyślać odmowy; na niejasne polecenie odpowiada „Brak konkretnego celu. Podaj nazwę programu lub adres.”

### 2.3. Centrum Audytu

- Pokazuje dziennik `security_events` z filtrem R0–R4, liczbę zablokowanych prób R4 i liczbę ukrytych sekretów, bez ich treści.
- **Cofnij** to zwykłe narzędzie: przywrócenie plików wymaga zgody R2, a układu okien jest R1. Plan cofnięcia istnieje tylko w pamięci do zamknięcia AETHER-a.

---

## 3. Izolacja lokalnego API (`127.0.0.1`), Tauri IPC i Kill-Switch

- **Wyłącznie loopback:** `Settings.__post_init__` odrzuca każdy host inny niż `127.0.0.1`.
- **Zero-Secret Tauri IPC:** w natywnej aplikacji Tauri 2 losowy token sesyjny (32 bajty) istnieje wyłącznie w pamięci procesu Rust (`BackendState`) i jest wstrzykiwany przez komendy `aether_api_request` / `aether_api_stream`. W trybie `scripts\dev.cmd` token wstrzykuje wyłącznie serwer proxy Node/Vite. Token **nigdy** nie trafia do kodu przeglądarkowego, `VITE_*`, `localStorage`, `sessionStorage` ani logów.
- **Obrona warstwowa HTTP:** `LocalIsolationMiddleware` sprawdza nagłówki `Host`, `Origin` (tylko jawna lista lokalnych źródeł Vite/Tauri, bez wildcard `*`) oraz `Sec-Fetch-Site: cross-site` (HTTP 403), obok uwierzytelniania `Authorization: Bearer <token>` porównywanego w czasie stałym (`hmac.compare_digest`).
- **Globalny Kill-Switch (`Ctrl+Alt+F9`):** natychmiast wywołuje `POST /api/v1/system/kill-switch` — anuluje aktywne zadania, zabija podprocesy `python -I` Sandboxa, zamyka sesje Playwrighta, zatrzymuje sesję głosową oraz kamerę (AetherSpace i Hand Steering) i resetuje Orba do `idle`. Zatrzymuje też tryb uśpienia, TTS i rozpoczętą akcję na komputerze.

### Obsługa komputera (`backend/aether/computer/`)

- Aktywne okno jest sprawdzane **przed każdym pojedynczym zdarzeniem** (klik, znak, klawisz), nie tylko przed zadaniem.
- **Blokada R4:** menedżery haseł, bankowość, tryb prywatny, okna logowania, UAC i zabezpieczenia Windows, Rejestr, Menedżer zadań, Ustawienia, terminale, okno *Uruchamianie*, Start i wyszukiwarka, okna administratora lub nieznane oraz okna samego AETHER-a (nie może zatwierdzić własnej zgody).
- **Zablokowane treści i skróty:** sekrety, niszczące polecenia, `Delete`, `Alt+F4`, `Ctrl+W`, `Ctrl+Alt+*`, `Win+R/X/L`, `Ctrl+Shift+Esc/Enter` i podobne.
- **Zatrzymanie:** Kill-Switch, *Zatrzymaj* na kafelku, przesunięcie myszy w róg ekranu lub ręczne przejęcie myszy.
- **Dry Run** (*Settings → Uprawnienia*) pokazuje plan i nie wykonuje żadnego kroku.
- Operacje na plikach działają tylko w katalogu wskazanym przez użytkownika; domyślnie są wyłączone.
- Sceny przyjmują wyłącznie kroki R0/R1 z zamkniętej listy i każdy krok przechodzi przez `PermissionManager`.

---

## 4. Ochrona sekretów i maskowanie (`redact_text`)

- **Magazyn sekretów (`backend/aether/config/secrets.py`):** klucz Google Gemini API przechowywany jest poza repozytorium i poza bazą SQLite (systemowy `keyring` lub lokalny plik `secrets.json` z uprawnieniami `0o600`), przekazywany wyłącznie w nagłówku `x-goog-api-key` (nigdy w URL `?key=`).
- **Obowiązkowe maskowanie przed każdym wywołaniem Gemini API:** `GeminiProvider._redact_outbound` oraz `AIEngine.redact_for_cloud` automatycznie maskują token sesyjny, klucze `AIza...`, `ghp_...`, `github_pat_...`, `sk-...`, `AKIA...`, klucze prywatne PEM, tokeny JWT oraz wzorce haseł przed wysłaniem jakiegokolwiek tekstu do Google Gemini.
- **Redakcja logów:** filtr logowania (`logging_setup.py`) maskuje sekrety przed zapisem każdego rekordu logu.

---

## 5. Gwarancje prywatności sensorów i schowka

- **Wake Word i Double Clap (CPU):** domyślnie **wyłączone** (`wake_word_enabled=False`, `double_clap_enabled=False`). Przed wybudzeniem audio jest przetwarzane wyłącznie lokalnie w pamięci RAM (0 MB VRAM, brak nagrywania na dysk, brak wysyłki do chmury).
- **Tryb uśpienia «Hej AETHER»:** domyślnie wyłączony. Fragment mowy (do 2,5 s) rozpoznaje lokalny `faster-whisper small`; dźwięk i ostatnia rozpoznana fraza pozostają w RAM. Kill-Switch i *Wstrzymaj nasłuch* zamykają mikrofon i wyłączają tryb.
- **Kontekstowe paski Orba:** gdy pasek jest widoczny, powłoka czyta położenie kursora, stan przycisku myszy, zmianę aktywnego okna i czas ostatniego użycia wejścia (`GetCursorPos`, `GetLastInputInfo`). Nie ma haka klawiatury i żaden klawisz nie jest rozpoznawany ani zapisywany.
- **Skarbiec Notatek:** treść jest sprawdzana przed zapisem, a rozpoznane klucze, tokeny i hasła są zastępowane znacznikiem. Notatki są w lokalnej bazie bez szyfrowania. Notatka znaleziona przez AI może trafić do Gemini jako wynik narzędzia, po `redact_text`.
- **Miernik i test mikrofonu:** działają tylko na kliknięcie. Miernik odsyła do interfejsu sam poziom sygnału, bez dźwięku.
- **Rozszerzenie Drugi Mózg:** odczyt początków notatek, karteczki i rozmów wymaga zgody R2; mapa powstaje lokalnie, a treści wyglądające na sekrety są pomijane.
- **Kamera — AetherSpace i Hand Steering (MediaPipe Hands + OpenCV):** **zawsze startuje wyłączona** i działa wyłącznie po ręcznym włączeniu przez użytkownika. Obraz jest analizowany lokalnie na CPU; podgląd trafia tylko do okna AETHER przez uwierzytelnione API na `127.0.0.1`, bez wysyłki do chmury i bez zapisu klatek na dysk. Naraz kamery używa jeden tryb. `Esc`, Kill-Switch, przełączenie trybu, opuszczenie sceny i 5 sekund bez odbioru podglądu zwalniają urządzenie.
- **Gesty nie dają uprawnień:** żaden gest nie zatwierdza zgody R2–R4 ani nie klika w Windows; może co najwyżej odrzucić zgodę. Gesty AetherSpace działają tylko wewnątrz sceny, a przewijanie i ruch kursora w Hand Steering są blokowane nad oknami wrażliwymi (R4).
- **Screen Vision (`vision.analyze_screen`, R2):** brak nagrywania ekranu w tle (`background_recording=False`), brak cichego zapisu na dysk (`save_screenshot=False`). Przed każdym zrzutem ekranu lub aktywnego okna weryfikowana jest denylista R4 okien wrażliwych (Incognito, menedżery haseł, bankowość, UAC) — w razie dopasowania zrzut jest natychmiast blokowany przed przechwyceniem i wysłaniem.
- **Mikrofon i mowa:** strumień mikrofonu jest otwarty tylko podczas sesji lub po włączeniu wybudzania; mowa jest rozpoznawana lokalnie (`faster-whisper`), a rozpoznany tekst przechodzi tę samą kontrolę R0–R4 co polecenie wpisane ręcznie. Głosy **Neural** (Marek i Zofia) wysyłają czytany tekst do usługi Microsoft (Edge TTS, `edge-tts`); wcześniej `redact_text` maskuje w nim sekrety, a dźwięk jest dekodowany wyłącznie w RAM. Gemini TTS i ElevenLabs działają na tych samych zasadach, a ich klucze są tylko w `SecretStore`. Domyślny głos Supertonic 3 oraz Windows SAPI5 i Piper nie używają internetu (Supertonic i Piper tylko raz pobierają model, po kliknięciu; pliki Supertonic mają przypiętą wersję i sumy SHA-256). Lokalny klon XTTS-v2 to osobny serwer użytkownika: adapter przyjmuje wyłącznie adres `http://127.0.0.1` lub `http://localhost` (z portem), łączy się zawsze z `127.0.0.1`, pomija proxy i przekierowania, a AETHER nigdy sam nie uruchamia tego serwera. Mowa uruchamia się tylko po włączeniu czytania odpowiedzi albo na żądanie.
- **Dokumenty (`/api/v1/documents`):** odczyt odbywa się w izolowanym podprocesie `python -I`, bez wykonywania zawartości pliku; treść pozostaje w pamięci RAM (maks. 3 pliki, 30 minut). Wysłanie zamaskowanego tekstu do Gemini wymaga zgody `consent_cloud` (R2) — bez niej backend zwraca `403`.
- **Clipboard Quick Actions:** domyślnie **wyłączone**. Lokalny monitor schowka nigdy nie wysyła tekstu do Gemini API — transmisja (z obowiązkowym `redact_text`) następuje wyłącznie po wybraniu akcji **i** osobnej zgodzie R2 na kafelku zadania. Zatwierdzany tekst jest dokładnie tym, który zostanie wysłany.
- **Historia schowka:** domyślnie **wyłączona**. Najwyżej 20 tekstów w pamięci RAM backendu, nigdy na dysku ani w `localStorage`; wyłączenie, *Wyczyść historię* i zamknięcie AETHER-a usuwają wszystko.
  - W całości **pomijane** (nie maskowane) są teksty wyglądające na klucze, tokeny, hasła lub numery kart (`config/secret_scan.py`), teksty oznaczone przez program jako prywatne oraz skopiowane z okna R4 lub do 5 s po jego opuszczeniu. Hasła wyglądającego jak zwykłe słowo filtr nie rozpozna.
  - Akcja AI na wpisie wymaga zgody R2. Do 300 znaków zamaskowanego tekstu zostaje wtedy w dzienniku zgód w lokalnej bazie.
- **Wycinek ekranu:** okna wrażliwe (R4) są sprawdzane przed zrzutem. Obraz pozostaje w RAM (`save_screenshot=False`), OCR działa lokalnie, a wysłanie do Gemini wymaga zgody R2.
- **Prywatny dziennik zgód schowka:** po włączeniu w *Settings → Ogólne i Orb* dziennik R2 zawiera tylko nazwę akcji i liczbę znaków. Zgoda nadal jest wymagana.
- **Własne pliki (`/ask-docs`, SQLite FTS5):** indeksowane są tylko wskazane foldery (najwyżej 10; pliki do 1 MB). Foldery systemowe, `AppData`, `.ssh`, `.env`, klucze i pliki o nazwach sugerujących sekrety są zablokowane. Wiersz wyglądający na sekret nie trafia ani do indeksu, ani do wyniku. Fragmenty wychodzą do Gemini po zgodzie R2 i są dokładnie tymi, które pokazano. Indeks pozostaje w lokalnej bazie i zawiera tekst plików bez szyfrowania.
- **Obrazy i kod (przeciągnij i upuść):** pozostają w RAM. OCR działa lokalnie, a wysłanie obrazu lub zamaskowanego kodu do Gemini wymaga zgody R2. Na obrazie sekretów nie da się zamaskować.
- **Upuszczanie plików na okno:** samo upuszczenie niczego nie wysyła; zgoda na chmurę jest domyślnie odznaczona.
- **Cofanie usuniętej rozmowy:** ostatnia usunięta rozmowa pozostaje do 60 s w pamięci RAM backendu, potem nie da się jej przywrócić.
- **Rutyny:** wykonują tylko cztery stałe akcje R0/R1; model AI nie może zaplanować dowolnego polecenia.
- **`duplicate-finder`:** niczego nie usuwa ani nie nadpisuje. Przeniesienie do kwarantanny i cofnięcie wymagają zgody R2, a co najmniej jeden plik z każdej grupy zostaje na miejscu.
- **`git-scribe`:** uruchamia tylko stałe polecenia odczytu Git. Wiersze wyglądające na sekrety są zastępowane przed opisem, a wysłanie zmian do Gemini wymaga zgody R2.
- **`/ocr`:** ta sama blokada R4 co wycinek ekranu, lokalny Tesseract i schowek. Nie używa Gemini i nie zapisuje obrazu.
- **`/voice-note`:** mikrofon włącza się tylko po komendzie lub kliknięciu, najdłużej na 60 s. `Esc` i *Stop* kończą nagranie, a Kill-Switch je odrzuca. Dźwięk jest tylko w RAM, a tekst znika po 10 minutach, jeśli nie zostanie zapisany.
- **Powiadomienia:** tekst jest maskowany i pozostaje w lokalnej bazie. „Nie przeszkadzać” wycisza dymki i mowę, ale nie zgody ani blokady.
- **Kopia danych:** plik JSON powstaje z listy dozwolonych pól. Nie zawiera kluczy, tokenów, rozmów, dzienników, włączonych wtyczek ani uprawnień, a wpisy wyglądające na sekrety są pomijane. Import niczego nie usuwa i nie może rozszerzyć uprawnień. Notatki w pliku nie są zaszyfrowane.
- **Porównanie z lokalnym modelem:** łączy się tylko z Ollamą na `127.0.0.1`.
- **Efekty głosu i pierścień audio** działają lokalnie; do interfejsu trafia tylko poziom głośności, nie dźwięk.

---

## 6. Bezpieczeństwo systemu wtyczek (`packages/plugin-sdk/`, `aether/plugins/`)

- Nowe wtyczki zawsze startują jako wyłączone (`disabled`). Aktywacja wymaga kolejno: **Walidacji AST i manifestu v1.0 → Testów izolowanych `python -I` → Ręcznej akceptacji SHA-256 → Włączenia**.
- Każda modyfikacja plików po akceptacji natychmiast oznacza wtyczkę jako `tampered`, wyłącza ją i wyrejestrowuje narzędzia z `ToolRegistry`.
- Wtyczki wykonują się w osobnym podprocesie `python -I` (`shell=False`) z okrojonym środowiskiem (bez `AETHER_SESSION_TOKEN` i kluczy API), timeoutem 5 s i limitem wyjścia 64 KB.
- **Usługi hosta (`plugins/host_api.py`):** wbudowana wtyczka nie dostaje procesów, bazy ani sieci. Może poprosić o usługę z zamkniętej listy; backend sprawdza właściciela, manifest zaakceptowany przez użytkownika i minimalny poziom ryzyka, którego manifest nie może obniżyć.
- **Ochrona SSRF (`plugins/host/netguard.py`):** RSS łączy się wyłącznie z adresami publicznymi. Nazwa jest rozwiązywana raz, połączenie idzie do sprawdzonego adresu IP, a każde przekierowanie jest sprawdzane ponownie (maks. 3, 2 MB). Klipper przyjmuje tylko adres IPv4 z sieci domowej (RFC 1918) i wysyła wyłącznie zapytania odczytu.
- **`dev-ports`** zamyka proces dopiero po zgodzie R2; procesy systemowe i sam AETHER są chronione. Kalkulator nie używa `eval()`.
- **`sqlite-inspector`:** plik otwierany jest w trybie `mode=ro`, a autoryzator SQLite przepuszcza wyłącznie czytanie jednego `SELECT`. Limity to 200 wierszy i 5 s. Baza AETHER-a jest niedostępna.
- **`file-organizer`:** bez zgody pokazuje tylko podgląd. Po zgodzie R2 wykonuje dokładnie ten podgląd: zmienia nazwy wewnątrz wskazanego folderu, niczego nie usuwa ani nie nadpisuje. Ostatnie przeniesienie można cofnąć do zamknięcia AETHER-a. Duplikaty są przenoszone, a nie kasowane.
- **`http-scratchpad`:** korzysta z ochrony SSRF i nie podąża za przekierowaniami. Backend AETHER-a jest zawsze zablokowany, a inne usługi `localhost` wymagają osobnego ustawienia. POST, PUT, PATCH i DELETE wymagają zgody R2; odpowiedź na nie zostaje w lokalnej historii zadań, po zamaskowaniu sekretów.
- **`regex-log-tailer`** maskuje sekrety, a wyrażenie działa najwyżej 2 s. **`net-pulse`** sprawdza tylko hosty z ustawień, każdy na jednym porcie. Hasło Wi-Fi w **`qr-barcode-lab`** nie jest zapisywane.
- **Jawne ograniczenie:** izolowany podproces `python -I` z walidacją AST nie zastępuje pełnego OS sandboxa/kontenera dla celowo złośliwego kodu — aktywuj wyłącznie zweryfikowane wtyczki ze znanych źródeł.
