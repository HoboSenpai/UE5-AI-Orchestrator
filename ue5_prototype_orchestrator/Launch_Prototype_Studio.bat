@echo off
title UE5 AI Prototype Orchestrator
cd /d "%~dp0"

if exist "UE5_Prototype_Orchestrator.exe" (
    start "" "UE5_Prototype_Orchestrator.exe"
    exit /b 0
)

where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.10+ was not found on PATH.
    echo Install Python from python.org or ask your developer to run Build_Windows_EXE.bat first.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Setting up local environment on first launch...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

start "" ".venv\Scripts\pythonw.exe" gui_app.py
exit /b 0
