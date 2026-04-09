# Beauty booking — Telegram SaaS

**Пошаговый запуск простым языком:** см. [ПОШАГОВО.md](ПОШАГОВО.md).

**Локальный прод (PostgreSQL + Redis, как в бою):** см. [DEPLOY_LOCAL.md](DEPLOY_LOCAL.md).

**VPS в интернете (Ubuntu, Docker, Caddy):** см. [DEPLOY_VPS.md](DEPLOY_VPS.md) и `scripts/vps-bootstrap.sh`.

**Быстрый режим без Docker:** в `.env` задайте `LOCAL_DEV=true` и `DATABASE_URL=sqlite+aiosqlite:///./data/booking.db` — SQLite (файл в `data/`), FSM в памяти, Redis эмулируется. Запуск: **`open.bat`** → **1**.

Multi-tenant бот записи: один бот, мастера с `t.me/<bot>?start=<slug>`, подписка, ЮKassa, PostgreSQL, Redis, APScheduler.

## Стек

- Python 3.12, aiogram 3, FastAPI, SQLAlchemy 2 async, Alembic, Redis (FSM), APScheduler, docker-compose.

## Быстрый старт (Docker)

1. Скопируйте `.env.example` в `.env`, заполните `BOT_TOKEN`, для продакшена — `WEBHOOK_BASE_URL`, `WEBHOOK_SECRET`, ЮKassa.

2. Для compose укажите:

   `DATABASE_URL=postgresql+asyncpg://postgres:postgres@db:5432/booking`  

   `REDIS_URL=redis://redis:6379/0`

3. Запуск:

   ```bash
   docker compose up --build
   ```

4. Приложение: `http://localhost:8000`, health: `GET /health`.

5. В BotFather включите webhook-домен и прокси (если нужно). Бот сам выставит webhook на `{WEBHOOK_BASE_URL}{WEBHOOK_PATH}` с секретом `X-Telegram-Bot-Api-Secret-Token`.

## Локально без Docker

PostgreSQL и Redis локально, затем:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
```

Локальный поллинг:

```env
USE_POLLING=true
```

```bash
uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000
```

## Потоки

- **Клиент:** ссылка с `start=<slug>` → услуга → дата → время → подтверждение. Если подписка мастера неактивна — запись закрыта.
- **Мастер:** `/master` → slug → trial + расписание + демо-услуга. Меню: «Мои записи», «Подписка».  
  `/addservice Название минуты цена` — добавить услугу.
- **Чат:** в карточке записи «Написать» — прокси сообщений; `/cancel_chat` — выход.
- **Оплата:** «Подписка» → «Продлить» (redirect ЮKassa). Webhook: `POST /payments/yookassa` с Basic (`shopId` / `secret_key`). Не доверять `return_url`; подписка продлевается только по `payment.succeeded` и уникальному `payment_id`.

## Бэкапы

Сервис `backup` в `docker-compose` делает `pg_dump` в `./backups` каждые 6 часов.

## Переменные окружения

См. `.env.example`: слоты, таймзона, `TRIAL_DAYS`, цена подписки, часы утреннего дайджеста мастерам и т.д.

## Windows: `open.bat`, `restart.bat`, `stop_bot.bat`

- Виртуальное окружение создаётся с **Python 3.12** (`py -3.12`). Если раньше ставили зависимости на 3.14 — удалите папку `.venv` и запустите снова.
- **`open.bat`** — меню: запуск бота (в этом окне; остановка — **Ctrl+C**), остановка процесса на порту **8000**, перезапуск.
- **`stop_bot.bat`** — завершить процесс, слушающий порт 8000.
- **`restart.bat`** — остановка и снова полный запуск (`run_bot.bat`).

Перед запуском нужны **PostgreSQL** и **Redis**. Проще всего: запустить **Docker Desktop**, затем **`docker-up.bat`** в каталоге проекта (или `docker compose up -d db redis`).
