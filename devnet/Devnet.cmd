@echo off
cd /d "%~dp0"
python -I -B start.py --test
if errorlevel 1 goto done
python -I -B start.py
:done
pause
