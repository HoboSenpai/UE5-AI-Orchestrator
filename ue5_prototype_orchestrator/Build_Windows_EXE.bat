@echo off
title Build Standalone UE5 Prototype Orchestrator EXE
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.10+ is required to build the standalone .exe.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
".venv\Scripts\pyinstaller.exe" --noconfirm --onefile --windowed --name "UE5_Prototype_Orchestrator" gui_app.py

if exist "dist\UE5_Prototype_Orchestrator.exe" (
    copy /Y "dist\UE5_Prototype_Orchestrator.exe" "UE5_Prototype_Orchestrator.exe" >nul
    echo.
    echo SUCCESS! Created UE5_Prototype_Orchestrator.exe in this folder.
) else (
    echo Build failed. Check output above.
)
pause
