# OneNotes — Giriş Yöntemleri
_Güncellik: 4 Aralık 2026_

Admin panelinde hastane ekleme adımları (ekran ekran): 04, Bölüm 5.1–5.4. Bu dosya yöntemlerin mantığını, bilgi işlemin yapacaklarını ve hazır cevapları anlatır.

## 1. Özet

Her hastane için admin panelinde **bir** giriş yöntemi seçilir.

| Yöntem | Ne zaman | Durum |
|---|---|---|
| **Microsoft (Entra ID)** | Hastane Microsoft 365 kullanıyorsa | **Canlıda çalışıyor** (13 Kasım'da canlıya alındı, 17 Kasım'da MLP onayıyla doğrulandı). MLP için kullanılan yol. |
| **Kurumsal (LDAP / Active Directory)** | Microsoft 365 yok, hastanenin kendi AD sunucusu var | Yazılım hazır (v4.4.0), test ortamında denendi. **3 Aralık'tan beri beklemede;** gerçek bir hastane AD'sine hiç bağlanmadı. |
| E-posta + OneNotes şifresi | — | 1 Aralık'tan (v4.3.0) beri doktor ve hastane yöneticisi için **kapalı**. Yalnız admin paneli şifreyle girilir. |

- **Entra ID:** Microsoft'un kurumsal kimlik sistemi; eski adı Azure AD (2023'te değişti, hesaplar aynı). Bilgi işlem "Azure AD" derse Entra'yı kastediyordur.
- **Active Directory (AD) / LDAP:** Hastanenin kendi binasındaki kullanıcı dizini (Windows'a, kurumsal Wi-Fi'ye girerken kullanılan şifreler). LDAP, o sunucuyla konuşmanın dilidir. Bilgi işlem "Active Directory" derken kendi sunucusunu kastediyorsa bu LDAP yoludur.

**Ortak kural:** Doktora OneNotes şifresi verilmez, ama **kimin girebileceğine yine biz karar veririz.** Hesabı admin ya da hastane yöneticisi açar ve kapatır; kurumda hesabı olmak tek başına OneNotes'a girmeye yetmez.

**Hastaneye ilk soru:** "Microsoft 365 kullanıyor musunuz?" Kullanıyorsa Microsoft yolu daha kolaydır, port gerektirmez ve iki adımlı doğrulama (MFA) içerir.

## 2. Tek giriş ekranı: `/giris`

Doktor ve hastane yöneticisinin tek adresi `https://comed.onenotes.ai/giris`. Eski `/doctor/login` ve `/hastane/login` adresleri buraya yönlendirir. Admin girişi ayrıdır: `/admin/login`.

1. Kişi yalnız **e-postasını** yazar. Robot doğrulaması her adımda çalışır.
2. Sistem **kişinin hesabına** bakar:
   - Microsoft girişli hastanedeyse → hastanenin **Microsoft giriş sayfası** açılır; kişi kurum şifresiyle (gerekirse telefon onayıyla) girer, OneNotes'a döner.
   - LDAP girişli hastanedeyse → aynı sayfada **"Hastane şifreniz"** kutusu açılır; kişi Windows/hastane şifresini yazar.
   - Hesap yok ama e-posta bir kurum alan adındaysa → Microsoft'a gider; dönüşte hesap/kiracı tanımlı değilse "OneNotes hesabınız yok…" ile reddedilir.
   - Gmail, Hotmail vb. → "Bu e-posta OneNotes'a kayıtlı değil. Hastane yöneticinizle görüşün." Şifre kutusu açılmaz.
3. Doktor **Görüşmelerim**'e, yalnız yönetici **Hastane Yönetimi**'ne gider; ikisi birden olan sekmelerle geçer.

