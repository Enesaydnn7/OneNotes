# OneNotes — Ürün ve Mimari
_Güncellik: 4 Aralık 2026_

Canlı sunucu v4.5.0, mağazadaki eklenti 4.4.2. Eklenti 4.5.0 mağaza incelemesinde (bkz. 00_guncel_durum.md).

## 1. OneNotes tek cümlede

OneNotes doktor–hasta görüşmesini kaydeder, sesi konuşmacıları ayrılmış yazıya çevirir ve bu metinden doktor epikrizi, hasta özeti, yönetici raporu ve COMED muayene formu taslağı üretir. Doktor "COMED'e aktar" deyince taslak, doktorun bilgisayarında açık olan COMED ekranına yazılır.

**Kaydetme ve imza her zaman doktordadır.** OneNotes hiçbir kaydı kendisi kaydetmez, imzalamaz, silmez.

- **COMED:** MLP hastanelerinin hastane bilgi yönetim sistemi (HBYS, Pusula'nın yeni nesil ürünü). Doktor muayene formunu burada doldurur, tetkik ve ilaç ister.
- **Epikriz:** Muayenenin yapılandırılmış tıbbi özeti: şikâyet, öykü, özgeçmiş, muayene, tanı (ICD-10), tedavi, plan, kontrol.
- Ürünün eski adı "Klinot"tu; 10 Kasım 2026'dan beri **OneNotes**.

Tek cümlelik anlatım: "Yapay zekâ görüşmeyi COMED formuna çeviriyor, eklenti bunu doktorun açık COMED oturumu üzerinden birkaç saniyede yazıyor, imzayı doktor atıyor."

## 2. Kim kullanır?

| Kullanıcı | Ne yapar | Nereden girer |
|---|---|---|
| **Doktor** | Görüşmeyi kaydeder, raporu görür, COMED'e aktarır | `comed.onenotes.ai/giris` (web doktor paneli), Chrome eklentisi, mobil uygulama |
| **Hastane yöneticisi** (başhekim, bilgi işlem vb.) | Kendi hastanesinin doktorlarını ekler/kapatır, görüşmeleri ve verimliliği izler | `comed.onenotes.ai/giris` → "Hastane Yönetimi" |
| **Admin** (OneNotes ekibi) | Hastaneleri, lisansları, giriş yöntemlerini, bütün hesapları yönetir | Ayrı giriş: `comed.onenotes.ai/admin/login` |
| **Hasta** (henüz gerçek kullanımda değil) | Kendi randevusunu ve sade sağlık raporunu görür | Yalnız mobil uygulama |

- Roller ikidir: **Doktor** ve **Hastane Yöneticisi**. Bir kişi ikisi birden olabilir; tek girişle girer, üst çubukta **"Görüşmelerim"** ↔ **"Hastane Yönetimi"** sekmeleri arasında geçer.
- **Admin bu rollerden biri değildir.** Girişi, menüsü ve oturumu tamamen ayrıdır; doktor/yönetici panellerinde hiç görünmez.
- Yalnız yönetici olan kişi (doktor değilse) kayıt alamaz; doktor paneline, eklentiye ve mobil uygulamaya giremez.
- "Tıbbi Kayıt Yetkilisi / Doktor Asistanı" rolü ertelendi (yetkileri netleşmedi).

## 3. Bileşenler (özet)

Ayrıntılı ekran anlatımları: web doktor paneli ve hastane paneli → 05; admin paneli → 04; eklenti → 06.

- **Sunucu ("beyin"):** Sesi yazıya çevirtir, analiz ettirir, COMED'e ne yazılacağını planlar (hangi tanı kodu, hangi tahlil/ilaç, aynı şeyin iki kez eklenmemesi). Bütün yapay zekâ çağrıları ve iş kuralları burada.
- **Chrome eklentisi ("kurye"):** Doktorun Chrome'unda, doktorun açık COMED oturumunda çalışır; sunucunun planını COMED'e teslim eder, kendisi karar vermez. Yan panelden kayıt da alınır.
- **Web doktor paneli** (`/giris` → "Görüşmelerim"): COMED iş listesi, kayıt, raporlar, PDF, COMED'e aktarım.
- **Hastane yöneticisi paneli** (`/hastane`): doktorlar, görüşmeler ve verimlilik, canlı "Görüşmede" durumu, etkinlik. Yalnız kendi hastanesi.
- **Admin paneli** (`/admin`): Yönetim Merkezi, Ses kayıtları, Eklenti ayarları, Asistan.
- **Mobil uygulama (Android):** Telefon masanın ortasında, yüz yüze görüşme kaydı. Kayıt 64 kbps mono; 15–30 dakikalık görüşmeler desteklenir; bağlantı koparsa kayıt telefonda korunur ve yeniden gönderilir. Dağıtılan son APK **4.4.0**, telefonlara elle kuruluyor (Play Store yok). iPhone sürümü ve iPhone'da Microsoft girişi yok (yapılacaklarda).
- **Hasta tarafı:** Mobil uygulamada "Hasta" rolü (T.C. kimlik ya da hasta no + doğum tarihi + SMS kodu). Hasta yalnız kendi randevularını ve sade raporunu görür; oturum hastaneye bağlıdır. **SMS sağlayıcısı bağlı değil, giriş sabit bir test koduyla çalışıyor; bu yüzden gerçek hastaya açılmadı.** Müşteriye "hazır ürün" diye anlatılmamalı.
- **Tanıtım sitesi** `onenotes.ai`: statik site, "Giriş yap" düğmesi `comed.onenotes.ai/giris`'e gider. Demo talep formu vardır; talepler admin panelinde Etkinlik'e "Demo talebi" olarak düşer. Tarayıcı Türkçeyse Türkçe, değilse İngilizce açılır.

## 4. Uçtan uca akış

1. **İş listesi.** Doktor COMED'e girer. Eklenti COMED iş listesini okuyup OneNotes'a eşitler (hasta adı, hasta no, protokol, ziyaret). Hastaneden ayrıca veri gönderimi gerekmez.
2. **Kayıt.** Eklenti yan panelinden, web panelinden ya da telefondan; kayıt iş listesindeki hastaya bağlanır.
3. **Sesten yazıya.** Ses OneNotes sunucusuna yüklenir; sunucu konuşmacıları ayrılmış Türkçe metin alır.
4. **Rol tespiti.** Yapay zekâ hangi konuşmacının doktor, hangisinin hasta olduğunu anlamdan bulur; sözcükleri değiştirmez. Başarısız olursa konuşma sırası kullanılır, metin kaybolmaz.
5. **Analiz.** Aynı metinden paralel olarak: doktor epikrizi ve iletişim koçluğu, sade dilli hasta özeti, yönetici raporu (üslup/güvenlik, doktor skoru, verimlilik, risk), COMED taslağı ve veri seviyesi (S1/S2/S3). **Altın kural: yalnız görüşmede geçen yazılır, uydurulmaz.** Ayar "sıcaklık 0"dır; aynı görüşme mümkün olduğunca aynı sonucu verir.
6. **Kayıt.** Sonuç veritabanına yazılır; ses yalnız hastanenin "ses saklansın" ayarı açıksa saklanır.
7. **COMED'e aktarım.** Doktor "COMED'e aktar"a basar; sunucu adımları planlar, eklenti bunları doktorun **kendi açık COMED oturumunda**, COMED'in kendi işlemleriyle yürütür (ayrıntı: 06). Kart kendiliğinden yenilenir, balon ne eklendiğini satır satır yazar, gölge fare yazılanları gösterir.
8. **Kontrol ve imza.** Doktor COMED'de kontrol eder, gerekirse düzeltir, "Kaydet ve İmzala"ya kendisi basar.

Süre: kayıt bittikten sonra 3–4 dakikalık bir görüşmenin raporu yaklaşık 2–3 dakikada hazır; COMED'e aktarım birkaç saniye (ayrıntı: 07).

### Hasta güvenliği kuralları (özet)
- Emin olunmayan istem, tanı ya da ilaç eklenmez, doktora bırakılır; doktorun söylemediği nitelik seçilmez ("Parol" denince "Parol Cold" seçilmez).
- COMED radyoloji için önce tanı ister; tanı yoksa radyoloji atlanır ve nedeni gösterilir.
- Varsayılan değerle doldurulan ya da yapay zekânın çıkardığı alanlar doktora açıkça işaretlenir ("AI doldurdu, kontrol edin").
- Ayrıntılar ve COMED'e yazılan/yazılmayan alanlar: 06.

## 5. Yapay zekâ servisleri (iç bilgi)

Servis adları, token ve maliyet **doktora ve hastane yöneticisine gösterilmez**; yalnız admin panelinde görünür. Müşteriye varsayılan ifade: "Ses ve metin, sunucumuz üzerinden yapay zekâ hizmetleriyle işlenir." KVKK sözleşmesi için alt işleyenlerin adı gerekirse Enes'e sorulmalı (bkz. 02).

| Adım | Servis / model | Ne gider |
|---|---|---|
| Sesten yazıya (konuşmacı ayrımlı, Türkçe) | OpenAI `gpt-4o-transcribe-diarize` | Ses dosyası |
| Yedek döküm (ana model boş dönerse) | OpenAI `gpt-transcribe` | Ses dosyası |
| Doktor/hasta rol tespiti | Google Gemini 2.5 Flash | Görüşme metni |
| Raporlar, COMED taslağı, veri seviyesi | Google Gemini 2.5 Flash (paralel çağrılar) | Görüşme metni |

- Bu servisleri **yalnız OneNotes sunucusu** çağırır. Eklenti, web paneli ve mobil uygulama bu servislere hiç bağlanmaz; anahtarlar yalnız sunucuda. Hastane ağından yalnız OneNotes adreslerine giden HTTPS trafiği görünür.
- Bilinen zayıflık: ses tanıma bazı tıbbi terimleri yanlış duyabiliyor ("Hipertansiyon" → "Fertilasyon", "Amlodipin" → "Ampliopedin"); düzeltme adımı yapılacaklarda.
- Model riski: Gemini 2.5 Flash 3 Aralık'ta Google'ın fiyat sayfasında listelenmiyordu; şu an çalışıyor, emeklilik tarihi kontrol edilecek (doğrulanmalı).
- ElevenLabs gibi başka bir ses servisi kullanılmıyor. GPU gerekmez; ağır iş yapay zekâ servislerinde.

## 6. Barındırma

| Parça | Ne |
|---|---|
| Sunucu | **Huawei Cloud, İstanbul bölgesi** (Türkiye). Tek sunucu: 4 işlemci, 7,4 GB bellek, ~197 GB disk. 11 Kasım'dan beri burada (eskiden geçici olarak Render kullanılıyordu, bırakıldı). |
| Uygulama | Python / FastAPI, Docker kapsayıcısında |
| Veritabanı | PostgreSQL 16, ayrı kapsayıcıda, dışarıya kapalı. Kayıtlar, raporlar ve sesler burada. Her gece yedek alınır (bkz. 02). |
| Kapı | nginx: isteği adrese göre tanıtım sitesine, canlıya ya da teste yollar; tanımadığı adresi reddeder |
| Kalkan / DNS | **Cloudflare** (DNS, saldırı süzme, robot doğrulaması Turnstile). Sunucu yalnız Cloudflare'den gelen web trafiğini kabul eder. |
| Saat | Türkiye saati (2 Aralık'tan beri; önceki kayıtların saatleri bir kez düzeltildi) |

- Dışarıya yalnız web kapısı açık (80 → 443'e yönlenir). Uygulama ve veritabanı yalnız sunucu içinden erişilir.
- Bant genişliği 22 Kasım'da 1'den 50 Mbit/s'e çıkarıldı (bkz. 07).
- MLP bilgi işlem 3 Aralık'ta hastane iç ağlarından `onenotes.ai`, `comed.onenotes.ai` ve `comed-test.onenotes.ai` adreslerine HTTPS erişimini açtı. Yeni bir hastanede web filtresi bu alan adlarını engelleyebilir; bilgi işlemden izin istenmeli.

## 7. Canlı ve test ortamı

| | **Canlı** | **Test** |
|---|---|---|
| Adres | `https://comed.onenotes.ai` | `https://comed-test.onenotes.ai` |
| Kod dalı | `main` | `test` |
| Veritabanı | Kendi veritabanı | Ayrı veritabanı (canlının kopyasıyla dolduruldu) |
| Eklenti | Mağazadaki "OneNotes" | "OneNotes TEST" (ekip içi) |
| İşaret | — | Her sayfada turuncu **"TEST ORTAMI"** etiketi |

- İkisi aynı sunucuda, ayrı Docker kutularında; uygulamaları, veritabanları ve oturum anahtarları ayrı. MLP bilgi işleminin denetçisi bu ayrılığı doğruladı. Test kutusu sınırlı (1 işlemci, 1,5 GB), canlıyı yormaz.
- Microsoft girişi ve robot doğrulaması anahtarları iki ortamda ortak (not olarak duruyor).
- Bugün canlıdaki verinin tamamı test verisidir (test COMED'leri, test doktorları, ekibin kayıtları). Gerçek hasta verisi gelince canlıdan teste kopyalama durdurulacak.
- Hastaneye özgü denemeler (ör. LDAP) önce test ortamında yapılır, başarılıysa aynı ayarlar canlıda yapılır.
- OneNotes şu an COMED'in test/geliştirme ortamlarıyla (ör. dev COMED, Göztepe test) çalışıyor. Bir hastanenin gerçek (üretim) COMED'ine bağlanma durumu: Enes'e sorulmalı.

## 8. Yayın akışı

1. Değişiklik GitHub'daki özel depoda yapılır.
2. `test` dalına gönderilir; test sitesi kendiliğinden güncellenir; her rol için gerçek ekranda denenir.
3. Sorun yoksa `main` dalına gönderilir; canlı güncellenir, sürüm etiketi konur. Yayında 1–2 dakikalık kesinti olabiliyor (kesintisiz yayın yapılacaklarda).
4. Eklenti: yeni paket Chrome Web Store'a incelemeye gönderilir (genelde birkaç saat – 3 gün; yeni izin isteniyorsa daha uzun). "Otomatik yayınla" kapalıysa onaydan sonra "Yayınla"ya basılana kadar bekler. Yayınlanınca doktorların eklentisi kendiliğinden güncellenir. İnceleme sürerken yeni paket göndermek incelemeyi sıfırlar.
5. Mobil: yeni APK üretilip telefonlara kurulur.

**Sunucu ile eklenti ayrı güncellenir.** Web paneli sunucuyla hemen yenilenir; eklentinin yenisi ancak mağazadan ulaşır. Bu yüzden bazı yenilikler mağaza sürümü çıkana kadar doktorlarda görünmez.

**Yayın kuralı:** yenilikler önce test ortamında denenir, sonra canlıya alınır. (İlk PoC süresince canlıya hiç dokunulmadı; PoC bitti.)

## 9. Sürümleme

- Biçim `vX.Y.Z`; sunucu, eklenti ve mobil aynı numarayla çıkar. Yalnız sunucuyu ilgilendiren küçük düzeltmeler numara değiştirmeden "sunucu düzeltmesi" olarak yayınlanabilir.
- Güncel: canlı sunucu **v4.5.0**, mağazadaki eklenti **4.4.2**, eklenti **4.5.0** mağaza incelemesinde, son APK **4.4.0**.
- Sürüm geçmişinin kısa özeti: 08_sss_ve_kararlar.md, "Sürüm zaman çizelgesi".

## 10. Bilinen açık işler (ürün)

Tam liste 00'da. Ürünle ilgili başlıcaları:
- Hastaneye birden çok e-posta alan adı / Microsoft kiracısı (şu an hastane başına tek).
- Ses tanımada tıbbi terim düzeltme; "bir hafta sonra" gibi kontrol tarihinin tarihe çevrilmesi.
- COMED istem katalog eşleştirmesinin iyileştirilmesi (ölçüm ve plan: 00 ve 06).
- Sunucu tarafında oturum iptali (bkz. 02).
- İngilizce sürüm, iPhone uygulaması ve iPhone'da Microsoft girişi.

## Ek ayrıntılar (4 Aralık 2026)

### Hangi ses biçimleri yüklenebilir?
Sunucu şu biçimleri kabul eder: **WebM, MP3, WAV, M4A, OGG, FLAC** (MP4/MPEG/MPGA dahil). Tarayıcı kaydı genelde WebM, mobil kayıt M4A'dır; ikisi de desteklenir. Tanınmayan biçimde "Desteklenmeyen ses biçimi. Lütfen WebM, MP3, WAV, M4A, OGG veya FLAC kullanın." denir. Ses dönüştürülmeden, geldiği gibi yapay zekâ ses servisine iletilir.

### Analiz: tek görüşmeden beş paralel yapay zekâ çağrısı
Rol tespiti bittikten sonra aynı görüşme metninden **beş yapay zekâ çağrısı aynı anda (paralel)** yapılır: (1) hasta özeti, (2) doktor epikrizi + iletişim koçluğu, (3) yönetici raporu, (4) COMED taslağı, (5) veri seviyesi (gizlilik sınıfı). Hepsi "sıcaklık 0" ile çalışır; biri hata verse bile diğerleri tamamlanır, analiz bütünüyle çökmez.

### Tanıtım sitesi (onenotes.ai) — güncel hâli
Koyu, kısa videolu, rakiplerden (Tandem/Abridge tarzı) esinlenen bir açılış; "Giriş yap" → /giris. Sloganı yaklaşık **"Ekrana değil, hastanıza bakın."** ve üç kart: **dinler / notu hazırlar / COMED'e aktarır.** Metinde uydurma müşteri adı, istatistik, referans ya da sertifika **yoktur** — bilerek, her şey ürünün kendi gerçeğine dayanır. Dil dosyalarından pratikte yalnız Türkçe ve İngilizce doludur. (Site yenilenmesi sürüyor; ayrıntılar doğrulanmalı.)
