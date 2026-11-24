# Cloudflare arkasına alma ve giriş ekranlarında robot doğrulaması

Durum (25 Kasım 2026): kod hazır, canlıda **kapalı**. `comed.onenotes.ai` şu an
doğrudan sunucuya (213.250.146.158) çözülüyor; anahtarlar girilmedikçe giriş
ekranları eskisi gibi çalışır.

## 1. Robot doğrulaması (reCAPTCHA ya da Cloudflare Turnstile)

Kutu şu formlarda çıkar ve sunucu her girişte doğrular: yönetici girişi
(`/admin/login`), hastane yöneticisi girişi (`/hastane/login`), doktorun
**şifreli** girişi (`/doctor/login` ikinci adım). Microsoft kurum girişi
Microsoft'un kendi korumasını kullanır. Mobil uygulama ve eklentinin API
girişleri kutu gösteremez; onları hatalı deneme kilidi (5 deneme → 5 dk) ve
nginx hız sınırı korur.

Anahtarları **siz** oluşturursunuz (hesap açmak bizde değil):

- Cloudflare Turnstile (önerilen, Cloudflare'e geçince aynı panel):
  Cloudflare › Turnstile › Add site › alan adı `comed.onenotes.ai`, mod "Managed".
- Google reCAPTCHA v2 ("Ben robot değilim" kutusu): https://www.google.com/recaptcha/admin

Sunucuda `/opt/onenotes/app/.env`:

```
CAPTCHA_PROVIDER=turnstile          # ya da recaptcha
CAPTCHA_SITE_KEY=...                # sitede görünen anahtar
CAPTCHA_SECRET_KEY=...              # gizli anahtar (kimseyle paylaşmayın)
```

Sonra uygulamayı yeniden başlatın (`docker compose up -d app`). İçerik güvenlik
politikası (CSP) seçilen servisin betik/çerçeve adreslerine kendiliğinden izin
verir. Doğrulama servisine ulaşılamazsa giriş reddedilir (kapı açık kalmaz).

## 2. Cloudflare arkasına alma

1. Cloudflare'de `onenotes.ai` bölgesinde `comed` kaydını **Proxied** (turuncu bulut) yapın.
2. SSL/TLS › **Full (strict)** (sunucudaki Let's Encrypt sertifikası kalır).
3. Sunucuda gerçek IP: `deploy/cloudflare-real-ip.conf` dosyasını
   `/etc/nginx/snippets/` altına koyup `server { … }` bloğuna
   `include snippets/cloudflare-real-ip.conf;` ekleyin, `nginx -t && systemctl reload nginx`.
   Liste için ayda bir: `sudo bash deploy/cloudflare_ips_yenile.sh`.
4. Neden gerekli: Cloudflare açıkken nginx'e bağlanan adres Cloudflare'in
   sunucusudur. Bu ayar olmadan giriş hız sınırı bütün doktorları tek IP sayar
   ve robot doğrulaması yanlış IP görür. Başlığa yalnız Cloudflare adreslerinden
   güvenilir; başkası `CF-Connecting-IP` uydurup IP'sini gizleyemez.
5. Uygulama tarafında değişiklik yok: nginx `X-Forwarded-For $remote_addr`
   gönderir, uygulama `FORWARDED_ALLOW_IPS=172.16.0.0/12` ile gerçek IP'yi görür.
6. Sertifika yenileme (certbot, port 80) Cloudflare açıkken de çalışır; sorun
   çıkarsa Cloudflare'de `/.well-known/acme-challenge/*` için önbellek atlama kuralı ekleyin.

## 3. Eklentinin bilgi sızdırmaması (aynı gün yapıldı)

- `bridge/config` artık yalnız doktorun **kendi hastanesinin** COMED adresini verir
  (eskiden bütün hastanelerin adresleri her doktora gidiyordu).
- Giriş ekranının "Microsoft mu, şifre mi?" sorusu, müşterimiz olsun olmasın
  Microsoft 365 kullanan her kurum alan adına aynı yanıtı verir
  (`auth.giris_yontemi`, `sso.kurumsal_alan_mi`): hangi kurumlarla
  çalıştığımız buradan anlaşılmaz.
- Eklenti paketinde hastane adı/adresi yok (yalnız `*.comed.mlpcare.com` izni ve sunucu adresi).
