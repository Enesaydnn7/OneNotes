#!/bin/bash
# SSH'ta şifreyle ve root ile girişi kapatır; yalnız anahtarla giriş kalır.
# Çalıştırmadan önce anahtarla girişin çalıştığı doğrulanmış olmalı.
set -euo pipefail

# sshd ilk eşleşen değeri alır; 00- öneki cloud-init'in 50- dosyasından önce gelir.
cat > /etc/ssh/sshd_config.d/00-onenotes.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PubkeyAuthentication yes
EOF
sshd -t
systemctl reload ssh
sshd -T | grep -E "^(passwordauthentication|permitrootlogin|pubkeyauthentication) "
