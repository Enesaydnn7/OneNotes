# Maliyet ve Kapasite
_Güncellik: 4 Aralık 2026_

**Önemli:** Buradaki rakamlar OneNotes'un **kendi işletme maliyetidir** (yapay zekâ servislerine ödenen). Hastaneye **satış fiyatı / lisans ücreti henüz belirlenmedi** — fiyat soruları Enes'e sorulmalı. Maliyet ve servis bilgileri doktora ve hastane yöneticisine gösterilmez; yalnız admin panelinde ("Ses kayıtları" sayfası) görünür.

## 1. Bir görüşmenin maliyeti (3 Aralık ölçümü)

Örnek: ~3 dakikalık muayene (ses 2 dk 50 sn, metin ~2.700 karakter; göğüs ağrısı, özgeçmiş, vital, EKG/EKO/grafi/laboratuvar, iki ilaç). Aynı görüşmenin iki gerçek kaydı ve bir yeniden analiz; fiyatlar aynı gün sağlayıcıların sayfalarından.

| Adım | Servis | Kullanım | Maliyet |
|---|---|---|---|
| Ses → konuşmacı ayrımlı metin | OpenAI `gpt-4o-transcribe-diarize` | 2.693 giriş + 5.370 çıkış token | **0,060 $** |
| Kim doktor, kim hasta | Gemini 2.5 Flash | ~1.200 giriş + ~1.400 "düşünme" | 0,004 $ |
| Raporlar + COMED taslağı + veri seviyesi (5 paralel çağrı) | Gemini 2.5 Flash | 12.539 giriş + 4.395 çıkış, düşünme 0 | **0,015 $** |
| **Toplam** | | | **≈ 0,08 $ / görüşme** |

- Dakikası **≈ 0,027 $**; görüşme uzadıkça orantılı artar. Paranın **~%75'i ses → yazı**.
- **Token:** servislerin ücretlendirdiği metin parçası (kabaca hece ile kelime arası).
- Aynı ses ikinci kez gönderilince yeniden ücret çıkmaz (yeniden gönderimde mevcut iş kullanılır).

**Ölçeğe vurunca (tahmin; tek örnekten):** doktor başına günde 20 hasta × 22 iş günü = 440 görüşme → 1 doktor ~35 $/ay, 10 doktor ~350 $/ay. 6 dakikalık görüşmeler yaklaşık iki katı.

**Eski rakamlar (artık geçersiz):** 11 Kasım'daki kaba "10 dakikalık görüşme ~0,1 $" hesabı ve 18–19 Kasım'daki "Gemini'nin düşünme token'ları sayılmıyor, gerçek maliyet panelin 3–4 katı olabilir" endişesi 3 Aralık ölçümüyle kapandı: analizde düşünme token'ı 0; panelde gösterilen maliyet doğru. Yalnız rol tespitinde sayılmayan küçük bir pay var (~0,0035 $/görüşme), önemsiz.

### Model fiyatları (1 milyon token, USD)

| Model | Ne için | Giriş | Çıkış |
|---|---|---|---|
| `gpt-4o-transcribe-diarize` | Ses → konuşmacı ayrımlı metin | 2,50 (ses) | 10,00 |
| `gemini-2.5-flash` | Rol tespiti, raporlar, COMED taslağı | 0,30 | 2,50 (düşünme dahil) |
| `gpt-transcribe` (yedek) | Ana model boş dönerse | dakikası 0,0045 | — |

- Sağlayıcının "dakikası ~0,006 $" tahmini bizde tutmuyor: konuşmacı ayıran model çok çıkış token'ı üretiyor; gerçek, tahminin ~3,5 katı.
- Gemini 2.5 Flash 3 Aralık'ta fiyat sayfasında listelenmiyordu; çalışıyor, emeklilik tarihi kontrol edilecek; model değişirse fiyat ve kalite yeniden ölçülmeli (doğrulanmalı).
- Ucuzlatma seçenekleri (denenmedi): daha ucuz ses modeli (`gpt-4o-mini-transcribe`, yarı fiyat, ama konuşmacı ayırmıyor); konuşmacı ayıran modelin fazla çıkışını küçültmek.

### Diğer kalemler
- **Sunucu çıkış trafiği:** kullandıkça öde, ~0,0855 $/GB. Ses küçük (mobil 64 kbps ≈ dakikası 0,5 MB); kayıt başına 2–4 MB trafikle günde 1.000 kayıt ayda ~10 $. (Sabit 50 Mbit/s tarifesi ayda yaklaşık 800–1.150 $ tutacağı için kullandıkça öde seçildi.) Eskiden bir panel hatası günde 1,4–2,8 GB gereksiz trafik üretiyordu; 22 Kasım'da düzeltildi.
- **Sunucu kirası:** kaynaklarda yok (doğrulanmalı).
- **Bu Asistan:** maliyeti 00'da ("Bu Asistan'ın maliyeti"); görüşme maliyetinden ayrıdır.
- **Harcama alarmı:** bilgi işleme 30 $'lık trafik bütçe alarmı önerildi, kurulduğu doğrulanmadı; yapay zekâ servisleri için alarm olup olmadığı bilinmiyor (doğrulanmalı).

