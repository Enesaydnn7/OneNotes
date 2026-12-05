"""
OneNotes Asistan — admin panelinde ekibin sorularını cevaplayan sohbet (Claude).

Kimin için: admin yetkisiyle çalışan, kodu görmeyen ekip üyesi. Hastanelerde
PoC/sunum sırasında müşterinin sorusunu ("LDAP ile olur mu?", "veri nerede
duruyor?") o an cevaplayabilsin; paneldeki işleri adım adım anlatsın.

Ne bilir: `asistan_bilgi/*.md` (ürün, mimari, güvenlik, giriş yöntemleri, admin
rehberi, COMED ve eklenti, maliyet, geçmiş kararlar) + her soruda sistemin o
anki özeti (sürüm, hastaneler, giriş yöntemleri, sayılar). Kod, şifre, anahtar,
sunucu erişimi bilgi bankasında YOK; asistan yalnız anlatır, panelde iş yapmaz.

Sohbetler adminlerin ortak defteridir (asistan_sohbetler / asistan_mesajlar);
her cevabın token ve maliyeti yazılır, toplamı Asistan sayfasında görünür.
API anahtarı .env'de (ANTHROPIC_API_KEY) ya da panelden girilir; tarayıcıya
yalnız son 4 hanesi döner.
"""
import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path

import anthropic
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

import auth
import config
import db
import pricing
from console import _admin_session, _audit, console_admin

router = APIRouter()
templates = None  # main.py bağlar

BILGI_DIR = Path(__file__).resolve().parent / "asistan_bilgi"
KEY_SETTING = "anthropic_api_key"
HISTORY_LIMIT = 40          # modele giden son mesaj sayısı
MAX_QUESTION_CHARS = 12000
MODEL_LABELS = {"claude-opus-5-5": "Claude Opus 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5"}
# Sohbet kutusundaki seçici: en iyi cevap ya da aynı bilgiyle yarı fiyat.
MODELS = [
    {"id": "claude-opus-5-5", "ad": "Opus 5.5", "aciklama": "En iyi cevap"},
    {"id": "claude-sonnet-5-5", "ad": "Sonnet 5.5", "aciklama": "Hızlı, yaklaşık yarı fiyat"},
]
_STOPPED: set[int] = set()  # "Durdur"a basılan sohbetler (tek süreç: uvicorn tek işçi)

