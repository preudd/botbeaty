@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment ^(Python 3.12 or 3.11 recommended^)...
  py -3.12 -m venv .venv
  if errorlevel 1 py -3.11 -m venv .venv
  if errorlevel 1 py -3.10 -m venv .venv
  if errorlevel 1 (
    echo.
    echo Install Python 3.12 x64 and ensure "py" launcher works, then delete folder .venv and run again.
    echo https://www.python.org/downloads/
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 (
  echo Failed to activate .venv
  pause
  exit /b 1
)

python -m pip install --upgrade pip -q
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo pip install failed
  pause
  exit /b 1
)

echo Running migrations ^(Alembic^)...
alembic upgrade head
if errorlevel 1 (
  echo.
  echo Alembic failed. Check DATABASE_URL in .env. Fresh SQLite DB may need: alembic stamp 0001
  echo For Docker: docker compose up -d db redis
  pause
  exit /b 1
)

echo.
echo Starting API + bot ^(polling^) on http://127.0.0.1:8000
echo Health: http://127.0.0.1:8000/health
echo Stop: close this window or run stop_bot.bat / open.bat option 2
echo.
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000

endlocal
