# -*- coding: utf-8 -*-
"""
OneNotes Yönetim Merkezi — yalnız bizim (platform sahibi) kullandığımız panel.

Hastane (müşteri) açılır; lisans süresi, doktor koltuğu ve aylık görüşme
kotası verilir. Doktor hesapları burada üretilir; şifre yalnız üretildiği anda
bir kez gösterilir, veritabanında yalnız özeti durur. Her yönetim işlemi
etkinlik kaydına yazılır.

Hastane paneli (/hastane): hastanenin kendi yöneticisi (başhekim, bilgi işlem)
yalnız kendi doktorlarını açar, şifre sıfırlar, kapatır ve kendi kullanımını
görür. Koltuk, kota, lisans ve COMED adresi yalnız bizde kalır.

Kurum girişi: hastane Microsoft (Entra ID) ya da kendi dizinini (LDAP / Active
Directory) kullanıyorsa doktor hesabı şifresiz açılır, doktor kurum hesabıyla
girer. Ayarları yalnız biz gireriz; hesabı açıp kapatmak yine bizde ve hastane
yöneticisindedir.
"""
import asyncio
import re
import time
import unicodedata
from datetime import date, datetime

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

import auth
import captcha
import config
import db
import ldap_auth
import roller
import sso

router = APIRouter()
templates = None  # main.py bağlar (Jinja2Templates aynı örnek kullanılsın)

# Hastane yöneticisinin oturumu ayrı çerezde: aynı tarayıcıda bizim yönetici
# ya da doktor oturumuyla karışmaz, birini açmak ötekini düşürmez (bkz. roller.py).
MANAGER_COOKIE = auth.MANAGER_COOKIE
LOGIN_PAGE = "/giris"

ACTIVITY_LABELS = {
    "login": "Giriş",
    "logout": "Çıkış",
    "analysis": "Görüşme analizi",
    "transfer": "COMED aktarımı",
    "admin": "Yönetim işlemi",
    "comed_lock": "COMED doktoru",
    "lead": "Demo talebi",
}


def _admin_session(request: Request) -> dict | None:
    return roller.admin_oturumu(request)


def console_admin(
    request: Request,
    x_onenotes_console: str | None = Header(default=None),
) -> dict:
    """Yönetici oturumu + (değiştiren isteklerde) kendi başlığımız.

    Çerez SameSite=Lax; ayrıca özel başlık şartı başka siteden gelen sahte
    isteği (CSRF) tamamen keser: tarayıcı bu başlığı başka kökenden eklemez.
    """
    session = _admin_session(request)
    if not session:
        raise HTTPException(status_code=401, detail="Yönetici oturumu gerekli")
    if request.method != "GET" and x_onenotes_console != "1":
        raise HTTPException(status_code=403, detail="Geçersiz istek")
    return session


class HospitalIn(BaseModel):
    name: str
    comed_web_base: str = ""
    comed_api_base: str = ""
    seat_limit: int = 0
    monthly_quota: int = 0
    # "Sınırsız" kutucukları. Gönderilmezse (eski istemci) 0 eskisi gibi sınırsızdır.
    seat_unlimited: bool | None = None
    quota_unlimited: bool | None = None
    # Lisans başlangıcı; yeni hastanede boşsa bugün.
    license_from: str | None = None
    license_until: str | None = None
    active: bool = True
    notes: str | None = None
    # Ses kayıtları saklansın mı, hastane yöneticisi dinleyebilir mi.
    audio_store: bool | None = None
    audio_manager: bool | None = None
    # Kurumsal giriş; gönderilmeyen alan değişmez.
    login_mode: str | None = None
    ldap_url: str | None = None
    ldap_user_format: str | None = None
    ldap_base_dn: str | None = None
    ldap_group: str | None = None
    ldap_auto_join: bool | None = None
    ldap_ca_pem: str | None = None
    ldap_tls_name: str | None = None
    # Microsoft kurum alan adı (mlpcare.com) ya da kiracı kimliği; kaydederken çözülür.
    sso_domain: str | None = None


class DoctorIn(BaseModel):
    hospital_id: int
    # Yeni form yalnız e-posta ister; ad doktor COMED'e (ya da Microsoft'a) ilk
    # girdiğinde oradan gelir. Ad + kullanıcı adı yolu eski istemciler için durur.
    email: str | None = None
    display_name: str = ""
    username: str | None = None
    audio: bool | None = None  # doktor kendi görüşmesinin sesini dinleyebilsin mi


class DoctorBulkIn(BaseModel):
    hospital_id: int
    names: str


class DoctorActiveIn(BaseModel):
    active: bool


class DoctorAudioIn(BaseModel):
    allowed: bool


class DoctorEditIn(BaseModel):
    display_name: str | None = None
    hospital_id: int | None = None


class ManagerIn(BaseModel):
    display_name: str = ""
    username: str | None = None
    doctor: bool = False  # yönetici aynı zamanda doktor (koltuk kullanır, kayıt alır)
    audio: bool = True  # ses izni 2. kademe (hastane izni kapalıysa etkisiz)


class ManagerUpdateIn(BaseModel):
    audio: bool | None = None
    doctor: bool | None = None


class OwnDoctorIn(BaseModel):
    email: str | None = None
    display_name: str = ""
    username: str | None = None
    audio: bool | None = None  # ses izni 3. kademe; yalnız sesi dinleyebilen yönetici verir


class OwnDoctorBulkIn(BaseModel):
    names: str


# ------------------------------------------------------------------ yardımcılar
_TITLES = re.compile(
    r"^(prof|doç|doc|dr|uzm|op|yrd|öğr|ogr|gör|gor|asist|asst)\.?$", re.IGNORECASE
)
_TR_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _clean_url(value: str) -> str:
    value = (value or "").strip().rstrip("/")
    if value and not re.match(r"^https://[a-z0-9.-]+(:\d+)?(/[\w./-]*)?$", value, re.I):
        raise HTTPException(status_code=400, detail=f"Geçersiz adres: {value}")
    return value


def _clean_date(value: str | None, label: str = "Lisans bitişi") -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{label} YYYY-AA-GG olmalı") from exc


def _limit_values(body: HospitalIn) -> dict:
    """Doktor koltuğu ve aylık görüşme hakkı: sayı ya da "Sınırsız" kutucuğu.

    "0 = sınırsız" kuralı kalktı: kutucuk işaretli değilse sınır en az 1 olmalı.
    Kutucuğu bilmeyen eski istemci (alan hiç gelmez) için 0 yine sınırsızdır."""
    values = {}
    for limit, flag, label in (("seat_limit", "seat_unlimited", "Doktor koltuğu"),
                               ("monthly_quota", "quota_unlimited", "Aylık görüşme hakkı")):
        number = max(0, int(getattr(body, limit) or 0))
        unlimited = getattr(body, flag)
        unlimited = number <= 0 if unlimited is None else bool(unlimited)
        if not unlimited and number < 1:
            raise HTTPException(status_code=400,
                                detail=f"{label} en az 1 olmalı; sınır istemiyorsanız 'Sınırsız'ı işaretleyin")
        values[limit] = number
        values[flag] = unlimited
    return values


def _ldap_values(body: HospitalIn) -> dict:
    values = {}
    if body.login_mode is not None:
        if body.login_mode not in {"password", "ldap", "microsoft"}:
            raise HTTPException(status_code=400,
                                detail="Giriş yöntemi 'password', 'ldap' ya da 'microsoft' olmalı")
        values["login_mode"] = body.login_mode
    if body.ldap_url is not None:
        url = " ".join(ldap_auth.adresler(body.ldap_url))[:600]
        if url and not ldap_auth.adres_gecerli(url):
            raise HTTPException(status_code=400,
                                detail="LDAP adresi ldaps://sunucu:636 biçiminde olmalı (en çok 4 sunucu, yalnız LDAP portları)")
        values["ldap_url"] = url
    if body.ldap_tls_name is not None:
        name = body.ldap_tls_name.strip().lower()[:200]
        if name and not sso.DOMAIN_RE.match(name):
            raise HTTPException(status_code=400, detail="Sertifikadaki ad bir sunucu adı olmalı (örn. dc01.hastane.local)")
        values["ldap_tls_name"] = name
    if body.ldap_user_format is not None:
        user_format = body.ldap_user_format.strip()[:200]
        if user_format and not ldap_auth.bicim_gecerli(user_format):
            raise HTTPException(status_code=400,
                                detail="Kullanıcı biçiminde {email} ya da {user} geçmeli (örn. {email}, HASTANE\\{user})")
        values["ldap_user_format"] = user_format
    if body.ldap_base_dn is not None:
        values["ldap_base_dn"] = body.ldap_base_dn.strip()[:300]
    if body.ldap_group is not None:
        values["ldap_group"] = body.ldap_group.strip()[:300]
    if body.ldap_auto_join is not None:
        values["ldap_auto_join"] = bool(body.ldap_auto_join)
    if body.ldap_ca_pem is not None:
        pem = body.ldap_ca_pem.strip()
        if pem and "-----BEGIN CERTIFICATE-----" not in pem:
            raise HTTPException(status_code=400,
                                detail="Kök sertifika PEM biçiminde olmalı (-----BEGIN CERTIFICATE-----)")
        values["ldap_ca_pem"] = pem[:20000]
    return values


