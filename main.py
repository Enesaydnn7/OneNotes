# -*- coding: utf-8 -*-
"""
Klinik Görüşme Analiz Paneli (Gemini 2.5 Flash).

Çalıştır:
    uvicorn main:app --reload
Kullanıcı paneli : http://127.0.0.1:8000
Admin paneli     : http://127.0.0.1:8000/admin   (kullanıcı: admin / şifre: admin)
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from datetime import datetime
from html import escape
from typing import Any
from urllib.parse import quote, urlsplit

from fastapi import (
    FastAPI, Request, UploadFile, File, Depends, HTTPException, status, Form,
    Header, Query,
)
from fastapi.responses import HTMLResponse, JSONResponse, Response, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
import httpx

import captcha
import config
import llm
import stt
import pdf_report
import db
import auth
import comed_api
import asistan
import console
import roller
import comed_integration
import comed_view
import sso
from api_resilience import public_error_message

logger = logging.getLogger(__name__)

_DEV = os.getenv("ONENOTES_DEV") == "1"
app = FastAPI(
    title="OneNotes",
    docs_url="/docs" if _DEV else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _DEV else None,
)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Her yanıta güvenlik başlıkları: sayfa başka sitede çerçevelenemez (tıklama
# kaçırma), tarayıcı yalnız HTTPS kullanır, içerik türü tahmin edilmez, sayfa
# yalnız kendi sunucumuzdan ve izinli CDN'lerden kod/stil yükler.
# Robot doğrulaması açıksa (captcha.py) kutunun betiği ve çerçevesi izinli.
_CAPTCHA_SCRIPTS, _CAPTCHA_FRAMES = captcha.csp_kaynaklari()
_CSP = "; ".join((
    "default-src 'self'",
    # Satır içi betik yok (1 Aralık): sayfaya sızdırılan <script> ya da onclick çalışmaz.
    " ".join(("script-src 'self'", *_CAPTCHA_SCRIPTS)),
    "script-src-attr 'none'",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
    "font-src 'self' data: https://cdn.jsdelivr.net https://fonts.gstatic.com",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "connect-src 'self'",
    " ".join(("frame-src 'self'", *_CAPTCHA_FRAMES)),
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "object-src 'none'",
    "form-action 'self' https://login.microsoftonline.com",
))
_CSP_EMBED = _CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), payment=(), microphone=(self)",
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
}


_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_LOGIN_POSTS = {"/giris", "/doctor/login", "/hastane/login", "/admin/login"}


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    origin = request.headers.get("origin")
    # Yalnız tarayıcı oturum çerezi taşıyan istekler: eklentinin (chrome-extension://)
    # ve mobilin çerezsiz istekleri bu kuraldan etkilenmez.
    has_session_cookie = any(request.cookies.get(name) for name in
                             (auth.COOKIE, auth.MANAGER_COOKIE, auth.ADMIN_COOKIE))
    # Giriş formları çerezsiz de korunur: başka site kullanıcıyı kendi hesabına
    # sokamaz (login CSRF) — doktor saldırganın hesabına kayıt almasın.
    has_session_cookie = has_session_cookie or request.url.path in _LOGIN_POSTS
    if (request.method in _UNSAFE_METHODS and origin and origin != "null" and has_session_cookie
            and not request.headers.get("authorization")):
        allowed = {urlsplit(config.PUBLIC_BASE_URL).netloc.lower(), request.headers.get("host", "").lower()}
        if urlsplit(origin).netloc.lower() not in allowed:
            return JSONResponse({"detail": "Başka siteden gelen istek reddedildi"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/admin/asistan" and request.query_params.get("gomulu") == "1":
        # Asistan baloncuğu: admin sayfası bu sayfayı kendi içinde (yalnız aynı site) açar.
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = _CSP_EMBED
    for key, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    if config.COOKIE_SECURE:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers.setdefault("Content-Security-Policy", _CSP)
    # Oturumlu sayfa ve API yanıtları ara belleklerde/paylaşılan önbellekte kalmasın.
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response
templates = Jinja2Templates(directory="templates")


def _asset_version() -> str:
    """Statik dosyaların ?v= değeri: sürüm + içerik özeti. Sürüm numarası
    değişmeyen sunucu düzeltmelerinde de tarayıcı yeni JS/CSS'i alır."""
    digest = hashlib.sha256()
    for path in sorted(Path("static").rglob("*")):
        if path.is_file() and path.suffix in {".js", ".css"}:
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return f"{config.APP_VERSION}.{digest.hexdigest()[:8]}"


templates.env.globals["asset_v"] = _asset_version()
# Giriş şablonları robot doğrulama kutusunu buna göre çizer (kapalıysa None).
templates.env.globals["captcha"] = captcha.sablon()
templates.env.globals["ortam"] = config.ORTAM


@app.on_event("startup")
async def _wide_thread_pool() -> None:
    asyncio.get_running_loop().set_default_executor(
        ThreadPoolExecutor(max_workers=config.WORKER_THREADS, thread_name_prefix="onenotes")
    )

db.DEFAULT_COMED_SITE = ("COMED (varsayılan)", config.COMED_WEB_BASE_URL, config.COMED_API_BASE_URL)
db.init()
auth.hesaplari_hazirla()

console.templates = templates
app.include_router(console.router)
asistan.templates = templates
app.include_router(asistan.router)

print(
    f"[klinik-analiz] surum={config.APP_VERSION} analiz={config.GEMINI_MODEL} "
    f"({'anahtar var' if config.GEMINI_API_KEY else 'ANAHTAR YOK'}) | "
    f"stt={config.stt_label()} "
    f"({'anahtar var' if config.OPENAI_API_KEY else 'ANAHTAR YOK'}) | "
    f"openai-yedek={config.OPENAI_STT_MODEL}/{config.OPENAI_STT_FALLBACK_MODEL} "
    f"({'anahtar var' if config.OPENAI_API_KEY else 'ANAHTAR YOK'}) | admin=/admin/login"
)

# ---- Admin oturumu (çerez tabanlı; giriş sayfası /admin/login) ----
def oturum_var(request: Request) -> bool:
    return auth.token_gecerli(request.cookies.get(auth.COOKIE, ""))


def web_session(request: Request) -> dict | None:
    return auth.token_bilgisi(request.cookies.get(auth.COOKIE, ""))


def admin_auth(request: Request):
    """API uçları için: oturum yoksa 401."""
    session = roller.admin_oturumu(request)
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Yonetici oturumu gerekli")
    return session


def doctor_auth(request: Request) -> dict:
    session = web_session(request)
    if not session or session.get("role") != "doctor":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Doktor oturumu gerekli")
    return session


# ---- Hastane hesabı: kullanım kaydı, kota ve giriş izi ----
def _note_login(username: str, client: str) -> None:
    account = auth.doktor_hesabi(username) or {}
    client = (client or "web")[:20]
    db.doctor_account_update(
        username, last_login_at=datetime.now().isoformat(timespec="seconds"),
        last_login_client=client,
    )
    db.activity_add(username, "login", detail={"client": client},
                    hospital_id=account.get("hospital_id"))


def _note_usage(username: str, kind: str, target: str | None = None,
                detail: dict | None = None) -> None:
    """Analiz/aktarım sayacı. Kayıt hatası asıl işi asla bozmasın."""
    try:
        account = auth.doktor_hesabi(username) or {}
        db.activity_add(username, kind, target=target, detail=detail,
                        hospital_id=account.get("hospital_id"))
    except Exception:  # noqa: BLE001
        logger.exception("Kullanım kaydı yazılamadı: %s %s", kind, username)


# Sürmekte olan analizler: hastane -> {belirteç: başlangıç}. Kota "kullanılan +
# sürmekte olan" ile ölçülür, kontrol ve yer ayırma tek kilit altındadır; aynı
# anda başlayan iki analiz son hakkı birlikte geçemez. Bırakılmayan yer (ör.
# akışı hiç okunmayan istek) _QUOTA_HOLD_MAX saniye sonra sayılmaz.
_QUOTA_LOCK = threading.Lock()
_QUOTA_INFLIGHT: dict[int, dict[str, float]] = {}
_QUOTA_HOLD_MAX = 900


def _reserve_quota(username: str):
    """Hastanenin aylık görüşme kotası dolduysa 403; değilse bir yer ayır ve
    yeri bırakan fonksiyonu döndür (birden çok çağrı zararsız)."""
    account = auth.doktor_hesabi(username)
    if not account or not account.get("hospital_id") or account.get("quota_unlimited"):
        return lambda: None
    # "Sınırsız" işaretli değilse sayı neyse hak odur ("0 = sınırsız" kuralı kalktı).
    quota = max(0, int(account.get("monthly_quota") or 0))
    hospital_id = int(account["hospital_id"])
    token = uuid.uuid4().hex
    with _QUOTA_LOCK:
        now = time.monotonic()
        held = {key: started for key, started in _QUOTA_INFLIGHT.get(hospital_id, {}).items()
                if now - started < _QUOTA_HOLD_MAX}
        used = db.activity_count("analysis", hospital_id=hospital_id)
        if used + len(held) >= quota:
            raise HTTPException(
                status_code=403,
                detail="Hastanenizin bu ayki OneNotes görüşme hakkı doldu. Yöneticinizle görüşün.",
            )
        held[token] = now
        _QUOTA_INFLIGHT[hospital_id] = held

    def release() -> None:
        with _QUOTA_LOCK:
            _QUOTA_INFLIGHT.get(hospital_id, {}).pop(token, None)

    return release


def _require_quota(username: str) -> None:
    """Yalnız kontrol (ses yükleme): yer ayırmadan kotayı sına."""
    _reserve_quota(username)()


def _audio_owned(body: "AnalyzeIn") -> bool:
    """Analize bağlanan ses, analizi isteyenin yüklediği ses mi?

    Admin uçlarında (metadata'da api_user yok) kontrol yok. Doktor/hasta
    uçlarında ses yalnız aynı kullanıcının STT işiyse kayda taşınır; önceden
    başkasının ses kimliğini bilen onu kendi kaydına kopyalatıp asıl bekleyen
    sesi sildirebiliyordu.
    """
    if not body.audio_id:
        return True
    api_user = (body.metadata or {}).get("api_user")
    if not api_user:
        return True
    return db.bekleyen_ses_sahibi(body.audio_id) == api_user


def _analysis_guard(body: "AnalyzeIn"):
    """Bütün analiz girişlerinin ortak kapısı: ses sahipliği + atomik kota."""
    if not _audio_owned(body):
        raise HTTPException(status_code=404, detail="Ses kaydı bulunamadı")
    metadata = body.metadata or {}
    if metadata.get("api_role") == "doctor" and metadata.get("api_user"):
        return _reserve_quota(metadata["api_user"])
    return lambda: None


def _hospital_keeps_audio(username: str | None) -> bool:
    """Görüşme sesi saklanır mı? Hastanesi "saklanmasın" dediyse hayır."""
    if not username:
        return True
    account = auth.doktor_hesabi(username) or {}
    return not account.get("hospital_id") or bool(account.get("audio_store", True))


def _doctor_can_hear(username: str) -> bool:
    """Doktor kendi görüşmelerinin sesini dinleyebilir mi (hastane yöneticisinin izni)."""
    account = auth.doktor_hesabi(username) or {}
    return bool(account.get("audio_access", True))


def _without_vendor(record: dict | None) -> dict | None:
    """Doktora/hastaya giden kayıttan yalnız yöneticinin göreceklerini çıkar:
    hangi yapay zekâ servisinin (provider, usage), kaç token ve ne maliyetle
    kullanıldığı ve hastane yönetimine hazırlanan rapor (yonetim).
    5 Aralık: analiz sonucundaki "provider" (ör. "Gemini · …") doktorun tarayıcısına
    gidiyordu; ekranda görünmese de ağ yanıtında okunabiliyordu."""
    if record is None:
        return None
    return {key: value for key, value in record.items() if key not in _VENDOR_KEYS}


_VENDOR_KEYS = {"usage", "yonetim", "provider", "model", "stt_provider", "stt_model"}


def _allowed_comed_host(username: str) -> tuple[str, str]:
    """Hesabın hastanesinin COMED ana makinesi ve hastane adı ("" = sınır yok)."""
    account = auth.doktor_hesabi(username) or {}
    base = str(account.get("comed_web_base") or "").strip()
    host = urlsplit(base).hostname or "" if base else ""
    return host.lower(), str(account.get("hospital_name") or "")


def _doctor_sites(username: str) -> list[dict]:
    """Eklentiye verilen COMED siteleri: YALNIZ doktorun kendi hastanesininki.

    Eskiden bütün etkin siteler (yani anlaştığımız bütün hastanelerin COMED
    adresleri) her doktora gidiyordu; eklentiyi kurcalayan biri hangi
    hastanelerle çalıştığımızı buradan okuyabilirdi. Hastanenin COMED adresi
    girilmemişse varsayılan COMED kullanılır (bkz. _doctor_hospital_public)."""
    allowed, _ = _allowed_comed_host(username)
    host = allowed or (urlsplit(config.COMED_WEB_BASE_URL).hostname or "").lower()
    return [site for site in db.extension_sites(active_only=True) if site["host"] == host]


def _doctor_hospital_public(username: str) -> dict:
    """Eklentinin bilmesi gereken kadarı: hastane adı ve COMED adresi."""
    account = auth.doktor_hesabi(username) or {}
    return {
        "name": account.get("hospital_name") or "",
        "comed_web_base": account.get("comed_web_base") or config.COMED_WEB_BASE_URL,
    }


# ---- Ses, analizden önce yüklendiği için geçici olarak burada tutulur ----
_TRANSCRIPTION_TASKS: dict[str, asyncio.Task] = {}


def _pending_put(data: bytes, mime: str, ad: str) -> str:
    aid = uuid.uuid4().hex
    db.bekleyen_ses_kaydet(aid, data, mime, ad, ttl_hours=config.PENDING_AUDIO_TTL_HOURS)
    return aid


def _transcription_payload(job: dict) -> dict:
    payload = {
        "job_id": job["id"],
        "status": job["status"],
        "attempts": job.get("attempts", 0),
    }
    if job["status"] == "completed":
        payload.update({
            "transcript": job.get("transcript") or "",
            "audio_id": job["id"],
        })
    elif job.get("error"):
        payload["error"] = job["error"]
    return payload


async def _run_transcription_job(job_id: str) -> None:
    """İstemci bağlantısı kapansa da STT işini sunucuda tamamla."""
    try:
        db.transcription_job_processing(job_id)
        pending = db.bekleyen_ses_al(job_id, sil=False)
        if not pending:
            raise RuntimeError("Yüklenen ses kaydı bulunamadı; kaydı yeniden gönderin.")
        data, mime, name = pending
        text, usage = await asyncio.to_thread(stt.transcribe, data, mime, name)
        db.transcription_job_complete(job_id, text, usage)
        logger.info(
            "Mobil STT işi tamamlandı: job=%s provider=%s model=%s bytes=%s seconds=%s",
            job_id[:12], usage.get("provider"), usage.get("model"), len(data),
            usage.get("seconds"),
        )
    except Exception as exc:  # noqa: BLE001
        error_id = uuid.uuid4().hex[:8]
        logger.exception("Mobil STT işi hatası [%s] job=%s", error_id, job_id[:12])
        db.transcription_job_fail(
            job_id,
            f"{public_error_message(exc, islem='ses')} (hata kodu: {error_id})",
        )


