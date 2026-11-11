#!/bin/bash
# Otomatik güncellemeyi (GitHub main -> sunucu) kurar. sudo ile çalıştırılır.
# Kapatmak için: sudo systemctl disable --now onenotes-autodeploy.timer
set -euo pipefail

cat > /etc/systemd/system/onenotes-autodeploy.service <<'EOF'
[Unit]
Description=OneNotes: GitHub main değiştiyse sunucuyu güncelle
After=network-online.target docker.service

[Service]
Type=oneshot
User=enes
ExecStart=/opt/onenotes/app/deploy/auto_update.sh
EOF

cat > /etc/systemd/system/onenotes-autodeploy.timer <<'EOF'
[Unit]
Description=OneNotes otomatik güncelleme kontrolü (her dakika)

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now onenotes-autodeploy.timer
systemctl list-timers onenotes-autodeploy.timer --no-pager
