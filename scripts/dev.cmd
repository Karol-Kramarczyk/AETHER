@echo off
setlocal EnableExtensions

set "ROOT_DIR=%~dp0.."
for %%I in ("%ROOT_DIR%") do set "ROOT_DIR=%%~fI"

set "VENV_PYTHON=%ROOT_DIR%\backend\.venv\Scripts\python.exe"
set "FRONTEND_DIR=%ROOT_DIR%\apps\desktop"

if not exist "%VENV_PYTHON%" (
    echo [ERROR] Brak srodowiska Python 3.13 w "%VENV_PYTHON%".
    echo Utworz je poleceniem:
    echo   "%%LOCALAPPDATA%%\Programs\Python\Python313\python.exe" -m venv backend\.venv
    exit /b 1
)

if not exist "%FRONTEND_DIR%\node_modules" (
    echo [ERROR] Brak zaleznosci frontendu w "%FRONTEND_DIR%\node_modules".
    echo Zainstaluj je poleceniem:
    echo   npm.cmd --prefix apps\desktop install
    exit /b 1
)

if not defined AETHER_BACKEND_PORT set "AETHER_BACKEND_PORT=8765"
if not defined AETHER_UI_PORT set "AETHER_UI_PORT=5173"

rem Generate a per-run random session token in process memory (never written to disk or VITE_*).
rem Run from Scripts directory so python.exe needs no quotes (avoids cmd /c quote-stripping).
set "AETHER_SESSION_TOKEN="
pushd "%ROOT_DIR%\backend\.venv\Scripts"
for /f "usebackq delims=" %%T in (`python.exe -c "import secrets; print(secrets.token_urlsafe(32))"`) do set "AETHER_SESSION_TOKEN=%%T"
popd

if not defined AETHER_SESSION_TOKEN (
    echo [ERROR] Nie udalo sie wygenerowac tokenu sesyjnego.
    exit /b 1
)

set "BACKEND_PID="

echo [AETHER] Uruchamianie lokalnego backendu na http://127.0.0.1:%AETHER_BACKEND_PORT% ...
for /f "usebackq delims=" %%P in (`powershell.exe -NoProfile -Command "$p = Start-Process -FilePath '%VENV_PYTHON%' -ArgumentList '-m','aether' -WorkingDirectory '%ROOT_DIR%' -PassThru; Write-Output $p.Id"`) do set "BACKEND_PID=%%P"

if not defined BACKEND_PID (
    echo [ERROR] Nie udalo sie uruchomic procesu backendu.
    exit /b 1
)

set /a WAIT_COUNT=0
:wait_backend
"%VENV_PYTHON%" -c "import sys,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{sys.argv[1]}/health', timeout=1)" "%AETHER_BACKEND_PORT%" >nul 2>&1
if not errorlevel 1 goto backend_ready
set /a WAIT_COUNT+=1
if %WAIT_COUNT% geq 40 (
    echo [ERROR] Backend nie odpowiedzial na /health w wyznaczonym czasie.
    taskkill /PID %BACKEND_PID% /T /F >nul 2>&1
    exit /b 1
)
"%VENV_PYTHON%" -c "import time; time.sleep(0.25)" >nul 2>&1
goto wait_backend

:backend_ready
echo [AETHER] Backend gotowy (PID %BACKEND_PID%). Uruchamianie interfejsu Vite na http://127.0.0.1:%AETHER_UI_PORT% ...
echo [AETHER] Aby zatrzymac oba procesy, nacisnij Ctrl+C (wybierz N przy pytaniu o przerwanie wsadu) lub zamknij okno backendu.
pushd "%FRONTEND_DIR%"
call npm.cmd run dev
set "UI_EXIT=%ERRORLEVEL%"
popd

echo [AETHER] Zamykanie lokalnego backendu (PID %BACKEND_PID%)...
taskkill /PID %BACKEND_PID% /T /F >nul 2>&1

exit /b %UI_EXIT%
