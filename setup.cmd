@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" %*
set "SETUP_RESULT=%ERRORLEVEL%"
echo.
if not "%SETUP_RESULT%"=="0" echo Einrichtung fehlgeschlagen. Die Meldung oben zeigt den Grund.
pause
exit /b %SETUP_RESULT%
