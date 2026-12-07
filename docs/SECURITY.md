# AETHER — Architektura bezpieczeństwa i audyt (`SECURITY.md`)

Dokument opisuje model bezpieczeństwa, egzekwowane granice uprawnień, ochronę sekretów oraz znane ograniczenia systemu **AETHER 1.0** (zgodnie z `README.md` §10, §11, §19.3).

---

## 1. Podstawowa zasada: AI nie jest mechanizmem autoryzacji

Model językowy (lokalny Ollama ani opcjonalny chmurowy Gemini) **nigdy nie wykonuje dowolnych poleceń powłoki ani kodu**. Każde działanie systemowe musi:
1. zostać zamapowane na jawnie zarejestrowane narzędzie w `ToolRegistry`;
2. przejść ścisłą walidację typowanych argumentów Pydantic (`ConfigDict(extra="forbid")`);
3. przejść walidację zakresu zasobów (`scope_validator`, ochrona przed path traversal, plikami sekretów, niezatwierdzonymi aplikacjami i komendami spoza allowlisty);
4. uzyskać decyzję i jednorazowy token zdolności z `PermissionManager` (R0–R4);
5. przejść niezależną weryfikację rezultatu (`verifier`) po wykonaniu.

Model AI nie może samodzielnie obniżać poziomu ryzyka, przekazywać flag omijających uprawnienia (`bypass_approval`, `auto_approve` itd.), uruchamiać narzędzi `R4` ani włączać sesji zaufanej.

---

## 2. Macierz poziomów ryzyka (R0–R4)

| Poziom | Znaczenie | Przykładowe narzędzia | Egzekwowana polityka w `PermissionManager` |
|---|---|---|---|
| **R0** | Odczyt bez zmiany stanu systemu | `system.health_check`, `system.collect_diagnostics`, `tools.list_registered`, `windows.system_info`, `files.search`, `files.read`, `memory.search`, pluginy `R0` | Automatycznie w dozwolonym zakresie; brak możliwości modyfikacji plików. |
| **R1** | Niskie ryzyko, ograniczone, odwracalne | `notes.list`, `windows.launch_app` (allowlista), `memory.remember` (z blokadą sekretów), `vision.analyze_screen` (wyłącznie lokalnie, bez chmury/zapisu) | Automatycznie tylko jeśli użytkownik nie wyłączył `r1_auto_allow`; w przeciwnym razie wymaga potwierdzenia. |
| **R2** | Średnie ryzyko (modyfikacja danych lub terminal CLI) | `notes.save`, `files.write` (z kopią `.bak`), `terminal.run_allowed` (`shell=False`, jawna allowlista) | Wymaga jednorazowego potwierdzenia użytkownika **albo** aktywnej, ograniczonej czasowo i zakresowo **sesji zaufanej**. |
| **R3** | Wysokie ryzyko (destrukcyjne / zewnętrzne) | `notes.delete` | **Zawsze** wymaga osobnego, jawnego potwierdzenia dla konkretnej operacji. Nigdy nie podlega sesji zaufanej; blokada ponownego użycia zgody (`ApprovalReplayError`). |
| **R4** | Krytyczne / administracyjne | `system.elevated_maintenance` | **Bezwarunkowo zablokowane** w domyślnej konfiguracji; wykluczone z katalogu narzędzi LLM i zabronione dla pluginów. |

---

## 3. Izolacja lokalnego API (`127.0.0.1` + Auth + Host + CSRF)

Obrona warstwowa backendu FastAPI (`backend/aether/api/security.py`, `config/settings.py`):
- **Wyłącznie loopback:** `Settings.__post_init__` odrzuca każdy host inny niż `127.0.0.1` (blokada `0.0.0.0` oraz interfejsów LAN).
- **Uwierzytelnianie tokenem sesyjnym:** wszystkie endpointy poza minimalnym `/health` wymagają nagłówka `Authorization: Bearer <token>` porównywanego w czasie stałym (`hmac.compare_digest`).
- **Ochrona przed DNS rebindingiem:** `LocalIsolationMiddleware` weryfikuje nagłówek `Host` wobec ścisłej listy lokalnej (`127.0.0.1`, `localhost`).
- **Ochrona przed CSRF (nie polegamy na samym CORS):** `LocalIsolationMiddleware` odrzuca nieautoryzowane nagłówki `Origin` oraz żądania z `Sec-Fetch-Site: cross-site` (HTTP 403). `CORS` nie zezwala na `allow_credentials=True` ani wildcard `*`.
- **Brak sekretów we frontendzie:** jednorazowy token sesyjny wstrzykiwany jest wyłącznie po stronie procesu proxy Node/Vite; nie trafia do kodu przeglądarkowego, zmiennych `VITE_*`, `localStorage` ani `sessionStorage`.

