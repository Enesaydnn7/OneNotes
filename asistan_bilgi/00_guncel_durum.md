# Güncel durum ve kesin bilgiler (5 Aralık 2026)
_Güncellik: 5 Aralık 2026_

Bu belge ürün sahibiyle geliştirici arasında 4 Aralık 2026'ya kadar netleşen son durumu
yazar. Başka bir belgeyle çelişirse **bu belge geçerlidir**.

## Sürümler ve ortamlar

- **Canlı** (comed.onenotes.ai): sunucu **v4.6.0** (5 Aralık). Hastaneler ve doktorlar bunu kullanır.
- **Eklenti 4.6.0** (yeni yan panel, "Formu doldur", COMED form düzeninde rapor, hız düğmesi) önce **TEST paketiyle** deneniyor; mağazada hâlâ 4.5.0.
- **Chrome Web Store'daki eklenti: 4.5.0** (mağazada yayında; doktorlar kullanıyor — 5 Aralık'ta sunucu kayıtlarıyla teyit edildi). Bir önceki sürüm 4.4.2'ydi.
- **Test ortamı** (comed-test.onenotes.ai): her sayfada turuncu "TEST ORTAMI" etiketi vardır.
  Yeni işler önce burada denenir, sonra canlıya alınır. Test ortamının verisi canlının bir
  kopyasıdır (bugün hepsi test verisi: dev COMED, test doktorları, ekibin kendi kayıtları).
- **Test eklentisi** ayrı bir pakettir ("OneNotes TEST", test ortamına bağlanır). Mağaza
  eklentisiyle aynı anda aynı COMED'de çalıştırılmaz; denerken biri kapatılır.
- **Eklenti 4.5.0 yayında** (Chrome Web Store). Doktorun eklentisi her bağlantıda sürümünü bildirir;
  hangi doktorun hangi sürümde olduğu admin panelinde **"Eklenti ayarları"**nda görünür. Mağaza incelemesi genelde birkaç gün
  sürer, kesin tarih verilmez. Sunucu tarafında ek bir şey gerekmez. Getirdikleri:
  - **Gölge fare** önce formu gösterir (eskisi gibi), sonra doldurulan istem ekranlarını tek
    tek açıp satır satır gösterir (**Tetkik İstem**, **Hizmet İstem**, **İlaç İstem**), ekranı
    "Geri" ile kapatır, en sonda **"Kaydet ve İmzala"** düğmesini gösterir. Gölge fare
    kendisi hiçbir şeyi kaydetmez ya da imzalamaz; yalnız gösterir.
  - **Hız ayarı** (Yavaş / Normal / Hızlı) artık gerçekten çalışır: Normal bugünkü hız,
    Yavaş yaklaşık 1,8 kat uzun, Hızlı yaklaşık yarı süre.
  - **Yan panelde raporun tamamı:** "Rapor" düğmesiyle AI epikriz, güçlü yönler, iletişim
    önerileri, hasta özeti, COMED taslağı (yazıldı / yazılamadı durumlarıyla) ve görüşme metni
    alt alta görünür; üstteki kısayollarla bölümler arasında atlanır.

## PoC durumu

- İlk hastane PoC'si tamamlandı (4 Aralık itibarıyla). PoC süresince uygulanan "canlıya
  dokunma" kuralı kalktı; yenilikler yine **önce test ortamında denenir, sonra canlıya alınır.**
- Müşteriye hazır olmayan bir özellik için kesin tarih verilmez.

## Netleşmiş kararlar

- **Admin paneli her zaman ayrıdır:** kendi girişi (/admin/login), kendi menüsü. Doktor ve
  hastane yöneticisi tek girişten (/giris) girer; admin bu rollerle karışmaz.
- **Roller:** Doktor ve Hastane Yöneticisi. Bir doktor aynı zamanda hastane yöneticisi
  yapılabilir ("Yönetici yap"); o zaman panelin üstünde "Görüşmelerim ↔ Hastane Yönetimi"
  sekmeleri çıkar.
