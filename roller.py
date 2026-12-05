"""Rol tabanlı oturum (30 Kasım 2026).

Bir kişi tek girişle (/giris, Microsoft ya da şifre) girer; sahip olduğu her rol
için ayrı bir çerez yazılır:

    Doktor              auth.COOKIE          -> /doctor        (eklenti bu çerezi bilir)
    Hastane Yöneticisi  auth.MANAGER_COOKIE  -> /hastane

Rol bir kayıttır: doktor hesabı ve hastane yöneticisi hesabı. Admin bunun dışında
ve ayrıdır (/admin/login, kendi çerezi auth.ADMIN_COOKIE).
Aynı e-postanın doktor ve yönetici kaydı varsa kişi ikisine de sahiptir; panelin
üstünde rol sekmeleri görünür. Yeni bir rol = yeni bir kayıt türü + bir sekme.
"""
from fastapi import Request

import auth
import config

# (rol, sekme adı, adres, simge). Sıra: girişten sonra ilk açılan panel.
# Admin (Yönetim Merkezi) bu sistemin dışında: kendi girişi (/admin/login) ve
# kendi paneli var, rol sekmelerinde görünmez.
ROLLER = (
    ("doctor", "Görüşmelerim", "/doctor", "bi-mic"),
    ("manager", "Hastane Yönetimi", "/hastane", "bi-hospital"),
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
    return found


def kisinin_rolleri(request: Request) -> set[str]:
    """Bu kişinin (açık oturumundaki kullanıcı adı) sahip olduğu roller; o rolün
    oturumu bu tarayıcıda açık olmasa da (ör. yalnız yönetici olarak girmiş doktor)."""
    found = oturumlar(request)
    roles = set(found)
    for session in found.values():
        user = session["user"]
        doctor = auth.doktor_bilgisi(user)
        manager = auth.yonetici_bilgisi(user)
        # İki rol ancak aynı hastanedeyse aynı kişinindir.
        if doctor and (not manager or doctor.get("hospital_id") == manager.get("hospital_id")):
            roles.add("doctor")
        if manager and (not doctor or doctor.get("hospital_id") == manager.get("hospital_id")):
            roles.add("manager")
    return roles


def sekmeler(request: Request, aktif: str) -> list[dict]:
    """Panelin üstündeki rol sekmeleri. Tek rolü olana boş liste (sekme çubuğu çıkmaz).
    Oturumu açık olmayan rolün sekmesi /rol/<rol>'e gider: girişi o rol için tamamlar."""
    roles = kisinin_rolleri(request)
    if len(roles) < 2:
        return []
    found = oturumlar(request)
    return [{"rol": rol, "ad": ad, "adres": adres if rol in found else f"/rol/{rol}",
             "simge": simge, "aktif": rol == aktif}
            for rol, ad, adres, simge in ROLLER if rol in roles]


def ilk_panel(request: Request) -> str | None:
    found = oturumlar(request)
    target = next((adres for rol, _, adres, _ in ROLLER if rol in found), None)
    return target or ("/admin/yonetim" if admin_oturumu(request) else None)


def cerez_yaz(response, rol: str, user: str, remember: bool = False) -> None:
    # Doktor/yönetici çerezi tarayıcı kapanınca silinir (süre yazılmaz); sunucu da
    # panel sekmesi kapanınca oturumu düşürür (auth.WEB_IDLE_SECONDS).
    response.set_cookie(
        _COOKIES[rol], auth.token_uret(user, rol, remember=remember),
        max_age=None if rol in {"doctor", "manager"} else
        (auth.REMEMBER_MAX_AGE if remember else auth.MAX_AGE),
        httponly=True, samesite="lax", secure=config.COOKIE_SECURE,
    )


def tazele(request: Request, closing: bool = False) -> list[str]:
    """Açık panel sekmesi bu tarayıcıdaki doktor ve yönetici oturumlarını birlikte
    canlı tutar (rol sekmeleri arasında geçişte öbürü düşmesin)."""
    return [rol for rol in ("doctor", "manager")
            if auth.web_oturum_tazele(request.cookies.get(_COOKIES[rol], ""), closing)]


def hepsini_sil(response) -> None:
    """Tek çıkış: doktor ve hastane yöneticisi oturumları birden kapanır (admin ayrı)."""
    for name in (auth.COOKIE, auth.MANAGER_COOKIE):
        response.delete_cookie(name)