def _ensure_transcription_task(job_id: str) -> None:
    task = _TRANSCRIPTION_TASKS.get(job_id)
    if task is not None and not task.done():
        return
    task = asyncio.create_task(_run_transcription_job(job_id))
    _TRANSCRIPTION_TASKS[job_id] = task

    def cleanup(finished: asyncio.Task, key: str = job_id) -> None:
        if _TRANSCRIPTION_TASKS.get(key) is finished:
            _TRANSCRIPTION_TASKS.pop(key, None)

    task.add_done_callback(cleanup)


class AnalyzeIn(BaseModel):
    transcript: str
    audio_id: str | None = None
    stt_usage: dict | None = None
    source: str = "web"
    client_version: str | None = None
    metadata: dict | None = None


class MobileLoginIn(BaseModel):
    username: str
    password: str
    client_type: str | None = None
    requested_role: str | None = None


class PatientOtpStartIn(BaseModel):
    tckn: str
    birth_date: str


class PatientOtpVerifyIn(BaseModel):
    challenge_id: str
    code: str


class PdfIn(BaseModel):
    rec: str            # hasta | doktor | yonetim
    data: dict          # o raporun JSON'u


class MobileEpikrizPdfIn(BaseModel):
    data: dict


class ComedWorklistSyncIn(BaseModel):
    items: list[dict]
    replace: bool = True
    # COMED iş listesi başlığındaki tarih kutusu: "18.08.2026 - 18.11.2026"
    date_range: str | None = None


_COMED_RANGE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})\s*-\s*(\d{2})\.(\d{2})\.(\d{4})")


def _comed_date_range(text: str | None) -> tuple[str, str] | None:
    """COMED'in "gg.aa.yyyy - gg.aa.yyyy" aralığını ISO tarihlere çevir."""
    match = _COMED_RANGE_RE.search(str(text or ""))
    if not match:
        return None
    d1, m1, y1, d2, m2, y2 = match.groups()
    try:
        start = datetime(int(y1), int(m1), int(d1)).date()
        end = datetime(int(y2), int(m2), int(d2)).date()
    except ValueError:
        return None
    return (start.isoformat(), end.isoformat()) if start <= end else None


class ComedTransferIn(BaseModel):
    record_id: int
    patient: dict


class ComedTransferStatusIn(BaseModel):
    status: str
    error: str | None = None
    debug: dict | None = None


class ComedApiStepIn(BaseModel):
    # Çağrı kimliği -> {"ok", "status", "data", "error"}; yalnız bu turun sonuçları.
    results: dict[str, Any] = {}
    # Yürüten COMED sekmesinin kimliği: iki sekme aynı aktarımı yürütmesin.
    claim: str | None = None


class ComedTraceEventIn(BaseModel):
    method: str
    url: str
    status: int | None = None
    duration_ms: int | None = None
    request_body: Any = None
    response_body: Any = None
    captured_at: str | None = None


class ComedTraceBatchIn(BaseModel):
    events: list[ComedTraceEventIn]


def mobile_auth(authorization: str | None = Header(default=None)) -> dict:
    """Mobil API Bearer token doğrulaması."""
    scheme, _, token = (authorization or "").partition(" ")
    info = auth.api_token_bilgisi(token) if scheme.lower() == "bearer" else None
    if not info:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Geçerli mobil oturum gerekli",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return info


def mobile_admin(user: dict = Depends(mobile_auth)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Yönetici yetkisi gerekli")
    return user


def mobile_doctor(user: dict = Depends(mobile_auth)) -> dict:
    if user.get("role") != "doctor":
        raise HTTPException(status_code=403, detail="Doktor hesabi gerekli")
    return user


def comed_host_guard(
    user: dict = Depends(mobile_doctor),
    x_onenotes_comed_host: str | None = Header(default=None),
    x_onenotes_comed_user: str | None = Header(default=None),
) -> dict:
    """Hastane–COMED kilidi: hesap yalnız kendi hastanesinin COMED'inde çalışır.

    Eklenti her COMED isteğine sayfanın ana makinesini ekler. Hastanenin COMED
    adresi Yönetim Merkezi'nde girilmişse ve farklıysa istek reddedilir: Göztepe
    hesabıyla devcomed açılınca iş listesi o hesabın paneline düşmez, aktarım
    yanlış hesaba bağlanmaz.

    Bu kapının arkasındaki uçları yalnız eklenti çağırır ve eklenti başlığı her
    zaman ekler. Başlıksız istek reddedilir (26 Kasım): eskiden başlık atılınca
    doktor–COMED oturumu kilidi hiç çalışmıyordu.
    """
    _check_comed_host(user["user"], x_onenotes_comed_host)
    state, message = _comed_session_state(user["user"], x_onenotes_comed_user)
    if state != "ok":
        raise HTTPException(status_code=409, detail=message)
    return user


def _check_comed_host(username: str, raw_host: str | None) -> str:
    """İsteğin geldiği COMED adresi bu hesabın hastanesininki mi? (comed_host_guard)"""
    allowed, hospital = _allowed_comed_host(username)
    sent = str(raw_host or "").strip().lower()
    if not sent:
        raise HTTPException(status_code=409, detail="Bu işlem yalnız COMED sekmesindeki eklentiden yapılır.")
    if not _site_enabled(sent):
        raise HTTPException(
            status_code=403,
            detail=f"OneNotes bu COMED adresinde ({sent}) etkin değil. Yöneticinize başvurun.",
        )
    if allowed and sent != allowed:
        raise HTTPException(
            status_code=403,
            detail=(f"Bu OneNotes hesabı {hospital or 'başka bir hastane'} için açıldı; "
                    f"bu COMED adresinde ({sent}) kullanılamaz."),
        )
    return sent


def _comed_session_state(username: str, raw_personnel: str | None, *, bind: bool = False) -> tuple[str, str]:
    """Eklentideki OneNotes hesabı, COMED'de oturum açmış doktorla aynı kişi mi?

    24 Kasım 2026: eklentiye önce Gürkan Bey girildi, COMED'de ise Enes Aydın
    açıktı. Eklenti COMED iş listesini okuyup Gürkan Bey'in hesabına eşitledi;
    aktarım da bir hesabın kaydını başka doktorun COMED oturumuna yazabilirdi.
    Artık eklenti COMED'in kendi iş listesi isteğinden okuduğu personel
    numarasını (getPhysicianTasks.assignedTo) her istekte gönderir. Hesap ilk
    görüşte o personele bağlanır; sonra başka personel gelirse köprü durur.
    Bağ Yönetim Merkezi'nde "COMED'i sıfırla" ile kaldırılır.

    26 Kasım: bağ artık kendiliğinden kurulmaz. Ortak bilgisayarda A'nın
    OneNotes oturumu açık kalmışken COMED'e B girerse ilk eşitleme A'yı kalıcı
    olarak B'ye bağlıyordu. Bağsız hesap "confirm" alır; doktor yan panelde
    "COMED'deki doktor benim" deyince (bind=True, /bridge/bind) bağlanır.

    Dönüş: ("ok" | "unknown" | "mismatch" | "confirm", doktora gösterilecek metin).
    """
    account = auth.doktor_hesabi(username) or {}
    if not account.get("id"):
        return "ok", ""
    personnel = re.sub(r"\D", "", str(raw_personnel or ""))[:20]
    if not personnel:
        return "unknown", ("COMED'de oturum açan doktor henüz okunamadı; COMED iş listesini açın. "
                           "Sürerse eklentiyi güncelleyin.")
    bound = str(account.get("comed_personnel_id") or "").strip()
    if bound == personnel:
        return "ok", ""
    name = account.get("display_name") or username
    owner = db.doctor_account_by_comed_personnel(personnel, account.get("hospital_id"))
    if owner and owner["username"] != username:
        logger.warning("COMED oturumu başka hesabın: eklenti=%s comed=%s", username, owner["username"])
        return "mismatch", (f"COMED'de {owner['display_name']} açık, eklentide {name} bağlı. "
                            "Eklentiden çıkış yapıp COMED'deki doktorun hesabıyla girin.")
    if bound:
        logger.warning("COMED oturumu farklı personel: eklenti=%s bağlı=%s gelen=%s", username, bound, personnel)
        return "mismatch", (f"COMED'de başka bir doktor açık (personel #{personnel}), eklentide {name} bağlı. "
                            "Eklentiden çıkış yapıp COMED'deki doktorun hesabıyla girin.")
    if not bind:
        return "confirm", (f"COMED'de açık doktor (personel #{personnel}) bu OneNotes hesabına "
                           f"({name}) henüz bağlanmadı. Yan panelde \"COMED'deki doktor benim\" "
                           "düğmesiyle bir kez onaylayın.")
    db.doctor_account_update(username, comed_personnel_id=personnel)
    db.activity_add(username, "comed_lock", target=f"COMED personel #{personnel}",
                    detail={"işlem": "oturum bağlandı"}, hospital_id=account.get("hospital_id"))
    return "ok", ""


def _site_enabled(host: str) -> bool:
    """Eklenti ayarlarındaki etkin siteler. Hiç kayıt yoksa henüz sınır yok;
    kayıtların hepsi kapatıldıysa hiçbir adres çalışmaz."""
    sites = db.extension_sites()
    return not sites or any(site["active"] and site["host"] == host for site in sites)


def mobile_clinical_user(user: dict = Depends(mobile_auth)) -> dict:
    if user.get("role") not in {"doctor", "patient"}:
        raise HTTPException(status_code=403, detail="Klinik kullanıcı hesabı gerekli")
    return user


def mobile_patient(user: dict = Depends(mobile_auth)) -> dict:
    if user.get("role") != "patient":
        raise HTTPException(status_code=403, detail="Hasta hesabı gerekli")
    return user


_TRACE_SECRET_KEY = re.compile(
    r"authorization|cookie|password|passwd|secret|token|session",
    re.IGNORECASE,
)


def _sanitize_trace_value(value: Any, depth: int = 0) -> Any:
    if depth >= 12:
        return "[MAX_DEPTH]"
    if isinstance(value, dict):
        return {
            str(key)[:200]: (
                "[REDACTED]" if _TRACE_SECRET_KEY.search(str(key))
                else _sanitize_trace_value(item, depth + 1)
            )
            for key, item in list(value.items())[:500]
        }
    if isinstance(value, list):
        return [_sanitize_trace_value(item, depth + 1) for item in value[:1000]]
    if isinstance(value, str):
        return value[:300000]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:300000]


def _store_analysis(body: AnalyzeIn, text: str, result: dict) -> dict:
    """Başarılı analiz sonucunu kaydet; kayıt hatası raporları engellemesin."""
    ses = mime = ad = None
    # Giriş kapısı sahipliği sınadı; taşıma anında da sınanır: sahibi
    # tutmayan ses kayda bağlanmaz, silinmez.
    owned = _audio_owned(body)
    metadata = body.metadata or {}
    # Hastane "ses kayıtları saklansın" kapalıysa ses kayda bağlanmaz; bekleyen
    # ses analiz bitince yine silinir.
    keep_audio = _hospital_keeps_audio(metadata.get("api_user"))
    if body.audio_id and owned:
        got = db.bekleyen_ses_al(body.audio_id, sil=False)
        if got and keep_audio:
            ses, mime, ad = got
    stt_usage = body.stt_usage or {}
    if not stt_usage and body.audio_id and owned:
        # İstemci artık döküm maliyetini görmüyor; aynı iş kaydından alınır.
        stt_usage = (db.transcription_job_get(body.audio_id) or {}).get("usage") or {}
    if result.get("veri_seviyesi"):
        # Ziyaret Diyalog Veri Seviyesi (S1/S2/S3): doktor panelinde kaydın üstünde.
        metadata = {**metadata, "veri_seviyesi": result["veri_seviyesi"]}
    owner_user = metadata.get("api_user")
    assigned_doctor_user = None
    if metadata.get("api_role") == "patient":
        selected_patient = metadata.get("comed_patient") or {}
        patient_no, hospital_id = auth.patient_scope(owner_user)
        assigned_doctor_user = db.comed_assigned_doctor(
            patient_no,
            selected_patient.get("visit_id"),
            hospital_id=hospital_id,
        )
    try:
        kid = db.kaydet(
            transkript=text,
            hasta=result.get("hasta"), doktor=result.get("doktor"),
            yonetim=result.get("yonetim"), comed=result.get("comed"),
            usage={"analiz": result.get("usage") or {}, "ses": stt_usage},
            ses=ses, ses_mime=mime, ses_ad=ad,
            source=body.source, client_version=body.client_version,
            metadata=metadata,
            owner_user=owner_user,
            assigned_doctor_user=assigned_doctor_user,
        )
        if body.audio_id and owned and (ses or not keep_audio):
            db.bekleyen_ses_al(body.audio_id, sil=True)
        if owner_user and metadata.get("api_role") != "patient":
            _note_usage(owner_user, "analysis", target=f"kayıt #{kid}")
            _live_mark(owner_user, "done", record_id=kid)
        result["kayit_id"] = kid
        result["comed_patient"] = (body.metadata or {}).get("comed_patient")
    except Exception as e:  # noqa: BLE001
        result["kayit_hatasi"] = str(e)
    return result


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # Tanıtım onenotes.ai'de; uygulama adresinin kökü girişi ya da kişinin ilk panelini açar.
    return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)


# Tanıtım sayfasındaki demo talepleri Yönetim Merkezi > Etkinlik'e düşer.
_DEMO_REQUESTS: dict[str, list[float]] = {}


@app.post("/demo-talebi")
async def demo_request(
    request: Request,
    name: str = Form(""),
    hospital: str = Form(""),
    contact: str = Form(""),
    note: str = Form(""),
    website: str = Form(""),
):
    if website.strip():  # bot tuzağı: insan bu alanı görmez
        return RedirectResponse("/?demo=ok#demo", status_code=303)
    ip = request.client.host if request.client else "?"
    now = datetime.now().timestamp()
    recent = [t for t in _DEMO_REQUESTS.get(ip, []) if now - t < 3600]
    if len(recent) >= 5 or not (name.strip() and hospital.strip() and contact.strip()):
        return RedirectResponse("/#demo", status_code=303)
    _DEMO_REQUESTS[ip] = recent + [now]
    db.activity_add(
        "web", "lead", target=hospital.strip()[:120],
        detail={"ad": name.strip()[:100], "iletişim": contact.strip()[:120],
                "not": note.strip()[:600]},
    )
    return RedirectResponse("/?demo=ok#demo", status_code=303)


@app.get("/legacy", response_class=HTMLResponse)
async def legacy_index(request: Request):
    if not roller.admin_oturumu(request):
        return RedirectResponse("/admin/login", status_code=303)
    return templates.TemplateResponse(
        request, "index.html",
        {"provider": config.label(), "version": config.APP_VERSION},
    )


@app.post("/analyze")
async def analyze_route(body: AnalyzeIn, _admin: dict = Depends(admin_auth)):
    return await analyze(body)


async def analyze(body: AnalyzeIn):
    text = (body.transcript or "").strip()
    if not text:
        return JSONResponse({"error": "Görüşme metni boş olamaz."}, status_code=400)
    release = _analysis_guard(body)
    try:
        try:
            result = await llm.analyze_all(text)
        except Exception as e:  # noqa: BLE001
            error_id = uuid.uuid4().hex[:8]
            logger.exception("Analiz hatası [%s]", error_id)
            return JSONResponse(
                {"error": public_error_message(e), "error_id": error_id},
                status_code=503,
            )
        return _store_analysis(body, text, result)
    finally:
        release()


@app.post("/analyze/stream")
async def analyze_stream_route(body: AnalyzeIn, _admin: dict = Depends(admin_auth)):
    return await analyze_stream(body)


