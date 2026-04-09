@echo off
setlocal EnableExtensions
cd /d "%~dp0"

:menu
echo.
echo ========================================
echo   Beauty booking bot
echo ========================================
echo   [1] Start bot ^(run in this window - Ctrl+C to stop^)
echo   [2] Stop bot ^(free port 8000^)
echo   [3] Restart ^(stop then start in this window^)
echo   [0] Exit menu
echo ========================================
set /p CHOICE="Select 0-3: "

if "%CHOICE%"=="1" goto start_bot
if "%CHOICE%"=="2" goto stop_only
if "%CHOICE%"=="3" goto restart_here
if "%CHOICE%"=="0" goto end
echo Invalid choice.
goto menu

:start_bot
call "%~dp0run_bot.bat"
goto menu

:stop_only
call "%~dp0stop_bot.bat"
pause
goto menu

:restart_here
call "%~dp0stop_bot.bat"
timeout /t 2 /nobreak >nul
call "%~dp0run_bot.bat"
goto menu

:end
endlocal
