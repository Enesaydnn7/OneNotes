# -*- coding: utf-8 -*-
"""
Basit oturum (session) yönetimi — imzalı çerez.
Tarayıcının çirkin "Basic auth" kutusu yerine kendi giriş sayfamızı kullanırız.
Ek bağımlılık yok (yalnızca standart kütüphane).
"""
import os
import hmac
import time
import base64
import hashlib
import json
import secrets
import re
import logging
import threading
from datetime import date, datetime

import config
import db
import ldap_auth

logger = logging.getLogger("klinik")

COOKIE = "klinik_session"
MAX_AGE = int(os.getenv("SESSION_HOURS", "12")) * 3600
MOBILE_API_MAX_AGE = int(os.getenv("MOBILE_SESSION_DAYS", "30")) * 86400
# "Beni hatirla" isaretlenirse doktor her gun yeniden giris yapmasin.
REMEMBER_MAX_AGE = int(os.getenv("REMEMBER_SESSION_DAYS", "30")) * 86400
# Kurum hesabıyla (Microsoft/LDAP) girenler bu süre dolunca kurumda yeniden
# doğrulanır: kurumdan ayrılan doktorun oturumu en geç bu kadar yaşar.
DIRECTORY_MAX_AGE = int(os.getenv("DIRECTORY_SESSION_DAYS", "7")) * 86400
# Doktor/yönetici web oturumu yalnız panel sekmesi açıkken yaşar (5 Aralık): açık
# sekme 15 sn'de bir canlı tutar; bu kadar sessiz kalan oturum sunucuda düşer.
# Sekme kapanırken gelen bildirimle WEB_CLOSE_GRACE saniyede düşer.
WEB_IDLE_SECONDS = int(os.getenv("WEB_IDLE_SECONDS", "45"))
WEB_CLOSE_GRACE = 5

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASS = os.getenv("ADMIN_PASS", "admin")
# Rol tabanlı giriş (30 Kasım): her rolün kendi çerezi var; aynı kişi aynı
# tarayıcıda doktor, hastane yöneticisi ve admin oturumunu birlikte taşır.
# Doktor çerezi COOKIE'dir (eklenti onu bilir); admin eskiden onu paylaşıyordu.
ADMIN_COOKIE = "onenotes_admin"
MANAGER_COOKIE = "onenotes_hastane"

_DEFAULT_DOCTOR_ACCOUNTS = {
    # COMED test ortamindaki tek aktif doktor hesabi.
    # Bicim: <comed_kullanici>;<tracer_kullanici>|tracer
    "Kullanici.kayadr;Kullanici.aydin1|tracer": {
        "password": "1",
        "display_name": "Prof. Dr. Personel Kaya",
    },
}
_DEFAULT_PATIENT_ACCOUNTS = {
    "476644": {
        "password": "1",
        "display_name": "Dursun Kılıçarslan",
        "patient_no": "476644",
    },
}


def _doctor_accounts() -> dict[str, dict[str, str]]:
    """Doktor hesaplarını ortam değişkeninden veya güvenli test varsayılanından oku."""
    raw = os.getenv("DOCTOR_ACCOUNTS_JSON", "").strip()
    accounts: dict[str, dict[str, str]] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            for username, value in parsed.items():
                if isinstance(value, str):
                    accounts[str(username)] = {
                        "password": value,
                        "display_name": str(username).split(";", 1)[0],
                    }
                elif isinstance(value, dict) and value.get("password") is not None:
                    accounts[str(username)] = {
                        "password": str(value["password"]),
                        "display_name": str(value.get("display_name") or username),
                    }
        except (TypeError, ValueError, json.JSONDecodeError):
            accounts = {}
    if not accounts:
        accounts = {key: dict(value) for key, value in _DEFAULT_DOCTOR_ACCOUNTS.items()}
    return accounts


