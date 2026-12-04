# Admin Paneli Rehberi (Yönetim Merkezi)
_Güncellik: 4 Aralık 2026_

Admin panelini ekran ekran anlatır; sonunda adım adım tarifler ve hata mesajları var. Ekrandaki yazılar tırnak içinde, göründüğü gibidir. "(doğrulanmalı)" = davranış ekranda bir kez denenip teyit edilmeli.

## 1. Admin paneli nedir, kim girer?

- Yalnız OneNotes ekibi içindir ve tam yetkilidir: bütün hastaneler, doktorlar, görüşme kayıtları, sesler ve maliyetler.
- **Ayrı giriş:** `https://comed.onenotes.ai/admin/login`. Doktor ve yöneticilerin `/giris` sayfasından tamamen ayrıdır; admin, doktor ya da yönetici panelinde sekme olarak görünmez (bilinçli karar).
- Ekranda "Admin Girişi" ve "Yalnızca OneNotes yöneticileri içindir." yazar. "Kullanıcı adı" ve "Şifre" yazılıp "Giriş yap"a basılır; robot doğrulaması kutusu çıkarsa önce o geçilir.
- Admin kullanıcı adı/şifresi Microsoft hesabı değildir; ekip içinden güvenli yoldan (telefonla ya da yüz yüze) alınır. Şifre bu bilgi bankasında yoktur; sohbete, Teams'e, e-postaya yazılmaz.
- Hatalı girişte "Kullanıcı adı veya şifre hatalı." "Yönetici şifresi sunucuda ayarlanmamış" çıkarsa sunucu ayarı eksiktir → teknik ekibe haber verin.
- Girişten sonra **Yönetim Merkezi** (`/admin/yonetim`) açılır.

### Üst menü

| Düğme | Adres | Ne açar |
|---|---|---|
| "Yönetim Merkezi" | `/admin/yonetim` | Hastaneler, doktorlar, hastane yöneticileri, etkinlik, giriş denemeleri |
| "Ses kayıtları" | `/admin` | Bütün görüşme kayıtları, ses, raporlar, PDF, silme, token/maliyet |
| "Eklenti ayarları" | `/admin/eklenti` | Eklentinin çalıştığı COMED adresleri, doktorların eklenti sürümleri |
| "Asistan" | — | Bu sohbet asistanı (bkz. 00, "Bu Asistan") |
| "Çıkış" | — | Yalnız admin oturumunu kapatır |

Admin'den çıkmak aynı tarayıcıdaki doktor oturumunu kapatmaz; ikisi ayrıdır.

## 2. Yönetim Merkezi (`/admin/yonetim`)

Başlık "OneNotes · Yönetim Merkezi".

### 2.1 Üst sayı şeridi

| Kutu | Anlamı |
|---|---|
| "Aktif hastane" | Erişimi açık hastane sayısı |
| "Aktif doktor" | Bütün hastanelerdeki aktif doktor hesabı |
| "Bu ay görüşme" | Bu ay analiz edilen görüşme (tüm hastaneler) |
| "Bu ay COMED aktarımı" | Bu ay COMED'e aktarılan görüşme |

### 2.2 Sekmeler
"Hastaneler", "Doktorlar", "Hastane yöneticileri", "Etkinlik", "Giriş denemeleri". Sağda "Son güncelleme" ve "Yenile"; sayfa yaklaşık 20 saniyede bir kendini yeniler.

### 2.3 "Hastaneler" sekmesi

Üstte "Hastane ara..." ve "Yeni hastane".

| Sütun | Ne gösterir |
|---|---|
| "Hastane" | Ad; giriş yöntemi rozeti "Kurum hesabı (Microsoft)" ya da "Kurumsal giriş (LDAP)" (rozet yoksa eski şifreli giriş). Altında COMED adresi ya da "COMED adresi girilmedi". |
| "Doktor koltuğu" | Kullanılan / sınır (ör. "4 / 10" ya da "4 / sınırsız"), dolunca kırmızılaşan çubuk |
| "Bu ay görüşme" | Bu ayki görüşme / aylık hak |
| "Aktarım" | Bu ayki COMED aktarımı |
| "Lisans" | Başlangıç – bitiş ya da "süresiz" |
| "Durum" | "Açık", "N gün kaldı" (≤14 gün), "Lisans bitti", "GG.AA.YYYY başlar", "Kapalı" |
| "İşlem" | "Düzenle", "Doktorlar", "Erişimi kapat"/"Erişimi aç", çöp kutusu |

- **"Düzenle":** hastane formunu açar.
- **"Doktorlar":** Doktorlar sekmesini bu hastaneye süzer.
- **"Erişimi kapat":** onay sorar ("… için OneNotes erişimi kapatılsın mı? Bütün doktorlarının oturumu düşer."). Doktorlar ve yönetici giremez, oturumları düşer; kayıtlar silinmez. Doktor girişte "Hastanenizin OneNotes erişimi kapalı." görür. Geri: "Erişimi aç".
- **Çöp kutusu (Hastaneyi kalıcı sil):** onay penceresi doktor ve yönetici sayısını söyler. Hastane, bütün doktor ve yönetici hesaplarıyla KALICI silinir; görüşme kayıtları silinmez; geri alınamaz. PoC'yi geçici durdurmak için silme değil "Erişimi kapat".

#### Hastane formu ("Yeni hastane" / "Düzenle")

**Hastane adı** — Zorunlu; panellerde ve yönetici ekranının üstünde görünür.

**"Lisans"**
- "Başlangıç": yeni hastanede bugün. Öncesinde giriş "Hastanenizin OneNotes lisansı GG.AA.YYYY tarihinde başlıyor." der.
- "Bitiş (boş = süresiz)": sonrasında giriş "Hastanenizin OneNotes lisans süresi doldu." der.
- "Bitişi uzat:" "+1 ay", "+3 ay", "+6 ay", "+1 yıl" (mevcut bitişten; bitiş geçmişteyse bugünden, lisans ileride başlıyorsa başlangıçtan sayılır); "Süresiz" bitişi boşaltır. "Kaydet" ile geçerli olur. Bitiş başlangıçtan önce olamaz.

