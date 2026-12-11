@echo off
REM Run the Nawres Quantum test suite (after run_windows.bat created .venv).
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install -q -r requirements-dev.txt
".venv\Scripts\python.exe" -m pytest -q
pause
