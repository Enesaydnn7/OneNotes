# -*- coding: utf-8 -*-
"""
OneNotes Yönetim Merkezi — yalnız bizim (platform sahibi) kullandığımız panel.

Hastane (müşteri) açılır; lisans süresi, doktor koltuğu ve aylık görüşme
kotası verilir. Doktor hesapları burada üretilir; şifre yalnız üretildiği anda
bir kez gösterilir, veritabanında yalnız özeti durur. Her yönetim işlemi
etkinlik kaydına yazılır.
"""
import re
import time
import unicodedata
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

import auth
import config
import db

router = APIRouter()
templates = None  # main.py bağlar (Jinja2Templates aynı örnek kullanılsın)

ACTIVITY_LABELS = {
    "login": "Giriş",
    "analysis": "Görüşme analizi",
    "transfer": "COMED aktarımı",
    "admin": "Yönetim işlemi",
    "comed_lock": "COMED kimlik kilidi",
    "lead": "Demo talebi",
}


def _admin_session(request: Request) -> dict | None:
    session = auth.token_bilgisi(request.cookies.get(auth.COOKIE, ""))
    return session if session and session.get("role") == "admin" else None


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
    license_until: str | None = None
    active: bool = True
    notes: str | None = None


class DoctorIn(BaseModel):
    display_name: str
    hospital_id: int
    username: str | None = None


class DoctorBulkIn(BaseModel):
    hospital_id: int
    names: str


class DoctorActiveIn(BaseModel):
    active: bool


class DoctorEditIn(BaseModel):
    display_name: str | None = None
    hospital_id: int | None = None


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


def _clean_date(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Lisans bitişi YYYY-AA-GG olmalı") from exc


def _hospital_values(body: HospitalIn) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Hastane adı gerekli")
    return {
        "name": name[:120],
        "comed_web_base": _clean_url(body.comed_web_base),
        "comed_api_base": _clean_url(body.comed_api_base),
        "seat_limit": max(0, int(body.seat_limit)),
        "monthly_quota": max(0, int(body.monthly_quota)),
        "license_until": _clean_date(body.license_until),
        "active": bool(body.active),
        "notes": (body.notes or "").strip()[:500] or None,
    }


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
    """Boş koltuk sayısı; sınırsızsa None."""
    limit = int(hospital.get("seat_limit") or 0)
    if limit <= 0:
        return None
    active = sum(
        1 for doc in db.doctor_account_list(hospital["id"]) if doc["active"]
    )
    return max(0, limit - active)


def _audit(session: dict, action: str, target: str, detail: dict | None = None,
           hospital_id: int | None = None) -> None:
    db.activity_add(session.get("user") or "admin", "admin", target=target,
                    detail={"action": action, **(detail or {})}, hospital_id=hospital_id)


def _create_doctor(session: dict, hospital: dict, display_name: str,
                   username: str | None = None) -> dict:
    display_name = re.sub(r"\s+", " ", display_name or "").strip()[:120]
    if not display_name:
        raise HTTPException(status_code=400, detail="Doktor adı gerekli")
    username = (username or "").strip() or suggest_username(display_name)
    if not re.match(r"^[A-Za-z0-9._@|;-]{3,80}$", username):
        raise HTTPException(status_code=400, detail="Kullanıcı adı 3-80 karakter; harf, rakam, . _ - olabilir")
    if db.doctor_username_taken(username):
        raise HTTPException(status_code=409, detail=f"'{username}' kullanıcı adı alınmış")
    password = auth.sifre_uret()
    db.doctor_account_create(username, display_name, hospital["id"], auth.sifre_hashle(password))
    _audit(session, "doctor.create", username, {"display_name": display_name},
           hospital_id=hospital["id"])
    return {"username": username, "display_name": display_name, "password": password,
            "hospital": hospital["name"]}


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
        request, "console.html", {"version": config.APP_VERSION, "user": auth.ADMIN_USER},
    )


# ------------------------------------------------------------------ veri
@router.get("/admin/api/yonetim/overview")
async def console_overview(session: dict = Depends(console_admin)):
    hospitals = db.hospital_list()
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


