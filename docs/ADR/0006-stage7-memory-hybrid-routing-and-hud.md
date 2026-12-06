# ADR-0006: Etap 7 — Memory System, odzyskiwanie sesji, hybrydowy routing LLM i HUD wokół Orba

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/core/memory/`, `backend/aether/ai/intent.py`, `backend/aether/api/memory.py`, `backend/aether/api/commands.py`, `backend/aether/database/sqlite_store.py`, `apps/desktop/src/components/OrbHudStage.tsx`, `SessionRecoveryCard.tsx`, `MemorySettingsCard.tsx`

## Kontekst
Etap 7 realizuje wymagania sekcji 8 i 20 (Etap 7) pliku `README.md` oraz dwa uzupełniające usprawnienia użyteczności:
1. **Hybrydowe rozumienie naturalnych poleceń (Część A)** — rozpoznawanie naturalnych sformułowań (np. „włącz notatnik”, „ile mam ramu?”) przez lokalny model Ollama bez osłabiania deterministycznej ścieżki ani granic bezpieczeństwa R0–R4.
2. **Mechanika HUD wokół centralnego Orba (Część B)** — pojawianie się kafelka zadania w jednym z 4 slotów wokół kuli AETHER z pojedynczą, lekką linią łączącą SVG w palecie `#101114`/`#191A20`/`#F2F2F5`/`#9275E8`.
3. **System pamięci lokalnej i odzyskiwanie sesji (Część C)** — pamięć użytkownika, projektowa, systemowa i zadań w SQLite (v6) oraz pojedyncze pytanie o wznowienie ostatniego przerwanego zadania po starcie.

## Decyzje architektoniczne
1. **Hybrydowy routing intencji (`HybridIntentPlanner`)**:
   - Szybka ścieżka deterministyczna w `RuleBasedTaskPlanner` ma zawsze pierwszeństwo (0 ms, bez obciążania GPU).
   - Gdy deterministyczny planer nie rozpozna polecenia, a lokalna Ollama odpowiada, `HybridIntentPlanner` wywołuje `generate_intent_completion` w trybie `format: "json"` (`temperature=0.0`, `num_ctx<=2048`) z katalogiem dostępnych narzędzi R0–R3 z `ToolRegistry`.
   - Wynik JSON przechodzi przez ścisłą walidację Pydantic (`LLMIntentClassification` + `spec.args_model.model_validate`), z blokadą narzędzi R4 i krótkim cache po stronie serwera (TTL 60 s), dzięki czemu `/commands/route` i `/tasks` nie odpytują Ollamy dwukrotnie.
   - Każde wywołanie narzędzia z intencji LLM przechodzi pełną ścieżkę `PermissionManager` (R0–R4, zgody, allowlisty) i `ToolRegistry` + `verifier`. Niepoprawny JSON, intencja `"chat"` lub brak Ollamy skutkują bezpiecznym fallbackiem.
2. **SQLite v5 -> v6 i `MemoryManager`**:
   - Tabela `memory_entries` przechowuje wpisy kategorii `user`, `project`, `system` wraz z jawnym `source`, flagą `confirmed` (odróżnienie faktów potwierdzonych od wniosków) i `verified_at` (dla wykrywania nieaktualnych danych `is_stale`).
   - Zapis sekretów (hasła, tokeny, klucze API, `Bearer`) jest blokowany (`MemoryValidationError` -> HTTP 422), a treści są dodatkowo redagowane przez `redact_text`.
   - Przy starcie backendu `prepare_startup_session_recovery` przenosi przerwane zadania posiadające kroki do stanu `paused` i oznacza **wyłącznie jedno najnowsze** flagą `recovery_pending = 1`. Przed wznowieniem `verify_environment_for_resume` wykonuje nieinwazyjne sprawdzenie `workspace_dir`, `project_root`, gałęzi i statusu Git (`shell=False`, bez operacji destrukcyjnych), plików wynikowych i dostępności narzędzi.
3. **Lekki układ HUD (`OrbHudStage`)**:
   - 3-kolumnowy układ Grid (`>= 1024px`) umieszcza `TaskTile` w jednym z 4 slotów (`top-left`, `top-right`, `bottom-left`, `bottom-right`) w lewym lub prawym skrzydle, `AetherOrb` w kolumnie centralnej, a `CommandInput` w osobnym wierszu poniżej — gwarantując brak nachodzenia elementów.
   - Pojedyncza linia SVG (`#9275E8`) jest przeliczana przez `ResizeObserver` bez ciągłych pętli animacji, z responsywnym fallbackiem pionowym na węższych oknach.

## Konsekwencje
- Brak dodatkowych zależności zewnętrznych.
- Zachowana pełna izolacja lokalna (`127.0.0.1`), brak sekretów w pamięci i frontendzie.
- Fundament pod Etap 8 (Voice Engine) i dalsze rozszerzenia kontekstu projektowego.