async def analyze_stream(body: AnalyzeIn):
    """Gerçek rapor adımlarını satır satır bildir, sonunda normal analiz sonucunu gönder."""
    text = (body.transcript or "").strip()
    if not text:
        return JSONResponse({"error": "Görüşme metni boş olamaz."}, status_code=400)
    release = _analysis_guard(body)

    async def events():
        queue = asyncio.Queue()

        async def progress(event: dict):
            await queue.put({"type": "progress", **event})

        async def work():
            try:
                result = await llm.analyze_all(text, progress=progress)
                stored = _store_analysis(body, text, result)
                if (body.metadata or {}).get("api_role") == "patient":
                    stored = {
                        "hasta": stored.get("hasta") or {},
                        "kayit_id": stored.get("kayit_id"),
                        "comed_patient": stored.get("comed_patient"),
                        **(
                            {"kayit_hatasi": stored["kayit_hatasi"]}
                            if stored.get("kayit_hatasi") else {}
                        ),
                    }
                if (body.metadata or {}).get("api_role") in {"doctor", "patient"}:
                    stored = _without_vendor(stored)
                await queue.put({
                    "type": "result",
                    "data": stored,
                })
            except Exception as e:  # noqa: BLE001
                error_id = uuid.uuid4().hex[:8]
                logger.exception("Analiz hatası [%s]", error_id)
                await queue.put({
                    "type": "error",
                    "error": public_error_message(e),
                    "error_id": error_id,
                })
            finally:
                release()
                await queue.put(None)

        worker = asyncio.create_task(work())
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield json.dumps({"type": "heartbeat"}) + "\n"
                    continue
                if event is None:
                    break
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            if not worker.done():
                worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            release()

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/pdf")
async def pdf_route(body: PdfIn, _admin: dict = Depends(admin_auth)):
    return await pdf(body)


async def pdf(body: PdfIn):
    try:
        content, fname = pdf_report.build_pdf(body.rec, body.data)
        return Response(content=content, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"PDF oluşturulamadı: {e}"}, status_code=500)


@app.post("/transcribe")
async def transcribe_route(file: UploadFile = File(...), _admin: dict = Depends(admin_auth)):
    return await transcribe(file)


async def transcribe(file: UploadFile):
    data = await file.read()
    if not data:
        return JSONResponse({"error": "Ses dosyası boş."}, status_code=400)
    ad = file.filename or "kayit"
    mime = safe_audio_mime(file.content_type, ad)
    try:
        text, usage = await asyncio.to_thread(stt.transcribe, data, mime, ad)
        logger.info(
            "Ses işlendi: provider=%s model=%s transcript_source=%s segment_count=%s "
            "combined_text_chars=%s fallback_used=%s provider_fallback_used=%s "
            "fallback_text_chars=%s "
            "role_method=%s role_confidence=%s source_mime=%s processed_mime=%s bytes=%s",
            usage.get("provider"),
            usage.get("model"),
            usage.get("transcript_source"),
            usage.get("segment_count"),
            usage.get("combined_text_chars"),
            usage.get("fallback_used"),
            usage.get("provider_fallback_used"),
            (usage.get("fallback_usage") or {}).get("response_text_chars"),
            usage.get("role_method"),
            (usage.get("role_usage") or {}).get("confidence"),
            usage.get("source_mime"),
            usage.get("processed_mime"),
            len(data),
        )
        return {"transcript": text, "usage": usage,
                "audio_id": _pending_put(data, mime, ad)}
    except Exception as e:  # noqa: BLE001
        error_id = uuid.uuid4().hex[:8]
        logger.exception("Ses döküm hatası [%s]", error_id)
        return JSONResponse(
            {"error": public_error_message(e, islem="ses"), "error_id": error_id},
            status_code=503,
        )


# ============================ MOBILE API v1 ============================
@app.post("/api/v1/mobile/auth/login")
async def mobile_login(body: MobileLoginIn, request: Request):
    # Kurumsal (LDAP) adlar "ALAN\ad" ya da "ad@alan" yazılabilir; oturum
    # her zaman hesaptaki ada açılır.
    client = {"extension": "eklenti"}.get(body.client_type or "", "mobil")
    username = auth.giris_adi(body.username)
    kurumsal = await asyncio.to_thread(auth.giris_yontemi, username) == "ldap"
    if not config.PASSWORD_LOGIN and not kurumsal:
        # Şifreli giriş kapalı: eski eklenti/uygulama şifre kutusunu gösterse de girilmez.
        # Yalnız kurumsal (LDAP) hastanenin e-postası şifreyle (hastane şifresi) girer.
        _login_log(request, body.username, "kayitsiz", "Şifreyle denedi (şifreli giriş kapalı)", client)
        raise HTTPException(status_code=401, detail=KAYITSIZ_MESAJI)
    ip = request.client.host if request.client else ""
    role, problem = await asyncio.to_thread(auth.api_girisi, username, body.password, ip)
    if not role:
        _login_log(request, username, "reddedildi", problem or "Kullanıcı adı veya şifre hatalı", client)
        raise HTTPException(status_code=401, detail=problem or "Kullanıcı adı veya şifre hatalı")
    requested_role = (body.requested_role or "").strip().lower()
    if requested_role in {"doctor", "patient"} and requested_role != role:
        raise HTTPException(status_code=403, detail="Seçilen giriş türü hesapla eşleşmiyor")
    if role not in {"doctor", "patient"}:
        raise HTTPException(
            status_code=403,
            detail="Yönetici hesabı yalnızca /admin panelinde kullanılabilir",
        )
    user = username
    if role == "doctor":
        _note_login(user, body.client_type or "mobile")
        _login_log(request, user, "basarili", "Hastane şifresiyle (LDAP)" if kurumsal else "Şifreyle", client,
                   hospital_id=(auth.doktor_hesabi(user) or {}).get("hospital_id"))
    return _mobile_login_payload(user, role)


def _mobile_login_payload(user: str, role: str) -> dict:
    patient = auth.hasta_bilgisi(user) if role == "patient" else None
    return {
        "access_token": auth.api_token_uret(user, role),
        "token_type": "bearer",
        "expires_in": auth.MOBILE_API_MAX_AGE,
        "user": {
            "username": user,
            "role": role,
            "display_name": auth.kullanici_adi(user, role),
            **({"patient_no": patient.get("patient_no", user)} if patient else {}),
            **({"hospital": _doctor_hospital_public(user)} if role == "doctor" else {}),
        },
        "api_version": "v1",
    }


@app.post("/api/v1/mobile/auth/patient/otp/start")
async def mobile_patient_otp_start(body: PatientOtpStartIn):
    """Kimlik eşleşmesinden tek kullanımlık SMS oturumu başlat.

    Girilen numara T.C. kimlik numarası YA DA hasta numarası olabilir. COMED
    iş listesinde T.C. kimlik numarası bulunmuyor; kimlik ancak doktor hasta
    kartını açtığında — o da her kurulumda değil — okunabiliyor. Hasta
    numarası ise iş listesinde hazır olduğundan, hasta numarasıyla eşleşme
    doktorun kartı açmasını beklemeden çalışır.
    """
    numara = (body.tckn or "").strip()
    if not auth.valid_patient_lookup_number(numara):
        raise HTTPException(
            status_code=422,
            detail="T.C. kimlik numaranızı ya da hasta numaranızı girin",
        )
    try:
        birth_date = auth.normalize_birth_date(body.birth_date)
    except ValueError:
        raise HTTPException(status_code=422, detail="Doğum tarihi geçersiz") from None

    patient = None
    identity_hash = auth.patient_identity_hash(numara, birth_date) if auth.valid_tckn(numara) else ""
    number_hash = auth.patient_number_hash(numara, birth_date)
    if identity_hash:
        patient = db.comed_patient_by_identity(identity_hash)
    if not patient:
        patient = db.comed_patient_by_number(number_hash)
    if not patient:
        raise HTTPException(
            status_code=404,
            detail="Kimlik bilgileriyle eşleşen aktif COMED randevusu bulunamadı",
        )
    # Aynı bilgiler birden çok hastanede görünüyorsa oturum hiçbirine bağlanmaz
    # (güvenlik incelemesi 25 Kasım: başka hastanenin doktoru sahte satırla hastanın
    # girişini ve sonraki kaydını kendi hastanesine çekebiliyordu).
    if len(db.comed_patient_hospitals(identity_hash, number_hash)) > 1:
        raise HTTPException(
            status_code=409,
            detail="Bilgileriniz birden fazla hastanede kayıtlı; lütfen hastanenize başvurun",
        )

    # Oturum, randevuyu eşitleyen doktorun hastanesine bağlanır.
    challenge_id, otp_code, expires_in = auth.patient_otp_create(
        auth.patient_user(patient["patient_no"], db.doctor_hospital_id(patient.get("synced_by")))
    )
    sms_webhook = os.getenv("PATIENT_SMS_WEBHOOK_URL", "").strip()
    if sms_webhook:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(
                    sms_webhook,
                    json={
                        "patient_no": patient["patient_no"],
                        "phone_masked": patient.get("phone_masked") or "",
                        "code": otp_code,
                        "expires_in": expires_in,
                    },
                )
                response.raise_for_status()
        except Exception:
            logger.exception("Hasta OTP SMS servisi çağrılamadı")
            raise HTTPException(status_code=503, detail="SMS doğrulama servisine ulaşılamadı") from None
    elif not auth.PATIENT_TEST_OTP_ENABLED:
        raise HTTPException(status_code=503, detail="SMS doğrulama servisi yapılandırılmadı")

    return {
        "challenge_id": challenge_id,
        "expires_in": expires_in,
        "phone_masked": patient.get("phone_masked") or "kayıtlı telefon",
        "test_mode": auth.PATIENT_TEST_OTP_ENABLED,
    }


@app.post("/api/v1/mobile/auth/patient/otp/verify")
async def mobile_patient_otp_verify(body: PatientOtpVerifyIn):
    patient_user = auth.patient_otp_verify(body.challenge_id, body.code)
    if not patient_user:
        raise HTTPException(status_code=401, detail="Doğrulama kodu hatalı veya süresi doldu")
    patient_no, hospital_id = auth.patient_scope(patient_user)
    appointments = db.comed_patient_appointments(patient_no, limit=1, hospital_id=hospital_id)
    patient = appointments[0] if appointments else {}
    display_name = str(patient.get("patient_name") or "Hasta")
    return {
        "access_token": auth.api_token_uret(patient_user, "patient"),
        "token_type": "bearer",
        "expires_in": auth.MOBILE_API_MAX_AGE,
        "user": {
            "username": patient_user,
            "role": "patient",
            "display_name": display_name,
            "patient_no": patient_no,
        },
        "api_version": "v1",
    }


@app.get("/api/v1/mobile/auth/session")
async def mobile_session(user: dict = Depends(mobile_auth)):
    """Uygulama açılışında saklanan mobil oturumu doğrula."""
    patient_item = (
        (db.comed_patient_appointments(user.get("patient_no", user["user"]), limit=1,
                                       hospital_id=user.get("hospital_id")) or [{}])[0]
        if user["role"] == "patient" else {}
    )
    return {
        "valid": True,
        "user": {
            "username": user["user"],
            "role": user["role"],
            "display_name": patient_item.get("patient_name") or user.get("display_name") or user["user"],
            **(
                {"patient_no": user.get("patient_no", user["user"])}
                if user["role"] == "patient" else {}
            ),
        },
        "expires_in": auth.MOBILE_API_MAX_AGE,
    }


@app.get("/api/v1/mobile/health")
async def mobile_health():
    return {"status": "ok", "version": config.APP_VERSION, "api_version": "v1", "app": "OneNotes",
            # Eklenti/mobil "Kurum hesabıyla giriş" düğmesini buna göre gösterir.
            "sso": ["microsoft"] if sso.etkin() else []}


@app.post("/api/v1/mobile/transcribe")
async def mobile_transcribe(
    file: UploadFile = File(...),
    _user: dict = Depends(mobile_clinical_user),
):
    return await transcribe(file)


# ---- "Görüşmede" (hastane yöneticisi panelinde canlı durum) ----
# Kayıt sürerken istemci (doktor paneli, eklenti) yarım dakikada bir "recording"
# yoklar; ses gönderilince sunucu "processing", rapor kaydedilince "done" yazar.
class LiveIn(BaseModel):
    state: str = Field(pattern="^(recording|idle)$")
    patient: str = Field(default="", max_length=160)
    client: str = Field(default="", max_length=20)


def _live_mark(username: str, state: str, patient: str = "", client: str = "",
               record_id: int | None = None) -> None:
    """Doktorun canlı durumunu yaz; hasta hesabı ya da hata görüşmeyi etkilemez."""
    try:
        account = db.doctor_account_get(username)
        if not account:
            return
        if state == "idle":
            current = next((row for row in db.live_for_hospital(account.get("hospital_id"))
                            if row["doctor_user"] == username), None)
            # Vazgeçilen kayıt: durum düşer. Gönderilmiş görüşmenin analizi sürer.
            if current and current["state"] == "recording":
                db.live_clear(username)
            return
        db.live_set(username, state, account.get("hospital_id"), patient.strip(), client, record_id)
    except Exception:  # noqa: BLE001
        logger.exception("Canlı görüşme durumu yazılamadı")


@app.post("/api/v1/mobile/live")
async def mobile_live(body: LiveIn, user: dict = Depends(mobile_clinical_user)):
    if user.get("role") == "doctor":
        _live_mark(user["user"], body.state, body.patient,
                   {"extension": "eklenti"}.get(body.client, "mobil"))
    return {"ok": True}


@app.post("/api/v1/mobile/transcriptions")
async def mobile_transcription_start(
    file: UploadFile = File(...),
    user: dict = Depends(mobile_clinical_user),
):
    """Sesi hızla teslim al; uzun STT işini bağlantıdan bağımsız yürüt."""
    return await _start_transcription(file, user["user"], "onenotes-kayit.m4a")


async def _start_transcription(file: UploadFile, username: str, default_name: str):
    """Mobil ve doktor paneli aynı STT işini kullanır."""
    _require_quota(username)
    data = await file.read()
    if not data:
        return JSONResponse({"error": "Ses dosyası boş."}, status_code=400)
    if len(data) > stt.MAX_BYTES:
        return JSONResponse(
            {
                "error": (
                    f"Ses dosyası çok büyük ({len(data) // (1024 * 1024)} MB). "
                    f"Üst sınır {stt.MAX_BYTES // (1024 * 1024)} MB."
                )
            },
            status_code=413,
        )

    # Aynı kullanıcının aynı ses dosyasını tekrar göndermesi tek bir işe bağlanır.
    digest = hashlib.sha256()
    digest.update(username.encode("utf-8"))
    digest.update(b"\0")
    digest.update(data)
    job_id = digest.hexdigest()
    try:
        job = db.transcription_job_create(
            job_id,
            data,
            safe_audio_mime(file.content_type, file.filename or default_name),
            file.filename or default_name,
            requested_by=username,
            ttl_hours=config.PENDING_AUDIO_TTL_HOURS,
            max_active=config.STT_MAX_ACTIVE_JOBS,
            max_active_per_user=config.STT_MAX_ACTIVE_PER_USER,
        )
    except db.PendingCapacityFull as full:
        message = ("İşlenmeyi bekleyen kayıtlarınız var; biri bitince bu kayıt gönderilebilir."
                   if full.scope == "user" else
                   "Sunucu şu an çok yoğun; kayıt birkaç saniye içinde yeniden gönderilecek.")
        logger.warning("STT iş sınırı dolu (%s): user=%s", full.scope, username)
        return JSONResponse({"error": message}, status_code=429, headers={"Retry-After": "15"})
    _live_mark(username, "processing")
    if job["status"] != "completed":
        _ensure_transcription_task(job_id)
        job = db.transcription_job_get(job_id) or job
    return JSONResponse(
        _transcription_payload(job),
        status_code=200 if job["status"] == "completed" else 202,
    )


