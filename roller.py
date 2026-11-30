"""Rol tabanlı oturum (30 Kasım 2026).

Bir kişi tek girişle (/giris, Microsoft ya da şifre) girer; sahip olduğu her rol
için ayrı bir çerez yazılır:

    Doktor              auth.COOKIE          -> /doctor        (eklenti bu çerezi bilir)
    Hastane Yöneticisi  auth.MANAGER_COOKIE  -> /hastane
    Admin               auth.ADMIN_COOKIE    -> /admin/yonetim

Rol bir kayıttır: doktor hesabı, hastane yöneticisi hesabı ve Admin listesi.
Aynı e-postanın doktor ve yönetici kaydı varsa kişi ikisine de sahiptir; panelin
üstünde rol sekmeleri görünür. Yeni bir rol = yeni bir kayıt türü + bir sekme.
"""
from fastapi import Request

import auth
import config

# (rol, sekme adı, adres, simge). Sıra: girişten sonra ilk açılan panel.
ROLLER = (
    ("doctor", "Görüşmelerim", "/doctor", "bi-mic"),
    ("manager", "Hastane Yönetimi", "/hastane", "bi-hospital"),
    ("admin", "Yönetim Merkezi", "/admin/yonetim", "bi-gear"),
)
_COOKIES = {"doctor": auth.COOKIE, "manager": auth.MANAGER_COOKIE, "admin": auth.ADMIN_COOKIE}


def admin_oturumu(request: Request) -> dict | None:
    """Admin oturumu. Eski admin oturumları doktor çerezindeydi; süresi dolana
    kadar o da kabul edilir."""
    for name in (auth.ADMIN_COOKIE, auth.COOKIE):
        session = auth.token_bilgisi(request.cookies.get(name, ""))
        if session and session.get("role") == "admin":
            return session
    return None


def oturumlar(request: Request) -> dict[str, dict]:
    """Bu tarayıcıdaki geçerli rol oturumları: {rol: oturum}."""
    found = {}
    doctor = auth.token_bilgisi(request.cookies.get(auth.COOKIE, ""))
    if doctor and doctor.get("role") == "doctor":
        found["doctor"] = doctor
    manager = auth.token_bilgisi(request.cookies.get(auth.MANAGER_COOKIE, ""))
    if manager and manager.get("role") == "manager" and auth.yonetici_bilgisi(manager["user"]):
        found["manager"] = manager
    admin = admin_oturumu(request)
    if admin:
        found["admin"] = admin
    return found


def sekmeler(request: Request, aktif: str) -> list[dict]:
    """Panelin üstündeki rol sekmeleri. Tek rolü olana boş liste (sekme çubuğu çıkmaz)."""
    found = oturumlar(request)
    if len(found) < 2:
        return []
    return [{"rol": rol, "ad": ad, "adres": adres, "simge": simge, "aktif": rol == aktif}
            for rol, ad, adres, simge in ROLLER if rol in found]


def ilk_panel(request: Request) -> str | None:
    found = oturumlar(request)
    return next((adres for rol, _, adres, _ in ROLLER if rol in found), None)


def cerez_yaz(response, rol: str, user: str, remember: bool = False) -> None:
    response.set_cookie(
        _COOKIES[rol], auth.token_uret(user, rol, remember=remember),
        max_age=auth.REMEMBER_MAX_AGE if remember else auth.MAX_AGE,
        httponly=True, samesite="lax", secure=config.COOKIE_SECURE,
    )


def hepsini_sil(response) -> None:
    """Tek çıkış: bütün rol oturumları birden kapanır."""
    for name in _COOKIES.values():
        response.delete_cookie(name)