# ---------------------------------------------------------------- şifreler
# Doktor şifreleri yalnız tuzlanmış PBKDF2 özeti olarak veritabanında durur.
# Düz şifre yalnız üretildiği anda yöneticiye BİR KEZ gösterilir.
PASSWORD_ITERATIONS = 240_000
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def sifre_hashle(sifre: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", sifre.encode(), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${_b64_encode_bytes(salt)}${_b64_encode_bytes(digest)}"


def sifre_dogrula(sifre: str, kayitli: str) -> bool:
    try:
        algo, rounds, salt, digest = (kayitli or "").split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        expected = hashlib.pbkdf2_hmac(
            "sha256", (sifre or "").encode(), _b64_decode_bytes(salt), int(rounds)
        )
        return hmac.compare_digest(expected, _b64_decode_bytes(digest))
    except (ValueError, TypeError):
        return False


def sifre_uret() -> str:
    """Okunaklı, karışmayan harflerden (0/O, 1/l yok) 3x4'lük şifre."""
    return "-".join(
        "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(4)) for _ in range(3)
    )


def _b64_encode_bytes(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def _b64_decode_bytes(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hesaplari_hazirla() -> int:
    """İlk kurulumda ortam değişkenindeki doktorları veritabanına al."""
    return db.tenancy_seed(_doctor_accounts(), sifre_hashle)


# ------------------------------------------------------- giriş denemesi sınırı
# Aynı kullanıcı adına art arda hatalı giriş: 5 denemeden sonra 5 dakika kilit.
LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
LOGIN_LOCK_SECONDS = int(os.getenv("LOGIN_LOCK_SECONDS", "300"))
_LOGIN_FAILURES: dict[str, list[float]] = {}
_LOGIN_LOCK = threading.Lock()


def _login_key(user: str) -> str:
    return (user or "").strip().lower()


def giris_kilitli(user: str, limit: int | None = None, window: int | None = None) -> bool:
    now = time.time()
    window = window or LOGIN_LOCK_SECONDS
    with _LOGIN_LOCK:
        recent = [t for t in _LOGIN_FAILURES.get(_login_key(user), []) if now - t < window]
        _LOGIN_FAILURES[_login_key(user)] = recent
        return len(recent) >= (limit or LOGIN_MAX_FAILURES)


def giris_hatali(user: str) -> None:
    with _LOGIN_LOCK:
        _LOGIN_FAILURES.setdefault(_login_key(user), []).append(time.time())


def giris_basarili(user: str) -> None:
    with _LOGIN_LOCK:
        _LOGIN_FAILURES.pop(_login_key(user), None)


# ---------------------------------------------------------- doktor hesapları
def hesap_engeli(account: dict | None) -> str | None:
    """Hesap kullanılabilir değilse doktora gösterilecek nedeni döndür."""
    if not account:
        return "Kullanıcı adı veya şifre hatalı."
    if not account.get("active"):
        return "Hesabınız kapalı. Hastane yöneticinizle görüşün."
    if not account.get("hospital_active"):
        return "Hastanenizin OneNotes erişimi kapalı."
    start = (account.get("license_from") or "").strip()
    if start:
        try:
            begins = date.fromisoformat(start[:10])
            if begins > date.today():
                return f"Hastanenizin OneNotes lisansı {begins:%d.%m.%Y} tarihinde başlıyor."
        except ValueError:
            pass
    until = (account.get("license_until") or "").strip()
    if until:
        try:
            if date.fromisoformat(until[:10]) < date.today():
                return "Hastanenizin OneNotes lisans süresi doldu."
        except ValueError:
            pass
    return None


def doktor_hesabi(user: str) -> dict | None:
    """Veritabanındaki hesap (pasif olsa bile); yoksa None."""
    try:
        return db.doctor_account_get(user or "")
    except Exception:  # noqa: BLE001 - tablo henüz yoksa hesap da yoktur
        return None


def doktor_bilgisi(user: str) -> dict | None:
    """Yalnız KULLANILABİLİR doktor hesabı; pasif/lisanssız ise None."""
    account = doktor_hesabi(user)
    if account is None or hesap_engeli(account):
        return None
    return account


# ------------------------------------------------- kurumsal giriş (LDAP / AD)
# Kurumsal girişli hastanenin doktoru dizindeki kullanıcı adıyla girer
# ("enes.aydin1", "MLPCARE\enes.aydin1" ya da "enes.aydin1@mlpcare.com").
# Hesap bizde küçük harfli kısa adla durur; şifre hiç saklanmaz.
LDAP_PASSWORD_HASH = "!ldap"
PENDING_MESSAGE = "Hesabınız açıldı; hastane yöneticinizin onayını bekliyor."
# Hesabı olmayan e-postaya da yanlış şifredeki yanıt verilir: giriş ekranından kimin
# OneNotes kullandığı öğrenilemesin (hesap açtırmak için hastane yöneticisine gidilir).
NO_ACCOUNT_MESSAGE = ("E-posta ya da hastane şifresi hatalı. OneNotes hesabınız yoksa "
                      "hastane yöneticinizden açmasını isteyin.")
DIRECTORY_DOWN_MESSAGE = ("Hastanenizin kullanıcı dizinine (LDAP) şu an ulaşılamıyor. "
                          "Biraz sonra tekrar deneyin; sürerse bilgi işleminize haber verin.")


# Hastanenin AD'si de hatalı şifrede hesabı kilitler (çoğunlukla 5–10 deneme).
# Bizim sınır ondan önce devreye girer: kötü niyetli biri OneNotes üzerinden
# doktorun Windows hesabını kilitleyemesin. Aynı IP'den çok sayıda hatalı
# kurumsal deneme de durdurulur (hastane NAT'ı yüzünden sınır geniş tutulur).
LDAP_MAX_FAILURES = int(os.getenv("LDAP_MAX_FAILURES", "3"))
LDAP_LOCK_SECONDS = int(os.getenv("LDAP_LOCK_SECONDS", "900"))
LDAP_IP_MAX_FAILURES = int(os.getenv("LDAP_IP_MAX_FAILURES", "30"))
LDAP_LOCKED_MESSAGE = ("Çok fazla hatalı deneme. Hastane hesabınız kilitlenmesin diye 15 dakika "
                       "bekleyin; şifrenizi bilgi işlemden kontrol edin.")


def ldap_kilitli(user: str, ip: str = "") -> bool:
    return (giris_kilitli(f"ldap:{user}", LDAP_MAX_FAILURES, LDAP_LOCK_SECONDS)
            or (bool(ip) and giris_kilitli(f"ldap-ip:{ip}", LDAP_IP_MAX_FAILURES, LDAP_LOCK_SECONDS)))


def ldap_hatali(user: str, ip: str = "") -> None:
    giris_hatali(f"ldap:{user}")
    if ip:
        giris_hatali(f"ldap-ip:{ip}")


def giris_adi(user: str) -> str:
    """Girilen adı hesaptaki biçime çevir: e-posta küçük harfe iner, diğerleri olduğu gibi."""
    raw = (user or "").strip()
    return raw.lower() if "@" in raw else raw


def db_hesap_var(user: str) -> bool:
    try:
        return db.doctor_account_get(user) is not None
    except Exception:  # noqa: BLE001
        return False


def _kurumsal_dogrula(hospital: dict, user: str, sifre: str, ip: str = "") -> tuple[dict | None, str | None]:
    """(dizin bilgisi, hata). Hatalı şifre sayacını burada artırır."""
    settings = ldap_auth.ayar(hospital)
    if not settings:
        return None, "Hastanenizin kurumsal giriş ayarı eksik. OneNotes ile görüşün."
    if ldap_kilitli(user, ip):
        return None, LDAP_LOCKED_MESSAGE
    try:
        result = ldap_auth.dogrula(settings, user, sifre)
    except ldap_auth.DizinHatasi as exc:
        logger.warning("LDAP dizinine ulaşılamadı (hastane %s): %s", hospital.get("id"), exc)
        return None, DIRECTORY_DOWN_MESSAGE
    if result.get("ok"):
        giris_basarili(f"ldap:{user}")
        return result, None
    if result.get("reason") == "credentials":
        # Yalnız yanlış şifre sayılır (AD de yalnız onu sayar); grupta olmamak sayılmaz.
        ldap_hatali(user, ip)
        return None, NO_ACCOUNT_MESSAGE
    if result.get("reason") == "group":
        return None, "Kurumsal hesabınız OneNotes kullanıcı grubunda değil. Bilgi işleminize başvurun."
    if result.get("reason") == "unreadable":
        return None, ("Hastane şifreniz doğru ama grup bilginiz dizinden okunamadı. "
                      "Bilgi işleminize başvurun.")
    return None, "Kullanıcı adı veya şifre hatalı."


def _kurumsal_giris(account: dict, user: str, sifre: str, ip: str = "") -> tuple[dict | None, str | None]:
    info, problem = _kurumsal_dogrula(db.hospital_get(account["hospital_id"]) or {}, user, sifre, ip)
    if not info:
        return None, problem
    account.pop("password_hash", None)
    if account.get("pending"):
        return None, PENDING_MESSAGE
    problem = hesap_engeli(account)
    if problem:
        return None, problem
    # Yalnız e-postayla açılmış hesaba dizindeki gerçek adı yaz (Microsoft'taki gibi;
    # COMED'deki ad gelince o kazanır, yöneticinin elle girdiği ada dokunulmaz).
    name = (info.get("display_name") or "").strip()[:120]
    if name and (account.get("display_name") in {"", user} or account.get("name_source") == "email"):
        db.doctor_account_update(user, display_name=name, name_source="ldap")
        account["display_name"] = name
    giris_basarili(user)
    return account, None


def ldap_hastaneleri(email: str) -> list[dict]:
    """Bu kurum e-postasının alan adıyla LDAP girişi açık hastaneler."""
    match = ldap_auth.EMAIL_RE.match((email or "").strip().lower())
    if not match:
        return []
    try:
        return db.ldap_domain_hospitals(match.group(2))
    except Exception:  # noqa: BLE001 - tablo henüz yoksa kurumsal giriş de yoktur
        return []


def _kurumsal_ilk_giris(user: str, sifre: str, ip: str = "") -> str | None:
    """Hesabı olmayan kurumsal kullanıcı: alan adı tek bir LDAP hastanesine aitse ve
    orada 'kendiliğinden katıl' açıksa, dizin doğrularsa KAPALI ve onay bekleyen hesap
    açılır. Hata mesajı ya da (kurumsal giriş bu kullanıcıya uygulanmıyorsa) None."""
    hospitals = ldap_hastaneleri(user)
    if not hospitals or not sifre:
        return None
    # Aynı alan adını paylaşan birden çok hastane varsa doktorun hangisine
    # katılacağı belli değildir; kendiliğinden katılım yapılmaz. Dizine de
    # sorulmaz: hesabı olmayan ad için hastanenin AD'sine istek gitmesin.
    if len(hospitals) != 1 or not hospitals[0].get("ldap_auto_join"):
        sifre_dogrula(sifre, _sahte_ozet())
        return NO_ACCOUNT_MESSAGE
    hospital = hospitals[0]
    info, problem = _kurumsal_dogrula(hospital, user, sifre, ip)
    if not info:
        return problem
    if db.doctor_username_taken(user):
        return "Bu e-posta OneNotes'ta başka bir hesapta kullanılıyor."
    name = (info.get("display_name") or name_from_email(user)).strip()[:120]
    db.doctor_account_create(user, name, hospital["id"], LDAP_PASSWORD_HASH,
                             active=False, pending=True)
    db.activity_add(user, "admin", target=user,
                    detail={"action": "doctor.ldap_join", "display_name": name},
                    hospital_id=hospital["id"])
    return PENDING_MESSAGE


def name_from_email(email: str) -> str:
    local = (email or "").partition("@")[0]
    words = [w for w in local.replace("_", ".").replace("-", ".").split(".") if w and not w.isdigit()]
    return " ".join(w[:1].upper() + w[1:] for w in words)[:120] or local[:120]


# --------------------------------------- kurum hesabıyla giriş (Microsoft)
SSO_PASSWORD_HASH = "!sso"
SSO_ONLY_MESSAGE = ("Bu hesap kurum hesabıyla girer: \"Kurum hesabıyla giriş (Microsoft)\" "
                    "düğmesini kullanın.")


def giris_yontemi(user: str) -> str:
    """'microsoft', 'ldap', 'password' ya da (şifreli giriş kapalıyken) 'kayitsiz'.

    'ldap': kişinin hesabı kurumsal (LDAP/AD) girişli bir hastanede (ya da hesabı yok
    ama alan adı yalnız LDAP'lı hastanelerde); şifre kutusu açılır, şifre hastanenin
    dizinine sorulur (OneNotes şifresi değil).

    Önce kişinin HESABINA bakılır, sonra alan adına (2 Aralık): aynı alan adı
    (örn. mlpcare.com) bir hastanede Microsoft, ötekinde LDAP olabilir; doktor
    hangi hastanedeyse onun yoluna gider.

    Bu soru giriş ekranında herkese açık; yanıtı hangi kurumlarla çalıştığımızı
    ele vermemeli. Bu yüzden kurum girişi açık müşterinin alan adı da, Microsoft
    365 kullanan herhangi bir kurumun alan adı da aynı yanıtı alır ("microsoft");
    müşteri olmayan kurum Microsoft'tan döndükten sonra reddedilir. Şifreli
    hesabı olan e-posta (ör. şifreli şubede açılmış doktor) şifreye gider.
    """
    mode = hesap_yontemi(user)
    if mode == "ldap" or (mode is None and ldap_hastaneleri(user) and not _microsoft_alani(user)):
        return "ldap"
    method = _giris_yontemi(user)
    # Şifreli giriş kapalı (config.PASSWORD_LOGIN): OneNotes şifresinin kutusu hiç açılmaz.
    return method if method == "microsoft" or config.PASSWORD_LOGIN else "kayitsiz"


def hesap_yontemi(user: str) -> str | None:
    """Bu e-postanın doktor ya da yönetici hesabı hangi girişte: 'ldap', 'microsoft',
    'password'; hesap yoksa (ya da hastanesi kapalıysa) None."""
    user = giris_adi(user)
    if "@" not in user:
        return None
    try:
        doctor = db.doctor_account_get(user)
        manager = db.manager_get(user)
    except Exception:  # noqa: BLE001
        return None
    if doctor and doctor.get("hospital_active"):
        return doctor.get("login_mode") or "password"
    if manager and manager.get("hospital_active"):
        return manager.get("hospital_login_mode") or "password"
    return None


def _microsoft_alani(user: str) -> bool:
    domain = (user or "").strip().lower().rpartition("@")[2]
    try:
        return bool(domain) and db.sso_domain_active(domain)
    except Exception:  # noqa: BLE001
        return False


def _giris_yontemi(user: str) -> str:
    import sso  # döngüsel içe aktarmayı önle
    user = (user or "").strip().lower()
    if not sso.etkin() or "@" not in user:
        return "password"
    domain = user.rpartition("@")[2]
    try:
        if db.sso_domain_active(domain):
            return "microsoft"
        account = db.doctor_account_get(user)
    except Exception:  # noqa: BLE001
        return "password"
    if account and account.get("login_mode") != "microsoft":
        return "password"
    return "microsoft" if sso.kurumsal_alan_mi(domain) else "password"


def _kurum_kimligi(claims: dict) -> tuple[str, str, str]:
    """(kiracı, değişmez kimlik "kiracı:oid", kurum e-postası) — Microsoft'un doğruladığı."""
    tenant_id = str(claims.get("tid") or "").lower()
    upn = str(claims.get("preferred_username") or claims.get("upn") or claims.get("email") or "")
    return tenant_id, f"{tenant_id}:{claims.get('oid')}", upn.strip().lower()


def kurum_yonetici_girisi(claims: dict) -> tuple[dict | None, str | None]:
    """Microsoft kimliği bir hastane yöneticisi hesabı mı? (hesap, hata); rol yoksa (None, None).

    Yönetici hesabı kurum e-postasıyla açılır; hastanesi bu kiracıyla Microsoft
    girişine açık olmalı. İlk girişte değişmez kimliğe bağlanır (doktorla aynı kural)."""
    tenant_id, subject, upn = _kurum_kimligi(claims)
    if "@" not in upn:
        return None, None
    account = db.manager_get(upn)
    if not account:
        return None, None
    if (account.get("hospital_login_mode") != "microsoft"
            or str(account.get("hospital_sso_tenant_id") or "").lower() != tenant_id):
        return None, "Bu yönetici hesabı başka bir kurumda tanımlı."
    bound = str(account.get("sso_subject") or "")
    if bound and bound != subject:
        return None, "Kurum hesabı bu OneNotes hesabıyla eşleşmiyor. Bize başvurun."
    problem = hesap_engeli(account)
    if problem:
        return None, problem
    updates = {} if bound else {"sso_subject": subject}
    # Ad elle girilmez: doktorsa COMED'deki adı (manager_get onu verir), değilse
    # Microsoft'taki ad.
    name = str(claims.get("name") or "").strip()[:120]
    if name and account.get("display_name") in {"", upn}:
        updates["display_name"] = name
        account["display_name"] = name
    if updates:
        db.manager_update(upn, **updates)
    return account, None


def kurum_hesabi_girisi(claims: dict) -> tuple[dict | None, str | None]:
    """Microsoft'un doğruladığı kimliği OneNotes doktor hesabına bağla. (hesap, hata).

    Kimin girebileceğine yine biz karar veririz: kiracı (hastane) Yönetim
    Merkezi'nde tanımlı olmalı, hesap önceden açılmış (ya da "onay bekleyen"
    olarak açılıp onaylanmış) olmalı, kapalı/lisanssız hesap giremez.
    """
    tenant_id = str(claims.get("tid") or "").lower()
    subject = f"{tenant_id}:{claims.get('oid')}"
    upn = str(claims.get("preferred_username") or claims.get("upn") or claims.get("email") or "")
    upn = upn.strip().lower()
    hospitals = db.sso_hospitals(tenant_id)
    if not hospitals:
        return None, "Kurumunuz OneNotes'ta kurum hesabıyla girişe açılmamış. Hastane yöneticinize başvurun."
    if "@" not in upn:
        return None, "Kurum hesabınızın kullanıcı adı okunamadı."
    hospital_ids = {h["id"] for h in hospitals}
    account = db.doctor_account_get(upn)
    name = str(claims.get("name") or "").strip()[:120]
    if not account:
        joinable = [h for h in hospitals if h.get("ldap_auto_join")]
        if len(joinable) != 1 or db.doctor_username_taken(upn):
            return None, "OneNotes hesabınız yok. Hastane yöneticinizden hesap açmasını isteyin."
        db.doctor_account_create(upn, name or upn, joinable[0]["id"], SSO_PASSWORD_HASH,
                                 active=False, pending=True)
        db.doctor_account_update(upn, sso_subject=subject)
        db.activity_add(upn, "admin", target=upn,
                        detail={"action": "doctor.sso_join", "display_name": name or upn},
                        hospital_id=joinable[0]["id"])
        return None, PENDING_MESSAGE
    if account.get("hospital_id") not in hospital_ids:
        return None, "Bu OneNotes hesabı başka bir kurumda tanımlı."
    bound = str(account.get("sso_subject") or "")
    if bound and bound != subject:
        return None, "Kurum hesabı bu OneNotes hesabıyla eşleşmiyor. Hastane yöneticinize başvurun."
    if account.get("pending"):
        return None, PENDING_MESSAGE
    problem = hesap_engeli(account)
    if problem:
        return None, problem
    updates = {}
    if not bound:
        updates["sso_subject"] = subject
    # Yalnız e-postayla açılmış hesabın adı Microsoft'taki addır (COMED'deki ad
    # gelince o kazanır; elle girilmiş ada dokunulmaz).
    if name and (account.get("display_name") in {"", upn} or account.get("name_source") == "email"):
        updates["display_name"] = name
        updates["name_source"] = "microsoft"
        account["display_name"] = name
    if updates:
        db.doctor_account_update(upn, **updates)
    return account, None


_SAHTE_OZET: list[str] = []


def _sahte_ozet() -> str:
    if not _SAHTE_OZET:
        _SAHTE_OZET.append(sifre_hashle(secrets.token_hex(16)))
    return _SAHTE_OZET[0]


def doktor_girisi(user: str, sifre: str, ip: str = "") -> tuple[dict | None, str | None]:
    """Doktoru doğrula (OneNotes şifresi ya da hastanenin dizini). (hesap, hata)."""
    user = giris_adi(user)
    if giris_kilitli(user):
        return None, "Çok fazla hatalı deneme. 5 dakika sonra tekrar deneyin."
    try:
        account = db.doctor_account_get(user, with_hash=True)
    except Exception:  # noqa: BLE001
        account = None
    if account and account.get("login_mode") == "microsoft":
        # Kurum hesabının şifresi Microsoft'ta; burada hiç sorulmaz.
        return None, SSO_ONLY_MESSAGE
    if account and account.get("login_mode") == "ldap" and account.get("hospital_id"):
        return _kurumsal_giris(account, user, sifre, ip)
    if account and str(account.get("password_hash") or "").startswith("!"):
        # Kurum hesabı (şifresi bizde yok) ama hastanesi artık bu yöntemde değil.
        return None, "Hastanenizin giriş yöntemi değişti. Hastane yöneticinizle görüşün."
    if not account:
        problem = _kurumsal_ilk_giris(user, sifre, ip)
        if problem:
            return None, problem
    if not account or not sifre_dogrula(sifre, account.get("password_hash", "")):
        if not account:
            sifre_dogrula(sifre, _sahte_ozet())
        giris_hatali(user)
        return None, "Kullanıcı adı veya şifre hatalı."
    account.pop("password_hash", None)
    problem = hesap_engeli(account)
    if problem:
        return None, problem
    giris_basarili(user)
    return account, None


# ------------------------------------------------- hastane yöneticisi hesapları
def yonetici_bilgisi(user: str) -> dict | None:
    """Kullanılabilir hastane yöneticisi hesabı; kapalı/lisanssızsa None."""
    try:
        account = db.manager_get(user or "")
    except Exception:  # noqa: BLE001
        return None
    if account is None or hesap_engeli(account):
        return None
    return account


def yonetici_girisi(user: str, sifre: str, ip: str = "") -> tuple[dict | None, str | None]:
    """Hastane yöneticisi şifresini doğrula. (hesap, hata) döndürür."""
    user = giris_adi(user)
    if giris_kilitli(user):
        return None, "Çok fazla hatalı deneme. 5 dakika sonra tekrar deneyin."
    try:
        account = db.manager_get(user, with_hash=True)
    except Exception:  # noqa: BLE001
        account = None
    if account and account.get("hospital_login_mode") == "ldap" and str(account.get("password_hash") or "").startswith("!"):
        # Kurumsal (LDAP) hastanenin yöneticisi de hastane şifresiyle girer.
        account.pop("password_hash", None)
        info, problem = _kurumsal_dogrula(db.hospital_get(account["hospital_id"]) or {}, user, sifre, ip)
        if not info:
            return None, problem
        problem = hesap_engeli(account)
        if problem:
            return None, problem
        # Yönetici e-postayla açılır; adı dizinden gelir (doktorsa COMED'deki ad zaten görünür).
        name = (info.get("display_name") or "").strip()[:120]
        if name and account.get("display_name") in {"", user}:
            db.manager_update(user, display_name=name)
            account["display_name"] = name
        return account, None
    if not account or not sifre_dogrula(sifre, account.get("password_hash", "")):
        giris_hatali(user)
        return None, "Kullanıcı adı veya şifre hatalı."
    account.pop("password_hash", None)
    if account.get("hospital_login_mode") in {"microsoft", "ldap"}:
        # Hastane kurum girişine geçtiyse eski yönetici şifresi geçmez (MFA, hesap kapatma kurumda).
        return None, SSO_ONLY_MESSAGE
    problem = hesap_engeli(account)
    if problem:
        return None, problem
    giris_basarili(user)
    return account, None


def _yonetici_tokeni_gecerli(user: str, issued_at: int) -> bool:
    account = yonetici_bilgisi(user)
    if not account:
        return False
    # Doktorla aynı kural: kurum hesabıyla giren yönetici en geç DIRECTORY_MAX_AGE'de
    # kurumda yeniden doğrulanır (kurumdan ayrılan kişi 30 gün içeride kalmasın).
    if (account.get("hospital_login_mode") in {"microsoft", "ldap"}
            and time.time() - issued_at >= DIRECTORY_MAX_AGE):
        return False
    return issued_at >= int(account.get("tokens_valid_after") or 0)


def _doktor_tokeni_gecerli(user: str, issued_at: int) -> bool:
    account = doktor_bilgisi(user)
    if not account:
        return False
    if account.get("login_mode") in {"microsoft", "ldap"} and             time.time() - issued_at >= DIRECTORY_MAX_AGE:
        return False
    # Şifre sıfırlanınca/hesap kapatılıp açılınca eski oturumlar düşer.
    return issued_at >= int(account.get("tokens_valid_after") or 0)


def _patient_accounts() -> dict[str, dict[str, str]]:
    """Hasta hesaplarını ortam değişkeninden veya MVP test hesabından oku."""
    raw = os.getenv("PATIENT_ACCOUNTS_JSON", "").strip()
    accounts: dict[str, dict[str, str]] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            for username, value in parsed.items():
                if isinstance(value, str):
                    accounts[str(username)] = {
                        "password": value,
                        "display_name": str(username),
                        "patient_no": str(username),
                    }
                elif isinstance(value, dict) and value.get("password") is not None:
                    accounts[str(username)] = {
                        "password": str(value["password"]),
                        "display_name": str(value.get("display_name") or username),
                        "patient_no": str(value.get("patient_no") or username),
                    }
        except (TypeError, ValueError, json.JSONDecodeError):
            accounts = {}
    if not accounts:
        accounts = {key: dict(value) for key, value in _DEFAULT_PATIENT_ACCOUNTS.items()}
    return accounts


def hasta_bilgisi(user: str) -> dict[str, str] | None:
    account = _patient_accounts().get(user or "")
    return {"username": user, **account} if account else None


def kullanici_adi(user: str, role: str) -> str:
    if role == "admin":
        return "Yönetici"
    if role == "manager":
        account = yonetici_bilgisi(user)
        return account.get("display_name", user) if account else user
    account = hasta_bilgisi(user) if role == "patient" else doktor_bilgisi(user)
    return account.get("display_name", user) if account else user

# Render yeniden başlasa da aynı yönetici bilgileri aynı imza anahtarını üretir.
_configured_secret = os.getenv("SESSION_SECRET", "").strip()
_fallback_secret = hashlib.sha256(
    f"klinik-admin-session\0{ADMIN_USER}\0{ADMIN_PASS}".encode()
).hexdigest()
SECRET = (_configured_secret or _fallback_secret).encode()

# SMS sağlayıcısı henüz bağlanmadığı için hasta girişi geçici olarak sabit test
# koduyla açılır. Gerçek SMS devreye girdiğinde ortam değişkenini "false" yapın:
#   PATIENT_TEST_OTP_ENABLED=false
# UYARI: Açıkken, TCKN ve doğum tarihini bilen herkes bu kodla o hastanın
# kaydına girebilir. Yalnızca test ortamında açık bırakın.
PATIENT_TEST_OTP_ENABLED = os.getenv("PATIENT_TEST_OTP_ENABLED", "false").strip().lower() in {
    "1", "true", "yes", "on",
}
PATIENT_TEST_OTP = "000000"
# COMED test ortamindaki hastalar uydurma TCKN tasiyor; resmi kontrol
# basamagi dogrulamasi varsayilan olarak KAPALI. Gercek hasta verisine
# gecerken PATIENT_TCKN_CHECKSUM=true yapin.
PATIENT_TCKN_CHECKSUM = os.getenv("PATIENT_TCKN_CHECKSUM", "false").strip().lower() in {
    "1", "true", "yes", "on",
}
PATIENT_OTP_TTL_SECONDS = int(os.getenv("PATIENT_OTP_TTL_SECONDS", "300"))
PATIENT_OTP_MAX_ATTEMPTS = int(os.getenv("PATIENT_OTP_MAX_ATTEMPTS", "5"))
_PATIENT_OTP_LOCK = threading.Lock()
_PATIENT_OTP_CHALLENGES: dict[str, dict] = {}


def normalize_tckn(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def valid_tckn(value: str) -> bool:
    """T.C. kimlik numarasının biçimini doğrula.

    Biçim kontrolü (11 hane, sıfırla başlamaz) her zaman uygulanır. Resmi
    kontrol basamağı doğrulaması ise yalnızca PATIENT_TCKN_CHECKSUM=true iken
    çalışır ve VARSAYILAN OLARAK KAPALIDIR.

    Sebebi: COMED test ortamındaki hastalar uydurma numaralar taşıyor
    (ör. 12345678912) ve bunlar resmi algoritmayı geçmiyor. Girişin asıl
    güvenliği zaten numaranın kendisi değil, TCKN + doğum tarihi özetinin
    COMED'den eşitlenmiş gerçek bir randevuyla eşleşmesi ve ardından gelen SMS
    doğrulamasıdır; uydurma bir numara hiçbir randevuyla eşleşemez. Gerçek
    hasta verisine geçerken bu değişkeni true yapın.
    """
    digits = normalize_tckn(value)
    if len(digits) != 11 or digits[0] == "0":
        return False
    if not PATIENT_TCKN_CHECKSUM:
        return True
    values = [int(char) for char in digits]
    tenth = ((sum(values[0:9:2]) * 7) - sum(values[1:8:2])) % 10
    eleventh = sum(values[:10]) % 10
    return values[9] == tenth and values[10] == eleventh


def normalize_birth_date(value: str) -> str:
    raw = (value or "").strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("Doğum tarihi geçersiz")


def valid_patient_lookup_number(value: str) -> bool:
    """Hasta girisinde T.C. kimlik VEYA hasta numarasi kabul edilir.

    COMED is listesinde T.C. kimlik numarasi olmadigi icin hastanin yalnizca
    kimlikle eslesmesi doktorun karti acmasina bagli kaliyordu. Hasta
    numarasi is listesinde hazir oldugundan ikinci bir yol aciyoruz.
    """
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 11:
        return valid_tckn(digits)
    # Hasta numarasi COMED'de degisken uzunlukta (ornek: 476644, 1300013).
    return 4 <= len(digits) <= 12


def patient_identity_hash(tckn: str, birth_date: str) -> str:
    normalized = f"{normalize_tckn(tckn)}|{normalize_birth_date(birth_date)}"
    return hmac.new(SECRET, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def patient_number_hash(patient_no: str, birth_date: str) -> str:
    """Hasta numarasi + dogum tarihinden eslesme ozeti uret.

    COMED is listesi satirinda T.C. kimlik numarasi YOK; yalnizca hasta
    numarasi ve dogum tarihi var. Kimlik ancak hasta karti acildiginda -- o da
    her kurulumda degil -- gorulebiliyor. Bu yuzden hastanin randevusu doktor
    karti acana kadar baglanamiyordu.

    Bu ikinci ozet is listesi esitlenir esitlenmez uretilebildigi icin
    eslesme kart acilmadan calisir. Dogum tarihi ham olarak saklanmaz.
    """
    digits = re.sub(r"\D", "", patient_no or "")
    if not digits:
        raise ValueError("Hasta numarasi gecersiz")
    normalized = f"no:{digits}|{normalize_birth_date(birth_date)}"
    return hmac.new(SECRET, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def patient_otp_create(patient_no: str) -> tuple[str, str, int]:
    """Tek kullanımlık OTP üret; düz kodu yalnız SMS göndericisine döndür."""
    challenge_id = secrets.token_urlsafe(24)
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = int(time.time())
    with _PATIENT_OTP_LOCK:
        for key, item in list(_PATIENT_OTP_CHALLENGES.items()):
            if int(item.get("expires_at", 0)) <= now:
                _PATIENT_OTP_CHALLENGES.pop(key, None)
        _PATIENT_OTP_CHALLENGES[challenge_id] = {
            "patient_no": str(patient_no),
            "code_hash": hmac.new(SECRET, code.encode(), hashlib.sha256).hexdigest(),
            "expires_at": now + PATIENT_OTP_TTL_SECONDS,
            "attempts": 0,
            "used": False,
        }
    return challenge_id, code, PATIENT_OTP_TTL_SECONDS


def patient_otp_verify(challenge_id: str, code: str) -> str | None:
    candidate = re.sub(r"\D", "", code or "")
    now = int(time.time())
    with _PATIENT_OTP_LOCK:
        item = _PATIENT_OTP_CHALLENGES.get(challenge_id or "")
        if not item or item["used"] or int(item["expires_at"]) <= now:
            return None
        item["attempts"] += 1
        if item["attempts"] > PATIENT_OTP_MAX_ATTEMPTS:
            return None
        expected = hmac.new(SECRET, candidate.encode(), hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(expected, item["code_hash"])
        if PATIENT_TEST_OTP_ENABLED and secrets.compare_digest(candidate, PATIENT_TEST_OTP):
            valid = True
        if not valid:
            return None
        item["used"] = True
        return str(item["patient_no"])


def _sign(msg: str) -> str:
    return base64.urlsafe_b64encode(
        hmac.new(SECRET, msg.encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")


WEAK_ADMIN_PASSWORDS = {"", "admin", "change-this-password"}


def yonetici_sifresi_zayif() -> bool:
    """Canlı sunucuda (PostgreSQL) varsayılan yönetici şifresi kabul edilmez."""
    return bool(db.DATABASE_URL) and ADMIN_PASS in WEAK_ADMIN_PASSWORDS


def dogrula_giris(user: str, password: str) -> bool:
    if yonetici_sifresi_zayif():
        return False
    key = f"admin:{(user or '').strip().lower()}"
    if giris_kilitli(key):
        return False
    ok = (secrets.compare_digest(user or "", ADMIN_USER)
          and secrets.compare_digest(password or "", ADMIN_PASS))
    if ok:
        giris_basarili(key)
    else:
        giris_hatali(key)
    return ok


def _b64_encode(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")


def _b64_decode(value: str) -> str:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode()


def token_uret(user: str, role: str = "admin", remember: bool = False) -> str:
    """Web oturum jetonu uret.

    remember=True ise jeton REMEMBER_MAX_AGE kadar yasar. Doktor her gun
    yeniden giris yapmak zorunda kalmasin diye giris ekranindaki "Beni
    hatirla" secenegi bunu kullanir.
    """
    if role not in {"doctor", "admin", "manager"}:
        raise ValueError("Gecersiz kullanici rolu")
    marker = "web3" if remember else "web2"
    msg = f"{marker}|{_b64_encode(user)}|{role}|{int(time.time())}"
    token = f"{base64.urlsafe_b64encode(msg.encode()).decode().rstrip('=')}.{_sign(msg)}"
    if role in {"doctor", "manager"}:
        _web_oturum_yaz(token, role, user, int(time.time()))
    return token


def _web_oturum_anahtari(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:40]


def _web_oturum_yaz(token: str, role: str, user: str, seen: int) -> None:
    try:
        db.web_session_touch(_web_oturum_anahtari(token), role, user, seen,
                             int(time.time()) - 3600)
    except Exception:  # noqa: BLE001
        logger.exception("Web oturumu yazılamadı: %s", user)


def web_oturum_tazele(token: str, closing: bool = False) -> dict | None:
    """Açık panel sekmesi oturumu canlı tutar. closing: sekme kapanıyor; oturum
    WEB_CLOSE_GRACE saniye sonra düşer (başka açık sekme yeniden canlandırmazsa)."""
    info = token_bilgisi(token)
    if not info or info["role"] not in {"doctor", "manager"}:
        return None
    now = int(time.time())
    _web_oturum_yaz(token, info["role"], info["user"],
                    now - WEB_IDLE_SECONDS + WEB_CLOSE_GRACE if closing else now)
    return info


def web_oturum_kapat(user: str, role: str) -> None:
    try:
        db.web_session_forget(user, role)
    except Exception:  # noqa: BLE001
        logger.exception("Web oturumu silinemedi: %s", user)


def token_bilgisi(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    try:
        pad = "=" * (-len(body) % 4)
        msg = base64.urlsafe_b64decode(body + pad).decode()
    except Exception:
        return None
    if not hmac.compare_digest(_sign(msg), sig):
        return None
    try:
        # Yalnız web2/web3 biçimi kabul edilir. Eskiden bilinmeyen biçim "v2.8
        # yönetici çerezi" sayılıyordu; aynı anahtarla imzalı mobil Bearer
        # token'ı (api2|…) çerez yapan herkes yönetici oluyordu.
        remember = msg.startswith("web3|")
        if not (msg.startswith("web2|") or remember):
            return None
        marker, encoded_user, role, ts = msg.split("|", 3)
        if marker not in {"web2", "web3"} or role not in {"doctor", "admin", "manager"}:
            return None
        user = _b64_decode(encoded_user)
        if role == "admin" and not secrets.compare_digest(user, ADMIN_USER):
            return None
        if (time.time() - int(ts)) >= (REMEMBER_MAX_AGE if remember else MAX_AGE):
            return None
        if role == "doctor" and not _doktor_tokeni_gecerli(user, int(ts)):
            return None
        if role == "manager" and not _yonetici_tokeni_gecerli(user, int(ts)):
            return None
        if role in {"doctor", "manager"}:
            seen = db.web_session_seen(_web_oturum_anahtari(token))
            if seen is None or time.time() - seen > WEB_IDLE_SECONDS:
                return None
        return {"user": user, "role": role, "display_name": kullanici_adi(user, role)}
    except Exception:
        return None


def token_gecerli(token: str) -> bool:
    return token_bilgisi(token) is not None


def api_girisi(user: str, password: str, ip: str = "") -> tuple[str | None, str | None]:
    """Kullanıcıyı doğrula: (rol, hata mesajı). Hatalı şifre sayacı bir kez artar."""
    if secrets.compare_digest(user or "", ADMIN_USER):
        return None, "Kullanıcı adı veya şifre hatalı."
    account, problem = doktor_girisi(user, password, ip)
    if account:
        return "doctor", None
    legacy_patient_login = os.getenv("PATIENT_LEGACY_LOGIN_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on",
    }
    patient = hasta_bilgisi(user) if legacy_patient_login else None
    if patient and secrets.compare_digest(password or "", patient["password"]):
        return "patient", None
    return None, problem


def api_giris_rolu(user: str, password: str) -> str | None:
    """Mobil API kullanıcısını doğrula ve yetki rolünü döndür."""
    return api_girisi(user, password)[0]


def patient_user(patient_no: str, hospital_id: int | None) -> str:
    """Hasta oturum adı. Hasta numarası her hastanenin COMED'inde 1'den başlar;
    oturum hastaneye bağlanır ki iki hastanenin aynı numaralı hastası
    birbirinin randevusunu ve kaydını görmesin."""
    patient_no = str(patient_no or "").strip()
    return f"{patient_no}@h{int(hospital_id)}" if hospital_id else patient_no


def patient_scope(user: str) -> tuple[str, int]:
    """patient_user'ın tersi: (hasta numarası, hastane; 0 = hastanesiz)."""
    patient_no, _, hospital = str(user or "").partition("@h")
    return (patient_no, int(hospital)) if hospital.isdigit() else (str(user or ""), 0)


def api_token_uret(user: str, role: str) -> str:
    """Mobil istemciler için süreli ve imzalı Bearer token üret."""
    if role not in {"doctor", "patient", "admin"}:
        raise ValueError("Geçersiz kullanıcı rolü")
    # Kullanıcı adları COMED tarafında `|tracer` içerebildiği için
    # kullanıcıyı ayrı bir base64url alanında taşıyoruz.
    msg = f"api2|{_b64_encode(user)}|{role}|{int(time.time())}"
    body = base64.urlsafe_b64encode(msg.encode()).decode().rstrip("=")
    return f"{body}.{_sign(msg)}"


def api_token_bilgisi(token: str) -> dict | None:
    """Geçerli Bearer token içindeki kullanıcı ve rol bilgisini döndür."""
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    try:
        pad = "=" * (-len(body) % 4)
        msg = base64.urlsafe_b64decode(body + pad).decode()
    except Exception:
        return None
    if not hmac.compare_digest(_sign(msg), sig):
        return None
    try:
        marker, user_field, role, ts = msg.split("|", 3)
        if marker == "api2":
            user = _b64_decode(user_field)
        elif marker == "api":
            user = user_field
        else:
            return None
        if role not in {"doctor", "patient", "admin"}:
            return None
        if (time.time() - int(ts)) >= MOBILE_API_MAX_AGE:
            return None
        if role == "doctor" and not _doktor_tokeni_gecerli(user, int(ts)):
            return None
        result = {
            "user": user,
            "role": role,
            "display_name": kullanici_adi(user, role),
        }
        if role == "patient":
            account = hasta_bilgisi(user)
            if account:  # eski demo hasta hesapları: hastane sınırı yok
                result["patient_no"] = account.get("patient_no", user)
                result["hospital_id"] = None
            else:
                result["patient_no"], result["hospital_id"] = patient_scope(user)
        return result
    except Exception:
        return None
