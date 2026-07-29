@echo off
setlocal EnableExtensions
set "PYTHONUTF8=1"
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run.py %*
    exit /b !errorlevel!
)

where python.exe >nul 2>nul
if not errorlevel 1 (
    python run.py %*
    exit /b !errorlevel!
)

echo [VideoCrawler] Python 3.10+ is required.
pause
exit /b 1
