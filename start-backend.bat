@echo off
cd /d "%~dp0backend"
if not exist venv\Scripts\python.exe (
  echo First run: installing Python packages. This takes a few minutes.
  py -3 -m venv venv || goto fail
)
venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || goto fail
if not exist .env copy .env.example .env
echo.
echo Backend is starting. Keep this window open.
rem Stop an older copy of this backend, if one is still running.
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*app.main:app*--app-dir*saree-catalog*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
venv\Scripts\python -m uvicorn app.main:app --port 8000 --app-dir "%~dp0backend"
pause
exit /b
:fail
echo.
echo Something failed. Copy the text above and send it to Claude.
pause
