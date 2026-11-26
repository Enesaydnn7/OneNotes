#!/usr/bin/env bash
# Cloudflare IP listesini yenile: nginx gerçek IP ayarı + güvenlik duvarı (ufw).
# Sunucuda root ile; /etc/cron.d/onenotes-cloudflare ayda bir çalıştırır.
#
# 26 Kasım 2026'dan beri onenotes.ai ve comed.onenotes.ai Cloudflare arkasında:
# - nginx: istemcinin gerçek IP'si CF-Connecting-IP'den, YALNIZ Cloudflare
#   adreslerinden gelince (giriş hız sınırları doktor başına çalışsın).
# - ufw: 80/443 yalnız Cloudflare adreslerine açık; sunucuya IP ile doğrudan
#   gelinemez (Cloudflare'in saldırı koruması atlanamasın). SSH (22) değişmez.
# Liste indirilemezse ya da eksikse hiçbir şeye dokunulmaz.
set -euo pipefail
OUT=/etc/nginx/conf.d/cloudflare-real-ip.conf
v4=$(curl -fsS --max-time 20 https://www.cloudflare.com/ips-v4)
v6=$(curl -fsS --max-time 20 https://www.cloudflare.com/ips-v6)
if [ "$(echo "$v4" | grep -c /)" -lt 10 ] || [ "$(echo "$v6" | grep -c /)" -lt 5 ]; then
  echo "Cloudflare listesi eksik indi; dokunulmadı." >&2
  exit 1
fi
TMP=$(mktemp)
{
  echo "# Otomatik üretildi: $(date -Iseconds) — deploy/cloudflare_ips_yenile.sh"
  echo "real_ip_header CF-Connecting-IP;"
  echo "real_ip_recursive on;"
  for net in $v4 $v6; do echo "set_real_ip_from $net;"; done
} > "$TMP"
install -m 644 "$TMP" "$OUT"
rm -f "$TMP"
nginx -t
systemctl reload nginx

# Güvenlik duvarı: önce Cloudflare izinleri, sonra herkese açık 80/443 kuralları kalkar.
for net in $v4 $v6; do
  ufw allow proto tcp from "$net" to any port 80,443 comment cloudflare >/dev/null
done
for rule in "80/tcp" "443/tcp"; do
  ufw --force delete allow "$rule" >/dev/null 2>&1 || true
done
echo "Cloudflare listesi güncellendi: nginx $(grep -c set_real_ip_from "$OUT") aralık, ufw $(ufw status | grep -c cloudflare) kural"
