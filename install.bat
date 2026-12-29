@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
rem APPDIR — абсолютный путь папки программы (работает и при запуске с относительным путём)
set "APPDIR=%CD%"
set PYTHONUTF8=1
title Установка Spoty Downloader

set "LOG=%APPDIR%\install.log"
set "PY=%APPDIR%\python\python.exe"
set "PYW=%APPDIR%\python\pythonw.exe"
rem Автономный CPython 3.12 (python-build-standalone): системный Python не нужен вообще
set "PYTAR=%TEMP%\spoty_python.tar.gz"
set "PYURL=https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%%2B20261215-x86_64-pc-windows-msvc-install_only.tar.gz"
set "NO_PAUSE=0"
if /i "%~1"=="--no-pause" set "NO_PAUSE=1"

echo.
echo ===== Установка Spoty Downloader =====
echo Системный Python не нужен: программа поставит свой, в эту же папку.
echo.
call :log "=== запуск установки ==="

echo [1/4] Готовлю Python 3.12...
if exist "%PY%" goto :python_ok
echo Скачиваю Python (около 48 МБ)...
curl.exe -L --fail --retry 2 -o "%PYTAR%" "%PYURL%"
if errorlevel 1 goto :fail_python
tar -xzf "%PYTAR%" -C "%APPDIR%"
if errorlevel 1 goto :fail_python
del "%PYTAR%" >nul 2>&1
:python_ok
if not exist "%PY%" goto :fail_python
"%PY%" --version
call :log "Python готов"

echo.
echo [2/4] Ставлю spotDL и yt-dlp. Это займёт пару минут...
"%PY%" -m ensurepip --upgrade >nul 2>&1
if errorlevel 1 goto :fail_deps
"%PY%" -m pip install --disable-pip-version-check --no-warn-script-location -U spotdl "yt-dlp[default]"
if errorlevel 1 goto :fail_deps
call :log "spotDL и yt-dlp установлены"

echo.
echo [3/4] Проверяю ffmpeg...
set "FFMPEG_OK=0"
where ffmpeg >nul 2>&1
if not errorlevel 1 set "FFMPEG_OK=1"
if exist "%USERPROFILE%\.spotdl\ffmpeg.exe" set "FFMPEG_OK=1"
if "%FFMPEG_OK%"=="1" (
    echo ffmpeg уже есть.
) else (
    echo Скачиваю ffmpeg...
    "%PY%" -m spotdl --download-ffmpeg
    if errorlevel 1 (
        echo Повторяю скачивание ffmpeg...
        "%PY%" -m spotdl --download-ffmpeg
        if errorlevel 1 goto :fail_ffmpeg
    )
)
call :log "ffmpeg готов"

echo.
echo [4/4] Проверяю Deno...
set "DENO_OK=0"
where deno >nul 2>&1
if not errorlevel 1 set "DENO_OK=1"
if exist "%USERPROFILE%\.spotdl\deno.exe" set "DENO_OK=1"
if "%DENO_OK%"=="1" (
    echo Deno уже есть.
) else (
    "%PY%" -m spotdl --download-deno
    if errorlevel 1 (
        echo Через spotDL не вышло, пробую winget...
        winget install --id DenoLand.Deno -e --accept-package-agreements --accept-source-agreements
        if errorlevel 1 (
            echo ПРЕДУПРЕЖДЕНИЕ: Deno не установился. Без него часть треков не скачается.
            echo Поставь его позже: повтори install.bat
            call :log "ПРЕДУПРЕЖДЕНИЕ: Deno не установился"
        )
    )
)
call :log "Deno проверен"

echo.
echo ===== Проверка =====
"%PY%" -c "import spotdl, yt_dlp, tkinter; from importlib.metadata import version; print('spotDL', version('spotdl')); print('yt-dlp', version('yt-dlp')); print('tkinter: OK')" > "%TEMP%\spoty_verify.txt" 2>&1
if errorlevel 1 goto :fail_verify
type "%TEMP%\spoty_verify.txt"
type "%TEMP%\spoty_verify.txt" >> "%LOG%"
del "%TEMP%\spoty_verify.txt" >nul 2>&1
if not exist "%PYW%" (
    echo ПРЕДУПРЕЖДЕНИЕ: pythonw.exe не найден, программа будет запускаться с консолью.
    call :log "ПРЕДУПРЕЖДЕНИЕ: pythonw.exe не найден"
)
call :log "установка завершена успешно"

echo.
echo ===== Готово =====
echo Запускай программу через run.bat
echo Повторный запуск install.bat обновляет spotDL и yt-dlp до свежих версий.
echo.
if "%NO_PAUSE%"=="1" exit /b 0
pause
exit /b 0

:fail_python
call :log "ОШИБКА: не удалось скачать или распаковать Python"
echo.
echo ОШИБКА: не удалось скачать или распаковать Python.
echo Проверь интернет и свободное место, затем запусти install.bat снова.
goto :fail_end

:fail_deps
call :log "ОШИБКА: не удалось установить spotDL/yt-dlp"
echo.
echo ОШИБКА: не удалось установить spotDL и yt-dlp.
echo Проверь интернет и запусти install.bat снова.
goto :fail_end

:fail_ffmpeg
call :log "ОШИБКА: не удалось скачать ffmpeg"
echo.
echo ОШИБКА: не удалось скачать ffmpeg. Без него программа не работает.
echo Проверь интернет и запусти install.bat снова.
goto :fail_end

:fail_verify
call :log "ОШИБКА: проверка компонентов не прошла"
echo.
echo ОШИБКА: компоненты установлены, но не проходят проверку. Подробности:
type "%TEMP%\spoty_verify.txt"
type "%TEMP%\spoty_verify.txt" >> "%LOG%"
echo Запусти install.bat снова. Если ошибка повторяется, пришли файл install.log.
goto :fail_end

:fail_end
call :log "установка прервана"
echo.
echo Журнал установки: %LOG%
if "%NO_PAUSE%"=="1" exit /b 1
pause
exit /b 1

:log
echo [%DATE% %TIME%] %~1>> "%LOG%"
exit /b 0
