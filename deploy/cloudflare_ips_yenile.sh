#!/usr/bin/env bash
# Cloudflare IP listesini yenile ve nginx'i yeniden yükle (sunucuda, sudo ile).
# Liste nadiren değişir; ayda bir cron yeterli. Liste indirilemezse eski dosya kalır.
set -euo pipefail
OUT=/etc/nginx/snippets/cloudflare-real-ip.conf
TMP=$(mktemp)
{
  echo "# Otomatik üretildi: $(date -Iseconds) — deploy/cloudflare_ips_yenile.sh"
  echo "real_ip_header CF-Connecting-IP;"
  echo "real_ip_recursive on;"
  for list in ips-v4 ips-v6; do
    curl -fsS --max-time 15 "https://www.cloudflare.com/${list}" | sed -E 's#^(.+)$#set_real_ip_from \1;#'
  done
} > "$TMP"
if [ "$(grep -c set_real_ip_from "$TMP")" -lt 10 ]; then
  echo "Liste eksik indi; dokunulmadı." >&2
  rm -f "$TMP"
  exit 1
fi
install -m 644 "$TMP" "$OUT"
rm -f "$TMP"
nginx -t && systemctl reload nginx
echo "Cloudflare IP listesi güncellendi: $OUT"