**"Kullanım hakları"**
- "Doktor koltuğu": aynı anda kaç **aktif** doktor hesabı olabileceği ("yönetici olan doktorlar dahil; doktor olmayan yönetici koltuk kullanmaz"). Pasif doktor koltuk kullanmaz. Yeni hastanede 10. Yanında "Sınırsız" anahtarı.
- "Aylık görüşme hakkı": hastanedeki bütün doktorların bir aydaki toplam analiz sayısı; yeni hastanede 500. Dolunca doktor "Hastanenizin bu ayki OneNotes görüşme hakkı doldu. Yöneticinizle görüşün." görür. Yanında "Sınırsız" anahtarı. Kota web, eklenti ve mobilde ortaktır.
- "0 = sınırsız" kuralı artık yok; sınır istemiyorsanız "Sınırsız"ı açın, kapalıyken sayı en az 1.

**"Ses kayıtları"**
- "Görüşme sesleri saklansın": açıksa ses saklanır ve dinlenebilir; kapalıysa ses yazıya çevrilip hemen silinir, raporlar yine oluşur.
- "Hastane yöneticisi ses kayıtlarını dinleyebilir": açıksa izinli yönetici kendi hastanesinin seslerini dinler ve doktorların "Ses" anahtarını değiştirebilir.

**COMED web adresi** — Hastanenin verdiği COMED linki, ör. "https://hastane.comed.mlpcare.com/tr-tr/medical". (1) Bu hastanenin doktorlarının eklentisi yalnız bu COMED'de çalışır; (2) adres "Eklenti ayarları" listesinde yoksa kaydedince oraya kendiliğinden eklenir. MLP adreslerinde COMED API adresi kendiliğinden bulunur. **COMED adresi girilmemiş hastanede hastane–COMED kilidi çalışmaz; yeni hastanede mutlaka doldurun.**

**Not** — Yalnız OneNotes ekibinin gördüğü iç not (sözleşme, iletişim kişisi). Yönetici görmez.

**"Erişim açık"** — Kapatmak "Erişimi kapat" ile aynı.

**"Doktor ve yönetici girişi"**
- "Microsoft (Entra ID)" — "Hastane Microsoft 365 kullanıyor". Önerilen, en kolay yol.
- "Kurumsal (LDAP / Active Directory)" — "Microsoft yok; hastanenin kendi sunucusu".
- Eski bir hastanede hiçbiri seçili değilse "Bu hastane eski şifreli girişte. Bir yöntem seçip kaydedin; doktorlar o yoldan girer." (5.4).
- "Kurum e-posta alan adı (doktorların e-postası; örn. mlpcare.com)": @'den sonraki kısım; "@hastane.com" ya da tam e-posta yazılsa da yalnız alan adı alınır. Zorunlu.

**Microsoft seçiliyken: "Kurum hesabıyla giriş (Microsoft)"**
- Alan adı yazılınca "Microsoft'a soruluyor…", sonra "alan adı → Microsoft kiracısı …". Aynı kiracıyı kullanan başka hastane varsa "Aynı kiracı: … — onay bir kez verildiyse tekrar gerekmez."; yoksa "Yeni kiracı: aşağıdaki bağlantıyı o kurumun Microsoft yöneticisine gönderin."
- Alan adı bulunamazsa ya da kişisel alansa (gmail, outlook) kırmızı uyarı; Microsoft'u olmayan alan adında "Microsoft kurum hesabı bulunamadı" (o hastane LDAP ile gelmeli).
- "Hesabı olmayan doktor ilk girişte onay bekleyen hesap açtırabilsin": açıksa hesabı olmayan ama hastanenin Microsoft'unda hesabı olan doktor ilk girişte "Onay bekliyor" durumunda kapalı hesap açar; yönetici ya da admin "Onayla" deyince girer (onaylanan hesap koltuk kullanır). Kapalıysa (varsayılan) yalnız önceden eklenenler girer. Doktor listesi hazırsa kapalı tutmak daha kontrollü; 50 doktoru tek tek yazmamak için açılabilir.
- "Bilgi işleme gönderilecek onay bağlantısı" + "Kopyala": hastanenin Microsoft yöneticisinin bir kez açıp "Kabul et" diyeceği bağlantı. Bu onay olmadan doktorlar Microsoft ile giremez.
- "Sunucuda Microsoft uygulama kaydı henüz girilmedi…" görünürse sunucu ayarı eksik → teknik ekip (canlıda normalde görünmez).

