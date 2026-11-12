# OneNotes (API'li) — Yapılacaklar

Son güncelleme: 12 Kasım 2026

## Bitti
- [x] COMED'e API ile aktarım (muayene, sistem sorgulama, tanı, tetkik, radyoloji, ilaç, özgeçmiş, soygeçmiş, düşme riski)
- [x] Balon (widget) her zaman görünür
- [x] İstek kaydedici (kara kutu) varsayılan kapalı
- [x] Kod OneNotes reposuna taşındı (`v4` dalı)
- [x] Şikâyet "Başlangıç Tarihi" siliniyordu — kök neden bulundu ve düzeltildi
      (eklenti kimlik paneli için sayfadaki ilk "x"e basıyordu; kimlik artık COMED API'sinden)
- [x] Aktarım bitince kart kendiliğinden yenilenir; balon ne eklendiğini satır satır yazar
- [x] Yönetim Merkezi (bizim için): hastane ekle, lisans süresi, doktor koltuğu, aylık görüşme hakkı,
      doktor ekle / toplu ekle (CSV), şifre üret / sıfırla, hesabı kapat, etkinlik kaydı, demo talepleri
- [x] Doktor şifreleri veritabanında gizlenmiş (hash); hatalı girişte 5 dk kilit
- [x] onenotes.ai tanıtım sayfası + doktor girişi + boş doktor paneli
- [x] Yeni logo (haç yok: konuşma balonu + ses dalgası)
- [x] Doktor/mobil tarafında yapay zekâ servisi, token, maliyet görünmüyor; /health ve /docs kapalı;
      eski şifresiz analiz uçları yalnız yönetici

## Sırada
1. [ ] Eklenti popup'ı: sade OneNotes başlığı, yalnız kullanıcı adı/şifre girişi;
       taslak temizle, hız kaydırıcısı, iz kaydı düğmesi kaldırılacak
2. [ ] Hesap kilidi: OneNotes hesabı ↔ doktorun COMED kimliği (ilk aktarımda bağlanır)
3. [ ] Her hastanenin COMED adresi panelden (eklenti bütün *.comed.mlpcare.com adreslerinde çalışır)
4. [ ] Eklentiden eski ekran-doldurma kodunun çıkarılması (eklenti yalnız kurye kalsın)
5. [ ] Canlı paket temizliği (localhost, /dev, otomatik yenileme çıkar) + paketleme betiği
6. [ ] Sürüm 4.0.0, sunucuya (comed.onenotes.ai) yayın, canlıda uçtan uca test
7. [ ] Chrome Web Store'a liste dışı yükleme (önce 3.0.1 incelemesi iptal — sende)

## İsteğe bağlı
- [ ] Demo: hazır demo kaydını yeni hastanenin test hastasına aktarma
