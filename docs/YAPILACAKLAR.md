# OneNotes — Yapılacaklar

Tek doğru liste budur; konuşma özetleri değil. Her madde koda bakılarak doğrulanır,
biten madde "Bitti"ye taşınır. Son güncelleme: 2 Aralık 2026 · canlı = test = `main`.

## Bizde (geliştirme)
- [ ] **Hastaneye birden fazla e-posta alan adı** (ör. @mlpcare.com + @medicalpark.com.tr).
      Şu an hastane başına tek `sso_domain` var.
- [ ] **Oturum iptali:** çıkışta giriş kartı (token) sunucuda da geçersiz olsun. Şu an çıkış
      yalnız çerezi siler; hesap kapatma/silme/şifre sıfırlama tokenları zaten anında düşürüyor.
      (Gürkan Bey'in denetçisinin açık kabul maddesi.)
- [ ] **Yönetim Merkezi girişine IP izni** (Cloudflare ile). Robot doğrulaması zaten var.
- [ ] **API dökümü** (`/docs` güvenlik için kapalı; ayrı, paylaşılabilir bir döküm).
- [ ] **COMED aktarım eksikleri** (1 Aralık, kayıt #29 kontrolü):
      - Ses yanlış duyuyor: "Hipertansiyon" → "Fertilasyon", "Amlodipin" → "Ampliopedin",
        "işitme cihazı" → "işletme cihazı". Bunlar özgeçmiş listesine girmeyip öyküye
        yanlış adla düşüyor. Tıbbi terim düzeltme adımı gerekli.
      - Kontrol tarihi boş kalıyor ("bir hafta sonra kontrol" → tarih hesaplanmalı).
      - Apendektomi COMED ameliyat listesinde eşleşmedi, öyküye gitti; nedenine bakılacak.
      - Bu kayıt (#29) canlıda Enes Aydın hesabına "deneme1 ses kaydı" adıyla kopyalandı (#30);
        yukarıdakiler bunun üzerinden denenecek.
- [ ] **LDAP: ilk gerçek AD denemesi.** Kod ve test ortamı hazır (v4.4.0, `docs/LDAP_POC.md`).
      Hastane IT'si 636'yı `213.250.146.158`'e açınca: test ortamında "Bağlantıyı dene" ve
      "Kullanıcıyla dene", sonra doktorla giriş. AD'ye özgü biçim (UPN / HASTANE\kullanıcı) ilk
      kez gerçek AD'de görülecek.
- [ ] **Admin paneline tanıtım sohbet botu.** Admin paneli, sistem ve ürün tanıtımı için asistan.
      - **Kimin için:** Yeni bir çalışana admin panelinde tüm yetki verilecek. Bu kişi repoyu
        görmeyecek ama sistemi anlaması gerekiyor. Tanıtım için hastanelere de bu kişi gidecek,
        orada sorulan sorulara cevap verebilmeli.
      - **Ne bilecek:** Paneldeki her işin nasıl yapıldığını adım adım. Örnek: Entra ile yeni
        hastane ekleme; hastane IT'sine gönderilen onay linki nasıl alınır, kime gider.
        Değişebilecek ayarlar ve ne işe yaradıkları.
      - **Nasıl çalışacak:** API ile, bizim bilgi birikimimize (memory/notlar) bağlı. Kod ve
        sırlar asla verilmeyecek.
      - **Karar verilecek:**
        1. Bot yalnız anlatsın mı, yoksa panelde iş de yapsın mı (ör. hastane eklesin mi)?
        2. Bunun için yeni sistem parçaları gerekir mi?
      Önce mimarisi çıkarılacak.

## Sizde (Enes)
- [ ] Eklentiyi Chrome Web Store'a gönder — `build_artifacts\onenotes-comed-bridge-v4.4.0.zip`
      (4.3.1'in üstüne yalnız LDAP'ta "Hastane şifreniz" yazısı; acelesi yok, 4.3.1 de LDAP'la girer).
- [ ] Mağazadaki eklenti kimliğini ilet (sunucu ayarına yazılacak).
- [ ] Yeni APK'yı (4.4.0, `build_artifacts\OneNotes-v4.4.0.apk`) telefonlara kur — mobilden "Görüşmede" ve LDAP yazısı.
- [ ] MLPCare Medikal alan adının tam hâli.
- [ ] Eklentinin yeni mağaza adı ("MLPCARE" geçmeyecek).
- [ ] Tanıtım sitesinde kaldırılacak "OneNotes public" yazısının yeri (sitede bulunamadı).
- [ ] COMED ekibine: hizmet isteminde `Invalid column name 'OkuyanDoktorId'` (COMED tarafı).
- [ ] Cursor gölgesi (shadow) videosunu çekip gönder.

## Başkalarında
- [ ] Gürkan Bey'in denetçisi: test hesaplarıyla tarayıcı kabul testleri (sonuç gelince bakılır).

## Ertelendi
- Doktor asistanı / tıbbi kayıt yetkilisi rolü (rol altyapısı hazır: `roller.ROLLER`).

## İyileştirme (acil değil)
- Tanı kodları: Amerikan tipi (ICD-10-CM) kodları WHO/Türkiye ICD-10'una daha iyi eşlemek.
  Bugün: COMED kataloğunda tam eşleşme, yoksa bir üst kod, yoksa "doktora bırakıldı".
- Güvenlik: DNSSEC; CSP'den `unsafe-inline`; /health'te sürüm; DB şifresi değişimi;
  eklenti anahtarı ömrü; aktarım kilidine süre.
- Altyapı: yayında 1–2 dk kesinti (sıfır kesintili yayın); yapay zekâ havuzu (8 eş zamanlı iş).
- Ürün: iPhone'da Microsoft girişi; İngilizce sürüm.

## Bitti (son dönem)
- 2 Aralık (v4.4.0): kurumsal giriş (LDAP / Active Directory) Microsoft'un yanında ikinci yol;
  test ortamında gerçek LDAPS dizinle uçtan uca ve güvenlik denemesi (`docs/LDAP_POC.md`).
- 2 Aralık (v4.3.1): saatler Türkiye saatinde (eski kayıtlar +3 saat düzeltildi); admin'de alan adı
  yazılınca Microsoft kiracısı ve onay bağlantısı anında; mobil uygulama da "Görüşmede" gönderiyor.
- 1 Aralık (v4.3.0): şifre alanı kalktı (yalnız kurum hesabı); admin "Giriş denemeleri"; kalan
  onay kutuları anahtar oldu; Ziyaret Diyalog Veri Seviyesi S1/S2/S3; hastane yöneticisinde
  canlı "Görüşmede / Analiz ediliyor / Rapor hazır".
- Salı (24 Kasım) listesi: 1, 3, 5, 6, 9–28 (2: hastane ayrımı tarafı).
- Test / canlı ortam ayrımı (comed-test.onenotes.ai, `test` dalı).
- Rol tabanlı tek giriş (`/giris`): Doktor ↔ Hastane Yöneticisi; admin ayrı.
- Yönetici rolünü yalnız admin verir; "Doktor olarak da kullansın"; yönetici düzenle.
- Ses izni üç kademe (hastane → yönetici → doktor).
- Hastane silme; kapanan hesabın açık sekmesi kendiliğinden girişe döner; test sitesine etiket.
- Sistem sorgusu / soygeçmiş / özgeçmiş konuşulmadıysa "Özellik Yok" (11 Kasım'dan beri).
