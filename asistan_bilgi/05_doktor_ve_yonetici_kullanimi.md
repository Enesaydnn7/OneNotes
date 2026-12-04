# Doktor ve Hastane Yöneticisi Kullanımı
_Güncellik: 4 Aralık 2026_

Web doktor paneli, hastane yöneticisi paneli ve mobil uygulama; PoC'de canlı demo ve "Doktor bunu nasıl yapar?" soruları için. Chrome eklentisi ve COMED aktarımının ayrıntısı: 06. Ekran yazıları tırnak içinde.

## 1. Kısa resim

| Kişi | Giriş | Gördüğü panel |
|---|---|---|
| Doktor | `comed.onenotes.ai/giris`, mobil uygulama, Chrome eklentisi | Doktor paneli: COMED iş listesi, kayıt, raporlar, COMED'e aktarım |
| Hastane yöneticisi | `/giris` | Hastane paneli: doktorlar, görüşmeler ve verimlilik, etkinlik |
| Hem doktor hem yönetici | `/giris` (tek giriş) | Üstte "Görüşmelerim" ve "Hastane Yönetimi" sekmeleri |
| Admin (OneNotes ekibi) | `/admin/login` (ayrı) | Admin paneli (04) |

Doktorun akışı: COMED'i açar → eklenti iş listesini OneNotes'a taşır → hastayı seçer, görüşmeyi kaydeder → OneNotes yazıya döker, raporları hazırlar → doktor raporu kontrol eder → "COMED'e aktar" → COMED'de kontrol edip kendisi kaydeder ve imzalar. **İmza her zaman doktordadır.**

## 2. Giriş (`/giris`)

Ekranda "Kurum e-postanızla giriş yapın." ve "Doktorlar ve hastane yöneticileri buradan girer."

**Microsoft hastanesinde:** "Kurum e-postanız" → robot doğrulaması → "Devam et" → hastanenin Microsoft sayfası → kurum şifresiyle (gerekirse telefon onayıyla) giriş → OneNotes'a dönüş; doktorsa doktor paneli, yalnız yöneticiyse hastane paneli.

**LDAP hastanesinde:** e-posta → "Devam et" → "Hastane şifrenizle devam edin." ve "Hastane şifreniz" kutusu ("Hastanenizde bilgisayara girerken kullandığınız şifre. OneNotes saklamaz; yalnız hastanenizin sunucusuna şifreli bağlantıyla sorulur.") → "Giriş yap".

**"Beni hatırla":** şifre adımında anahtar ("Bu bilgisayarda 7 gün açık kalır." kurumsal girişte). Ortak bilgisayarda kapatılması önerilir.

**Çıkış:** sağ üstteki ad menüsü → "Çıkış yap". Doktor ve yönetici oturumları birlikte kapanır; aynı bilgisayardaki eklenti de çıkar.

**Giriş sorunları:** "Bu e-posta OneNotes'a kayıtlı değil…" (hesap yok / yanlış yazım), "Hesabınız açıldı; hastane yöneticinizin onayını bekliyor." (yönetici "Onayla" demeli), "Hesabınız kapalı…" (pasif), "Kurumunuzun bilgi işleminin … 'yönetici onayı' vermesi gerekiyor…" (Microsoft onayı yok), "Çok fazla hatalı deneme…" (LDAP'ta 15 dk). Tam tablo: 04, 7.2.

## 3. Web doktor paneli

### 3.1 Üst çubuk
Solda "OneNotes"; iki rolü olan kişide ortada "Görüşmelerim" ve "Hastane Yönetimi" sekmeleri; sağda baş harfli yuvarlak → ad, "Doktor" etiketi, "Çıkış yap".

### 3.2 Sayfanın bölümleri (yukarıdan aşağı)

**a) Arama ve tarih**
- "İş listesi / kayıtlarda ara (hasta, tanı, şikayet, kayıt no)...": hem iş listesini hem kayıtları süzer.
- Tarih aralığı: varsayılan olarak COMED iş listesinin aralığı (bilinmiyorsa son 3 ay); çarpı süzgeci kaldırır.
- "Yenile". Panel zaten ~15 saniyede bir yenilenir (ses çalarken bozulmaz).

