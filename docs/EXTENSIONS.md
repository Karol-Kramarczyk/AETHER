# AETHER — Architektura Basic (Core) + Extension Store (`EXTENSIONS.md`)

AETHER 1.0 działa w architekturze dwuwarstwowej:

1. **AETHER Basic (Core):** lekki rdzeń desktopowy (UI 3-strefowe, Floating Orb, Czat, Gemini / Ollama, głos Gemini TTS + Windows SAPI5, uprawnienia R0–R4, Historia, Rutyny/Brief, Ustawienia, Menedżer i Sklep rozszerzeń). Rdzeń **nie wymaga** ciężkich bibliotek (`torch`, `XTTS-v2`, `mediapipe`, `opencv-python`, `fpdf2`, `pytesseract`).
2. **Extension Store (Sklep rozszerzeń):** oddzielne, instalowalne paczki rozszerzeń z własnym manifestem, weryfikacją sumy kontrolnej **SHA-256**, deklaracją uprawnień, opcjonalnymi zależnościami Pythona w izolowanym folderze oraz bezpiecznym UI (`declarative`, `sandbox_html`, `builtin_lazy`).

> **Zgodność wsteczna:** format rozszerzeń jest w pełni kompatybilny z istniejącymi wtyczkami w `plugins/` oraz zamkniętym katalogiem usług hosta w `backend/aether/plugins/host_api.py`.

---

## 1. Format paczki rozszerzenia (`.aext` / `.zip`)

Paczka rozszerzenia to standardowe archiwum ZIP (zalecane rozszerzenie `.aext` lub `.zip`) bez dowiązań symbolicznych (symlinków) i bez ścieżek uciekających poza katalog główny archiwum.

```text
my-extension-1.0.0.aext (ZIP)
├── manifest.json       # Wymagany: metadane, uprawnienia, zależności, tryb UI
├── plugin.py           # Opcjonalny (gdy entry_backend != null): logika narzędzi (python -I)
└── ui/
    └── index.html      # Opcjonalny (gdy ui_mode == "sandbox_html"): izolowane UI
```

### 1.1. Schemat `manifest.json` (wersja `2.0`, wstecznie zgodna z `1.0`)

| Pole | Typ | Wymagane | Opis |
|---|---|---|---|
| `schema_version` | `"2.0"` \| `"1.0"` | nie (domyślnie `"2.0"`) | Wersja schematu manifestu. |
| `id` | `string` (`^[a-z0-9][a-z0-9-]{1,48}$`) | tak | Unikalny identyfikator rozszerzenia. |
| `name` | `string` | tak | Czytelna nazwa wyświetlana w Sklepie i Menedżerze. |
| `version` | `string` (SemVer) | tak | Wersja paczki, np. `"1.0.0"`. |
| `category` | `"productivity"` \| `"dev"` \| `"hobby"` \| `"ai_media"` \| `"system"` | tak | Kategoria w Sklepie. |
| `description` | `string` | tak | Krótki opis funkcji dla użytkownika. |
| `min_aether_version` | `string` | nie (domyślnie `"1.0.0"`) | Minimalna wymagana wersja rdzenia AETHER. |
| `max_risk` | `"R0"` \| `"R1"` \| `"R2"` \| `"R3"` \| `"R4"` | tak | Maksymalny poziom ryzyka narzędzi paczki (`R4` jest zawsze blokowane). |
| `permissions` | `string[]` | tak | Lista deklarowanych uprawnień: `fs_read`, `fs_write`, `network`, `subprocess`, `os_control`, `gpu_optional`. |
| `host_services` | `string[]` | nie | Opcjonalna lista usług hosta z `backend/aether/plugins/host_api.py` (wyłącznie dla paczek zweryfikowanych). |
| `python_deps` | `string[]` | nie | Lista pakietów PyPI instalowanych wyłącznie do izolowanego `site-packages` rozszerzenia (nigdy do `backend\.venv` Core). |
| `python_deps_size_mb` | `number` | nie | Szacowany rozmiar zależności Pythona na dysku (MB), pokazywany w karcie uprawnień przed instalacją. |
| `ui_mode` | `"declarative"` \| `"sandbox_html"` \| `"builtin_lazy"` | tak | Sposób renderowania interfejsu rozszerzenia. |
| `entry_backend` | `string \| null` | nie | Względna ścieżka pliku Pythona w paczce (np. `"plugin.py"`). |
| `entry_ui` | `string \| null` | nie | Względna ścieżka pliku HTML dla `sandbox_html` (np. `"ui/index.html"`). |
| `heavy` | `boolean` | nie | Czy rozszerzenie wymaga ciężkich zależności lub zasobów. |
| `heavy_label` | `string \| null` | nie | Krótka etykieta na karcie Sklepu, np. `"Wymaga mediapipe"` lub `"Wymaga fpdf2"`. |
| `sha256` | `string` (64 hex) | w katalogu | Suma kontrolna SHA-256 całego pliku `.aext`/`.zip`. |
| `size_bytes` | `integer` | w katalogu | Rozmiar archiwum w bajtach. |
| `name_en`, `description_en`, `heavy_label_en` | `string \| null` | nie | Teksty pokazywane w Sklepie po angielsku. |
| `xp_cost` | `integer` | nie | Cena odblokowania w XP. Dla pakietów Ultra obowiązuje cena zapisana w backendzie. |
| `host_services` | `string[]` | nie | Usługi hosta, o które może prosić ramka (patrz `host_action`). |
| `tools` | `object[]` | nie | Opcjonalna deklaracja narzędzi zgodna z `PluginToolManifest` (v1.0). |

