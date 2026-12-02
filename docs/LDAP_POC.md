# OneNotes — Kurumsal giriş (Microsoft / LDAP) ve hastane PoC rehberi

2 Aralık 2026 · v4.4.0. Bu belge hastaneye gitmeden önce okunur; bilgi işleme
gönderilecek metin, PoC adımları ve bilgi işlemin soracağı zor soruların yanıtları
buradadır.

## 1. İki yol

| | Microsoft (Entra ID) | Kurumsal (LDAP / Active Directory) |
|---|---|---|
| Ne zaman | Hastane Microsoft 365 kullanıyor | Microsoft yok; hastanenin kendi AD sunucusu var |
| Doktor ne yapar | E-postasını yazar → hastanenin Microsoft sayfası | E-postasını yazar → "Hastane şifreniz" kutusu (Windows şifresi) |
| Şifre nereye gider | Microsoft'a (OneNotes görmez) | Giriş anında şifreli bağlantıyla hastanenin AD'sine (saklanmaz) |
| MFA | Var (hastanenin Microsoft ayarı) | Yok (LDAP'ın doğası) |
| Bilgi işlemden istenen | Onay bağlantısına bir kez "Kabul et" | 636 portu (yalnız bizim IP), sertifika, kullanıcı biçimi |
| Ayrılan çalışan | Microsoft'ta kapatılınca giremez | AD'de kapatılınca giremez |

İkisinde de doktora OneNotes şifresi verilmez; hesabı açıp kapatmak bizde ve
hastane yöneticisindedir. Giriş ekranı tektir (`/giris`); yöntem e-postanın alan
adından bulunur. Gmail vb. "kayıtlı değil" uyarısı alır, şifre kutusu açılmaz.
Önce **"Microsoft 365 kullanıyor musunuz?"** diye sorun: kullanıyorsa Microsoft
yolu daha kolay ve MFA'lıdır.

## 2. Admin panelinde hastane ekleme

Yönetim Merkezi → Hastaneler → Yeni hastane → **Doktor ve yönetici girişi**:

- **Microsoft:** alan adını yazın (örn. `mlpcare.com`); kiracı Microsoft'tan bulunur,
  onay bağlantısı çıkar → bilgi işleme gönderin.
- **LDAP:** alan adı (doktorların e-posta uzantısı) + LDAPS adresi + kullanıcı biçimi
  + arama kökü (+ isteğe bağlı grup, kök sertifika, sertifikadaki ad).
  - **Bilgi işleme gönderilecekler → Metni kopyala:** hazır talep metni.
  - **Bağlantıyı dene:** kaydetmeden ağ + sertifika denemesi (kimseyle girmez).
  - **Kullanıcıyla dene:** test kullanıcısının e-posta + şifresiyle; adı, e-postası ve
    grupları görünür. Şifre saklanmaz, kayda yazılmaz.
  - Birden çok DC: adres kutusuna boşlukla yazın (`ldaps://dc01:636 ldaps://dc02:636`),
    biri kapalıysa öbürü denenir.
  - IP ile bağlanılıyor ve sertifikada iç ad yazıyorsa: **Sertifikadaki sunucu adı**.

Kullanıcı biçimleri: `{email}` (AD'de oturum adı/UPN e-postayla aynıysa),
`HASTANE\{user}`, `{user}@hastane.local`, OpenLDAP için
`uid={user},ou=people,dc=hastane,dc=local` (`{user}` = e-postanın @ öncesi).

Doktorlar e-postalarıyla eklenir (tek tek ya da Toplu ekle). "Hesabı olmayan doktor
ilk girişte onay bekleyen hesap açtırabilsin" açıksa doktor kendisi girer, hesabı
kapalı açılır, hastane yöneticisi Onayla der. Yönetici de e-postasıyla eklenir ve
aynı hastane şifresiyle girer.

## 3. Bilgi işleme gönderilecek metin (LDAP)

Admin panelindeki "Metni kopyala" düğmesi bunu hastane adıyla üretir:

1. Güvenlik duvarı: YALNIZ `213.250.146.158` → AD sunucusu **TCP 636 (LDAPS)**.
2. LDAPS adresi (dışarıdan erişilecek ad/IP) ve iç CA ise kök sertifika (.pem/.cer).
3. Kullanıcı biçimi: UPN e-postayla aynıysa yeterli; değilse NetBIOS etki alanı adı.
4. Arama kökü (Base DN); isteğe bağlı OneNotes AD grubu.
5. Bir test kullanıcısı.

## 4. PoC — ilk kez giden ekip için senaryo

**Gitmeden (1–2 hafta önce):** Microsoft 365 sorusu → LDAP ise metni gönderin.
Test ortamında (`comed-test.onenotes.ai`) hastaneyi açın.

**PoC günü (test ortamında):**
1. Bilgi işlem 636'yı açar → **Bağlantıyı dene** yeşil. Kırmızıysa mesaj ne
   yapılacağını söyler (port kapalı / sertifika süresi dolmuş / ad uyuşmuyor /
   kök sertifika eksik).
2. **Kullanıcıyla dene** (test kullanıcısı) → ad ve gruplar görünür.
3. Kaydet; doktorları e-postayla ekleyin; başhekimi yönetici yapın.
4. Beş deneme (hepsi 2 Aralık'ta deneme dizininde yapıldı, sonuçlar aşağıda):
   doğru şifre girer · yanlış şifre girmez · grupta olmayan girmez · hesapsız e-posta
   girmez · gmail "kayıtlı değil".
5. Gerçek doktor kendi hastane şifresiyle girer, görüşme kaydeder, rapor, COMED.
6. Bilgi işleme Admin → Giriş denemeleri gösterilir (e-posta, sonuç, IP, saat; şifre yok).

**Başarılıysa canlıya:** aynı ayarlar canlı admin panelinde; port izni ikisinde de
geçerli (aynı sunucu, aynı IP).

**İki hastaneli PoC (biri Entra, biri LDAP):** iki hastane ayrı açılır; alan adı aynı
olabilir (örn. ikisi de @mlpcare.com). Giriş ekranı önce kişinin hesabına bakar: hesabı
Entra'lı hastanedeyse Microsoft'a, LDAP'lı hastanedeyse "Hastane şifreniz"e gider;
hesabı yoksa o alan adında Microsoft'a gider (gmail vb. "kayıtlı değil"). Paylaşılan
alan adında LDAP'lı hastanenin "ilk girişte onay bekleyen hesap" seçeneği işlemez
(hesapsız kişi Microsoft'a gider); doktorları önceden e-postayla ekleyin. Yönetici panelleri ayrı;
her yönetici yalnız kendi hastanesini görür.

## 5. 2 Aralık deneme sonuçları (test ortamı, gerçek OpenLDAP + LDAPS)

| Senaryo | Sonuç |
|---|---|
| Bağlantıyı dene (geçerli sertifika) | ✅ TLS kuruldu, sertifika doğrulandı |
| Süresi dolmuş sertifika | ✅ reddedildi: "sertifikanın süresi dolmuş" |
| Kök sertifika yok | ✅ reddedildi: "kök sertifikayı yapıştırın" |
| IP ile bağlantı, sertifikada iç ad | ✅ ad verilmeden reddedildi, ad verilince bağlandı |
| İlk DC yok, ikinci var | ✅ ikinciye geçti |
| Ulaşılamayan adres | ✅ "213.250.146.158 → TCP 636 izni açık mı?" |
| LDAP dışı port (5432) | ✅ panel kabul etmedi |
| Web girişi (doktor), ad dizinden | ✅ "Uzm. Dr. Ayşe Kaya" |
| Web girişi (başhekim → hastane paneli) | ✅ |
| Eklenti ve mobil girişi | ✅ |
| Grupta olmayan doktor | ✅ "OneNotes kullanıcı grubunda değil" |
| 3 yanlış şifre → kilit | ✅ dizine tam 3 deneme gitti, 4.'sü gitmedi |
| Hesapsız doktor (kendiliğinden katılım) → onay → giriş | ✅ |
| Dizinde kapatılan doktor | ✅ yeni giriş yok; açık oturum Pasifleştir ile anında düştü |
| Şifre kayıtlarda / veritabanında | ✅ hiçbir yerde yok |
| Hesap var/yok aynı yanıt, LDAP enjeksiyonu, boş şifre, yetkisiz uç | ✅ |

**Denenemeyen:** gerçek Microsoft Active Directory (UPN / sAMAccountName / AD grubu).
Deneme dizini OpenLDAP'tı; AD'ye özgü biçimler birim testlerinde ve ilk gerçek
hastanede "Kullanıcıyla dene" ile doğrulanacak.

## 6. Bilgi işlemin soracağı zor sorular

**AD'mizi internete açmak istemiyoruz.** Açılan tek şey 636 portu ve yalnız bizim
tek IP'mize (213.250.146.158). İsterseniz salt-okunur bir DC (RODC) gösterin. Port
istemiyorsanız: site-to-site VPN ya da ücretsiz Entra Connect ile Microsoft yoluna geçiş.

**Şifre sizde kalıyor mu, loglanıyor mu?** Hayır. Giriş anında şifreli bağlantıyla
sorulur ve unutulur; giriş denemesi kaydında e-posta/sonuç/IP/saat var, şifre yok
(denendi). Not: comed.onenotes.ai Cloudflare arkasında; tarayıcıdan bize gelen
HTTPS trafiği Cloudflare kenarında çözülüp yeniden şifrelenir (Cloudflare veri
işleyen sıfatıyla kayıt tutmaz).

**Servis hesabı istiyor musunuz?** Hayır. Doktorun kendi adıyla sorulur; bizde
saklanan bir AD şifresi yoktur. Sınırı: AD'de oturum adı e-postadan çıkarılamıyorsa
(örn. e-posta `ali.veli@`, kullanıcı `aveli`) bu yöntem çalışmaz → "Kullanıcıyla dene"
ile PoC'de görülür; gerekirse sonraki sürümde salt-okunur servis hesabıyla arama.

**OneNotes yüzünden hesaplarımız kilitlenir mi?** Aynı hesap için 3 hatalı denemeden
sonra 15 dakika AD'ye hiç sorulmaz (denendi: dizine tam 3 deneme gitti). Aynı IP'den
15 dakikada 30 hatalı kurumsal deneme de durdurulur. AD kilit eşiğiniz 3'ün
üstündeyse OneNotes yüzünden kilitlenme olmaz. Bedeli: saldırgan bir doktorun
OneNotes girişini 15 dakika durdurabilir (AD hesabı etkilenmez).

**Ayrılan çalışan?** AD'de kapatılınca yeni giriş yapamaz. Açık oturum en geç 7 gün
sürer; hastane yöneticisi "Pasifleştir" derse tüm oturumları (web, eklenti, mobil)
anında düşer (denendi).

**Hangi TLS?** LDAPS (ya da 389 + zorunlu StartTLS), TLS 1.2+, sertifika her zaman
doğrulanır; doğrulama kapatılamaz.

**Birden çok DC?** Adres kutusuna en çok 4 sunucu; sırayla denenir (denendi).

**Kim girdi, ne zaman?** Admin → Giriş denemeleri (90 gün). Hastane yöneticisi
kendi doktorlarının son girişini görür.

**Hangi kullanıcılar girebilir?** OneNotes'ta hesabı olan ve (isteğe bağlı) AD
grubundaki. AD'de olmak tek başına yetmez.

**Giriş ekranından kimin kullandığı öğrenilebilir mi?** Hayır: hesap yok ile yanlış
şifre aynı yanıtı alır. Bir alan adının LDAP'lı müşteri olduğu (şifre kutusu açıldığı
için) görülebilir; bu bilinçli kabul edilen bir durumdur.

## 7. Açık konular

- Gerçek AD ile ilk deneme (ilk müşteri hastanede).
- E-postadan çıkarılamayan AD adları için isteğe bağlı salt-okunur servis hesabı.
- Hastane başına oturum süresi (şu an kurum hesaplarında genel 7 gün).
- Aynı hastanede hem Microsoft hem LDAP (şu an hastane başına tek yöntem).
