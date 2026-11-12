#!/bin/bash
# Tüm test paketini sunucudaki PostgreSQL'e karşı çalıştırır.
# Asıl veritabanına dokunmaz: geçici onenotes_test veritabanı açılıp silinir.
# Çalıştırma: sudo bash deploy/test_postgres.sh (docker yetkisi gerekir).
# pytest uygulama imajında yok; yalnız geçici test kabına kurulur.
set -uo pipefail
cd /opt/onenotes/app
set -a; . ./.env; set +a
PSQL=(docker compose exec -T db psql -U onenotes -d onenotes -q)

docker compose build -q app
docker compose up -d db
until docker compose exec -T db pg_isready -U onenotes -d onenotes >/dev/null 2>&1; do sleep 1; done
"${PSQL[@]}" -c "DROP DATABASE IF EXISTS onenotes_test" -c "CREATE DATABASE onenotes_test"

# Kaynak klasörün tamamı (testler mobil/mağaza dosyalarını da okur) bağlanır;
# .env gizlenir ki testler gerçek anahtarlarla çalışmasın.
docker run --rm --network onenotes_default \
  -v "$PWD":/src:ro -v /dev/null:/src/.env:ro -w /src \
  -e PYTHONDONTWRITEBYTECODE=1 -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e HOME=/tmp \
  -e DATABASE_URL="postgresql://onenotes:${POSTGRES_PASSWORD}@db:5432/onenotes_test" \
  onenotes-app:latest sh -c "pip install -q --user pytest >/dev/null 2>&1; python scripts/run_tests_postgres.py"
status=$?

"${PSQL[@]}" -c "DROP DATABASE IF EXISTS onenotes_test"
[ $status -eq 0 ] && echo "SONUÇ: tüm testler PostgreSQL'de geçti." || echo "SONUÇ: testlerde hata var."
exit $status
