# VPS в продакшене (Ubuntu + Docker + HTTPS)

Я **не имею доступа** к вашему серверу: команды ниже выполняете **вы** в SSH. Всё нужное для автоматизации уже в репозитории (`scripts/`, `deploy/`).

## 0. На сервере: первый вход

```bash
ssh root@ВАШ_IP
```

## 1. Bootstrap (Docker + UFW)

Скопируйте проект на сервер **или** клонируйте репозиторий, затем из **корня проекта**:

```bash
sudo bash scripts/vps-bootstrap.sh
```

## 2. Конфигурация `.env` на сервере

```bash
cp .env.example .env
nano .env
```

Обязательно для контейнеров `db` / `redis`:

- `LOCAL_DEV=false`
- `USE_POLLING=false` (после настройки HTTPS и домена)
- `POSTGRES_PASSWORD` — свой сильный пароль
- `REDIS_PASSWORD` — свой (тот же, что в `REDIS_URL` после `redis://:`)
- `DATABASE_URL=postgresql+asyncpg://postgres:ТОТ_ЖЕ_ПАРОЛЬ@db:5432/booking`
- `REDIS_URL=redis://:ТОТ_ЖЕ_REDIS_ПАРОЛЬ@redis:6379/0`
- `BOT_TOKEN`, `WEBHOOK_SECRET`
- `WEBHOOK_BASE_URL=https://ваш-домен.ru` (без слэша в конце)
- `YOOKASSA_*`, `YOOKASSA_RETURN_URL=https://ваш-домен.ru/...`

Пока домена нет — временно `USE_POLLING=true` и локальные проверки `curl http://127.0.0.1:8000/health`.

## 3. Запуск стека (прод-порты)

### Вариант A: стандартный compose + overlay портов

Из корня репозитория:

```bash
docker compose -f docker-compose.yml -f deploy/compose.prod-ports.yml up -d --build
docker compose -f docker-compose.yml -f deploy/compose.prod-ports.yml ps
curl -s http://127.0.0.1:8000/health/ready
```

Логи приложения:

```bash
docker compose -f docker-compose.yml -f deploy/compose.prod-ports.yml logs -f app
```

## 4. Домен и HTTPS (Caddy)

1. У регистратора: **A-запись** `@` и при необходимости `www` → **IPv4** сервера.
2. На сервере:

```bash
sudo apt install -y caddy
sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile
```

Замените `example.com` на ваш домен. Сохраните и:

```bash
sudo systemctl enable --now caddy
sudo systemctl status caddy
```

3. В `.env` выставьте `WEBHOOK_BASE_URL=https://ваш-домен.ru`, `USE_POLLING=false`, перезапуск:

```bash
docker compose -f docker-compose.yml -f deploy/compose.prod-ports.yml up -d
```

Проверка снаружи:

```bash
curl -s https://ваш-домен.ru/health
```

## 5. ЮKassa

ЛК → HTTP-уведомления → URL:

`https://ваш-домен.ru/payments/yookassa`

HTTP Basic: пользователь = **Shop ID**, пароль = **секретный ключ**. Событие `payment.succeeded`.

## 6. Бэкапы

Сервис `backup` в `docker-compose.yml` пишет дампы в `./backups` на хосте — следите за местом на диске и копируйте архивы наружу.
