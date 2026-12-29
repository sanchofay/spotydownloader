@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
title Установка Spotify to m4a
echo.
echo ===== Установка Spotify to m4a =====
echo.

echo [1/4] Проверяю Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo ОШИБКА: Python не найден.
    echo Установи Python 3.11 или новее: https://www.python.org/downloads/
    echo В установщике обязательно поставь галку Add python.exe to PATH.
    echo Если Python уже стоит, а ошибка осталась: Параметры, Приложения,
    echo Дополнительные параметры приложений, Псевдонимы выполнения приложений,
    echo и выключи python.exe и python3.exe.
    echo Потом запусти install.bat снова.
    echo.
    pause
    exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo.
    echo ОШИБКА: нужен Python 3.11 или новее. Скачай свежий: https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)
python --version

echo.
echo [2/4] Ставлю spotDL и yt-dlp. Это займёт пару минут...
python -m pip install -U spotdl "yt-dlp[default]"
if errorlevel 1 (
    echo.
    echo ОШИБКА: не удалось установить spotDL. Проверь интернет и запусти install.bat снова.
    echo.
    pause
    exit /b 1
)

echo.
echo [3/4] Скачиваю ffmpeg...
python -m spotdl --download-ffmpeg
if errorlevel 1 (
    echo.
    echo ОШИБКА: не удалось скачать ffmpeg. Проверь интернет и запусти install.bat снова.
    echo.
    pause
    exit /b 1
)

echo.
echo [4/4] Проверяю Deno...
set DENO_OK=0
where deno >nul 2>&1
if not errorlevel 1 set DENO_OK=1
if exist "%USERPROFILE%\.spotdl\deno.exe" set DENO_OK=1
if "%DENO_OK%"=="1" (
    echo Deno уже есть.
) else (
    python -m spotdl --download-deno
    if errorlevel 1 (
        echo Через spotDL не вышло, пробую winget...
        winget install --id DenoLand.Deno -e --accept-package-agreements --accept-source-agreements
        if errorlevel 1 (
            echo.
            echo ПРЕДУПРЕЖДЕНИЕ: Deno не установился. Без него часть треков не скачается.
            echo Поставь вручную, команды есть в README.txt, раздел про Deno.
        )
    )
)

echo.
echo ===== Проверка =====
python -m spotdl --version
python -m yt_dlp --version
echo.
echo Готово. Теперь запускай run.bat
echo.
pause
