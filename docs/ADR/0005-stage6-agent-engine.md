# ADR-0005: Etap 6 — Agent Engine, wieloetapowe zadania, pauza/wznowienie i ograniczona samonaprawa

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/core/tasks/`, `backend/aether/database/sqlite_store.py`, `backend/aether/api/tasks.py`, `apps/desktop/src/`

## Kontekst
W Etapach 2–5 wdrożono podstawową orkiestrację zadań, AI Engine (Ollama), Tool Registry oraz Permission Manager R0–R4 z narzędziami Windows Control. Aby spełnić wymagania Etapu 6 (`README.md` §5.2, §6, §18, §20), system potrzebował:
1. Wieloetapowego planowania z jawnymi zależnościami między krokami oraz rozdzieleniem zamiaru (`intent`), wykonania (`tool_name`/`tool_args`), rezultatu (`result`) i weryfikacji warunku sukcesu (`verification`).
2. Deterministycznego wyliczania statusu nadrzędnego zadania (`TaskStatus`) wyłącznie na podstawie statusów kroków (`pending`, `ready`, `running`, `waiting_for_approval`, `completed`, `failed`, `skipped`, `cancelled`) i potwierdzonej weryfikacji.
3. Bezpiecznej pauzy, utrwalenia kontekstu w SQLite oraz bezpiecznego wznowienia bez ponownego wykonywania kroków modyfikujących system.
4. Ograniczonej samonaprawy błędów (§18: maksymalnie 1 próba ze zmianą warunków + ponowna weryfikacja + raport błędu §18.4).

## Decyzje architektoniczne
1. **Migracja schematu SQLite v4 -> v5**:
   - Tabela `tasks` została rozszerzona o `execution_context_json`, `error_report_json` i `paused_at`.
   - Tabela `task_steps` została rozszerzona o `intent`, `success_condition`, `depends_on_json`, `mutates_state`, `output_key`, `condition_type`, `verification_json` i `repair_json`.
   - Przy restarcie backendu `mark_interrupted_tasks_failed` oznacza jako nieudane wyłącznie przerwane zadania aktywne (`pending`, `planning`, `running`, `waiting_for_approval`), zachowując czysto wstrzymane zadania (`paused`) w SQLite.
2. **Deterministyczna funkcja `derive_task_status`**:
   - Status `TaskStatus.COMPLETED` może zostać wyliczony wyłącznie wtedy, gdy lista kroków jest niepusta oraz każdy krok ma `status == "completed"` i `verification["verified"] is True`. Brak weryfikacji wymusza `TaskStatus.FAILED`.
3. **Bezpieczna pauza i wznowienie (`POST /pause`, `POST /resume`)**:
   - Wstrzymanie następuje w bezpiecznym punkcie: przed uruchomieniem handlera kroku (lub w trakcie `waiting_for_approval`, anulując niezużytą zgodę i cofając krok do `ready`) albo atomowo po zakończeniu i weryfikacji bieżącego kroku.
   - Przy wznowieniu kroki ze statusem `completed` są pomijane i nigdy nie są uruchamiane ponownie (chroni przed duplikacją zapisów/appendów lub powtórnym uruchamianiem aplikacji).
4. **Ograniczona samonaprawa (§18, `recovery.py`)**:
   - Stały limit `MAX_REPAIR_ATTEMPTS_PER_STEP = 1`.
   - Twardy zakaz napraw dla błędów uprawnień, odmowy zgody, blokady R4, naruszenia zakresu ścieżki/allowlisty i błędów walidacji.
   - Egzekwowany niezmiennik `repaired_args != resolved_args` — system nigdy nie powtarza identycznego polecenia bez zmiany warunków.
   - Każde wywołanie naprawcze przechodzi przez `PermissionManager` i `ToolRegistry`. Po niepowodzeniu zadanie zatrzymuje się, kolejne kroki dostają status `skipped`, a użytkownik otrzymuje ustrukturyzowany `TaskErrorReport` (§18.4).
5. **Pojedynczy kafelek `TaskTile` i stan kuli `paused`**:
   - Cały wieloetapowy przepływ (w tym zgody R2/R3 na kolejnych krokach, przyciski Pauza / Wznów / Zatrzymaj, raport błędu §18.4 oraz rozdzielone szczegóły Zamiar/Wykonanie/Weryfikacja/Rezultat) prezentowany jest spójnie na jednym głównym kafelku.

## Konsekwencje
- Brak dodatkowych zależności zewnętrznych.
- Pełna kompatybilność wsteczna z istniejącymi bazami SQLite (automatyczna migracja v1..v4 -> v5) i testami Etapów 1–5.
- W Etapie 7 (Memory System) zapisany kontekst zadania i stan `paused` będą mogły zasilać mechanizm odzyskiwania ostatniego zadania po ponownym uruchomieniu aplikacji.
