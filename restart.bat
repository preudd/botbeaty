@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo Stopping bot on port 8000...
call "%~dp0stop_bot.bat"
timeout /t 2 /nobreak >nul

echo Starting bot...
call "%~dp0run_bot.bat"

endlocal
