@echo off
setlocal
set "MANGA_HOME=%~dp0"
if not exist "%MANGA_HOME%.venv\Scripts\python.exe" (
    echo Bitte zuerst setup.cmd starten.
    exit /b 1
)
set "PYTHONPATH=%MANGA_HOME%"
if "%~1"=="" (
    "%MANGA_HOME%.venv\Scripts\python.exe" -P -m manga_translator.cloud_catalog --help
    exit /b
)
"%MANGA_HOME%.venv\Scripts\python.exe" -P -m manga_translator.cloud_catalog %*
exit /b %ERRORLEVEL%
