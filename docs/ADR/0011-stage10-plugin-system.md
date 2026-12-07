# ADR-0011: Etap 10 — System pluginów (manifest v1.0, walidacja AST, podproces izolowany i akceptacja)

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/plugins/`, `backend/aether/api/plugins.py`, `backend/aether/tools/registry.py`, `backend/aether/core/diagnostics.py`, `backend/aether/api/server.py`, `plugins/text-utils/`, `plugins/workspace-notes/`

## Kontekst
Sekcja §11 oraz Etap 10 (§20) pliku `README.md` wymagają modularnego systemu rozszerzeń, w którym pluginy nie mogą aktywować się samodzielnie, nie mają dostępu do wewnętrznych baz danych ani ustawień uprawnień, a przed aktywacją muszą przejść przez wersjonowany manifest, walidację statyczną, testy izolowane oraz jawną akceptację użytkownika.

## Decyzje architektoniczne
1. **Wersjonowany manifest v1.0 i walidacja statyczna AST (`validator.py`)**:
   - Schemat Pydantic `PluginManifest` (`schema_version: "1.0"`, `id`, `entrypoint`, `capabilities`, `permissions`, `risk_level`, `tools`).
   - Walidator bezwarunkowo odrzuca `permissions.admin=true`, `risk_level="R4"`, path traversal w `entrypoint`, brak `run_tool(tool_name, args)`, niebezpieczne moduły/wywołania (`subprocess`, `ctypes`, `winreg`, `eval`, `exec`, `compile`, `__import__`, `importlib`, `pickle`, `os.system`, `shutil.rmtree`), niedeklarowane moduły sieciowe (`socket`, `urllib`, `http`, `httpx`, `requests`) przy `network=false` oraz wszelkie importy wewnętrznych modułów `aether.*`.
   - Wyliczany jest deterministyczny skrót `SHA-256` z `manifest.json` i wszystkich plików `.py` pluginu.
2. **Izolowany podproces (`runner.py`) i uczciwa informacja o granicach izolacji**:
   - Narzędzia pluginu uruchamiane są wyłącznie przez `subprocess.run([sys.executable, "-I", ...], shell=False)` z okrojonym środowiskiem bez `AETHER_SESSION_TOKEN` ani kluczy API, limitem czasu (5 s) i limitem wyjścia (64 KB), komunikując się wyłącznie przez JSON (stdin/stdout).
   - Zgodnie z §11.3 `README.md`, API zwraca jawny komunikat `isolation_notice`, że podproces Python nie zastępuje pełnej piaskownicy na poziomie OS dla niezaufanego kodu.
3. **Ścisły cykl życia bez samo-aktywacji (`PluginManager`)**:
   - Każdy nowo wykryty plugin startuje jako `disabled` (`accepted=False`, `enabled=False`).
   - Kolejność przejść: `validate` -> `test` (smoke + negatywne testy bezpieczeństwa + test izolacji `env`) -> `accept` (dla bieżącego `SHA-256`) -> `enable` (dynamiczna rejestracja w `ToolRegistry` jako `plugin.<id>.<tool>` pod pełną kontrolą `PermissionManager`).
   - Zmiana pliku po akceptacji automatycznie wykrywana przez niezgodność `SHA-256` oznacza plugin jako `tampered`, wyłącza go i natychmiast wyrejestrowuje jego narzędzia (`ToolRegistry.unregister`).
4. **Dwa bezpieczne, domyślnie wyłączone pluginy przykładowe**:
   - `plugins/text-utils` (R0: `text_stats`, `format_json`) i `plugins/workspace-notes` (R0: `extract_todos`), bez uprawnień plikowych, sieciowych i administracyjnych.

## Konsekwencje
- Pełna audytowalność cyklu życia pluginów w `security_events` i widoczność w diagnostyce.
- Brak nowych zależności zewnętrznych; zachowane wszystkie granice bezpieczeństwa R0–R4.
