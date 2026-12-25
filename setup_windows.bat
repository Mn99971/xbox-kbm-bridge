@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Xbox KBM Bridge - Windows Setup
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not on PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/
    echo (Check "Add Python to PATH" during installation.)
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/3] Creating virtual environment...
    python -m venv .venv
) else (
    echo [1/3] Virtual environment already exists.
)

echo [2/3] Installing Python packages (vgamepad, pynput)...
call .venv\Scripts\python.exe -m pip install --upgrade pip
call .venv\Scripts\pip.exe install -r requirements.txt

echo.
echo [3/3] Checking ViGEmBus driver...
sc query ViGEmBus >nul 2>nul
if errorlevel 1 (
    echo [INFO] ViGEmBus driver not detected yet.
    echo Installing via winget (or download manually from GitHub: Nefarius/ViGEmBus)...
    where winget >nul 2>nul
    if not errorlevel 1 (
        winget install --id Nefarius.ViGEmBus -e --accept-source-agreements --accept-package-agreements
    ) else (
        echo Please install ViGEmBus manually from:
        echo   https://github.com/nefarius/ViGEmBus/releases
    )
) else (
    echo [OK] ViGEmBus driver is installed!
)

echo.
echo Setup complete! Run "run.bat" to start the Xbox KBM Bridge.
pause