- **Neden önce e-posta?** Kişi yöntem seçmek zorunda kalmaz; giriş ekranı Microsoft 365 kullanan her kurum alan adına aynı yanıtı verir, böylece hangi kurumların müşterimiz olduğu anlaşılmaz.
- **Aynı alan adı, iki hastane, iki yöntem** (2 Aralık'tan beri): ör. @mlpcare.com bir hastanede Entra, ötekinde LDAP olabilir. Şartlar: aynı e-posta iki hastanede hesap olamaz; LDAP tarafındaki doktorlar önceden e-postayla eklenmeli (hesabı olmayan kişi Microsoft'a gittiği için "onay bekleyen hesap" orada çalışmaz). Bir hastanede Microsoft + LDAP karışık kullanım henüz yok.
- **Çıkış:** `/cikis` doktor ve yönetici oturumlarını birlikte kapatır; aynı bilgisayardaki eklenti de çıkar. 5 Aralık'tan beri çıkış sunucuda da geçerli: o doktorun bütün oturumları (panel, eklenti, mobil) düşer. Eklentiden çıkış da doktor panelini kapatır.
- **Eklenti:** Ayrı şifre yok. Doktor OneNotes'a girdiyse ya da COMED'e girdiğinde eklenti kendiliğinden bağlanır; COMED'den çıkınca, COMED sekmesi kapanınca ya da COMED oturumu düşünce (boş sayfa) yaklaşık 1,5 dakikada çıkar; COMED'de başka doktor açılırsa hemen çıkar. Bu çıkışlar doktor panelini de kapatır (kayıt sürüyorsa kayıt bitince). Ayrıntı: 06.
- **Mobil (Android):** Microsoft sayfası telefonda açılır, giriş bitince uygulamaya kendiliğinden dönülür; Azure'da ek ayar gerekmez. iPhone'da Microsoft girişi yok (yapılacaklarda).
- **Doktorun adı:** Elle yazılmaz. Önce e-postadan geçici ad türetilir, ilk girişte Microsoft/LDAP dizinindeki ad gelir, doktor COMED'i kullanmaya başlayınca COMED'deki unvanlı adı yazılır.

## 3. Oturum süreleri (özet; ayrıntı 02)

- Kurum hesabıyla web, eklenti, mobil oturumu **en çok 7 gün**; sonra Microsoft'ta/AD'de yeniden doğrulanır. Hastane bazında ayarlanamıyor (açık iş).
- Kurumdan ayrılan çalışan: Microsoft/AD'de kapatılınca yeni giriş yapamaz; açık oturumu en geç 7 gün sürer; OneNotes'ta **"Pasifleştir"** denirse anında düşer.
- Kullanıcının kendi "Çıkış"ında kart artık sunucuda da iptal ediliyor (5 Aralık; 02).

## 4. Microsoft (Entra ID) girişi

### Nasıl çalışır?
- OneNotes'un Microsoft'ta **çok kiracılı** bir uygulama kaydı var ("Comed.OneNotes"). **Kiracı (tenant)** = bir kurumun Microsoft hesabı. Kayıt şu an MLP'nin kiracısında; başka hastanelere açılırken OneNotes'un kendi kiracısına taşınması öneriliyor (kod değişmez; doğrulanmalı).
- Microsoft, uygulama adında "OneNote" geçmesine izin vermediği için Microsoft'un giriş/onay ekranında ad farklı görünür; panel, eklenti ve mobilde her şey OneNotes'tur.
- **Hastanede kurulum yok, port açılmaz.** Her **Microsoft kiracısı** kayda **bir kez yönetici onayı** (admin consent) verir. Aynı kiracıyı kullanan hastanelere tek onay yeter; ayrı kiracı (ör. @mlpcare.com, @livhospital.com, @medicalpark.com.tr ayrı kiracılar) ayrı onay demektir ve onu yalnız o kurumun Microsoft yöneticisi verebilir.
- **İstenen izinler en düşük düzeyde:** oturum açma, ad ve e-posta (`openid profile email`, `User.Read`). Posta kutusu, dosya ya da başka veriye erişim yok.
- Şifre ve MFA tamamen Microsoft'ta, hastanenin kurallarıyla. Teknik: yetki kodu akışı + PKCE; kimlik belgesi Microsoft'un yayımladığı anahtarlarla doğrulanır; alıcı, kiracı, süre ve nonce denetlenir.
- Hesap ilk girişte kişinin Microsoft'taki değişmez kimliğine bağlanır; e-posta sonradan başka birine verilse bile o kişi bu hesaba giremez.
- **Giremeyenler:** kiracısı tanımlı olmayan kurum; OneNotes'ta hesabı olmayan kişi; kapalı ya da onay bekleyen hesap.
- **"Kurum e-posta alan adı" zorunludur:** sistem Microsoft'tan dönen kişinin hangi kuruma ait olduğunu buradan anlar. Bir hastaneye şu an tek alan adı / tek kiracı girilebilir; birden fazlası yapılacaklarda.
- Alan adı yazılınca panel kiracıyı Microsoft'un herkese açık bilgisinden anında bulur ve onay bağlantısını kaydetmeden gösterir (yapay zekâ ya da ücretli servis kullanılmaz).

