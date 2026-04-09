# Локальный прод: PostgreSQL + Redis + Docker

Цель — окружение, близкое к продакшену: **без `LOCAL_DEV`**, реальный **PostgreSQL** и **Redis**, FSM в Redis, блокировки брони и chat-proxy на Redis.

## 1. Переменные окружения

Скопируйте `.env.example` в `.env` и заполните как минимум `BOT_TOKEN`, `WEBHOOK_SECRET`.

- **`LOCAL_DEV=false`** — включены проверки Redis при старте, `RedisStorage` для FSM, реальный клиент Redis.
- **`DATABASE_URL`** — строка asyncpg, например `postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/booking`.
- **`REDIS_URL`** — с паролем, если Redis включён с `requirepass`: `redis://:changeme_redis@127.0.0.1:6379/0` (символ `:` перед паролем обязателен).

В **docker-compose** контейнер `app` должен использовать хосты **`db`** и **`redis`** в URL (см. закомментированный блок в `.env.example`).

## 2. Запуск только Postgres и Redis (uvicorn на хосте)

Удобно для разработки: базы в Docker, приложение локально.

```bash
docker compose up -d db redis
```

Дождитесь `healthy` у сервисов. В `.env` укажите `127.0.0.1` в `DATABASE_URL` и `REDIS_URL` (как в примере выше).

Миграции и сервер:

```bash
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Если **`LOCAL_DEV=false`**, а Redis недоступен, приложение **не поднимется** (fail-fast с понятным сообщением в логах).

## 3. Полный стек в Docker (app + db + redis)

Подготовьте `.env`: для контейнера `app` раскомментируйте строки с `db` и `redis` в URL (см. `.env.example`).

```bash
docker compose up --build
```

Контейнер `app` при старте выполняет `alembic upgrade head`, затем uvicorn.

Проверки:

- `GET http://127.0.0.1:8000/health` — процесс жив, секрет вебхука задан.
- `GET http://127.0.0.1:8000/health/ready` — успешный `SELECT 1` к БД и `PING` Redis; при ошибке **503** и тело с ключами `database` / `redis`.

Порты по умолчанию на хосте: **5432** (Postgres), **6379** (Redis), **8000** (app). Их можно переопределить переменными `POSTGRES_PORT` и `REDIS_PORT`.

## 4. Что изменилось по сравнению с LOCAL_DEV

| Аспект | `LOCAL_DEV=true` | `LOCAL_DEV=false` (локальный прод) |
|--------|------------------|-------------------------------------|
| Redis | fakeredis (in-memory) | `REDIS_URL`, ping при старте |
| FSM | MemoryStorage | RedisStorage |
| БД | чаще SQLite + create_all | PostgreSQL + Alembic (рекомендуется) |
| Падение без Redis | нет | да, при старте |

## 5. Риски

- Несовпадение **`REDIS_URL`** с паролем из Docker (`REDIS_PASSWORD`) — старт упадёт или `/health/ready` вернёт 503.
- Для вебхука Telegram и ЮKassa нужен **публичный HTTPS**; на `127.0.0.1` оставьте **`USE_POLLING=true`** для отладки.
- Сервис `backup` в compose не обязателен для локального прогона; в проде настройте отдельно.