async def _sso_values(body: HospitalIn, mode: str | None = None) -> dict:
    """Kurum e-posta alan adı. Microsoft'ta kiracı kimliğine çevrilir (Microsoft'a
    sorulur); LDAP'ta yalnız doktorun e-postasından hastanesini bulmaya yarar."""
    if body.sso_domain is None:
        return {}
    # "@hastane.com" ya da "ali@hastane.com" yazılsa da alan adı alınır.
    value = body.sso_domain.strip().lower().rpartition("@")[2]
    if not value:
        return {"sso_domain": "", "sso_tenant_id": ""}
    if (body.login_mode or mode) == "ldap":
        if not sso.DOMAIN_RE.match(value):
            raise HTTPException(status_code=400, detail="Kurum e-posta alan adı geçersiz (örn. hastane.com.tr)")
        return {"sso_domain": value[:120], "sso_tenant_id": ""}
    try:
        tenant_id = await asyncio.to_thread(sso.kiraci_bul, value)
    except sso.GirisHatasi as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if str(tenant_id).lower() in sso.CONSUMER_TENANTS:
        raise HTTPException(status_code=400, detail="Kişisel Microsoft hesabı alan adı (gmail, outlook…) kurum olarak eklenemez")
    return {"sso_domain": value[:120], "sso_tenant_id": tenant_id}


def _check_login_mode(hospital: dict, hospital_id: int | None = None) -> None:
    mode = hospital.get("login_mode") or "password"
    if mode == "ldap" and not ldap_auth.ayar(hospital):
        raise HTTPException(status_code=400,
                            detail="Kurumsal giriş için LDAP adresi ve kullanıcı biçimi gerekli")
    if mode == "ldap" and not hospital.get("sso_domain"):
        raise HTTPException(status_code=400,
                            detail="Kurumsal girişte doktorların e-posta alan adı gerekli (örn. hastane.com.tr)")
    # Aynı alan adı bir hastanede Microsoft, ötekinde LDAP olabilir (2 Aralık): giriş
    # ekranı önce doktorun hesabına bakar (auth.giris_yontemi). Hesabı olmayan kişi
    # o alan adında Microsoft'a gider; LDAP'lı hastanede "kendiliğinden katılım" bu
    # yüzden yalnız alan adı Microsoft'ta kullanılmıyorsa işler.
    if mode == "microsoft" and not sso.GUID_RE.match(hospital.get("sso_tenant_id") or ""):
        raise HTTPException(status_code=400,
                            detail="Microsoft kurum girişi için kurumun alan adı (örn. hastane.com) gerekli")


def _hospital_values(body: HospitalIn, creating: bool = False) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Hastane adı gerekli")
    license_from = _clean_date(body.license_from, "Lisans başlangıcı")
    license_until = _clean_date(body.license_until)
    if creating and not license_from:
        # Varsayılan başlangıç bugün (bitiş daha önceyse bitiş günü).
        license_from = min(date.today().isoformat(), license_until or "9999-12-31")
    if license_from and license_until and license_until < license_from:
        raise HTTPException(status_code=400, detail="Lisans bitişi başlangıçtan önce olamaz")
    values = {
        **_ldap_values(body),
        **_limit_values(body),
        "name": name[:120],
        "comed_web_base": _clean_url(body.comed_web_base),
        "comed_api_base": _clean_url(body.comed_api_base),
        "license_until": license_until,
        "active": bool(body.active),
        "notes": (body.notes or "").strip()[:500] or None,
    }
    # Eski istemci başlangıcı göndermez; kayıtlı başlangıç silinmesin.
    if license_from or "license_from" in body.model_fields_set:
        values["license_from"] = license_from
    for key in ("audio_store", "audio_manager"):
        if getattr(body, key) is not None:
            values[key] = bool(getattr(body, key))
    return values


def suggest_username(display_name: str) -> str:
    """'Prof. Dr. Ayşe Yılmaz' -> 'ayse.yilmaz' (benzersiz değilse 'ayse.yilmaz2')."""
    words = [w for w in re.split(r"\s+", display_name.strip()) if w and not _TITLES.match(w)]
    ascii_words = []
    for word in words:
        folded = unicodedata.normalize("NFKD", word.translate(_TR_FOLD))
        folded = re.sub(r"[^a-zA-Z0-9]", "", folded.encode("ascii", "ignore").decode())
        if folded:
            ascii_words.append(folded.lower())
    base = ".".join(ascii_words[:1] + ascii_words[-1:]) if len(ascii_words) > 1 else (
        ascii_words[0] if ascii_words else "doktor"
    )
    candidate, n = base, 1
    while db.doctor_username_taken(candidate):
        n += 1
        candidate = f"{base}{n}"
    return candidate


def _hospital_or_404(hospital_id: int) -> dict:
    hospital = db.hospital_get(hospital_id)
    if not hospital:
        raise HTTPException(status_code=404, detail="Hastane bulunamadı")
    return hospital


def _seats_left(hospital: dict) -> int | None:
    """Boş koltuk sayısı; "Sınırsız" işaretliyse None."""
    if hospital.get("seat_unlimited"):
        return None
    limit = int(hospital.get("seat_limit") or 0)
    active = sum(
        1 for doc in db.doctor_account_list(hospital["id"]) if doc["active"]
    )
    return max(0, limit - active)


def _audit(session: dict, action: str, target: str, detail: dict | None = None,
           hospital_id: int | None = None) -> None:
    db.activity_add(session.get("user") or "admin", "admin", target=target,
                    detail={"action": action, **(detail or {})}, hospital_id=hospital_id)


def _new_identity(display_name: str, username: str | None, what: str) -> tuple[str, str]:
    display_name = re.sub(r"\s+", " ", display_name or "").strip()[:120]
    if not display_name:
        raise HTTPException(status_code=400, detail=f"{what} adı gerekli")
    username = (username or "").strip() or suggest_username(display_name)
    if not re.match(r"^[A-Za-z0-9._@|;-]{3,80}$", username):
        raise HTTPException(status_code=400, detail="Kullanıcı adı 3-80 karakter; harf, rakam, . _ - olabilir")
    if username.isdigit() or re.fullmatch(r"[^@]+@h\d+", username):
        raise HTTPException(status_code=400, detail="Bu kullanıcı adı biçimi hastalara ayrılmış")
    if db.doctor_username_taken(username):
        raise HTTPException(status_code=409, detail=f"'{username}' kullanıcı adı alınmış")
    return display_name, username


_EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")


def _is_directory(hospital: dict) -> bool:
    """Kurum girişi (LDAP ya da Microsoft): şifre bizde değil."""
    return (hospital.get("login_mode") or "password") in {"ldap", "microsoft"}


def _directory_username(hospital: dict, username: str | None) -> str | None:
    """Kurum girişinde hesabın adı kurum e-postasıdır. LDAP'ta e-posta hastanenin
    alan adında olmalı (giriş ekranı hastaneyi alan adından bulur)."""
    username = (username or "").strip().lower()
    if hospital.get("login_mode") == "microsoft":
        return username if _EMAIL_RE.match(username) else None
    match = ldap_auth.EMAIL_RE.match(username)
    if not match or match.group(2) != (hospital.get("sso_domain") or "").lower():
        return None
    return username


def _create_directory_doctor(session: dict, hospital: dict, display_name: str,
                             username: str | None) -> dict:
    """Kurum girişli hastane: şifre üretilmez, kullanıcı adı kurumdaki addır."""
    microsoft = hospital.get("login_mode") == "microsoft"
    clean = _directory_username(hospital, username)
    if not clean:
        raise HTTPException(
            status_code=400,
            detail=("Microsoft kurum girişinde doktorun kurum e-postası gerekli (örn. ayse.yilmaz@hastane.com)"
                    if microsoft else
                    f"Kurumsal girişte doktorun @{hospital.get('sso_domain') or 'hastane'} uzantılı e-postası gerekli"),
        )
    display_name = re.sub(r"\s+", " ", display_name or "").strip()[:120] or clean
    if db.doctor_username_taken(clean):
        raise HTTPException(status_code=409, detail=f"'{clean}' kullanıcı adı alınmış")
    login = "microsoft" if microsoft else "ldap"
    db.doctor_account_create(clean, display_name, hospital["id"],
                             auth.SSO_PASSWORD_HASH if microsoft else auth.LDAP_PASSWORD_HASH)
    _audit(session, "doctor.create", clean, {"display_name": display_name, "login": login},
           hospital_id=hospital["id"])
    return {"username": clean, "display_name": display_name, "password": None,
            "login": login, "hospital": hospital["name"]}


