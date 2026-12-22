@echo off
rem Install Python dependencies for running from source.
rem Pure ASCII on purpose: cmd parses .bat in the OEM codepage.
setlocal
cd /d "%~dp0"
if not exist "requirements.txt" (
    echo requirements.txt not found.
    pause
    exit /b 1
)
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3 -m pip install -r requirements.txt
) else (
    python -m pip install -r requirements.txt
)
if errorlevel 1 (
    echo.
    echo Failed to install dependencies. Make sure Python 3.9+ is installed and on PATH.
    pause
    exit /b 1
)
echo.
echo Dependencies installed. Run the launcher bat to start the app.
pause
