@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

echo.
echo === Проверка Docker ===
docker info >nul 2>&1
if errorlevel 1 (
  echo.
  echo [ОШИБКА] Docker не отвечает.
  echo 1) Запустите программу "Docker Desktop" с рабочего стола или из меню Пуск.
  echo 2) Подождите, пока в трее исчезнет "Starting..." ^(иногда 1–3 минуты^).
  echo 3) Запустите этот файл снова.
  echo.
  pause
  exit /b 1
)

echo Docker работает. Поднимаю PostgreSQL и Redis...
docker compose up -d db redis
if errorlevel 1 (
  echo Команда docker compose завершилась с ошибкой.
  pause
  exit /b 1
)

echo.
docker compose ps
echo.
echo Ожидание готовности БД ^(10 сек^)...
timeout /t 10 /nobreak >nul

if exist ".venv\Scripts\python.exe" (
  echo.
  echo === Миграции базы ^(alembic^) ===
  ".venv\Scripts\python.exe" -m alembic upgrade head
  if errorlevel 1 (
    echo Alembic завершился с ошибкой. Проверьте DATABASE_URL в .env
    pause
    exit /b 1
  )
) else (
  echo.
  echo Папки .venv нет. Один раз запустите open.bat ^→ пункт 1^), чтобы создать окружение,
  echo затем снова этот файл ИЛИ вручную: .venv\Scripts\python -m alembic upgrade head
)

echo.
echo === Готово ===
echo База и Redis запущены. Дальше: open.bat ^→ пункт 1 ^(запуск бота^).
echo.
pause
endlocal
