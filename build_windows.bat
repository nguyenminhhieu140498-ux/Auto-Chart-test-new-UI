@echo off
setlocal
REM Always run relative to the repository folder containing this script
cd /d "%~dp0"

echo === Building Auto Charting for Cosmetic Data (Windows Installer) ===
echo Working directory: %CD%

if not exist .venv (
    python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -r build_requirements.txt
python build_windows_installer.py
echo Done! Check the dist\ folder for Windows Setup .exe and Portable .zip.
pause
