@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 run_app.py
) else (
    python run_app.py
)

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] App exited with code %errorlevel%.
    echo Make sure Python 3.10 - 3.15 ^(Python 3.12 recommended, 64-bit^) is installed.
    pause
)
