# Sık Sorulan Sorular, Kararlar ve Sürüm Geçmişi
_Güncellik: 4 Aralık 2026_

20 Ekim – 3 Aralık 2026 arasında ürün sahibi (Enes Aydın) ile geliştirici arasındaki yazışmalardan derlendi. Çelişen yerlerde en yeni bilgi ve 00_guncel_durum.md esas alındı. Cevaplar kısa tutuldu; ayrıntı için belirtilen dosyaya bakın.

## A) Sık sorulan sorular (müşterinin soruş biçimiyle)

### A1. Ürün ve genel çalışma

**S: "Tek cümleyle ne yapıyorsunuz?"**
C: Muayene konuşmasını kaydediyoruz; yapay zekâ bunu COMED muayene formuna, tanıya ve istemlere çeviriyor; eklenti doktorun açık COMED oturumuna birkaç saniyede yazıyor; kaydı ve imzayı doktor atıyor. Ayrıca doktora iletişim önerileri, hastaya sade özet, yönetime doktor skoru üretiyoruz (01).

**S: "Yapay zekâ konuşulmayan şeyleri uyduruyor mu?"**
C: Uydurmaması için tasarlandı: yalnız görüşmede geçen yazılır; doz, sıklık, ilaç/tetkik türü tahmin edilmez; emin olunmayan kalem eklenmez, "doktora bırakıldı" denir. COMED'in boş kabul etmediği zorunlu alanlarda yapay zekânın çıkardığı değer "AI doldurdu, kontrol edin", varsayılan değer "varsayılan" diye açıkça işaretlenir (06, 2.6).

**S: "Hastanenin bize iş listesi ya da hasta verisi göndermesi gerekiyor mu?"**
C: Hayır. Eklenti iş listesini doktorun kendi COMED ekranından okur.

**S: "Sunucunuz hastanemizin iç ağına erişiyor mu? VPN gerekir mi?"**
C: Hayır. Eklenti doktorun tarayıcısında, doktorun COMED oturumuyla çalışır; port ya da VPN gerekmez. Tek istisna LDAP girişidir (03).

**S: "Bilgi işlem, doktorların hangi adreslere gittiğini görür mü?"**
C: Yalnız `onenotes.ai`, `comed.onenotes.ai`, `comed-test.onenotes.ai` adreslerine HTTPS. Yapay zekâ servislerine bağlantıyı doktorun bilgisayarı değil sunucumuz kurar; hastane ağında görünmez.

**S: "Hangi hastane sistemleriyle çalışıyor?"**
C: Şimdilik yalnız COMED. Başka HBYS ayrı uyarlama ister. Yeni bir COMED hastanesinde bir kez test şart (06, 1.3).

