#!/usr/bin/env bash
# Первичная настройка Ubuntu на VPS: Docker, Compose, UFW.
# Запуск на сервере: sudo bash scripts/vps-bootstrap.sh
set -euo pipefail

if [[ "${EUID:-}" -ne 0 ]]; then
  echo "Запустите от root: sudo bash $0"
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get upgrade -y
apt-get install -y docker.io docker-compose-v2 git curl ca-certificates ufw

systemctl enable --now docker

echo ">>> Проверка Docker..."
docker run --rm hello-world

echo ">>> UFW: SSH, HTTP, HTTPS"
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
ufw status verbose

echo ""
echo "Готово. Далее:"
echo "  1) git clone <ваш-репо> && cd <папка>"
echo "  2) cp .env.example .env && nano .env"
echo "  3) см. DEPLOY_VPS.md — команда docker compose с -f deploy/compose.prod-ports.yml"