@app.get("/api/v1/mobile/transcriptions/{job_id}")
async def mobile_transcription_status(
    job_id: str,
    user: dict = Depends(mobile_clinical_user),
):
    return _transcription_status(job_id, user["user"])


def _transcription_status(job_id: str, username: str) -> dict:
    job = db.transcription_job_get(job_id)
    if not job or job.get("requested_by") != username:
        raise HTTPException(status_code=404, detail="Ses işleme kaydı bulunamadı")
    if job["status"] in {"queued", "processing"}:
        # Sunucu yeniden başladıysa veritabanındaki bekleyen işi kaldığı yerden başlat.
        _ensure_transcription_task(job_id)
        job = db.transcription_job_get(job_id) or job
    return _transcription_payload(job)


@app.post("/api/v1/mobile/analyze/stream")
async def mobile_analyze_stream(
    body: AnalyzeIn,
    user: dict = Depends(mobile_clinical_user),
):
    # Kota ve ses sahipliği ortak analiz kapısında (_analysis_guard).
    metadata = {
        **(body.metadata or {}),
        "api_user": user["user"],
        "api_role": user["role"],
    }
    # Eklentinin yan panelinden gelen kayıt "extension" olarak ayrı sayılır.
    source = "extension" if body.source == "extension" else "mobile"
    mobile_body = body.model_copy(update={"source": source, "metadata": metadata})
    return await analyze_stream(mobile_body)


@app.post("/api/v1/mobile/pdf/epikriz")
async def mobile_epikriz_pdf(
    body: MobileEpikrizPdfIn,
    _user: dict = Depends(mobile_doctor),
):
    """Doktor uygulamasındaki güncel epikrizi mevcut PDF şablonuyla üret."""
    try:
        content, fname = pdf_report.build_pdf("doktor", body.data)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except Exception as e:  # noqa: BLE001
        return JSONResponse(
            {"error": f"Epikriz PDF oluşturulamadı: {e}"},
            status_code=500,
        )


@app.post("/api/v1/mobile/pdf/saglik-raporu")
async def mobile_patient_report_pdf(
    body: MobileEpikrizPdfIn,
    _user: dict = Depends(mobile_patient),
):
    """Hasta uygulamasındaki sade sağlık raporunu PDF olarak üret."""
    try:
        content, fname = pdf_report.build_pdf("hasta", body.data)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except Exception as e:  # noqa: BLE001
        return JSONResponse(
            {"error": f"Sağlık raporu PDF oluşturulamadı: {e}"},
            status_code=500,
        )


@app.get("/api/v1/mobile/comed/worklist")
async def mobile_comed_worklist(user: dict = Depends(mobile_clinical_user)):
    """Doktorun iş listesini veya hastanın kendi eşleşen randevularını getir."""
    items = (
        db.comed_patient_appointments(user.get("patient_no", user["user"]),
                                      hospital_id=user.get("hospital_id"))
        if user["role"] == "patient"
        else db.comed_worklist(synced_by=user["user"])
    )
    base = _comed_web_base(user["user"]) if user["role"] == "doctor" else None
    return {
        "items": [_with_card_url(item, base) for item in items],
        "web_base_url": base or config.COMED_WEB_BASE_URL,
    }


def _comed_web_base(username: str) -> str:
    """Doktorun hastanesinin COMED adresi (Yönetim Merkezi); yoksa varsayılan."""
    account = auth.doktor_hesabi(username) or {}
    return (account.get("comed_web_base") or config.COMED_WEB_BASE_URL).rstrip("/")


def _safe_card_url(url, visit_id, base: str | None = None) -> str:
    """Kart adresi yalnız doktorun COMED'inde, o ziyaretin kartı olabilir.

    İş listesi eklentiden gelir; elle istekle "kart adresi" diye başka bir site
    (oltalama) yazılabiliyordu (26 Kasım). Uymayan adres atılır, ziyaret
    kimliğinden yeniden üretilir."""
    url = str(url or "").strip()
    parts = urlsplit(url) if url else None
    host = (urlsplit((base or config.COMED_WEB_BASE_URL)).hostname or "").lower()
    if (parts and parts.scheme == "https" and (parts.hostname or "").lower() == host
            and f"/hasta-tibbi-karti/{str(visit_id or '').strip()}/" in parts.path):
        return url
    return ""


_PRIVATE_WORKLIST_KEYS = ("patient_identity_hash", "patient_number_hash", "birth_date")


def _with_card_url(item: dict, base: str | None = None) -> dict:
    """Kart adresi boş olan eski kayıtlar da açılabilsin. Hasta eşleştirme
    özetleri istemciye gitmez."""
    item = {key: value for key, value in item.items() if key not in _PRIVATE_WORKLIST_KEYS}
    current = str(item.get("clinical_card_url") or "").strip()
    if current and _safe_card_url(current, item.get("visit_id"), base):
        return item
    url = comed_clinical_card_url(item.get("visit_id"), base)
    return {**item, "clinical_card_url": url} if url else item


def comed_clinical_card_url(visit_id, base: str | None = None) -> str:
    """Ziyaret kimliğinden COMED hasta kartı adresini üret.

    COMED iş listesi satırında kartın adresi yazmıyor; eskiden bu alan boş
    bırakılıyor ve ancak doktor o kartı bir kez açtığında doluyordu. Boş
    kaldığı sürece "COMED'e aktar" kartı açamıyor, boş bir sekme kalıyordu.
    Klinik kart kimliği henüz atanmamış kartlar da bu adresle açılabiliyor.
    """
    digits = str(visit_id or "").strip()
    if not digits.isdigit():
        return ""
    return (
        f"{(base or config.COMED_WEB_BASE_URL).rstrip('/')}/hasta-tibbi-karti/{digits}"
        "/patient-clinical-card/"
    )


@app.get("/api/v1/mobile/comed/panel")
async def mobile_comed_panel(
    visit_id: str = Query(default="", max_length=40),
    user: dict = Depends(mobile_doctor),
):
    """Eklentinin yan paneli: iş listesi + açık karttaki hastanın görüşmeleri.

    Yan panel COMED'in yanında doktor panelinin işini görür: iş listesindeyken
    hastaları, hasta kartındayken o hastanın kayıtlarını ve aktarım durumunu
    tek istekte alır.
    """
    username = user["user"]
    base = _comed_web_base(username)
    records = db.comed_records_for_doctor(username)
    counts: dict[str, int] = {}
    for record in records:
        if record["visit_id"]:
            counts[record["visit_id"]] = counts.get(record["visit_id"], 0) + 1
    worklist = [
        {**_with_card_url(item, base), "record_count": counts.get(str(item.get("visit_id") or ""), 0)}
        for item in db.comed_worklist(limit=200, synced_by=username)
    ]
    visit_id = visit_id.strip()
    visit_records = []
    if visit_id:
        for record in [r for r in records if r["visit_id"] == visit_id][:10]:
            transfer = db.comed_transfer_latest_for_record(record["id"]) or {}
            visit_records.append({
                **record,
                "transfer": _panel_transfer(transfer) if transfer else None,
            })
    return {"worklist": worklist, "records": visit_records, "web_base_url": base}


def _panel_transfer(transfer: dict) -> dict:
    """Yan panel için aktarım özeti: doktora bırakılan ve hata veren kalemler
    adıyla döner ki doktor kartta neyi tamamlayacağını panelde görsün."""
    report = ((transfer.get("debug") or {}).get("report") or {})
    review = [
        {"section": str(item.get("section") or ""), "item": str(item.get("item") or ""),
         "detail": comed_view.kisa_hata(item.get("detail")), "status": item.get("status")}
        for item in report.get("items") or []
        if isinstance(item, dict) and (item.get("status") in {"atlandı", "hata"} or item.get("kontrol"))
    ]
    # Eksik zorunlu alanlar (ağrı var, skor yok) ve AI'nin doldurdukları da
    # (status "ai"): doktor bunları görmeden Kaydet'e basarsa görüşmede açıkça
    # geçmeyen değer karta kalır. Yan panel "ai" olanları ayrı kutuda gösterir.
    if transfer.get("status") in {"ready_for_review", "completed"}:
        review += transfer.get("followups") or []
    review = review[:20]
    done = sum(1 for item in report.get("items") or []
               if isinstance(item, dict) and item.get("status") in {"eklendi", "oluşturuldu", "güncellendi"})
    return {
        **{key: transfer.get(key) for key in ("id", "status", "stale", "error")},
        "written": done,
        "review": review,
        # Kartın son yoklaması: {"text", "dx", "plan"} (yoklanmadıysa yok).
        "card_state": (transfer.get("debug") or {}).get("card_state"),
    }


@app.get("/api/v1/mobile/comed/records/{record_id}/epikriz")
async def mobile_comed_record_epikriz(record_id: int, user: dict = Depends(mobile_doctor)):
    """Yan panelde gösterilen AI epikriz. Yalnız kaydın doktoru okur; hasta özeti,
    yönetici raporu ve görüşme metni bu uçtan dönmez."""
    record = comed_view.align(db.getir_for_doctor(record_id, user["user"]))
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    epikriz = (record.get("doktor") or {}).get("epikriz") or {}
    keys = ("gorusmeTarihi", "sikayet", "oyku", "fizikMuayene", "baslangic", "agriSkoru",
            "onTani", "kesinTani", "icd", "tedavi", "lab", "plan", "kontrol", "ozgecmis", "soygecmis")
    return {"id": record["id"], "olusturma": record.get("olusturma"),
            "epikriz": {key: epikriz.get(key) for key in keys if key in epikriz}}


@app.get("/api/v1/mobile/comed/worklist/missing-identity")
async def mobile_comed_missing_identity(user: dict = Depends(comed_host_guard)):
    """Kimliği henüz alınmamış hastaları köprüye bildir.

    COMED iş listesi satırında T.C. kimlik numarası yok; kimlik yalnızca hasta
    kartındaki "Hasta Bilgileri" panelinde yazıyor. Köprü bu listeyi alıp
    ilgili kartı arka planda açar, kimliği okur ve kapatır; böylece hasta,
    doktorun kartı açmasını beklemeden randevusuna bağlanabilir.
    """
    items = [
        {
            "visit_id": item.get("visit_id"),
            "patient_name": item.get("patient_name") or "",
            "patient_no": item.get("patient_no") or "",
            "clinical_card_url": item.get("clinical_card_url")
            or comed_clinical_card_url(item.get("visit_id"), _comed_web_base(user["user"])),
        }
        for item in db.comed_worklist(limit=50, synced_by=user["user"])
        if not str(item.get("patient_identity_hash") or "").strip()
    ]
    return {"items": [item for item in items if item["clinical_card_url"]]}


@app.post("/api/v1/mobile/comed/worklist/sync")
async def mobile_comed_worklist_sync(
    body: ComedWorklistSyncIn,
    user: dict = Depends(comed_host_guard),
):
    # Her doktorun listesinde yalnız kendi hastaları olur. Liste COMED iş
    # listesinden gelir (replace=True: COMED o sayfada yalnız giriş yapan
    # doktorun hastalarını gösterir). Açılan karttan gelen (replace=False) ve
    # listede olmayan hasta ancak COMED'de bu doktorun hastasıysa eklenir:
    # meslektaşın hastasının kartını açmak onu bu doktorun listesine sokmaz.
    known: set[str] = set()
    bound = ""
    if not body.replace:
        known = {str(item.get("visit_id") or "")
                 for item in db.comed_worklist(limit=500, synced_by=user["user"])}
        bound = str((auth.doktor_hesabi(user["user"]) or {}).get("comed_user_id") or "").strip()
    skipped = 0
    sanitized_items = []
    for raw_item in body.items[:200]:
        item = dict(raw_item)
        # Hasta eşleştirme özetlerini yalnız sunucu üretir (T.C./numara + doğum tarihi).
        item.pop("patient_identity_hash", None)
        item.pop("patient_number_hash", None)
        comed_doctor = str(item.pop("comed_doctor_id", "") or "").strip()
        if not body.replace and str(item.get("visit_id") or "") not in known:
            if not (bound and comed_doctor and comed_doctor == bound):
                skipped += 1
                continue
        tckn = str(item.pop("tckn", item.pop("national_id", "")) or "")
        birth_date = str(item.pop("birth_date", "") or "")
        if tckn and birth_date:
            try:
                item["patient_identity_hash"] = auth.patient_identity_hash(tckn, birth_date)
            except ValueError:
                logger.warning("COMED hasta kimliği doğum tarihi geçersiz; visit=%s", item.get("visit_id"))
        # COMED iş listesinde T.C. kimlik numarası YOK; kimlik ancak hasta
        # kartı açıldığında -- o da her kurulumda değil -- okunabiliyor.
        # Hasta numarası ise satırda hazır. İkinci bir özet üretiyoruz ki
        # hasta, doktor kartı açmadan randevusuna bağlanabilsin.
        patient_no = str(item.get("patient_no") or "")
        if patient_no and birth_date:
            try:
                item["patient_number_hash"] = auth.patient_number_hash(patient_no, birth_date)
            except ValueError:
                logger.warning("COMED hasta numarası özeti üretilemedi; visit=%s", item.get("visit_id"))
        item.pop("phone", None)
        # Kart adresi boşsa ziyaret kimliğinden üret. Boş kaldığında doktor
        # panelinden aktarım hiç başlamıyor, boş bir sekme açılıyordu.
        base = _comed_web_base(user["user"])
        item["clinical_card_url"] = (
            _safe_card_url(item.get("clinical_card_url"), item.get("visit_id"), base)
            or comed_clinical_card_url(item.get("visit_id"), base))
        sanitized_items.append(item)
    count = db.comed_worklist_sync(
        sanitized_items, synced_by=user["user"], replace=body.replace
    )
    date_range = _comed_date_range(body.date_range) if body.replace else None
    if date_range:
        db.doctor_worklist_range_set(user["user"], *date_range)
    return {"synced": count, "skipped": skipped}


def _create_comed_transfer(
    record_id: int,
    patient: dict,
    requested_by: str,
    *,
    admin: bool = False,
) -> dict:
    record = (
        db.getir(record_id)
        if admin
        else db.getir_for_doctor(record_id, requested_by)
    )
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    if not patient.get("visit_id"):
        raise HTTPException(status_code=422, detail="COMED hasta/protokol bilgisi eksik")
    # Panel "COMED'de aç" bağlantısı bu adresten çizilir: yalnız doktorun COMED'i.
    base = _comed_web_base(requested_by) if not admin else None
    patient = {**patient, "clinical_card_url": (
        _safe_card_url(patient.get("clinical_card_url"), patient.get("visit_id"), base)
        or comed_clinical_card_url(patient.get("visit_id"), base))}
    recorded_visit = str(((record.get("metadata") or {}).get("comed_patient") or {}).get("visit_id") or "").strip()
    if recorded_visit and recorded_visit != str(patient.get("visit_id")).strip():
        raise HTTPException(status_code=409,
                            detail="Bu görüşme başka bir hastanın; açık kart o hastaya ait değil.")
    if not admin:
        owned_visits = {
            str(item.get("visit_id") or "")
            for item in db.comed_worklist(synced_by=requested_by)
        }
        if str(patient.get("visit_id")) not in owned_visits:
            raise HTTPException(
                status_code=403,
                detail="Hasta bu doktorun COMED iş listesinde değil",
            )
    trace_templates = db.comed_trace_list(
        limit=2000,
        captured_by=requested_by,
        method="POST",
    )
    bundle = comed_integration.build_transfer_bundle(
        record,
        patient,
        trace_templates=trace_templates,
    )
    if config.COMED_TRANSFER_MODE == "api":
        bundle["execution_mode"] = "comed_api"
    return db.comed_transfer_create(record_id, patient, bundle, requested_by)


