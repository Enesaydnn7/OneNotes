# OneNotes (API'li) — Yapılacaklar

Son güncelleme: 13 Kasım 2026 · Canlı sürüm: v4.1.0 · MVP dalı/etiketi: v4.0.4

## Bitti
- [x] COMED'e API ile aktarım (muayene, sistem sorgulama, tanı, tetkik, radyoloji, ilaç, özgeçmiş, soygeçmiş, düşme riski)
- [x] Balon her zaman görünür; aktarımda ne eklendiğini satır satır yazar
- [x] Aktarım bitince COMED kartı kendiliğinden yenilenir ("Kart yenileniyor" → "Kart yenilendi")
- [x] Şikâyet "Başlangıç Tarihi" siliniyordu — kök neden bulundu ve düzeltildi
      (eklenti kimlik paneli için sayfadaki ilk "x"e basıyordu; kimlik artık COMED API'sinden)
- [x] İstek kaydedici (kara kutu) kapalı
- [x] Kod OneNotes reposunda; eski sürüm `v3.0.1` etiketiyle saklı
- [x] Yönetim Merkezi (bizim için): hastane, lisans süresi, doktor koltuğu, aylık görüşme hakkı,
      doktor ekle / toplu ekle (CSV), şifre üret / sıfırla, hesabı kapat, etkinlik kaydı, demo talepleri
- [x] Doktor şifreleri gizlenmiş (hash) olarak veritabanında; hatalı girişte 5 dk kilit
- [x] onenotes.ai tanıtım sayfası + doktor girişi + boş doktor paneli
- [x] Yeni logo (haç yok)
- [x] Doktor/mobil tarafında yapay zekâ servisi, token, maliyet görünmüyor; /health ve /docs kapalı
- [x] Eklenti penceresi sade: yalnız OneNotes girişi, bağlı doktor/hastane, çıkış
- [x] COMED doktoru takibi: hesap ilk aktarımdaki doktora bağlanır; başka doktorun hastası
      engellenmez ama Yönetim Merkezi'ne düşer (hesap paylaşımı görülür)
- [x] Özgeçmiş/Soygeçmiş boşsa "Özellik Yok", soygeçmiş eklendiyse "Görüldü" (API ile, canlıda doğrulandı)
- [x] Eklenti bütün MLP COMED adreslerinde (*.comed.mlpcare.com) çalışır; kart adresi doktorun
      hastanesinin Yönetim Merkezi'nde girilen COMED adresinden üretilir
- [x] Eski ekran-doldurma kodu eklentiden çıkarıldı (3622 → ~1080 satır); eklenti yalnız kurye
- [x] Mağaza paketi betiği (`scripts/build_extension.py`), sürüm 4.0.0, APK
- [x] Canlıda varsayılan yönetici şifresi reddediliyor; sunucuya güçlü şifre yazıldı
- [x] Bütün testler sunucudaki PostgreSQL'de geçti; v4.0.0 canlıya alındı
- [x] Hastane–COMED kilidi: hesap yalnız kendi hastanesinin COMED adresinde çalışır (v4.0.3)
- [x] Hastane yöneticisi hesabı (`/hastane`, v4.0.4): başhekim / bilgi işlem yalnız kendi
      hastanesinin doktorlarını açar, toplu ekler, şifre sıfırlar, kapatır; kendi kullanımını ve
      etkinliğini görür. Koltuk, kota, lisans, COMED adresi yalnız bizde. Yöneticiyi biz açarız
      (Yönetim Merkezi > Hastane yöneticileri)
- [x] GitHub'da `MVP` dalı ve `v4.0.4-mvp` etiketi (13 Kasım 2026)
- [x] Kurumsal giriş (LDAP / AD, v4.1.0): şifre bizde değil; hesap açma/kapama, grup, onay bekleyen
      hesap, "Bağlantıyı dene". Yerelde gerçek MLP dizininde doğrulandı
- [x] Eklenti yan paneli (v4.1.0): iş listesi, kartta kayıt → analiz → COMED'e aktar

## Sırada
0. [ ] **Kurum hesabıyla giriş (Microsoft) — kod hazır, canlıda.** Kalan: OneNotes uygulama kaydı
       (docs/KURUM_GIRISI_MICROSOFT.md 1. adım), sunucuya MICROSOFT_CLIENT_ID/SECRET, MLP bilgi
       işleminin onay bağlantısına tıklaması. Sonra MLP'de gerçek deneme
0. [ ] (Yedek yol) Canlıda LDAP: MLP bilgi işlem, sunucunun dizin sunucusuna (LDAPS 636) erişimini
       açmalı; sertifika MLP'nin kendi CA'sından (mlpcare-MLP-CA01-CA) → kök sertifika PEM'i
       hastane ayarına girilecek. Alternatif: Microsoft ile giriş (Entra ID, internetten çalışır;
       uygulama kaydı gerekir)
0. [ ] Mağazaya v4.1.0: yeni izin (`sidePanel`) uyarı çıkarmaz; gizlilik sekmesinde mikrofon/ses
       kaydı beyanı kontrol edilmeli
1. [ ] Chrome Web Store'a v4.0.0 yükleme (liste dışı) — önce 3.0.1 incelemesini iptal et (sende)
2. [ ] Göztepe test doktorunun canlı şifresi hâlâ "1" → Yönetim Merkezi'nden sıfırla
3. [ ] MLP dışı COMED kurulumları (*.comed.mlpcare.com dışında adres) için eklentiye yeni adres izni gerekecek

## İsteğe bağlı
- [ ] Demo: hazır demo kaydını yeni hastanenin test hastasına aktarma