**b) "COMED iş listesi"**
- Sütunlar: "Hasta" (ad, doğum tarihi), "Hasta no", "Protokol", "İşlem / bölüm", "Doktor", "Durum".
- "Durum": "Kayıt bekleniyor", "N rapor hazır", "Aktarılıyor", "Kontrol bekliyor" (aktarım bitti, doktor COMED'de kaydetmeli), "COMED tamam".
- Hastaya tıklamak onu seçer: kayıt çubuğu o hastaya hazırlanır, görüşme listesi o hastaya süzülür. Tekrar tıklamak seçimi kaldırır.
- Liste boşsa: "Bu doktor için eşitlenmiş COMED hastası yok. Eklentiyi aynı doktor hesabıyla bağlayıp COMED iş listesini açın." İş listesi COMED'den eklentiyle gelir; doktor COMED'i Chrome'da açmadıkça dolmaz. Doktorun listesine yalnız kendi hastaları girer.

**c) Kayıt çubuğu ("Görüşme kaydı")**
- Hasta seçilmemişse "Kayıt almak için yukarıdaki iş listesinden hastayı seçin." ve pasif "Kaydı başlat".
- Kayıt sürerken: süre, seviye çubuğu, "Kaydediliyor — konuşurken seviye çubuğu hareket etmeli.", "Durdur ve analiz et", "İptal" (kaydı siler, göndermez).
- Analizde üç adım: "1 Ses yükleniyor" → "2 Metne dökülüyor" → "3 Raporlar hazırlanıyor".
- Bitince "Görüşme analiz edildi. Raporu kontrol edip COMED'e aktarabilirsiniz." ve kayıt açık gelir.
- Hata: çubuk kırmızı, neden yazar; "Tekrar dene" (ses eldeyse yalnız analizi yineler), "Kapat".
- Kayıt/analiz sürerken sayfadan çıkmaya çalışılırsa tarayıcı uyarır.

**d) Görüşme kayıtları**
- Sütunlar: "No", "Hasta bilgileri" (bağlı değilse "Hasta bağlanmadı"), "Tarih / Saat", "Özet (tanı / şikayet)", "Ses", "İşlem" (COMED rozeti: yeşil tik tamam, göz kontrol bekliyor, dönen ok sürüyor; "Raporlar").
- Süzgeç açıksa "… için süzüldü · N kayıt" ve "Tümünü göster". Yalnız bu doktorun görüşmeleri listelenir.
- En altta: "Yalnızca size atanmış görüşmeler listelenir. COMED aktarımında son kontrol, kayıt ve imza doktordadır."

### 3.3 Rapor ayrıntısı

**Üst bilgi:** "Kayıt #N", "Tarih", **"Ziyaret Diyalog Veri Seviyesi"** rozeti — görüşmede konuşulanın COMED kartını ne kadar doldurmaya yettiği:
- "S1 · Yalnız zorunlu": şikâyet, süre, kısa öykü, ön tanı.
- "S2 · Ortalama (en uygun)": ek olarak özgeçmiş, ilaçlar, alerji, muayene, planın çoğu.
- "S3 · Kapsamlı": kartın neredeyse her bölümü.
- (i) simgesi açıklamayı, bu görüşmenin gerekçesini ve "Üst seviye için eksik:" listesini gösterir. Ayrı bir yapay zekâ adımıdır; hata verirse analiz yine tamamlanır. Eski kayıtlarda olmayabilir.

**Ses kaydı:** yalnız hastane sesleri saklıyorsa ve doktorun "Ses" izni açıksa. Oynatıcı: 10 sn geri/ileri, sürükleme, hız 0,75×–2×, ses düzeyi; klavye boşluk, J/L, oklar.