## 2. Ticari sınırlar (admin panelinde)

Her hastane için Yönetim Merkezi → Hastaneler: **doktor koltuğu** (yönetici olan doktorlar dahil, doktor olmayan yönetici hariç; "Sınırsız" anahtarı), **aylık görüşme hakkı** (bütün doktorların toplamı; web, eklenti ve mobilde ortak ve atomik — aynı anda başlayan iki analiz son hakkı birlikte geçemez; "Sınırsız" anahtarı), **lisans başlangıç/bitiş** (bitiş boş = süresiz). Her analiz bizim sunucudan geçtiği için kota ve lisans orada kontrol edilir. Ayrıntı: 04.

## 3. "Doktor asla sırada beklemez" ilkesi

- Ürünün sözü: **görüşme bitince not hazır olmalı.** "Analiziniz sırada, lütfen bekleyin" ekranı **kabul edilmez**; kapasite, sıra hiç oluşmayacak şekilde boyutlanır.
- Sıra beklemesi ile işlem süresi (ses → yazı ve analiz) ayrı tutulur, ikisi de azaltılır.
- Kapasite sorunu çıkarsa çözüm kuyruk ekranı değil: bant genişliği, iş havuzu, daha çok çalışan süreç, daha küçük ses dosyası, kayıt sürerken yazıya çevirme.

**Bugünkü gerçek:**
- Kayıt bittikten sonra 3–4 dakikalık görüşme ~**2–3 dakikada** hazır. En uzun kısım ses → yazı (3,6 dakikalık seste servis tarafında ~75–100 sn); analiz 15–30 sn.
- 26 Kasım uçtan uca testinde kısa demo kaydı: ses → yazı ~30 sn, analiz 15–25 sn, dev COMED'e aktarım ~20 sn.
- "Kayıt sürerken yazıya çevirme" yapılmadı; "not anında hazır" demeyin, "görüşme bittikten birkaç dakika içinde" deyin. Uzun görüşmelerde süre artar (doğrulanmalı).

## 4. Kapasite testleri

**Sunucu:** Huawei Cloud İstanbul, tek sunucu, 4 işlemci, 7,4 GB. Canlı ve test aynı makinede; test kutusu 1 işlemci / 1,5 GB ile sınırlı.

**18 Kasım (eski bağlantıyla):**
- Analiz servisi sorun değil: aynı anda 10/25/50/100 istek → %100 başarılı, her biri ~25–35 sn, kota hatası yok.
- Ses → yazı aynı anda çok istekte çöküyordu (yeniden denemesiz başarı: 3'te 3, 5'te 4, 10'da 2, 25'te 7, 50'de 1, 100'de 0).
- Gerçek akışta 10 doktor: yeniden denemelerle 10/10, ama her biri **6–9 dakika** bekledi.
- Asıl neden: sunucunun internete yükleme hızı **~1 Mbit/s** idi; sağlayıcı kotası (dakikada 3.000 istek) hiç dolmadı, hatalar bağlantı hatasıydı.

**22 Kasım (50 Mbit/s sonrası):**
- MLP bilgi işlem çıkış bant genişliğini **1 → 50 Mbit/s** yaptı (kullandıkça öde, Gürkan Bey onayı). Ölçülen yükleme 49–105, indirme 71 Mbit/s.
- Ham ses → yazı: aynı anda 1, 5, 10, **25** istek → hepsi başarılı (yükleme 0,1–1,7 sn, servis 75–99 sn).
- Gerçek akışta 10 doktor: **10/10**, her biri **121–217 sn**. 9. ve 10. doktor ~3 dk sıra bekledi; neden aynı anda 8 dış servis işi yürüten iş havuzuydu.
- **Aynı gün düzeltilenler:** iş havuzu **8 → 64**; çift ses isteği kaldırıldı (her kayıt gereksiz yere iki kez gönderiliyordu); açık panelin sesi 15 sn'de bir yeniden indirmesi kaldırıldı (çıkış trafiğinin ~%99'uydu).