**LDAP seçiliyken: "Kurumsal giriş (LDAP / Active Directory)"** (LDAP 3 Aralık'tan beri beklemede; gerçek AD henüz denenmedi)
- "Bilgi işlemden istenecek" + "Metni kopyala": hazır talep metni (yalnız sunucumuzdan AD'ye TCP 636 izni ve AD'nin dışarıdan erişilecek adresi; ayrıca şifrenin saklanmadığı, 3 hatadan sonra 15 dakika AD'ye sorulmadığı, AD'de kapatılan çalışanın giremeyeceği). Sunucu adresini elle yazmayın, metni bu düğmeyle alın.
- Adım 1 — "Sunucu adresi (birden çok varsa boşlukla)": ör. "ldaps://dc01.hastane.com.tr:636" (en çok 4).
- "Bağlantıyı dene": kimseyle giriş yapmaz, bağlantıyı ve sertifikayı dener. "Bağlantı tamam — …" ya da "Bağlanılamadı — …" (port kapalı, sertifika süresi dolmuş, ad uyuşmuyor, kök sertifika eksik). Arama kökünü bulursa kendisi doldurur; sertifika sorununda "Gelişmiş ayarlar" kendiliğinden açılır.
- Adım 2 — "Test kullanıcısıyla dene": test kullanıcısının e-postası ve şifresi → "Dene". Başarılıysa "Giriş doğrulandı — Ad Soyad · e-posta" ve gruplar; kullanıcı biçimini sistem bulup yazar. Olmazsa "Olmadı — neden". Şifre saklanmaz, kutu boşalır.
- "Gelişmiş ayarlar (genelde gerekmez; denemeler kendisi doldurur)": "Kullanıcı biçimi" ("AD'de giriş adı e-posta (UPN)", "Windows etki alanı\kullanıcı", "İç UPN", "OpenLDAP DN"); "Arama kökü (Base DN)"; "Yalnız bu AD grubu girebilir (hastane isterse)"; "Kök sertifika"; "Sertifikadaki sunucu adı (IP ile bağlanılıyorsa)"; "Hesabı olmayan doktor ilk girişte onay bekleyen hesap açtırabilsin".

Alt düğmeler: "Vazgeç", "Kaydet" → "Hastane eklendi" / "Hastane güncellendi".

### 2.4 "Doktorlar" sekmesi

Üstte "Tüm hastaneler" süzgeci, "Doktor veya kullanıcı adı ara...", "Toplu ekle", "Doktor ekle".

| Sütun | Ne gösterir |
|---|---|
| "Doktor" | Görünen ad; altında "ad COMED'den gelecek" ya da "COMED'deki ad"; yöneticiyse "Yönetici" rozeti |
| "Kullanıcı adı" | Genelde kurum e-postası; altında "Microsoft ile" ya da "hastane şifresiyle (LDAP)" |
| "Hastane" | Doktorun hastanesi |
| "Son giriş" | Zaman ve nereden (web, eklenti, mobil) |
| "Bu ay" | "N görüşme", "N aktarım" |
| "COMED doktoru" | Bağlı COMED personel numarası (#…) ya da "ilk girişte öğrenilir" |
| "Ses" | Doktorun kendi seslerini dinleme anahtarı |
| "Durum" | "Aktif", "Pasif", "Onay bekliyor", "Hastane kapalı" |
| "İşlem" | Duruma göre düğmeler |

**Satır düğmeleri**
- **"COMED eşleşmesini sıfırla"** (yalnız doktor bir COMED personeline bağlandıysa): Eşleşme silinir; doktor bir sonraki kullanımda yan panelde "COMED'deki doktor benim" ile yeniden bağlanır. Doktor başka COMED kullanıcısıyla çalışacaksa ya da hesap yanlış COMED doktoruna bağlandıysa kullanılır. Yalnız admin panelinde vardır.
- **"Yönetici yap" / "Yöneticiliği kaldır":** doktoru aynı hastanenin yöneticisi yapar; tek girişle "Görüşmelerim" ve "Hastane Yönetimi". Kaldırınca doktor olarak devam eder. Yalnız admin.
- **"Pasifleştir" / "Aktifleştir":** onay sorulur; panel, eklenti ve mobil oturumları hemen düşer, kayıtlar kalır, koltuk boşalır. Aktifleştirmek boş koltuk ister.
- **Çöp kutusu (Hesabı kalıcı sil):** geri alınamaz; görüşme kayıtları silinmez.
- Onay bekleyen hesapta yalnız **"Onayla"** ve **"Reddet"**.
- **"Ses" anahtarı:** açıkken doktor kendi seslerini dinler. Kapatınca "… için ses kayıtları kapatıldı". Hastane ses saklamıyorsa açık olsa da ses yoktur.

Şifre sıfırlama düğmesi yoktur; Microsoft/LDAP hastanelerinde OneNotes şifresi yoktur, şifre hastanenin sisteminde değişir.

**"Doktor ekle" formu**
- "Hastane"; "Doktorun e-postası" (kurum e-postası, ör. ayse.yilmaz@hastane.com). Ad yazılmaz; COMED'e ilk girişte COMED'den (o ana kadar e-postadan/Microsoft'tan) gelir.
- "Ses kayıtlarını dinleyebilsin" (hastane ses saklamıyorsa görünmez).
- "Vazgeç" / "Hesabı aç" (eski şifreli hastanede "Hesabı aç ve şifre üret").
- Sonuç "Hesap açıldı": kullanıcı adı ve "Şifre: Yok — doktor Microsoft kurum hesabıyla girer" (LDAP'ta "e-postası ve hastanedeki bilgisayar şifresiyle girer"). "Kapat".

**"Toplu ekle" formu**
- "Hastane", "E-postalar" (her satıra bir e-posta, Excel sütunundan yapıştırılabilir), "Hesapları aç".
- Önce bütün satırlar denetlenir; biri hatalıysa hiçbiri açılmaz. En çok 500 satır; boş koltuktan fazla satır yazılırsa hiç açılmaz.
- Sonuç penceresinde açılan hesaplar; "CSV indir" ve "Tümünü kopyala".

### 2.5 "Hastane yöneticileri" sekmesi

Yönetici (başhekim, bilgi işlem) `/giris`'ten kurum hesabıyla girer; yalnız kendi hastanesinin doktorlarını ekler ve kapatır. Koltuk, kota, lisans ve COMED adresi yalnız Yönetim Merkezi'nden değişir.

Sütunlar: "Yönetici", "E-posta", "Hastane", "Son giriş", "Durum", "İşlem" ("Düzenle", "Pasifleştir"/"Aktifleştir", çöp kutusu).

**"Yönetici ekle" ("Hastane yöneticisi ekle")**
- "Hastane"; "Kurum e-postası" (şifre üretilmez, ad kendiliğinden gelir).
- "Doktor olarak da kullansın": hem doktor hem yönetici; bir doktor koltuğu kullanır.
- "Ses kayıtlarını dinleyebilsin": yalnız hastanede yönetici dinleme izni açıksa görünür.
- Kişi zaten doktor olarak varsa buradan eklemeyin; Doktorlar sekmesinde "Yönetici yap".
- "Yöneticiyi ekle" → "Yönetici eklendi; kurum hesabıyla (Microsoft) girecek" (LDAP'ta "e-postası ve hastane şifresiyle girecek").

**"Yöneticiyi düzenle"**: "Doktor olarak da kullansın" (işaretlenirse doktor hesabı açılır, koltuk kullanır; kaldırılırsa doktor hesabı silinir, kayıtlar kalır — onay sorulur), "Ses kayıtlarını dinleyebilsin", "Kaydet" → "Yönetici güncellendi". Pasifleştirmede "Hastane paneli oturumu hemen düşer."

### 2.6 Ses izinleri (özet; ayrıntı 02 Bölüm 3)
Yöneticinin ses dinlemesi için üçü birden açık olmalı: "Görüşme sesleri saklansın", "Hastane yöneticisi ses kayıtlarını dinleyebilir", yöneticinin kendi "Ses kayıtlarını dinleyebilsin" izni. Doktorun "Ses" anahtarını admin her zaman, yönetici yalnız bu üç kademe açıksa değiştirir; izinsiz yönetici "Ses" sütununda "—" görür.

### 2.7 "Etkinlik" sekmesi
Son 300 satır. Süzgeçler: "Tüm hastaneler" ve "Tüm etkinlikler", "Görüşme analizi", "COMED aktarımı", "Giriş", "Yönetim işlemi", "COMED doktoru", "Demo talebi". Sütunlar: "Zaman", "Kim", "Hastane", "Etkinlik", "Ayrıntı".
- "Yönetim işlemi" ayrıntıları Türkçe: "Hastane açıldı", "Hastane güncellendi", "Doktor hesabı açıldı", "Doktor hesabı pasifleştirildi", "Doktor hesabı silindi", "COMED kimliği sıfırlandı", "Hastane yöneticisi açıldı", "Kurum hesabıyla hesap istendi", "Doktor hesabı onaylandı", "Hesap isteği reddedildi".
- "COMED doktoru": hesabın COMED doktoruna bağlanması ve doktorun başka bir COMED doktorunun hastasına aktarım yapması ("farklı COMED doktoru"). Bu aktarım engellenmez, bilgi içindir.
- "Demo talebi": tanıtım sitesinden gelen istekler; yalnız admin görür.

### 2.8 "Giriş denemeleri" sekmesi (yalnız admin)
Giriş ekranına (web, eklenti, mobil) yazılan her e-posta ve sonucu; şifre yok; Türkiye saati; 90 gün.
- Üstte "Son 24 saat" özeti (tıklayınca süzer); "E-posta ya da IP ara..."; "Tüm sonuçlar"; "Yenile".
- Sütunlar: "Zaman", "E-posta" (altında hastane), "Sonuç", "Nereden" ("Web", "Eklenti", "Mobil", "Eklenti / mobil"), "IP", "Ayrıntı".
- Sonuçlar:
  - "Giriş yaptı": başarılı.
  - "Microsoft'a yönlendirildi": ardından "Giriş yaptı" yoksa kişi Microsoft'ta takılmış.
  - "Kayıtlı değil": e-posta tanımlı değil (ör. gmail) ya da boş.
  - "Giremedi": hesap var ama reddedildi; "Ayrıntı" nedeni söyler (kapalı, onay bekliyor, lisans, yanlış hastane şifresi…).
  - "Microsoft girişi tamamlanmadı": dönüşte hata (çoğu kez bilgi işlem onayı eksik).
  - "Robot doğrulaması geçmedi".
- "Giremiyorum" şikâyetinde ilk bakılacak yer; PoC'de bilgi işleme giriş güvenliğini göstermek için de kullanılır.

## 3. "Ses kayıtları" sayfası (`/admin`)

Başlık "Admin · Görüşme Kayıtları". Bütün hastanelerin bütün görüşmeleri.

- **Üst şerit:** "Toplam kayıt", "Toplam token", "Toplam maliyet" (dolar), "Model". Token ve maliyet yalnız burada görünür.
- **Arama/süzme:** "Kayıtlarda ara (tanı, şikayet, kayıt no)..." (özet, kayıt no, doktor ve hastane adında arar), "Tüm hastaneler", "Tüm doktorlar", "Yenile". Sonuç yoksa "Aramaya uyan kayıt yok."
- **Liste:** "No", "Tarih / Saat", "Özet (tanı / şikayet)" (altında doktor ve hastane; yoksa "Doktor atanmamış"), "Ses" ("var"/"yok"), "İşlem".
- **"İşlem":** COMED rozeti (yeşil tik = COMED kaydı tamamlandı; göz = aktarım bitti, doktor kontrolü bekliyor; dönen ok = aktarım sürüyor; rozet yok = aktarılmamış), "Dinle", "Raporlar" (satıra tıklamak da açar), çöp kutusu.

**Kayıt ayrıntısı**
- Üst bilgi: "Kayıt #", "Tarih", "Token", "Maliyet", "Analiz süresi".
- "Görüşme ses kaydı" oynatıcı: oynat/duraklat, 10 sn geri/ileri, sürüklenebilir çubuk, hız 0,75×–2× (tarayıcı hatırlar), ses düzeyi. Klavye: boşluk, J/L 10 sn, oklar 5 sn. Aynı anda tek kayıt çalar.
- COMED çubuğu: "Henüz aktarılmadı", "Aktarım sırasında", "Alanlar dolduruluyor", "Aktarım bitti · genel doktor kontrolü gerekli", "COMED kaydı tamamlandı", "Aktarım başarısız", "Aktarılanlar COMED kartından silinmiş · yeniden aktarabilirsiniz"; "COMED'e aktar", "COMED'de aç". Aktarım doktorun açık COMED oturumunda yürüdüğü için admin bu düğmeyi doktorla konuşmadan kullanmamalı (doğrulanmalı).
- Sekmeler: "AI epikriz" (klinik rapor; en altta güçlü yönler ve "İletişim önerileri"), "COMED taslağı" (adminde ek "Teknik aktarım ayrıntısı"), "Hasta özeti", "Yönetim raporu" (doktor skoru, üslup/güvenlik, risk), "Görüşme metni".
- **PDF:** "AI epikriz", "Hasta özeti", "Yönetim raporu" sekmelerinde "Bu raporu PDF indir" → "Hazırlanıyor…". Hata: "PDF indirilemedi: …"; "Oturum sona erdi" → yeniden admin girişi.
- **Silme:** çöp kutusu → "#N numaralı kaydı silmek istediğinize emin misiniz?". Kayıt ve raporları kalıcı silinir (sesin de silindiği varsayılır, doğrulanmalı); geri alınamaz. Gerçek hasta kaydını silmeden önce ekip lideriyle konuşun. Hastane/doktor/yönetici silmek kayıtları silmez; kayıt yalnız buradan silinir.

## 4. "Eklenti ayarları" sayfası (`/admin/eklenti`)

- **Üst şerit:** "Güncel eklenti sürümü", "Etkin COMED adresi", "Güncel sürümdeki doktor", "Mağaza" (doktora eklentiyi kurdururken verilecek Chrome Web Store bağlantısı; eklenti liste dışıdır, aramada çıkmaz).
- **"Eklentinin çalıştığı COMED adresleri":** Eklenti yalnız buradaki etkin adreslerde çalışır; sunucu başka adreslerden gelen istekleri reddeder. Ekleme/kapatma mağazaya paket yüklemeden birkaç dakikada (eklenti listeyi ~5 dakikada bir alır) bütün doktorlara geçer. Tablo: "Ad", "COMED adresi", "API", "Durum" ("Etkin"/"Kapalı"), "Kapat"/"Aç", "Düzenle", çöp kutusu.
- **"Adres ekle" ("Yeni COMED adresi"):** "Ad (ör. Göztepe)"; "COMED adresi (doktorun tarayıcıda açtığı adres)" (https:// ile tam adres); "COMED API adresi (MLP adreslerinde boş bırakılabilir; kendiliğinden türetilir)" (MLP dışında zorunlu); "Etkin". *.comed.mlpcare.com dışındaki adreste doktor yan panelde bir kez "İzin ver"e basar (Chrome kuralı). "Kaydet" → "Adres eklendi"/"Adres güncellendi".
- "Kapat" → "Adres kapatıldı; eklenti orada çalışmayacak". **Listedeki bütün adresler kapatılırsa eklenti hiçbir hastanede çalışmaz.**
- Bir doktorun eklentisi yalnız kendi hastanesinin formundaki COMED adresinde çalışır: adres burada etkin olmalı **ve** hastane formunda girilmeli.
- **"Sürüm ve paket":** doktorların eklentisi her bağlanışta sürümünü bildirir. Tablo: "Doktor", "Hastane", "Eklenti sürümü" (yeşil = güncel; "vX.Y.Z · eski" sarı; "Bildirmedi" = hiç bağlanmamış/kurulmamış), "Son görülme". Eski sürümdeki doktorun Chrome'u güncellemeyi kendiliğinden alır; hızlandırmak için `chrome://extensions` → "Güncelle".

## 5. Adım adım tarifler

### 5.1 Microsoft (Entra ID) ile hastane eklemek — önerilen yol
1. `/admin/login` ile girin → "Yönetim Merkezi".
2. "Hastaneler" → "Yeni hastane".
3. "Hastane adı".
4. "Lisans": "Başlangıç" bugün gelir; PoC için "+1 ay" ya da "+3 ay" (ya da "Bitiş"i elle seçin).
5. "Kullanım hakları": koltuk ve aylık hak ya da "Sınırsız".
6. "Ses kayıtları": hastanenin isteğine göre iki anahtar.
7. "COMED web adresi".
8. "Doktor ve yönetici girişi": "Microsoft (Entra ID)".
9. "Kurum e-posta alan adı" (ör. hastane.com.tr); "Microsoft kiracısı …" satırını bekleyin.
10. İsterseniz "Hesabı olmayan doktor ilk girişte onay bekleyen hesap açtırabilsin".
11. Onay bağlantısını "Kopyala" ile alın (5.2).
12. "Kaydet" → "Hastane eklendi"; listede "Kurum hesabı (Microsoft)" rozeti.
13. Yöneticiyi ve doktorları e-postayla ekleyin (5.7–5.10). Bilgi işlem onay verdikten sonra doktorlar `comed.onenotes.ai/giris`'ten girer.

### 5.2 Microsoft onay bağlantısını bilgi işleme göndermek
1. Hastaneyi "Düzenle" ile açın (ya da yeni formda alan adını yazın).
2. "Bilgi işleme gönderilecek onay bağlantısı" → "Kopyala" ("Onay bağlantısı kopyalandı").
3. Hastanenin Microsoft yöneticisine (Global Admin ya da Cloud Application Administrator) gönderin: "Bu bağlantıyı bir kez açıp izinleri inceleyin ve Kabul et deyin; OneNotes yalnız ad ve e-posta ile oturum açma izni ister."
4. Önerin: Kurumsal uygulamalar → OneNotes → "Kullanıcı ataması gerekli = Evet", yalnız doktor grubunu atasınlar.
5. Aynı kiracı için onay daha önce verildiyse tekrar gerekmez ("Aynı kiracı: …").
6. Yönetici aynı bağlantıyı kendi panelinde (Doktorlar sekmesinin üstünde "Microsoft yönetici onayı") görür.
7. Onaysız giren doktor "Kurumunuzun bilgi işleminin OneNotes'a bir kez 'yönetici onayı' vermesi gerekiyor…" görür; Giriş denemeleri'nde "Microsoft girişi tamamlanmadı".

### 5.3 LDAP / AD ile hastane eklemek (beklemede)
1. Önce "Microsoft 365 kullanıyor musunuz?" diye sorun; kullanıyorsa Microsoft yolu.
2. İlk deneme her zaman test ortamında (`comed-test.onenotes.ai/admin`); başarılıysa aynı ayarlar canlıda.
3. "Yeni hastane" → ad, lisans, haklar, ses, COMED adresi (5.1 gibi).
4. "Kurumsal (LDAP / Active Directory)"; "Kurum e-posta alan adı" (zorunlu).
5. "Metni kopyala" → bilgi işleme gönderin; port izni ve AD adresi gelene kadar bekleyin.
6. "Sunucu adresi" → "Bağlantıyı dene" → yeşil "Bağlantı tamam". Kırmızıysa mesajı izleyin; kök sertifika gerekirse "Gelişmiş ayarlar"a yapıştırın.
7. Test kullanıcısıyla "Dene" → "Giriş doğrulandı".
8. Hastane isterse "Yalnız bu AD grubu girebilir".
9. "Kaydet". Doktorları ve yöneticiyi e-postayla önceden ekleyin (yönetici de hastane şifresiyle girer).
10. PoC'de beş deneme: doğru şifre girer · yanlış girmez · grupta olmayan girmez · hesapsız e-posta girmez · gmail "kayıtlı değil". Bilgi işleme "Giriş denemeleri"ni gösterin.

### 5.4 Eski şifreli hastane (eskiden)
- Yeni hastanede yalnız Microsoft ve LDAP seçilebilir.
- Eski şifreli hastaneler rozetsiz görünür; düzenlenince "Bu hastane eski şifreli girişte…" uyarısı. Yöntem seçmeden kaydederseniz şifreli kalır.
- 1 Aralık'tan beri doktor/yönetici şifreyle giremediği için böyle bir hastane fiilen kullanılamaz; doktoru "Bu e-posta OneNotes'a kayıtlı değil…" görür.
- Şifreli hastaneye doktor eklenirse "Hesabı aç ve şifre üret" ve "Giriş bilgileri" penceresinde şifre bir kez gösterilir ("Şifreler yalnız şimdi gösteriliyor; kapattıktan sonra tekrar görülemez…").
- Microsoft girişli bir kurumun e-postası şifreli hastaneye eklenemez (7.1).
- **Geçirmek:** "Düzenle" → "Microsoft (Entra ID)" → alan adı → "Kaydet" → onay bağlantısını gönderin. Eski hesaplar "Hastanenizin giriş yöntemi değişti…" görebilir; doktorları kurum e-postalarıyla yeniden eklemek gerekebilir (doğrulanmalı).

### 5.5 Lisans, koltuk, kota
"Hastaneler" → "Düzenle" → "+1 ay / +3 ay / +6 ay / +1 yıl" ya da "Süresiz"; koltuk/aylık hak ya da "Sınırsız" → "Kaydet". Hemen geçerli. Yönetici kendi panelinde "N boş doktor koltuğunuz var" ve "Bu ay görüşme x / y" görür.

### 5.6 Ses saklama ve dinleme
"Düzenle" → "Ses kayıtları": hiç saklanmasın → "Görüşme sesleri saklansın" kapalı; yönetici dinlemesin → "Hastane yöneticisi ses kayıtlarını dinleyebilir" kapalı → "Kaydet". Belirli yönetici: "Hastane yöneticileri" → "Düzenle" → "Ses kayıtlarını dinleyebilsin". Belirli doktor: Doktorlar → "Ses" anahtarı (anında).

### 5.7 Doktor eklemek
"Doktorlar" → "Doktor ekle" → "Hastane", "Doktorun e-postası", gerekirse ses izni → "Hesabı aç" → "Kapat". Doktora: "`https://comed.onenotes.ai/giris` adresine kurum e-postanızla girin; hastanenizin Microsoft sayfası açılacak. Adınız COMED'e ilk girişinizde düzelecek."

### 5.8 Toplu doktor eklemek
"Toplu ekle" → "Hastane" → her satıra bir e-posta → boş koltuk ≥ satır sayısı mı bakın → "Hesapları aç". Hata çıkarsa hiçbiri açılmamıştır; satırı düzeltip yineleyin.

### 5.9 Doktoru yönetici yapmak
"Doktorlar" → "Yönetici yap" → onay ("… aynı zamanda hastane yöneticisi olsun mu? …") → "Yönetici yapıldı". Satırda "Yönetici" rozeti; "Hastane yöneticileri" listesine de eklenir. Kişi bir sonraki girişinde iki sekmeyi görür. Geri: "Yöneticiliği kaldır". Hastane yöneticisi kimseyi yönetici yapamaz (sunucu da engeller).

### 5.10 Doktor olmayan yönetici (başhekim, bilgi işlem)
"Hastane yöneticileri" → "Yönetici ekle" → "Hastane", "Kurum e-postası", "Doktor olarak da kullansın" kapalı, ses izni → "Yöneticiyi ekle". Kişi `/giris`'ten girip doğrudan hastane paneline düşer; koltuk kullanmaz.

### 5.11 Pasifleştirmek, geri açmak, silmek
- Geçici: "Pasifleştir" (oturumlar hemen düşer, kayıtlar kalır, koltuk boşalır); geri "Aktifleştir".
- Kalıcı: çöp kutusu (geri alınamaz; kayıtlar silinmez; aynı e-postayla sonra yeniden açılabilir).
- Ayrılan doktor: hastane kendi sisteminde kapatsa da OneNotes'ta "Pasifleştir" ile anında kapatın.

### 5.12 Şifre sıfırlama
OneNotes şifresi yok. "Şifremi unuttum" diyen doktoru hastanenin bilgi işlemine yönlendirin (Microsoft ya da Windows şifresi). Eski şifreli bir hesap için gerekirse teknik ekibe iletin (doğrulanmalı).

### 5.13 COMED eşleşmesini sıfırlamak
Ne zaman: doktor COMED'de başka bir kullanıcıyla çalışmaya başladıysa ya da hesap yanlış COMED doktoruna bağlandıysa (ör. ortak bilgisayarda yanlışlıkla "COMED'deki doktor benim" denmişse).
1. "Doktorlar" → "COMED eşleşmesini sıfırla".
2. Onay: "Doktorun COMED eşleşmesi sıfırlansın mı? …" → "COMED eşleşmesi sıfırlandı".
3. "COMED doktoru" sütunu "ilk girişte öğrenilir" olur. Doktor kendi COMED kullanıcısıyla girip yan panelde "COMED'deki doktor benim" deyince yeniden bağlanır.
4. Dikkat: Eklentide bir doktor, COMED'de başka doktor açıksa sorun eşleşme değil, yanlış oturumdur; sıfırlamayın. Doktora eklentiden çıkıp doğru hesapla girmesini söyleyin (06, 4.2).

### 5.14 Yeni COMED adresi
"Eklenti ayarları" → "Adres ekle" → "Ad", "COMED adresi", MLP dışıysa "COMED API adresi" → "Etkin" → "Kaydet". Hastane formunda "COMED web adresi"ni aynı yapın. Birkaç dakika içinde çalışır; MLP dışında doktor bir kez "İzin ver" der.

## 6. Kimin neyi yapabildiği

| İş | Admin | Hastane yöneticisi |
|---|---|---|
| Hastane açma, lisans, koltuk, kota, COMED adresi, giriş yöntemi | Evet | Hayır |
| Doktor ekleme, toplu ekleme, pasifleştirme, silme, onaylama | Evet | Yalnız kendi hastanesi |
| "Yönetici yap", yönetici ekleme | Evet | Hayır |
| "COMED eşleşmesini sıfırla" | Evet | Hayır |
| Doktor "Ses" izni | Evet | Yalnız üç kademe açıksa |
| Sesler, token, maliyet, bütün hastaneler | Evet | Ses izinle; maliyet hiç |
| Giriş denemeleri, demo talepleri, Eklenti ayarları | Evet | Hayır |

Oturumlar: Microsoft/LDAP girişli oturum en geç 7 günde yeniden doğrulanır; "Beni hatırla" kapalıysa daha kısa (yaklaşık 12 saat, doğrulanmalı). Pasifleştirme, silme ve "Erişimi kapat" açık oturumları hemen düşürür.

## 7. Hata mesajları

### 7.1 Admin panelinde (sağ altta kırmızı uyarı)

| Mesaj | Anlamı / Ne yapılır |
|---|---|
| "Hastanenin doktor kotası dolu" | Boş koltuk yok. Koltuğu artırın, "Sınırsız" yapın ya da kullanılmayan doktoru pasifleştirin. "Aktifleştir"de de çıkar. |
| "Hastanenin doktor koltuğu dolu" | Yönetici eklerken "Doktor olarak da kullansın" seçili, boş koltuk yok |
| "Hastanede N boş doktor koltuğu var, M satır yazıldı" | Toplu eklemede satır > boş koltuk |
| "Zaten kayıtlı ya da tekrar eden e-posta: …" | Toplu listede sistemde olan ya da iki kez yazılmış e-posta |
| "'…' zaten kayıtlı" | Bu e-postayla hesap var; listeden arayın |
| "Geçerli bir e-posta yazın: …" | Biçim hatalı |
| "Her satıra bir doktorun e-postasını yazın" / "Tek seferde en fazla 500 doktor" | Kutu boş ya da çok uzun |
| "'…' Microsoft kurum girişli bir adres; doktoru kurum girişi açık şubeye ekleyin (şifre üretilmez)." | Kurum e-postası eski şifreli hastaneye eklenmeye çalışıldı. Microsoft girişli hastaneye ekleyin ya da hastaneyi Microsoft'a geçirin. |
| "'…' bu hastanenin e-posta alan adında değil (@…)" | LDAP hastanesinde e-posta hastanenin alan adıyla bitmeli |
| "'…' bu hastanenin kurum girişine uymuyor" | Microsoft hastanesinde e-posta geçersiz |
| "Önce bir hastane ekleyin" | Hastane yokken doktor/yönetici eklenemez |
| "Doktor koltuğu en az 1 olmalı; sınır istemiyorsanız 'Sınırsız'ı işaretleyin" (aynısı aylık hak için) | Sayı 0 ya da boş |
| "Lisans bitişi başlangıçtan önce olamaz" | Tarihleri düzeltin |
| "Hastane adı gerekli" | Ad boş |
| "Microsoft kurum girişi için kurumun alan adı (örn. hastane.com) gerekli" | Alan adı yok ya da Microsoft'ta bulunamadı |
| "Kişisel Microsoft hesabı alan adı (gmail, outlook…) kurum olarak eklenemez" | Kurum alan adı yazın |
| "Kurumsal giriş için LDAP adresi ve kullanıcı biçimi gerekli" | LDAP seçili ama adres yok ya da "Dene" yapılmadı |
| "Kurumsal girişte doktorların e-posta alan adı gerekli (örn. hastane.com.tr)" | LDAP'ta alan adı boş |
| "LDAP adresi ldaps://sunucu:636 biçiminde olmalı (en çok 4 sunucu, yalnız LDAP portları)" | Adres biçimi hatalı |
| "Kök sertifika PEM biçiminde olmalı …" / "Sertifikadaki ad bir sunucu adı olmalı …" / "Kullanıcı biçiminde {email} ya da {user} geçmeli …" | Gelişmiş ayarlar hatalı |
| "Denenecek kişinin kurum e-postasını ve şifresini yazın" | "Dene" için iki kutu da dolu olmalı |
| "Bu hastane kurum hesabıyla girer: yöneticinin kurum e-postasını yazın." | Yönetici e-postası geçersiz |
| "Yöneticinin e-postası hastanenin alan adında olmalı (@…)" | LDAP hastanesinde yanlış alan adı |
| "Bu e-posta zaten yönetici" / "Bu e-posta başka bir hastanede doktor" / "Bu kişi başka bir hastanede yönetici" | Bir kişi iki hastanede rol alamaz |
| "Bu hastane kurumsal girişle çalışıyor; şifre hastanenin kendi sisteminde değişir." | Kurumsal hastanede şifre sıfırlanamaz |
| "COMED adresi https:// ile başlayan tam adres olmalı" / "COMED API adresi https:// ile başlamalı" / "Bu adres için COMED API adresini de girin" / "Bu COMED adresi listede zaten var" | Eklenti ayarları formu |
| "Oturum sona erdi" | Admin oturumu düştü; yeniden girin |

### 7.2 Doktorun/yöneticinin giriş ekranında (destek için)

| Mesaj | Anlamı / Ne yapılır |
|---|---|
| "Bu e-posta OneNotes'a kayıtlı değil. Hastane yöneticinizle görüşün." | E-posta tanımlı değil, kişisel e-posta ya da eski şifreli hastane. Hesabı açın / yazımı kontrol edin. |
| "OneNotes hesabınız yok. Hastane yöneticinizden hesap açmasını isteyin." | Microsoft girişi başarılı ama hesap yok, onay bekleyen hesap seçeneği kapalı |
| "Hesabınız açıldı; hastane yöneticinizin onayını bekliyor." | "Onayla" bekleniyor |
| "Hesabınız kapalı. Hastane yöneticinizle görüşün." | Hesap pasif → "Aktifleştir" |
| "Hastanenizin OneNotes erişimi kapalı." | "Erişimi aç" |
| "Hastanenizin OneNotes lisansı GG.AA.YYYY tarihinde başlıyor." / "…lisans süresi doldu." | Lisans tarihlerini düzeltin |
| "Kurumunuzun bilgi işleminin OneNotes'a bir kez 'yönetici onayı' vermesi gerekiyor…" | Onay bağlantısı kabul edilmemiş (5.2) |
| "Kurum hesabınıza OneNotes erişimi verilmemiş. Bilgi işleminize başvurun." | Hastane Microsoft'ta OneNotes'u bir gruba açmış, kişi grupta değil |
| "Kurumunuz OneNotes'ta kurum hesabıyla girişe açılmamış…" | Kişinin Microsoft kurumu hiçbir hastanede tanımlı değil; alan adını kontrol edin |
| "Bu OneNotes hesabı başka bir kurumda tanımlı." | Hesap başka hastaneye/kiracıya bağlı |
| "Kurum hesabı bu OneNotes hesabıyla eşleşmiyor…" | Hesap ilk girişte başka bir Microsoft kimliğine bağlanmış. Teknik ekibe iletin; silip yeniden açmak gerekebilir (doğrulanmalı) |
| "Hastanenizin giriş yöntemi değişti. Hastane yöneticinizle görüşün." | Hesap eski yöntemde kalmış |
| "Çok fazla hatalı deneme. 5 dakika sonra tekrar deneyin." | Geçici kilit |
| "Çok fazla hatalı deneme. Hastane hesabınız kilitlenmesin diye 15 dakika bekleyin…" | LDAP'ta 3 hatalı şifre |
| "E-posta ya da hastane şifresi hatalı…" | LDAP'ta yanlış şifre ya da hesap yok (bilerek aynı mesaj) |
| "Hastanenizin kullanıcı dizinine (LDAP) şu an ulaşılamıyor…" | AD'ye erişilemiyor; bilgi işleme haber verin |
| "Hastanenizin bu ayki OneNotes görüşme hakkı doldu. Yöneticinizle görüşün." | Hakkı artırın ya da "Sınırsız" |

## Ek: Asistan'ın bildikleri ve sınırları (4 Aralık 2026)

### Asistan her soruda CANLI sistem özeti alır
Bilgi bankası belgelerine ek olarak her soruda Asistan'a sistemin o anki durumu otomatik eklenir: bugünün tarihi, panelin ortamı (TEST/CANLI), sunucu sürümü; **tüm hastanelerin listesi** ve her biri için açık/kapalı durumu, giriş yöntemi ve kurum alan adı, lisans başlangıç–bitiş, aktif/toplam doktor ve koltuk sayısı, aylık görüşme hakkı, bu ayki görüşme ve COMED aktarımı sayısı, hastane yöneticisi sayısı; eklentinin çalıştığı COMED adresleri. Yani Asistan'a "Şu an kaç hastanemiz var?", "X hastanesi hangi giriş yöntemini kullanıyor?", "Bu ay kaç görüşme oldu?" diye sorulabilir. (Maliyet önbelleği bozulmasın diye özete saat yazılmaz; dakika hassasiyetli rakam için panele bakın.)

### Asistan'ın küçük sınırları
- Modele sohbetin **son 40 mesajı** gider; daha eskisi bağlamdan düşer.
- Bir soru en çok **12.000 karakter** olabilir.
- Cevap çok uzarsa (~16.000 token) **"yarıda kesildi"** notuyla biter; soruyu bölerek tekrar sorun.
- Cevap yazılırken **"Durdur"** ile kesilebilir; o ana kadar yazılan kısım saklanır.
- Panelden girilen Claude (Anthropic) API anahtarı, Claude Console'dan alınan anahtardır; kaydedilmeden önce modele erişip erişmediği denenir. Ekranda yalnız son 4 hanesi görünür; tarayıcıya geri gönderilmez.
- Model yazma kutusunun altından seçilir: **Opus 5.5** (en iyi) ya da **Sonnet 5.5** (daha hızlı, ~yarı fiyat).