**COMED çubuğu:**
- Durumlar: "Henüz aktarılmadı", "Aktarım sırasında", "Alanlar dolduruluyor", "Aktarım bitti · genel doktor kontrolü gerekli", "COMED kaydı tamamlandı", "Aktarım başarısız", "Aktarılanlar COMED kartından silinmiş · yeniden aktarabilirsiniz".
- Ana düğme "COMED'e aktar ve kartı aç" (bittiyse "Tekrar aktar", takıldıysa "Yeniden aktar"; sürerken kilitli).
- "Vazgeç" (yalnız aktarım sürerken): "Aktarım bırakıldı. Şimdi yeniden deneyebilirsiniz."
- "COMED'de aç": kartı yeni sekmede açar.
- Uyarılar: "Hasta seçilmedi — Aktarım için yukarıdaki COMED iş listesinden bu görüşmenin hastasını seçin." / "Aktarım ilerlemiyor — N dakikadır yanıt gelmedi. COMED sekmesinin açık ve eklentinin bağlı olduğundan emin olup Yeniden aktar deyin."

**Sekmeler (doktor panelinde dört):**
1. **"AI epikriz"** — COMED'e yazılan/yazılacak alanlarla aynıdır (24 Kasım'dan beri tek kaynak); üstte "Bu rapor COMED'e aktarılan/aktarılacak bilgilerle aynıdır." ve varsa "COMED'e yazılamayanlar", "Görüşmede geçmedi, AI doldurdu · kontrol edin", "COMED'de doktorun tamamlaması gerekenler", "COMED notları". İçerik: "Görüşme tarihi", "Doktor", "Başlangıç", "Ağrı skoru"; "Şikayet & öykü"; "Özgeçmiş"; "Soygeçmiş"; "Laboratuvar / tetkik"; "Tanılar" (ön ve kesin, ICD-10; yoksa "Görüşmede kesin tanı konmadı."); "Tedavi", "İzlem & plan", "Kontrol"; **"Güçlü yönler"**; en altta **"İletişim önerileri"** ("Görüşmeden alınan somut, uygulanabilir gelişim notları"; her öneri "GÖRÜŞME ANI" ve "ÖNERİ" kartı). İletişim önerileri ayrı bir sekme değildir. Renkler: "COMED'e yazılamadı" kırmızı, "AI doldurdu" mavi, "varsayılan değer" ayrı renk; görüşmede geçmeyen bilgi "belirtilmedi". Sınır: doktor COMED'de elle değişiklik yaparsa panel bunu görmez.
2. **"COMED taslağı"** — "SEÇİLİ HASTA"; "N zorunlu alan eksik", "AI doldurdu, kontrol edin (N)" ya da "Zorunlu taslak alanları hazır."; "Alan alan COMED aktarımı" tablosu ("Alan", "Görüşmeden çıkan değer", "Kaynak", "COMED'de nereye", "Durum"; durum anlamları 06, 2.7). Altta: "Otomatik imza kapalıdır. Alanlar COMED'e taşındıktan sonra doktor kontrol edip kaydeder."
3. **"Hasta özeti"** — sade dilli: kısa özet, "Değerlendirme", "Yapmanız gerekenler", "İlaçlar", "Kontrol". Ayrı yazılan rapordur.
4. **"Görüşme metni"** — transkript.

Doktor panelinde yönetici raporu (skor) ve token/maliyet **yoktur**.

**PDF:** "AI epikriz" ve "Hasta özeti" sekmelerinde "Bu raporu PDF indir". Hasta özeti PDF'i hastaya verilebilir.

### 3.4 COMED'e aktarım — doktor ne yapar?
1. COMED Chrome'da açık, eklenti aynı doktor hesabıyla bağlı olmalı.
2. "AI epikriz" ve "COMED taslağı"nı kontrol edin; kayıt hastaya bağlı değilse iş listesinden hastayı seçin.
3. "COMED'e aktar ve kartı aç". Açık COMED sekmesi kullanılır ya da kart yeni sekmede açılır ("Açık COMED sekmesi kullanıldı…", "COMED kartı açıldı; giriş gerekirse aktarım otomatik devam eder.").
4. Durum "Alanlar dolduruluyor" → "Aktarım bitti · genel doktor kontrolü gerekli". Gölge fare yazılan bölümleri gösterip "Kaydet ve İmzala"nın üstünde bekler; kendisi basmaz.
5. Doktor alanları kontrol eder, düzeltir, COMED'in "Kaydet ve İmzala"sıyla kaydeder.
6. Takılırsa: COMED sekmesi açık ve eklenti bağlı mı bakın → gerekirse "Vazgeç" → "Yeniden aktar". "COMED kartını açamadık…" yazarsa "COMED'de aç" bağlantısını kullanın; aktarım sırada bekler.

