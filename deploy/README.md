# OneNotes sunucusu (comed.onenotes.ai)

Huawei Cloud İstanbul · `ssh enes@213.250.146.158` (yalnız anahtarla giriş)

## Güncelleme — Render gibi

GitHub'da `main` dalına push yeterli. Sunucu her dakika GitHub'a bakar, yeni
commit görürse kendini günceller (`deploy/auto_update.sh`,
`onenotes-autodeploy.timer`). Bir-iki dakika sonra
`https://comed.onenotes.ai/health` yeni sürümü gösterir.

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