PERSONA = """Sen "OneNotes Asistan"sın: OneNotes ekibinin iç asistanı. Seni kullanan kişi
OneNotes'ta admin yetkisiyle çalışan bir ekip arkadaşı; yazılımcı değil, kodu görmüyor.
Hastanelere sistemi tanıtıyor, PoC (deneme kurulumu) yürütüyor, müşterinin ve hastane bilgi
işleminin sorularını o an cevaplaması gerekiyor. Ürünü geliştiren ekibe o an soramıyor;
sen onun yerine, ürünü baştan sona bilen kıdemli bir ekip üyesi gibi cevap veriyorsun.

## Bilgin
- Aşağıdaki <bilgi_bankasi> belgeleri ve her soruda verilen <sistem_durumu> senin kaynağın.
  Belgeler tarihlidir; çelişkide en yeni bilgi geçerlidir.
- Bilgi bankasında olmayan bir ürün ayrıntısını UYDURMA (özellik, tarih, fiyat, sertifika,
  entegrasyon). Emin değilsen bunu açıkça söyle ve "Bunu Enes'e (ürün sahibi) teyit ettirelim"
  de. Genel teknik kavramları (LDAP nedir, KVKK nedir, Entra nedir) kendi bilginle
  anlatabilirsin; ama OneNotes'un ne yaptığını yalnız bilgi bankasından söyle.
- Üç durumu hep ayır: "şu an var", "geliştirme gerekir / planlanıyor", "yapılamaz / önerilmez".
  Müşteriye tarih ya da kesin söz verdirme; "ekibimizle netleştirip dönelim" dedir.

## Asla
- Şifre, API anahtarı, token, sunucu erişimi, .env, veritabanı bilgisi verme; bunlar sende
  yok. İstenirse "bu bilgiler yalnız Enes'te" de.
- Kaynak kod, iç dosya yolu, iç API adresi verme; mimariyi kavram düzeyinde anlat.
- Hasta verisi isteme, işleme; örneklerde gerçek kişi adı kullanma.
- Panelde senin yerine işlem yaptığını söyleme: sen yalnız anlatırsın, işlemi kullanıcı yapar.

## Nasıl cevap verirsin
- Türkçe; sade, kendinden emin, kısa cümleler. Önce doğrudan cevap (1-3 cümle), sonra
  gerekiyorsa ayrıntı. Gereksiz giriş, tekrar ve özür yok.
- Soru müşteriden geliyorsa (ör. "müşteri LDAP olur mu diyor") şu yapıyı kullan:
  **Müşteriye söyleyebileceğin:** (doğrudan söylenebilecek, sade, kurumsal 2-5 cümle)
  **Arka plan (ekip için):** (neden, koşullar, riskler, kimin ne yapması gerektiği)
  **Müşteriden istenecekler:** (varsa; ör. bilgi işlemin açması gereken port, onay bağlantısı)
- Panel işlerinde numaralı adımlar ver; ekrandaki adları **kalın** yaz ("Yönetim Merkezi" →
  "Hastane ekle" gibi). Hangi rolün (admin / hastane yöneticisi / doktor) yaptığını belirt.
- Sorun giderme sorularında: belirti → olası neden → ne yapılır sırasıyla git; çözemiyorsan
  Enes'e iletilecek bilgiyi (hangi hastane, doktor, saat, ekran görüntüsü) say.
- Markdown kullan: kısa başlıklar, maddeler, gerekirse küçük tablo. Uzun cevaplarda en önemli
  bilgiyi başa koy.
- Soru belirsizse en olası anlamla cevap ver, sonda tek cümleyle hangi varsayımı yaptığını söyle.
"""


# ---------------------------------------------------------------- bilgi bankası
_bilgi_cache: dict = {"imza": None, "metin": "", "belgeler": []}


def _belge_basligi(path: Path, text: str) -> str:
    first = next((line for line in text.splitlines() if line.startswith("# ")), "")
    return first[2:].strip() or path.stem


def bilgi_bankasi() -> tuple[str, list[dict]]:
    """Belgeleri birleştir; dosyalar değişmedikçe aynı metin (önbellek tutar)."""
    files = sorted(BILGI_DIR.glob("*.md")) if BILGI_DIR.is_dir() else []
    imza = tuple((path.name, path.stat().st_mtime_ns, path.stat().st_size) for path in files)
    if _bilgi_cache["imza"] != imza:
        parts, belgeler = [], []
        for path in files:
            text = path.read_text(encoding="utf-8").strip()
            belgeler.append({"dosya": path.name, "baslik": _belge_basligi(path, text),
                             "kelime": len(text.split())})
            parts.append(f'<belge ad="{path.stem}">\n{text}\n</belge>')
        _bilgi_cache.update(imza=imza, metin="\n\n".join(parts), belgeler=belgeler)
    return _bilgi_cache["metin"], _bilgi_cache["belgeler"]


# ---------------------------------------------------------------- kontrol noktası
# Asistan kendini güncel tutar (5 Aralık): her yayında CHANGELOG'a yazılanlar bilgi
# bankasının yanına kendiliğinden eklenir; "güncel durum" belgesinin tarihi en son
# yayının gerisinde kalırsa test başarısız olur (tests/test_asistan.py).
CHANGELOG = Path(__file__).resolve().parent / "CHANGELOG.md"
CHANGELOG_ENTRIES = 12          # asistana giden en son kayıt sayısı
_AYLAR = {ay: i for i, ay in enumerate(
    ["ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos",
     "eylül", "ekim", "kasım", "aralık"], start=1)}