def _create_doctor(session: dict, hospital: dict, display_name: str,
                   username: str | None = None) -> dict:
    if _is_directory(hospital):
        return _create_directory_doctor(session, hospital, display_name, username)
    if username and _sso_customer_email(username):
        # Kurum e-postası şifreli şubede açılırsa girişte Microsoft'a gider, geri
        # dönünce reddedilir: doktor hiç giremez.
        raise HTTPException(
            status_code=400,
            detail=(f"'{username.strip()}' Microsoft kurum girişli bir adres; doktoru "
                    "kurum girişi açık şubeye ekleyin (şifre üretilmez)."),
        )
    display_name, username = _new_identity(display_name, username, "Doktor")
    password = auth.sifre_uret()
    db.doctor_account_create(username, display_name, hospital["id"], auth.sifre_hashle(password))
    _audit(session, "doctor.create", username, {"display_name": display_name},
           hospital_id=hospital["id"])
    return {"username": username, "display_name": display_name, "password": password,
            "hospital": hospital["name"]}


def _sso_customer_email(value: str) -> bool:
    """Microsoft kurum girişi açık bir hastanenin alan adı mı? Böyle bir adres
    şifreli şubede açılırsa girişte Microsoft'a gider, geri dönünce reddedilir:
    doktor hiç giremez."""
    value = (value or "").strip().lower()
    return "@" in value and sso.etkin() and db.sso_domain_active(value.rpartition("@")[2])


def _email_username(hospital: dict, email: str) -> str | None:
    """E-postayla açılan hesabın adı: Microsoft'ta e-posta, LDAP'ta kullanıcı
    kısmı, şifreli şubede yine e-posta (doktor e-postasıyla girer)."""
    if (hospital.get("login_mode") or "password") in {"microsoft", "ldap"}:
        return _directory_username(hospital, email)
    return email


def name_from_email(email: str) -> str:
    """'ayse.yilmaz@hastane.com' -> 'Ayse Yilmaz'. Ad COMED'den gelene kadar görünür."""
    local = (email or "").partition("@")[0]
    words = [w for w in re.split(r"[._\-+]+", local) if w and not w.isdigit()]
    words = [re.sub(r"\d+$", "", w) for w in words]
    return " ".join(w[:1].upper() + w[1:] for w in words if w)[:120] or local[:120] or "Doktor"


def _create_doctor_by_email(session: dict, hospital: dict, raw_email: str) -> dict:
    """Doktor yalnız e-postasıyla açılır; görünen ad doktor COMED'e ilk
    girdiğinde COMED'deki addır (bkz. main.mobile_comed_identity).

    Microsoft kurum girişinde hesap adı e-postadır, şifre yoktur; LDAP'ta hesap
    adı e-postanın kullanıcı kısmıdır; şifreli şubede hesap adı e-posta olur ve
    şifre üretilir."""
    email = (raw_email or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail=f"Geçerli bir e-posta yazın: {raw_email.strip()[:80]}")
    placeholder = name_from_email(email)
    mode = hospital.get("login_mode") or "password"
    username = _email_username(hospital, email)
    if mode in {"microsoft", "ldap"}:
        if not username:
            raise HTTPException(
                status_code=400,
                detail=(f"'{email}' bu hastanenin e-posta alan adında değil (@{hospital.get('sso_domain')})"
                        if mode == "ldap" else f"'{email}' bu hastanenin kurum girişine uymuyor"))
        password, password_hash = None, (auth.SSO_PASSWORD_HASH if mode == "microsoft" else auth.LDAP_PASSWORD_HASH)
    else:
        if _sso_customer_email(email):
            raise HTTPException(
                status_code=400,
                detail=(f"'{email}' Microsoft kurum girişli bir adres; doktoru "
                        "kurum girişi açık şubeye ekleyin (şifre üretilmez)."),
            )
        password = auth.sifre_uret()
        password_hash = auth.sifre_hashle(password)
    # Aynı hastanenin yöneticisi doktor da olabilir (rol) — bunu yalnız admin verir;
    # hastane yöneticisi başka yöneticinin adına doktor hesabı açamaz.
    same_manager = (session.get("role") == "admin"
                    and (db.manager_get(username) or {}).get("hospital_id") == hospital["id"])
    if db.doctor_account_get(username) or (db.doctor_username_taken(username) and not same_manager):
        raise HTTPException(status_code=409, detail=f"'{username}' zaten kayıtlı")
    db.doctor_account_create(username, placeholder, hospital["id"], password_hash, name_source="email")
    _audit(session, "doctor.create", username, {"email": email, "login": mode},
           hospital_id=hospital["id"])
    return {"username": username, "display_name": placeholder, "email": email, "password": password,
            "login": mode, "hospital": hospital["name"], "name_pending": True}


def _doctor_or_404(username: str) -> dict:
    account = db.doctor_account_get(username)
    if not account:
        raise HTTPException(status_code=404, detail="Doktor bulunamadı")
    return account


# ------------------------------------------------------------------ sayfa
@router.get("/admin/yonetim", response_class=HTMLResponse)
async def console_page(request: Request):
    if not _admin_session(request):
        return RedirectResponse("/admin/login", status_code=303)
    return templates.TemplateResponse(
        request, "console.html",
        {"version": config.APP_VERSION, "user": auth.ADMIN_USER, "mode": "admin"},
    )


# ------------------------------------------------------------------ veri
def _with_sso_link(hospital: dict) -> dict:
    """Microsoft kurum girişli hastaneye bilgi işlemin açacağı onay bağlantısı."""
    link = (sso.yonetici_onay_adresi(hospital.get("sso_tenant_id") or "")
            if hospital.get("login_mode") == "microsoft" else "")
    return {**hospital, "sso_consent_url": link}


@router.get("/admin/api/yonetim/overview")
async def console_overview(session: dict = Depends(console_admin)):
    hospitals = [_with_sso_link(h) for h in db.hospital_list()]
    doctors = db.doctor_account_list()
    return {
        "summary": {
            "hospitals": sum(1 for h in hospitals if h["active"]),
            "doctors": sum(1 for d in doctors if d["active"]),
            "month_analyses": sum(h["month_analyses"] for h in hospitals),
            "month_transfers": sum(h["month_transfers"] for h in hospitals),
        },
        "hospitals": hospitals,
        "doctors": doctors,
        "managers": db.manager_list(),
        "sso_ready": sso.etkin(),
        "today": date.today().isoformat(),
    }


@router.get("/admin/api/yonetim/activity")
async def console_activity(
    hospital_id: int | None = None,
    actor: str | None = None,
    kind: str | None = None,
    limit: int = 200,
    session: dict = Depends(console_admin),
):
    items = db.activity_list(limit=limit, hospital_id=hospital_id, actor=actor or None,
                             kind=kind or None)
    for item in items:
        item["kind_label"] = ACTIVITY_LABELS.get(item["kind"], item["kind"])
    return {"items": items}


LOGIN_RESULTS = {
    "basarili": "Giriş yaptı", "yonlendirildi": "Microsoft'a yönlendirildi",
    "kayitsiz": "Kayıtlı değil", "reddedildi": "Giremedi", "hata": "Microsoft girişi tamamlanmadı",
    "robot": "Robot doğrulaması geçmedi",
}


@router.get("/admin/api/yonetim/login-attempts")
async def console_login_attempts(
    result: str = "",
    q: str = "",
    limit: int = 300,
    session: dict = Depends(console_admin),
):
    """Giriş ekranına yazılan e-postalar ve sonuçları (yalnız admin)."""
    items = db.login_attempt_list(limit=limit, result=result or None, q=q or None)
    names = {h["id"]: h["name"] for h in db.hospital_list()}
    for item in items:
        item["result_label"] = LOGIN_RESULTS.get(item["result"], item["result"])
        item["hospital"] = names.get(item.get("hospital_id"), "")
    return {"items": items, "results": LOGIN_RESULTS}


