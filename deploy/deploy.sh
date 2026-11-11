#!/bin/bash
# Sunucudaki son main sürümünü kurar ve çalıştırır.
# Normalde GitHub'a push yeterli: auto_update.sh bir dakika içinde bunu çağırır.
# Elle: git push server main  ->  ssh enes@<sunucu> /opt/onenotes/app/deploy/deploy.sh
set -euo pipefail
REPO=/opt/onenotes/repo.git
APP_DIR=/opt/onenotes/app

git --git-dir="$REPO" --work-tree="$APP_DIR" checkout -f main
cd "$APP_DIR"
echo "Sürüm: $(git --git-dir="$REPO" log -1 --format='%h %s' main)"

[ -f .env ] || { echo ".env yok; önce deploy/set_secrets.sh çalıştırılmalı."; exit 1; }

sudo docker compose build --pull
sudo docker compose up -d --remove-orphans

for _ in $(seq 1 60); do
  if health=$(curl -fsS -m 3 http://127.0.0.1:8077/health 2>/dev/null); then
    echo "Uygulama ayakta: $health"
    git --git-dir="$REPO" rev-parse main > /opt/onenotes/.deployed
    sudo docker image prune -f >/dev/null
    exit 0
  fi
  sleep 2
done
echo "Uygulama 2 dakikada açılmadı. Son loglar:"
sudo journalctl -t onenotes-app -n 60 --no-pager
exit 1
