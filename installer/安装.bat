@echo off
rem Double-click installer for Magic Trackpad Fixer.
rem Per-user install: no admin rights needed here. The app itself
rem asks for elevation when it starts, because it needs to touch
rem Bluetooth pairing data.
rem Pure ASCII on purpose (cmd parses .bat in the OEM codepage).
setlocal
set "HERE=%~dp0"
if not exist "%HERE%install.ps1" (
    echo.
    echo   install.ps1 not found next to this file.
    echo.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%install.ps1"
echo.
pause