---

## 2. Katalog rozszerzeń (`catalog/catalog.json`) i źródła

Katalog indeksowy zawiera listę dostępnych paczek oraz modułów opcjonalnych:

```json
{
  "schema_version": "1.0",
  "generated_at": "2026-12-30T00:00:00Z",
  "extensions": [
    {
      "id": "duplicate-finder",
      "name": "Wyszukiwarka duplikatów",
      "version": "1.0.0",
      "category": "productivity",
      "description": "...",
      "min_aether_version": "1.0.0",
      "max_risk": "R2",
      "permissions": ["fs_read", "fs_write"],
      "python_deps": [],
      "python_deps_size_mb": 0,
      "ui_mode": "builtin_lazy",
      "entry_backend": "plugin.py",
      "entry_ui": null,
      "heavy": false,
      "heavy_label": null,
      "package_file": "packages/duplicate-finder-1.0.0.aext",
      "sha256": "<64-hex>",
      "size_bytes": 4096,
      "installable": true
    }
  ]
}
```

### Źródła katalogu (offline-first)
- **Źródło lokalne (domyślne, zawsze aktywne):** katalog `catalog/catalog.json` w repozytorium oraz lokalna pamięć podręczna `%LOCALAPPDATA%\AETHER\store_cache` (na Linuksie `~/.local/share/AETHER/store_cache`). Działa w 100% offline.
- **Opcjonalne źródła zdalne HTTPS:** użytkownik może dodać własny adres HTTPS do indeksu `catalog.json` (np. w GitHub Releases).
  - Akceptowane są **wyłącznie** adresy `https://` (zewnętrzne `http://`, `file://`, adresy lokalne/prywatne SSRF są odrzucane).
  - **Brak automatycznych połączeń w tle** — zdalne indeksy są odpytywane wyłącznie po jawnym kliknięciu przycisku **„Sprawdź aktualizacje”**.

---

## 3. Bezpieczeństwo instalacji, izolacja i bramki R0–R4

