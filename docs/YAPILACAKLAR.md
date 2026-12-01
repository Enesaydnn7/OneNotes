# OneNotes — Yapılacaklar

Tek doğru liste budur; konuşma özetleri değil. Her madde koda bakılarak doğrulanır,
biten madde "Bitti"ye taşınır. Son güncelleme: 1 Aralık 2026 · canlı = test = `main`.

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
- [ ] **Entra'sı olmayan hastaneler: LDAP ile giriş.** Kod 4.1.0'dan beri var (`ldap_auth.py`,
      hastane ayarında giriş yöntemi "Kurumsal (LDAP)"); gerçek bir AD'ye hiç bağlanmadı.
      Hastane IT'si 636'yı `213.250.146.158`'e açınca: önce test ortamında "Bağlantıyı dene",
      sonra doktorla giriş. Giriş ekranında iki yol: Microsoft (Entra) ve Kurumsal (LDAP).
- [ ] **Giriş denemesi kaydı:** `/giris`'te yazılan her e-posta ve sonucu (girdi / kayıtlı değil
      → "hastane yöneticinizle görüşün" / Microsoft'a yönlendirildi / LDAP hatası), zaman, IP.
      Admin panelinde "kim hangi e-postayla girdi, giremedi" listesi.
- [ ] **Şifre alanı hiç çıkmasın:** gmail vb. kayıtsız adres girilince şifre sorulmasın,
      doğrudan "kayıtlı değil" uyarısı. Şimdilik e-posta + şifre ile giriş yok.
- [ ] **Checkbox yok, hepsi anahtar (toggle switch):** doktor, hastane yöneticisi ve admin
      panellerindeki tüm onay kutuları, ses izni ayarındaki gibi anahtar olacak.
- [ ] **Ziyaret Diyalog Veri Seviyesi (S1 / S2 / S3).** Yapay zekâ her görüşmeyi üç seviyeden
      birine ayırsın:
      - S1: yalnız zorunlu alanlar dolu;
      - S2: ortalama, en uygun (optimum);
      - S3: her alanı doldurmaya zorlamadan, konuşmada geçen her şey.
      Seviye, kayıt detayında "Kayıt #30 · Tarih …" satırının yanında yazsın. Yanında (i) bilgi
      balonu olsun; fare üstüne gelince seviyenin ne demek olduğunu anlatsın.
      (Kodda henüz böyle bir sınıflama yok, sıfırdan.)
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
- [ ] **Hastane yöneticisi: canlı "Görüşmede" durumu.** Doktor verimliliği kartı ve görüşme
      satırı, doktor o an görüşmedeyse bunu belli etsin.
      - Kartın alt barı gri ve "çalışıyor" animasyonlu, üstünde "Görüşmede" yazsın.
      - Karta basınca "yükleniyor / görüşmede" ekranı açılsın; devam eden görüşmenin durumu
        görünsün.
      - Durum dinamik olsun: görüşme bitince kendiliğinden normale dönsün.

## Sizde (Enes)
- [ ] Eklentiyi Chrome Web Store'a gönder — `build_artifacts\onenotes-comed-bridge-v4.2.2.zip` (güncel).
- [ ] Mağazadaki eklenti kimliğini ilet (sunucu ayarına yazılacak).
- [ ] Yeni APK'yı (4.2.2) telefonlara kur.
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
- Salı (24 Kasım) listesi: 1, 3, 5, 6, 9–28 (2: hastane ayrımı tarafı).
- Test / canlı ortam ayrımı (comed-test.onenotes.ai, `test` dalı).
- Rol tabanlı tek giriş (`/giris`): Doktor ↔ Hastane Yöneticisi; admin ayrı.
- Yönetici rolünü yalnız admin verir; "Doktor olarak da kullansın"; yönetici düzenle.
- Ses izni üç kademe (hastane → yönetici → doktor).
- Hastane silme; kapanan hesabın açık sekmesi kendiliğinden girişe döner; test sitesine etiket.
- Sistem sorgusu / soygeçmiş / özgeçmiş konuşulmadıysa "Özellik Yok" (11 Kasım'dan beri).
