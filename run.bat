@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
where pythonw >nul 2>&1
if errorlevel 1 (
    echo pythonw не найден, запускаю с консолью.
    python spotify_dl_gui.py
    pause
) else (
    start "" pythonw spotify_dl_gui.py
)
