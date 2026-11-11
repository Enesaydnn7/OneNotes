#!/bin/bash
# OneNotes sunucusu tek seferlik hazırlık (Ubuntu 24.04). sudo ile çalıştırılır.
# Güvenlik güncellemeleri, fail2ban, ufw, Docker, log saklama ve gece yedeği.
# SSH sertleştirmesi ayrı: deploy/ssh_hardening.sh (önce anahtarla giriş doğrulanır).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
APP_DIR=/opt/onenotes/app

echo "== 1/6 Paket güncellemeleri"
apt-get update -q
apt-get -y -q -o Dpkg::Options::=--force-confold upgrade
apt-get install -y -q unattended-upgrades fail2ban ufw ca-certificates curl
echo 'APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";' > /etc/apt/apt.conf.d/20auto-upgrades

echo "== 2/6 Docker"
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

echo "== 3/6 Loglar: 30 gün, en fazla 2 GB"
mkdir -p /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/onenotes.conf <<'EOF'
[Journal]
Storage=persistent
MaxRetentionSec=30day
SystemMaxUse=2G
EOF
systemctl restart systemd-journald

echo "== 4/6 fail2ban (SSH: 10 dakikada 5 hatalı deneme -> 1 saat engel)"
cat > /etc/fail2ban/jail.d/onenotes-sshd.local <<'EOF'
[sshd]
enabled = true
backend = systemd
maxretry = 5
findtime = 10m
bantime = 1h
EOF
systemctl enable fail2ban
systemctl restart fail2ban

echo "== 5/6 Güvenlik duvarı: yalnız 22, 80, 443"
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "== 6/6 Gece yedeği (03:00, 14 gün saklanır)"
mkdir -p /var/backups/onenotes
chmod 700 /var/backups/onenotes
cat > /etc/systemd/system/onenotes-backup.service <<EOF
[Unit]
Description=OneNotes PostgreSQL yedeği
After=docker.service

[Service]
Type=oneshot
ExecStart=$APP_DIR/deploy/backup.sh
EOF
cat > /etc/systemd/system/onenotes-backup.timer <<'EOF'
[Unit]
Description=OneNotes gece yedeği

[Timer]
OnCalendar=*-*-* 03:00:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now onenotes-backup.timer

echo
echo "Hazırlık bitti."
[ -f /var/run/reboot-required ] && echo "Not: çekirdek güncellendi; uygun bir anda yeniden başlatılmalı." || true
