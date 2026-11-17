# OneNotes — Doktor-Hasta Görüşmesi Platformu

Doktor-hasta görüşmesini sesten yazıya çevirip Gemini ile analiz eden, çıkan
muayene formu taslağını bir Chrome köprüsüyle hastanenin **COMED** sistemine
dolduran platform. Web paneli + Flutter mobil uygulama + Chrome eklentisi.

---

## 0. ÖNCE BUNU OKU — DOĞRU DİZİN

**Gerçek proje dizini:**
```
C:\Users\enes.aydin1\Documents\ChatGPT\OneNotes
```

Bu repo, `Enesaydnn7/Doktor-hasta-Gorusmesi` reposunun `main` dalının
10 Kasım 2026 hâlinden (commit `75c32ec`, v3.0.0 + doktor paneli ses kaydı)
geçmişsiz kopyalandı ve ürün adı her yerde **OneNotes** yapıldı.
Eski geçmiş ve eski konuşma dökümleri o repoda kalır.

**Repo:** `github.com/Enesaydnn7/OneNotes` (private)
**Canlı:** `https://comed.onenotes.ai` (Huawei Cloud İstanbul sunucusu, Docker + PostgreSQL)

---

## 0.5 v4.0.0 — API'li OneNotes (12 Kasım 2026) — GÜNCEL DURUM BURADA

Aşağıdaki eski bölümler (ekran doldurma, DOM kuralları) tarih için duruyor.
**v4'te eklenti COMED ekranını doldurmaz.** Yapılacaklar: `docs/YAPILACAKLAR.md`.

### Akış
doktor onenotes.ai'den girer → eklentiye aynı kullanıcı adı/şifre (veya panel
açıkken otomatik bağlanır) → COMED'i açar, iş listesi panele düşer → kayıt →
"COMED'e aktar" → sunucu `comed_api.plan_next` ile turları planlar, eklenti
çağrıları doktorun açık COMED oturumunda yürütür (`page_trace.js` yürütücüsü,
izin listesi; sign/delete yasak, autoSign=false) → kart kendiliğinden yenilenir,
balon ne eklendiğini satır satır yazar. Ayrıntı: `docs/COMED_API_MAP.md`.

### Hesaplar ve Yönetim Merkezi (`/admin/yonetim`, `console.py`)
- Tablolar: `hospitals` (lisans bitişi, doktor koltuğu, aylık görüşme hakkı,
  COMED adresi), `doctor_accounts` (PBKDF2 şifre özeti, aktif, `comed_user_id`,
  `tokens_valid_after`), `activity_log` (login/analysis/transfer/admin/comed_lock/lead),
  `comed_api_runs` (aktarım turlarının durumu — bellekte değil, çok süreç güvenli).
- Şifre yalnız üretildiği an bir kez gösterilir; sıfırlama/kapatma açık
  oturumları hemen düşürür. 5 hatalı girişte 5 dk kilit.
- İlk kurulumda `DOCTOR_ACCOUNTS_JSON` (yoksa varsayılan test doktoru) DB'ye alınır.
- COMED doktoru: ilk aktarımda `visit.doctorId` hesaba yazılır; başka doktorun
  hastasına aktarım engellenmez, Etkinlik'e düşer ("COMED'i sıfırla").
- Hastane yöneticisi (`hospital_managers`, rol `manager`, çerez `onenotes_hastane`):
  `/hastane` paneli aynı `console.html`/`console.js`'i "hospital" kipinde kullanır
  (API `/hastane/api/*`). Yalnız kendi hastanesi; başka hastanenin doktoru 404.
  Koltuk sınırı geçerli. Eklentiye/mobile/doktor paneline giremez. Yöneticiyi
  biz açarız: `/admin/api/yonetim/hospitals/{id}/managers`.