### Hastanenin bilgi işleminin yapacağı (bir kez, birkaç dakika)
1. Onay bağlantısını hastanenin **Microsoft yöneticisi** açar (Global Administrator ya da Cloud Application Administrator rolü).
2. İstenen izinleri (oturum açma, ad, e-posta) görür, **Kabul et**'e basar.
3. İsteğe bağlı, önerilir: Kurumsal uygulamalar (Enterprise applications) → OneNotes → Özellikler → **"Kullanıcı ataması gerekli = Evet"** yapıp yalnız doktor grubunu atar. Gruptaki olmayan kişiyi Microsoft daha baştan reddeder.

Port açma, sunucu kurma, servis hesabı gerekmez. Hastane yöneticisi aynı onay bağlantısını kendi `/hastane` panelinde de görür.

### Hazır cevap: "Entra ile nasıl bağlanırız?"
> Size bir onay bağlantısı gönderiyoruz. Microsoft yöneticiniz bu bağlantıyı bir kez açıp "Kabul et" diyor. İstenen izin yalnız oturum açma, ad ve e-posta; posta kutusuna ya da dosyalara erişim yok.
>
> Doktorlar e-postalarını yazınca kendi Microsoft giriş sayfanıza gidiyor. Şifreleri ve telefon onayları sizin Microsoft kurallarınızla çalışıyor, şifre bize hiç gelmiyor. Hastanenizde kurulum ya da port açma gerekmiyor. İsterseniz OneNotes'u yalnız doktor grubunuza atayabilirsiniz.
>
> Kimin OneNotes kullanacağını ise hesap açarak biz ve hastane yöneticiniz belirliyoruz. Kurumdan ayrılan kişi Microsoft'ta kapatıldığı anda yeni giriş yapamaz, açık oturumu en geç 7 günde düşer; yöneticiniz "Pasifleştir" derse anında düşer.

## 5. LDAP / Active Directory girişi (beklemede)