@app.post("/api/v1/mobile/comed/transfers")
async def mobile_comed_transfer_create(
    body: ComedTransferIn,
    user: dict = Depends(mobile_doctor),
):
    return _create_comed_transfer(body.record_id, body.patient, user["user"])


@app.get("/api/v1/mobile/comed/transfers/{transfer_id}")
async def mobile_comed_transfer_get(
    transfer_id: int,
    user: dict = Depends(mobile_doctor),
):
    transfer = db.comed_transfer_get(transfer_id)
    if not transfer or transfer.get("requested_by") != user["user"]:
        raise HTTPException(status_code=404, detail="COMED aktarımı bulunamadı")
    return transfer


@app.get("/api/v1/mobile/comed/bridge/config")
async def mobile_comed_bridge_config(
    user: dict = Depends(mobile_doctor),
    x_onenotes_comed_host: str | None = Header(default=None),
    x_onenotes_extension_version: str | None = Header(default=None),
    x_onenotes_comed_user: str | None = Header(default=None),
    x_onenotes_comed_check: str | None = Header(default=None),
):
    """Eklentiye: bu hesap açık COMED sekmesinde çalışabilir mi, hangi sitelerde çalışır?

    ``sites`` Yönetim Merkezi > Eklenti ayarları'ndaki etkin COMED adresleridir;
    eklenti içerik betiklerini yalnız bunlara koyar (mağazaya yeni paket gerekmez).
    """
    allowed, hospital = _allowed_comed_host(user["user"])
    sent = str(x_onenotes_comed_host or "").strip().lower()
    version = str(x_onenotes_extension_version or "").strip()
    if version:
        db.doctor_extension_seen(user["user"], version)
    site_ok = not sent or _site_enabled(sent)
    # COMED'de açık doktor eklentideki hesapla aynı mı (yalnız COMED sekmesinden sorulunca).
    session_state, session_message = (
        _comed_session_state(user["user"], x_onenotes_comed_user) if sent else ("ok", ""))
    return {
        "allowed": site_ok and not (allowed and sent and sent != allowed),
        "site_enabled": site_ok,
        "comed_user_state": session_state,
        "comed_user_message": session_message,
        "comed_host": allowed,
        "hospital": hospital,
        "sites": [
            {key: site[key] for key in ("label", "origin", "match", "api_host")}
            for site in _doctor_sites(user["user"])
        ],
    }


@app.post("/api/v1/mobile/comed/bridge/bind")
async def mobile_comed_bridge_bind(
    user: dict = Depends(mobile_doctor),
    x_onenotes_comed_host: str | None = Header(default=None),
    x_onenotes_comed_user: str | None = Header(default=None),
):
    """Doktor yan panelde "COMED'deki doktor benim" dedi: hesap bu personele bağlanır.
    Personel başka hesaba bağlıysa ya da hesap başka personele bağlıysa 409."""
    _check_comed_host(user["user"], x_onenotes_comed_host)
    state, message = _comed_session_state(user["user"], x_onenotes_comed_user, bind=True)
    if state != "ok":
        raise HTTPException(status_code=409, detail=message)
    return {"ok": True}


class ComedIdentityIn(BaseModel):
    name: str = ""


@app.post("/api/v1/mobile/comed/bridge/identity")
async def mobile_comed_identity(body: ComedIdentityIn, user: dict = Depends(comed_host_guard),
                                x_onenotes_comed_host: str | None = Header(default=None)):
    """COMED'de oturum açan doktorun adı (eklenti COMED'in kendi hasta kartı
    yanıtından okur: getVisits'te ``doctor.id`` oturumdaki personelse
    ``doctor.fullName``). Doktor yalnız e-postasıyla açıldıysa görünen adı
    budur. Elle girilmiş ada dokunulmaz.

    Kapı comed_host_guard: eklentideki hesap bu COMED oturumunun doktoruna
    bağlı olmalı; başka doktorun COMED'inden gelen ad yazılmaz."""
    if not str(x_onenotes_comed_host or "").strip():
        raise HTTPException(status_code=400, detail="Ad yalnız COMED sekmesinden gelir")
    name = re.sub(r"\s+", " ", body.name or "").strip()[:120]
    if len(name) < 3 or not re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]", name):
        raise HTTPException(status_code=422, detail="Geçersiz ad")
    account = auth.doktor_hesabi(user["user"]) or {}
    source = str(account.get("name_source") or "")
    if source not in {"email", "microsoft", "ldap", "comed"} or account.get("display_name") == name:
        return {"updated": False, "display_name": account.get("display_name") or ""}
    db.doctor_account_update(user["user"], display_name=name, name_source="comed")
    db.activity_add(user["user"], "admin", target=user["user"],
                    detail={"action": "doctor.name_from_comed", "display_name": name},
                    hospital_id=account.get("hospital_id"))
    return {"updated": True, "display_name": name}


@app.get("/api/v1/mobile/comed/bridge/transfers")
async def mobile_comed_bridge_pending(
    visit_id: str | None = Query(default=None),
    user: dict = Depends(comed_host_guard),
):
    """Tarayıcı köprüsüne yalnız bekleyen taslakları verir; COMED tokenı almaz."""
    return {
        "items": db.comed_transfer_pending(
            visit_id=visit_id, requested_by=user["user"]
        )
    }


@app.post("/api/v1/mobile/comed/bridge/transfers/{transfer_id}/status")
async def mobile_comed_bridge_status(
    transfer_id: int,
    body: ComedTransferStatusIn,
    user: dict = Depends(comed_host_guard),
):
    existing = db.comed_transfer_get(transfer_id)
    if not existing or existing.get("requested_by") != user["user"]:
        raise HTTPException(status_code=404, detail="COMED aktarımı bulunamadı")
    # Eklenti yalnız "yürütülüyor / hata / COMED'de kaydedildi" bildirir; raporu
    # ve kart durumunu sunucu yazar (istemci "karta yazıldı" uyduramaz).
    if body.status not in {"filling", "failed", "completed"}:
        raise HTTPException(status_code=422, detail="Geçersiz COMED aktarım durumu")
    debug = body.debug
    if isinstance(debug, dict):
        debug = {**(existing.get("debug") or {}),
                 **{k: v for k, v in debug.items() if k not in {"report", "card_state"}}}
    try:
        transfer = db.comed_transfer_update(
            transfer_id, body.status, body.error, debug
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not transfer:
        raise HTTPException(status_code=404, detail="COMED aktarımı bulunamadı")
    return transfer


def _comed_identity_lock(username: str, results: dict) -> None:
    """OneNotes hesabının hangi COMED doktorlarının hastalarına aktarım yaptığını izle.

    İlk aktarımda hastanın COMED'deki doktoru (visit.doctorId) hesaba yazılır.
    Bu bağ, doktorun listesine yalnız kendi hastalarının girmesi için de
    kullanılır (bkz. worklist/sync: açılan kart ancak bu doktorun hastasıysa
    listeye eklenir). Listedeki hastaya rağmen farklı COMED doktoru çıkarsa
    Yönetim Merkezi > Etkinlik'e "farklı COMED doktoru" diye düşer.
    """
    if not (results.get("visit") or {}).get("ok"):
        return None
    visit = comed_api._first(comed_api._payload(results, "visit")) or {}
    doctor_id = str(visit.get("doctorId") or "").strip()
    account = auth.doktor_hesabi(username) or {}
    if not doctor_id or not account.get("id"):
        return None
    bound = str(account.get("comed_user_id") or "").strip()
    if not bound:
        db.doctor_account_update(username, comed_user_id=doctor_id)
        db.activity_add(username, "comed_lock", target=f"COMED doktor #{doctor_id}",
                        detail={"işlem": "bağlandı"}, hospital_id=account.get("hospital_id"))
    elif bound != doctor_id:
        db.activity_add(username, "comed_lock", target=f"COMED doktor #{doctor_id}",
                        detail={"işlem": "farklı COMED doktoru", "bağlı": bound},
                        hospital_id=account.get("hospital_id"))


# API aktarımında turlar arası COMED yanıtları veritabanında (comed_api_runs)
# durur; birden çok sunucu süreci aynı aktarımı kaldığı yerden sürdürebilir.
# Aktarımı ilk alan sekme yürütür; aynı hastanın kartı iki sekmede açıksa
# ikinci sekme 409 alıp çekilir (aynı istemin iki kez yazılmaması için).


@app.post("/api/v1/mobile/comed/bridge/transfers/{transfer_id}/api-step")
async def mobile_comed_bridge_api_step(
    transfer_id: int,
    body: ComedApiStepIn,
    user: dict = Depends(comed_host_guard),
):
    """COMED API aktarımının bir sonraki turu (bkz. comed_api.plan_next)."""
    transfer = db.comed_transfer_get(transfer_id)
    if not transfer or transfer.get("requested_by") != user["user"]:
        raise HTTPException(status_code=404, detail="COMED aktarımı bulunamadı")
    if transfer.get("status") not in {"queued", "filling"}:
        raise HTTPException(status_code=409, detail="Bu aktarım zaten bitti")
    if not body.claim:
        raise HTTPException(status_code=409, detail="Aktarımı yürüten sekme belirsiz")
    owner = db.comed_api_run_claim(transfer_id, body.claim)
    if owner != body.claim:
        raise HTTPException(status_code=409, detail="Bu aktarımı başka bir COMED sekmesi yürütüyor")
    results = db.comed_api_run_merge(transfer_id, body.results or {})
    _comed_identity_lock(user["user"], results)
    step = comed_api.plan_next(transfer.get("bundle") or {}, results)
    if step["done"]:
        db.comed_api_run_clear(transfer_id)
        _note_usage(
            user["user"], "transfer",
            target=f"protokol {transfer.get('visit_id')}",
            detail={"sonuç": "hata" if step["failed"] else "tamam",
                    "kayıt": sum(1 for item in (step["report"] or {}).get("items", [])
                                 if item.get("status") in {"eklendi", "oluşturuldu", "güncellendi"})},
        )
        debug = {
            "mode": "comed_api",
            "finished_at": datetime.now().isoformat(timespec="seconds"),
            "message": step["message"],
            "report": step["report"],
            "calls": len(results),
            "auto_sign": False,
        }
        db.comed_transfer_update(
            transfer_id,
            "failed" if step["failed"] else "ready_for_review",
            step["message"] if step["failed"] else None,
            debug,
        )
    else:
        # Uzun aktarım "takılmış" sayılmasın diye zaman damgası tazelenir.
        db.comed_transfer_update(transfer_id, "filling", None, {
            "mode": "comed_api", "stage": step["message"], "calls": len(results),
        })
    return step


class ComedCardCheckIn(BaseModel):
    visit_id: str
    results: dict[str, Any] = {}


@app.post("/api/v1/mobile/comed/bridge/card-check")
async def mobile_comed_bridge_card_check(
    body: ComedCardCheckIn,
    user: dict = Depends(comed_host_guard),
):
    """Karta yazılan aktarım hâlâ kartta mı? (bkz. comed_api.card_check)

    Doktor aktarılanların hepsini COMED'de silip kaydettiyse aktarım "removed"
    olur; yan panel ve doktor paneli kaydı yeniden "aktarılmadı" gösterir.
    Eklenti yalnız sunucunun verdiği salt-okunur çağrıları yürütür."""
    transfer = db.comed_transfer_finished_for_visit(body.visit_id, user["user"])
    if not transfer or not body.visit_id.isdigit():
        return {"calls": [], "done": True, "quiet": True}
    since = datetime.fromisoformat(str(transfer.get("created_at") or datetime.now().isoformat())[:19])
    step = comed_api.card_check(int(body.visit_id), comed_api.server_to_comed(since), body.results or {})
    if step["done"] and step["present"] is False:
        db.comed_transfer_update(transfer["id"], "removed", "Aktarılanlar COMED kartından silinmiş")
        return {"calls": [], "done": True, "removed": True}
    # Kartta bölüm bölüm ne duruyor (muayene metni / tanı / istem): yan panel muayene
    # metni silinmiş ya da kaydedilmemiş kartı "karta yazıldı" diye göstermesin.
    parts = step.get("parts")
    debug = transfer.get("debug") or {}
    if step["done"] and parts and debug.get("card_state") != parts:
        db.comed_transfer_update(transfer["id"], transfer["status"], transfer.get("error"),
                                 debug={**debug, "card_state": parts})
        return {"calls": [], "done": True}
    return {"calls": step["calls"], "done": step["done"], "quiet": True}


@app.post("/api/v1/mobile/comed/request-log")
async def mobile_comed_trace_capture(
    body: ComedTraceBatchIn,
    user: dict = Depends(mobile_doctor),
):
    """Capture sanitized API shapes from the authorized COMED test host only."""
    events = []
    for event in body.events[:100]:
        parsed = urlsplit(event.url)
        if parsed.scheme != "https" or parsed.hostname != "goztepetestapi.comed.mlpcare.com":
            continue
        safe_query = "&".join(
            part for part in parsed.query.split("&")
            if part and not _TRACE_SECRET_KEY.search(part.split("=", 1)[0])
        )
        safe_url = parsed._replace(query=safe_query, fragment="").geturl()
        events.append({
            "method": event.method,
            "url": safe_url,
            "status": event.status,
            "duration_ms": event.duration_ms,
            "request_body": _sanitize_trace_value(event.request_body),
            "response_body": _sanitize_trace_value(event.response_body),
            "captured_at": event.captured_at,
        })
    accepted = db.comed_trace_add(events, captured_by=user["user"])
    return {"accepted": accepted}


@app.get("/api/v1/mobile/comed/request-log")
async def mobile_comed_trace_list(
    limit: int = Query(default=250, ge=1, le=2000),
    method: str | None = Query(default=None),
    path_contains: str | None = Query(default=None),
    user: dict = Depends(mobile_doctor),
):
    """Return only the signed-in OneNotes user's sanitized COMED test traces."""
    return {
        "items": db.comed_trace_list(
            limit=limit,
            captured_by=user["user"],
            method=method,
            path_contains=path_contains,
        )
    }


def _in_current_hospital(user: dict, record: dict) -> bool:
    """Doktor başka hastaneye taşındıysa eski hastanesinin kayıtlarını açamaz."""
    if user.get("role") != "doctor" or record.get("hospital_id") is None:
        return True
    return record["hospital_id"] == db.doctor_hospital_id(user["user"])


@app.get("/api/v1/mobile/records")
async def mobile_records(
    limit: int = Query(default=100, ge=1, le=200),
    user: dict = Depends(mobile_auth),
):
    if user.get("role") == "admin":
        return {"records": db.liste(limit=limit), "stats": db.istatistik()}
    records = [item for item in db.liste(limit=limit, owner_user=user["user"], owner_role=user.get("role"))
               if _in_current_hospital(user, item)]
    return {
        "records": [_without_vendor(item) for item in records],
        "stats": {"kayit": len(records)},
    }


@app.get("/api/v1/mobile/records/{kid}")
async def mobile_record(kid: int, user: dict = Depends(mobile_auth)):
    owner = None if user.get("role") == "admin" else user["user"]
    record = db.getir(kid, owner_user=owner, owner_role=None if owner is None else user.get("role"))
    if not record or not _in_current_hospital(user, record):
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    record = comed_view.align(record)
    return record if owner is None else _without_vendor(record)


@app.delete("/api/v1/mobile/records/{kid}")
async def mobile_record_delete(kid: int, request: Request, user: dict = Depends(mobile_auth)):
    if user.get("role") == "admin":
        if not db.sil_kayit_ve_aktarimlar(kid):
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
        return {"deleted": True, "id": kid}
    if user.get("role") != "doctor":
        raise HTTPException(status_code=403, detail="Bu işlem için yetkiniz yok")
    _doktor_kaydini_sil(kid, user["user"], request.headers.get("x-onenotes-client") or "eklenti")
    return {"deleted": True, "id": kid}


def _doktor_kaydini_sil(kid: int, username: str, client: str) -> None:
    """Doktor kendi kaydını siler (5 Aralık): aynı hastaya yanlış/tekrar alınan
    görüşmeler alt alta birikmesin. Yalnız kendi (hastanesindeki) kaydı; aktarım
    sürerken silinmez. Analiz hakkı iade edilmez; etkinlik kaydında görünür."""
    record = db.getir_for_doctor(kid, username)
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    if db.comed_transfer_status(kid) in {"queued", "filling"}:
        raise HTTPException(status_code=409, detail="Bu kayıt şu an COMED'e aktarılıyor. Aktarım bitince ya da bırakılınca silebilirsiniz.")
    db.sil_kayit_ve_aktarimlar(kid)
    patient = ((record.get("metadata") or {}).get("comed_patient") or {})
    account = auth.doktor_hesabi(username) or {}
    db.activity_add(username, "record_delete", target=str(kid),
                    detail={"client": client[:20], "visit_id": str(patient.get("visit_id") or "")},
                    hospital_id=account.get("hospital_id"))


# ============================== DOCTOR ==============================
# Chrome Web Store eklenti sayfasi herkese acik bir gizlilik politikasi linki istiyor.
@app.get("/gizlilik", response_class=HTMLResponse)
async def privacy_page(request: Request):
    return templates.TemplateResponse(
        request, "privacy.html", {"version": config.APP_VERSION.lstrip("v")}
    )


# ---- Tek giriş (30 Kasım): doktor, hastane yöneticisi ve admin aynı kapıdan girer ----
# Kişi e-postasını yazar; kurum hesabıysa Microsoft'a, değilse şifreye gider. Dönüşte
# sahip olduğu her rolün oturumu açılır (bkz. roller.py). /doctor/login aynı sayfadır:
# eklentinin köprüsü çıkışı bu adresten anlar (doctor_bridge.js), adres değişmemeli.
LOGIN_PAGE = "/giris"
# Şifreli giriş kapalıyken (config.PASSWORD_LOGIN) kayıtlı olmayan e-postaya verilen yanıt.
KAYITSIZ_MESAJI = "Bu e-posta OneNotes'a kayıtlı değil. Hastane yöneticinizle görüşün."
LDAP_SIFRE_IPUCU = ("Hastanenizde bilgisayara girerken kullandığınız şifre. OneNotes saklamaz; "
                    "yalnız hastanenizin sunucusuna sorulur.")


def _login_log(request: Request | None, email: str, result: str, detail: str = "",
               client: str = "web", hospital_id: int | None = None) -> None:
    """Giriş denemesini yaz (admin panelinde "Giriş denemeleri"). Giriş bunun yüzünden düşmez."""
    try:
        db.login_attempt_add(
            email, result, detail, client,
            ip=request.client.host if request is not None and request.client else "",
            user_agent=request.headers.get("user-agent", "") if request is not None else "",
            hospital_id=hospital_id)
    except Exception:  # noqa: BLE001
        logger.exception("Giriş denemesi yazılamadı")


def _sso_client(login_state: dict) -> str:
    return {"/extension": "eklenti", "/mobile": "mobil"}.get(login_state.get("next") or "", "web")


@app.get("/giris", response_class=HTMLResponse)
@app.get("/doctor/login", response_class=HTMLResponse)
async def login_page(request: Request, cikis: str = ""):
    # Doktor/yönetici oturumu açıksa paneline gider (eklentinin "OneNotes'a giriş yap"
    # düğmesi /doctor/login açar). Çıkıştan dönüşte (?cikis=1) ve yalnız admin
    # oturumu varken form görünür: admin ayrıdır, aynı tarayıcıda doktor da girebilir.
    found = roller.oturumlar(request)
    if found and not cikis:
        return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)
    return _doctor_login_page(request, None)