- Kurumsal giriş (v4.1.0, `ldap_auth.py`): `hospitals.login_mode='ldap'` + `ldap_url`,
  `ldap_user_format` (`{user}@mlpcare.com`), `ldap_base_dn`, `ldap_group`, `ldap_auto_join`,
  `ldap_ca_pem`. Doktor hesabı şifresiz (`password_hash='!ldap'`), adı küçük harf kısa ad.
  `auth.giris_adi` "ALAN\ad"/"ad@alan" biçimini çevirir; login uçları oturumu hesaptaki
  ada açar. Dizine ulaşılamazsa (`DizinHatasi`) kilit sayacı artmaz. `ldap_auto_join`:
  bilinmeyen kişi dizinde doğrulanırsa KAPALI + `pending` hesap açılır (aynı dizini paylaşan
  tek hastane varsa). Canlı sunucu MLP iç ağına (DC 10.134.194.200) ulaşamıyor — yerelde
  `ldaps://VDL-DC001.mlpcare.com:636` çalışıyor (Windows MLP CA'ya güveniyor).
- Kurum hesabıyla giriş — Microsoft (`sso.py`, `docs/KURUM_GIRISI_MICROSOFT.md`):
  `login_mode='microsoft'`, `sso_domain`/`sso_tenant_id` (alan adından Microsoft'a sorulur).
  `/auth/microsoft/start|callback|consent`. **Canlıda çalışıyor (17 Kasım 2026).** Uygulama
  kaydı "Comed.OneNotes", MLP kiracısında, çok kiracılı (client id 7690b6e5-…); diğer
  hastaneler yalnız onay bağlantısına tıklar. `MICROSOFT_CLIENT_ID/SECRET`, `PUBLIC_BASE_URL`
  sunucu .env'inde. Hesap adı = kurum e-postası, `password_hash='!sso'`, `sso_subject`=kiracı:oid
  ilk girişte bağlanır. İmza RS256 saf Python (ek kütüphane yok).
  Giriş (web/eklenti/mobil) yalnız e-postayla başlar: `auth.giris_yontemi` alan adına bakar,
  kurum e-postası Microsoft'a gider, şifreli hesapta ikinci adımda şifre sorulur.
  Kurum hesabı oturumu `DIRECTORY_SESSION_DAYS` (7) dolunca düşer → Microsoft'ta yeniden doğrulanır.
  Kurum e-postası şifreli şubeye eklenemez (400).
- Canlıda (DATABASE_URL varken) `ADMIN_PASS` varsayılansa yönetici girişi reddedilir.
  Sunucudaki şifre: `ssh enes@213.250.146.158 "sudo grep ADMIN_ /opt/onenotes/app/.env"`.

### Hastane yöneticisi (/hastane)
İzler: doktorlar, etkinlik, "Görüşmeler ve verimlilik" (`/hastane/api/records`, ses, AI epikriz,
yönetici raporu; servis/maliyet yok). COMED kimliğini sıfırlama yalnız Yönetim Merkezi'nde.

### Dış yüzey
Güvenlik başlıkları `main.security_headers` (CSP, HSTS, DENY, nosniff); oturum çerezleri
`config.COOKIE_SECURE` (https'te açık). Hasta test kodu 000000 varsayılan kapalı
(`PATIENT_TEST_OTP_ENABLED`). Mağaza paketi `build_extension.strip_comments` ile yorumsuz.
Doktor/mobil yanıtlarında yapay zekâ servisi/token/maliyet YOK (`_without_vendor`).
`/health` dışarıya yalnız durum+sürüm; `/docs` `/openapi.json` canlıda kapalı;
`/analyze* /transcribe /pdf /legacy` yalnız yönetici. `/` = tanıtım sayfası.

### "Başlangıç Tarihi siliniyor" hatasının kök nedeni (ÖĞRETİCİ)
Eklenti kimlik için "Hasta Bilgileri" panelini açıp `document.querySelector(
'[data-test="co-button-icon-close"]')` ile İLK "x"e basıyordu; panel açılmazsa
bu, şikâyet Başlangıç Tarihi kutusunun "temizle" düğmesiydi (COMED
`dateSelected("")`). Kimlik artık `shared/visit/getVisits` (include Patient)
ile okunuyor. Ders: COMED'de sayfa genelinde seçiciyle tıklama YAPMA.
Bulma yöntemi: `page_trace.js`'e geçici setter-kancası + `Error.stackTraceLimit=60`.

### Eklenti yan paneli (v4.1.0)
Simgeye basınca `sidepanel.html` açılır (açılır pencere yok). Mobil API'yi
Bearer token ile kullanır: `/api/v1/mobile/comed/panel` (iş listesi + karttaki
hastanın kayıtları), `transcriptions`, `analyze/stream` (`source: "extension"`),
`comed/transfers`. Kartı yine content.js doldurur. Mikrofon izni yan panelde
sorulamıyor → `mic.html` sekmesi. Aktif sekme `chrome.tabs.query` ile izlenir.

### Geliştirme düzeni
- Yerel geliştirme eklentisi artık `OneNotes\comed_bridge_extension` (localhost'a
  bağlı, ad "OneNotes v4 API (test)"); `Klinik-Analiz\comed_bridge_extension`
  aynası v4.0.1'de kaldı, kullanılmıyor. Kullanıcı canlıda mağaza paketini
  (`store_assets\chrome_magaza_paketi`) paketlenmemiş yüklüyor. Yerel sunucu:
  `ONENOTES_DEV=1 ONENOTES_DEV_EXTENSION_DIR=... DB_PATH=private_backups/onenotes_dev.db SESSION_SECRET=... python -m uvicorn main:app --port 8000`
- Eklenti sunucu adresi `comed_bridge_extension/config.js`'te; mağaza paketi
  `python scripts/build_extension.py` ile üretilir (canlı adres, localhost yok).
- Testler geçici DB kullanır (`tests/conftest.py`). PostgreSQL'de tam paket:
  `scripts/run_tests_postgres.py` (sunucuda).
- Eklentide tanımsız BÜYÜK_HARF sabit testi var (esprima bunu yakalamıyor).

- Özgeçmiş/Soygeçmiş boşsa "Özellik Yok", soygeçmiş eklendiyse "Görüldü" API ile
  (çağrılar `docs/COMED_API_MAP.md` sonunda).
- COMED doktoru takibi ENGELLEMEZ: hesap ilk aktarımdaki `visit.doctorId`'ye bağlanır,
  farklı doktorun hastasına aktarım yalnız Etkinlik'e yazılır (meslektaş hastası olağan).
  COMED'e giriş yapan kullanıcıyı okumak için COMED oturum/kimlik uçlarına dokunmuyoruz.

### Açık
- Varsayılan Göztepe test doktorunun şifresi canlıda hâlâ "1" → Yönetim Merkezi'nden sıfırla.

---

## 1. MİMARİ

### Katmanlar

| Katman | Teknoloji | Görev |
|---|---|---|
| Backend | FastAPI + SQLite | STT → Gemini analiz → 3 rapor + COMED taslağı |
| Web panel | Jinja2 + vanilla JS | `/admin`, `/doctor`, `/legacy` |
| Mobil | Flutter (`mobile_app/`) | Kayıt → transkript → AI epikriz → PDF |
| Köprü | Chrome MV3 (`comed_bridge_extension/`) | COMED'e form + hizmet istemi doldurma |

### Veri akışı
```
ses → OpenAI STT (gpt-4o-transcribe-diarize)
    → Gemini rol tespiti (role_classifier.py)
    → 4 PARALEL Gemini çağrısı (hasta / doktor / yönetim / COMED taslağı)
    → normalize_draft() → build_transfer_bundle()
    → eklenti COMED formunu doldurur → İMZA HER ZAMAN DOKTORDA
```

### Dosyalar

- **`main.py`** (~1200 satır) — tüm uçlar tek dosyada. APIRouter'a bölünmeli (yapılmadı).
- **`db.py`** — SQLite katmanı. `sqlite3` **yalnızca burada** import ediliyor → Postgres geçişi kolay.
- **`auth.py`** — imzalı çerez (`klinik_session`, HMAC-SHA256), `patient_identity_hash`, OTP.
- **`llm.py`** — Gemini, `asyncio.gather` ile 4 rapor paralel.
- **`stt.py`** — OpenAI. ⚠️ ElevenLabs fonksiyonları **ölü kod** olarak duruyor (~120 satır).
- **`prompts.py`** — "ALTIN KURAL: sadece görüşmede geçen bilgi yazılır."
- **`comed_integration.py`** — taslak normalizasyonu, `build_transfer_bundle`, `requested_services`.
- **`config.py`** — `APP_VERSION`, `label()`, `stt_label()`, COMED adresleri.
- **`static/report_view.js`** — admin ve doktor panelinin **ortak** rapor render katmanı.
  `doctor.js` içine ikinci bir `esc()` tanımlama — çakışırsa tüm panel sessizce kırılır.
- Ölü kod: `mock_data.py`, `v9klinik-analiz-mvp-sesli/`, `gorusme`, `transcript_screen.dart`.

### Veritabanı
`kayitlar` (ses BLOB dahil), `comed_worklist`, `comed_transfers`,
`comed_trace_events`, `bekleyen_sesler`, `transcription_jobs`.
⚠️ DB'nin **%85'i ses** — taşırken sesler Storage'a alınmalı.
⚠️ Testler ve geliştirme **aynı** `kayitlar.db`'yi kullanıyor; test koşusu demo
verisini bozuyor (`scripts/seed_demo_worklist.py` ile tekrar seed'le).

### Modeller
- LLM: **Gemini 2.5 Flash** (`gemini-2.5-flash`), SDK `google-genai`
- STT: **OpenAI `gpt-4o-transcribe-diarize`**

---

## 2. COMED ENTEGRASYONU

```
Web : https://goztepetest.comed.mlpcare.com
API : https://goztepetestapi.comed.mlpcare.com      ← https, http DEĞİL
```
Doktor: `Kullanici.kayadr;Kullanici.aydin1|tracer` / `1`
(biçim: `<comed_kullanici>;<tracer_kullanici>|tracer`)

### Canlı ortamda ölçülerek bulunan COMED kuralları — BUNLARI UNUTMA

1. **Açılır alanların tıklama dinleyicisi alanın kendisinde değil, içindeki ok
   ikonunda.** Alana / çocuğuna / atasına tıklamak paneli açmaz.
2. **`data-test` değerleri benzersiz değil.** Sayfada iki `co-button-Ekle` var
   (biri tanı kartında, biri istem penceresinde). `querySelector` yanlışını alır
   — "Vazgeç" ile aynı hizadaki düğmeyi seç.
3. **Düğmeler salt `.click()` ile tepki vermiyor**, tam fare dizisi istiyor
   (`pointerover → mouseover → pointermove → mousemove → pointerdown → mousedown
   → pointerup → mouseup → click`). Hover olayları eksikse sessizce yutuluyor.
4. **"Hasta Bilgileri" paneli yalnızca hasta ADINA tıklayınca açılıyor.**
   12 ikon düğmesi denendi, hiçbiri açmıyor. Panel açılana kadar DOM'a hiç basmıyor.
5. **Tarih kutusu `disabled`** — tıklanamaz. Takvim ikonu (`co-button-icon-calendar`)
   tek tetikleyici. İş listesi varsayılan sadece BUGÜNÜ gösteriyor → köprü "3 Ay"
   seçiyor. Başarı bayrağı ancak `rangeIsWide()` doğrulandıktan sonra set edilmeli.
6. **Alanlar görünen TÜRKÇE metinle bulunuyor** ("Şikayeti", "Öykü", "Kaydet ve
   İmzala"). COMED tek kelime değiştirirse sessizce kırılır.
7. **Hizmet istemleri muayene formunda değil**, ayrı ekranda:
   `<kart adresi>?app-action=action-order-procedure`
8. **Liste varsayılan "Favoriler" sekmesinde** açılıyor; orada olmayan hizmet
   (örn. Ekokardiyografi) bulunamaz → "Genel" sekmesine geçip aramak gerek.
9. **Arama kutusu kirli kalıyor** — her hizmetten sonra temizlenmeli.
10. **Hizmet türüne göre pencere değişiyor:** "Hizmet" tipinde (EKG, EKO)
    *Uygulayan* zorunlu; "Radyoloji" tipinde (grafi) *Uygulayan* yok, yerine
    çekim yöntemi / vücut bölgesi var ve **açıklama zorunlu**.
11. **T.C. kimlik iş listesinde YOK** — ne ekranda ne API'de
    (`medical/task/getPhysicianTasks` dönen alanlar: `birthDate`, `patientId`,
    `patient`, `visitId`, `department`, `gender`). Bu COMED kısıtı, bizim hatamız değil.
    Kimlik sadece hasta kartındaki panelde. Köprü bunu **görünmez iframe** ile okuyor.
12. **Yeni sekme AÇMA.** Kimlik okuma görünmez `<iframe>` ile aynı sekmede yapılır;
    ayrı sekme açılırsa COMED yeniden giriş isteyebiliyor.
13. **Boş iş listesi sonucu hiçbir şeyi silmemeli** — sayfa yüklenmeden yapılan
    boş okuma eskiden doktorun listesini ve hasta eşleşmesini siliyordu.

---

## 3. SÜRÜM / DALLAR

| Dal | Commit | Sürüm |
|---|---|---|
| `main` | v3.0.0 | **v3.0.0** ← güncel (5 Kasım) |
| `mvp` | = main | **v3.0.0** ← kullanıcı 5 Kasım'da "mvp de bu olsun" dedi |

v3.0.0'dan itibaren günlük eklenti (`comed_bridge_extension`) ile mağaza paketi
(`store_assets/chrome_magaza_paketi`) AYNI: ad "OneNotes", simgeler, localhost yok.
Chrome Web Store'a v3.0.0 gönderilecek (2.39.0 incelemesi iptal edilip).
| `mvp-v2.10.3` (etiket) | `7660ef4` | eski demo |

**mvp dalına kullanıcı AÇIKÇA söylemeden dokunma.** Geçmişte izinsiz 3 kez
main'le eşitlendi, geri alınmak zorunda kalındı.

### Sürüm yükseltme — elle yapma
```powershell
python scripts\bump_version.py 2.32.0      # 9 dosyayı birden günceller
python scripts\bump_version.py --check     # tutarlılık denetimi
```
Sürüm **9 ayrı dosyada** yazıyor. Eskiden elle değiştiriliyordu ve desen
bulunamayınca **sessizce atlıyordu** → paket adı v2.25.0, içerik v2.23.0 çıktı.
`tests/test_version_consistency.py` bunu artık yakalıyor.

### Paketleme
```powershell
# ZIP (eklenti)
Compress-Archive -LiteralPath (Get-ChildItem comed_bridge_extension -File).FullName `
  -DestinationPath build_artifacts\onenotes-comed-bridge-vX.Y.Z.zip -Force
# APK
cd mobile_app; flutter build apk --release; cd ..
Copy-Item mobile_app\build\app\outputs\flutter-apk\app-release.apk `
  build_artifacts\OneNotes-vX.Y.Z.apk -Force
```
`build_artifacts`'ta **yalnız güncel sürüm** durur, eskisi silinir.
Her APK ~51 MB ve git delta yapamıyor → depo şişiyor. Geçmiş bir kez
`git filter-repo` ile 595 MB → 34 MB'a indirildi. Releases'e taşınmalı (yapılmadı).

### Testler
```powershell
python -m pytest -q --tb=line        # 200 passed, 2 skipped, 53 subtests
cd mobile_app; flutter test          # 12
```

---

## 4. NEREDE KALDIK (son durum: 22 Ekim 2026)

**Son iş: v2.33.0 — hizmet istemlerinde yanlış tetkik seçimi, STT Türkçe
bağlamı, analiz promptu güçlendirmesi. Kullanıcı HENÜZ DENEMEDİ.**

### CANLI TEST NASIL YAPILIR (v2.35.0) — "test geçti" demeden önce bunu yap

Eklentiyi Chrome'a yüklemeden **üretim kodunu** canlı COMED'de koşturmak için:

1. `python scripts/live_order_test.py > paket.js` — content.js'ten
   `fillOrders` ve kullandığı her şeyi BİREBİR çıkarır (elle kopyalama yok).
2. paket.js'i CORS + `Access-Control-Allow-Private-Network: true` başlıklı
   yerel bir sunucuyla sun (https COMED sayfası localhost'tan okuyabilsin).
3. Giriş yapılmış COMED sekmesinde: `fetch(...)` → `(0, eval)(kod)` →
   `window.__onenotes.fillOrders(fields, record)`.
4. **Sonucu sayaçtan değil, COMED'in kendi istem listesinden doğrula.**
   v2.35.0'da sayaç "3 eklendi" deyip listeye hiç düşmediği görüldü.

COMED oturumu SEKMEYE özel; yeni sekme giriş ister. Şifreyi Claude girmez.

### HER İSTEM TEK EKRANA (v2.36.0) — kullanıcı kuralı
EKG ve EKO → **Hizmet İstem**; akciğer grafisi ve bütün laboratuvar/radyoloji →
**Tetkik İstem**. Bir istem iki ekranda denenmez. Model `screen` alanını yazar,
`comed_integration._service_screen` EKG/EKO/grafi kuralını sabitler.
Hizmet İstem alt listesi tetkikleri de gösterir — bu çift istem değildir.
Düz "EKO" → **Transözofageal ekokardiografi** (KESİN kullanıcı kuralı, 3 Kasım; 3D DEĞİL).
İlaç araması yalnız markayla yapılır; "Alergodil" → "Allergodil burun spreyi" (v2.38.0).
TÜRKÇE TUZAK: "ALLERGODIL".toLocaleLowerCase("tr-TR") = "allergodıl" — karşılaştırmadan önce ı → i katla (v2.38.1).
Hizmet İstem'de her hizmet önce ARANIR sonra tıklanır; aramasız tıklama 2. istemde pencereyi kapatıyor (v2.37.0).
İstem penceresinde Açıklama yok — `byPlaceholder("Açıklama")` kartın Psikolojik Durum alanını bulur, KULLANMA.

### COMED''de ÜÇ İSTEM EKRANI VAR (v2.34.0)

| Ekran | Adres |
| --- | --- |
| Hizmet İstem | `?app-action=action-order-procedure` (EKG gibi işlemler) |
| İlaç İstem | `?app-action=action-order-drug` |
| Tetkik İstem | `?app-action=action-order-study` (laboratuvar + radyoloji) |

"Tam Kan Sayımı katalogda yok" sonucunun sebebi üçüncüsünü bilmememizdi.
Bir istem bulunamıyorsa **önce doğru ekranda mı arıyoruz** diye bak.

Köprü önce Tetkik İstem''i, sonra Hizmet İstem''i dener. Hangi ekranda
olduğunu **katalog** söyler, modele sordurma.

Ad eşleştirmede model bilimsel adı yazar, COMED kısaltmayı kullanır
(ALT (SGPT), CRP (Kantitatif), HDL-Kolesterol). Parantez içindeki kısaltma
da aday olarak denenmeli. Ölçüm tabloları `docs/COMED_FORM_MAP.md`''de.

### ⚠️ DIŞ API PARAMETRESİ EKLERKEN (v2.33.0 dersi)

v2.33.0'da OpenAI dökümüne tek satırlık `prompt` eklendi ve **canlıda bütün
dökümü 503''e düşürdü** — her STT modeli bu parametreyi kabul etmiyor.
Görüşmeler kaybedildi.

Kural: **döküm/analiz, bir iyileştirme uğruna asla başarısız olmamalı.**
Opsiyonel parametre eklerken reddedilme yolunu da yaz (`_prompt_unsupported`
+ promptsuz tekrar deneme). Ve gerçek hataları (429/401/500) yutma.

Ayrıca: eski bir test bir şeyi YASAKLIYORSA önce **neden** yasakladığına bak.
`assertNotIn("prompt", kwargs)` boşuna konmamıştı.

### ⚠️ KATALOG EŞLEŞTİRME KURALI (iki kez aynı hatayı yaptık)

COMED kataloğunda aynı şeyin onlarca nitelikli türevi var ve **düz hali
bulunmayabiliyor**. "İlk eşleşmeyi al" kuralı iki kez klinik hata üretti:

| Doktor dedi | Yanlış seçilen | Neden tehlikeli |
| --- | --- | --- |
| "Parol" | PAROL COLD | fenilpropanolamin, yaşlı hipertansifte kontrendike |
| "EKO" | 3D ekokardiyografi | istenmeyen/pahalı farklı tetkik |

Kural: **tam eşleşme kazanır → söylenmeyen niteleyici VETO → emin değilsen
EKLEME, doktora bırak.** Hem `scoreDrugOption` hem `scoreServiceRow` bunu
uygular. Yeni bir katalog alanı eklerken aynısını yap.

Canlı ölçümler `docs/COMED_FORM_MAP.md`'de. Örnek: "Tam Kan Sayımı"
katalogda HİÇ YOK, "Ekokardiyografi"nin düz hali YOK.

v2.32.0'ın üç hatası (22 Ekim'de canlı COMED'de ölçüldü):
1. Arama kutusu bizzat eleniyordu — placeholder "Temel ilaçlar kategorisinde
   ara", kod ise "ara" geçenleri atıyordu.
2. `co-button-İlaç İstem` diye bir düğme YOK; 12 sn boşuna bekleniyordu.
3. `.co-input__label` içinde "Ana İlaç" etiketi YOK.

⚠️ **Ve bir hasta güvenliği hatası:** "ilk başlayan eşleşme" kuralı "Parol"
için **PAROL COLD** (grip ilacı, fenilpropanolamin, yaşlı hipertansifte
kontrendike) seçiyordu. Artık marka eki vetosu + doz eşleşmesi + eşik var;
emin olunamazsa ilaç HİÇ eklenmiyor. Karar tablosu `docs/COMED_FORM_MAP.md`.

**DERS: string arayan testler bu sınıf hatayı yakalamaz.** v2.32.0'ın testi
`startsWith(wanted)` arıyordu — yani hatayı şart koşuyordu. Eklenti
değişikliklerini canlı COMED'de ölçmeden "test geçti" deme.

- `requested_drugs`: ad + doz + günlük sıklık + gerekçe. Köprü
  `?app-action=action-order-drug` ekranında arama kutusundan ilacı seçip
  "Ekle" diyor. Doz/sıklık söylenmediyse COMED varsayılanı kalıyor.
- Doktor paneli: üstte arama + tarih aralığı, sayım şeridi en alta alındı.
- ⚠️ İlk iş: `onenotes-comed-bridge-v2.32.0.zip` yüklenip "Parol yazıyorum,
  günde 3 kez" gibi bir görüşmeyle ilaç istemi baştan sona denenmeli.

### Önceki iş: EKG/EKO hizmet istemleri — TAMAMLANDI ve DOĞRULANDI

- v2.30.0'da özellik yazıldı ama canlıda EKG penceresi açılıp **takıldı**.
- v2.31.0'da üç kök sebep canlı COMED'de ölçülerek bulundu ve düzeltildi
  (ok ikonu dinleyicisi / iki `co-button-Ekle` / kirli arama kutusu), ayrıca
  Favoriler→Genel sekme yedeği eklendi.
- Düzeltilmiş akışla **gerçek bir EKG istemi oluşturuldu**, pencere kapandı,
  listeye düştü. `main`'e pushlandı, APK + ZIP üretildi.

✅ **Kullanıcı 22 Ekim 2026'da doğruladı: "şu an bir sorun yok, EKO EKG
çalışıyor."** Hizmet istemleri canlıda çalışır durumda.


### Temizlik borcu
Test sırasında COMED test ortamında bırakılanlar silinmeli:
- Enes Aydın (22207362): bir EKG istemi + yarım kalmış Akciğer Grafisi penceresi
- Ahmet Kılıçarslan (22207363): bir EKG istemi

---

## 5. ÇÖZÜLMEMİŞ İŞLER

### İşlevsel
1. **Hasta kimlik eşleşmesi hâlâ şüpheli.** 14 Ekim'in son mesajı buydu ve hiç
   yanıtlanmadı: *"eşleşmiyor, bazen kartın içine girip yenileyince eşliyor"*.
   v2.26/v2.27 (arka plan sekme → görünmez iframe) bunu hedefledi ama kullanıcı
   onayı yok. **Açık.**
2. **Radyoloji tipi istemler otomatik girilmiyor** — bilinçli karar. Köprü
   pencereyi kapatıp "doktor tamamlamalı" diyor. Sonraki aşama.
3. **Aktarım hızı tavana dayandı** — 19 sn'nin 9 sn'si COMED'in kendi kart
   yükleme süresi. Bizim kontrolümüzdeki kısım 4,2 sn. Daha fazlası mümkün değil.

### Güvenlik — 29 Eylül'den beri açık, HİÇ DÜZELTİLMEDİ
4. **`/analyze`, `/analyze/stream`, `/transcribe`, `/pdf`, `/legacy` kimlik
   doğrulamasız.** Linki bilen Gemini/OpenAI kotasını harcayabilir.
5. **`SESSION_SECRET` boşsa** imza anahtarı `ADMIN_USER`/`ADMIN_PASS`'ten
   türüyor; varsayılanlar `admin`/`admin` → saldırgan kendine admin çerezi üretebilir.
6. **`PATIENT_TEST_OTP_ENABLED=true`** → sabit OTP `000000`. SMS hiç bağlanmadı.
   **Gerçek hasta verisine geçmeden kapatılmalı.**
7. **`PATIENT_TCKN_CHECKSUM=false`** → uydurma TC kabul ediliyor (COMED test
   hastası `12345678912` resmi algoritmayı geçmediği için kapatıldı).
8. **Hasta, doktorun yönetim raporunu okuyabiliyor** —
   `GET /api/v1/mobile/records/{id}` filtresiz.
9. Doktor şifreleri **düz metin** (`"1"`). CSRF yok, CORS yok, rate limit yok.

### Teknik borç
10. `main.py` bölünmeli · ElevenLabs ölü kodu temizlenmeli · tanılar sessizce
    3'e kırpılıyor (`comed_integration.py:599`, uyarı yok) · testler ayrı DB
    kullanmalı · APK'lar Releases'e taşınmalı.

### Taşıma (Ubuntu + Supabase)
`docs/TASIMA.md` hazır: systemd, nginx + Let's Encrypt, 30 env değişkeninin
listesi, `db.py`'deki SQLite'a özgü 8 nokta, seslerin Storage'a taşınması.
Depoda gerçek sır yok → anahtarlar taşıma günü **Render panelinden elle** alınır.

---

## 6. ÇALIŞMA KURALLARI

- **Türkçe konuş.** Kullanıcı hızlı yazıyor, yazım hatalarına takılma.
- **Kullanıcı "basit bir şey" dediyse basit yap.** Geçmişte istenmeyen ekler
  (akciğer grafisi, mvp eşitleme, yeni sekme açma) defalarca geri alındı.
- **COMED değişikliklerini canlıda doğrula.** Chrome eklentisi + test ortamı
  zaten açık; tahmin etme, ölç. Bu projede DOM varsayımları sürekli yanlış çıktı.
- **İmzayı asla otomatikleştirme.** `auto_sign` her zaman `false`.
- **Doktoru uğraştırma:** yeni sekme açma, yeniden giriş isteme, popup çıkarma.
- İş PC'si: **CrowdStrike Falcon** aktif. Geçici script yazıp çalıştırıp silme
  döngüsü, PowerShell .NET yansıması ve toplu git yeniden yazımı uyarı tetikliyor.
  `EPERM` dosya kilitleri bundan; `[System.IO.File]` ile aş.
- PowerShell'de `Out-File -Encoding utf8` **BOM** ekliyor ve `manifest.json`'u
  kırıyor → `New-Object System.Text.UTF8Encoding($false)` kullan.