**S: "Rakipleriniz kim, farkınız ne?"**
C: Dünyada Microsoft Dragon Copilot (eski Nuance DAX), Abridge, Ambience, Suki, Nabla, Heidi, Freed. Türkiye'de en yakını Tandem Health (İsveç; COMED ve Memorial entegrasyonunu "canlı" gösteriyor, ücretsiz paket + Pro ~125 €/kullanıcı/ay). Yerli: MediTechLabs AutoNote, AnkaKlinik, DocBrain, ccNote. Farkımız: yalnız not aktarmıyoruz, COMED'e muayene formunu, tanıyı, tetkik/hizmet/ilaç istemlerini gerçekten dolduruyoruz (Abridge'in Epic entegrasyonunun karşılığı bizde COMED); hastaneden API projesi gerekmiyor; kayıtlar Türkiye'de, destek Türkçe; hastanın kendi raporunu gördüğü uygulama rakiplerde yok (Abridge kendi hasta uygulamasını Ağustos 2025'te kapattı). Eksiklerimiz: iPhone uygulaması, hasta onayı kaydı, ses saklama süresi politikası.

**S: "Fiyatınız ne? Nasıl satıyorsunuz?"**
C: Fiyat henüz belirlenmedi; rakam vermeden önce Enes'e sorulmalı. Konuşulan model B2B (hastane öder): ücretsiz pilot (ör. 30 gün, 10–30 hekim, görüşme kotası), ardından aktif hekim başına aylık ücret ve adil kullanım kotası; büyük rakipler de önce pilot sonra koltuk başı yıllık sözleşmeyle satıyor. Sistem koltuk, kota, lisans tarihleri ve yönetici paneliyle bunu bugün destekliyor; faturalama ve otomatik "pilot sonu raporu" yok.

**S: "Tıbbi cihaz sayılır mı?"**
C: Risk olarak not edildi. Çizgi net: sistem yalnız taslak hazırlar, doktor onaylar ve imzalar; ilaç ve tetkik otomatik imzalanmaz. Regülasyon soruları Enes'e sorulmalı.

### A2. Demo, pilot, donanım

**S: "Bize nasıl demo yaparsınız?"**
C: Bizim test COMED'imizde: hastaneden hiçbir şey gerekmez; kayıt alınır, "COMED'e aktar" denir, dolan kart gösterilir (senaryo: 05, Bölüm 6). Hastanenin kendi COMED'inde pilot için gerekenler: COMED **test** ortamı adresi, test doktor hesabı (şifresini biz görmeyiz), sahte test hastası, eklenti için BT izni, kurum girişi için Microsoft onayı, gerçek görüşme yapılacaksa hukuk/KVKK onayı. **Gerçek ortamda gerçek hastayla demo yapılmaz.**

**S: "Pilot nasıl olmalı?"**
C: Öneri 2–4 hafta, 5–10 doktor; başarı ölçütü baştan yazılır (görüşme başına kazanılan süre, doktor memnuniyeti).

**S: "Hangi mikrofonu öneriyorsunuz?"**
C: Ekip DJI Mic Mini 2S (2 verici + 1 alıcı) kullanıyor: 12 gram, ~11 saat pil, içinde yedek kayıt. Bir verici doktorun yakasına, biri masaya hastaya dönük; cebe konmaz. Gürültü engelleme "Basic" ya da kapalı ("Strong" hastanın kısık sesini silebilir). Alıcı USB'de standart mikrofon olarak görünür, sürücü gerekmez. Tavan mikrofonu pahalı ve montaj gerektirdiği için düşünülmüyor. Mobilde telefon masanın ortasında durur.

**S: "Edge ya da Safari'de çalışır mı?"**
C: Henüz hayır; yalnız Chrome. Edge'e aynı paket kolayca yüklenebilir; Safari ayrı iş. Önce doktorların COMED'i hangi tarayıcıda açtığı netleşmeli.

**S: "iPhone uygulaması var mı?"**
C: Hayır; yalnız Android APK (elle kurulum). iPhone için Apple geliştirici hesabı (yıllık 99 USD) ve iPhone'da Microsoft girişi yapılacaklarda.

### A3. Giriş ve hesaplar

**S: "Doktorlar hastanenin kendi hesabıyla girebilir mi?"**
C: Evet; tek yol bu. Microsoft (Entra) canlıda; LDAP hazır ama beklemede. Doktora OneNotes şifresi verilmez (03).

**S: "Azure AD ile Entra farklı mı?"**
C: Aynı şey; 2023'te ad değişti. "Active Directory" derken binadaki sunucuyu kastediyorlarsa o LDAP yoludur.

**S: "Onay bağlantısı her hastane için mi gerekiyor?"**
C: Hayır, her **Microsoft kiracısı** için bir kez. Panel "Aynı kiracı: … onay bir kez verildiyse tekrar gerekmez" der.

**S: "Bir hastanede hem @mlpcare.com hem @medicalpark.com.tr kullanan doktorlar var."**
C: Şu an hastaneye tek alan adı ve tek kiracı girilebiliyor; birden fazlası yapılacaklarda.

**S: "LDAP için port kimin için açılıyor, benim IP'm mi?"**
C: Hayır, OneNotes sunucusu için (şifreyi AD'ye sunucu sorar). Bir kez açılınca doktor her yerden girer; test ve canlıya tek izin yeter (03).

**S: "Bilgi işlem 443'ü açtı ama 636'yı açmadı, ne demek?"**
C: 3 Aralık'ta açılan HTTPS (443), doktorların siteyi açması ve Microsoft girişi için yeterli. LDAP için 636 ayrı talep; açılana kadar "Bağlantıyı dene" "sunucuya ulaşılamıyor" der.

**S: "Doktorun adını biz mi yazıyoruz?"**
C: Hayır, yalnız e-posta. Ad önce e-postadan, sonra Microsoft/LDAP'tan, en sonda COMED'deki unvanlı adla kendiliğinden oturur.

**S: "Bir kişiyi kim yönetici yapar?"**
C: Yalnız admin ("Yönetici yap" ya da yönetici eklerken "Doktor olarak da kullansın"). Hastane yöneticisi kimseyi yönetici yapamaz; sunucu da engeller.

**S: "Microsoft giriş ekranında neden 'OneNotes' yazmıyor?"**
C: Microsoft uygulama adında "OneNote" geçmesine izin vermiyor; farklı ad yalnız Microsoft'un giriş/onay ekranında görünür.

**S: "Sunumda admin ve doktor olarak aynı tarayıcıda girebilir miyim?"**
C: Admin ayrı çerez kullanır, doktor oturumunu bozmaz. İki farklı doktor aynı anda olmaz; ayrı Chrome profili ya da gizli pencere kullanın.

### A4. Eklenti ve COMED aktarımı

**S: "COMED'e API ile mi bağlanıyorsunuz, yoksa ekrana tıklayan robot mu?"**
C: 12 Kasım'dan (v4) beri ekran doldurulmuyor; eklenti COMED ekranının arka planda kullandığı işlemleri doktorun açık oturumuyla çağırıyor (~4 sn). Bu Pusula'nın resmî açık API'si değil; risk 06, 1.3'te.

**S: "Eklentiye ayrıca şifre giriliyor mu?"**
C: Hayır; OneNotes'a bir kez kurum hesabıyla girilir, eklenti kendiliğinden bağlanır. OneNotes'tan çıkınca eklenti de çıkar; kayıt sürerken çıkış ertelenir.

**S: "Eklenti yanlış doktorun COMED'ine yazabilir mi?"**
C: Hayır. Her hesap bir kez "COMED'deki doktor benim" ile bir COMED doktoruna bağlanır; COMED'de başka doktor açıksa "COMED'deki doktor eşleşmiyor" çıkar, liste gizlenir, kayıt/aktarım kapanır, kart açılmaz (24 Kasım ve 2 Aralık'ta kapatılan açık; 06, 4.2).

**S: "Bir doktor başka doktorun hastasına kayıt alabilir mi?"**
C: Doktorun listesine yalnız kendi hastaları girer; yan panelde iş listesinde olmayan hastaya kayıt başlatılamaz. Var olan kaydın meslektaşın hastasına aktarılması engellenmez, Etkinlik'e "COMED doktoru" olarak düşer.

**S: "Bir hastanenin hesabı başka hastanenin COMED'inde çalışır mı?"**
C: Hayır, hastane–COMED kilidi var; eklenti uyarı verir, sunucu reddeder. Yeni hastanede COMED adresi mutlaka girilmeli, yoksa kilit çalışmaz.

**S: "Eklenti başka hastaneleri ele verir mi? Kodunu biri görebilir mi?"**
C: Her doktora yalnız kendi hastanesinin adresi gider; pakette hastane adı/adresi yok. Tarayıcıda çalışan her kod okunabilir (Google ve Microsoft için de), ama eklenti yalnız "söyleneni yapan el"; yapay zekâ talimatları, analiz ve COMED kuralları sunucuda. Web Store kodu bilerek anlaşılmaz yapmayı yasaklar.

**S: "Aynı kaydı iki kez aktarırsam çift kayıt olur mu?"**
C: Hayır; tanı, istem, ilaç, özgeçmiş "zaten vardı" diye atlanır, yalnız muayene formu güncellenir; imzalı belgeye dokunulmaz.

**S: "Aktarım 'bitti' dedi ama kart boş görünüyor."**
C: Büyük ihtimalle sayfa yenilenmedi; F5. Doktor o sırada kartta yazdıysa veri kaybolmasın diye eklenti yenilemez ve balonda kırmızıyla söyler (4.3.1'de düzeltilen eski hata: herhangi bir tuş yenilemeyi durduruyordu).

**S: "Panelde gördüğümle COMED'e giden aynı mı?"**
C: Evet, 24 Kasım'dan beri. Önceden ekran ile COMED ayrı raporlardan besleniyordu ve farklı tanı/vital çıkabiliyordu.

**S: "İlaç istemi e-Reçete mi?"**
C: Hayır; hastane içi İlaç İstem. e-Reçete akışı yazılmaz (doğrulanmalı). İmza doktorda.

**S: "COMED listesinde karşılığı olmayan bir şey söylenirse?"**
C: Kaybolmaz; öyküye "Özgeçmiş (HBYS listesinde yok)" başlığıyla yazılır (diyet, kan nakli, bazı ilaçlar).

**S: "Eklenti neden zaman zaman mağazaya yeniden yükleniyor?"**
C: Sunucu güncellenince web paneli hemen yenilenir; eklentinin kodu doktorun bilgisayarında durur ve yalnız mağaza sürümüyle güncellenir. İnceleme birkaç saat – 3 gün; yeni izin eklenirse (ör. "identity") mağaza gerekçe ister. Her küçük düzeltmede değil, testler bitince bir kez gönderilir (her gönderim incelemeyi sıfırlar). Sunucu, eklenti ve mobil aynı sürüm numarasını taşır.

### A5. Veri, güvenlik, altyapı

**S: "Hangi portlar açık?"**
C: Dışarıya yalnız 80 (hemen 443'e yönlendirir) ve 443; ikisi de yalnız Cloudflare'e açık, sunucuya IP ile doğrudan bağlanılamaz. Paneller port ile değil adresle ayrılır. Uygulama ve veritabanı portları kapalı; sunucu yönetimi yalnız anahtarla.

**S: "Cloudflare ne sağlıyor?"**
C: DNS, saldırı süzme ve sunucu adresini gizleme, SSL "Full (strict)", her zaman HTTPS, en düşük TLS 1.2, robot doğrulaması (Turnstile). Klinik sayfalar önbelleğe alınmaz. (Test adresinin "comed-test" diye tireli olmasının nedeni Cloudflare'in ücretsiz sertifikasının tek seviyeli alt adresleri kapsaması.)

**S: "DNSSEC açık mı?"**
C: Cloudflare'de açıldı; tam etkinleşmesi için alan adı kayıt firmasında bir kayıt gerekiyor, 1 Aralık'ta Gürkan Bey'in onayına iletildi; son durum doğrulanmalı. HTTPS ve HSTS zaten var, DNSSEC ek katman.

**S: "Hangi güvenlik testleri yapıldı?"**
C: Birden çok tur "saldırgan gözüyle" test (17 Kasım – 2 Aralık), 190 denemelik izolasyon matrisi, 53/53 canlı uçtan uca test, beş hastaneli 63/63 senaryo, bağımsız denetçinin 564 testi; 660'tan fazla otomatik test. Sertifika (ISO 27001, bağımsız sızma testi raporu) yok (02, Bölüm 9).

**S: "Çıkış yapınca oturum sunucuda da iptal oluyor mu?"**
C: Hesap kapatma, silme, hastane kapatma bütün oturumları anında iptal eder. Normal "Çıkış" kartı yalnız cihazdan siler; sunucuda iptal yapılacaklarda (denetçinin açık maddesi). Kart çalınmadıkça etkisi yok.

**S: "Yönetim Merkezi'ne IP kısıtı var mı?"**
C: Henüz yok (robot doğrulaması ve deneme sınırı var); izinli IP yapılacaklarda. Doktor ve yöneticiler için IP sınırı yok, her yerden girerler.

**S: "Test ortamında gerçek hasta verisi var mı?"**
C: Hayır; şu ana kadar canlıda da yalnız test verisi var. Gerçek veri gelince canlıdan teste kopyalama durur.

**S: "Hasta mobil uygulaması var mı?"**
C: Var (T.C./hasta no + doğum tarihi + SMS kodu, hasta kendi raporunu görür), ama SMS sağlayıcısı bağlı değil, sabit test koduyla çalışıyor; gerçek hastaya açılmadı. SMS sağlayıcısı (Netgsm, İleti Merkezi gibi) bağlanmalı (01).

**S: "Ekip içinde kim admin? Yeni çalışana ayrı hesap var mı?"**
C: Şu an tek, ortak admin hesabı. Kişiye özel admin hesapları (kimin ne yaptığı ayrı görünsün, ayrılan kişi tek tuşla kapansın, yetki sınırlansın) planlandı; durumu doğrulanmalı.

### A6. Bu Asistan

**S: "Bu asistan nasıl çalışıyor?"**
C: Admin panelinde "Asistan"; Claude Opus 5.5 ile, bu bilgi bankasından cevap verir. Geliştiricinin kişisel sohbetine ya da notlarına bağlı değildir; kod, şifre, anahtar ve sunucu erişim bilgisi içermez. Maliyet ve ayarlar: 00.

**S: "Asistan panelde işlem yapabilir mi?"**
C: Hayır, yalnız anlatır. Plan aşamalı: (1) kişiye özel admin hesapları, (2) bilgi bankası, (3) anlatan asistan, (4) onaylı işlem yapan asistan — önce ne yapacağını gösterir, kişi "Onayla"ya basmadan hiçbir şey yapmaz, iş kişinin adıyla Etkinlik'e düşer. Kod değiştirmek hiçbir aşamada yok.

## B) Alınan kararlar

| Tarih | Karar | Neden |
|---|---|---|
| Ekim başından beri | **İmza ve silme asla sistemde değil;** Kaydet/İmzala hep doktorda | Klinik ve hukuki sorumluluk doktorda |
| 20 Eki | COMED'e ve canlı sistemlere şifreyi geliştirici değil Enes girer | Güvenlik |
| 20 Eki | Her geliştirme turundan önce çalışan sürüm "mvp" yedek dalına alınır | İzinsiz eşitleme yüzünden geri dönüş yaşandı |
| 22 Eki | **Tahmin yok:** doz, sıklık, ilaç/tetkik türü uydurulmaz; söylenmeyen marka eki seçilmez | "Parol" denince Parol Cold seçiliyordu; hasta güvenliği |
| 22 Eki | Önce kalite, maliyet sonra | "Çok iyi çalışsın, maliyet sonra düşer" |
| 22 Eki | Testler gerçek senaryoyla (uydurma diyalog, canlı sunucu, test COMED'i), paket üretmeden önce | "Binlerce testten geçti" denen sürüm ilk denemede bozulmuştu |
| 26 Eki | Her istem tek ekrana: EKG/EKO hizmete, tahlil ve grafi tetkike | Çift kayıt ve karışıklığı önlemek |
| 5 Kas | Mağaza ve gizlilik metinlerinde COMED adı geçmez | Marka ve ilişki hassasiyeti |
| 10 Kas | Ürün adı Klinot → **OneNotes** | Marka kararı |
| 10–11 Kas | Geçici ortam (Render) bırakıldı; **Huawei İstanbul**'da tek sunucu, PostgreSQL | KVKK (veri Türkiye'de), kalıcı veri |
| 10 Kas | Kayıtlar süresiz saklanır; silme sözleşmeye göre | Test süreci |
| 11 Kas | Alan adları `onenotes.ai` ve `comed.onenotes.ai` (Gürkan Bey) | Şirket kararı |
| 11 Kas | Bilgi işleme yazarken onay istenmez, bilgi verilir; iç işler ve rakamlar eklenmez | Enes'in iletişim tercihi |
| 11 Kas | Yapay zekâ anahtarlarını yalnız Enes girer; anahtar/şifre sohbete, Git'e, Teams'e yazılmaz (test şifreleri telefonla ya da yüz yüze) | Güvenlik |
| 11–12 Kas | COMED'e yazma ekran tıklamadan COMED işlemlerine geçti (v4) | Hız (107 sn → ~4 sn), sağlamlık |
| 12 Kas | İş modeli B2B; hesabı biz veririz, lisans/koltuk/kota bizde | "Kontrol bizde olmalı" |
| 12 Kas | Yapay zekâ servis adı, token, maliyet doktor ekranında yok; yönetici raporu doktora gösterilmez | Rekabet, kopyalanma riski, gereksiz bilgi |
| 12 Kas | OneNotes balonu COMED'de ve doktor panelinde hep görünür | Doktor bağlantı durumunu her an görmeli |
| 12 Kas | Hastane–COMED kilidi öncelikli iş | Bir hastanenin hesabı başka hastanede çalışmamalı |
| 12 Kas | Yönetici koltuk, kota, lisans, COMED adresini değiştiremez; yönetici hesabıyla eklenti/mobil/doktor paneline girilemez | Kontrol bizde; roller karışmasın |
| 12 Kas | Regülasyon, KVKK ve onam Enes'in alanı; hastadan ses kaydı onamı alınacak | Enes bu süreci yönetiyor |
| 12 Kas | Eklenti mağazaya testler bitince bir kez gönderilir | Her gönderim incelemeyi sıfırlıyor |
| 13 Kas | v4.0.4 "MVP" olarak donduruldu | Pilot için sabit sürüm |
| 13 Kas | Doktor yalnız kendi hastalarını görür, başka doktorun hastasına kayıt alınmaz (24 Kasım'da aktarım için yumuşatıldı: aktarım engellenmez, Etkinlik'e düşer) | "Başkasınınki olmasın" |
| 13 Kas | Kurum girişinde Microsoft öncelikli, LDAP yedek; Microsoft kaydının ileride OneNotes kiracısına taşınması | Port gerektirmez; MLP'ye bağlı kayıt başka hastanelere verilemez |
| 17 Kas | "COMED eşleşmesini sıfırla" yöneticiden kaldırıldı, yalnız admin | Yanlış eşleşmeyi yalnız biz düzeltelim |
| 17 Kas | Sağlayıcı adları ve maliyet yalnız admin panelinde; herkese açık dosyalardan silindi | Ticari bilgi, rekabet |
| 17–18 Kas | Hasta girişindeki sabit test kodu SMS sağlayıcısı gelene kadar açık; gerçek hastadan önce kapanacak | Yalnız test hastaları var |
| 18 Kas | Genel IP hız sınırı yok, yalnız giriş sayfalarında | Hastanede yüzlerce doktor tek IP'den çıkar |
| 18 Kas | **Doktor asla sırada beklemez;** "analiziniz sırada" ekranı yok | Sıra mesajı sorunu çözmez, saklar |
| 18 Kas | Önce hat genişler, sonra paralel iş artar | Dar hatta paralellik tıkanıklığı artırır |
| 18 Kas | Eklentinin COMED adresleri sunucudan ("Eklenti ayarları") yönetilir | Her yeni hastanede mağazaya paket yüklememek |
| 18 Kas | Tanıtım sitesi 2.0 (rakibin metni/görseli kopyalanmadan) | Site eskiydi; telif riski yok |
| 18–19 Kas | Hasta oturumu ve her görüşme kaydedildiği hastaneye bağlı | Aynı numaralı hastalar ve taşınan doktorlar karışmasın |
| 19 Kas | Biten iş sormadan yayınlanır, MVP yedek dalı güncellenir | Enes'in kalıcı talimatı |
| 22 Kas | Sunucu hattı 50 Mbit/s, kullandıkça öde (Gürkan Bey onayı) | Darboğaz yükleme hızıydı; sabit tarife pahalı |
| 22 Kas | Doktor girişi Microsoft Entra ile | Şifre bize gelmiyor, port gerekmiyor |
| 24 Kas | Doktor paneli = COMED'e giden bilgi (tek kaynak) | Panel ile COMED'de farklı tanı/vital görüldü |
| 24 Kas | Eklenti, hesap ile COMED'deki doktor eşleşmezse durur | Yanlış doktorun COMED'ine yazma riski |
| 24 Kas | Doktor yalnız e-postayla eklenir; lisans başlangıç+bitiş; iki "Sınırsız" anahtarı; "0 = sınırsız" kalktı | PoC öncesi 30 maddelik liste |
| 25 Kas | Yeni zorunlu alan listesi; geçmeyeni AI doldurur ve işaretlenir; nabız zorunlu değil | Uydurma görünen "nabız 100" hasta güvenliği riskiydi |
| 25 Kas | Doktora ham hata ve API adresi gösterilmez | Kafa karışıklığı, bilgi sızıntısı |
| 25 Kas | Doktorlar yalnız kurum hesabıyla girer | "Hep Entra ile devam" |
| 25–26 Kas | Sistem Cloudflare arkasında; sunucu yalnız Cloudflare'den erişilir | Robot doğrulaması, saldırı süzme, adres gizleme |
| 26 Kas | Tek giriş/tek çıkış: OneNotes oturumu yoksa eklenti bağlı kalmaz | Ortak bilgisayarda ad asılı kalıyordu |
| 26 Kas | İlk eşleşmede doktor "COMED'deki doktor benim" ile bir kez onaylar | Ortak bilgisayarda hesap kayması |
| 26 Kas | **Test ve canlı ayrıldı;** önce test, sonra canlı; iki ayrı eklenti ("OneNotes" / "OneNotes TEST") | 24 Kasım'da panel 20 dakika bozuldu; doktor yanlışlıkla teste geçmesin |
| 27 Kas | Bağımsız denetçiye sınırlı sunucu hesabı, kaynak kopyası ve test hesapları | Gürkan Bey'in bağımsız kabul testi talebi |
| 30 Kas | Rol tabanlı tek giriş (Doktor, Hastane Yöneticisi); yönetici rolünü yalnız admin verir; asistan rolü ertelendi | Gürkan Bey: "bir hesapta roller olur" |
| 30 Kas | **Admin paneli her zaman ayrı** (giriş, şifre, çerez, menü) | Enes'in kesin talimatı |
| 30 Kas | Yöneticiler de şifresiz; ses izni üç kademe; koltuğa yönetici-doktorlar dahil | KVKK, hastane kontrolü, faturalama mantığı |
| 1 Ara | Şifreyle giriş tamamen kapandı (admin hariç); kayıtlı olmayan e-postaya şifre kutusu açılmaz | "Şifre yeri hiç çıkmasın" |
| 1 Ara | Paneldeki onay kutuları aç/kapa anahtarı oldu | Tutarlı arayüz |
| 2 Ara | Sunucu saati Türkiye saati | Saatler 3 saat geri görünüyordu |
| 2 Ara | Hastane başına Microsoft ya da LDAP; giriş ekranı önce kişinin hesabına bakar | Gürkan Bey: bazı hastaneler LDAP ister |
| 2 Ara | LDAP'ta bilgi işlemden yalnız 2 madde istenir | Hastanelerden az ve basit şey istemek |
| 2 Ara | Asistan geliştiricinin hafızasına bağlanmaz; ayrı, temiz bilgi bankası | İç notlarda sunucu bilgisi var |
| 3 Ara | Mağazada 4.4.2 yayında | Eşleşme ve kart açma kilidi bu sürümde |
| 3 Ara | **LDAP beklemeye alındı, öncelik Entra** | 636 izni ayrı iş; MLP Entra kullanıyor |
| 3–4 Ara | PoC süresince canlıda ve mağazada değişiklik yapılmadı; PoC bitince (4 Ara) 4.5.0 mağazaya gönderildi, Asistan canlıya alındı | Süren PoC'yi riske atmamak |

## C) Sürüm zaman çizelgesi (kısa)

| Tarih | Sürüm | Ne geldi |
|---|---|---|
| ≤ 26 Eki | v2.x (Klinot) | Ekran doldurmalı COMED aktarımı; ilaç (Parol Cold kuralı) ve tetkik istemi; her istem tek ekrana |
| 5–6 Kas | v3.0.0 | Eklenti Web Store'da liste dışı; listede olmayan özgeçmiş öyküye |
| 10–11 Kas | OneNotes v3.0.x | Yeni ad; doktor panelinden kayıt; Huawei İstanbul, PostgreSQL, gece yedeği |
| 12 Kas | v4.0.x | COMED işlemleriyle aktarım (~4 sn); Yönetim Merkezi; hastane–COMED kilidi; hastane yöneticisi paneli |
| 13 Kas | v4.1.0 | Eklenti yan paneli; Microsoft girişi canlıda; "yalnız kendi hastaları" |
| 17–18 Kas | v4.1.3–4.1.11 | Microsoft girişi doğrulandı; "Görüşmeler ve verimlilik"; Eklenti ayarları; hasta oturumu hastaneye bağlı; tanı tarafı |
| 19–21 Kas | v4.2.0 | Yeni marka; görüşme hastanesinde kalır; 190 denemelik izolasyon testi |
| 22–23 Kas | — | 50 Mbit/s, iş havuzu 64, çift ses isteği ve tekrar indirme giderildi; kritik güvenlik düzeltmesi |
| 24–25 Kas | v4.2.1 | Panel = COMED; doktor eşleşme kilidi; lisans/Sınırsız; ses izinleri; gölge fare; zorunlu alanlar ve "AI doldurdu"; Cloudflare + Turnstile |
| 26 Kas | v4.2.2 | Tek çıkış; "COMED'deki doktor benim"; **test ortamı kuruldu** |
| 30 Kas | — | Rol tabanlı tek giriş `/giris`; admin ayrı; üç kademe ses izni; hastane silme |
| 1 Ara | v4.3.0 | Şifresiz giriş; Giriş denemeleri; "Görüşmede" canlı durumu; S1/S2/S3; 8 açık kapatıldı |
| 2 Ara | v4.3.1, v4.4.0–4.4.2 | Türkiye saati; mobilden "Görüşmede"; LDAP; COMED doktor denetimi her sekmede, kart yalnız bağlı doktorun oturumunda |
| 3 Ara | eklenti 4.4.2 mağazada; 4.5.0 hazır | Hastane ağından HTTPS açıldı (636 hariç); LDAP beklemede |

## D) Eskimiş bilgiler (güncel diye söylenmemeli)

- "Eklenti COMED ekranını tıklayarak dolduruyor" → v3 ve öncesi; v4'ten beri COMED işlemleri.
- "Veriler Render'da, her güncellemede sıfırlanıyor" → 11 Kasım'dan beri Huawei İstanbul.
- "Doktor eklentiye/panele OneNotes kullanıcı adı ve şifresiyle girer", "yönetici şifre sıfırlar, giriş bilgileri CSV" → 1 Aralık'tan beri yalnız kurum hesabı.
- "Giriş adresleri /doctor/login, /hastane/login" → tek giriş `/giris`.
- "Yeni COMED adresi için yeni eklenti sürümü gerekir" → 18 Kasım'dan beri Eklenti ayarları.
- "Başka doktorun hastasına hiçbir işlem yapılamaz" → bugünkü kural 06, 4.2.
- "Analiz maliyeti ~0,1 $ / gerçek maliyet panelin 3–4 katı" → 3 Aralık ölçümü ≈ 0,08 $, panel doğru.
- "Sunucu hattı 1 Mbit/s, ~30 doktor sınırı", "iş havuzu 8" → 22 Kasım'dan beri 50 Mbit/s ve 64.
- "Ayrı test sunucusu yok" → 26 Kasım'dan beri comed-test.onenotes.ai.
- "Etkileşim sorgusu cevap vermezse ilaç eklenmez" → hata durumunda ilaç eklenir, "İlacı kontrol edin" notu düşer.
- "EKO = Transözofageal ekokardiyografi" kuralı → yalnız test kataloğuna özgü; sunumda kural gibi anlatılmaz.
- "Robot doğrulaması doktorun e-posta adımında yok" → kodda her adımda (e-posta ve şifre) çalışıyor.

## E) Ürün sahibinin tercihleri (özet)

- Basit anlat: önce sonuç, sonra gerekçe; teknik terimi günlük benzetmeyle aç; tablo ve madde listesi.
- Dışarıya söylenen her cümlenin arkasında ölçüm olmalı ("beni mahcup etme"); denenmeyen "denenmedi", tahmin "tahmin" diye söylenir.
- Yöneticiye ve bilgi işleme gidecek metinler kopyala-yapıştır hazır olmalı; onay istenmez, bilgi verilir; bizim tarafın işleri ve rakamlar gerekmedikçe yazılmaz.
- Doktor deneyimi kutsal: doktor beklememeli, hata görmemeli; çözümler genel olmalı, tek hastaneye yama değil.
- Tutarlılık önemli: çelişen iki cevap fark edilir; yanlış hemen kabul edilip düzeltilir.