@router.get("/admin/api/yonetim/sso-lookup")
async def console_sso_lookup(domain: str = "", session: dict = Depends(console_admin)):
    """Alan adı -> Microsoft kiracısı ve onay bağlantısı (kaydetmeden, formda anında)."""
    value = domain.strip().lower().rpartition("@")[2]
    try:
        tenant_id = await asyncio.to_thread(sso.kiraci_bul, value)
    except sso.GirisHatasi as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if tenant_id in sso.CONSUMER_TENANTS:
        raise HTTPException(status_code=400, detail="Kişisel Microsoft hesabı alan adı (gmail, outlook…) kurum olarak eklenemez")
    same = [h["name"] for h in db.hospital_list()
            if (h.get("sso_tenant_id") or "").lower() == tenant_id and h.get("login_mode") == "microsoft"]
    return {"domain": value, "tenant_id": tenant_id,
            "consent_url": sso.yonetici_onay_adresi(tenant_id), "same_tenant": same}


@router.post("/admin/api/yonetim/hospitals")
async def console_hospital_create(body: HospitalIn, session: dict = Depends(console_admin)):
    values = {**_hospital_values(body, creating=True), **await _sso_values(body)}
    _check_login_mode(values)
    hospital_id = db.hospital_save(values)
    _audit(session, "hospital.create", values["name"], hospital_id=hospital_id)
    _ensure_hospital_site(session, values)
    return {"id": hospital_id}


@router.put("/admin/api/yonetim/hospitals/{hospital_id}")
async def console_hospital_update(hospital_id: int, body: HospitalIn,
                                  session: dict = Depends(console_admin)):
    before = _hospital_or_404(hospital_id)
    values = {**_hospital_values(body), **await _sso_values(body, before.get("login_mode"))}
    _check_login_mode({**before, **values}, hospital_id)
    db.hospital_save(values, hospital_id)
    changed = {k: values[k] for k in values if values[k] != before.get(k)}
    _audit(session, "hospital.update", values["name"], {"changed": sorted(changed)},
           hospital_id=hospital_id)
    _ensure_hospital_site(session, values)
    return {"id": hospital_id}


@router.delete("/admin/api/yonetim/hospitals/{hospital_id}")
async def console_hospital_delete(hospital_id: int, session: dict = Depends(console_admin)):
    hospital = _hospital_or_404(hospital_id)
    result = db.hospital_delete(hospital_id)
    _audit(session, "hospital.delete", hospital["name"],
           {"doctors": result["doctors"], "managers": result["managers"]}, hospital_id=hospital_id)
    return {"id": hospital_id, **result}


class LdapTestIn(BaseModel):
    """Kaydetmeden dene: formdaki ayar; e-posta + şifre verilirse o kullanıcıyla da."""
    ldap_url: str = Field(default="", max_length=300)
    ldap_user_format: str = Field(default="", max_length=200)
    ldap_base_dn: str = Field(default="", max_length=300)
    ldap_group: str = Field(default="", max_length=300)
    ldap_ca_pem: str = Field(default="", max_length=20000)
    ldap_tls_name: str = Field(default="", max_length=200)
    hospital_id: int | None = None
    email: str = Field(default="", max_length=200)
    password: str = Field(default="", max_length=300)


@router.post("/admin/api/yonetim/ldap-test")
async def console_ldap_try(body: LdapTestIn, request: Request, session: dict = Depends(console_admin)):
    """Yönetim Merkezi'nde 'Bağlantıyı dene' / 'Kullanıcıyla dene' (kayıt gerekmez).

    Bağlantı denemesi kimseyle giriş yapmaz. Kullanıcı denemesi şifreyi yalnız o an
    dizine sorar; şifre kaydedilmez, kayıtlara yazılmaz. Hatalı deneme doktorun
    giriş sayacına işler (AD hesabı burada da kilitlenmesin)."""
    pem = body.ldap_ca_pem.strip()
    if not pem and body.hospital_id:
        # Kayıtlı sertifika formda gösterilmez; kayıtlı hastaneninki kullanılır.
        pem = (db.hospital_get(body.hospital_id) or {}).get("ldap_ca_pem") or ""
    settings = ldap_auth.ayar({"login_mode": "ldap", "ldap_url": body.ldap_url,
                               "ldap_user_format": body.ldap_user_format or "{email}",
                               "ldap_base_dn": body.ldap_base_dn, "ldap_group": body.ldap_group,
                               "ldap_ca_pem": pem, "ldap_tls_name": body.ldap_tls_name})
    if not settings or not ldap_auth.adres_gecerli(body.ldap_url):
        raise HTTPException(status_code=400,
                            detail="LDAP adresi ldaps://sunucu:636 biçiminde olmalı (en çok 4 sunucu, yalnız LDAP portları)")
    if not body.email:
        try:
            found = await asyncio.to_thread(ldap_auth.kesif, settings)
        except ldap_auth.DizinHatasi as exc:
            return {"ok": False, "message": str(exc)[:400]}
        return {"ok": True, "message": found["message"], "base_dn": found["base_dn"]}
    email = body.email.strip().lower()
    if not ldap_auth.bind_adi(settings, email) or not body.password:
        raise HTTPException(status_code=400, detail="Denenecek kişinin kurum e-postasını ve şifresini yazın")
    ip = request.client.host if request.client else ""
    if auth.ldap_kilitli(email, ip):
        return {"ok": False, "message": auth.LDAP_LOCKED_MESSAGE}
    # Biçim / arama kökü boşsa sistem bulur: kök dizinden okunur, biçimler sırayla denenir.
    base_dn = settings["base_dn"]
    try:
        if not base_dn:
            base_dn = (await asyncio.to_thread(ldap_auth.kesif, settings))["base_dn"]
        formats = [body.ldap_user_format] if body.ldap_user_format else ldap_auth.bicim_adaylari(base_dn)
        for user_format in formats:
            trial = {**settings, "user_format": user_format, "base_dn": base_dn}
            bind = ldap_auth.bind_adi(trial, email)
            result = await asyncio.to_thread(ldap_auth.dogrula, trial, email, body.password)
            if result.get("reason") != "credentials":
                break  # şifre bu biçimle doğrulandı (grup sorunu olsa bile biçim bu)
    except ldap_auth.DizinHatasi as exc:
        return {"ok": False, "message": str(exc)[:400]}
    _audit(session, "ldap.user_test", email, {"ok": bool(result.get("ok")), "reason": result.get("reason", "")},
           hospital_id=body.hospital_id)
    if not result.get("ok"):
        if result.get("reason") == "credentials":
            auth.ldap_hatali(email, ip)
        reason = {"group": "Kişi dizinde var ama izin verilen grupta değil",
                  "unreadable": ("Şifre doğru ama kişinin kaydı/grubu okunamadı: arama kökünü (Base DN) "
                                 "ya da dizin okuma iznini kontrol edin")}.get(
            result.get("reason"),
            "Dizin bu e-posta / şifreyi kabul etmedi" + ("" if body.ldap_user_format else
                                                         " (denenen biçimlerin hiçbiri tutmadı)"))
        found = result.get("reason") in {"group", "unreadable"}
        # Biçim otomatikken ve hiçbiri tutmadıysa son denenen ad yanıltıcı: gösterilmez.
        return {"ok": False, "message": reason, **({"bind": bind} if found or body.ldap_user_format else {}),
                **({"user_format": user_format, "base_dn": base_dn} if found else {})}
    auth.giris_basarili(f"ldap:{email}")
    return {"ok": True, "bind": bind, "message": "Dizin kullanıcıyı doğruladı",
            "user_format": user_format, "base_dn": base_dn,
            "display_name": result.get("display_name", ""), "mail": result.get("mail", ""),
            "groups": result.get("groups", [])}


@router.post("/admin/api/yonetim/hospitals/{hospital_id}/ldap-test")
async def console_hospital_ldap_test(hospital_id: int, session: dict = Depends(console_admin)):
    """Kayıtlı dizin ayarıyla sunucuya şifreli bağlanılabiliyor mu (kimseyle girmeden)."""
    hospital = _hospital_or_404(hospital_id)
    settings = ldap_auth.ayar({**hospital, "login_mode": "ldap"})
    if not settings:
        raise HTTPException(status_code=400, detail="Önce LDAP adresini ve kullanıcı biçimini kaydedin")
    try:
        message = await asyncio.to_thread(ldap_auth.baglanti_testi, settings)
    except ldap_auth.DizinHatasi as exc:
        return {"ok": False, "message": str(exc)[:400]}
    return {"ok": True, "message": message}


def _add_doctor(session: dict, hospital: dict, display_name: str,
                username: str | None = None, email: str | None = None) -> dict:
    if _seats_left(hospital) == 0:
        raise HTTPException(status_code=409, detail="Hastanenin doktor kotası dolu")
    if email and email.strip():
        return _create_doctor_by_email(session, hospital, email)
    return _create_doctor(session, hospital, display_name, username)