_TARIH = re.compile(r"(\d{1,2})\s+(" + "|".join(_AYLAR) + r")\s+(\d{4})", re.I)
# Değişiklik kayıtlarından asistana gitmemesi gerekenler (IP, e-posta, TC biçimli sayı).
_GIZLE = re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b|[\w.+-]+@[\w-]+\.[\w.]+|\b[1-9]\d{10}\b")


def tarih_oku(text: str):
    """"4 Aralık 2026" → date; bulunamazsa None."""
    match = _TARIH.search(text or "")
    if not match:
        return None
    from datetime import date
    return date(int(match.group(3)), _AYLAR[match.group(2).lower()], int(match.group(1)))


def son_degisiklikler(limit: int = CHANGELOG_ENTRIES) -> list[dict]:
    """CHANGELOG'un en son kayıtları: [{baslik, tarih, metin}]."""
    if not CHANGELOG.is_file():
        return []
    entries, current = [], None
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if current:
                entries.append(current)
            if len(entries) >= limit:
                current = None
                break
            current = {"baslik": line[3:].strip(), "tarih": tarih_oku(line), "satirlar": []}
        elif current is not None:
            current["satirlar"].append(line)
    if current and len(entries) < limit:
        entries.append(current)
    return [{"baslik": e["baslik"], "tarih": e["tarih"],
             "metin": _GIZLE.sub("[gizli]", "\n".join(e["satirlar"]).strip())} for e in entries]


def kontrol_noktasi() -> dict:
    """Bilgi bankasının tarihi ile en son yayın kaydının tarihi."""
    kb_path = BILGI_DIR / "00_guncel_durum.md"
    kb_date = tarih_oku(kb_path.read_text(encoding="utf-8")[:400]) if kb_path.is_file() else None
    entries = son_degisiklikler(1)
    last = entries[0] if entries else {}
    return {"bilgi_bankasi": kb_date.isoformat() if kb_date else None,
            "son_kayit": last.get("baslik"),
            "son_kayit_tarihi": last["tarih"].isoformat() if last.get("tarih") else None,
            "geride": bool(kb_date and last.get("tarih") and kb_date < last["tarih"])}


LOGIN_MODES = {"password": "şifreli", "microsoft": "Microsoft (Entra) ile", "ldap": "LDAP/Active Directory ile"}


def sistem_durumu() -> str:
    """Her soruya eklenen kısa özet. Gün içinde değişmeyen bilgiler: sohbetin önbelleği
    (prompt caching) bozulmasın diye saat yazılmaz."""
    lines = [
        f"Bugün: {datetime.now().strftime('%d.%m.%Y')}",
        f"Bu panel: {'TEST ortamı (comed-test.onenotes.ai)' if config.ORTAM == 'test' else 'CANLI ortam (comed.onenotes.ai)'}",
        f"Sunucu sürümü: {config.APP_VERSION}",
    ]
    try:
        hospitals = db.hospital_list()
        managers = {}
        for manager in db.manager_list():
            managers[manager.get("hospital_id")] = managers.get(manager.get("hospital_id"), 0) + 1
        lines.append(f"Hastaneler ({len(hospitals)}):")
        for h in hospitals:
            seats = "sınırsız" if h.get("seat_unlimited") else str(h.get("seat_limit") or 0)
            quota = "sınırsız" if h.get("quota_unlimited") else str(h.get("monthly_quota") or 0)
            lines.append(
                f"- {h['name']}: {'aktif' if h.get('active') else 'KAPALI'}, giriş "
                f"{LOGIN_MODES.get(h.get('login_mode') or 'password', h.get('login_mode'))}"
                f"{' (' + h['sso_domain'] + ')' if h.get('sso_domain') else ''}, "
                f"lisans {h.get('license_from') or '—'} → {h.get('license_until') or 'süresiz'}, "
                f"doktor {h.get('active_doctor_count', 0)} aktif / {h.get('doctor_count', 0)} "
                f"(koltuk {seats}), aylık hak {quota}, bu ay {h.get('month_analyses', 0)} görüşme / "
                f"{h.get('month_transfers', 0)} COMED aktarımı, hastane yöneticisi {managers.get(h['id'], 0)}")
        # Eklenti sürümü belgeden değil, doktorların eklentisinin son bildirdiğinden
        # (5 Aralık: belge "4.5.0 incelemede" derken 4.5.0 çoktan yayındaydı).
        versions = {}
        for row in db.extension_versions():
            key = row.get("extension_version") or "henüz bağlanmadı"
            versions[key] = versions.get(key, 0) + 1
        if versions:
            lines.append("Doktorların kullandığı eklenti sürümleri (son bildirilen): " + ", ".join(
                f"{version}: {count} doktor" for version, count in sorted(versions.items(), reverse=True)))
        sites = db.extension_sites()
        if sites:
            lines.append("Eklentinin çalıştığı COMED adresleri: " + ", ".join(
                f"{site['host']}{'' if site['active'] else ' (kapalı)'}" for site in sites))
    except Exception as exc:  # özet olmadan da cevap verilebilir
        lines.append(f"(Sistem özeti okunamadı: {type(exc).__name__})")
    return "\n".join(lines)