@app.get("/rol/{rol}")
async def switch_role(rol: str, request: Request):
    """Rol sekmesi: o rolün oturumu yoksa kişinin kendi kimliğiyle açılır.
    Kurum hesabıysa Microsoft'a (çoğunlukla tek tıkla döner), değilse girişe."""
    target = {"doctor": "/doctor", "manager": "/hastane"}.get(rol)
    found = roller.oturumlar(request)
    if not target or not found:
        return RedirectResponse(LOGIN_PAGE, status_code=303)
    if rol in found:
        return RedirectResponse(target, status_code=303)
    user = next(iter(found.values()))["user"]
    if rol not in roller.kisinin_rolleri(request):
        return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)
    if await asyncio.to_thread(auth.giris_yontemi, user) == "microsoft":
        return RedirectResponse(f"/auth/microsoft/start?hint={quote(user)}&next={target}", status_code=303)
    return RedirectResponse(LOGIN_PAGE, status_code=303)


@app.get("/panel")
async def first_panel(request: Request):
    return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)


def _doctor_login_page(request: Request, hata: str | None, status_code: int = 200, **extra):
    return templates.TemplateResponse(
        request, "giris.html",
        {"hata": hata, "version": config.APP_VERSION, "sso": sso.etkin(), **extra},
        status_code=status_code,
    )


# ---- Kurum hesabıyla giriş (Microsoft Entra ID) ----
@app.get("/auth/microsoft/start")
async def microsoft_login_start(request: Request, next: str = "/doctor", hint: str = "",
                                app_request: str = "", app_challenge: str = "",
                                ext_redirect: str = "", silent: str = ""):
    """Doktoru hastanesinin Microsoft giriş sayfasına gönder (eklenti ve mobil de bunu açar).

    Eklenti (next=/extension) bunu chrome.identity penceresinde açar: Microsoft'ta
    açık oturum varsa (silent=1) hiçbir şey sorulmadan eklentiye döner."""
    app_info = ({"redirect": ext_redirect, "challenge": app_challenge} if next == "/extension"
                else {"id": app_request, "challenge": app_challenge})
    try:
        url, state_cookie = sso.baslat(next, hint, app_info, silent=silent == "1" and next == "/extension")
    except sso.GirisHatasi as exc:
        if next == "/extension" and sso.extension_redirect_ok(ext_redirect):
            return _extension_return(ext_redirect, error="invalid_request", message=str(exc))
        return _doctor_login_page(request, str(exc), 400)
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(sso.STATE_COOKIE, state_cookie, max_age=sso.STATE_MAX_AGE, httponly=True,
                        samesite="lax", path="/auth/microsoft",
                        secure=config.PUBLIC_BASE_URL.startswith("https://"))
    return response


@app.get(sso.CALLBACK_PATH)
async def microsoft_login_callback(request: Request, code: str = "", state: str = "",
                                   error: str = "", error_description: str = ""):
    """Microsoft'tan dönüş: kimliği doğrula, OneNotes hesabına bağla, panele al."""
    # Eklentinin girişiyse her sonuç (hata da) eklentinin kendi adresine döner.
    pending_state = sso.durum_oku(request.cookies.get(sso.STATE_COOKIE, "")) or {}
    ext_app = pending_state.get("app") if pending_state.get("next") == "/extension" else None
    try:
        if error:
            raise sso.GirisHatasi(sso.hata_mesaji(error, error_description))
        claims, login_state = await asyncio.to_thread(
            sso.tamamla, code, state, request.cookies.get(sso.STATE_COOKIE, ""))
    except sso.GirisHatasi as exc:
        _login_log(request, pending_state.get("h", ""), "hata", str(exc), _sso_client(pending_state))
        if ext_app:
            response = _extension_return(ext_app["redirect"], error=error or "login_failed", message=str(exc))
        else:
            response = _doctor_login_page(request, str(exc), 401)
        response.delete_cookie(sso.STATE_COOKIE, path="/auth/microsoft")
        return response
    except Exception:  # noqa: BLE001 - Microsoft yanıtı beklenmedik biçimde
        logger.exception("Kurum girişi tamamlanamadı")
        _login_log(request, pending_state.get("h", ""), "hata", "Microsoft yanıtı işlenemedi",
                   _sso_client(pending_state))
        if ext_app:
            return _extension_return(ext_app["redirect"], error="server_error", message=sso.hata_mesaji(None))
        return _doctor_login_page(request, sso.hata_mesaji(None), 502)
    app_request = login_state.get("app")
    if not (login_state.get("next") in {"/extension", "/mobile"} and app_request):
        # Web girişi: kişinin bütün rolleri (doktor, hastane yöneticisi, admin).
        response = _web_roles_login(request, claims, login_state.get("next") or "")
        response.delete_cookie(sso.STATE_COOKIE, path="/auth/microsoft")
        return response
    account, problem = auth.kurum_hesabi_girisi(claims)
    email = auth._kurum_kimligi(claims)[2]
    if not account:
        _login_log(request, email, "reddedildi", problem or "", _sso_client(login_state))
        if ext_app:
            response = _extension_return(ext_app["redirect"], error="account", message=problem or "")
        else:
            response = _doctor_login_page(request, problem, 401)
        response.delete_cookie(sso.STATE_COOKIE, path="/auth/microsoft")
        return response
    _login_log(request, email, "basarili", "Doktor", _sso_client(login_state), account.get("hospital_id"))
    if login_state.get("next") == "/extension" and app_request:
        # Eklenti: tek kullanımlık kodu yalnız eklentinin kendi adresine ver;
        # kod, eklentinin sakladığı doğrulayıcı olmadan oturuma çevrilemez.
        one_time = secrets.token_urlsafe(32)
        db.sso_mobile_put(EXTENSION_CODE_PREFIX + one_time, app_request["challenge"], account["username"])
        response = _extension_return(app_request["redirect"], code=one_time)
    elif login_state.get("next") == "/mobile" and app_request:
        # Mobil: tarayıcıda oturum açılmaz. Tek kullanımlık kod yalnız bu telefondaki
        # uygulamaya (onenotes://giris-tamam) gider; uygulama onu doğrulayıcısıyla
        # /api/v1/mobile/auth/sso/mobile'da oturuma çevirir. Girişi başlatan başka
        # biri kodu göremez, kendi doğrulayıcısı da bu kodla eşleşmez.
        one_time = secrets.token_urlsafe(32)
        db.sso_mobile_put(MOBILE_CODE_PREFIX + one_time, app_request["challenge"], account["username"])
        response = templates.TemplateResponse(
            request, "giris.html",
            {"hata": None, "bilgi": "Giriş tamamlandı. OneNotes uygulamasına dönülüyor…",
             "version": config.APP_VERSION, "sso": False, "yalniz_bilgi": True,
             "uygulamaya_don": f"onenotes://giris-tamam?code={one_time}"})
    response.delete_cookie(sso.STATE_COOKIE, path="/auth/microsoft")
    return response


def _web_roles_login(request: Request, claims: dict, next_path: str) -> Response:
    """Microsoft'tan dönen kişinin rollerini bul, her biri için oturum aç."""
    manager, manager_problem = auth.kurum_yonetici_girisi(claims)
    _, _, upn = auth._kurum_kimligi(claims)
    doctor, doctor_problem = None, None
    # Yalnız yönetici olan kişiye (doktor kaydı yoksa) doktor hesabı aranmaz;
    # "kendiliğinden katıl" açık hastanede onay bekleyen doktor kaydı da açılmaz.
    if db.doctor_account_get(upn) or not manager:
        doctor, doctor_problem = auth.kurum_hesabi_girisi(claims)
    if not (doctor or manager):
        problem = (doctor_problem or manager_problem
                   or "OneNotes hesabınız yok. Hastane yöneticinize başvurun.")
        _login_log(request, upn, "reddedildi", problem)
        return _doctor_login_page(request, problem, 401)
    targets = {"doctor": "/doctor", "manager": "/hastane"}
    roles = [role for role, ok in (("doctor", doctor), ("manager", manager)) if ok]
    target = next_path if next_path in {targets[r] for r in roles} else targets[roles[0]]
    response = RedirectResponse(target, status_code=303)
    _login_log(request, upn, "basarili",
               " + ".join({"doctor": "Doktor", "manager": "Hastane yöneticisi"}[r] for r in roles),
               hospital_id=(doctor or manager).get("hospital_id"))
    if doctor:
        _note_login(doctor["username"], "web-kurum")
        roller.cerez_yaz(response, "doctor", doctor["username"], remember=True)
    if manager:
        _note_manager_login(manager)
        roller.cerez_yaz(response, "manager", manager["username"], remember=True)
    return response


def _note_manager_login(account: dict) -> None:
    db.manager_update(account["username"], last_login_at=datetime.now().isoformat(timespec="seconds"))
    db.activity_add(account["username"], "login", detail={"client": "hastane paneli"},
                    hospital_id=account["hospital_id"])


@app.get("/api/v1/mobile/auth/method")
async def mobile_login_method(request: Request, username: str = Query(default="", max_length=200)):
    """Giriş ekranı: bu kullanıcı adı Microsoft'a mı yönlendirilir, şifre mi sorulur?
    'kayitsiz': şifreli giriş kapalı, bu e-posta kurum hesabı değil (eklenti/mobil uyarır)."""
    method = await asyncio.to_thread(auth.giris_yontemi, username)
    if method == "kayitsiz":
        # Microsoft'a gidenler dönüşte yazılır; burada yalnız orada biten deneme.
        _login_log(request, username, "kayitsiz", "Eklenti/mobil giriş ekranı", "uygulama")
    # 'ldap': eski eklenti/uygulama "microsoft" dışındaki yanıtta şifre kutusunu açar;
    # yenileri kutunun adını "Hastane şifreniz" yapar.
    return {"method": method,
            "message": KAYITSIZ_MESAJI if method == "kayitsiz" else LDAP_SIFRE_IPUCU if method == "ldap" else "",
            "password_label": "Hastane şifreniz" if method == "ldap" else "Şifre"}


EXTENSION_CODE_PREFIX = "ext:"
MOBILE_CODE_PREFIX = "mob:"


def _extension_return(redirect: str, **params: str) -> Response:
    """Eklentinin kimlik penceresine dönüş (chromiumapp.org adresi; doğrulanmış)."""
    query = "&".join(f"{key}={quote(str(value)[:300])}" for key, value in params.items() if value)
    return RedirectResponse(f"{redirect}?{query}", status_code=303)


class ExtensionSsoIn(BaseModel):
    code: str
    verifier: str


def _sso_code_login(prefix: str, body: ExtensionSsoIn, client: str, owner: str) -> dict:
    """Tek kullanımlık kurum girişi kodunu oturuma çevir (eklenti ve mobil).

    Kodu sunucu üretip yalnız istemcinin kendi dönüş adresine verdi
    (chromiumapp.org ya da onenotes://); doğrulayıcının SHA-256 özeti girişi
    başlatırken verilenle tutmalı. Kod bir kez kullanılır ve 5 dakikada düşer."""
    code = body.code.strip()
    if not sso.APP_REQUEST_RE.match(code):
        raise HTTPException(status_code=400, detail="Geçersiz giriş kodu")
    pending = db.sso_mobile_get(prefix + code)
    if not pending:
        raise HTTPException(status_code=401, detail="Giriş kodu geçersiz ya da süresi doldu. Yeniden deneyin.")
    digest = base64.urlsafe_b64encode(hashlib.sha256(body.verifier.encode()).digest()).decode().rstrip("=")
    if not hmac.compare_digest(digest, pending["challenge"]):
        raise HTTPException(status_code=403, detail=f"Giriş isteği bu {owner} ait değil")
    if not db.sso_mobile_take(pending["id"]):
        raise HTTPException(status_code=401, detail="Giriş kodu zaten kullanıldı. Yeniden deneyin.")
    username = pending["username"]
    if not auth.doktor_bilgisi(username):
        raise HTTPException(status_code=401, detail="Hesabınız kullanılamıyor. Hastane yöneticinize başvurun.")
    _note_login(username, client)
    return _mobile_login_payload(username, "doctor")


