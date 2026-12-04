# -*- coding: utf-8 -*-
"""Gemini analiz ve çok sağlayıcılı ses dökümü ayarları (.env'den okunur)."""
import os
from dotenv import load_dotenv

load_dotenv(override=True)  # .env her zaman kazanır

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
APP_VERSION = os.getenv("APP_VERSION", "v4.5.0")

# COMED test ortamı. Kimlik doğrulama anahtarları uygulama sunucusunda tutulmaz;
# aktarım, kurumsal ağdaki yetkili tarayıcı köprüsü üzerinden tamamlanır.
COMED_WEB_BASE_URL = os.getenv(
    "COMED_WEB_BASE_URL",
    "https://goztepetest.comed.mlpcare.com/tr-tr/medical",
).rstrip("/")
COMED_API_BASE_URL = os.getenv(
    "COMED_API_BASE_URL",
    "https://goztepetestapi.comed.mlpcare.com/tr-tr/api/json",
).rstrip("/")
# "api": aktarım COMED'in kendi JSON uçlarıyla yapılır (comed_api.py, v4).
# "form": eski yol, eklenti COMED ekranını tıklayarak doldurur.
COMED_TRANSFER_MODE = os.getenv("COMED_TRANSFER_MODE", "api").strip().lower()

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_STT_MODEL = os.getenv("ELEVENLABS_STT_MODEL", "scribe_v2")
ELEVENLABS_STT_LANGUAGE = os.getenv("ELEVENLABS_STT_LANGUAGE", "tr")
ELEVENLABS_STT_TIMEOUT = float(os.getenv("ELEVENLABS_STT_TIMEOUT", "900"))
_DEFAULT_STT_KEYTERMS = (
    "doktor,hasta,şikâyet,anamnez,muayene,tetkik,ilaç,doz,reçete,kontrol,"
    "gastrit,ülser,reflü,endoskopi,bulantı,kusma,ağrı,alerji,ameliyat,"
    "tansiyon,diyabet,batın,epikriz,kanlı kusma,siyah dışkı"
)
ELEVENLABS_STT_KEYTERMS = tuple(
    term.strip()
    for term in os.getenv("ELEVENLABS_STT_KEYTERMS", _DEFAULT_STT_KEYTERMS).split(",")
    if term.strip()
)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_STT_MODEL = os.getenv("OPENAI_STT_MODEL", "gpt-4o-transcribe-diarize")
OPENAI_STT_FALLBACK_MODEL = os.getenv("OPENAI_STT_FALLBACK_MODEL", "gpt-transcribe")
OPENAI_STT_LANGUAGE = os.getenv("OPENAI_STT_LANGUAGE", "tr")
OPENAI_STT_TIMEOUT = float(os.getenv("OPENAI_STT_TIMEOUT", "900"))

# Ses işleri (22 Kasım 2026 incelemesi). Açık iş sınırı dolunca yeni yükleme
# 429 alır; mevcut hiçbir iş silinmez. Analize taşınmayan ses TTL sonunda silinir.
STT_MAX_ACTIVE_JOBS = int(os.getenv("STT_MAX_ACTIVE_JOBS", "120"))
STT_MAX_ACTIVE_PER_USER = int(os.getenv("STT_MAX_ACTIVE_PER_USER", "6"))
PENDING_AUDIO_TTL_HOURS = float(os.getenv("PENDING_AUDIO_TTL_HOURS", "24"))
# asyncio.to_thread havuzu. Varsayılan min(32, CPU+4) = 4 çekirdekte 8 idi:
# 10 doktorlu yük testinde 9. ve 10. doktor STT için sıra bekledi. STT/AI
# çağrıları ağ beklemesi olduğu için CPU sayısına bağlanmaz.
WORKER_THREADS = int(os.getenv("WORKER_THREADS", "64"))

# Whisper ailesi sessiz/gürültülü saniyelerde İngilizce uydurmaya eğilimli;
# kayıtlarda "I am, I am" gibi parçalar çıkıyordu. language="tr" tek başına
# bunu durdurmuyor, modele Türkçe tıbbi bağlam vermek gerekiyor.
#
# RİSK: Whisper ailesi prompt metnini bazen transkriptin başına aynen
# kopyalıyor. Bu yüzden prompt (a) KISA ve doğal bir Türkçe cümledir -- uzun
# terim listesi sızarsa tıbbi kayıtta çok kötü görünür -- ve (b) sızarsa
# ``stt._strip_prompt_echo`` tarafından temizlenir.
# Boş bırakılırsa ("" veya OPENAI_STT_PROMPT=) prompt hiç gönderilmez.
_DEFAULT_OPENAI_STT_PROMPT = (
    "Türkçe doktor-hasta muayene görüşmesi. "
    "Tıbbi terimler: EKG, EKO, akciğer grafisi, tam kan sayımı, reçete, doz."
)
OPENAI_STT_PROMPT = os.getenv("OPENAI_STT_PROMPT", _DEFAULT_OPENAI_STT_PROMPT).strip()

