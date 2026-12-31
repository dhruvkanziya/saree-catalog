@echo off
cd /d "%~dp0frontend"
call npm install || goto fail
echo.
echo Keep this window open. Your browser will open by itself.
call npm run dev -- --open
pause
exit /b
:fail
echo.
echo Something failed. Copy the text above and send it to Claude.
pause