def _add_doctors(session: dict, hospital: dict, raw_names: str) -> dict:
    names = [n.strip() for n in raw_names.splitlines() if n.strip()]
    if not names:
        raise HTTPException(status_code=400, detail="Her satıra bir doktorun e-postasını yazın")
    if len(names) > 500:
        raise HTTPException(status_code=400, detail="Tek seferde en fazla 500 doktor")
    left = _seats_left(hospital)
    if left is not None and len(names) > left:
        raise HTTPException(
            status_code=409,
            detail=f"Hastanede {left} boş doktor koltuğu var, {len(names)} satır yazıldı",
        )
    if all(_EMAIL_RE.match(line.lower()) for line in names):
        # Yeni düzen: her satır bir e-posta; adlar COMED'den gelir. Önce hepsi
        # sınanır ki yarısı açılıp yarısı hata vermesin.
        emails = [line.lower() for line in names]
        taken = [e for e in emails if db.doctor_username_taken(_email_username(hospital, e) or e)]
        if taken or len(set(emails)) != len(emails):
            raise HTTPException(status_code=409,
                                detail=f"Zaten kayıtlı ya da tekrar eden e-posta: {', '.join(taken[:5]) or 'tekrar'}")
        return {"items": [_create_doctor_by_email(session, hospital, e) for e in emails]}
    if _is_directory(hospital):
        # Kurum girişinde her satır "Ad Soyad; kurum e-postası" ya da yalnız e-posta.
        created = []
        for line in names:
            parts = [part.strip() for part in re.split(r"[;\t,]", line) if part.strip()]
            if len(parts) >= 2:
                created.append(_create_directory_doctor(session, hospital, parts[0], parts[-1]))
            elif " " not in line.strip() and _directory_username(hospital, line):
                created.append(_create_directory_doctor(session, hospital, "", line))
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"'{line}': kurum girişinde doktorun kurum e-postası gerekli",
                )
        return {"items": created}
    created = [_create_doctor(session, hospital, name) for name in names]
    return {"items": created}


def _reset_doctor(session: dict, account: dict) -> dict:
    if account.get("login_mode") in {"ldap", "microsoft"}:
        raise HTTPException(
            status_code=409,
            detail="Bu hastane kurumsal girişle çalışıyor; şifre hastanenin kendi sisteminde değişir.",
        )
    username = account["username"]
    password = auth.sifre_uret()
    manager = db.manager_get(username)
    if manager and session.get("role") != "admin":
        # Yönetici olan doktorun şifresini yalnız OneNotes (admin) sıfırlar: yoksa bir
        # yönetici diğerinin hesabını ele geçirebilirdi (1 Aralık güvenlik incelemesi).
        raise HTTPException(status_code=409, detail="Bu kişi hastane yöneticisi; şifresini yalnız OneNotes sıfırlar.")
    hashed = auth.sifre_hashle(password)
    db.doctor_account_update(username, password_hash=hashed, tokens_valid_after=int(time.time()))
    # Aynı kişi yöneticiyse (aynı kullanıcı adı) tek şifresi olur.
    if manager and manager["hospital_id"] == account.get("hospital_id"):
        db.manager_update(username, password_hash=hashed, tokens_valid_after=int(time.time()))
    _audit(session, "doctor.reset_password", username, hospital_id=account.get("hospital_id"))
    return {"username": username, "password": password}


def _set_doctor_active(session: dict, account: dict, active: bool) -> dict:
    username = account["username"]
    if active and not account["active"] and account.get("hospital_id"):
        if _seats_left(_hospital_or_404(account["hospital_id"])) == 0:
            raise HTTPException(status_code=409, detail="Hastanenin doktor kotası dolu")
    # Onay bekleyen hesap açılınca onaylanmış, kapatılınca reddedilmiş olur.
    values = {"active": active, "pending": False}
    if not active or account.get("pending"):
        # Kapatılan hesabın açık oturumları (panel, eklenti, mobil) hemen düşer.
        values["tokens_valid_after"] = int(time.time()) + 1
    db.doctor_account_update(username, **values)
    action = "doctor.enable" if active else "doctor.disable"
    if account.get("pending"):
        action = "doctor.approve" if active else "doctor.reject"
    _audit(session, action, username, hospital_id=account.get("hospital_id"))
    return {"username": username, "active": active}


def _delete_doctor(session: dict, account: dict) -> dict:
    """Kalıcı silme (25 Kasım: "Kapat" pasifleştiriyordu, silme yoktu). Açık
    oturumlar düşer: hesap olmayınca panel, eklenti ve mobil jetonu reddedilir."""
    db.doctor_account_delete(account["username"])
    _audit(session, "doctor.delete", account["username"], hospital_id=account.get("hospital_id"))
    return {"username": account["username"], "deleted": True}


def _unbind_doctor(session: dict, account: dict) -> dict:
    db.doctor_account_update(account["username"], comed_user_id=None, comed_personnel_id="")
    _audit(session, "doctor.unbind_comed", account["username"],
           hospital_id=account.get("hospital_id"))
    return {"username": account["username"]}


class ManagerRoleIn(BaseModel):
    manager: bool


def _set_manager_role(session: dict, account: dict, on: bool) -> dict:
    """Rol: doktoru aynı hastanenin yöneticisi yap ya da yöneticiliğini kaldır (yalnız admin).

    Yönetici kaydı doktorla aynı kullanıcı adını ve aynı giriş bilgisini taşır
    (Microsoft'ta kurum hesabı, şifreli hastanede doktorun şifresi); kişi tek
    girişle iki panele de girer."""
    username = account["username"]
    hospital_id = account.get("hospital_id")
    existing = db.manager_get(username)
    if existing and existing["hospital_id"] != hospital_id:
        raise HTTPException(status_code=409, detail="Bu kişi başka bir hastanede yönetici")
    if on:
        if existing:
            return {"username": username, "manager": True}
        full = db.doctor_account_get(username, with_hash=True) or {}
        db.manager_create(username, account.get("display_name") or username, hospital_id,
                          full.get("password_hash") or auth.SSO_PASSWORD_HASH)
        if full.get("sso_subject"):
            db.manager_update(username, sso_subject=full["sso_subject"])
        _audit(session, "manager.create", username, {"display_name": account.get("display_name"),
                                                     "rol": "doktor + yönetici"}, hospital_id=hospital_id)
        return {"username": username, "manager": True}
    if existing:
        if session.get("role") == "manager" and session.get("user") == username:
            raise HTTPException(status_code=409, detail="Kendi yöneticiliğinizi kaldıramazsınız")
        db.manager_delete(username)
        _audit(session, "manager.delete", username, {"rol": "yöneticilik kaldırıldı"},
               hospital_id=hospital_id)
    return {"username": username, "manager": False}


@router.post("/admin/api/yonetim/doctors/{username}/manager")
async def console_doctor_manager(username: str, body: ManagerRoleIn,
                                 session: dict = Depends(console_admin)):
    account = db.doctor_account_get(username)
    if not account:
        raise HTTPException(status_code=404, detail="Doktor bulunamadı")
    return _set_manager_role(session, account, body.manager)


@router.post("/admin/api/yonetim/doctors")
async def console_doctor_create(body: DoctorIn, session: dict = Depends(console_admin)):
    created = _add_doctor(session, _hospital_or_404(body.hospital_id), body.display_name, body.username,
                          email=body.email)
    if body.audio is not None:
        db.doctor_account_update(created["username"], audio_access=body.audio)
    return created


@router.post("/admin/api/yonetim/doctors/bulk")
async def console_doctor_bulk(body: DoctorBulkIn, session: dict = Depends(console_admin)):
    return _add_doctors(session, _hospital_or_404(body.hospital_id), body.names)


@router.post("/admin/api/yonetim/doctors/{username}/reset-password")
async def console_doctor_reset(username: str, session: dict = Depends(console_admin)):
    return _reset_doctor(session, _doctor_or_404(username))


@router.post("/admin/api/yonetim/doctors/{username}/active")
async def console_doctor_active(username: str, body: DoctorActiveIn,
                                session: dict = Depends(console_admin)):
    return _set_doctor_active(session, _doctor_or_404(username), body.active)


@router.delete("/admin/api/yonetim/doctors/{username}")
async def console_doctor_delete(username: str, session: dict = Depends(console_admin)):
    return _delete_doctor(session, _doctor_or_404(username))