**Güvenlik sınırları:**
- Açık ses işi: toplam **120**, doktor başına **6**; dolarsa yeni yükleme "biraz sonra tekrar deneyin" alır, uygulama kendisi yeniden gönderir; mevcut iş silinmez (eskiden en eski iş siliniyordu, düzeltildi).
- Yarım ses 24 saatte silinir. Ses yükleme üst sınırı 48 MB (64 kbps'de uzun görüşme); 15–30 dakikalık görüşmeler sunucu işi olarak işlenir. Bağlantı koparsa yeniden gönderimde mevcut iş ve sonuç kullanılır.

**Disk (kaba tahmin, görüşme başı ~6 MB, ~200 GB disk):** 5 doktor × günde 10 hasta → ~2 yıl; 20 doktor × 20 hasta → ~3 ay; 100 doktor → 1 aydan az. Disk dolarsa sistem durur; büyümeden önce disk büyütülmeli (ör. 500 GB).

### Müşteriye ne denebilir?
> 22 Kasım'daki yük testinde 25 eş zamanlı ses dökümü sorunsuz geçti. Gerçek uygulama akışında aynı anda 10 doktorun görüşmesi 2–3,5 dakikada tamamlandı. Testte görülen tek darboğaz aynı gün giderildi. Kapasiteyi doktorlar sırada beklemeyecek şekilde, hastanenizin doktor sayısına göre önceden planlıyoruz.

Söylenmemeli: "sınırsız ölçekleniyor"; "100 doktor aynı anda test edildi" (gerçek akışta en çok 10 doktor, ham dökümde en çok 25 istek denendi); 64'lük havuzla yeniden yük testi yapıldığı (yapılmadı, doğrulanmalı).

## 5. Açık kapasite / maliyet maddeleri

1. **Tek süreç:** uygulama tek çalışan süreçle çalışıyor; bazı bilgiler (giriş kilitleri, SMS kodları, döküm işleri) bellekte. İkinci süreç için önce bunların veritabanına taşınması gerekir; büyük hastane geçişinden önce ele alınmalı. Büyüme için iş kuyruğu ve ayrı ses deposu planlı (doğrulanmalı).
2. **Yayın kesintisi:** 1–2 dakika; kesintisiz yayın yapılacaklarda.
3. **64'lük havuzla daha büyük yük testi** (ör. 25–50 doktor gerçek akış) yapılmadı.
4. **Kayıt sürerken yazıya çevirme** yapılmadı.
5. **Gemini 2.5 Flash'ın geleceği** kontrol edilecek.
6. **Eski açık sekme:** düzeltmeden önce açılmış eski bir panel sekmesi yenilenene kadar sesi tekrar indirebilir; sekme yenilenince düzelir.

## 6. Hızlı cevaplar

**"Bir görüşme size kaça mal oluyor?"** (Paylaşmadan önce ekipte netleştirin; satış fiyatıyla karıştırılmamalı.)
> 3 dakikalık bir muayenede yapay zekâ servislerinin maliyeti yaklaşık 8 sent; dörtte üçü sesin yazıya çevrilmesi.

**"Ne kadar sürede hazır oluyor?"**
> Görüşme bittikten sonra kısa bir görüşmede birkaç dakika içinde; ölçümlerimizde 2–3,5 dakika.

**"Aynı anda kaç doktor?"**
> Testte 25 eş zamanlı ses dökümü ve aynı anda 10 doktorun tam akışı sorunsuz geçti. Doktorların sırada beklememesi tasarım ilkemiz; kapasiteyi doktor sayınıza göre planlıyoruz.

**"Hangi yapay zekâyı kullanıyorsunuz?"**
> Ses ve metin, sunucumuz üzerinden yapay zekâ hizmetleriyle işleniyor. KVKK sözleşmesinde yurt dışı alt işleyenler adıyla belirtiliyor. (Adları yazılı vermeden önce Enes'e danışın; bkz. 02.)

**"Fiyatınız ne?"**
> Fiyatlandırma hastane bazında yapılıyor; size özel teklif için ürün sahibimiz dönüş yapacak. (Enes'e sorulmalı.)

## Ek: Zaman aşımı, yeniden deneme ve sınırlar (4 Aralık 2026)

### Tek bir işlemin zaman aşımı ve yeniden denemesi
- **Ses → yazı (OpenAI):** her istek için üst sınır **15 dakika (900 sn)**; servis hatasında istemci **2 kez** otomatik yeniden dener. Ana model boş dönerse bir kez yedek modele düşülür.
- **Analiz/raporlar (Gemini):** her çağrı **45 saniye** zaman aşımlı; geçici hatada (429, 5xx, zaman aşımı, bozuk yanıt) **3 denemeye** kadar artan beklemeyle yinelenir.
- Kalıcı hatada doktora iç ayrıntı gösterilmez; sade mesaj döner (ör. "Yapay zekâ servisinin kullanım kotası geçici olarak doldu. Birkaç dakika sonra tekrar deneyin.").

### Ses dosyası büyüklük sınırı
48 MB'ı aşan ses: **"Ses dosyası çok büyük (48 MB üstü). Lütfen kaydı bölerek yeniden yükleyin."** (48 MB, 64 kbps'de ~100 dakikalık sestir; normal muayene kayıtları bunun çok altındadır.)

### Tanıtım sitesi demo formu
IP başına **saatte en çok 5 istek**; fazlası sessizce reddedilir. Ad, hastane ve iletişim alanları boşsa gönderilmez.
