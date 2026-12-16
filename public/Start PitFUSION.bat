@echo off
setlocal EnableExtensions
set "ROOT=%~dp0.."
set "SERVER=%ROOT%\tools\local_server.py"

echo Starting PitFUSION...
echo Dashboard: http://localhost:8080/
echo.

if not exist "%SERVER%" (
  echo [ERROR] Local server not found:
  echo         %SERVER%
  pause
  exit /b 1
)

cd /d "%ROOT%"

REM Prefer the Windows Python launcher, then fall back to python on PATH.
where py >nul 2>nul
if not errorlevel 1 (
  set "PYTHON_CMD=py -3"
  set "PYTHON_LABEL=Python launcher (py -3)"
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Python 3 was not found.
    echo Install Python 3 from https://www.python.org/downloads/windows/
    echo During installation, enable "Add python.exe to PATH".
    pause
    exit /b 1
  )
  set "PYTHON_CMD=python"
  set "PYTHON_LABEL=python"
)

REM Do not launch a second server if port 8080 is already occupied.
powershell -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8080/; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
  echo [INFO] A web server is already responding on port 8080.
  start "" "http://localhost:8080/"
  exit /b 0
)

echo [INFO] Starting local server using %PYTHON_LABEL%...
if "%PYTHON_CMD%"=="py -3" (
  start "PitFUSION Local Server" /D "%ROOT%" cmd /k py -3 "tools\local_server.py"
) else (
  start "PitFUSION Local Server" /D "%ROOT%" cmd /k python "tools\local_server.py"
)

echo [INFO] Waiting for PitFUSION to become available...
set "READY="
for /l %%I in (1,1,20) do (
  powershell -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8080/; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
  if not errorlevel 1 (
    set "READY=1"
    goto :server_ready
  )
  timeout /t 1 /nobreak >nul
)

echo [ERROR] PitFUSION did not respond on port 8080 after 20 seconds.
echo Check the "PitFUSION Local Server" window for the Python error.
echo Make sure another application is not using port 8080.
pause
exit /b 1

:server_ready
if not exist "%ROOT%\.env" (
  echo [WARN] No .env file found.
  echo        Copy .env.example to .env and set LOVAT_API_KEY for Lovat Internet mode.
)
echo [OK] PitFUSION is ready. Opening dashboard...
start "" "http://localhost:8080/"
exit /b 0
