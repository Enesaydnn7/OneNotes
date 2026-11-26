#!/bin/bash
# Test ortamını (comed-test.onenotes.ai) canlıyla aynı sunucuya kurar. Bir kez,
# sudo ile çalıştırılır:  sudo bash deploy/test_ortami_kur.sh
#
#   Canlı: /opt/onenotes       main dalı  127.0.0.1:8077  proje "onenotes"
#   Test : /opt/onenotes-test  test dalı  127.0.0.1:8078  proje "onenotes-test"
#
# Test ortamının veritabanı, oturum anahtarı ve yönetici şifresi ayrıdır: canlı
# hesaplar ve kayıtlar orada yoktur, oradaki oturum canlıda geçmez. Yapay zekâ,
# Microsoft ve Turnstile anahtarları canlıdan kopyalanır (ekrana basılmaz).
# Yeniden çalıştırmak güvenlidir: var olan .env ve veritabanına dokunmaz.
set -euo pipefail
LIVE=/opt/onenotes
ROOT=/opt/onenotes-test
HOST=comed-test.onenotes.ai
OWNER=enes
GITHUB=git@github.com:Enesaydnn7/OneNotes.git

mkdir -p "$ROOT/app"
chown "$OWNER:$OWNER" "$ROOT" "$ROOT/app"
if [ ! -d "$ROOT/repo.git" ]; then
  sudo -u "$OWNER" env GIT_SSH_COMMAND="ssh -i /home/$OWNER/.ssh/github_onenotes -o BatchMode=yes -o IdentitiesOnly=yes" \
    git clone -q --bare "$GITHUB" "$ROOT/repo.git"
fi

ENV="$ROOT/app/.env"
if [ ! -f "$ENV" ]; then
  copy() { grep -E "^$1=" "$LIVE/app/.env" || true; }
  {
    echo "# Test ortamı ($HOST) — test_ortami_kur.sh üretti $(date +%F)"
    echo "APP_PORT=8078"
    echo "APP_IMAGE=onenotes-app-test:latest"
    echo "LOG_TAG=onenotes-test"
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
    echo "SESSION_SECRET=$(openssl rand -hex 32)"
    echo "ADMIN_USER=admin"
    echo "ADMIN_PASS=$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
    echo "PUBLIC_BASE_URL=https://$HOST"
    # Test ortamında gerçek hasta yok: hasta girişi sabit test koduyla açılır.
    echo "PATIENT_TEST_OTP_ENABLED=true"
    for key in OPENAI_API_KEY GEMINI_API_KEY MICROSOFT_CLIENT_ID MICROSOFT_CLIENT_SECRET \
               FORWARDED_ALLOW_IPS CAPTCHA_PROVIDER CAPTCHA_SITE_KEY CAPTCHA_SECRET_KEY; do
      copy "$key"
    done
  } > "$ENV"
  chown root:root "$ENV"
  chmod 600 "$ENV"
  echo ".env oluşturuldu: $ENV"
else
  echo ".env zaten var, dokunulmadı."
fi

cat > /etc/systemd/system/onenotes-test-autodeploy.service <<EOF
[Unit]
Description=OneNotes TEST: GitHub test dalı değiştiyse test ortamını güncelle
After=network-online.target docker.service

[Service]
Type=oneshot
User=$OWNER
Environment=ONENOTES_ROOT=$ROOT
Environment=ONENOTES_BRANCH=test
Environment=ONENOTES_PROJECT=onenotes-test
Environment=ONENOTES_PORT=8078
Environment=ONENOTES_COMPOSE_EXTRA=docker-compose.test.yml
ExecStart=$ROOT/app/deploy/auto_update.sh
EOF

cat > /etc/systemd/system/onenotes-test-autodeploy.timer <<'EOF'
[Unit]
Description=OneNotes TEST otomatik güncelleme kontrolü (her dakika)

[Timer]
OnBootSec=3min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
EOF

# İlk kurulumda auto_update.sh henüz çalışma klasöründe yok: dalı bir kez çıkar.
if [ ! -f "$ROOT/app/deploy/auto_update.sh" ]; then
  sudo -u "$OWNER" git --git-dir="$ROOT/repo.git" --work-tree="$ROOT/app" checkout -f test
fi

systemctl daemon-reload
systemctl enable --now onenotes-test-autodeploy.timer
systemctl start onenotes-test-autodeploy.service || true
systemctl list-timers 'onenotes*' --no-pager