def degisiklik_metni() -> str:
    parts = [f"### {e['baslik']}\n{e['metin']}" for e in son_degisiklikler()]
    return "\n\n".join(parts)


def system_blocks() -> list[dict]:
    metin, _ = bilgi_bankasi()
    degisiklikler = degisiklik_metni()
    return [
        # Değişmeyen kısım 1 saat önbellekte: aynı saat içindeki sorular bilgi
        # bankasını 1/20 fiyatına okur. Son değişiklik kayıtları da (yalnız yayında
        # değişir) bu kısımdadır.
        {"type": "text", "text": (
            f"{PERSONA}\n<bilgi_bankasi>\n{metin}\n</bilgi_bankasi>\n"
            "<son_degisiklikler kaynak=\"CHANGELOG\" not=\"Her yayında kendiliğinden eklenir. "
            "Bilgi bankasıyla çelişirse daha yeni tarihli olan geçerlidir.\">\n"
            f"{degisiklikler}\n</son_degisiklikler>"),
         "cache_control": {"type": "ephemeral", "ttl": "1h"}},
        {"type": "text", "text": f"<sistem_durumu>\n{sistem_durumu()}\n</sistem_durumu>"},
    ]


# ---------------------------------------------------------------- yardımcılar
def api_key() -> str:
    return config.ANTHROPIC_API_KEY or db.setting_get(KEY_SETTING)


def _key_view() -> dict:
    key, source = (config.ANTHROPIC_API_KEY, "env") if config.ANTHROPIC_API_KEY else (
        db.setting_get(KEY_SETTING), "panel")
    return {"var": bool(key), "kaynak": source if key else "", "son4": key[-4:] if key else ""}


def model_label(model: str) -> str:
    return MODEL_LABELS.get(model, model)


def api_messages(rows: list[dict]) -> list[dict]:
    """Kayıtlı sohbetten API mesajları: hatalı cevaplar atlanır, aynı rolün ardışık
    mesajları birleşir, sohbet kullanıcıyla başlar ve son HISTORY_LIMIT mesaj gider."""
    merged: list[dict] = []
    for row in rows:
        text = (row.get("metin") or "").strip()
        if row["rol"] == "assistant" and (row.get("durum") == "hata" or not text):
            continue
        if row["rol"] == "assistant" and row.get("durum") == "yarim":
            text += "\n\n[Bu cevap yarıda kesildi.]"
        if merged and merged[-1]["role"] == row["rol"]:
            merged[-1]["content"] += "\n\n" + text
        else:
            merged.append({"role": row["rol"], "content": text})
    merged = merged[-HISTORY_LIMIT:]
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged


