# -*- coding: utf-8 -*-
"""
Kurumsal giriş: hastanenin kendi kullanıcı dizini (LDAP / Active Directory).

Hastane Yönetim Merkezi'nde "kurumsal giriş" seçilmişse doktor, hastanedeki
bilgisayar kullanıcı adı ve şifresiyle girer. Şifre bizde hiç saklanmaz;
yalnız giriş anında, şifreli bağlantıyla (LDAPS ya da StartTLS) hastanenin
dizinine sorulur. Sertifika her zaman doğrulanır; şifre düz bağlantıdan asla
gitmez.

Dizinde olmak tek başına OneNotes'a girmeye yetmez: hesabı açmak, kapatmak
ve hastaneye bağlamak yine bizde ve hastane yöneticisindedir.
"""
import re
import ssl

import ldap3
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

TIMEOUT_SECONDS = 6
# Dizin kullanıcı adı: harf, rakam, nokta, alt çizgi, tire (AD sAMAccountName).
USER_RE = re.compile(r"^[a-z0-9._-]{2,64}$")
_URL_RE = re.compile(r"^(ldaps?)://([a-z0-9.-]+)(?::(\d{1,5}))?/?$", re.IGNORECASE)
_INVALID_CREDENTIALS = 49


class DizinHatasi(Exception):
    """Dizine ulaşılamadı ya da ayar hatalı (doktorun şifresinden bağımsız)."""


def ayar(hospital: dict | None) -> dict | None:
    """Hastanenin kurumsal giriş ayarı; kurumsal giriş kapalı ya da eksikse None."""
    if not hospital or (hospital.get("login_mode") or "password") != "ldap":
        return None
    url = str(hospital.get("ldap_url") or "").strip()
    user_format = str(hospital.get("ldap_user_format") or "").strip()
    if not url or "{user}" not in user_format:
        return None
    return {
        "url": url,
        "user_format": user_format,
        "base_dn": str(hospital.get("ldap_base_dn") or "").strip(),
        "group": str(hospital.get("ldap_group") or "").strip(),
        "ca_pem": str(hospital.get("ldap_ca_pem") or "").strip(),
    }


def alan_adi(user_format: str) -> str:
    """'{user}@mlpcare.com' -> 'mlpcare.com', 'MLPCARE\\{user}' -> 'mlpcare'."""
    user_format = (user_format or "").strip()
    if user_format.startswith("{user}@"):
        return user_format[len("{user}@"):].lower()
    if user_format.endswith("\\{user}"):
        return user_format[: -len("\\{user}")].lower()
    return ""


def adres_gecerli(url: str) -> bool:
    return bool(_URL_RE.match((url or "").strip()))


def _server(settings: dict):
    match = _URL_RE.match(settings["url"])
    if not match:
        raise DizinHatasi("LDAP adresi ldaps://sunucu:636 biçiminde olmalı")
    secure = match.group(1).lower() == "ldaps"
    port = int(match.group(3) or (636 if secure else 389))
    tls = ldap3.Tls(
        validate=ssl.CERT_REQUIRED,
        version=ssl.PROTOCOL_TLS_CLIENT,
        ca_certs_data=settings["ca_pem"] or None,
    )
    server = ldap3.Server(match.group(2), port=port, use_ssl=secure, tls=tls,
                          get_info=ldap3.NONE, connect_timeout=TIMEOUT_SECONDS)
    return server, secure


def _open(settings: dict, user: str | None = None, password: str | None = None):
    """Şifreli bağlantı aç (LDAPS ya da StartTLS); bağlanmadan önce şifre gitmez."""
    server, secure = _server(settings)
    conn = ldap3.Connection(server, user=user, password=password,
                            authentication=ldap3.SIMPLE if user else ldap3.ANONYMOUS,
                            receive_timeout=TIMEOUT_SECONDS, read_only=True,
                            raise_exceptions=False)
    try:
        conn.open()
        if not secure and not conn.start_tls():
            raise DizinHatasi("Dizin sunucusu StartTLS'i kabul etmedi")
    except LDAPException as exc:
        raise DizinHatasi(f"Dizin sunucusuna bağlanılamadı: {exc}") from exc
    return conn


def _in_group(member_of: list[str], group: str) -> bool:
    wanted = group.strip().casefold()
    for dn in member_of:
        dn = str(dn).strip()
        if dn.casefold() == wanted:
            return True
        first = dn.split(",", 1)[0]
        if first.casefold() == f"cn={wanted}":
            return True
    return False


def dogrula(settings: dict, user: str, password: str) -> dict:
    """Kullanıcı adı ve şifreyi hastanenin dizinine sor.

    {"ok": True, "display_name", "mail"} ya da {"ok": False, "reason":
    "credentials" | "group"} döndürür. Dizine ulaşılamazsa DizinHatasi.
    """
    user = (user or "").strip().lower()
    # Boş şifre LDAP'ta "anonim giriş" sayılır ve BAŞARILI döner; asla gönderme.
    if not USER_RE.match(user) or not password:
        return {"ok": False, "reason": "credentials"}
    conn = _open(settings, settings["user_format"].replace("{user}", user), password)
    try:
        try:
            bound = conn.bind()
        except LDAPException as exc:
            raise DizinHatasi(f"Dizin girişi yapılamadı: {exc}") from exc
        if not bound:
            if (conn.result or {}).get("result") == _INVALID_CREDENTIALS:
                return {"ok": False, "reason": "credentials"}
            raise DizinHatasi(f"Dizin girişi reddedildi: {(conn.result or {}).get('description')}")
        info = {"ok": True, "display_name": "", "mail": ""}
        if settings["base_dn"]:
            value = escape_filter_chars(user)
            conn.search(
                settings["base_dn"],
                f"(|(sAMAccountName={value})(uid={value})"
                f"(userPrincipalName={escape_filter_chars(settings['user_format'].replace('{user}', user))}))",
                attributes=["displayName", "cn", "mail", "memberOf"],
                size_limit=2,
            )
            entry = conn.entries[0] if conn.entries else None
            values = entry.entry_attributes_as_dict if entry is not None else {}
            first = lambda key: str((values.get(key) or [""])[0] or "")  # noqa: E731
            info["display_name"] = first("displayName") or first("cn")
            info["mail"] = first("mail")
            if settings["group"] and not _in_group(values.get("memberOf") or [], settings["group"]):
                return {"ok": False, "reason": "group"}
        elif settings["group"]:
            raise DizinHatasi("Grup kontrolü için arama kökü (Base DN) gerekli")
        return info
    finally:
        try:
            conn.unbind()
        except LDAPException:
            pass


def baglanti_testi(settings: dict) -> str:
    """Yönetim Merkezi'ndeki 'Bağlantıyı dene': sunucuya şifreli bağlanılabiliyor mu?

    Kimseyle giriş yapmaz; yalnız ağ erişimini ve sertifikayı doğrular.
    """
    conn = _open(settings)
    try:
        return f"{conn.server.host}:{conn.server.port} adresine şifreli (TLS) bağlantı kuruldu, sertifika doğrulandı."
    finally:
        try:
            conn.unbind()
        except LDAPException:
            pass