@router.put("/admin/api/yonetim/doctors/{username}")
async def console_doctor_edit(username: str, body: DoctorEditIn,
                              session: dict = Depends(console_admin)):
    account = _doctor_or_404(username)
    values = {}
    if body.display_name and body.display_name.strip():
        values["display_name"] = body.display_name.strip()[:120]
        # Elle girilen ad COMED'den ya da Microsoft'tan gelen adla değişmez.
        values["name_source"] = ""
    if body.hospital_id is not None and body.hospital_id != account.get("hospital_id"):
        hospital = _hospital_or_404(body.hospital_id)
        if account["active"] and _seats_left(hospital) == 0:
            raise HTTPException(status_code=409, detail="Hedef hastanenin doktor kotası dolu")
        values["hospital_id"] = body.hospital_id
    if values:
        db.doctor_account_update(username, **values)
        _audit(session, "doctor.update", username, {"changed": sorted(values)},
               hospital_id=values.get("hospital_id", account.get("hospital_id")))
    return {"username": username}


@router.post("/admin/api/yonetim/doctors/{username}/unbind-comed")
async def console_doctor_unbind(username: str, session: dict = Depends(console_admin)):
    return _unbind_doctor(session, _doctor_or_404(username))


def _set_doctor_audio(session: dict, account: dict, allowed: bool) -> dict:
    """Doktor kendi görüşmelerinin ses kaydını dinleyebilsin mi?"""
    db.doctor_account_update(account["username"], audio_access=allowed)
    _audit(session, "doctor.audio_on" if allowed else "doctor.audio_off", account["username"],
           hospital_id=account.get("hospital_id"))
    return {"username": account["username"], "audio_access": allowed}


@router.post("/admin/api/yonetim/doctors/{username}/audio")
async def console_doctor_audio(username: str, body: DoctorAudioIn,
                               session: dict = Depends(console_admin)):
    return _set_doctor_audio(session, _doctor_or_404(username), body.allowed)


# ------------------------------------------------------------------ hastane yöneticileri (bizim panel)
def _manager_or_404(username: str) -> dict:
    account = db.manager_get(username)
    if not account:
        raise HTTPException(status_code=404, detail="Hastane yöneticisi bulunamadı")
    return account


@router.post("/admin/api/yonetim/hospitals/{hospital_id}/managers")
async def console_manager_create(hospital_id: int, body: ManagerIn,
                                 session: dict = Depends(console_admin)):
    hospital = _hospital_or_404(hospital_id)
    if hospital.get("login_mode") in {"microsoft", "ldap"}:
        # Rol tabanlı giriş: yönetici kurum e-postasıyla eklenir, Microsoft ile ya da
        # (LDAP'ta) hastane şifresiyle girer; şifre üretilmez.
        ldap = hospital.get("login_mode") == "ldap"
        email = (body.username or "").strip().lower()
        if not _EMAIL_RE.match(email):
            raise HTTPException(status_code=400, detail="Bu hastane kurum hesabıyla girer: yöneticinin kurum e-postasını yazın.")
        if ldap and not _directory_username(hospital, email):
            raise HTTPException(status_code=400,
                                detail=f"Yöneticinin e-postası hastanenin alan adında olmalı (@{hospital.get('sso_domain')})")
        if db.manager_get(email):
            raise HTTPException(status_code=409, detail="Bu e-posta zaten yönetici")
        other = db.doctor_account_get(email)
        if other and other.get("hospital_id") != hospital["id"]:
            raise HTTPException(status_code=409, detail="Bu e-posta başka bir hastanede doktor")
        display_name = (body.display_name or "").strip() or email
        if body.doctor and not db.doctor_account_get(email):
            # Önce doktor hesabı (koltuk kontrolü burada); sonra aynı e-postayla yönetici.
            if _seats_left(hospital) == 0:
                raise HTTPException(status_code=409, detail="Hastanenin doktor koltuğu dolu")
            _create_doctor_by_email(session, hospital, email)
        db.manager_create(email, display_name, hospital["id"],
                          auth.LDAP_PASSWORD_HASH if ldap else auth.SSO_PASSWORD_HASH)
        db.manager_update(email, audio_access=body.audio)
        _audit(session, "manager.create", email, {"display_name": display_name,
                                                  "rol": "doktor + yönetici" if body.doctor else "yönetici"},
               hospital_id=hospital["id"])
        return {"username": email, "display_name": display_name, "password": None,
                "hospital": hospital["name"], "login": "ldap" if ldap else "microsoft", "doctor": body.doctor}
    display_name, username = _new_identity(body.display_name, body.username, "Yönetici")
    password = auth.sifre_uret()
    db.manager_create(username, display_name, hospital["id"], auth.sifre_hashle(password))
    _audit(session, "manager.create", username, {"display_name": display_name},
           hospital_id=hospital["id"])
    return {"username": username, "display_name": display_name, "password": password,
            "hospital": hospital["name"]}


@router.post("/admin/api/yonetim/managers/{username}/reset-password")
async def console_manager_reset(username: str, session: dict = Depends(console_admin)):
    account = _manager_or_404(username)
    if account.get("hospital_login_mode") in {"microsoft", "ldap"}:
        raise HTTPException(status_code=409, detail="Bu yönetici kurum hesabıyla girer; şifresi hastanenin sisteminde.")
    password = auth.sifre_uret()
    db.manager_update(username, password_hash=auth.sifre_hashle(password),
                      tokens_valid_after=int(time.time()))
    _audit(session, "manager.reset_password", username, hospital_id=account["hospital_id"])
    return {"username": username, "password": password}


@router.put("/admin/api/yonetim/managers/{username}")
async def console_manager_update(username: str, body: ManagerUpdateIn,
                                 session: dict = Depends(console_admin)):
    """Yönetici düzenle: ses izni (2. kademe) ve "doktor olarak da kullansın"."""
    account = _manager_or_404(username)
    hospital = _hospital_or_404(account["hospital_id"])
    if body.audio is not None:
        db.manager_update(username, audio_access=body.audio)
        _audit(session, "manager.audio_on" if body.audio else "manager.audio_off", username,
               hospital_id=hospital["id"])
    if body.doctor is not None:
        doctor = db.doctor_account_get(username)
        if body.doctor and not doctor:
            if _seats_left(hospital) == 0:
                raise HTTPException(status_code=409, detail="Hastanenin doktor koltuğu dolu")
            _create_doctor_by_email(session, hospital, username)
        elif not body.doctor and doctor:
            if doctor.get("hospital_id") != hospital["id"]:
                raise HTTPException(status_code=409, detail="Bu kişi başka bir hastanede doktor")
            _delete_doctor(session, doctor)
    return {"username": username, "audio": bool(db.manager_get(username)["audio_access"]),
            "doctor": bool(db.doctor_account_get(username))}


@router.post("/admin/api/yonetim/managers/{username}/active")
async def console_manager_active(username: str, body: DoctorActiveIn,
                                 session: dict = Depends(console_admin)):
    account = _manager_or_404(username)
    values = {"active": body.active}
    if not body.active:
        values["tokens_valid_after"] = int(time.time()) + 1
    db.manager_update(username, **values)
    _audit(session, "manager.enable" if body.active else "manager.disable", username,
           hospital_id=account["hospital_id"])
    return {"username": username, "active": body.active}


@router.delete("/admin/api/yonetim/managers/{username}")
async def console_manager_delete(username: str, session: dict = Depends(console_admin)):
    account = _manager_or_404(username)
    db.manager_delete(username)
    _audit(session, "manager.delete", username, hospital_id=account["hospital_id"])
    return {"username": username, "deleted": True}


# ------------------------------------------------------------------ hastane paneli (/hastane)
def _manager_session(request: Request) -> dict | None:
    """Geçerli hastane yöneticisi oturumu + hesabı; kapalı/lisanssızsa None."""
    session = auth.token_bilgisi(request.cookies.get(MANAGER_COOKIE, ""))
    if not session or session.get("role") != "manager":
        return None
    account = auth.yonetici_bilgisi(session["user"])
    if not account:
        return None
    return {**session, "hospital_id": account["hospital_id"], "account": account}


def hospital_manager(
    request: Request,
    x_onenotes_console: str | None = Header(default=None),
) -> dict:
    session = _manager_session(request)
    if not session:
        raise HTTPException(status_code=401, detail="Hastane yöneticisi oturumu gerekli")
    if request.method != "GET" and x_onenotes_console != "1":
        raise HTTPException(status_code=403, detail="Geçersiz istek")
    return session


def _own_hospital(session: dict) -> dict:
    return _hospital_or_404(session["hospital_id"])