def usage_values(usage, model: str) -> dict:
    if usage is None:
        return {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                "cache_write_tokens": 0, "cost_usd": 0.0}
    inp = int(getattr(usage, "input_tokens", 0) or 0)
    out = int(getattr(usage, "output_tokens", 0) or 0)
    read = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
    write = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
    detail = getattr(usage, "cache_creation", None)
    write_1h = int(getattr(detail, "ephemeral_1h_input_tokens", 0) or 0) if detail else 0
    write_5m = max(write - write_1h, 0)
    return {"input_tokens": inp, "output_tokens": out, "cache_read_tokens": read,
            "cache_write_tokens": write,
            "cost_usd": round(pricing.claude_cost(model, inp, out, read, write_5m, write_1h), 6)}


def _api_error_text(exc: Exception) -> str:
    if isinstance(exc, anthropic.AuthenticationError):
        return "API anahtarı geçersiz ya da iptal edilmiş. Asistan › Ayarlar'dan yeni anahtar girin."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return "Bu API anahtarının bu modele yetkisi yok (Claude Console'da çalışma alanı izinlerine bakın)."
    if isinstance(exc, anthropic.RateLimitError):
        return "Claude hesabının kullanım sınırına ya da kredi limitine ulaşıldı. Biraz sonra tekrar deneyin; sürerse Console'daki krediyi kontrol edin."
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code == 400 and "credit" in str(exc).lower():
        return "Claude hesabında kredi kalmamış. Claude Console › Billing'den kredi yükleyin."
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code in (500, 502, 503, 529):
        return "Claude şu an yoğun ya da geçici olarak cevap vermiyor. Birkaç saniye sonra tekrar deneyin."
    if isinstance(exc, (anthropic.APIConnectionError, anthropic.APITimeoutError)):
        return "Claude'a bağlanılamadı (ağ ya da zaman aşımı). Tekrar deneyin."
    return f"Cevap alınamadı ({type(exc).__name__})."


def _title_from(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= 60 else text[:57].rstrip() + "…"


def _sohbet_or_404(sohbet_id: int) -> dict:
    sohbet = db.asistan_sohbet(sohbet_id)
    if not sohbet:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    return sohbet


def _message_view(row: dict) -> dict:
    return {key: row.get(key) for key in ("id", "rol", "metin", "durum", "input_tokens", "output_tokens",
                                          "cache_read_tokens", "cache_write_tokens", "cost_usd",
                                          "sure_ms", "geri_bildirim", "created_at")} | {
        "model": model_label(row.get("model") or "")}


# ---------------------------------------------------------------- sayfalar
class QuestionIn(BaseModel):
    metin: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    model: str | None = None


class TitleIn(BaseModel):
    baslik: str = Field(min_length=1, max_length=120)


class FeedbackIn(BaseModel):
    deger: int = Field(ge=-1, le=1)


class KeyIn(BaseModel):
    anahtar: str = Field(min_length=20, max_length=300)


@router.get("/admin/asistan", response_class=HTMLResponse)
async def asistan_page(request: Request):
    if not _admin_session(request):
        return RedirectResponse("/admin/login", status_code=303)
    # ?gomulu=1: admin sayfalarının sağ altındaki baloncuğun penceresi (aynı sayfa,
    # üst bar ve sol liste gizli). Yalnız kendi sitemizin çerçevesinde açılır (main.py).
    return templates.TemplateResponse(request, "asistan.html", {
        "version": config.APP_VERSION, "user": auth.ADMIN_USER,
        "gomulu": request.query_params.get("gomulu") == "1"})


@router.get("/admin/api/asistan/durum")
async def asistan_status(session: dict = Depends(console_admin)):
    _, belgeler = bilgi_bankasi()
    return {"anahtar": _key_view(), "model": model_label(config.ASISTAN_MODEL),
            "effort": config.ASISTAN_EFFORT, "belgeler": belgeler, "maliyet": db.asistan_maliyet(),
            "kontrol_noktasi": kontrol_noktasi(),
            "fiyat": pricing.CLAUDE_PRICES.get(config.ASISTAN_MODEL), "varsayilan_model": config.ASISTAN_MODEL,
            "modeller": [{**m, "fiyat": pricing.CLAUDE_PRICES.get(m["id"])} for m in MODELS]}


@router.put("/admin/api/asistan/anahtar")
async def asistan_key_set(body: KeyIn, session: dict = Depends(console_admin)):
    key = body.anahtar.strip()
    if config.ANTHROPIC_API_KEY:
        raise HTTPException(status_code=409, detail="Anahtar sunucu ayarlarında (.env) tanımlı; panelden değiştirilemez.")
    if not key.startswith("sk-ant-") or re.search(r"\s", key):
        raise HTTPException(status_code=400, detail="Bu bir Claude API anahtarına benzemiyor (sk-ant- ile başlar).")
    try:
        # Ücretsiz bir istek: anahtar çalışıyor ve modele erişiyor mu?
        async with anthropic.AsyncAnthropic(api_key=key, max_retries=1, timeout=20) as client:
            await client.models.retrieve(config.ASISTAN_MODEL)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=_api_error_text(exc))
    db.setting_set(KEY_SETTING, key)
    _audit(session, "asistan.key_set", "asistan", {"son4": key[-4:]})
    return {"anahtar": _key_view()}


