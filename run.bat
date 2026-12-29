@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist "python\pythonw.exe" (
    start "" "python\pythonw.exe" spotify_dl_gui.py
) else if exist "python\python.exe" (
    start "" "python\python.exe" spotify_dl_gui.py
) else (
    echo Компоненты ещё не установлены. Сначала запусти install.bat.
    pause
    exit /b 1
)
