# Деплой на VPS: упаковка проекта (без .env и venv) -> scp -> распаковка в /opt/beauty-bot -> docker compose build + up.
# Требуется: SSH до сервера (часто нужен VPN, напр. Amnezia), ключ root@сервер в ssh-agent или ~/.ssh.
# При необходимости: $env:VPS_HOST = "188.225.42.68"

$ErrorActionPreference = "Stop"
$Vps = if ($env:VPS_HOST) { $env:VPS_HOST } else { "188.225.42.68" }
$RemoteDir = "/opt/beauty-bot"
$ScriptRoot = $PSScriptRoot
$ProjectRoot = (Resolve-Path (Join-Path $ScriptRoot "..")).Path
$Parent = Split-Path $ProjectRoot -Parent
$Leaf = Split-Path $ProjectRoot -Leaf
$Tar = Join-Path $env:TEMP "beauty-bot-deploy.tar.gz"

Write-Host "Pack: $ProjectRoot -> $Tar" -ForegroundColor Cyan
if (Test-Path $Tar) { Remove-Item $Tar -Force }

& tar -czf $Tar `
  --exclude=".venv" `
  --exclude="data" `
  --exclude="__pycache__" `
  --exclude=".cursor" `
  --exclude="backups" `
  --exclude="*.pyc" `
  --exclude=".env" `
  --exclude="node_modules" `
  -C $Parent $Leaf

if (-not (Test-Path $Tar)) { throw "tar failed" }

Write-Host "SCP -> root@${Vps}:/tmp/" -ForegroundColor Cyan
scp -o StrictHostKeyChecking=no -o ConnectTimeout=30 $Tar "root@${Vps}:/tmp/beauty-bot-deploy.tar.gz"

# На сервере: снять зависшее слияние/rebase в каталоге деплоя (если когда-то клонировали git туда),
# затем перезаписать дерево из архива и пересобрать контейнеры.
$bash = "cd $RemoteDir && if [ -d .git ]; then git merge --abort 2>/dev/null || true; git rebase --abort 2>/dev/null || true; git reset --hard HEAD 2>/dev/null || true; fi && tar -xzf /tmp/beauty-bot-deploy.tar.gz --strip-components=1 && rm -f /tmp/beauty-bot-deploy.tar.gz && docker compose -f docker-compose.prod.yml up -d --build && docker compose -f docker-compose.prod.yml ps && curl -sf http://127.0.0.1:8000/health && echo && curl -sf http://127.0.0.1:8000/health/ready && echo"

Write-Host "SSH: extract + compose up --build" -ForegroundColor Cyan
ssh -o StrictHostKeyChecking=no -o ConnectTimeout=30 "root@${Vps}" $bash

Write-Host "Done." -ForegroundColor Green