---

## 4. Zarządzanie sekretami i redakcja logów

- **Magazyn sekretów (`backend/aether/config/secrets.py`):** klucze API opcjonalnej chmury (np. Google Gemini) przechowywane są poza repozytorium i poza bazą SQLite — w systemowym `keyring` lub pliku `secrets.json` z uprawnieniami `0o600` w katalogu danych aplikacji (`%LOCALAPPDATA%\AETHER\data\secrets` / `~/.local/share/AETHER/data/secrets`).
- **Nagłówek zamiast URL:** klucz Google Gemini przekazywany jest wyłącznie w nagłówku HTTP `x-goog-api-key` — nigdy w parametrze query `?key=`.
- **Automatyczna redakcja (`backend/aether/config/logging_setup.py`):** filtr logowania maskuje `Bearer ...`, `Authorization`, `X-AETHER-Token`, `x-goog-api-key`, `?key=`, wzorce `token/api_key/secret/password` oraz surowe klucze `AIza...`.
- **Blokada sekretów w pamięci i Vision:** `MemoryManager` odrzuca zapis haseł/kluczy/tokenów (HTTP 422), a `VisionAnalyzer` redaguje tekst OCR przed budowaniem obserwacji i zapytań do lokalnego AI.

---

## 5. Gwarancje prywatności modułów Voice i Vision

- **Voice Engine (Etap 8):**
  - Mikrofon jest **domyślnie wyłączony** na starcie i po restarcie (`session_active=False`, `microphone_active=False`).
  - Brak `wake word` (`wake_word_enabled=False` na stałe).
  - Aktywacja wyłącznie przez jawny push-to-talk; zamknięcie sesji, wyłączenie głosu lub zamknięcie backendu (`lifespan finally`) zawsze przerywa odtwarzanie i zwalnia zasoby audio.
- **Vision (Etap 9):**
  - Brak nagrywania ekranu w tle (`background_recording=False` na stałe).
  - Brak domyślnej wysyłki zrzutów do chmury (`cloud_upload_default=False`) — nawet gdy Gemini jest aktywny w czacie, analiza Vision z `allow_cloud=False` pozostaje w 100% lokalna.
  - Zrzuty nie są domyślnie zapisywane na dysku (`save_screenshot=False`) ani nigdy w bazie SQLite.
  - Narzędzie `vision.analyze_screen` (R1) bezwarunkowo odrzuca `allow_cloud=True` oraz `save_screenshot=True`.

---

## 6. Bezpieczeństwo systemu pluginów i znane ograniczenia

- **Brak samo-aktywacji:** nowo wykryte pluginy są zawsze wyłączone (`disabled`). Aktywacja wymaga kolejno: walidacji manifestu v1.0 i AST → testów izolowanych → jawnej akceptacji użytkownika dla bieżącego `SHA-256` → włączenia.
- **Walidacja statyczna AST (`validator.py`):** blokuje `admin=true`, `risk_level="R4"`, path traversal, brak `run_tool`, niebezpieczne moduły/wywołania (`subprocess`, `ctypes`, `winreg`, `eval`, `exec`, `compile`, `__import__`, `importlib`, `pickle`, `os.system`, `shutil.rmtree`), niedeklarowane moduły sieciowe oraz wszelkie importy `aether.*`.
- **Ochrona integralności (`SHA-256`):** modyfikacja plików po akceptacji automatycznie oznacza plugin jako `tampered`, wyłącza go i natychmiast wyrejestrowuje jego narzędzia z `ToolRegistry`.
- **Izolowany podproces (`runner.py`):** uruchomienie przez `python -I` (`shell=False`) z okrojonym środowiskiem (bez `AETHER_SESSION_TOKEN` i kluczy API), timeoutem 5 s i limitem wyjścia 64 KB.

### Jawne ograniczenie izolacji (README.md §11.3)
> Uruchomienie pluginu w osobnym podprocesie Python (`-I`) z walidacją AST **nie stanowi pełnej piaskownicy na poziomie systemu operacyjnego** (OS sandbox / AppContainer / kontener) dla celowo złośliwego lub niezaufanego kodu. Użytkownik powinien akceptować wyłącznie zweryfikowane rozszerzenia ze znanych źródeł.

---

## 7. Audyt automatyczny

Wszystkie 10 wymagań bezpieczeństwa z `README.md` §19.3 są weryfikowane automatycznie w `backend/tests/test_security_audit_1_0.py` wraz z testami modułowymi (`test_api_security.py`, `test_tools_and_permissions.py`, `test_windows_control.py`, `test_llm_first_routing.py`, `test_gemini_cloud_provider.py`, `test_voice_engine.py`, `test_vision.py`, `test_plugins.py`).
