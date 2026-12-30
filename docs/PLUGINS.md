# AETHER 1.0 — Przewodnik Plugin SDK (`PLUGINS.md`)

Dzięki lekkiemu, bez-zależnościowemu pakietowi **`aether_plugin_sdk`** (`packages/plugin-sdk/`) możesz w 5 minut dopisać własną wtyczkę do AETHER 1.0. Po walidacji AST i ręcznym włączeniu w **Settings → Wtyczki** jej narzędzia są automatycznie rejestrowane w `ToolRegistry` i wykrywane przez dynamiczny filtr Top-K (`tool_retriever.py`) **bez edycji żadnego pliku rdzenia**.

---

## 1. Struktura wtyczki

Każda wtyczka mieszka w jednym folderze w `plugins/<id-wtyczki>/`:

```text
plugins/
└── pomodoro-timer/
    ├── manifest.json   # Deklaracja uprawnień (schema 1.0), ryzyka R0-R3 i narzędzi
    └── plugin.py       # Kod narzędzi oparty na AetherPlugin z funkcją run_tool(tool_name, args)
```

---

## 2. Szybki start (krok po kroku)

### Krok 1: Napisz `plugins/moja-wtyczka/plugin.py`

```python
from __future__ import annotations
from typing import Any
from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="moja-wtyczka",
    name="Moja Wtyczka",
    version="1.0.0",
    description="Krótki opis możliwości wtyczki (R0).",
    author="Twoje Imię",
    risk_level="R0",
    capabilities=("pure_computation",),
)

@plugin.tool(
    name="convert_temp",
    title="Konwerter temperatury",
    short_description="Przelicza stopnie Celsjusza na Fahrenheita i Kelwiny.",
    examples=[
        "przelicz 25 stopni celsjusza na fahrenheita",
        "ile to kelwinów 0 stopni",
    ],
    tags=["temperatura", "celsjusz", "fahrenheit", "kelwin", "konwerter"],
    params={
        "celsius": Param(
            "number",
            "Temperatura w stopniach Celsjusza (-273.15..10000).",
            required=True,
            minimum=-273.15,
            maximum=10000,
        ),
    },
    sample_args={"celsius": 20.0},
)
def convert_temp(celsius: float) -> dict[str, Any]:
    fahrenheit = round(celsius * 9.0 / 5.0 + 32.0, 2)
    kelvin = round(celsius + 273.15, 2)
    return {
        "celsius": celsius,
        "fahrenheit": fahrenheit,
        "kelvin": kelvin,
        "summary": f"{celsius} °C = {fahrenheit} °F = {kelvin} K.",
    }

def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Wymagany punkt wejścia wywoływany przez izolowany PluginRunner (python -I)."""
    return plugin.run(tool_name, args)
```

### Krok 2: Wygeneruj `manifest.json` (schema v1.0)

```cmd
backend\.venv\Scripts\python.exe -c "from pathlib import Path; import sys; sys.path.insert(0, 'packages/plugin-sdk'); sys.path.insert(0, 'plugins/moja-wtyczka'); import plugin; plugin.plugin.write_manifest(Path('plugins/moja-wtyczka'))"
```

SDK automatycznie generuje poprawny plik `manifest.json` z:
- `"schema_version": "1.0"`,
- `"additionalProperties": false` w `args_schema` każdego narzędzia,
- `examples` oraz `tags` (wykorzystywanymi bezpośrednio przez BM25-lite w `tool_retriever.py`),
- `sample_args` (uruchamianymi w izolowanych testach dymnych `python -I`).

### Krok 3: Aktywacja w AETHER

1. Otwórz zakładkę **Settings → Wtyczki** i kliknij **Odśwież listę**.
2. Wykonaj bezpieczny cykl akceptacji: **Waliduj → Testuj → Akceptuj → Włącz**.
3. Narzędzie jest od razu dostępne jako `plugin.moja-wtyczka.convert_temp` i trafia do Top-K routera Gemini!

---

## 3. Jak `aether_plugin_sdk` dba o bezpieczeństwo i testy

- **Walidacja argumentów w runtime:** `plugin.run(tool_name, args)` automatycznie odrzuca nieznane narzędzia, nadmiarowe klucze, nieprawidłowe typy (w tym `bool` zamiast `int`) i wartości spoza `minimum`/`maximum`/`enum` — dzięki czemu testy bezpieczeństwa w `PluginRunner` przechodzą od razu.
- **Zasady walidatora AST (`backend/aether/plugins/validator.py`):**
  - Zabronione są `subprocess`, `ctypes`, `winreg`, `eval`, `exec`, `__import__`, `pickle`, `shell=True`, refleksja dunder (`__subclasses__`), zaszyte sekrety oraz importy `aether.*`.
  - Zabronione są `admin: true` i `risk_level: "R4"`.
  - Moduły sieciowe (`urllib`, `httpx`, `socket`) są zablokowane, chyba że manifest jawnie deklaruje `"network": true`.
- **Izolacja `python -I`:** `PluginRunner` automatycznie udostępnia wtyczce wyłącznie katalog wtyczki oraz `packages/plugin-sdk` bez tokenu sesyjnego i bez kluczy API w zmiennych środowiskowych.

