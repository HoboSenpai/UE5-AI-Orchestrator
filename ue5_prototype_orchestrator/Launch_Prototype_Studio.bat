@echo off
setlocal
title UE5 AI Prototype Orchestrator
cd /d "%~dp0"

if exist "UE5_Prototype_Orchestrator.exe" (
    start "" "UE5_Prototype_Orchestrator.exe"
    exit /b 0
)

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10+ was not found on PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/ ^(check "Add Python to PATH"^)
    echo or ask your developer to run Build_Windows_EXE.bat first.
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
    echo Setting up local virtual environment on first launch...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv virtual environment.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    if errorlevel 1 (
        echo [ERROR] Failed to upgrade pip. Check your internet connection and try again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install required packages from requirements.txt.
        pause
        exit /b 1
    )
)

start "" ".venv\Scripts\pythonw.exe" gui_app.py
if errorlevel 1 (
    echo [ERROR] Failed to launch gui_app.py.
    pause
    exit /b 1
)
exit /b 0
