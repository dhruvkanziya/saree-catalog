@echo off
cd /d "%~dp0"
if not exist backend\venv\Scripts\python.exe (
  echo Run start-backend.bat once first.
  pause
  exit /b 1
)
backend\venv\Scripts\python deploy.py
pause
