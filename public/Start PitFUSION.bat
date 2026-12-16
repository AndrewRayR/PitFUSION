@echo off
setlocal
set "ROOT=%~dp0.."

echo Starting PitFUSION...
echo.
echo Dashboard and private Lovat API proxy: http://localhost:8080/
echo.
if not exist "%ROOT%\tools\local_server.py" (
  echo [ERROR] Local server is missing: tools\local_server.py
  pause
  exit /b 1
)
if not exist "%ROOT%\.env" (
  echo [WARN] No .env file found. The dashboard will start, but Lovat Internet mode will report that it is not configured.
  echo         Copy .env.example to .env and set LOVAT_EXPORT_URL and LOVAT_API_KEY.
)
start "" "http://localhost:8080/"
cd /d "%ROOT%"
python "tools\local_server.py"
if errorlevel 1 (
  echo.
  echo [ERROR] PitFUSION local server stopped or failed to start.
  pause
)