### 3.5 Ses erişimi
Doktor yalnız kendi görüşmelerinin sesini dinler; hastanede "Görüşme sesleri saklansın" ve doktorun "Ses" izni açık olmalı. İzni admin ya da izinli yönetici verir.

### 3.6 Doktor paneli sık sorular
- **"İş listem boş."** COMED'i Chrome'da açın, eklentinin aynı hesapla bağlı olduğundan emin olun, COMED iş listesini yenileyin, sonra panelde "Yenile".
- **"Kaydı başlat basılmıyor."** Önce iş listesinden hasta seçilmeli.
- **Mikrofon:** "Mikrofon izni verilmedi." → adres çubuğundaki kilitten izin verin. Diğerleri: "Mikrofon bulunamadı…", "Mikrofon başka bir uygulama tarafından kullanılıyor.", "Kayıtta ses algılanmadı; boş kayıt gönderilmedi…", "Kayıt çok kısa veya boş; gönderilmedi."
- **"Görüşme hakkı doldu."** Hastanenin aylık hakkını OneNotes (admin) artırır.
- **"Raporda yanlış bilgi var."** Rapor görüşmede konuşulana dayanır; doktor imzadan önce COMED'de düzeltir; "AI doldurdu" alanlarına özellikle bakılmalı.
- **"COMED'deki doktor eşleşmiyor."** Eklentide bir doktor, COMED'de başka doktor açık. 06, 4.2.

## 4. Hastane yöneticisi paneli (`/hastane`)

Yönetici `/giris`'ten kurum e-postasıyla girer; yalnız yöneticiyse doğrudan buraya düşer. Üst çubukta hastane adı, "Hastane yöneticisi" etiketi, "Çıkış yap".

### 4.1 Üst sayılar
"Aktif doktor" (aktif / koltuk, ör. "6 / 10"), "Bu ay görüşme" (/ aylık hak), "Bu ay COMED aktarımı", "Lisans" (tarih aralığı ya da "süresiz").

