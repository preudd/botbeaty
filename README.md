BeautyMasterBot
Telegram-бот для записи клиентов.

Функции
запись через ссылку мастера

оплата подписки (ЮKassa)

уведомления и дайджесты

прокси-чат с клиентом

webhook/polling, Docker, бэкапы

Стек
Python 3.12, aiogram 3, FastAPI, SQLAlchemy async, PostgreSQL, Redis, APScheduler, Alembic

Быстрый запуск
.env.example → .env, вписать BOT_TOKEN

Docker:

bash
docker compose up --build
Без Docker: см. open.bat (Windows) или DEPLOY_LOCAL.md
