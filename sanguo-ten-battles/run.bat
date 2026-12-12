@echo off
cd /d "%~dp0"
python main.py %*
echo.
echo [Program exited]
if "%~1"=="" pause