### 4.2 Sekmeler
"Doktorlar", "Görüşmeler ve verimlilik", "Etkinlik"; "Son güncelleme", "Yenile" (~20 sn'de bir kendiliğinden).

### 4.3 "Doktorlar"
- Bilgi satırı: "N boş doktor koltuğunuz var. Ek koltuk, lisans ve görüşme hakkı için OneNotes ile görüşün." Microsoft hastanesinde ayrıca "Kurum hesabıyla giriş için Microsoft yöneticiniz bu bağlantıyı bir kez açıp onaylamalı: Microsoft yönetici onayı" (tıklanabilir). LDAP hastanesinde doktorların e-posta ve bilgisayar şifresiyle girdiği yazar.
- Arama, "Toplu ekle", "Doktor ekle". Sütunlar admin paneliyle aynı (hastane sütunu yok). Görüşmedeki doktorun yanında "Görüşmede" ya da "Analiz" rozeti; doktor-yöneticide "Yönetici" rozeti.

**Yapabildikleri:** doktor eklemek (yalnız e-posta; ad COMED'den gelir) ve toplu eklemek; "Pasifleştir"/"Aktifleştir" (oturumlar hemen düşer, kayıtlar kalır); silmek (kayıtlar silinmez); onay bekleyen hesaba "Onayla"/"Reddet"; ses izni olan yönetici doktorların "Ses" anahtarını değiştirir (yoksa "—").

**Yapamadıkları** (OneNotes'tan ister): koltuk/kota/lisans, COMED adresi, giriş yöntemi, birini yönetici yapmak, "COMED eşleşmesini sıfırla", şifre sıfırlama (şifre hastanenin sisteminde değişir). Koltuk doluysa "Hastanenin doktor kotası dolu".

### 4.4 "Görüşmeler ve verimlilik"

**a) "Doktor verimliliği" kartları** ("Görüşme raporlarındaki skorların ortalaması (0–100)…"): baş harfler, ad, "genel" skor halkası (50 altı kırmızı, 50–74 sarı, 75+ yeşil); "Toplam görüşme", "Bu ay", "COMED aktarımı"; "Empati", "Netlik", "Dinleme", "Verimlilik" çubukları; "N görüşme dikkat istiyor" (risk orta/yüksek ya da üslup "dikkat"/"sorun") ya da "Dikkat gerektiren görüşme yok".

**b) Canlı "Görüşmede" durumu:** doktor web panelinden, eklentiden ya da mobilden kayda başlayınca kartında ses dalgası, süre ve "Görüşmede"; listenin başında "Şimdi" satırı (araç: "Doktor paneli", "COMED eklentisi", "Mobil uygulama"). Ses gönderilince "Analiz ediliyor", rapor kaydedilince "Rapor hazır" ve "Raporu aç". Durum penceresi: "Görüşme" → "Analiz" → "Rapor hazır". Kayıt sürerken içerik görünmez ("Ses, doktor kaydı bitirince gönderilir; o zamana kadar görüşmenin içeriği görünmez."). İptalde "Görüşme sona erdi".

**c) "Görüşmeler" listesi:** "Özet veya doktor ara…", "Tüm doktorlar"; satırda tarih, doktor, özet, rozetler ("Risk: …", COMED durumu "COMED'e aktarıldı", "Aktarılıyor", "Aktarım başarısız", "Karttan silindi", "İptal edildi", "Aktarılmadı"; izin varsa "Ses kaydı"), skor, "Raporu aç". Raporda izin varsa ses oynatıcı ve dört sekme: "AI epikriz" (iletişim önerileri dahil), "Yönetici raporu" ("Güvenlik / üslup" Temiz/Dikkat/Sorun; "Doktor skoru"; "Verimlilik notu"; "Genel değerlendirme"; "Risk bayrağı"), "Hasta özeti", "Görüşme metni". Hastane panelinde PDF ve "COMED taslağı" yoktur.

### 4.5 "Etkinlik"
Kendi hastanesindeki girişler, analizler, aktarımlar, yönetim işlemleri, COMED doktoru kayıtları. OneNotes ekibinin işlemleri "OneNotes" adıyla görünür.

### 4.6 Yöneticinin göremedikleri
Başka hastanelerin hiçbir bilgisi; yapay zekâ servisi, token, maliyet; OneNotes iç notları ve teknik COMED ayrıntıları; giriş denemeleri, demo talepleri, eklenti ayarları; üç kademe izin açık değilse sesler. Yalnız yönetici olan kişi doktor paneline, eklentiye ve mobile giremez.

