# OneNotes sunucusu (comed.onenotes.ai)

Huawei Cloud İstanbul · `ssh enes@213.250.146.158` (yalnız anahtarla giriş)

## Güncelleme — Render gibi

GitHub'da `main` dalına push yeterli. Sunucu her dakika GitHub'a bakar, yeni
commit görürse kendini günceller (`deploy/auto_update.sh`,
`onenotes-autodeploy.timer`). Bir-iki dakika sonra
`https://comed.onenotes.ai/health` yeni sürümü gösterir.

## Test ortamı (comed-test.onenotes.ai)

Aynı sunucuda canlının ikinci kopyası: `test` dalı → `/opt/onenotes-test`
(127.0.0.1:8078, Docker projesi `onenotes-test`, ayrı veritabanı, 1 CPU / 1.5 GB
sınırlı). Akış: önce `test` dalına push, test adresinde dene, sonra `main`.

| Ne | Komut |
|---|---|
| İlk kurulum (bir kez) | `sudo bash /opt/onenotes/app/deploy/test_ortami_kur.sh` |
| Test logları | `sudo journalctl -t onenotes-test-app -f` |
| Test güncelleme logları | `sudo journalctl -u onenotes-test-autodeploy -n 50` |
| Testi canlının son hâliyle yenile | `sudo bash /opt/onenotes-test/app/deploy/test_veriyi_yenile.sh --evet` |
| Test eklentisi (yerelde) | `python scripts/build_extension.py --test` → `store_assets/test_paketi` |

Oturum anahtarı ve veritabanı şifresi canlıdan farklıdır; hesaplar ve şifreler
veritabanıyla birlikte kopyalanır. Gerçek hasta verisi gelmeye başlayınca
canlıdan teste kopyalama bırakılır.

## Sık kullanılan komutlar (sunucuda)

| Ne | Komut |
|---|---|
| Uygulama logları (canlı) | `sudo journalctl -t onenotes-app -f` |
| Otomatik güncelleme logları | `sudo journalctl -u onenotes-autodeploy -n 50` |
| Elle güncelle | `/opt/onenotes/app/deploy/deploy.sh` |
| Yeniden başlat | `cd /opt/onenotes/app && sudo docker compose restart app` |
| Durum | `cd /opt/onenotes/app && sudo docker compose ps` |
| Elle yedek | `sudo systemctl start onenotes-backup` |
| Yedekler | `sudo ls -lh /var/backups/onenotes` |
| API anahtarı değiştir | `sudo bash /opt/onenotes/app/deploy/set_secrets.sh` |
| Otomatik güncellemeyi kapat | `sudo systemctl disable --now onenotes-autodeploy.timer` |

## Neler kurulu

- Docker: `app` (FastAPI, 127.0.0.1:8077) + `db` (PostgreSQL 16)
- nginx + Let's Encrypt (comed.onenotes.ai, onenotes.ai — sertifikalar otomatik yenilenir)
- Gece 03:00 PostgreSQL yedeği, 14 gün saklanır
- Loglar 30 gün / en fazla 2 GB
- fail2ban, ufw (22/80/443), otomatik güvenlik güncellemeleri
- Gizli değerler: `/opt/onenotes/app/.env` (yalnız root okur, Git'e girmez)