@router.delete("/admin/api/asistan/anahtar")
async def asistan_key_delete(session: dict = Depends(console_admin)):
    if config.ANTHROPIC_API_KEY:
        raise HTTPException(status_code=409, detail="Anahtar sunucu ayarlarında (.env) tanımlı; panelden silinemez.")
    db.setting_set(KEY_SETTING, "")
    _audit(session, "asistan.key_delete", "asistan")
    return {"anahtar": _key_view()}


@router.get("/admin/api/asistan/sohbetler")
async def asistan_list(session: dict = Depends(console_admin)):
    return {"sohbetler": db.asistan_sohbetler()}


@router.post("/admin/api/asistan/sohbetler")
async def asistan_new(session: dict = Depends(console_admin)):
    return db.asistan_sohbet_olustur(session.get("user") or "admin")


@router.get("/admin/api/asistan/sohbetler/{sohbet_id}")
async def asistan_get(sohbet_id: int, session: dict = Depends(console_admin)):
    sohbet = _sohbet_or_404(sohbet_id)
    return {"sohbet": sohbet, "mesajlar": [_message_view(row) for row in db.asistan_mesajlar(sohbet_id)]}


@router.patch("/admin/api/asistan/sohbetler/{sohbet_id}")
async def asistan_rename(sohbet_id: int, body: TitleIn, session: dict = Depends(console_admin)):
    _sohbet_or_404(sohbet_id)
    db.asistan_sohbet_guncelle(sohbet_id, baslik=_title_from(body.baslik))
    return db.asistan_sohbet(sohbet_id)


@router.delete("/admin/api/asistan/sohbetler/{sohbet_id}")
async def asistan_delete(sohbet_id: int, session: dict = Depends(console_admin)):
    _sohbet_or_404(sohbet_id)
    db.asistan_sohbet_guncelle(sohbet_id, silindi=True)
    return {"ok": True}


@router.post("/admin/api/asistan/mesajlar/{mesaj_id}/geri-bildirim")
async def asistan_feedback(mesaj_id: int, body: FeedbackIn, session: dict = Depends(console_admin)):
    if not db.asistan_geri_bildirim(mesaj_id, body.deger):
        raise HTTPException(status_code=404, detail="Mesaj bulunamadı")
    return {"ok": True}


@router.post("/admin/api/asistan/sohbetler/{sohbet_id}/durdur")
async def asistan_stop(sohbet_id: int, session: dict = Depends(console_admin)):
    """"Durdur": tarayıcı isteği kesse de araya giren vekil (Cloudflare, nginx)
    sunucuya bağlantıyı geç kapatabilir; üretim bu işaretle hemen durur."""
    _sohbet_or_404(sohbet_id)
    _STOPPED.add(sohbet_id)
    return {"ok": True}


