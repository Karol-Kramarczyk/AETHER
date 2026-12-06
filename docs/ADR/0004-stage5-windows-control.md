# ADR-0004: Etap 5 — Windows Control w granicach Tool Registry i Permission Manager (R0–R4)

- **Status:** Zaimplementowane w Etapie 5
- **Data:** 2026-12-06
- **Kontekst:** [README.md](../../README.md) (Sekcje 9, 10, 19, 20) oraz [ADR-0003](0003-stage4-tool-registry-and-permissions.md)

## 1. Cel i założenia bezpieczeństwa

Etap 5 wprowadza pierwsze rzeczywiste operacje sterowania Windows 11, ściśle podporządkowane architekturze bezpieczeństwa z Etapu 4:
- Każde narzędzie działa wyłącznie przez `ToolRegistry` i `PermissionManager` (brak obejść, brak dowolnego `shell=True`, brak zewnętrznych zależności).
- Każda operacja ma walidację argumentów (`ConfigDict(extra="forbid")`), walidację zakresu (`path_security.py`) oraz niezależną weryfikację rezultatu po wykonaniu (`verifier`).

## 2. Zaimplementowane narzędzia (`backend/aether/tools/windows_control.py`)

| Narzędzie | Poziom | Zakres i zabezpieczenia |
|---|---|---|
| `windows.system_info` | **R0** | Odczyt parametrów OS, CPU, RAM (Win32 `GlobalMemoryStatusEx`), dysku i czasu pracy (`GetTickCount64`). |
| `windows.launch_app` | **R1** | Uruchamianie wyłącznie z jawnej allowlisty (`notepad`, `calc`, `explorer`, `code`, `wt`) przez `subprocess.Popen(..., shell=False)` + weryfikacja PID i kodu wyjścia. |
| `files.search` | **R0** | Rekurencyjne wyszukiwanie po nazwie w `allowed_read_roots` z pominięciem `.git`/`node_modules`/`.venv` i plików sekretnych oraz limitem skanowania (2500 plików). |
| `files.read` | **R0** | Odczyt tekstowy w `allowed_read_roots` z blokadą path traversal, UNC, nazw zarezerwowanych Windows (`CON`, `NUL`, `COM1`..), plików binarnych i plików sekretnych (`.env`, `*.token`, `*.key`, `*.pem`). |
| `files.write` | **R2** | Tworzenie i modyfikowanie (`overwrite` / `append`) wyłącznie w `allowed_write_roots` (`workspace` / `workspace_notes`), wyłącznie dozwolone rozszerzenia tekstowe/kodu (blokada `.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`), automatyczna kopia zapasowa `.backups/<plik>.bak` przy nadpisywaniu, weryfikacja odczytem z dysku. |
| `terminal.run_allowed` | **R2** | Wyłącznie jawna allowlista ustrukturyzowanych komend (`git_status`, `git_log`, `git_branch`, `git_diff_stat`, `python_version`, `node_version`) bez `shell=True`, ze sprawdzonym `cwd`, timeoutem 8 s i limitem wyjścia 8192 znaków. |

## 3. Znane ograniczenia Etapu 5

- Brak jeszcze pełnego wieloetapowego planowania przez LLM (Etap 6 — Agent Engine) oraz sterowania oknami przez UI Automation (`pywinauto`).
- Dla aplikacji UWP/brokerowanych w Windows 11 (`calc.exe`, nowoczesny `notepad.exe`) proces startowy może przekazać uruchomienie do brokera systemowego i zakończyć się kodem `0` — weryfikator traktuje `pid > 0` i `exit_code in (None, 0)` jako poprawny start, a niezerowy kod wyjścia jako błąd.