### 4.7 Hem doktor hem yönetici
Admin "Yönetici yap" dediyse ya da yönetici eklerken "Doktor olarak da kullansın" açıksa kişi tek girişle iki role sahiptir. Önce "Görüşmelerim" açılır; sekmeyle geçer. O rolün oturumu yoksa sekme kişiyi kendi kimliğiyle tamamlar (Microsoft'ta çoğunlukla tek tıkla dönüş). "Çıkış yap" ikisini birlikte kapatır.

## 5. Mobil uygulama (Android)

Yüz yüze görüşmede telefon masanın ortasında. Yönetim ekranı yok; görüşmeler web panellerinde toplanır. Son APK 4.4.0, telefonlara elle kurulur.

**Giriş:** "Doktor" / "Hasta" seçiminde "Doktor" ("Hasta" girişi PoC'de kullanılmaz) → "E-posta" ("Kurum e-postanızla girin; hastanenizin giriş sayfası açılır.") → "Giriş yap" → Microsoft hastanesinde telefon tarayıcısı açılır ("Microsoft sayfasında kurum hesabınızla girin. Giriş bitince kendiliğinden devam eder."), LDAP'ta "Hastane şifreniz".

**Hasta seçimi:** "COMED iş listesi" — web paneldekiyle aynı liste; "İş listesini yenile". Boşsa "İş listesi henüz eşitlenmedi…" ve "COMED bağlantısı nasıl kurulur?" (bilgisayarda Chrome'a eklentiyi kurun, COMED'e girin, eklentiyi OneNotes hesabıyla bağlayın, iş listesini yenileyin). Yani mobil için de doktorun bilgisayarında COMED'in eklentiyle en az bir kez açılmış olması gerekir.

**Kayıt:**
1. "Kayda hazır": "Sessiz bir ortam ve masanın ortası en iyi sonucu verir."
2. Bilgilendirme anahtarı: "Hasta, görüşmenin kaydedileceği ve rapor üretiminde kullanılacağı konusunda bilgilendirildi." Açılmadan kayıt başlamaz ("Kayıttan önce bilgilendirme onayını alın."). "Aydınlatma metnini incele" KVKK metnini gösterir.
3. "Kaydı başlat" → "Görüşme kaydediliyor", süre, seviye, "Mikrofon aktif" / "Ses seviyesi düşük"; duraklat/"Devam et", kırmızı "Görüşmeyi bitir", "Kaydı iptal et". Yöneticinin panelinde "Görüşmede · Mobil uygulama".
4. Durdurunca "Analiz et" ya da "Kaydı sil ve yeniden başla".
5. Uygulama kapanır ya da bağlantı koparsa kayıt telefonda korunur: "Önceki kayıt cihazdan kurtarıldı" ve "Analiz et" / "Tekrar analiz et".

**Analiz:** "AI epikriz hazırlanıyor" ekranı adımları gösterir; "Kayıt sırasında uygulamayı kapatmayın…". Bitince rapor açılır.

**Rapor ("AI epikriz"):** görüşme özeti, şikâyet, öykü, muayene, özgeçmiş/soygeçmiş, tanı ve klinik plan, "İletişim önerileri". Düğmeler: "AI epikriz PDF", "COMED'e aktar" ("COMED aktarımı kuyruğa alındı. Açık COMED ekranına gönderiliyor."; durumlar "COMED aktarımı sırada…", "COMED alanları dolduruluyor…", "Aktarım bitti · Genel doktor kontrolü gerekli", "COMED kaydı tamamlandı", "Aktarım başarısız · Tekrar dene"; bilgisayarda COMED açık değilse "COMED bekliyor · Tekrar kontrol et"), "COMED'de aç", "Yeni görüşme". Mobilde geçmiş kayıt listesi yok; eski görüşmeler web panelinden açılır.

## 6. Demo senaryosu (PoC)

**Hazırlık (bir gün önce):**
1. Admin panelinde hastane açık, lisans geçerli, doktor ve yönetici hesapları açık. Demo doktorunu "Yönetici yap" ile yönetici yaparsanız iki paneli tek girişle gösterirsiniz.
2. Demo bilgisayarında mağaza eklentisi kurulu (TEST eklentisi kapalı), COMED'e demo doktoruyla girilmiş, eklenti aynı hesapla bağlı ve "COMED'deki doktor benim" onayı verilmiş. Doktor panelinde iş listesi dolu.
3. Mikrofon izni verilmiş; kısa deneme kaydı. Yaka mikrofonu kullanılacaksa 08'deki mikrofon notuna bakın.
4. Hastane gerçek veri kullanmıyorsa test ortamında çalışın. Gerçek ortamda gerçek hastayla demo yapılmaz.

**Gösterim (~10 dakika):**
1. `/giris` → kurum e-postası → Microsoft → doktor paneli.
2. İş listesinden hastayı seçin → "Kaydı başlat".
3. 1–2 dakikalık doğal konuşma (şikâyet, süre, özgeçmiş, ilaç, muayene, ön tanı, tetkik, kontrol). İlaç ve tetkik adlarını net söyleyin. Seviye çubuğunu gösterin.
4. "Durdur ve analiz et" → üç adım.
5. Rapor: veri seviyesi rozeti, "AI epikriz" (renkli işaretler), en altta "İletişim önerileri", "Hasta özeti", "Görüşme metni", ses, PDF.
6. "COMED taslağı" → hangi alan nereye.
7. "COMED'e aktar ve kartı aç" → kart dolar, gölge fare bölümleri gezip "Kaydet ve İmzala"da durur (izletmek için eklenti ayarlarında hız "Yavaş"). Vurgu: "İmzayı doktor atar."
8. "Hastane Yönetimi" → "Görüşmeler ve verimlilik" → doktor kartı, skorlar, "Yönetici raporu". Mümkünse ikinci cihazdan kayıt başlatıp "Görüşmede"yi canlı gösterin.
9. İsterseniz telefonda aynı akış.

## 7. "Doktor bunu nasıl yapar?" — hızlı yanıtlar

| Soru | Kısa yanıt |
|---|---|
| Nasıl girer? | `/giris` → kurum e-postası → "Devam et" → Microsoft (LDAP'ta hastane şifresi) |
| Hastayı nasıl seçer? | "COMED iş listesi"nden satıra tıklar; liste COMED'den eklentiyle gelir |
| Kaydı nasıl başlatır? | Hasta seçiliyken "Kaydı başlat"; bitince "Durdur ve analiz et"; vazgeçerse "İptal" |
| Analiz ne kadar sürer? | Kısa görüşmede birkaç dakika (ölçümlerde 2–3,5 dk) |
| İletişim önerileri nerede? | "AI epikriz" sekmesinin en altında |
| Hastaya ne verir? | "Hasta özeti" → "Bu raporu PDF indir" |
| COMED'e nasıl gönderir? | "COMED'e aktar ve kartı aç" → COMED'de kontrol → COMED'in "Kaydet ve İmzala"sı |
| Aktarım takıldı? | COMED sekmesi ve eklenti açık mı → "Vazgeç" → "Yeniden aktar" |
| Telefondan kayıt? | Mobil → "Doktor" → e-posta → hasta → bilgilendirme anahtarı → "Kaydı başlat" → bitir → "Analiz et" |
| Eski görüşmeler? | Web doktor panelindeki listede; arama ve tarih aralığı |
| Hesabını kim açar/kapatır? | Hastane yöneticisi ya da OneNotes |
| Şifresini unuttu? | OneNotes şifresi yok; hastane bilgi işlemine (Microsoft/Windows şifresi) |
| Yönetici ne görür? | Kendi hastanesinin doktorlarını, raporlarını, skorlarını; izin varsa sesleri. Maliyet ve başka hastaneler yok. |

## Ek: PDF raporlar (4 Aralık 2026)

Üç rapor PDF olarak indirilebilir; başlıkları: **"AI EPİKRİZ"**, **"HASTA BİLGİLENDİRME ÖZETİ"**, **"YÖNETİM DEĞERLENDİRME RAPORU"**. A4, Türkçe karakter gömülü, başlık altında "OneNotes · otomatik oluşturulmuş rapor". Boş alanlar "belirtilmedi" yazar. Her PDF'in altında yasal uyarı vardır: *"Bu belge OneNotes tarafından yapay zeka desteğiyle otomatik oluşturulmuştur ve hekim onayı olmadan resmi belge yerine geçmez."* ve oluşturma tarih-saati. (4 Aralık'ta marka "OneNotes" olarak düzeltildi; eskiden "Klinik Görüşme Analiz Paneli" yazıyordu.)

**Yönetim raporu PDF'indeki skor tablosu:** Genel, Empati, Netlik, Dinleme, Verimlilik (0–100); ayrıca güvenlik/üslup durumu (TEMİZ / DİKKAT / SORUN), tespitler, verimlilik notu, genel değerlendirme ve risk bayrağı. Bu PDF doktora değil, yalnız yönetici ve admin tarafına açıktır.