def _own_doctor(session: dict, username: str) -> dict:
    """Başka hastanenin doktoru yokmuş gibi davranılır (varlığı da sızmasın)."""
    account = db.doctor_account_get(username)
    if not account or account.get("hospital_id") != session["hospital_id"]:
        raise HTTPException(status_code=404, detail="Doktor bulunamadı")
    return account


def _public_hospital(hospital: dict) -> dict:
    """Hastane yöneticisine gösterilen alanlar (iç notlarımız ve API adresi değil)."""
    keys = ("id", "name", "comed_web_base", "seat_limit", "monthly_quota", "seat_unlimited",
            "quota_unlimited", "license_from", "license_until",
            "active", "doctor_count", "active_doctor_count", "month_analyses", "month_transfers",
            "login_mode", "sso_domain", "audio_store", "audio_manager")
    return {key: hospital.get(key) for key in keys}


def _hospital_login_page(request: Request, hata: str | None, status_code: int = 200):
    return templates.TemplateResponse(
        request, "giris.html", {"hata": hata, "version": config.APP_VERSION,
                                "sso": sso.etkin(), "parola_adimi": True},
        status_code=status_code,
    )


@router.get("/hastane/login", response_class=HTMLResponse)
async def hospital_login_page(request: Request):
    # Tek giriş (30 Kasım): yönetici de /giris'ten girer; eski adres oraya gider.
    return RedirectResponse("/hastane" if _manager_session(request) else LOGIN_PAGE, status_code=303)


