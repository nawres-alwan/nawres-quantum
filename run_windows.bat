@echo off
REM Nawres Quantum launcher for Windows: double-click this file.
title Nawres Quantum
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto run

echo First run: creating a Python environment in .venv (takes a few minutes)...
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo Could not create the environment. Install Python 3.10+ from python.org
  echo or open "Anaconda Prompt" and follow README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
".venv\Scripts\python.exe" -m pip install -e . --no-deps

:run
".venv\Scripts\python.exe" -m nawres_quantum %*
pause
