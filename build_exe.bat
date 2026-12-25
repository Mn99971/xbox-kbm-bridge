@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Building Standalone XboxKBMBridge.exe
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Creating build virtual environment...
    python -m venv .venv
)

echo Installing dependencies + PyInstaller...
set VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true
call .venv\Scripts\python.exe -m pip install --upgrade pip
call .venv\Scripts\pip.exe install -r requirements.txt pyinstaller

echo Building executable...
call .venv\Scripts\pyinstaller.exe --clean --noconfirm XboxKBMBridge.spec

echo.
if exist "dist\XboxKBMBridge.exe" (
    echo [SUCCESS] Built standalone app: dist\XboxKBMBridge.exe
    echo You can send ONLY that single .exe to anyone on Windows!
    echo (They just need the ViGEmBus driver, which the app helps install.)
) else (
    echo [ERROR] Build failed. Check output above.
)
pause