---

## 4. Wzorcowa wtyczka w repozytorium

Zobacz gotowy przykład [plugins/pomodoro-timer/plugin.py](../plugins/pomodoro-timer/plugin.py) oraz [plugins/pomodoro-timer/manifest.json](../plugins/pomodoro-timer/manifest.json), oferujący narzędzia `plan_session` i `estimate_cycles` poziomu **R0**.

Wbudowane wtyczki, które korzystają z systemu, bazy lub sieci, używają usług hosta zadeklarowanych w `permissions.host_services`; ich lista jest zamknięta i niedostępna dla własnych wtyczek.

---

## 5. Katalog wbudowanych wtyczek

Wszystkie 27 są domyślnie wyłączone. Po włączeniu działają w *Settings → Wtyczki*, w `Ctrl+K`, przez `/plugin <id>` i w rozmowie. Foldery, pliki i adresy podaje się w ustawieniach wtyczki; model AI nie może ich zmienić.

| ID | Kategoria | Co robi | Ryzyko |
|---|---|---|---|
| `git-pulse` | Deweloperskie | Gałąź, zmiany i ostatnie commity wskazanych repozytoriów | R0 |
| `dev-ports` | Deweloperskie | Zajęte porty TCP i zamykanie procesu | R0, zamykanie R2 |
| `text-dev-toolkit` | Deweloperskie | JSON, Base64, URL, SHA-256, regex, czas Unix, licznik tekstu | R0 |
| `unit-color-calc` | Deweloperskie | Jednostki, kolory, bezpieczny kalkulator | R0 |
| `weather-openmeteo` | Sieć | Pogoda i prognoza z Open-Meteo, bez klucza | R1, sieć |
| `system-sentinel` | System | Obciążenie komputera i rzadkie ostrzeżenia przy Orbie | R0 |
| `notes-quickpad` | Produktywność | Notatki z tagami, koszem i eksportem `.md` | R0, zapis R1 |
| `focus-tracker` | Produktywność | Sesje skupienia i statystyki | R0, start i stop R1 |
| `metronome-studio` | Hobby i Studio | Metronom z Tap Tempo | R0 |
| `klipper-monitor` | Hobby i Studio | Stan drukarki 3D z Moonrakera, wyłącznie odczyt | R1, sieć domowa |
| `speed-scramble` | Hobby i Studio | Mieszania i timer speedcubingu, Ao5 i Ao12 | R0, zapis R1 |
| `rss-digest` | Sieć | Nagłówki z wybranych kanałów i streszczenie | R1, Gemini R2 |
| `net-pulse` | Sieć | Karty sieciowe oraz czas DNS i połączenia z hostami z ustawień | R0, pomiar R1 (sieć) |
| `sqlite-inspector` | Deweloperskie | Tabele i zapytania `SELECT` w bazach z ustawień | R0, tylko odczyt |
| `file-organizer` | Produktywność | Podgląd porządków w folderze, duplikaty, przeniesienie i cofnięcie | R0, przeniesienie i cofnięcie R2 |
| `qr-barcode-lab` | Produktywność | Kody QR (tekst, Wi-Fi, wizytówka) i EAN-13, kopiowanie i zapis | R0, zapis R1 |
| `music-chord-lab` | Hobby i Studio | Akordy, skale, progresje i koło kwintowe z dźwiękiem Web Audio | R0 |
| `gcode-inspector` | Hobby i Studio | Czas, filament, wymiary, podgląd warstw i ostrzeżenie o klipsach stołu | R0, tylko odczyt |
| `flashcard-deck` | Produktywność | Fiszki z powtórkami w odstępach, import CSV i Markdown | R0, zmiany R1 |
| `http-scratchpad` | Deweloperskie | Pojedyncze żądania HTTP z nagłówkami, czasem i JSON | GET R1, zmieniające dane R2 (sieć) |
| `habit-streak` | Produktywność | Nawyki, passy i kalendarz | R0, zmiany R1 |
| `regex-log-tailer` | Deweloperskie | Koniec pliku logu z filtrem, regex i licznikiem błędów | R0, tylko odczyt |
| `cron-date-lab` | Deweloperskie | Różnice dat, dni robocze, strefy, cron i odliczanie | R0 |
| `markdown-studio` | Produktywność | Edytor Markdown z podglądem, spisem treści i eksportem | R0, zapis R1 |
| `duplicate-finder` | Produktywność | Identyczne pliki w folderze; kopie trafiają do kwarantanny, nigdy nie są usuwane | R0, przeniesienie i cofnięcie R2 |
| `git-scribe` | Deweloperskie | Opis przygotowanych zmian i propozycje commitów (Ollama lub reguły), bez commit i push | R0, Gemini R2 |
| `study-pdf` | Produktywność | Karta powtórek: tekst lub Markdown na jednej stronie A4 w PDF | R0, zapis i otwarcie R1 |

Trzy starsze przykłady też mają kategorie: `pomodoro-timer` i `workspace-notes` są w *Produktywności*, a `text-utils` w *Deweloperskich*.