@app.post("/api/v1/mobile/auth/sso/extension")
async def mobile_sso_extension(body: ExtensionSsoIn):
    """Eklenti, Microsoft girişinden dönen tek kullanımlık kodu oturuma çevirir."""
    return _sso_code_login(EXTENSION_CODE_PREFIX, body, "extension-kurum", "eklentiye")


@app.post("/api/v1/mobile/auth/sso/mobile")
async def mobile_sso_mobile(body: ExtensionSsoIn):
    """Mobil uygulama, onenotes://giris-tamam ile aldığı kodu oturuma çevirir."""
    return _sso_code_login(MOBILE_CODE_PREFIX, body, "mobile-kurum", "uygulamaya")


@app.post("/api/v1/mobile/auth/sso/collect")
async def mobile_sso_collect():
    """Eski yol (uygulama sonucu sunucudan çekiyordu): girişi başlatan başka biri de
    çekebildiği için kapatıldı. Eski uygulama güncellenmeli."""
    raise HTTPException(status_code=410, detail="OneNotes uygulamasını güncelleyin; bu giriş yolu kapatıldı.")


@app.get(sso.CONSENT_PATH, response_class=HTMLResponse)
async def microsoft_admin_consent(request: Request, admin_consent: str = "", tenant: str = "",
                                  error: str = "", error_description: str = ""):
    """Hastane bilgi işleminin verdiği Microsoft yönetici onayının sonucu."""
    ok = admin_consent.strip().lower() == "true" and not error
    message = ("Onay verildi. Bu kurumun doktorları artık OneNotes'a kurum hesaplarıyla girebilir "
               "(hesapları Yönetim Merkezi'nden açılmış olmalı)." if ok
               else "Onay tamamlanamadı: " + sso.hata_mesaji(error, error_description))
    return templates.TemplateResponse(
        request, "giris.html",
        {"hata": None if ok else message, "bilgi": message if ok else None,
         "version": config.APP_VERSION, "sso": False, "yalniz_bilgi": ok},
        status_code=200 if ok else 400,
    )


@app.post("/giris")
@app.post("/doctor/login")
async def unified_login(
    request: Request,
    user: str = Form(""),
    password: str = Form(""),
    remember: str = Form(""),
):
    user = user.strip()
    # Robot doğrulaması her adımda (e-posta ve şifre); kapalıysa geçer.
    method = await asyncio.to_thread(auth.giris_yontemi, user)
    kurumsal = method == "ldap"
    if not await console.captcha_ok(request):
        _login_log(request, user, "robot", "Robot doğrulaması geçmedi")
        return _doctor_login_page(request, captcha.MESSAGE, 400, kullanici=user, kurumsal=kurumsal,
                                  parola_adimi=bool(password) and (config.PASSWORD_LOGIN or kurumsal))
    # Kurum e-postası (örn. @mlpcare.com) yazıldıysa şifre sorulmaz, Microsoft açılır.
    # LDAP hastanesinin e-postasıysa şifre kutusu açılır; şifre hastanenin dizinine sorulur.
    if method == "microsoft":
        _login_log(request, user, "yonlendirildi", "Microsoft giriş sayfasına gönderildi")
        return RedirectResponse(f"/auth/microsoft/start?hint={quote(user)}&next=/panel", status_code=303)
    if method == "kayitsiz":
        # Şifreli giriş kapalı: şifre kutusu hiç açılmaz, gelen şifre de denenmez.
        _login_log(request, user, "kayitsiz", "Kurum hesabı değil" if user else "E-posta boş")
        return _doctor_login_page(request, KAYITSIZ_MESAJI, 401, kullanici=user)
    if not password:
        # Şifreli ya da kurumsal (LDAP) hesap: ikinci adımda şifre kutusu açılır.
        return _doctor_login_page(request, None, 200, kullanici=user, parola_adimi=True, kurumsal=kurumsal)
    user = auth.giris_adi(user)
    ip = request.client.host if request.client else ""
    # Şifreli giriş: bu kullanıcı adının doktor ve/veya yönetici kaydı. Yalnız var
    # olan kayıt denenir (hatalı şifre sayacı bir kez artsın).
    has_doctor = bool(db.doctor_account_get(user))
    manager_row = db.manager_get(user, with_hash=True) or {}
    # Microsoft girişli ("!sso") yönetici kaydı şifreyle denenmez; LDAP'lı ("!ldap")
    # yönetici hastane şifresiyle girer.
    manager_hash = str(manager_row.get("password_hash") or "")
    has_manager = bool(manager_row) and (not manager_hash.startswith("!")
                                         or manager_row.get("hospital_login_mode") == "ldap")
    doctor = manager = None
    problem = None
    if has_doctor or not has_manager:
        doctor, problem = auth.doktor_girisi(user, password, ip)
    if has_manager and (doctor or not has_doctor):
        if doctor and kurumsal:
            # Aynı kişi, aynı dizin: şifre ikinci kez sorulmaz (sayaç da iki kez artmaz).
            manager = auth.yonetici_bilgisi(user)
        else:
            manager, manager_problem = auth.yonetici_girisi(user, password, ip)
            problem = problem or manager_problem
    if not (doctor or manager):
        _login_log(request, user, "reddedildi", problem or "Kullanıcı adı veya şifre hatalı.",
                   hospital_id=(manager_row or {}).get("hospital_id"))
        return _doctor_login_page(request, problem or "Kullanıcı adı veya şifre hatalı.", 401,
                                  kullanici=user, parola_adimi=True, kurumsal=kurumsal)
    # "Beni hatırla" işaretliyse oturum 12 saat yerine 30 gün yaşar.
    hatirla = str(remember).strip().lower() in {"1", "true", "on", "yes"}
    response = RedirectResponse("/doctor" if doctor else "/hastane", status_code=303)
    _login_log(request, user, "basarili", "Hastane şifresiyle (LDAP)" if kurumsal else "Şifreyle",
               hospital_id=(doctor or manager).get("hospital_id"))
    if doctor:
        _note_login(doctor["username"], "web")
        roller.cerez_yaz(response, "doctor", doctor["username"], remember=hatirla)
    if manager:
        _note_manager_login(manager)
        roller.cerez_yaz(response, "manager", manager["username"], remember=hatirla)
    return response


@app.get("/cikis")
@app.get("/doctor/logout")
async def logout_everywhere(request: Request):
    # Tek çıkış: bütün rol oturumları kapanır. ?cikis=1 ile /doctor/login'e dönülür;
    # sayfadaki eklenti köprüsü (doctor_bridge.js) eklentiyi de çıkarır.
    # Başka bir sitenin bağlantısı oturumu kapatamaz (tarayıcı Sec-Fetch-Site bildirir).
    if request.headers.get("sec-fetch-site") == "cross-site":
        return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)
    for rol, oturum in roller.oturumlar(request).items():
        _oturumlari_oldur(oturum["user"], rol, "web")
    response = RedirectResponse("/doctor/login?cikis=1", status_code=303)
    roller.hepsini_sil(response)
    return response


def _oturumlari_oldur(username: str, rol: str, client: str) -> None:
    """Çıkış sunucuda da geçerli olsun (5 Aralık): o ana kadar verilmiş bütün
    token'lar (web çerezi, eklenti, mobil) düşer. Yalnız çerez silmek yetmez;
    eklentide kalan token panele geri girebilirdi. +1: çıkışla aynı saniyede
    verilmiş token da düşsün (token zamanı saniye çözünürlüğünde)."""
    now = int(time.time()) + 1
    try:
        if rol == "doctor":
            db.doctor_account_update(username, tokens_valid_after=now)
            account = auth.doktor_hesabi(username) or {}
            db.activity_add(username, "logout", detail={"client": client[:20]},
                            hospital_id=account.get("hospital_id"))
        elif rol == "manager":
            db.manager_update(username, tokens_valid_after=now)
    except Exception:  # noqa: BLE001
        logger.exception("Çıkışta oturumlar kapatılamadı: %s", username)
    auth.web_oturum_kapat(username, rol)


@app.post("/oturum/canli")
async def web_session_alive(request: Request, kapandi: int = 0):
    """Açık panel sekmesi oturumu 15 sn'de bir canlı tutar (static/oturum.js). Sekme
    kapanırken kapandi=1 gelir: oturum birkaç saniyede düşer, başka açık panel sekmesi
    hemen yeniden canlandırmazsa. Başka bir site oturumu canlı tutamaz."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="Geçersiz istek")
    roles = roller.tazele(request, closing=bool(kapandi))
    if not roles:
        raise HTTPException(status_code=401, detail="Oturum kapandı")
    return {"roller": roles}


@app.post("/api/v1/mobile/auth/logout")
async def mobile_logout(request: Request, user: dict = Depends(mobile_auth)):
    """Eklentiden/mobilden çıkış: doktorun bütün oturumları sunucuda kapanır,
    doktor paneli de düşer. İstemci kendi token'ını ayrıca siler."""
    if user["role"] == "doctor":
        client = request.headers.get("x-onenotes-client") or "eklenti"
        _oturumlari_oldur(user["user"], "doctor", client)
    return {"ok": True}


@app.get("/doctor", response_class=HTMLResponse)
async def doctor_panel(request: Request):
    session = web_session(request)
    if not session or session.get("role") != "doctor":
        return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)
    roller.tazele(request)
    return templates.TemplateResponse(
        request,
        "doctor.html",
        {"user": session, "version": config.APP_VERSION, "roller": roller.sekmeler(request, "doctor")},
    )


@app.get("/doctor/api/overview")
async def doctor_overview(request: Request):
    session = doctor_auth(request)
    username = session["user"]
    records = db.liste_for_doctor(username, limit=200)
    # Doktor paneli hastaya tıklanınca yalnız o hastaya bağlı görüşmeleri
    # gösterebilsin. Yönetim listesini hafif tutmak için metadata normalde
    # özet satırda yok; doktor panelinin sınırlı listesinde burada ekliyoruz.
    can_hear = _doctor_can_hear(username)
    for summary in records:
        full = db.getir_for_doctor(summary["id"], username)
        summary["metadata"] = (full or {}).get("metadata", {})
        summary["ses_var"] = can_hear and bool(summary.get("ses_var"))
    return {
        "user": session,
        "records": [_without_vendor(item) for item in records],
        "stats": {"kayit": len(records)},
        # Kart adresi boşsa üretilir; boş adres aktarımı hiç başlatmıyordu.
        "worklist": [
            _with_card_url(item, _comed_web_base(username))
            for item in db.comed_worklist(limit=200, synced_by=username)
        ],
        # COMED iş listesindeki tarih aralığı; panel görüşme süzgecini bununla açar.
        "worklist_range": db.doctor_worklist_range(username),
    }


@app.get("/doctor/api/whoami")
async def doctor_whoami(request: Request):
    """Eklenti, bağlı kaldığı sürece doktor paneli oturumunu buradan yoklar: oturum
    yoksa (401) eklenti de çıkar; panelde başka doktor açıksa ona geçer.
    Mağazadaki 4.5.0 bunu yalnız açık COMED sekmesinden sorar ve oturum düşünce
    eklentiyi kapatır; COMED'de çalışan doktor paneli kapattı diye atılmasın diye bu
    yoklama oturumu canlı tutar. 4.6.0 "X-OneNotes-Passive: 1" gönderir: tutmaz."""
    session = doctor_auth(request)
    if request.headers.get("x-onenotes-passive") != "1":
        auth.web_oturum_tazele(request.cookies.get(auth.COOKIE, ""))
    return {"username": session["user"]}


@app.get("/doctor/api/extension-token")
async def doctor_extension_token(request: Request):
    """Doktor paneli açıkken eklentiyi aynı doktora bağla.

    Eklentiye ayrıca kullanıcı adı/şifre yazdırmamak için panelin içindeki
    köprü betiği (doctor_bridge.js) bu ucu aynı kökenden çağırır ve dönen
    API anahtarını eklentiye iletir.
    """
    session = doctor_auth(request)
    user = session["user"]
    return {
        "access_token": auth.api_token_uret(user, "doctor"),
        "username": user,
        "display_name": auth.kullanici_adi(user, "doctor"),
        "hospital": _doctor_hospital_public(user),
    }


EXTENSION_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "comed_bridge_extension")


@app.get("/dev/extension-version")
async def dev_extension_version():
    """Yerel geliştirmede eklenti dosyalarının parmak izi.

    Paketlenmemiş eklenti bunu izler; değişince kendini diskten yeniden
    yükler. Yalnız ONENOTES_DEV=1 iken açıktır.
    """
    if os.getenv("ONENOTES_DEV") != "1":
        raise HTTPException(status_code=404, detail="Bulunamadı")
    # Chrome'a başka bir klasör yüklüyse (geliştirme aynası) parmak izi o
    # klasörden alınır; aksi hâlde dosyalar kopyalanmadan eklenti yenilenebilir.
    folder = os.getenv("ONENOTES_DEV_EXTENSION_DIR") or EXTENSION_DIR
    digest = hashlib.sha1()
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if os.path.isfile(path) and name.endswith((".js", ".json", ".html", ".css")):
            digest.update(name.encode())
            with open(path, "rb") as handle:
                digest.update(handle.read())
    return {"hash": digest.hexdigest()}


@app.api_route("/dev/log", methods=["GET", "POST"])
async def dev_log(request: Request, m: str = ""):
    """Yerel geliştirmede eklenti arka plan hatalarını sunucu günlüğüne yazar.

    Eklentinin arka planından POST sunucuya ulaşmadı; GET (?m=...) ulaşıyor.
    """
    if os.getenv("ONENOTES_DEV") != "1":
        raise HTTPException(status_code=404, detail="Bulunamadı")
    text = (m or (await request.body()).decode("utf-8", errors="replace"))[:2000]
    logger.warning("[eklenti] %s", text)
    print(f"[eklenti] {text}", flush=True)
    return {"ok": True}


@app.get("/doctor/api/records/{kid}")
async def doctor_record(kid: int, request: Request):
    session = doctor_auth(request)
    record = db.getir_for_doctor(kid, session["user"])
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    record["ses_var"] = _doctor_can_hear(session["user"]) and bool(record.get("ses_var"))
    # Epikriz COMED'e giden veriyle aynı kaynaktan gösterilir (comed_view).
    return _without_vendor(comed_view.align(record))


@app.delete("/doctor/api/records/{kid}")
async def doctor_record_delete(kid: int, request: Request):
    session = doctor_auth(request)
    _doktor_kaydini_sil(kid, session["user"], "web")
    return {"deleted": True, "id": kid}


@app.post("/doctor/api/transcriptions")
async def doctor_transcription_start(request: Request, file: UploadFile = File(...)):
    """Doktor paneli kaydı: mobildeki gibi ses arka planda metne dökülür."""
    session = doctor_auth(request)
    return await _start_transcription(file, session["user"], "onenotes-kayit.webm")


@app.post("/doctor/api/live")
async def doctor_live(body: LiveIn, request: Request):
    """Doktor paneli kayıt sürerken yoklar (hastane yöneticisi "Görüşmede" görür)."""
    session = doctor_auth(request)
    _live_mark(session["user"], body.state, body.patient, "web")
    return {"ok": True}