@router.post("/admin/api/yonetim/hospitals")
async def console_hospital_create(body: HospitalIn, session: dict = Depends(console_admin)):
    values = _hospital_values(body)
    hospital_id = db.hospital_save(values)
    _audit(session, "hospital.create", values["name"], hospital_id=hospital_id)
    return {"id": hospital_id}


@router.put("/admin/api/yonetim/hospitals/{hospital_id}")
async def console_hospital_update(hospital_id: int, body: HospitalIn,
                                  session: dict = Depends(console_admin)):
    before = _hospital_or_404(hospital_id)
    values = _hospital_values(body)
    db.hospital_save(values, hospital_id)
    changed = {k: values[k] for k in values if values[k] != before.get(k)}
    _audit(session, "hospital.update", values["name"], {"changed": sorted(changed)},
           hospital_id=hospital_id)
    return {"id": hospital_id}


@router.post("/admin/api/yonetim/doctors")
async def console_doctor_create(body: DoctorIn, session: dict = Depends(console_admin)):
    hospital = _hospital_or_404(body.hospital_id)
    if _seats_left(hospital) == 0:
        raise HTTPException(status_code=409, detail="Hastanenin doktor kotası dolu")
    return _create_doctor(session, hospital, body.display_name, body.username)


@router.post("/admin/api/yonetim/doctors/bulk")
async def console_doctor_bulk(body: DoctorBulkIn, session: dict = Depends(console_admin)):
    hospital = _hospital_or_404(body.hospital_id)
    names = [n.strip() for n in body.names.splitlines() if n.strip()]
    if not names:
        raise HTTPException(status_code=400, detail="Her satıra bir doktor adı yazın")
    if len(names) > 500:
        raise HTTPException(status_code=400, detail="Tek seferde en fazla 500 doktor")
    left = _seats_left(hospital)
    if left is not None and len(names) > left:
        raise HTTPException(
            status_code=409,
            detail=f"Hastanede {left} boş doktor koltuğu var, {len(names)} ad yazıldı",
        )
    created = [_create_doctor(session, hospital, name) for name in names]
    return {"items": created}


@router.post("/admin/api/yonetim/doctors/{username}/reset-password")
async def console_doctor_reset(username: str, session: dict = Depends(console_admin)):
    account = _doctor_or_404(username)
    password = auth.sifre_uret()
    db.doctor_account_update(
        username, password_hash=auth.sifre_hashle(password),
        tokens_valid_after=int(time.time()),
    )
    _audit(session, "doctor.reset_password", username, hospital_id=account.get("hospital_id"))
    return {"username": username, "password": password}


@router.post("/admin/api/yonetim/doctors/{username}/active")
async def console_doctor_active(username: str, body: DoctorActiveIn,
                                session: dict = Depends(console_admin)):
    account = _doctor_or_404(username)
    if body.active and not account["active"] and account.get("hospital_id"):
        if _seats_left(_hospital_or_404(account["hospital_id"])) == 0:
            raise HTTPException(status_code=409, detail="Hastanenin doktor kotası dolu")
    values = {"active": body.active}
    if not body.active:
        # Kapatılan hesabın açık oturumları (panel, eklenti, mobil) hemen düşer.
        values["tokens_valid_after"] = int(time.time()) + 1
    db.doctor_account_update(username, **values)
    _audit(session, "doctor.enable" if body.active else "doctor.disable", username,
           hospital_id=account.get("hospital_id"))
    return {"username": username, "active": body.active}


@router.put("/admin/api/yonetim/doctors/{username}")
async def console_doctor_edit(username: str, body: DoctorEditIn,
                              session: dict = Depends(console_admin)):
    account = _doctor_or_404(username)
    values = {}
    if body.display_name and body.display_name.strip():
        values["display_name"] = body.display_name.strip()[:120]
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
    account = _doctor_or_404(username)
    db.doctor_account_update(username, comed_user_id=None)
    _audit(session, "doctor.unbind_comed", username, hospital_id=account.get("hospital_id"))
    return {"username": username}
