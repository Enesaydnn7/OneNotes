#!/bin/bash
# PostgreSQL yedeği: /var/backups/onenotes, 14 günden eskiler silinir.
# onenotes-backup.timer her gece 03:00'te çalıştırır.
set -euo pipefail
DIR=/var/backups/onenotes
FILE="$DIR/onenotes-$(date +%Y-%m-%d_%H%M).dump"

cd /opt/onenotes/app
docker compose exec -T db pg_dump -U onenotes -d onenotes -Fc > "$FILE.part"
mv "$FILE.part" "$FILE"
chmod 600 "$FILE"
find "$DIR" -name 'onenotes-*.dump' -mtime +14 -delete
echo "Yedek alındı: $FILE ($(du -h "$FILE" | cut -f1))"