@app.get("/doctor/api/transcriptions/{job_id}")
async def doctor_transcription_status(job_id: str, request: Request):
    session = doctor_auth(request)
    return _transcription_status(job_id, session["user"])


@app.post("/doctor/api/analyze/stream")
async def doctor_analyze_stream(body: AnalyzeIn, request: Request):
    """Kayıt doktorun kendisine yazılır; COMED hastası metadata'da gelir."""
    session = doctor_auth(request)
    metadata = {
        **(body.metadata or {}),
        "api_user": session["user"],
        "api_role": "doctor",
    }
    doctor_body = body.model_copy(update={"source": "doctor_web", "metadata": metadata})
    return await analyze_stream(doctor_body)


@app.post("/doctor/api/comed/transfers")
async def doctor_transfer(body: ComedTransferIn, request: Request):
    session = doctor_auth(request)
    return _create_comed_transfer(body.record_id, body.patient, session["user"])


@app.get("/doctor/api/comed/transfers/{transfer_id}")
async def doctor_transfer_status(transfer_id: int, request: Request):
    session = doctor_auth(request)
    transfer = db.comed_transfer_get(transfer_id)
    if not transfer or transfer.get("requested_by") != session["user"]:
        raise HTTPException(status_code=404, detail="COMED aktarımı bulunamadı")
    return transfer


@app.post("/doctor/api/comed/transfers/{transfer_id}/cancel")
async def doctor_transfer_cancel(transfer_id: int, request: Request):
    """Takılmış bir aktarımı bırak ki doktor yeniden deneyebilsin.

    Eklenti kapalıysa, COMED sekmesi açılmadıysa ya da köprü yanıt vermediyse
    aktarım "queued" durumunda asılı kalıyor ve "COMED'e aktar" düğmesi
    sonsuza kadar pasif kalıyordu.
    """
    session = doctor_auth(request)
    transfer = db.comed_transfer_get(transfer_id)
    if not transfer or transfer.get("requested_by") != session["user"]:
        raise HTTPException(status_code=404, detail="COMED aktarımı bulunamadı")
    if transfer.get("status") in {"completed", "ready_for_review"}:
        raise HTTPException(
            status_code=409,
            detail="Bu aktarım COMED'e zaten işlendi; kartı açıp kontrol edin.",
        )
    return db.comed_transfer_update(
        transfer_id, "failed", "Doktor aktarımı bıraktı"
    )


# (1 Aralık güvenlik) Ses dosyasının türü istemciden gelir; kayıtta ve sunarken
# yalnız ses türlerine izin verilir. Yoksa "text/html" diye yüklenen bir dosya
# kendi sitemizden sayfa/betik gibi açılabilirdi (CSP 'self' delinirdi).
_AUDIO_MIMES = {
    "audio/webm", "video/webm", "audio/ogg", "audio/mpeg", "audio/mp3", "audio/mp4",
    "audio/m4a", "audio/x-m4a", "audio/aac", "audio/wav", "audio/x-wav", "audio/wave",
    "audio/flac", "audio/x-flac", "audio/3gpp", "audio/amr",
}
_AUDIO_BY_EXT = {"webm": "audio/webm", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg",
                 "mp3": "audio/mpeg", "mpeg": "audio/mpeg", "m4a": "audio/mp4", "mp4": "audio/mp4",
                 "aac": "audio/aac", "wav": "audio/wav", "flac": "audio/flac", "3gp": "audio/3gpp",
                 "amr": "audio/amr"}


def safe_audio_mime(mime: str | None, name: str | None = "") -> str:
    """İstemcinin bildirdiği türü yalnız ses türlerine indir (parametreler korunur:
    audio/webm;codecs=opus). Ses değilse dosya adından, o da yoksa audio/mpeg."""
    raw = str(mime or "").strip().lower()
    base = raw.split(";", 1)[0].strip()
    if base in _AUDIO_MIMES:
        return raw if all(ch.isalnum() or ch in "/;=-+. ," for ch in raw) else base
    ext = str(name or "").rsplit(".", 1)[-1].lower() if "." in str(name or "") else ""
    return _AUDIO_BY_EXT.get(ext, "audio/mpeg")


def _audio_response(request: Request, data: bytes, mime: str, name: str) -> Response:
    """Ses yanıtını HTTP Range destekli döndür.

    Range desteği olmadan tarayıcı ses dosyasında ileri/geri atlayamıyor ve
    oynatma sık sık takılıyor. Yönetici ve doktor panelleri aynı davranışı
    kullansın diye tek yerde toplandı.
    """
    size = len(data)
    mime = safe_audio_mime(mime, name)
    suffix = name.rsplit(".", 1)[-1] if "." in name else ""
    extension = "." + suffix if suffix.isascii() and suffix.isalnum() else ""
    headers = {
        # Ses yanıtı hiçbir koşulda sayfa ya da betik gibi çalışmasın.
        "Content-Security-Policy": "sandbox; default-src 'none'",
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=600",
        "Content-Disposition": (
            f'inline; filename="kayit{extension}"; filename*=UTF-8\'\'{quote(name)}'
        ),
    }
    if request.method == "HEAD":
        headers["Content-Length"] = str(size)
        return Response(status_code=200, media_type=mime, headers=headers)
    try:
        bounds = _byte_range(request.headers.get("range"), size)
    except (TypeError, ValueError):
        headers["Content-Range"] = f"bytes */{size}"
        return Response(status_code=416, headers=headers)
    if bounds is None:
        headers["Content-Length"] = str(size)
        return Response(content=data, media_type=mime, headers=headers)
    start, end = bounds
    chunk = data[start:end + 1]
    headers.update({
        "Content-Range": f"bytes {start}-{end}/{size}",
        "Content-Length": str(len(chunk)),
    })
    return Response(content=chunk, status_code=206, media_type=mime, headers=headers)


@app.api_route("/doctor/audio/{kid}", methods=["GET", "HEAD"])
async def doctor_audio(kid: int, request: Request):
    session = doctor_auth(request)
    if not _doctor_can_hear(session["user"]):
        raise HTTPException(status_code=403, detail="Ses kayıtlarını dinleme izniniz yok")
    got = db.ses_getir_for_doctor(kid, session["user"])
    if not got:
        raise HTTPException(status_code=404, detail="Bu kayıtta ses yok")
    data, mime, name = got
    return _audio_response(request, data, mime, name)


@app.api_route("/hastane/api/records/{kid}/audio", methods=["GET", "HEAD"])
async def hospital_record_audio(kid: int, request: Request,
                                session: dict = Depends(console.hospital_manager)):
    if not console.manager_can_hear(session):
        raise HTTPException(status_code=403, detail="Ses kayıtları izniniz yok")
    got = db.audio_for_hospital(kid, session["hospital_id"])
    if not got:
        raise HTTPException(status_code=404, detail="Bu kayıtta ses yok")
    data, mime, name = got
    return _audio_response(request, data, mime, name)


@app.get("/doctor/pdf/{kid}")
async def doctor_pdf(kid: int, request: Request):
    return await doctor_pdf_report(kid, "doktor", request)


@app.get("/doctor/pdf/{kid}/{rec}")
async def doctor_pdf_report(kid: int, rec: str, request: Request):
    """Doktor paneli; yönetici panelindeki üç raporu da PDF olarak verir."""
    session = doctor_auth(request)
    record = db.getir_for_doctor(kid, session["user"])
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    rec = _admin_report_type(rec)
    if rec == "yonetim":
        # Yönetim raporu doktora açık değil (12 Kasım 2026 kararı).
        raise HTTPException(status_code=404, detail="Rapor bulunamadı")
    record = comed_view.align(record)
    try:
        content, filename = pdf_report.build_pdf(rec, record[rec])
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"PDF oluşturulamadı: {e}"}, status_code=500)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ============================== ADMIN ==============================
@app.get("/admin/login", response_class=HTMLResponse)
async def admin_login_sayfa(request: Request):
    if roller.admin_oturumu(request):
        return RedirectResponse(ADMIN_HOME, status_code=303)
    return templates.TemplateResponse(request, "login.html", {"hata": None})


# Yöneticinin açılış sayfası Yönetim Merkezi; ses kayıtları listesi /admin'de durur.
ADMIN_HOME = "/admin/yonetim"


@app.post("/admin/login")
async def admin_login(request: Request, user: str = Form(""), password: str = Form("")):
    if not await console.captcha_ok(request):
        return templates.TemplateResponse(request, "login.html", {"hata": captcha.MESSAGE}, status_code=400)
    if not auth.dogrula_giris(user, password):
        hata = ("Yönetici şifresi sunucuda ayarlanmamış (ADMIN_PASS)."
                if auth.yonetici_sifresi_zayif() else "Kullanıcı adı veya şifre hatalı.")
        return templates.TemplateResponse(
            request, "login.html", {"hata": hata}, status_code=401)
    resp = RedirectResponse(ADMIN_HOME, status_code=303)
    roller.cerez_yaz(resp, "admin", user)
    return resp


@app.get("/admin/logout")
async def admin_logout():
    # Admin ayrı: yalnız admin oturumu kapanır, admin girişine dönülür.
    resp = RedirectResponse("/admin/login", status_code=303)
    resp.delete_cookie(auth.ADMIN_COOKIE)
    return resp


def _with_doctor_and_hospital(kayitlar: list[dict]) -> list[dict]:
    """Yönetici listesinde her kaydın doktoru ve hastanesi görünsün (süzmek için)."""
    accounts = {a["username"]: a for a in db.doctor_account_list()}
    out = []
    for item in kayitlar:
        doctor_user = item.get("assigned_doctor_user") or item.get("owner_user") or ""
        account = accounts.get(doctor_user)
        out.append({
            **item,
            "doctor_user": doctor_user if account else "",
            "doctor_name": (account or {}).get("display_name") or "",
            "hospital_id": (account or {}).get("hospital_id") or "",
            "hospital_name": (account or {}).get("hospital_name") or "",
        })
    return out


@app.get("/admin", response_class=HTMLResponse)
async def admin(request: Request):
    if not roller.admin_oturumu(request):
        return RedirectResponse("/admin/login", status_code=303)
    kayitlar = _with_doctor_and_hospital(db.liste())
    hospitals = sorted({(k["hospital_id"], k["hospital_name"]) for k in kayitlar if k["hospital_name"]},
                       key=lambda item: item[1])
    doctors = sorted({(k["doctor_user"], k["doctor_name"]) for k in kayitlar if k["doctor_user"]},
                     key=lambda item: item[1])
    return templates.TemplateResponse(
        request, "admin.html",
        {"kayitlar": kayitlar, "filter_hospitals": hospitals, "filter_doctors": doctors,
         "stat": db.istatistik(), "user": auth.ADMIN_USER,
         "provider": config.label(), "version": config.APP_VERSION,
         "db_backend": "postgres" if db.DATABASE_URL else "sqlite"},
    )


@app.get("/admin/kayit/{kid}")
async def admin_kayit(kid: int, request: Request):
    admin_auth(request)
    k = db.getir(kid)
    if not k:
        return JSONResponse({"error": "Kayıt bulunamadı."}, status_code=404)
    return comed_view.align(k)


@app.post("/admin/comed/transfer/{kid}")
async def admin_comed_transfer(kid: int, request: Request):
    admin_auth(request)
    record = db.getir(kid)
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    patient = (record.get("metadata") or {}).get("comed_patient") or {}
    return _create_comed_transfer(kid, patient, "admin", admin=True)


@app.get("/admin/comed/request-log")
async def admin_comed_traces(
    request: Request,
    limit: int = Query(default=250, ge=1, le=2000),
    method: str | None = Query(default=None),
    path_contains: str | None = Query(default=None),
):
    admin_auth(request)
    return {
        "items": db.comed_trace_list(
            limit=limit,
            method=method,
            path_contains=path_contains,
        )
    }


@app.get("/admin/comed-view", response_class=HTMLResponse)
async def admin_comed_trace_view(
    request: Request,
    limit: int = Query(default=200, ge=1, le=500),
):
    """Protected HTML view used to verify test request shapes in Chrome."""
    admin_auth(request)
    payload = json.dumps(
        {"items": db.comed_trace_list(limit=limit)},
        ensure_ascii=False,
        indent=2,
    )
    return HTMLResponse(
        "<!doctype html><html lang='tr'><meta charset='utf-8'>"
        "<title>COMED API kayıtları</title>"
        "<body><pre id='comed-request-log'>" + escape(payload) + "</pre></body></html>",
        headers={"Cache-Control": "no-store"},
    )


def _byte_range(value: str | None, size: int) -> tuple[int, int] | None:
    """Validate a single HTTP byte range and return inclusive bounds."""
    if not value:
        return None
    if size <= 0 or not value.startswith("bytes=") or "," in value:
        raise ValueError("invalid range")
    spec = value[6:].strip()
    if "-" not in spec:
        raise ValueError("invalid range")
    start_text, end_text = spec.split("-", 1)
    if not start_text:
        suffix = int(end_text)
        if suffix <= 0:
            raise ValueError("invalid range")
        return max(size - suffix, 0), size - 1
    start = int(start_text)
    end = int(end_text) if end_text else size - 1
    if start < 0 or start >= size or end < start:
        raise ValueError("invalid range")
    return start, min(end, size - 1)


@app.api_route("/admin/ses/{kid}", methods=["GET", "HEAD"])
async def admin_ses(kid: int, request: Request):
    admin_auth(request)
    got = db.ses_getir(kid)
    if not got:
        return JSONResponse({"error": "Bu kayıtta ses yok."}, status_code=404)
    data, mime, ad = got
    return _audio_response(request, data, mime, ad)


def _admin_report_type(rec: str) -> str:
    """Eski/önbellekte kalmış admin istemcilerindeki rapor adlarını kabul et."""
    key = (rec or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "hasta": "hasta",
        "hasta_ozeti": "hasta",
        "doktor": "doktor",
        "doctor": "doktor",
        "epikriz": "doktor",
        "doktor_epikrizi": "doktor",
        "yonetim": "yonetim",
        "yonetim_raporu": "yonetim",
    }
    # Bu uç yalnızca rapor sekmelerinden çağrılır; bilinmeyen eski değer epikrizdir.
    return aliases.get(key, "doktor")


@app.post("/admin/pdf/{kid}/{rec}")
async def admin_pdf(kid: int, rec: str, request: Request):
    admin_auth(request)
    k = db.getir(kid)
    if not k:
        return JSONResponse({"error": "Kayıt bulunamadı."}, status_code=404)
    rec = _admin_report_type(rec)
    k = comed_view.align(k)
    try:
        content, fname = pdf_report.build_pdf(rec, k[rec])
        return Response(content=content, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"PDF oluşturulamadı: {e}"}, status_code=500)


@app.delete("/admin/kayit/{kid}")
async def admin_sil(kid: int, request: Request):
    admin_auth(request)
    return {"silindi": db.sil(kid)}


@app.get("/health")
async def public_health(request: Request):
    if roller.admin_oturumu(request):
        return await health()
    return {"status": "ok", "version": config.APP_VERSION}


async def health():
    openai_configured = bool(config.OPENAI_API_KEY)
    return {
        "status": "ok",
        "version": config.APP_VERSION,
        "model": config.GEMINI_MODEL,
        "stt_provider": "OpenAI",
        "stt_model": config.OPENAI_STT_MODEL,
        "stt_primary_model": config.OPENAI_STT_MODEL,
        "stt_provider_fallback_model": None,
        "stt_fallback_model": config.OPENAI_STT_FALLBACK_MODEL,
        "role_model": config.GEMINI_MODEL,
        "stt_api_configured": openai_configured,
        "elevenlabs_stt_configured": False,
        "openai_stt_configured": openai_configured,
        "audio_converter": False,
    }
