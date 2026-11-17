# Kurum hesabıyla giriş (Microsoft) — kurulum

Doktor "Kurum hesabıyla giriş (Microsoft)"e basar, hastanesinin Microsoft giriş
sayfasında kendi mail ve şifresiyle (gerekirse telefon onayıyla) girer ve OneNotes'a
döner. Şifre OneNotes'a hiç gelmez. Hangi hastanenin ve hangi doktorun girebileceğine
yine biz karar veririz (Yönetim Merkezi).

Bir kez **bizim** yapacağımız kurulum (1–2) ve her hastane için **hastanenin**
yapacağı tek adım (3) var.

## 1. OneNotes uygulama kaydı (bir kez, ~10 dakika)

Kayıt OneNotes'un **kendi** Microsoft hesabında (kiracısında) durmalı ki bütün
hastaneler aynı kaydı kullanabilsin. (Yalnız MLP denemesi için MLP'nin içinde de
açılabilir; başka hastaneye geçerken kayıt OneNotes kiracısına taşınır, kodda
değişen bir şey olmaz — yalnız iki ayar.)

1. https://portal.azure.com → **Microsoft Entra ID** → **Uygulama kayıtları
   (App registrations)** → **Yeni kayıt (New registration)**
2. Ad: `OneNotes`
3. Desteklenen hesap türleri: **Herhangi bir kuruluş dizinindeki hesaplar
   (Multitenant)** — kişisel Microsoft hesapları DEĞİL.
4. Yönlendirme URI'si: **Web** → `https://comed.onenotes.ai/auth/microsoft/callback`
5. Kaydettikten sonra **Kimlik doğrulama (Authentication)** → Web'e iki adres daha ekle:
   - `https://comed.onenotes.ai/auth/microsoft/consent`
   - (yerel deneme için) `http://localhost:8000/auth/microsoft/callback`
6. **Sertifikalar ve gizli diziler (Certificates & secrets)** → **Yeni gizli anahtar**
   → süre 24 ay → oluşan **Değer (Value)**'i hemen kopyala (bir kez görünür).
7. **API izinleri**: varsayılan `User.Read` yeterli; ek izin gerekmez
   (girişte yalnız `openid profile email` istenir).
8. **Genel bakış (Overview)** sayfasındaki **Uygulama (istemci) kimliği** = client ID.

## 2. Sunucuya iki ayar (biz)

Sunucudaki `/opt/onenotes/app/.env`:

```
MICROSOFT_CLIENT_ID=<Uygulama (istemci) kimliği>
MICROSOFT_CLIENT_SECRET=<gizli anahtar değeri>
PUBLIC_BASE_URL=https://comed.onenotes.ai
```

Gizli anahtar sohbete/e-postaya yazılmaz: yerelde `private_backups/` altındaki bir
dosyaya konur, sunucuya oradan aktarılır. Yeniden başlatınca giriş sayfasında ve
eklentinin yan panelinde "Kurum hesabıyla giriş (Microsoft)" düğmesi görünür.

## 3. Her hastane için

**Yönetim Merkezi'nde (biz):**
1. Hastaneyi düzenle → Doktor girişi: **Kurum hesabıyla giriş — Microsoft**
2. Kurumun Microsoft alan adı: örn. `mlpcare.com` → Kaydet (kiracı kimliği
   Microsoft'tan kendiliğinden bulunur; MLP: `89f96904-…-e6254692d040`).
3. Formda çıkan **onay bağlantısını** kopyala, hastanenin bilgi işlemine gönder.
   (Hastane yöneticisi de aynı bağlantıyı kendi `/hastane` panelinde görür.)
4. Doktor hesaplarını **kurum e-postasıyla** aç (`ayse.yilmaz@hastane.com`);
   şifre üretilmez. İstersen "onay bekleyen hesap" seçeneğiyle hesabı olmayan
   doktor ilk girişte istek bırakır, yönetici Onayla/Reddet der.

**Hastanenin bilgi işlemi (bir kez):**
1. Onay bağlantısını Microsoft yöneticisi (Global Admin ya da Cloud Application
   Administrator) açar → izinleri görür (yalnız ad, e-posta ile oturum açma) → **Kabul et**.
2. (İsteğe bağlı, önerilir) Kurumsal uygulamalar → OneNotes → Özellikler →
   **Kullanıcı ataması gerekli = Evet** ve yalnız doktor grubunu ata. Böylece
   gruptaki olmayan biri girmeye çalışırsa Microsoft daha baştan reddeder.

## Mobil uygulama

Mobilde aynı düğme var. Giriş telefonun tarayıcısında açılır; doktor girince
"OneNotes uygulamasına geri dönün" yazar, uygulama girişi kendiliğinden alır.
Azure'da ek ayar gerekmez (aynı Web geri dönüş adresi kullanılır).

## Güvenlik notları

- Yetki kodu akışı + PKCE; durum (state) ve tek kullanımlık nonce imzalı çerezde.
- Microsoft'un kimlik belgesi (id_token) RS256 imzası Microsoft'un yayımladığı
  anahtarlarla doğrulanır; alıcı (client ID), veren (kiracı), süre ve nonce denetlenir.
- Hesap ilk girişte Microsoft'taki değişmez kimliğe (kiracı + oid) bağlanır; aynı
  e-posta sonradan başka birine verilse bile o kişi bu hesaba giremez.
- Kiracısı Yönetim Merkezi'nde tanımlı olmayan kurum, hesabı olmayan ya da
  kapatılmış doktor giremez. Şifre formu Microsoft hesaplarını düğmeye yönlendirir.