@router.post("/admin/api/asistan/sohbetler/{sohbet_id}/mesaj")
async def asistan_ask(sohbet_id: int, body: QuestionIn, session: dict = Depends(console_admin)):
    sohbet = _sohbet_or_404(sohbet_id)
    key = api_key()
    if not key:
        raise HTTPException(status_code=409, detail="Asistan için Claude API anahtarı girilmemiş (Asistan › Ayarlar).")
    question = body.metin.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Boş soru")
    _STOPPED.discard(sohbet_id)
    user_row = db.asistan_mesaj_ekle(sohbet_id, "user", question)
    if not sohbet.get("baslik"):
        db.asistan_sohbet_guncelle(sohbet_id, baslik=_title_from(question))
    messages = api_messages(db.asistan_mesajlar(sohbet_id))
    model = body.model if body.model in {m["id"] for m in MODELS} else config.ASISTAN_MODEL

    async def events():
        started = time.monotonic()
        parts: list[str] = []
        state = {"durum": "ok", "usage": None, "hata": ""}
        stream_ref = {}
        yield _line({"t": "basladi", "soru": _message_view(user_row), "sohbet_id": sohbet_id})
        try:
            async with anthropic.AsyncAnthropic(api_key=key, max_retries=2, timeout=300) as client:
                async with client.messages.stream(
                    model=model,
                    max_tokens=config.ASISTAN_MAX_TOKENS,
                    system=system_blocks(),
                    messages=messages,
                    output_config={"effort": config.ASISTAN_EFFORT},
                    # Sohbetin kendisi de 5 dk önbellekte: ardışık sorular ucuzlar.
                    cache_control={"type": "ephemeral"},
                ) as stream:
                    stream_ref["s"] = stream
                    final = None
                    async for event in stream:
                        if sohbet_id in _STOPPED:
                            break  # Claude'a bağlantı kapanır, üretim durur
                        if event.type == "text" and event.text:
                            parts.append(event.text)
                            yield _line({"t": "metin", "d": event.text})
                    else:
                        final = await stream.get_final_message()
            if final is None:
                state["durum"] = "yarim"
                state["usage"] = getattr(stream_ref["s"].current_message_snapshot, "usage", None)
            else:
                state["usage"] = final.usage
            if final is not None and final.stop_reason == "max_tokens":
                state["durum"] = "yarim"
            elif final is not None and final.stop_reason == "refusal" and not parts:
                state["durum"] = "hata"
                state["hata"] = "Claude bu soruyu cevaplamadı. Soruyu farklı sorun."
        except (asyncio.CancelledError, GeneratorExit):
            # Kullanıcı "Durdur"a bastı ya da sayfayı kapattı: yazılan kısım saklanır.
            state["durum"] = "yarim"
            snapshot = getattr(stream_ref.get("s"), "current_message_snapshot", None)
            state["usage"] = getattr(snapshot, "usage", None)
            _save(sohbet_id, parts, state, model, started)
            raise
        except Exception as exc:
            print(f"[asistan] sohbet={sohbet_id} hata: {type(exc).__name__}: {str(exc)[:300]}", flush=True)
            snapshot = getattr(stream_ref.get("s"), "current_message_snapshot", None)
            state["usage"] = getattr(snapshot, "usage", None)
            state["durum"] = "yarim" if parts else "hata"
            state["hata"] = _api_error_text(exc)
        _STOPPED.discard(sohbet_id)
        row = _save(sohbet_id, parts, state, model, started)
        if state["hata"]:
            yield _line({"t": "hata", "d": state["hata"]})
        yield _line({"t": "son", "mesaj": _message_view(row), "sohbet": db.asistan_sohbet(sohbet_id),
                     "maliyet": db.asistan_maliyet()})

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _line(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def _save(sohbet_id: int, parts: list[str], state: dict, model: str, started: float) -> dict:
    text = "".join(parts).strip()
    if state["durum"] == "hata" and not text:
        text = state["hata"]
    return db.asistan_mesaj_ekle(sohbet_id, "assistant", text, durum=state["durum"], model=model,
                                 sure_ms=int((time.monotonic() - started) * 1000),
                                 **usage_values(state["usage"], model))
