# COMED Entegrasyonu ve Chrome Eklentisi
_Güncellik: 4 Aralık 2026_

PoC'de COMED aktarımını anlatan, gösteren ya da sorun çözen ekip arkadaşı için. Kod bilgisi gerekmez. Ekran yazıları tırnak içinde.

## 1. COMED ve bağlantının mantığı

### 1.1 COMED
COMED, MLP hastanelerinin **hastane bilgi sistemidir (HBYS)**; Pusula'nın yeni nesil ürünü. Doktor hastayı **İş Listesi**nden açar ("Göreve Git"), **hasta tıbbi kartında** muayene formunu doldurur, ayrı ekranlardan tetkik, hizmet ve ilaç ister, en sonda **"Kaydet ve İmzala"** ile kapatır. Her hastanenin kendi COMED adresi vardır (MLP'de genelde `….comed.mlpcare.com`). Test için kullanılan COMED ortamları da vardır ("dev COMED" gibi); oradaki hasta ve doktorlar test kayıtlarıdır.

### 1.2 Aktarım nasıl çalışır (v4 "API yöntemi", 12 Kasım'dan beri)
1. Doktor kendi bilgisayarında COMED'e **kendi kullanıcısıyla** girer.
2. Chrome'daki OneNotes eklentisi doktorun açık COMED sayfasının içinde çalışır.
3. Doktor "COMED'e aktar"a basınca OneNotes sunucusu adımları **planlar** ("önce şu tanıyı ekle, sonra muayene formunu kaydet, sonra şu tahlili iste…").
4. Eklenti bu adımları, **COMED ekranının kendisinin de kullandığı COMED işlemleri** olarak doktorun açık oturumu üzerinden yürütür; COMED kaydı doktor elle girmiş gibi tutar. Sonucu sunucuya bildirir, sunucu bir sonraki turu planlar.
5. Bitince COMED kartı kendiliğinden yenilenir.
6. **Kaydetmek ve imzalamak her zaman doktordadır.**

Eskiden (v3 ve öncesi) eklenti ekrandaki kutuları bulup tıklayarak dolduruyordu: bir kayıt ~107 saniye sürüyor, bazı istemler (ör. EKO) eklenemiyor, COMED ekranı değişince bozuluyordu. v4 ile aynı kayıt ilk canlı denemede ~4 saniyede (ölçümler 1–9 sn) tamamlandı ve ekran değişikliklerinden etkilenmiyor.

**Güvenceler**
- Eklenti **asla imzalamaz, asla silmez**, istem durdurmaz; bu işlemler izin listesinde yoktur. Kayıtlar her zaman **imzasız taslak** olarak yazılır.
- Yalnız izin listesindeki COMED işlemleri yürütülür; başka hasta ya da ziyaret için gelen işlem reddedilir.
- Yazmadan önce COMED'deki durum okunur: aynı tanı/istem **ikinci kez eklenmez**, **imzalı belgeye dokunulmaz**; mevcut kayıtlar okunamazsa hiçbir şey yazılmaz.
- Her yazmadan sonra COMED'in kendi listesinden geri okunarak doğrulanır.

