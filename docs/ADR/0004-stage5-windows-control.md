# ADR-0004: Stage 5 — Windows Control within the limits of the Tool Registry and Permission Manager (R0–R4)

- **Status:** Implemented in Stage 5
- **Date:** 2026-12-06
- **Context:** the project specification, which [README.md](../../README.md) held at the time (sections 9, 10, 19 and 20), and [ADR-0003](0003-stage4-tool-registry-and-permissions.md)

## 1. Goal and security assumptions

Stage 5 introduces the first real operations that control Windows 11, strictly subject to the security architecture from Stage 4:
- Every tool works only through `ToolRegistry` and `PermissionManager` (no bypasses, no arbitrary `shell=True`, no external dependencies).
- Every operation has argument validation (`ConfigDict(extra="forbid")`), scope validation (`path_security.py`) and an independent check of the result after it runs (`verifier`).

## 2. Implemented tools (`backend/aether/tools/windows_control.py`)

| Tool | Level | Scope and safeguards |
|---|---|---|
| `windows.system_info` | **R0** | Reads the OS, CPU, RAM (Win32 `GlobalMemoryStatusEx`), disk and uptime (`GetTickCount64`). |
| `windows.launch_app` | **R1** | Starts programs only from an explicit allowlist (`notepad`, `calc`, `explorer`, `code`, `wt`) through `subprocess.Popen(..., shell=False)`, and verifies the PID and the exit code. |
| `files.search` | **R0** | Searches recursively by name in `allowed_read_roots`, skips `.git`/`node_modules`/`.venv` and secret files, and has a scan limit (2500 files). |
| `files.read` | **R0** | Reads text in `allowed_read_roots` and blocks path traversal, UNC paths, reserved Windows names (`CON`, `NUL`, `COM1`...), binary files and secret files (`.env`, `*.token`, `*.key`, `*.pem`). |
| `files.write` | **R2** | Creates and modifies files (`overwrite` / `append`) only in `allowed_write_roots` (`workspace` / `workspace_notes`) and only with allowed text and code extensions (`.exe`, `.bat`, `.cmd`, `.ps1` and `.vbs` are blocked). Makes an automatic backup, `.backups/<file>.bak`, when it overwrites a file, and verifies the result by reading it back from disk. |
| `terminal.run_allowed` | **R2** | Runs only an explicit allowlist of structured commands (`git_status`, `git_log`, `git_branch`, `git_diff_stat`, `python_version`, `node_version`) without `shell=True`, with a checked `cwd`, a timeout of 8 s and an output limit of 8192 characters. |

## 3. Known limits of Stage 5

- No full multi-step planning by an LLM yet (Stage 6, Agent Engine) and no window control through UI Automation (`pywinauto`).
- For UWP and brokered apps in Windows 11 (`calc.exe`, the modern `notepad.exe`), the starting process may hand the launch over to a system broker and exit with code `0`. The verifier treats `pid > 0` and `exit_code in (None, 0)` as a correct start, and a non-zero exit code as an error.
