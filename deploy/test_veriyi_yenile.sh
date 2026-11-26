#!/bin/bash
# Test ortamının veritabanını canlının o anki hâliyle değiştirir: hastaneler,
# hesaplar (şifreleriyle), kayıtlar, sesler, aktarımlar. Testte yapılmış her şey
# silinir. Canlıya dokunmaz (yalnız okur).
#   sudo bash /opt/onenotes-test/app/deploy/test_veriyi_yenile.sh --evet
# Gerçek hasta verisi canlıya gelmeye başladıktan sonra KULLANILMAZ.
set -euo pipefail
[ "${1:-}" = "--evet" ] || {
  echo "Testteki bütün veri silinip yerine canlının kopyası konacak. Onaylamak için: --evet"
  exit 1
}
LIVE_DB=onenotes-db-1
TEST_DB=onenotes-test-db-1
TEST_APP=onenotes-test-app-1

docker inspect "$TEST_DB" >/dev/null 2>&1 || { echo "Test veritabanı ($TEST_DB) çalışmıyor."; exit 1; }
docker stop "$TEST_APP" >/dev/null 2>&1 || true
docker exec "$LIVE_DB" pg_dump -U onenotes -d onenotes -Fc \
  | docker exec -i "$TEST_DB" pg_restore -U onenotes -d onenotes --clean --if-exists --no-owner --no-privileges
docker start "$TEST_APP" >/dev/null
echo "Test veritabanı canlının $(date '+%F %H:%M') kopyasıyla yenilendi."
