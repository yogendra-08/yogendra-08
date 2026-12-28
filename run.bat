@echo off
cd /d "%~dp0"
if "%1"=="--demo" (python build.py --demo) else (python build.py --fetch)
python preview.py
python tools\check_compat.py
echo.
echo Open preview\index.html in your browser.
