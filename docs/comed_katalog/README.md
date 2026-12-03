# COMED istem kataloğu ve eşleştirme sorunu

3 Aralık 2026 · dev.comed (dev arge, test ortamı). COMED'in kendi ekranları açılıp
(Tetkik İstem, Hizmet İstem, İlaç İstem) yüklediği listeler kaydedildi; oturum
bilgisine dokunulmadı, COMED'e hiçbir şey yazılmadı.

## Dosyalar

| Dosya | İçerik |
|---|---|
| `comed_katalog_dev_arge_2026-12-03.xlsx` | Özet, Ağaç, Hizmet, Tetkik - Laboratuvar, Tetkik - Radyoloji, İlaç sayfaları |
| `hizmet.csv` | 16.308 hizmet (katalog bölümü, kod, SUT, ad, işlem adı) |
| `tetkik_laboratuvar.csv` | 1.551 laboratuvar testi (ağaçtaki grup, LOINC, numune, tüp) |
| `tetkik_radyoloji.csv` | 1.612 radyoloji tetkiki (ağaçtaki başlık, grup, SUT, modalite) |
| `ilac.csv` | 22.676 ürün; 9.148'i "Temel ilaç" |
| `ozet.json` | Ağaç ve sayımlar |
| `eslestirme/vakalar.json` | 74 deneme vakası: doktorun söylediği ad → doğru katalog kalemi |
| `../../scripts/katalog_olcum.py` | Ölçüm: `python scripts/katalog_olcum.py --ayrinti` (bugünkü kod), `--aday` (öneri) |

## Ağaç (kalem sayısı)

- **Hizmet İstem → TÜM HİZMETLER (16.308):** Diğer Hizmet 6.349 · Ameliyat 5.696 ·
  Laboratuar 1.446 · Radyoloji 1.039 · Diş 559 · Fizik Tedavi 402 · Patoloji 324 ·
  Müdahale 225 · Muayene 186 · Yatış 40 · Konsültasyon 15 · Yoğun Bakım 12 ·
  Ameliyathane 8 · Kontrol Muayenesi 7 · CheckUp 0
- **Tetkik İstem → Laboratuvar (1.551):** Genetik 661 · Dış Laboratuvar 468 ·
  Mikrobiyoloji 119 · Biyokimya 112 · Allerji 65 · Hormon 44 · Hematoloji 22 ·
  Merkez Liste 15 · İmmünoloji 11 · Kan İstasyonu 10 · İlaç Düzeyleri 6 · diğerleri ≤ 4
- **Tetkik İstem → Radyoloji (1.612):** Girişimsel Radyoloji 248 · Röntgen 227 · MR 223 ·
  BT 218 · Anjio 177 · Diğer 152 · Nükleer Tıp 138 · USG 56 · Endoskopi 49 ·
  Renkli Doppler 45 · Skopi 32 · Kemik Dansitometri 13 · Diş 13 · Ekokardiyografi 13 ·
  Mamografi 5 · SFT 3
- **İlaç İstem:** Temel ilaç 9.148 · Tümü 22.676

## Sorun

Doktorun söylediği ad, katalogdaki adla nadiren birebir aynı:

1. **Ses hatası:** "Koraspin", "Neksiyum", "Alerjodil".
2. **Günlük dil / kısaltma:** "tam kan sayımı" → Hemogram, "TİT" → İdrar Tetkiki,
   "tiroid ultrasonu" → US. Tiroid, "EKG" → Elektrokardiyogram (12 derivasyonlu…).
3. **Birden çok makul kalem:** "Akciğer grafisi" (Tek Yön / İki Yön / P.A.),
   "Beyin MR" (kontrastlı / kontrastsız), "Troponin" (I / T).
4. **Hastaneye özgü katalog:** aynı tetkik başka hastanede başka kimlikte.

Bugünkü yöntem COMED'in arama kutusuna adı yazıp sonucu kurallarla eliyor. Ad
birebir geçmiyorsa aday hiç gelmiyor; aday gelmeyince seçecek bir şey de kalmıyor.

## Bugünkü kodun ölçümü (74 vaka)

| | Doğru ekledi | Doğru: eklemedi, sordu | Kaçırdı | Yanlış ekledi |
|---|---|---|---|---|
| Toplam | 28 | 9 | 36 | 1 |
| Temiz ad | 24 | – | 13 | – |
| Günlük dil | 2 | 3 | 19 | – |
| Ses hatası | – | – | 4 | – |
| Tuzak | 2 | 6 | – | 1 |

Ölçümde çıkan somut hatalar:

- **"Allergodil" → burun spreyi eklendi.** Arama yalnız "Temel ilaç" içinde yapılıyor;
  göz damlası temel listede değil, tek aday kalınca seçildi. Göz için istenmişse yanlış ilaç.
- **"Coraspin 100 mg", "Nexium 40 mg", "Lansor 30 mg", "Dikloron ampul" kaçtı.**
  `choose_drug` markadan sonraki ilk kelimeyi (Enterik, Mikropellet, IM) COLD/PLUS gibi
  "başka ürün" niteleyicisi sayıp eliyor.
- **"Arveles", "Aerius şurup" kaçtı.** Aynı ürünün 20/30'luk ambalajları
  ("film tabletlik blister ambalaj") tek ürün sayılmıyor.
- **Radyoloji neredeyse hiç eşleşmiyor.** Katalog adları "US. Tiroid", "MR, beyin,
  kontrastsız" biçiminde; doktorun "tiroid ultrasonu", "kontrastsız beyin MR"ı bulunmuyor.

## Öneri: önce aday bul, sonra seç

1. **Katalog kopyası** (hastane başına, düzenli yenilenir; eklenti doktorun oturumunda okur).
2. **Aday bulma:** yazım hatasına dayanıklı benzerlik (harf/ses) + küçük eşanlam
   sözlüğü (hemogram/tam kan, film→grafi, USG→US, EKO→ekokardiyografi) + ilaçta etken
   madde. Her istem için 10 aday. İlaçta "Tümü" listesi.
3. **Seçim (yapay zekâ):** doktorun cümlesi + 10 aday → "yalnız bu listeden seç ya da
   HİÇBİRİ"; uyduramaz.
4. **Karar:** emin → ekle; arada → doktora 2–3 seçenek; emin değil → ekleme, rapora yaz.
5. **Öğrenme:** doktorun seçimi hatırlanır.

İlk deneme (yalnız 2. adım, ham `rapidfuzz`, 20 kelimelik eşanlam):
**doğru kalem ilk 10 aday içinde 69/74.** Kaçanlar: "Şeker", "Beyin MR", "EKO"
(sözlük/yazım: katalogda "ekokardiografi"), etken maddeyle söylenen ilaçlar
("Siprofloksasin", "Parasetamol"; etken madde sütunu henüz aranmıyor). Hepsi
2. adımda düzeltilebilir.

## Açık sorular (konuşulacak)

- Ses tarafında: OpenAI diarize modeli ipucu metni (prompt) kabul etmiyor; ilaç adlarını
  sese değil, metin sonrası bu eşleştirmeye bırakmak daha sağlam görünüyor.
- "Akciğer grafisi" gibi belirsizlerde varsayılan mı (P.A.) seçilsin, doktora mı sorulsun?
- Doktora soru nerede çıksın: yan panelde aktarımdan önce mi, raporda mı?
- Katalog ne sıklıkla yenilensin; canlı hastanelerin kataloğu dev'den farklı mı?