- **Hastane yöneticisi** kendi hastanesinin tüm doktorlarını, etkinliğini ve görüşmelerini
  (rapor, AI epikriz, izin varsa ses) görür. Başka hastaneyi göremez. Lisans, koltuk, kota ve
  COMED adresini yalnız admin değiştirir.
- **Maliyet bilgisi yalnız admin panelinde:** yapay zekâ servis adı, token sayısı ve dolar
  tutarı doktora ve hastane yöneticisine gösterilmez.
- **Doktor her zaman kendisi imzalar.** OneNotes COMED'e taslak yazar; COMED'de imzalamaz,
  silmez. Gölge fare yalnız gösterir.
- **Doktor kuyrukta beklemez:** "sıradasınız" gibi bir ekran yok; kapasite kuyruk
  oluşmayacak şekilde ayarlanır.
- **Doktor/yönetici OneNotes şifresiyle giremez** (1 Aralık'tan beri): giriş kurum hesabıyla
  (Microsoft Entra; LDAP hazır ama beklemede). Yalnız admin girişi kullanıcı adı/şifreyle.

## Kurumsal giriş: Microsoft ve LDAP (3 Aralık)

- **Microsoft (Entra) canlıda çalışıyor.** Hastanenin bilgi işlemi bir kez "yönetici onayı"
  bağlantısına tıklar; doktorlar kurum e-postasıyla girer. Onay Microsoft kiracısı başınadır:
  aynı kiracıyı kullanan hastaneler için bir kez yeter.
- **LDAP / Active Directory 3 Aralık'ta beklemeye alındı;** öncelik Entra. Yazılım hazır
  (v4.4.0), ama gerçek bir hastane dizinine karşı henüz denenmedi.
- LDAP için sunucumuzun hastanenin dizin sunucusuna **LDAPS (port 636)** ile ulaşabilmesi
  gerekir. MLP bilgi işlem 3 Aralık'ta hastane ağlarından OneNotes sitelerine **HTTPS (443)**
  erişimini açtı; **636 bu işin kapsamında değildi**, LDAP isteniyorsa ayrıca talep edilmeli.
- Müşteri "LDAP olur mu?" derse: "Evet, destekliyoruz; bunun için bilgi işleminizin
  sunucumuza dizine güvenli (LDAPS) erişim vermesi gerekir. Microsoft Entra kullanıyorsanız
  daha hızlı yol, bilgi işleminizin tek bir onay vermesidir."

## Maliyet (3 Aralık ölçümü)

- Yaklaşık 3 dakikalık bir görüşme: sesten yazıya ≈ 0,06 $, yapay zekâ analizi ≈ 0,015 $,
  **toplam ≈ 0,08 $ / görüşme.** Ses kısmı maliyetin büyük kısmıdır.
- Analiz modeli (Gemini 2.5 Flash) Google'ın fiyat sayfasında artık görünmüyor; emeklilik
  tarihi kontrol edilecek (geliştirme ekibinde).
- **Bu Asistan'ın maliyeti:** Claude Opus 5.5. Bilgi bankası her soruda modele gider; bir
  saat içindeki ilk soru bilgi bankasını önbelleğe yazdığı için yaklaşık 0,5–0,9 $, aynı saat
  içindeki sonraki sorular birkaç sent tutar. Toplam, Asistan sayfasının solundaki "Asistan
  maliyeti" kutusunda; her cevabın tutarı cevabın altında yazar.

## COMED istem kataloğu çalışması (3 Aralık)

- Dev COMED'in (dev arge, test ortamı) istem katalogları çıkarıldı: Hizmet 16.308,
  Laboratuvar 1.551, Radyoloji 1.612, İlaç 22.676 kalem (9.148'i "Temel ilaç").
- Doktorun söylediği ad katalogdaki adla nadiren birebir aynı (ses hatası, günlük dil,
  birden çok benzer kalem, hastaneye özgü katalog).
- Bugünkü eşleştirme 74 deneme vakasında: 28 doğru eklendi, 9'unda doğru şekilde eklenmeyip
  soruldu, 36 kaçırıldı, 1 yanlış eklendi. Örnekler: "Allergodil" göz damlası/burun spreyi
  karışabiliyor; "Coraspin", "Nexium", "Lansor", "Dikloron" eklenemiyor; radyoloji adları
  ("US. Tiroid", "MR, beyin, kontrastsız") doktorun söyleyişiyle eşleşmiyor.
- Planlanan yöntem: önce akıllı aday bulma (yazım hatasına dayanıklı + eşanlam + etken madde),
  sonra yapay zekâ yalnız bu listeden seçer, emin değilse doktora sorar. İlk denemede doğru
  kalem ilk 10 aday içinde 69/74. **Henüz canlıda değil.** Müşteriye: "İstemlerde eşleşmeyen
  kalemi uydurmuyoruz; ya doğru kalemi ekliyoruz ya da doktora bırakıyoruz. Eşleştirme oranını
  artıran yeni yöntem üzerinde çalışıyoruz."

## Açık işler (4 Aralık)

**Geliştirme ekibi**
- Eklentide küçük iyileştirmeler bir sonraki sürüme (ör. kayıt sırasında internet giderse Türkçe "bağlantı yok" mesajı).
- İstem katalog eşleştirmesinin iyileştirilmesi (yukarıda).
- Sesten yazıda tıbbi terim hataları (ör. "Hipertansiyon" → "Fertilasyon", "Amlodipin" →
  "Ampliopedin") ve COMED'de kontrol tarihinin boş kalması.
- Bir hastaneye birden çok e-posta alan adı (ör. @mlpcare.com ve @medicalpark.com.tr).
- Çıkış yapınca oturumun sunucuda da hemen geçersiz olması (denetçinin açık maddesi).
- Admin girişine IP izni (Cloudflare üzerinden).
- Hastanelerle paylaşılabilir API dökümü.
- Doktora giden ses-yazı yanıtından maliyet bilgisinin tamamen çıkarılması.
- Daha sonra: ICD-10 eşlemesinin güçlendirilmesi, kesintisiz güncelleme, iPhone'da Microsoft
  girişi, İngilizce sürüm.

**Enes (ürün sahibi)**
- Eklenti 4.5.0 mağazada yayında (tamamlandı).
- MLPCare Medikal alan adının tam hâli; eklentinin mağazadaki yeni adı ("MLPCARE" geçmeyecek).
- Gölge fare tanıtım videosu.

**Başkaları**
- Denetçinin (Gürkan Bey tarafı) tarayıcıdan kabul testleri.

**Kapanan:** COMED ekibinin "OkuyanDoktorId" hatası 1 Aralık'ta COMED tarafında düzeltildi.

## Kime sorulur

- **Enes Aydın (ürün sahibi):** fiyat, sözleşme, KVKK alt işleyen soruları, yeni hastane
  açılışı kararları, tarih isteyen her soru, bu belgelerde olmayan her şey.
- Asistan yalnız anlatır; panelde işlem yapmaz. Şifre, anahtar ve sunucu erişimi bilgisi
  bilgi bankasında yoktur.

## Bu Asistan

- Admin panelinde üst menüde **"Asistan"**. Solda sohbet geçmişi ve maliyet kutusu, üstte
  açık sohbet sekmeleri. Sohbetler adminler arasında ortaktır.
- Claude API anahtarı **Asistan › Ayarlar**'dan girilir (ya da sunucu ayarlarında tanımlıdır);
  ekranda yalnız son 4 hanesi görünür.
- Cevabın altındaki 👍 / 👎 ekibe hangi cevapların iyileştirilmesi gerektiğini gösterir.
- Yazma kutusunun altında **model seçici** var: **Opus 5.5** (en iyi cevap, varsayılan) ya da
  **Sonnet 5.5** (daha hızlı, yaklaşık yarı fiyat; saatin ilk sorusu ~0,4 $). Kritik müşteri
  sorularında Opus önerilir.
- Admin sayfalarının sağ altındaki yuvarlak düğme (baloncuk) Asistan'ı küçük bir pencerede açar.

## 5 Aralık 2026 değişiklikleri

- **Yan panel (eklenti 4.6.0, test aşamasında):** "COMED'e aktar" düğmesinin adı artık **"Formu doldur"**
  ("Yeniden aktar" → "Formu yeniden doldur"). Rapor, COMED muayene formunun düzeninde 11 başlıkla
  gösterilir: Yakınması (Şikayeti, Başlangıç tarihi, Öyküsü), Fizik muayene bulguları, Tanılar,
  Özgeçmiş, Soygeçmiş, Sistem sorgulama, Ağrı, Düşme riski, Tedavi, Kontrol, İstemler. Her alanın
  yanında durum rozeti: Yazıldı / Kartta vardı / AI (kontrol edin) / Doktor girmeli / Yazılamadı.
  Üst çubukta gölge fare hız düğmesi: kaplumbağa = normal, tıklayınca tavşan = hızlı; doldurma
  sürerken basılırsa da hız hemen değişir.
- **Admin paneli:** yeni hastanede lisans bitişi varsayılan 1 ay. Kullanım hakları ekranında koltuk ve
  aylık görüşme hakkı ayrı bloklarda.
- **Gizlilik:** doktor, eklenti ve mobil hiçbir yerde yapay zekâ servisinin adını görmez (analiz
  yanıtındaki servis adı alanı kaldırıldı; hata mesajları süzülür). Hastane ağı OpenAI/Google'ı
  engellese de sistem çalışır; yapay zekâ çağrılarını yalnız sunucu yapar.
- **Mobil:** Android yedeklemesi kapalı; gönderilemeyip telefonda bekleyen ses kayıtları Google
  yedeğine ya da yeni telefona gitmez (kayıt telefonda durur, "Tekrar dene" ile gönderilir).
- **Bu Asistan:** son yayın kayıtlarını (CHANGELOG) kendiliğinden okur; bilgi bankası tarihi
  Asistan › Ayarlar'daki "Kontrol noktası"nda görünür.
- **Eklenti güncelleme rozeti (4.6.0 ile):** eklenti güncellenince Chrome'daki OneNotes simgesinde yeşil
  "NEW" rozeti çıkar; fare üstüne gelince yenilikler yazar. Doktor paneli açınca rozet kalkar, panelin
  üstünde bir kez "Yenilikler" kartı görünür.
- **Çıkış her yerde (sunucu canlıda, eklenti tarafı 4.6.0 ile):** doktor web panelinden ya da eklentiden
  çıkınca bütün oturumları sunucuda kapanır (panel + eklenti + mobil). Eklenti COMED oturumunu sürekli
  yoklar: COMED'den çıkış, COMED sekmesinin kapanması ya da oturumun düşmesi (boş sayfa) ~1,5 dakikada
  eklentiyi ve doktor panelini kapatır; COMED'de başka doktor açılırsa eski doktorun oturumu hemen kapanır.
  Kayıt sürerken beklenir. COMED hiç açılmadıysa (yalnız panel) dokunulmaz.
- **Panel kapanınca oturum düşer (5 Aralık akşam, canlı):** doktor/yönetici paneli kapatılınca oturum
  ~5 sn'de (en geç 45 sn) sunucuda kapanır; paneli yeniden açan tekrar giriş yapar (Microsoft açıksa tek tık).
  Tarayıcı kapanınca çerez silinir. "Beni hatırla" artık oturumu uzatmaz. Eski eklenti (4.5.0) COMED açıkken
  oturumu canlı tutar; 4.6.0'da panel kapanıp COMED de açık değilse eklenti çıkar.
- **Kayıt silme (5 Aralık akşam):** doktor yanlış/tekrar alınan görüşmeyi doktor panelinde (canlı) ve yan
  panelde (4.6.0) "Sil" ile siler; onay sorulur, geri alınamaz. Yalnız kendi kaydı; aktarım sürerken olmaz.
  Hak iade edilmez. Hastane yöneticisi ve admin etkinlik listesinde "Kayıt silindi" satırını görür.
- **Balon günlüğü doktora özel (4.6.0):** COMED'deki OneNotes balonunun işlem günlüğü yalnız o an COMED'de ve
  eklentide açık doktorun son 12 saatlik işlemlerini gösterir; çıkışta ya da doktor değişince silinir.
  Başka doktorun hasta adları asla görünmez.
