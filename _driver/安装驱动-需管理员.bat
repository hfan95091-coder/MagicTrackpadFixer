@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  AmtPtp driver install (needs admin)
echo ============================================
echo.
net session >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Not running as administrator.
    echo Right-click this file and choose "Run as administrator".
    echo.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
echo Done. Log: %~dp0install.log
pause
