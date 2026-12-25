@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo First-time setup needed. Running setup_windows.bat...
    call setup_windows.bat
)

.venv\Scripts\python.exe main.py %*
if errorlevel 1 pause
