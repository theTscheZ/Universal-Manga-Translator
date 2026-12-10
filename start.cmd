@echo off
setlocal
set "MANGA_HOME=%~dp0"
if not exist "%MANGA_HOME%.venv\Scripts\pythonw.exe" (
    echo Bitte zuerst setup.cmd starten.
    pause
    exit /b 1
)
pushd "%MANGA_HOME%"
start "" "%MANGA_HOME%.venv\Scripts\pythonw.exe" -m manga_translator.desktop
popd