@router.post("/hastane/login")
async def hospital_login(request: Request, user: str = Form(""), password: str = Form(""),
                         remember: str = Form("")):
    if not config.PASSWORD_LOGIN:
        # Şifreli giriş kapalı (1 Aralık): yönetici de /giris'ten kurum hesabıyla girer.
        return RedirectResponse(LOGIN_PAGE, status_code=303)
    if not await captcha_ok(request):
        return _hospital_login_page(request, captcha.MESSAGE, 400)
    account, problem = auth.yonetici_girisi(user.strip(), password)
    if not account:
        return _hospital_login_page(request, problem or "Kullanıcı adı veya şifre hatalı.", 401)
    username = account["username"]
    db.manager_update(username, last_login_at=datetime.now().isoformat(timespec="seconds"))
    db.activity_add(username, "login", detail={"client": "hastane paneli"},
                    hospital_id=account["hospital_id"])
    # "Beni hatırla" açıksa oturum 12 saat yerine 30 gün yaşar.
    hatirla = str(remember).strip().lower() in {"1", "true", "on", "yes"}
    response = RedirectResponse("/hastane", status_code=303)
    response.set_cookie(MANAGER_COOKIE, auth.token_uret(username, "manager", remember=hatirla),
                        max_age=auth.REMEMBER_MAX_AGE if hatirla else auth.MAX_AGE,
                        httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    return response


async def captcha_ok(request: Request) -> bool:
    """Robot doğrulaması (kapalıysa her zaman geçer). Giriş formlarının ortak kapısı."""
    if not captcha.etkin():
        return True
    form = await request.form()
    client = request.client.host if request.client else None
    return await asyncio.to_thread(captcha.dogrula, captcha.form_yaniti(form), client)


@router.get("/hastane/logout")
async def hospital_logout(request: Request):
    # Tek çıkış: bütün rol oturumları kapanır (doktor oturumu ve eklenti dahil).
    # Başka bir sitenin bağlantısı oturumu kapatamaz.
    if request.headers.get("sec-fetch-site") == "cross-site":
        return RedirectResponse("/hastane", status_code=303)
    response = RedirectResponse("/doctor/login?cikis=1", status_code=303)
    roller.hepsini_sil(response)
    return response


@router.get("/hastane", response_class=HTMLResponse)
async def hospital_page(request: Request):
    session = _manager_session(request)
    if not session:
        return RedirectResponse(roller.ilk_panel(request) or LOGIN_PAGE, status_code=303)
    return templates.TemplateResponse(
        request, "console.html",
        {"version": config.APP_VERSION, "user": session["display_name"], "mode": "hospital",
         "hospital_name": session["account"]["hospital_name"],
         "roller": roller.sekmeler(request, "manager")},
    )


@router.get("/hastane/api/overview")
async def hospital_overview(session: dict = Depends(hospital_manager)):
    hospital = next((h for h in db.hospital_list() if h["id"] == session["hospital_id"]), None)
    if not hospital:
        raise HTTPException(status_code=404, detail="Hastane bulunamadı")
    doctors = db.doctor_account_list(session["hospital_id"])
    return {
        "summary": {
            "hospitals": 1,
            "doctors": sum(1 for d in doctors if d["active"]),
            "month_analyses": hospital["month_analyses"],
            "month_transfers": hospital["month_transfers"],
            "seat_limit": hospital["seat_limit"],
            "monthly_quota": hospital["monthly_quota"],
            "seat_unlimited": hospital["seat_unlimited"],
            "quota_unlimited": hospital["quota_unlimited"],
            "license_from": hospital.get("license_from"),
            "license_until": hospital["license_until"],
            "audio_manager": hospital["audio_manager"],
        },
        "hospitals": [{**_public_hospital(hospital),
                       "sso_consent_url": _with_sso_link(hospital)["sso_consent_url"]}],
        "doctors": doctors,
        "manager_users": [m["username"] for m in db.manager_list(session["hospital_id"])],
        "can_hear": manager_can_hear(session),
        "me": session["user"],
        "today": date.today().isoformat(),
    }


@router.get("/hastane/api/live")
async def hospital_live(session: dict = Depends(hospital_manager)):
    """O an görüşmede / analizde olan doktorlar (panel birkaç saniyede bir yoklar)."""
    names = {d["username"]: d["display_name"] for d in db.doctor_account_list(session["hospital_id"])}
    now = datetime.now()
    items = []
    for row in db.live_for_hospital(session["hospital_id"]):
        if row["doctor_user"] not in names:
            continue
        try:
            seconds = max(0, int((now - datetime.fromisoformat(row["started_at"])).total_seconds()))
        except (TypeError, ValueError):
            seconds = 0
        items.append({"username": row["doctor_user"], "doctor": names[row["doctor_user"]],
                      "state": row["state"], "patient": row["patient"], "client": row["client"],
                      "seconds": seconds, "record_id": row["record_id"]})
    return {"items": items}


@router.get("/hastane/api/whoami")
async def hospital_whoami(session: dict = Depends(hospital_manager)):
    """Açık hastane paneli oturumu yoklar: hesap silinince/kapatılınca 401 ve sayfa girişe döner."""
    return {"username": session["user"]}


@router.get("/hastane/api/activity")
async def hospital_activity(
    kind: str | None = None,
    limit: int = 200,
    session: dict = Depends(hospital_manager),
):
    if kind == "lead":
        return {"items": []}
    items = db.activity_list(limit=limit, hospital_id=session["hospital_id"], kind=kind or None)
    for item in items:
        item["kind_label"] = ACTIVITY_LABELS.get(item["kind"], item["kind"])
        if item["actor"] == auth.ADMIN_USER:
            item["actor"] = "OneNotes"
    return {"items": items}


@router.post("/hastane/api/doctors")
async def hospital_doctor_create(body: OwnDoctorIn, session: dict = Depends(hospital_manager)):
    created = _add_doctor(session, _own_hospital(session), body.display_name, body.username,
                          email=body.email)
    # Ses izni yalnız sesi dinleyebilen yöneticiden; yoksa varsayılan kalır.
    if body.audio is not None and manager_can_hear(session):
        db.doctor_account_update(created["username"], audio_access=body.audio)
    return created


@router.post("/hastane/api/doctors/bulk")
async def hospital_doctor_bulk(body: OwnDoctorBulkIn, session: dict = Depends(hospital_manager)):
    return _add_doctors(session, _own_hospital(session), body.names)


@router.post("/hastane/api/doctors/{username}/reset-password")
async def hospital_doctor_reset(username: str, session: dict = Depends(hospital_manager)):
    return _reset_doctor(session, _own_doctor(session, username))


@router.post("/hastane/api/doctors/{username}/active")
async def hospital_doctor_active(username: str, body: DoctorActiveIn,
                                 session: dict = Depends(hospital_manager)):
    return _set_doctor_active(session, _own_doctor(session, username), body.active)


@router.delete("/hastane/api/doctors/{username}")
async def hospital_doctor_delete(username: str, session: dict = Depends(hospital_manager)):
    return _delete_doctor(session, _own_doctor(session, username))


@router.post("/hastane/api/doctors/{username}/audio")
async def hospital_doctor_audio(username: str, body: DoctorAudioIn,
                                session: dict = Depends(hospital_manager)):
    """Ses izni zinciri: Yönetim Merkezi hastane yöneticisine "ses kayıtlarını
    dinleyebilir" iznini verir; yönetici de bu izni kendi doktorlarına açıp kapatır."""
    if not manager_can_hear(session):
        raise HTTPException(status_code=403, detail="Ses kayıtları izniniz yok. OneNotes ile görüşün.")
    return _set_doctor_audio(session, _own_doctor(session, username), body.allowed)


# COMED kimliğini sıfırlamak yalnız bizde (Yönetim Merkezi); hastane yöneticisi izler.

SCORE_KEYS = ("genel", "empati", "netlik", "dinleme", "verimlilik")


def _score(record: dict) -> dict:
    skor = (record.get("yonetim") or {}).get("skor") or {}
    out = {}
    for key in SCORE_KEYS:
        try:
            out[key] = round(float(skor.get(key)))
        except (TypeError, ValueError):
            pass
    return out


@router.get("/hastane/api/records")
async def hospital_records(session: dict = Depends(hospital_manager)):
    """Görüşmeler ve doktor verimliliği: yönetim raporundaki skorların özeti."""
    records = db.records_for_hospital(session["hospital_id"])
    audio_ok = manager_can_hear(session)
    month = date.today().isoformat()[:7]
    doctors: dict[str, dict] = {}
    items = []
    for record in records:
        score = _score(record)
        yonetim = record.get("yonetim") or {}
        risk = str(yonetim.get("risk") or "yok").lower()
        guvenlik = str(((yonetim.get("guvenlik") or {}).get("durum")) or "temiz").lower()
        items.append({
            "id": record["id"], "olusturma": record["olusturma"], "ozet": record.get("ozet") or "",
            "doctor": record.get("doctor_name") or record["owner_user"], "username": record["owner_user"],
            "ses_var": audio_ok and bool(record.get("ses_var")), "comed_status": record.get("comed_status"),
            "score": score.get("genel"), "risk": risk, "guvenlik": guvenlik,
        })
        stat = doctors.setdefault(record["owner_user"], {
            "username": record["owner_user"], "doctor": record.get("doctor_name") or record["owner_user"],
            "count": 0, "month": 0, "transfers": 0, "flags": 0, "_sum": {k: 0 for k in SCORE_KEYS},
            "_n": {k: 0 for k in SCORE_KEYS}})
        stat["count"] += 1
        stat["month"] += 1 if str(record["olusturma"]).startswith(month) else 0
        stat["transfers"] += 1 if record.get("comed_status") in {"ready_for_review", "completed"} else 0
        stat["flags"] += 1 if risk in {"orta", "yüksek"} or guvenlik in {"dikkat", "sorun"} else 0
        for key, value in score.items():
            stat["_sum"][key] += value
            stat["_n"][key] += 1
    summary = []
    for stat in doctors.values():
        sums, counts = stat.pop("_sum"), stat.pop("_n")
        stat["scores"] = {k: round(sums[k] / counts[k]) for k in SCORE_KEYS if counts[k]}
        summary.append(stat)
    summary.sort(key=lambda s: -s["count"])
    return {"items": items, "doctors": summary}


@router.get("/hastane/api/records/{kid}")
async def hospital_record(kid: int, session: dict = Depends(hospital_manager)):
    record = db.record_for_hospital(kid, session["hospital_id"])
    if not record:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")
    out = {key: record.get(key) for key in (
        "id", "olusturma", "ozet", "doctor_name", "ses_var", "comed_status",
        "hasta", "doktor", "yonetim", "transkript")}
    out["ses_var"] = manager_can_hear(session) and bool(out["ses_var"])
    return out


def manager_can_hear(session: dict) -> bool:
    """Hastane yöneticisi ses kayıtlarını dinleyebilir ve doktorlarına ses izni
    verebilir mi? Üç kademe (Yönetim Merkezi): hastane sesleri saklıyor, hastanede
    yöneticiye ses izni açık ve bu yöneticiye açık."""
    hospital = db.hospital_get(session["hospital_id"]) or {}
    manager = db.manager_get(session["user"]) or {}
    return bool(hospital.get("audio_store") and hospital.get("audio_manager") and manager.get("audio_access"))


# ------------------------------------------------------------------ eklenti ayarları
# Eklenti hangi COMED adreslerinde çalışacağını buradan öğrenir (bridge/config).
# Yeni hastane adresi eklemek ya da birini kapatmak mağazaya paket yüklemeden olur.
STORE_URL = "https://chromewebstore.google.com/detail/dcpmeafiggekpdjhebknjpdgkjgdlnjo"


class ExtensionSiteIn(BaseModel):
    label: str = ""
    web_base: str
    api_base: str = ""
    active: bool = True


def _site_values(body: ExtensionSiteIn) -> dict:
    values = {"label": body.label.strip()[:80], "web_base": body.web_base.strip().rstrip("/"),
              "api_base": body.api_base.strip().rstrip("/"), "active": body.active}
    site = db.extension_site_view(values)
    if not site:
        raise HTTPException(status_code=422, detail="COMED adresi https:// ile başlayan tam adres olmalı")
    if values["api_base"] and not values["api_base"].startswith("https://"):
        raise HTTPException(status_code=422, detail="COMED API adresi https:// ile başlamalı")
    if not site["api_host"]:
        raise HTTPException(status_code=422, detail="Bu adres için COMED API adresini de girin")
    values["label"] = values["label"] or site["host"]
    return values


def _same_origin_site(values: dict, except_id: int | None = None) -> dict | None:
    origin = db.extension_site_view(values)["origin"]
    return next((site for site in db.extension_sites()
                 if site["origin"] == origin and site["id"] != except_id), None)


def _ensure_hospital_site(session: dict, hospital: dict) -> None:
    """Hastaneye girilen COMED adresi listede yoksa ekle (zaten varsa dokunma)."""
    values = {"label": hospital.get("name") or "", "web_base": hospital.get("comed_web_base") or "",
              "api_base": hospital.get("comed_api_base") or "", "active": True}
    site = db.extension_site_view(values)
    if not site or not site["api_host"] or _same_origin_site(values):
        return
    site_id = db.extension_site_save(None, values["label"], values["web_base"].rstrip("/"),
                                     values["api_base"].rstrip("/"), True)
    _audit(session, "extension_site.create", site["host"], {"id": site_id, "from": "hastane"})


@router.get("/admin/eklenti", response_class=HTMLResponse)
async def extension_page(request: Request):
    if not _admin_session(request):
        return RedirectResponse("/admin/login", status_code=303)
    return templates.TemplateResponse(
        request, "extension.html", {"version": config.APP_VERSION, "user": auth.ADMIN_USER},
    )


@router.get("/admin/api/eklenti")
async def extension_overview(session: dict = Depends(console_admin)):
    version = config.APP_VERSION.lstrip("v")
    return {
        "sites": db.extension_sites(),
        "versions": db.extension_versions(),
        # Paket sunucu imajında yok; adı build_artifacts klasöründekiyle aynıdır.
        "package": {"version": version, "zip": f"onenotes-comed-bridge-v{version}.zip",
                    "store_url": STORE_URL},
    }


@router.post("/admin/api/eklenti/sites")
async def extension_site_create(body: ExtensionSiteIn, session: dict = Depends(console_admin)):
    values = _site_values(body)
    if _same_origin_site(values):
        raise HTTPException(status_code=409, detail="Bu COMED adresi listede zaten var")
    site_id = db.extension_site_save(None, **values)
    _audit(session, "extension_site.create", values["web_base"], {"id": site_id})
    return {"id": site_id}


@router.put("/admin/api/eklenti/sites/{site_id}")
async def extension_site_update(site_id: int, body: ExtensionSiteIn,
                                session: dict = Depends(console_admin)):
    if not any(site["id"] == site_id for site in db.extension_sites()):
        raise HTTPException(status_code=404, detail="Site bulunamadı")
    values = _site_values(body)
    if _same_origin_site(values, except_id=site_id):
        raise HTTPException(status_code=409, detail="Bu COMED adresi listede zaten var")
    db.extension_site_save(site_id, **values)
    _audit(session, "extension_site.update", values["web_base"], {"id": site_id, "active": values["active"]})
    return {"id": site_id}


@router.delete("/admin/api/eklenti/sites/{site_id}")
async def extension_site_remove(site_id: int, session: dict = Depends(console_admin)):
    site = next((item for item in db.extension_sites() if item["id"] == site_id), None)
    if not site:
        raise HTTPException(status_code=404, detail="Site bulunamadı")
    db.extension_site_delete(site_id)
    _audit(session, "extension_site.delete", site["web_base"], {"id": site_id})
    return {"ok": True}
