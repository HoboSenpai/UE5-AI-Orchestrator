@echo off
setlocal
title Build Standalone UE5 Prototype Orchestrator EXE
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10+ is required to build the standalone .exe, but Python was not found on PATH.
    pause
    exit /b 1
)

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10 or newer is required. Detected version:
    python --version
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv virtual environment.
        pause
        exit /b 1
    )
)

echo Upgrading pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip. Aborting build.
    pause
    exit /b 1
)

echo Installing dependencies from requirements.txt...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies from requirements.txt. Aborting build.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\pyinstaller.exe" (
    echo [ERROR] PyInstaller was not found in .venv after installing requirements.txt.
    pause
    exit /b 1
)

echo Building standalone executable with PyInstaller...
".venv\Scripts\pyinstaller.exe" --noconfirm --onefile --windowed --name "UE5_Prototype_Orchestrator" gui_app.py
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed. Check output above.
    pause
    exit /b 1
)

if exist "dist\UE5_Prototype_Orchestrator.exe" (
    copy /Y "dist\UE5_Prototype_Orchestrator.exe" "UE5_Prototype_Orchestrator.exe" >nul
    if errorlevel 1 (
        echo [ERROR] Built EXE in dist\, but failed to copy it to the root folder.
        pause
        exit /b 1
    )
    echo.
    echo SUCCESS! Created UE5_Prototype_Orchestrator.exe in this folder.
    pause
    exit /b 0
) else (
    echo [ERROR] Build failed: dist\UE5_Prototype_Orchestrator.exe was not created.
    pause
    exit /b 1
)