1. **Weryfikacja integralności przed rozpakowaniem:** instalator oblicza SHA-256 archiwum `.aext`/`.zip` i porównuje z wpisem w `catalog.json`. Niezgodność powoduje natychmiastowe odrzucenie paczki.
2. **Ochrona archiwum:**
   - Blokada **zip-slip** (odrzucane są ścieżki z `..`, ścieżki bezwzględne `/`, `\` oraz litery dysków `C:`).
   - Odrzucanie **dowiązań symbolicznych (symlinków)** wykrywanych przez bity uprawnień POSIX w nagłówku ZIP.
   - Twardy limit rozmiaru po rozpakowaniu (domyślnie **50 MB**) i maksymalnej liczby plików (500).
3. **Lokalizacja instalacji i atomowość:**
   - Rozszerzenia trafiają wyłącznie do `%LOCALAPPDATA%\AETHER\extensions\<id>\<version>\` (na Linuksie `~/.local/share/AETHER/extensions/<id>/<version>/`).
   - Aktualizacja rozpakowuje nową wersję do katalogu tymczasowego, weryfikuje manifest i dopiero potem atomowo podmienia wpis w SQLite. W razie błędu następuje rollback do poprzedniej wersji.
4. **Izolacja zależności Pythona (`python_deps`):**
   - Pakiety z `python_deps` **nigdy** nie trafiają do `backend\.venv` rdzenia.
   - Instalowane są do izolowanego podkatalogu `<install_path>/site-packages` (przez `pip install --target`), przekazywanego do podprocesu `python -I`.
   - Brak internetu lub odmowa zgody R3 przerywa instalację i usuwa katalog tymczasowy bez śmieci.
5. **Bramka uprawnień R0–R4:**
   - Paczka `R0–R1` bez `python_deps`, `subprocess`, `fs_write` ani `os_control` wymaga jawnej zgody **R2** (modalna karta uprawnień).
   - Paczka z `python_deps`, `subprocess`, `fs_write`, `os_control` albo `max_risk` w `R2–R3` wymaga jawnej zgody **R3**.
   - Paczka z `max_risk: "R4"` lub `admin: true` jest bezwarunkowo blokowana (**R4**).
6. **Zero dostępu do sekretów:**
   - Backend rozszerzeń uruchamiany jest przez izolowany runner (`python -I`, okrojone zmienne środowiskowe bez `AETHER_SESSION_TOKEN`, `GEMINI_API_KEY` i innych sekretów, twardy timeout).
   - UI w trybie `sandbox_html` działa w `<iframe sandbox="allow-scripts">` bez `allow-same-origin` i komunikuje się wyłącznie przez wąski mostek `postMessage` z allowlistą typów wiadomości:
     - `aether:ext:ready` — gotowość widoku w ramce,
     - `aether:ext:ping` — test łączności,
     - `aether:ext:notify` — bezpieczne powiadomienie tekstowe w UI hosta,
     - `aether:ext:run_tool` — żądanie uruchomienia zadeklarowanego narzędzia (wykonywane przez backend z uprawnieniami R0–R4).
     - `aether:host:init` — od hosta do ramki: język (`pl`/`en`), motyw, zapisany stan i wygląd Orba,
     - akcje hosta z zamkniętej listy (`metrics` R0, `orb_style` R0, `knowledge_graph` R2, `run_steps` R2–R3), tylko dla paczek, które zadeklarowały je w `host_services`. Od R2 zgodę pokazuje okno AETHER, nie ramka; ryzyko ustala backend, a R4 jest zablokowane.
     - W zbudowanej aplikacji ramka ładuje się spod `http://aether-ext.localhost/<id>` z własną polityką CSP (bez sieci).
     - `session_token` ani obiekt `window.parent` nigdy nie są udostępniane ramce.

---

## 4. Plan migracji modułów (Etap 1 vs Etap 2)

### Etap 1 (zrealizowany — dowód pełnego cyklu)
- **Spakowane jako realne paczki `.aext` w `catalog/packages/` (z prawdziwym SHA-256):**
  1. `duplicate-finder` — lekka paczka `R0/R2`, `builtin_lazy`.
  2. `git-scribe` — lekka paczka `R0/R2`, `builtin_lazy`.
  3. `study-pdf` — paczka z `python_deps: ["fpdf2>=2.8,<3"]` (weryfikuje zgodę **R3** i izolowany `site-packages`).
  4. `reflex-pulse` — mini-rozszerzenie **`sandbox_html`** („Test refleksu”) demonstrujące zewnętrzne szklane UI bez przebudowy Reacta.
- **Karta mostka głosowego:** `xtts-local-bridge` — lekka karta konfiguracji/statusu połączenia do zewnętrznego serwera użytkownika w `%USERPROFILE%\aether-voice-clone\` (zero `torch` w Core).
- **Pozostałe moduły opcjonalne:** oznaczone w `catalog/catalog.json` jako moduły ładowane leniwie (`builtin_lazy`, wyłączone ze startu Basic).

### Etap 2 (plan migracji pozostałych 17 modułów do paczek `.aext`)
1. **Produktywność (lekki zestaw R0–R2):** `notes-quickpad`, `markdown-studio`, `flashcard-deck`, `habit-streak`, `focus-tracker`, `file-organizer`, `qr-barcode-lab` — wydzielenie backendów hosta do paczek `.aext` z zachowaniem migracji tabel SQLite.
2. **Deweloperskie i Sieć (R0–R2):** `sqlite-inspector`, `http-scratchpad`, `regex-log-tailer`, `cron-date-lab`, `net-pulse`, `git-pulse`, `dev-ports`, `text-dev-toolkit`, `unit-color-calc`, `weather-openmeteo`, `rss-digest`, `system-sentinel`.
3. **Hobby & Studio (R0–R1):** `gcode-inspector`, `music-chord-lab`, `metronome-studio`, `speed-scramble`, `klipper-monitor`.
4. **Ciężkie / AI i AR (`heavy: true`):** `aether-space` (`python_deps`: `mediapipe`, `opencv-python`) oraz opcjonalny pakiet OCR (`pytesseract`) — przeniesienie do osobnych paczek z instalacją izolowanych zależności Pythona i opcjonalnym chunkiem UI.