# 0 = deterministik: aynı görüşme -> mümkün olduğunca aynı çıktı
TEMPERATURE = float(os.getenv("TEMPERATURE", "0"))

# Kurum hesabıyla giriş (Microsoft Entra ID). OneNotes'un kendi Microsoft
# kiracısındaki ÇOK KİRACILI uygulama kaydı; her hastanenin bilgi işlemi bir kez
# "yönetici onayı" verir. Boşsa düğme görünmez.
MICROSOFT_CLIENT_ID = os.getenv("MICROSOFT_CLIENT_ID", "").strip()
MICROSOFT_CLIENT_SECRET = os.getenv("MICROSOFT_CLIENT_SECRET", "").strip()
# Microsoft'un geri döneceği adres bu kökten üretilir (uygulama kaydında da aynısı).
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://comed.onenotes.ai").strip().rstrip("/")
# "test": comed-test.onenotes.ai (her sayfada "TEST ORTAMI" etiketi, bkz. templates/_ortam.html).
ORTAM = os.getenv("ORTAM", "test" if "comed-test." in PUBLIC_BASE_URL else "canli").strip().lower()
# Oturum çerezleri yalnız HTTPS'te gönderilir; yerel geliştirmede (http) kapalı.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true" if PUBLIC_BASE_URL.startswith("https://") else "false"
                          ).strip().lower() in {"1", "true", "yes", "on"}
# Giriş ekranı müşteri olmayan kurum alan adlarına da "Microsoft" diyebilsin
# diye alan adı Microsoft'a sorulur (bkz. auth.giris_yontemi). Testlerde kapalı.
SSO_DOMAIN_PROBE = os.getenv("SSO_DOMAIN_PROBE", "true").strip().lower() in {"1", "true", "yes", "on"}
# Doktor ve hastane yöneticisi OneNotes şifresiyle giremez (1 Aralık): yalnız kurum
# hesabı (Microsoft). Kayıtlı olmayan e-postaya şifre sorulmaz, "kayıtlı değil" denir.
# Admin girişi (/admin/login) bundan etkilenmez. Testler eski şifreli akış için açar.
PASSWORD_LOGIN = os.getenv("PASSWORD_LOGIN", "false").strip().lower() in {"1", "true", "yes", "on"}
# Eklentinin Microsoft girişi yalnız bu eklenti kimliklerine dönebilir
# (virgülle; boşsa her chromiumapp.org eklenti adresi kabul edilir).
EXTENSION_IDS = {item.strip() for item in os.getenv("EXTENSION_IDS", "").split(",") if item.strip()}

# Giriş ekranlarında robot doğrulaması: "recaptcha" (Google reCAPTCHA v2) ya da
# "turnstile" (Cloudflare). Anahtarlar yoksa kapalıdır; giriş eskisi gibi çalışır.
CAPTCHA_PROVIDER = os.getenv("CAPTCHA_PROVIDER", "").strip().lower()
CAPTCHA_SITE_KEY = os.getenv("CAPTCHA_SITE_KEY", "").strip()
CAPTCHA_SECRET_KEY = os.getenv("CAPTCHA_SECRET_KEY", "").strip()

# Admin paneli Asistanı (Claude). Anahtar .env'de yoksa admin panelinden girilir
# (Asistan > Ayarlar) ve veritabanında durur; .env'deki her zaman önce gelir.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ASISTAN_MODEL = os.getenv("ASISTAN_MODEL", "claude-opus-5-5").strip()
# low | medium | high | xhigh | max — cevabın ne kadar düşünülerek verileceği.
ASISTAN_EFFORT = os.getenv("ASISTAN_EFFORT", "high").strip().lower()
ASISTAN_MAX_TOKENS = int(os.getenv("ASISTAN_MAX_TOKENS", "16000"))


def label() -> str:
    return f"Gemini · {GEMINI_MODEL}"


def stt_label() -> str:
    return f"OpenAI · {OPENAI_STT_MODEL}"