### 1.3 Neden bu tasarım? (müşteriye anlatım)
- **COMED şifresi saklanmaz:** OneNotes doktorun COMED kullanıcı adını/şifresini hiç istemez, görmez; oturum bilgileri doktorun sayfasında kalır, sunucumuza gitmez.
- **COMED hastanenin iç ağındadır:** Sunucumuz internette olduğu için COMED'e ulaşamaz; işi zaten iç ağda olan ve COMED'e girmiş doktorun tarayıcısı yapar. Port açmak, VPN ya da COMED'de "entegrasyon kullanıcısı" gerekmez; hastaneden iş listesi ya da hasta verisi gönderimi istenmez.
- **Her hastanede çalışır:** ICD, tahlil, ilaç kodları hastaneden hastaneye değişebilir; OneNotes bunları sabit yazmaz, her seferinde o hastanenin COMED kataloğunda arar. Yine de her yeni hastanede bir kez test şarttır (katalog ve zorunlu alanlar farklı olabilir).
- **Yetki doktorun yetkisidir:** Eklenti doktorun COMED'de yapabildiğinden fazlasını yapamaz.
- **Selenium gibi bir bot değildir:** ayrı bir tarayıcıyı kumanda etmez, yeniden giriş istemez; doktorun kendi Chrome'unda, gözü önünde çalışır.
- **Risk (dürüst):** Kullanılan COMED işlemleri Pusula'nın resmî olarak açtığı bir API değildir; bir güncellemeyle değişebilir. Önerilen yol: önce MLP içinde gerçek doktorlarla pilot, sonra Pusula ile resmî ortaklık, sonra diğer HBYS'ler.
- **Hangi sistemler?** Şimdilik yalnız COMED kullanan hastaneler. Başka HBYS (ör. Acıbadem'in kendi sistemi) ayrı uyarlama ister. Pusula'nın müşteri sayısı (~60 hastane) konuşuldu, doğrulanmalı.

## 2. COMED'de nereler doldurulur?

### 2.1 Muayene formu (hasta tıbbi kartı)

| Bölüm | Ne yazılır | Not |
|---|---|---|
| Yakınması — **Şikâyet** | Görüşmeden çıkan şikâyet | Zorunlu |
| Yakınması — **Başlangıç** | "3 gün önce" gibi; göreli süre tarihe çevrilir | Zorunlu |
| **Öykü** | Görüşme öyküsü | Boş bırakılmaz: görüşmeden, yoksa şikâyet ve süreden kısa öykü kurulur ve işaretlenir; şikâyet hiç yoksa uydurulmaz |
| **Sistem Sorgulama** | Görüşmede geçen bulgular | Konuşulmayan gruplara "Özellik Yok" |
| **Psikolojik Durum** | Sakin / Üzgün / Ajite / Kaygılı / Agresif + açıklama | Görüşmede varsa |
| **Ağrı** | Var/Yok, bölge, nitelik, skor (0–10) | Skor söylenmediyse yapay zekâ anlatımdan tahmin eder; yoksa doktora bırakılır |
| **Vital bulgular** | Nabız, tansiyon, ateş, SpO2, kilo, boy | Yalnız görüşmede geçenler; VKİ'yi COMED hesaplar. **Nabız zorunlu değil, söylenmediyse boş kalır** |
| **Muayene Notu** | Muayene bulguları | Zorunlu, en az 30 karakter |
| **Tedavi planı** | COMED'in hazır seçeneklerinden | Zorunlu |
| **Tedavi Notu** (İzlem ve plan) | Tedavi ve kontrol notu | Zorunlu |
| **Ameliyat planlanacak mı?** | Evet / Hayır | |
| **Kontrol Önerilme Durumu** | Önerildi / önerilmedi | Zorunlu; konuşulmadıysa "Önerilmedi". **Kontrol tarihi şu an boş kalıyor** (5.3) |
| **Düşme Riski Formu** | Var / Yok ve alt sorular | "Var" ise alt soruların hepsi gerekir; eksikse doktora bırakılır |

COMED alanları düz metindir, kalın yazı gibi biçimlendirme desteklemez; bunun yerine "TEDAVİ:", "KONTROL:" gibi büyük harfli başlıklar kullanılır.

### 2.2 Özgeçmiş ve Soygeçmiş
- **Özgeçmiş:** kronik hastalık, ameliyat, ilaçlar, alerji, alışkanlık, aşı, cihaz. Her kalem COMED listesinde aranır, **güvenle eşleşirse** eklenir.
- Güvenle bulunamayan ya da listesi olmayan kalemler (bazı ilaçlar, kan nakli, diyet, terapi…) **kaybolmaz**: öyküye "Özgeçmiş (HBYS listesinde yok)" başlığıyla yazılır.
- Özgeçmiş/soygeçmiş konuşulmadıysa ve hastanın COMED'de aktif kaydı yoksa "Özellik Yok" işaretlenir; aktif kayıt varsa yazılmaz, eski kayıt korunur. Soygeçmiş: akraba + hastalık; eklendiyse "Görüldü".

### 2.3 Tanılar (ICD-10)
- Her tanı ayrı: kod, açıklama, tür (**Ön Tanı / Kesin / Ayırıcı**), taraf (**Sağ / Sol / Ayrım Yok**), ana tanı. Doktorun kod söylemesine gerek yok.
- COMED'in ICD listesinde **tam eşleşme**, yoksa **bir üst kod**, o da yoksa eklenmez, doktora bırakılır. Kod uydurulmaz. (Yapay zekâ bazen ABD tipi ICD-10-CM kod üretiyor, COMED WHO ICD-10 kullanıyor; iyileştirme yapılacaklarda.)
- **COMED, en az bir tanı yokken muayene formunu kaydetmez** ("Lütfen tanı giriniz."); OneNotes önce tanıyı yazar. Tanı çıkarılamazsa raporda "Tanı yok — Görüşmeden tanı çıkarılamadı."

### 2.4 İstemler: üç ayrı COMED ekranı
Her istem **yalnız bir ekrana** gider:

| COMED ekranı | Ne gider | Örnek |
|---|---|---|
| **Tetkik İstem** | Laboratuvar + radyoloji | Hemogram, CRP, Kreatinin, Akciğer Grafisi |
| **Hizmet İstem** | EKG, EKO gibi işlemler | Elektrokardiyogram |
| **İlaç İstem** | İlaçlar | PAROL Tablet 500 mg |

- Hizmet İstem'in alt listesi tetkikleri de gösterir; aynı satırın iki ekranda görünmesi **çift istem değildir**.
- **EKO:** Test COMED kataloğunda düz (transtorasik) eko olmadığı için doktor "EKO" deyince Transözofageal ekokardiyografi yazılıyor; kaydedilemezse "3D Transözofageal ekokardiografi" ve raporda "… yerine eklendi, kontrol edin". Klinik olarak doğru eşleme açık konu; sunumda "EKO = TEE" diye anlatmayın. Gerçek hastanede düz EKO kalemi varsa o seçilmeli.
- **Radyoloji:** COMED açıklama ister, OneNotes kısa açıklama yazar (tam metin doğrulanmalı). **Önce tanı olmalı**; tanı kaydedilemediyse radyoloji atlanır, nedeni raporda.
- Klinik seçim isteyen tetkikler (ör. Vitamin D "Endikasyon"), bölgesi belirsiz tetkik (yalnız "MR"), ek doküman isteyenler doktora bırakılır.
- **İlaç:** markayla aranır; "ağrı kesici", "burun spreyi" gibi genel ifadeler eşleşmez. Doktorun söylemediği nitelik (COLD, PLUS, HOT, IV, forte…) **seçilmez**; emin olunamazsa eklenmez. Örnek: "Parol, 500 mg" → PAROL Tablet 500 mg; "Parol" → ağızdan form; "Parol 325 mg" → doktora bırakılır.
- **İlaç güvenliği:** eklemeden önce COMED'in etkileşim sorgusu çalışır. Alerji, çakışan etken madde ya da kümülatif doz uyarısı çıkarsa ilaç **eklenmez**, doktora gösterilir (aynı ilaç zaten aktifse de uyarı verir). Maksimum doz bilgisi 1 Aralık'tan beri uyarı sayılmıyor. Sorgu **hata** verirse (test COMED'inde "Token expired") ilaç eklenir ve **"İlacı kontrol edin"** notu düşer; COMED'in kendi ekranı da aynı davranır.
- Doz, veriliş yolu ve saatler COMED'in o ilaç için varsayılanlarından; günlük sıklık söylendiyse o kullanılır.
- Yazılan ilaç istemi hastane içi **İlaç İstem**'dir; e-Reçete akışı yazılmaz (doğrulanmalı).

### 2.5 COMED'e yazılmayanlar

| Yazılmayan | Neden |
|---|---|
| **İmza** ("Kaydet ve İmzala") | Hukuki ve klinik sorumluluk doktorda; eklenti imzaya erişemez |
| Silme, istem durdurma | İzin listesinde yok |
| İmzalı eski belgeler | Değiştirilmez |
| Görüşmede geçmeyen klinik bilgi | Altın kural: uydurulmaz |
| Güvenle eşleşmeyen tetkik/ilaç/tanı | Yanlış kalem eksik bırakmaktan tehlikeli; doktora bırakılır |
| Etkileşim/alerji/doz uyarılı ilaç | Doktor karar verir |
| e-Reçete, konsültasyon, diyet, bakım, kan ürünü, yatış-taburculuk, ameliyat raporu, onamlar, E-Rapor | Ayrı yetki ve iş akışları; sesten otomatik tetiklenmez |
| Hasta Özel Notları | Muayene taslağı değil |
| Kontrol Notları geçmiş kartı | Salt okunur; kontrol notu Tedavi Notu'na eklenir |

### 2.6 "AI doldurdu" ve "varsayılan değer"
COMED'in zorunlu alanları (25 Kasım listesi): şikâyet + başlangıç, muayene notu (≥30 karakter), tanı, özgeçmiş ("Özellik Yok" olabilir), düşme riski, ağrı, izlem ve plan, tedavi planı, kontrol önerisi.
1. Görüşmede açıkça geçmeyen zorunlu alanı **yapay zekâ çıkarır** ve doktora **"AI doldurdu, kontrol edin"** diye (yan panelde mavi kutu) gösterir.
2. O da olmazsa son çare **varsayılan değer** ("Özellik Yok", "Ayaktan takip ve tedavi" gibi); raporda "varsayılan değer, görüşmede geçmedi".
3. Doldurulamayanlar **"doktor girmeli"**: ör. "Ağrı — Skor (0–10): Ağrı var ama skor geçmedi; COMED'de Skor kutusunu doldurun."

Eskiden (25 Kasım öncesi) nabız "100", başlangıç "1 saat önce" gibi yer tutucular yazılıyordu; kaldırıldı.

### 2.7 "COMED taslağı" tablosu
Doktor panelinde, yan panelin raporunda (4.5.0), PDF'te, mobilde ve Yönetim Merkezi'nde aynı tablo: **Alan** (zorunluysa "zorunlu"), **Değer**, **Kaynak** ("görüşme", "AI çıkarımı", "varsayılan", "eksik", "boş"), **Durum**:

| Durum | Anlamı |
|---|---|
| **yazıldı** | COMED'e eklendi/güncellendi |
| **zaten vardı** | Aynısı vardı, tekrar eklenmedi |
| **yazılamadı** | COMED kaydetmedi ya da eşleşme yok; kısa neden yazar |
| **doktor girmeli** | Zorunlu alan eksik |
| **boş bırakıldı** | Görüşmede yoktu |
| **aktarılmadı** | Henüz aktarılmadı |
| **rapor yok** | Aktarım raporunda bu kalem yok |

AI epikriz de COMED'e giden veriyle eşittir (24 Kasım'dan beri); yazılamayan kalem epikrizde kalır, yanına "COMED'e yazılamadı: neden". COMED'in hata mesajları kısaltılır ("COMED kaydetmedi (veritabanı hatası, COMED tarafında)"); teknik ayrıntı yalnız admin panelinde.

## 3. Chrome eklentisi

### 3.1 Sürümler

| | **Mağaza** | **Test** |
|---|---|---|
| Adı | "OneNotes" | "OneNotes TEST" |
| Nereden | Chrome Web Store (liste dışı: aramada çıkmaz, bağlantıyla kurulur) | Paketlenmemiş, geliştirici modu |
| Bağlandığı | Canlı (comed.onenotes.ai) | Test (comed-test.onenotes.ai), canlı veriyi görmez |
| Kim | Doktorlar, PoC hastaneleri | Ekip içi |

- **Mağazada: 4.4.2** (3 Aralık'tan beri).
  - 4.4.2: yan panel OneNotes sekmesindeyken de COMED'deki doktoru denetler; hasta kartı yalnız eklentideki hesabın COMED oturumunda açılır.
  - 4.4.1: COMED'deki doktor COMED'in oturum kaydından da okunur; eşleşmezse "COMED'deki doktor eşleşmiyor"; okunamazsa "COMED sayfasını yenile".
  - 4.4.0: LDAP hastanelerinde şifre kutusu "Hastane şifreniz".
- **4.5.0 mağazada yayında** (doktorlar kullanıyor; sunucu tarafında ek bir şey gerekmedi):
  - Gölge fare formu gösterdikten sonra istem eklendiyse **Tetkik İstem, Hizmet İstem, İlaç İstem** ekranlarını sırayla açar, satır satır gösterir, "Geri" ile kapatır, sonda "Kaydet ve İmzala"da bekler. Yalnız ekran açıp kapatan üç gezinme düğmesine basar; kaydetme, imzalama, istem ekleme/silme doktorda.
  - "Fizik Muayene Bulguları" başlığı turda gösteriliyor.
  - Hız ayarı artık imlecin kayma hızını da değiştiriyor: tam tur Yavaş ~44 sn, Normal ~25 sn, Hızlı ~14 sn (4.4.2'de ayar yalnız durak bekleyişini değiştiriyor).
  - Yan panelde **"Raporu göster"** (eski kayıtlarda "Rapor"): AI epikriz, güçlü yönler, iletişim önerileri, hasta özeti, COMED taslağı, görüşme metni alt alta; üstte bölüm kısayolları. Yönetici raporu ve maliyet yok.
- Doktorların hangi sürümü kullandığı: Yönetim Merkezi → Eklenti ayarları (04, Bölüm 4).
- Edge ve Safari desteklenmiyor (Edge mağazasına aynı paket kolayca yüklenebilir; Safari ayrı iş ve Apple hesabı ister).

### 3.2 Kurulum
**Mağaza (doktor):** Chrome en az 116 → Web Store bağlantısı (Eklenti ayarları'nda) → "Chrome'a ekle" → yapboz simgesinden OneNotes'u iğneyle sabitleyin → simgeye basınca sağda yan panel açılır. Kurumda bilgi işlem eklentiyi Chrome politikasıyla toplu kurabilir (öneri).

**Test (ekip):** test paketini bilgisayara alın → `chrome://extensions` → "Geliştirici modu" → "Paketlenmemiş öğe yükle". Mağaza sürümü de varsa COMED'de çalışırken **birini kapatın** (kaldırmak gerekmez); ikisi açıksa iki balon çıkar ve ikisi de aktarımı almaya çalışır. Eski geliştirme eklentileri kaldırılmalı.

**MLP dışı alan adı:** eklenti `*.comed.mlpcare.com` adreslerine kurulumla izinlidir; başka alan adında doktor yan paneldeki "… COMED'inde çalışmak için OneNotes'a bir kez izin verin." şeridinde **"İzin ver"**e basar.

**İzinler:** depolama (oturum), sekmeler (doğru hasta kartı), betik (yalnız paketteki kod; uzaktan kod çalıştırılmaz), zamanlayıcı, yan panel. Yalnız hastanenin COMED sayfalarına ve OneNotes sunucusuna erişir. Mantık sunucuda olduğundan eklentiyi inceleyen kopyalanacak değerli bir şey bulamaz (yapay zekâ talimatları, analiz ve COMED kuralları sunucuda).

### 3.3 Giriş
- Ayrı şifre yok; doktor OneNotes'a girdiği kurum e-postasıyla bağlanır (Microsoft ya da LDAP). 1 Aralık'tan beri şifreli giriş yok.
- **Kendiliğinden bağlanma:** doktor OneNotes'a girmişse ya da COMED'e girdiğinde eklenti bağlanır. Bağlı değilse "OneNotes'a bağlanın" ve "OneNotes'a giriş yap" (yeni sekmede giriş; "Açılan sekmede giriş yapın; bu panel kendiliğinden bağlanır.").
- **Tek çıkış:** OneNotes'tan çıkınca eklenti de çıkar; eklentiden çıkınca doktor paneli de kapanır (oturumlar sunucuda kapatılır). "COMED'den çıkınca OneNotes'tan da çık" varsayılan açık (ortak bilgisayar için): COMED'den çıkış, COMED sekmesinin kapanması ya da COMED oturumunun düşmesi (boş sayfa) yaklaşık 1,5 dakika sonra eklentiyi ve doktor panelini kapatır. COMED bu girişte hiç açılmadıysa (doktor yalnız paneli kullanıyorsa) dokunulmaz. Kayıt sürüyorsa çıkış kayıt bitince. (Eklenti 4.6.0 ile; sunucu tarafı canlıda.)
- Kurum hesabı oturumu en çok 7 gün. Düşerse: "OneNotes oturumu sona erdi. Eklentiden tekrar bağlanın."

### 3.4 Yan panel
Üstte doktorun adı ve hastanesi, sürüm, Ayarlar (dişli), Çıkış. Sola almak Chrome'un ayarıdır (Ayarlar › Görünüm › Yan panel › "Solda göster").

| Durum | Panelde |
|---|---|
| COMED açık değil | "COMED açık değil" + "COMED'i aç" |
| Giriş yapılmamış | "COMED'e giriş yapın" + "COMED sekmesine geç" |
| Doktor henüz okunamadı | "COMED oturumunuz okunuyor" + "COMED sayfasını yenile" |
| İlk kez görülen COMED doktoru | Uyarı şeridi + **"COMED'deki doktor benim"** |
| COMED'de başka doktor açık | "COMED'deki doktor eşleşmiyor"; birkaç saniyede eklentideki hesaptan kendiliğinden çıkılır (4.6.0) |
| Hazır | İş listesi ya da hasta kartı |

**İş listesi:** doktorun COMED iş listesindeki hastalar (birkaç saniyede bir eşitlenir; COMED'de aralığı "3 Ay" yapar). "Hasta, protokol ya da hasta no ara". Hastaya tıklayınca eklenti COMED'de "Göreve Git"e basar, kart açılır. Boşsa: "İş listeniz boş. COMED'de İş Listesi'ni açın; hastalarınız birkaç saniyede buraya gelir."

**Hasta kartı:**
- "● Kaydı başlat" → saat ve seviye, "❚❚ Duraklat" / "▶ Devam et" (duraklatılan süre kayda girmez), "■ Durdur ve analiz et", "İptal". Kayıt sürerken panel kapatılmamalı.
- Üç adım: "Ses yükleniyor" → "Metne dökülüyor" → "Raporlar hazırlanıyor" → "Görüşme analiz edildi. Kontrol edip COMED'e aktarabilirsiniz."
- **Son görüşme** kutusu ve büyük **"COMED'e aktar"** (aktarılmışsa "Yeniden aktar").
- Aktarım sonrası: "✓ N alan karta yazıldı. Kontrol edip Kaydet'e siz basın.", **"Sizin tamamlamanız gerekenler"**, **"AI doldurdu, kontrol edin"**.
- "Raporu göster ▾" (4.5.0'da raporun tamamı), "Panelde aç", "Önceki görüşmeler".

| Aktarım etiketi | Anlamı |
|---|---|
| "COMED'e aktarılmadı" | Aktarım istenmedi |
| "Sırada — kart açılınca dolar" | Hastanın kartının açılması bekleniyor |
| "COMED kartı dolduruluyor" | Eklenti yazıyor |
| "Karta yazıldı" | Bitti; doktorun kontrol edip kaydetmesi bekleniyor |
| "COMED kaydı tamam" | Doktor kaydetti |
| "Aktarım başarısız" | Hata; altında kısa neden |
| "Aktarım takıldı" | Çok uzun sırada/dolduruluyor kaldı (~75 sn, doğrulanmalı) |
| "Karttan silinmiş" / "Kartta muayene metni yok" | Doktor aktarılanları sildi ya da kaydetmeden kapattı; yeniden aktarılabilir |

### 3.5 COMED üzerindeki balon
- Açılışta "OneNotes bağlı" (doktor adı, "iş listesi eşitleniyor") ya da kırmızı "OneNotes bağlanıyor". İş listesinde "N hasta iş listesine eşitlendi" / "İş listesi okunamadı, mevcut liste korundu".
- Aktarımda "COMED'e API ile aktarılıyor · N. adım"; bitince "… · N sn · Kartı kontrol edin; kayıt ve imza sizde".
- Tıklanınca günlük: her kalem "eklendi", "zaten vardı", "doktora bırakıldı"; "Kontrol gerekli" (kırmızı) satırlar en üstte.
- Sürüklenir, kenara yapışır; "–" küçültür, "×" gizler (gizliyken de aktarım çalışır). Doktor panelinde de bağlantı balonu vardır.

### 3.6 Gölge fare turu
Aktarım bitip kart yenilenince yarı saydam bir fare yazılan bölümleri sırayla gösterir, sonunda **"Kaydet ve İmzala sizde"** balonuyla düğmenin üstünde bekler. Amaç, doktorun neyin değiştiğini aramaması.
- 4.4.2'de hiçbir şeye tıklamaz; 4.5.0'da yalnız istem ekranlarını açıp kapatan üç gezinme düğmesine basar.
- Doktor fareye/klavyeye dokununca tur durur; balon bir yere basınca, yazınca ya da ekran değişince kaybolur. Başlıklar geç yüklenirse en çok 12 sn bekler.
- Ayarlar › Aktarım: "Gölge fare ile göster" ve "Gölge fare hızı" (Yavaş / Normal / Hızlı). Demoda "Yavaş".

### 3.7 Mikrofon izni
Chrome yan panelden izin sorduramaz; ilk kayıtta eklenti **"OneNotes · Mikrofon izni"** sekmesini açar → "İzin ver" → kaydı yeniden başlatın. Panelde: "Mikrofon izni gerekiyor: açılan sekmede "İzin ver"e basın, sonra kaydı yeniden başlatın." Ayarlar › Kayıt › "Mikrofon iznini aç" ile de verilir. Diğer mesajlar: "Mikrofon bulunamadı…", "Mikrofon başka bir uygulama tarafından kullanılıyor.", "Mikrofon bağlantısı kayıt sırasında kesildi.", "Kayıtta ses algılanmadı; boş kayıt gönderilmedi. Mikrofonu kontrol edin."

### 3.8 Eklenti Ayarlar sayfası (dişli)
**Genel** (dil: Türkçe; İngilizce yakında), **Giriş ve hesap** ("COMED'e girince şifresiz bağlan", "COMED'den çıkınca OneNotes'tan da çık"), **COMED balonu** (Normal / Küçük / Gizli, Solda / Sağda, "Konumu sıfırla"), **Aktarım** (gölge fare), **Kayıt**, **Yan panel**, **Gelişmiş** ("Sorun kaydı (COMED istek günlüğü)" — yalnız destek isterse geçici açılır, oturum anahtarları silinerek kaydedilir; "Ayarları sıfırla"), **Hakkında** (sürüm, sunucu, gizlilik, destek e-postası).

### 3.9 Eklenti hangi COMED adreslerinde çalışır?
- Adresler paketin içinde değil, sunucudaki listededir: admin → **Eklenti ayarları** (18 Kasım'dan beri). Hastaneye COMED adresi girilince listeye kendiliğinden eklenir. Eklenti listeyi ~5 dakikada bir alır; yeni hastane için mağazaya paket gerekmez.
- Her doktorun eklentisine **yalnız kendi hastanesinin** adresi verilir.
- Listede olmayan/kapalı adreste: "OneNotes bu COMED adresinde etkin değil. Yöneticinize başvurun." Bütün adresler kapatılırsa eklenti hiçbir yerde çalışmaz.
- **Hastane–COMED kilidi:** başka hastanenin COMED'inde "Bu OneNotes hesabı … için açıldı; bu COMED'de çalışmaz."

## 4. Aktarım akışı ve doktor eşleşmesi

### 4.1 Doktorun gözünden
1. COMED'e kendi kullanıcısıyla girer; balon "OneNotes bağlı".
2. Yan paneli açar; iş listesi görünür. Hastaya tıklar, kart açılır.
3. "● Kaydı başlat" (ya da web paneli/mobil). Bitince "■ Durdur ve analiz et" (genelde birkaç dakika).
4. Raporu gözden geçirir, **"COMED'e aktar"**a basar. Kart açıksa yerinde dolar, değilse eklenti açar ("Sırada — kart açılınca dolar" → "COMED kartı dolduruluyor").
5. Birkaç saniyede biter; kart yenilenir ("Kart yenilendi · COMED'deki son hâl ekranda"), balon satır satır yazar, gölge fare gösterir.
6. Yan panelde "Sizin tamamlamanız gerekenler" ve "AI doldurdu, kontrol edin".
7. Doktor eksikleri tamamlar ve **"Kaydet ve İmzala"ya kendisi basar**; "Kayıt başarılı" görülünce "COMED kaydı tamam".

Ek durumlar:
- **Yeniden aktarma:** tanı, istem, ilaç, özgeçmiş "zaten vardı" olur; muayene formu ve düşme riski güncellenir. Çift kayıt olmaz.
- **Kart silinirse:** eklenti kartı 20 sn'de bir yalnız okuyarak yoklar; aktarılanlar silindiyse "Karttan silinmiş" ve büyük "COMED'e aktar" geri gelir.
- **Doktor aktarım sırasında kartta yazdıysa:** kart yenilenmez ("Aktarım bitti · kart yenilenmedi: kartta kaydedilmemiş yazınız var. Kaydedip sayfayı yenileyin (F5)…").
- **Sayfa aktarım ortasında yenilenirse:** "Aktarım yarıda kaldı (sayfa yenilendi); kartı kontrol edip yeniden aktarın".
- **"Siteden çıkılsın mı?" uyarısı:** COMED'in kendi kodundan gelir. Eklenti sayfayı kendisi yenilediğinde ya da kart açtığında bu uyarıyı kapatır; doktor F5'e basar ya da sekmeyi kapatırsa yine çıkar (yazdıkları kaybolmasın diye doğru davranış).

### 4.2 Doktor eşleşmesi (kodla doğrulandı, 4 Aralık)
Amaç: bir OneNotes hesabının kaydının **başka bir doktorun COMED oturumuna** yazılmasını engellemek (24 Kasım'da ortak bilgisayarda eklentide bir doktor, COMED'de başka doktor açıkken iş listesi yanlış hesaba eşitlenmişti).

**a) Hesap ↔ COMED doktoru bağı**
- Eklenti COMED'de oturum açmış doktoru (personel numarası) COMED'in kendi kayıtlarından okur ve her istekte sunucuya bildirir.
- Her OneNotes doktor hesabı **bir kez** bir COMED doktoruna bağlanır. Bağ kendiliğinden kurulmaz (26 Kasım'dan beri): ilk kez görülen COMED doktoru için yan panelde uyarı ve **"COMED'deki doktor benim"** düğmesi çıkar; doktor bir kez onaylar ("COMED hesabınız OneNotes'a bağlandı."). Düğme mağazadaki 4.4.2'de de vardır.
- Bağlı hesapta COMED'de **başka doktor** açıksa (ya da COMED'deki doktor başka bir OneNotes hesabına bağlıysa) yan panel, hangi sekmede olursa olsun **"COMED'deki doktor eşleşmiyor"** gösterir: iki ad, ne yapılacağı, **"Eklentiden çıkış yap"**. Hasta listesi gizlenir, kayıt ve aktarım kapanır, sunucu da bu oturumdan gelen istekleri reddeder. 4.6.0'dan itibaren eklenti eski doktorun oturumunu birkaç saniyede kendiliğinden kapatır (doktor paneli dahil); COMED'deki doktor kendi hesabıyla girer.
- **Hasta kartı yalnız bağlı doktorun COMED oturumunda açılır** (4.4.2'den beri; yan panelden ya da doktor panelinden).
- Ne yapılır: COMED'deki doktor sizseniz eklentiden çıkın, kendi OneNotes hesabınızla girin; eklentideki hesap sizinse COMED'den çıkıp kendi COMED kullanıcınızla girin.
- Doktor henüz okunamadıysa: "COMED'de oturum açan doktor henüz okunamadı; COMED iş listesini açın. Sürerse eklentiyi güncelleyin."

**b) Başka doktorun hastası**
- Doktorun iş listesine yalnız kendi hastaları girer.
- Yan panelde, iş listesinde olmayan bir hastanın kartı açıksa: "Bu hasta COMED iş listenizde görünmüyor. Kendi hastanızsa birkaç saniye içinde listeye eklenir; başka doktorun hastasına buradan kayıt alınmaz." — "Kaydı başlat" kapalı.
- Var olan bir kaydın meslektaşın hastasına **aktarılması engellenmez** (olağan bir durum); Yönetim Merkezi → Etkinlik'e "COMED doktoru" ("farklı COMED doktoru") olarak düşer.
- Eskiden (13 Kasım) "başka doktorun hastasına hiçbir şekilde işlem yok" diye anlatılıyordu; bugünkü kural yukarıdaki gibidir.

**c) "COMED eşleşmesini sıfırla" (yalnız admin)**
- Bağı kaldırır; doktor bir sonraki kullanımda "COMED'deki doktor benim" ile yeniden bağlanır. Ne zaman: yanlış COMED doktoruna bağlanma, doktorun COMED'de farklı kullanıcıya geçmesi, testte karışan hesaplar. Adımlar: 04, 5.13. Hastane yöneticisi yapamaz.

## 5. Bilinen sınırlar ve süren işler

### 5.1 Katalog eşleştirme (tetkik, radyoloji, ilaç adları)
Doktorun söylediği ad katalogdakiyle nadiren birebir aynı: ses hatası ("Koraspin", "Neksiyum"), günlük dil ("tam kan sayımı" → Hemogram, "tiroid ultrasonu" → "US. Tiroid", "EKG" → Elektrokardiyogram…), birden çok makul kalem ("Akciğer grafisi" Tek Yön/İki Yön/P.A., "Beyin MR" kontrastlı/kontrastsız, Troponin I/T), hastaneye özgü katalog.

Katalog büyüklükleri ve 74 vakalık ölçüm (28 doğru, 9 doğru şekilde soruldu, 36 kaçtı, 1 yanlış) ile planlanan yöntem: 00, "COMED istem kataloğu çalışması". Ek ayrıntı:
- Kaçırmaların çoğu günlük dil ve ses hatalarından; radyoloji adları neredeyse hiç eşleşmiyor. Somut: "Allergodil" → burun spreyi eklendi (göz damlası "Temel ilaç" listesinde değil); "Coraspin 100 mg", "Nexium 40 mg", "Lansor 30 mg", "Dikloron ampul", "Arveles", "Aerius şurup" kaçtı.
- Kural "emin değilsen ekleme" olduğu için hatalar büyük ölçüde **eksik bırakma** yönünde (74'te 1 yanlış ekleme).
- Yeni yöntem adımları: hastane katalog kopyası → yazım hatasına dayanıklı aday bulma + eşanlam sözlüğü (hemogram/tam kan, film→grafi, USG→US, EKO→ekokardiyografi) + ilaçta etken madde → yapay zekâ yalnız 10 adaydan seçer ya da "HİÇBİRİ" → emin değilse doktora 2–3 seçenek ya da eklemez → doktorun seçimi hatırlanır. Seçim adımı henüz denenmedi. Açık sorular: belirsizde varsayılan mı sorulmalı mı; soru aktarımdan önce mi raporda mı; katalog yenileme sıklığı; canlı hastane kataloğunun test COMED'inden farkı.

### 5.2 Ses tanıma hataları
Örnekler (1 Aralık): "Hipertansiyon" → "Fertilasyon", "Amlodipin" → "Ampliopedin", "işitme cihazı" → "işletme cihazı"; özgeçmişe girmeyip öyküye yanlış adla düşebiliyor. Ses modeli tıbbi sözlük ipucu kabul etmiyor; düzeltmenin yazıya dökülmeden sonraki eşleştirme adımında yapılması planlanıyor. Demo ipucu: ilaç ve tetkik adlarını net söylemek sonucu belirgin iyileştirir.

### 5.3 Kontrol tarihi
"Bir hafta sonra kontrol" yazılıyor ama **kontrol tarihi COMED'de boş kalıyor**; doktor şimdilik elle girer (yapılacaklarda).

### 5.4 Diğer
- "Apendektomi" gibi ameliyatlar COMED listesinde birden çok adaya düştüğü için (apendektominin 7 türü var) öyküye gidiyor.
- Bir testte yapay zekâ konuşulmadığı hâlde psikolojik duruma "Sakin" yazmıştı; düzeltildiği doğrulanmalı.

### 5.5 COMED tarafından kaynaklananlar

| Sorun | Durum |
|---|---|
| Hizmet ve radyoloji istemi kaydedilmiyordu ("OkuyanDoktorId" veritabanı hatası) | Test COMED'inde 25 Kasım – 1 Aralık; **COMED ekibi 1 Aralık ~14:30'da düzeltti**. Tekrar ederse COMED'e iletilmeli |
| Radyoloji için önce tanı ("Tanı girilmelidir!") | COMED kuralı; OneNotes tanı yoksa radyolojiyi atlar, nedeni yazar |
| İlaçta "Token expired" (etkileşim sorgusu, test COMED'i, 12 Kasım'dan beri) | COMED tarafında; ilaç eklenir, "İlacı kontrol edin" notu düşer |
| T.C. kimlik no iş listesinde yok | Eklenti kimliği hasta kartından okur |

Genel kural: "tetkik/ilaç eklenmemiş" şikâyetinde önce **tanı var mı**, **COMED'in hata mesajı ne**, **istem tarihi doğru mu**; sonra eşleştirme sorunu mu diye bakılır.

## 6. Sorun giderme

| Belirti | Olası neden | Ne yapılmalı |
|---|---|---|
| COMED'de balon hiç yok | Eklenti kurulu/açık değil; adres Eklenti ayarları'nda yok/kapalı; balon "Gizli"; MLP dışı alanda izin verilmemiş | `chrome://extensions`'da OneNotes açık mı; Eklenti ayarları'nda adresi açın (~5 dk, sonra COMED'i yenileyin); Ayarlar > COMED balonu > "Normal"; yan panelde "İzin ver" |
| Balon kırmızı "OneNotes bağlanıyor" | Eklenti OneNotes'a bağlı değil | Yan panelde "OneNotes'a giriş yap" ya da doktor paneline girin |
| "OneNotes bu COMED adresinde etkin değil…" | Adres listede yok/kapalı | Eklenti ayarları'nda ekleyin/açın |
| "Bu OneNotes hesabı … için açıldı; bu COMED'de çalışmaz." | Hesap başka hastaneye ait | Doktorun hastanesini kontrol edin; doğru COMED'i kullanın |
| "COMED'deki doktor eşleşmiyor" | Eklentide bir doktor, COMED'de başka doktor | COMED'deki doktor sizseniz "Eklentiden çıkış yap" ve kendi hesabınızla girin; değilse COMED'den çıkıp kendi kullanıcınızla girin. Hesap kalıcı olarak yanlış doktora bağlandıysa admin "COMED eşleşmesini sıfırla" |
| "COMED'deki doktor benim" düğmesi | Hesap ilk kez bir COMED doktoruyla görülüyor | COMED'deki doktor gerçekten bu kişiyse basın (ortak bilgisayarda dikkat) |
| "COMED oturumunuz okunuyor" bitmiyor | Sayfa tam yüklenmemiş / COMED sekmesi eklentiden önce açılmış | "COMED sayfasını yenile"; İş Listesi'ni açın; sürerse eklentiyi güncelleyin |
| Yan panelde iş listesi boş | İş Listesi açılmamış ya da eşitleme sürüyor | COMED'de İş Listesi'ni açın, bekleyin, gerekirse yenileyin |
| "Bu hasta COMED iş listenizde görünmüyor…", kayıt kapalı | Kart yeni açıldı ya da başka doktorun hastası | Birkaç saniye bekleyin; başka doktorun hastasıysa kaydı o doktor alır |
| "Bu hastanın kart adresi yok. COMED iş listesini yenileyin." | İş listesi bilgisi eksik | İş Listesi'ni yenileyin |
| "Sırada — kart açılınca dolar"da kalıyor | Kart açık değil, COMED kapalı ya da eşleşme bekliyor | Yan panelden hastaya tıklayıp kartı açın; eşleşme uyarısı varsa önce onu çözün |
| "Aktarım takıldı" | COMED kapandı, sekme kapandı, bağlantı koptu | Kartı açıp "Yeniden aktar"; sürerse COMED'i yenileyip tekrar |
| "Aktarım yarıda kaldı (sayfa yenilendi)…" | Aktarımda sayfa yenilendi | Kartı kontrol, "Yeniden aktar" (çift olmaz) |
| "Bu aktarım eski yöntemle hazırlanmış; panelden yeniden aktarın" | Eski sürümle başlatılmış aktarım | Panelden yeniden aktarın |
| Aktarım bitti, kartta değişiklik yok; "kart yenilenmedi" | Doktor aktarım sırasında yazdı | Değişiklikleri kaydedip F5 |
| Tetkik/ilaç/hizmet eklenmemiş | Güvenle eşleşmedi; ilaç uyarısı; radyolojide tanı yok; COMED hatası | "COMED taslağı" ve balon günlüğünde nedene bakın; doktor elle ekler; "COMED tarafında hata" ise COMED ekibine |
| "İlacı kontrol edin" | Etkileşim sorgusu hata verdi | Doktor ilacı ve etkileşimi kontrol etsin |
| EKO "3D Transözofageal…" olarak eklenmiş | Asıl hizmet kaydedilemedi, yedek eklendi | Doktor kontrol etsin, gerekirse değiştirsin |
| "Kartta muayene metni yok" / "Karttan silinmiş" | Aktarılanlar silindi ya da kart kaydedilmeden kapandı | Gerekirse yeniden aktarın |
| "OneNotes sunucusuna kısa süre ulaşılamadı; birkaç saniye içinde yeniden denenecek." | Güncelleme/kısa kesinti | Bekleyin; eklenti kendisi dener |
| "OneNotes oturumu sona erdi. Eklentiden tekrar bağlanın." | 7 gün doldu ya da hesap kapatıldı | Yeniden giriş; kapalıysa Yönetim Merkezi'nden açın |
| "Bu e-posta OneNotes'a kayıtlı değil…" | Hesap yok / kişisel e-posta | Kurum e-postasıyla hesap açın |
| Mikrofon izni sorulmuyor | Yan panel izin soramaz | "Mikrofon izni" sekmesinde "İzin ver" ya da Ayarlar > Kayıt > "Mikrofon iznini aç" |
| "Kayıtta ses algılanmadı…" | Yanlış/kapalı mikrofon | Mikrofonu kontrol edin; seviye çubuğu hareket etmeli |
| İki balon, karışık durum, yanlış ortama aktarım | Test ve mağaza eklentisi birlikte açık | Kullanılmayanı kapatın, COMED'i yenileyin |
| Eklenti eski sürüm | Chrome güncellemesi gelmemiş | Eklenti ayarları'nda sürüme bakın; `chrome://extensions` → "Güncelle" |
| Destek COMED isteğini görmek istiyor | — | Ayarlar > Gelişmiş > "Sorun kaydı" geçici açılır, sonra kapatılır |

## 7. PoC'de kısa cevaplar

- **"COMED şifremizi alıyor musunuz?"** Hayır. Eklenti doktorun açık oturumunu kullanır; COMED şifresi ve oturum bilgisi sunucumuza gitmez.
- **"Kendi başına imza atar mı?"** Hayır. İmza ve silme eklentinin hiç yapamadığı işlemler; kayıt imzasız taslak; "Kaydet ve İmzala" doktorda.
- **"Yanlış ilaç ekler mi?"** Emin olmadığı ilacı eklemez; etkileşim/alerji uyarısında eklemez. Eklediği hiçbir şey doktor imzalamadan kesinleşmez.
- **"Hastanemizde bir şey kurmak gerekiyor mu?"** Port ya da COMED'de yeni kullanıcı gerekmez. Doktor bilgisayarına Chrome eklentisi kurulur, COMED adresinizi biz tanımlarız. Kurum girişi için bilgi işlemin bir kez Microsoft onayı vermesi (ya da LDAP için erişim) gerekir.
- **"Başka doktorun COMED'ine yazar mı?"** Hayır. Eklenti COMED'de açık doktorla eklentideki hesabın aynı kişi olduğunu denetler; farklıysa kayıt ve aktarımı durdurur.
- **"Doktor neyin yazıldığını nasıl bilecek?"** Balon günlüğü satır satır, gölge fare bölüm bölüm gösterir; yan panel "Sizin tamamlamanız gerekenler" ve "AI doldurdu, kontrol edin" listelerini verir; "COMED taslağı" her alanın durumunu gösterir.
- **"Panelde gördüğümle COMED'e giden aynı mı?"** Evet, 24 Kasım'dan beri tek kaynak. Doktor COMED'de elle değiştirirse panel bunu görmez.

## Ek: Yapay zekânın istem/doz kararları (4 Aralık 2026)

### Bir cümle ne zaman "istem" sayılır?
- **Tetkik/hizmet istemi sayılan kalıplar:** "çekelim / yapalım / isteyelim / bakalım / alalım / planlayalım / takalım / ekleyelim" (ör. "EKG çekelim", "kan alalım", "MR isteyelim", "ultrason bakalım", "holter takalım").
- **İstem sayılmayanlar:** "faydalı olurdu", "gerekirse bakarız", "ileride düşünebiliriz" gibi olasılık cümleleri; hastanın geçmişte yaptırdığı ya da sonucu okunan tetkikler.
- **İlaç istemi sayılan kalıplar:** "… yazıyorum", "… başlayalım", "… vereyim", "reçeteye ekleyelim".
- **İlaçta istem sayılmayanlar:** hastanın zaten kullandığı ilaçlar (öyküye gider), "devam edin", "gerekirse kullanın", doktorun "vermiyorum/yazmıyorum" dedikleri.

### Grup istekleri tek tek açılır
"Kardiyak enzimler" → **Troponin I** + **CK-MB**; "karaciğer fonksiyonları" → **ALT** + **AST**. Ama doktor neyi kastettiğini açıkça söylemediyse ve tahmin gerekiyorsa o grup hiç yazılmaz (uydurma tetkik istemektense eksik bırakılır).

### İlaç günlük sıklığı
"8 saatte bir" → günde **3**, "12 saatte bir"/"sabah akşam" → **2**, "6 saatte bir" → **4**, "günde bir"/"sabahları" → **1**. Haftalık/aylık ya da "gerektiğinde" ise sıklık **boş**. Doz ya da sıklık hiç söylenmediyse tahmin edilmez; boş kalan için COMED'in o ilaca ait varsayılanı kullanılır, doktor tamamlar.

### ICD: epikrizde her zaman kod, gerekirse semptom kodu
Doktor epikrizinde **her zaman 1–3 ICD-10 kodu** üretilir (en olası ilk sırada). Tanı net değilse semptom kodu verilir (baş ağrısı → R51, göğüs ağrısı → R07.4, karın ağrısı → R10.4). Bu epikriz raporundaki koddur; COMED kartına yazarken yine yalnız hastanenin ICD kataloğunda **bulunan** kod eklenir, bulunmazsa doktora bırakılır.

### COMED'in kapalı listeleri (yapay zekâ bunlardan seçer, serbest metin yazmaz)
- **Ağrı niteliği:** Keskin, Bastırıcı, Kolik, Ezici, Dolgunluk, Saplanıcı, Künt, Yanıcı, Stabilize. ("Baskı/basınç şeklinde" → Bastırıcı.)
- **Ağrı ritmi:** Sürekli veya Aralıklı.
- **Tedavi planı:** Ayaktan takip ve tedavi, Yatarak takip ve tedavi, Ayaktan/Yatarak cerrahi girişim, Rehabilitasyon, Palyatif tedavi, Günübirlik Tedavi, Kemik İliği Nakli. Konuşulmadıysa genellikle "Ayaktan takip ve tedavi".
- **Soygeçmiş** yalnız sabit akraba (Babası, Annesi, Erkek/Kız Kardeşi, Diğer) ve hastalık (Diyabet, Guatr, Hipertansiyon, Kan Hastalığı, KAH, Malignite, Diğer) seçeneklerine eşlenir.