### Nasıl çalışır?
- Doktor kurum e-postasını, ardından **"Hastane şifreniz"** kutusuna Windows/hastane şifresini yazar.
- Sunucumuz bu şifreyi **yalnız giriş anında**, şifreli bağlantıyla hastanenin AD'sine "doğru mu?" diye sorar (kartlı bina girişi gibi: okuyucu merkeze sorar, kartı saklamaz). Şifre ne veritabanında ne kayıtlarda tutulur (test edildi). AD'deki şifreleri okuyamaz, listeleyemez, değiştiremeyiz.
- **Şifreli bağlantı zorunlu:** LDAPS (TCP 636) ya da zorunlu StartTLS ile 389; TLS 1.2+; sunucu sertifikası her zaman doğrulanır, kapatılamaz.
- **Servis hesabı istenmez;** sorgu doktorun kendi adıyla yapılır. Sınırı: AD oturum adı e-postadan çıkarılamıyorsa (e-posta ali.veli@, AD adı aveli) çalışmaz; gerekirse ileride salt-okunur servis hesabı eklenebilir.
- İsteğe bağlı **AD grubu** ("Yalnız bu AD grubu girebilir"): grup okunamazsa giriş kapalı kalır; doktoru gruptan çıkarmak erişimi kapatır.
- En çok **4 AD sunucusu (DC)**; biri kapalıysa sıradaki denenir.
- **Hesap kilitlenmesi önlenir:** aynı hesapta 3 hatadan sonra 15 dakika AD'ye sorulmaz; yalnız şifre hataları sayılır.
- **MFA yok** (LDAP'ın doğası). Microsoft yolunda var.
- Canlı sunucu güvenlik gereği iç ağ adreslerine ve LDAP dışı portlara bağlanmaz; AD'nin **dışarıdan erişilebilen** adresi olmalı.

### Port kimin için açılır?
- Port **OneNotes sunucusu** için açılır (şifreyi AD'ye sunucumuz sorar), doktorların ya da bizim bilgisayarlarımız için değil. Bir kez açılınca doktor her yerden (evden, mobil veriden) girer. Test ve canlı aynı sunucuda olduğu için tek izin ikisine de yeter.
- Dışarıdan çalıştığını kanıtlamak için denemeyi kurumsal Wi-Fi'ye bağlı değilken, telefonun mobil interneti ile yapmak iyi bir testtir.

### Neden beklemede?
- Sunucumuz internette, hastanenin AD'si iç ağda. Erişim için hastane güvenlik duvarında **yalnız OneNotes sunucusunun IP adresinden AD sunucusuna TCP 636 (LDAPS)** izni gerekir.
- MLP bilgi işlem 3 Aralık'ta yalnız **hastane ağından OneNotes'a HTTPS (443)** erişimini açtı (doktorların siteyi açabilmesi için; Microsoft girişi için yeterli). **636 bu işin kapsamında değildi**, ayrı talep gerekir. O açılana kadar "Bağlantıyı dene" "sunucuya ulaşılamıyor" der.
- **Karar (3 Aralık):** Şimdilik Microsoft Entra ile devam; LDAP kodu duruyor, istenince kaldığı yerden sürer. Müşteri MLP ise: "Microsoft hesabınızla giriyorsunuz, LDAP gerekmiyor."
- **Test sonuçları (2 Aralık, test ortamında gerçek bir LDAPS dizinle):** doğru şifre girer, yanlış girmez; grupta olmayan ve hesabı olmayan girmez; 3 hatada kilit; süresi dolmuş sertifika reddi; ikinci DC'ye geçiş; onay bekleyen hesap; bilgi işlemin kapattığı kullanıcı; web, eklenti ve mobil; şifre hiçbir kayıtta yok.
- **Denenmeyen:** Gerçek Microsoft Active Directory. Kullanıcı adı biçimleri (`HASTANE\kullanici`, UPN) ilk gerçek hastanede doğrulanacak.

### Bilgi işlemden istenen (yalnız 2 madde)
Admin panelindeki **"Metni kopyala"** düğmesi hazır talep metnini hastane adıyla üretir (sunucu adresimiz metinde yazar; elle yazmayın):
1. Güvenlik duvarında yalnız OneNotes sunucusunun adresinden AD sunucusuna **TCP 636 (LDAPS)** izni.
2. AD sunucusunun **dışarıdan erişilecek adresi** (birden çok DC varsa hepsi).

Genelde deneme için bir test kullanıcısı da istenir. Arama kökü ve kullanıcı biçimini sistem kendisi bulur; kök sertifika yalnız "Bağlantıyı dene" "sertifika tanınmıyor" derse istenir.

**PoC'de gösterilecek beş deneme:** doğru şifre girer · yanlış şifre girmez · grupta olmayan girmez · hesabı olmayan e-posta girmez · Gmail "kayıtlı değil" uyarısı alır. Ardından bilgi işleme **Giriş denemeleri** ekranı gösterilir (e-posta, sonuç, IP, saat; şifre yok).

### Hazır cevap: "LDAP ile olabilir mi?"
> Evet, ürün LDAP / Active Directory girişini destekliyor. Doktor kurum e-postasını ve hastane şifresini yazıyor; şifre giriş anında şifreli bağlantıyla sizin AD sunucunuza soruluyor, bizde saklanmıyor ve kayıtlara yazılmıyor. Servis hesabı istemiyoruz.
>
> Bunun için sizden tek bir ağ izni gerekiyor: güvenlik duvarınızda yalnız OneNotes sunucusunun adresinden AD sunucunuza TCP 636 (LDAPS). AD'nizi bu şekilde açmak istemezseniz salt-okunur bir DC (RODC) gösterebilir ya da site-to-site VPN kurabiliriz. Microsoft 365 / Entra kullanıyorsanız Microsoft yolu daha kolay ve iki adımlı doğrulamalı; o yolda hiç port açılmıyor.
>
> Açıkça söyleyeyim: LDAP girişini test dizinimizde uçtan uca denedik, ama gerçek bir hastane Active Directory'si ile ilk denemeyi sizinle yapacağız. Bu yüzden önce test ortamında bir PoC öneriyoruz.

### Bilgi işlemin zor soruları

| Soru | Yanıt |
|---|---|
| "AD'mizi internete açmak istemiyoruz." | Açılan tek şey 636 portu ve yalnız bizim tek sunucu adresimize. İsterseniz RODC gösterin; port istemiyorsanız site-to-site VPN ya da Entra Connect ile Microsoft yolu. |
| "Şifre sizde kalıyor mu, loglanıyor mu?" | Hayır. Giriş anında sorulup unutuluyor. Giriş denemesi kaydında e-posta, sonuç, IP ve saat var, şifre yok. Denendi. |
| "Hesaplarımız kilitlenir mi?" | Aynı hesapta 3 hatadan sonra 15 dakika AD'ye sorulmuyor; aynı IP'den 15 dakikada 30 hatalı deneme de durduruluyor. Kilit eşiğiniz 3'ün üstündeyse kilitlenme olmaz. |
| "Hangi TLS?" | LDAPS ya da zorunlu StartTLS, TLS 1.2+. Sertifika her zaman doğrulanıyor. |
| "Birden çok DC?" | En çok 4 sunucu, sırayla deneniyor. |
| "AD'de olan herkes girebilir mi?" | Hayır. OneNotes'ta hesabı olan ve (isteğe bağlı) AD grubundaki kişi girebilir. |
| "Giriş ekranından kimin kullandığı öğrenilebilir mi?" | "Hesap yok" ile "yanlış şifre" aynı yanıtı alıyor. Bir alan adının LDAP'lı müşteri olduğu (şifre kutusu açıldığı için) görülebilir; bilinçli kabul edilen durum. |
| "MFA var mı?" | LDAP yolunda yok; Microsoft yolu MFA'lı. |

## 6. E-posta + şifre (eskiden)

- 1 Aralık'tan beri canlıda doktor ve hastane yöneticisi OneNotes şifresiyle giremez; eski sürüm eklenti/mobilden gelen şifre de denenmez; kayıtlı olmayan e-postaya şifre sorulmaz.
- Admin paneli şifreyle girilir (değişmedi).
- Eski şifreli hastaneler ve "Hesabı aç ve şifre üret" penceresi: 04, Bölüm 5.4. Böyle bir hastane fiilen kullanılamaz; Microsoft'a (ya da LDAP'a) geçirilmeli.
- Müşterinin ne Microsoft 365'i ne de dışarıdan erişilebilir AD'si varsa şifreli girişin yeniden açılması bilinçli olarak kapatılmış bir seçenektir; müşteriye söz vermeden Enes'e sorulmalı.

## 7. Müşterinin bilgi işlemine sorulacaklar (PoC'den 1–2 hafta önce)

**Önce:** 1. Microsoft 365 / Entra ID kullanıyor musunuz? Doktorların kurum e-postası Microsoft'ta mı?

**Microsoft yolu:**
2. Doktorların e-posta alan adı ne? Birden fazlaysa söyleyin (şu an hastane başına tek alan adı).
3. Onay bağlantısını kim açacak (Global Administrator ya da Cloud Application Administrator)?
4. Uygulamayı yalnız bir doktor grubuna atamak ister misiniz?
5. Hastane yöneticisi olarak kimin e-postası eklenecek? Doktor e-posta listesi hazır mı? Kaç doktor koltuğu gerekiyor?

**LDAP yolu (Microsoft yoksa):**
6. AD sunucunuzun dışarıdan erişilecek adresi (birden çok DC varsa hepsi)?
7. Yalnız OneNotes sunucusunun adresinden AD'ye TCP 636 izni açabilir misiniz? Açamazsanız RODC, VPN ya da Entra Connect.
8. LDAPS sertifikanız kurumsal bir kök sertifikayla mı imzalı? (Tanınmazsa kök sertifikayı .pem olarak isteriz.)
9. AD oturum adı e-postayla aynı mı (UPN)? Değilse e-postadan türetilebilir mi?
10. PoC için bir test kullanıcısı verebilir misiniz?
11. Yalnız belirli bir AD grubunun girmesini ister misiniz?
12. AD hesap kilitleme eşiğiniz kaç? (3'ün üstündeyse OneNotes kilitlenmeye yol açmaz.)

**Her iki yolda:**
13. Hastane iç ağından `onenotes.ai`, `comed.onenotes.ai`, `comed-test.onenotes.ai` adreslerine HTTPS açık mı? (Web filtresi yeni alan adlarını engelleyebilir; MLP'de ilk gün "Erişim Engellendi" çıkmıştı. MLP hastaneleri için 3 Aralık'ta açıldı.)
14. Hastanenin COMED web adresi ne?
15. Doktor bilgisayarlarında Chrome (en az 116) var mı, Web Store'dan eklenti kurulabiliyor mu? (İstenirse bilgi işlem eklentiyi Chrome politikasıyla toplu kurabilir.)

## 8. Sık karşılaşılan durumlar

- **"Bu e-posta OneNotes'a kayıtlı değil."** Kişisel e-posta girilmiş ya da hesap açılmamış. Doğru kurum e-postasıyla denesin; hesap yoksa admin ya da hastane yöneticisi açar.
- **Microsoft'tan sonra "hesabınız yok".** OneNotes hesabı açılmamış/kapalı ya da hastanenin Microsoft onayı verilmemiş.
- **Girdi ama hasta listesi boş / "COMED'deki doktor eşleşmiyor".** COMED'de başka doktor açık olabilir (06, Bölüm 4.2).
- **Kim ne zaman girmeye çalıştı?** Yönetim Merkezi → **Giriş denemeleri** (90 gün). Mesajların tam listesi: 04, Bölüm 7.2.
- **Ayrılan doktor:** Doktorlar listesinde **Pasifleştir**; bütün oturumları anında düşer.
- **Sunumda farklı kişilerle giriş:** Admin ayrı çerez kullandığı için doktor oturumunu bozmaz; ama iki farklı doktor aynı tarayıcıda aynı anda açık olamaz. Ayrı Chrome profili ya da gizli pencere kullanın.

## Ek ayrıntı (4 Aralık 2026)

### Microsoft girişinde doğrulama kimde?
Microsoft (Entra) hastanesinde doktorun **şifre ve MFA adımı OneNotes'ta değil, Microsoft'un kendi sayfasındadır.** Bu yüzden OneNotes'un robot doğrulaması (Turnstile) yalnız e-posta adımında çıkar. Turnstile kutusu asıl olarak **admin girişinde** ve **LDAP hastanesinin "Hastane şifreniz" adımında** görünür. Bilgi işlem "girişte iki kat doğrulama var mı?" derse: Microsoft yolunda MFA Microsoft tarafında; OneNotes ayrıca robot doğrulaması yapar.
