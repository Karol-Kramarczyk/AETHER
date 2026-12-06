# ADR-0003: Etap 4 — Tool Registry, Permission Manager (R0–R4), zgody jednorazowe i sesje zaufane

- **Status:** Zaimplementowane w Etapie 4
- **Data:** 2026-12-06
- **Kontekst:** [README.md](../../README.md) (Sekcje 9, 10, 19.3, 20) oraz [ADR-0001](0001-stage1-runtime-and-backend.md)

## 1. Cel i założenia bezpieczeństwa

Etap 4 wprowadza centralny **Tool Registry** oraz **Permission Manager** egzekwujący poziomy ryzyka **R0–R4** przed każdym uruchomieniem narzędzia. Zgodnie z `README.md` §10:
- Model językowy ani narzędzie nie są mechanizmem autoryzacji i nie mogą obniżać poziomu ryzyka ani przyznawać sobie uprawnień.
- Narzędzia nie otrzymują bezpośredniego dostępu do bazy SQLite ani do `PermissionManager`.
- Każda zgoda użytkownika wiąże się ściśle z jedną konkretną operacją i jej parametrami (ochrona przed powtórnym użyciem / replay oraz podmianą argumentów).

## 2. Architektura

1. **`ToolRegistry` (`backend/aether/tools/models.py`, `registry.py`, `builtin.py`):**
   - Każde narzędzie rejestrowane jest jako niemutowalny `ToolSpec` (`frozen=True`) z modelem argumentów Pydantic (`ConfigDict(extra="forbid")`), walidatorem zakresu (`scope_validator`), sprawdzeniem dostępności (`availability_check`), handlerem oraz niezależnym weryfikatorem rezultatu (`verifier`).
   - Narzędzia otrzymują wyłącznie ograniczony `ToolExecutionContext` (katalog roboczy `workspace_notes`, host/port i odczytowe callbacki diagnostyczne).
   - `ToolRegistry.execute(...)` wymaga jednorazowego, podpisanego kryptograficznie tokenu `AuthorizationToken` wystawianego wyłącznie przez `PermissionManager` i natychmiast spalanego (`verify_and_burn_token`).
2. **`PermissionManager` (`backend/aether/core/permissions/manager.py`):**
   - Egzekwuje dokładne definicje **R0–R4** z `README.md` §10.1:
     - **R0** — odczyt automatyczny w dozwolonym zakresie;
     - **R1** — automatyczny tylko zgodnie z ustawieniem użytkownika (`permissions.r1_auto_allow`), inaczej wymaga zgody;
     - **R2** — wymaga zgody użytkownika, chyba że aktywna **sesja zaufana** obejmuje dokładnie to narzędzie i jego zakres;
     - **R3** — **zawsze** wymaga osobnej, jednoznacznej zgody użytkownika (nigdy nie objęte sesją zaufaną);
     - **R4** — **zawsze blokowane** w podstawowej wersji (`PermissionDeniedError`).
   - **Ochrona przed replay i podmianą parametrów:** `ApprovalRequest` w SQLite przechowuje `arguments_sha256` (skrót kanonicznego JSON zwalidowanych argumentów), `task_id`, `step_id` i `tool_name`. Atomowa operacja `consume_approval_request` (`UPDATE ... WHERE status = 'approved' AND consumed_at IS NULL`) gwarantuje jednorazowe użycie zgody.
   - **Sesja zaufana (`TrustedSession`):** uruchamiana wyłącznie ręcznie przez użytkownika na 1–60 min dla wybranych narzędzi `R1`/`R2` w ograniczonym zakresie (`workspace_notes`), wygasa automatycznie, może zostać natychmiast cofnięta i jest widoczna w UI oraz zapisywana w `security_events`.
3. **SQLite v4 (`backend/aether/database/sqlite_store.py`):**
   - Bezpieczna migracja `v3 -> v4` dodająca tabele `approval_requests`, `trusted_sessions`, `security_events` oraz kolumny `tool_name` / `tool_args_json` w `task_steps`, z zachowaniem wszystkich istniejących danych.
4. **Zakres wbudowanych narzędzi w Etapie 4:**
   - Zamiast przedwczesnej nieograniczonej kontroli Windows (Etap 5), Etap 4 dostarcza kontrolowane narzędzia diagnostyczne (`system.health_check`, `system.collect_diagnostics`, `tools.list_registered` — R0), operacje na notatkach ściśle w katalogu roboczym `%LOCALAPPDATA%\AETHER\data\workspace_notes` (`notes.list` — R1, `notes.save` — R2, `notes.delete` — R3) oraz strażnika `system.elevated_maintenance` (R4).
