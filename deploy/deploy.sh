#!/bin/bash
# Sunucudaki son sürümü kurar ve çalıştırır.
# Normalde GitHub'a push yeterli: auto_update.sh bir dakika içinde bunu çağırır.
#   Canlı: main dalı   -> /opt/onenotes       (comed.onenotes.ai, 127.0.0.1:8077)
#   Test : test dalı   -> /opt/onenotes-test  (comed-test.onenotes.ai, 127.0.0.1:8078)
# Ortam değişkenleri yoksa canlı varsayılır; test için systemd birimi verir
# (bkz. deploy/test_ortami_kur.sh).
set -euo pipefail
ROOT=${ONENOTES_ROOT:-/opt/onenotes}
BRANCH=${ONENOTES_BRANCH:-main}
PROJECT=${ONENOTES_PROJECT:-onenotes}
PORT=${ONENOTES_PORT:-8077}
REPO=$ROOT/repo.git
APP_DIR=$ROOT/app
FILES=(-f docker-compose.yml)
[ -n "${ONENOTES_COMPOSE_EXTRA:-}" ] && FILES+=(-f "$ONENOTES_COMPOSE_EXTRA")

git --git-dir="$REPO" --work-tree="$APP_DIR" checkout -f "$BRANCH"
cd "$APP_DIR"
echo "[$PROJECT] Sürüm: $(git --git-dir="$REPO" log -1 --format='%h %s' "$BRANCH")"

[ -f .env ] || { echo ".env yok; önce deploy/set_secrets.sh çalıştırılmalı."; exit 1; }

sudo docker compose -p "$PROJECT" "${FILES[@]}" build --pull
sudo docker compose -p "$PROJECT" "${FILES[@]}" up -d --remove-orphans

for _ in $(seq 1 60); do
  if health=$(curl -fsS -m 3 "http://127.0.0.1:$PORT/health" 2>/dev/null); then
    echo "Uygulama ayakta: $health"
    git --git-dir="$REPO" rev-parse "$BRANCH" > "$ROOT/.deployed"
    sudo docker image prune -f >/dev/null
    exit 0
  fi
  sleep 2
done
echo "Uygulama 2 dakikada açılmadı. Son loglar:"
sudo journalctl -t "$PROJECT-app" -n 60 --no-pager
exit 1
