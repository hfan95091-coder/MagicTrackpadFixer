@echo off
rem Launch from source without elevation (targeted reconnect only).
rem Pure ASCII on purpose: cmd parses .bat in the OEM codepage.
setlocal
set "HERE=%~dp0"
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pythonw.exe "%HERE%main.pyw" %*
    exit /b 0
)
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pyw.exe -3 "%HERE%main.pyw" %*
    exit /b 0
)
echo.
echo   pythonw.exe not found.
echo   Install Python 3.9+ and add it to PATH, or use installer\install.bat
echo   to run the bundled exe without Python.
echo.
pause
exit /b 1
