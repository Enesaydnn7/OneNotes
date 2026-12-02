# -*- coding: utf-8 -*-
"""
Kurumsal giriş: hastanenin kendi kullanıcı dizini (LDAP / Active Directory).

Hastane Yönetim Merkezi'nde "kurumsal giriş" seçilmişse doktor kurum e-postasını
yazar, hastanedeki bilgisayar (Windows) şifresiyle girer. Hesap bizde e-postayla
durur; dizine hangi adla sorulacağını hastanenin "kullanıcı biçimi" belirler:
"{email}" (AD'de giriş adı e-postaysa), "HASTANE\\{user}", "{user}@hastane.local"
ya da "uid={user},ou=people,dc=hastane,dc=local" ({user} e-postanın @ öncesi).
Şifre bizde hiç saklanmaz; yalnız giriş anında, şifreli bağlantıyla (LDAPS ya da StartTLS) hastanenin
dizinine sorulur. Sertifika her zaman doğrulanır; şifre düz bağlantıdan asla
gitmez.

Dizinde olmak tek başına OneNotes'a girmeye yetmez: hesabı açmak, kapatmak
ve hastaneye bağlamak yine bizde ve hastane yöneticisindedir.
"""
import ipaddress
import os
import re
import socket
import ssl

import ldap3
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

TIMEOUT_SECONDS = 6
# Yalnız LDAP portları; iç ağ / loopback adresleri yasak (Yönetim Merkezi'nden
# sunucumuzun iç ağı taranamasın). Test ortamındaki deneme dizini iç ağda olduğu
# için orada LDAP_ALLOW_PRIVATE=true.
LDAP_PORTS = {389, 636, 3268, 3269}
MAX_SERVERS = 4
# Dizin kullanıcı adı: harf, rakam, nokta, alt çizgi, tire (AD sAMAccountName).
USER_RE = re.compile(r"^[a-z0-9._-]{2,64}$")
# Kurum e-postası: @ öncesi dizin adı kuralına uyar; DN ve filtreye girecek her
# karakter bu iki kuralla sınırlı (enjeksiyon olmaz).
EMAIL_RE = re.compile(r"^([a-z0-9._-]{2,64})@([a-z0-9-]+(?:\.[a-z0-9-]+)+)$")
_URL_RE = re.compile(r"^(ldaps?)://([a-z0-9.-]+)(?::(\d{1,5}))?/?$", re.IGNORECASE)
_INVALID_CREDENTIALS = 49
_BIND_REJECTED = {_INVALID_CREDENTIALS, 34, 32}


class DizinHatasi(Exception):
    """Dizine ulaşılamadı ya da ayar hatalı (doktorun şifresinden bağımsız)."""


# Bağlantı hatalarının bilgi işlemin anlayacağı karşılığı: ne oldu, ne yapılmalı.
_ACIKLAMALAR = (
    ("certificate has expired", "Sunucunun sertifikasının süresi dolmuş. Bilgi işlem LDAPS sertifikasını yenilemeli."),
    ("hostname mismatch", "Sertifikadaki sunucu adı LDAP adresiyle uyuşmuyor. Adreste sertifikadaki adı kullanın."),
    ("doesn't match", "Sertifikadaki sunucu adı LDAP adresiyle uyuşmuyor. Adreste sertifikadaki adı kullanın."),
    ("self-signed", "Sertifika tanınmıyor (kendinden imzalı). Hastanenin kök sertifikasını (PEM) yapıştırın."),
    ("unable to get local issuer", "Sertifika tanınmıyor. Hastanenin kök sertifikasını (PEM) yapıştırın."),
    ("certificate verify failed", "Sertifika doğrulanamadı. Hastanenin kök sertifikasını (PEM) kontrol edin."),
    ("timed out", "Sunucu yanıt vermedi. Güvenlik duvarında 213.250.146.158 → TCP 636 izni açık mı?"),
    ("timeout", "Sunucu yanıt vermedi. Güvenlik duvarında 213.250.146.158 → TCP 636 izni açık mı?"),
    ("refused", "Sunucu bağlantıyı reddetti. Adres ve port (636) doğru mu, LDAPS açık mı?"),
    ("name or service not known", "Sunucu adı bulunamadı. Dışarıdan çözülebilen bir ad ya da IP yazın."),
    ("getaddrinfo", "Sunucu adı bulunamadı. Dışarıdan çözülebilen bir ad ya da IP yazın."),
    ("unreachable", "Sunucuya ağ yolu yok. Hastanenin dış IP'si ve yönlendirmesi doğru mu?"),
)


def acikla(exc: Exception) -> str:
    """Teknik bağlantı hatasını Türkçe ve kısa yaz (teknik ayrıntı parantezde)."""
    text = str(exc)
    low = text.lower()
    for key, meaning in _ACIKLAMALAR:
        if key in low:
            return f"{meaning} ({text[:160]})"
    return text[:300]


def ayar(hospital: dict | None) -> dict | None:
    """Hastanenin kurumsal giriş ayarı; kurumsal giriş kapalı ya da eksikse None."""
    if not hospital or (hospital.get("login_mode") or "password") != "ldap":
        return None
    url = str(hospital.get("ldap_url") or "").strip()
    user_format = str(hospital.get("ldap_user_format") or "").strip()
    if not url or not bicim_gecerli(user_format):
        return None
    return {
        "url": url,
        "user_format": user_format,
        "base_dn": str(hospital.get("ldap_base_dn") or "").strip(),
        "group": str(hospital.get("ldap_group") or "").strip(),
        "ca_pem": str(hospital.get("ldap_ca_pem") or "").strip(),
        "tls_name": str(hospital.get("ldap_tls_name") or "").strip().lower(),
    }


def adresler(value: str) -> list[str]:
    """'ldaps://dc01:636 ldaps://dc02:636' -> sırayla denenecek sunucular (en çok 4)."""
    return [part for part in re.split(r"[\s,;]+", (value or "").strip()) if part]


def bicim_gecerli(user_format: str) -> bool:
    return ("{user}" in user_format) != ("{email}" in user_format)


def bind_adi(settings: dict, email: str) -> str | None:
    """Kurum e-postası -> dizine sorulacak ad (kullanıcı biçimine göre); geçersizse None."""
    match = EMAIL_RE.match((email or "").strip().lower())
    if not match:
        return None
    return settings["user_format"].replace("{email}", match.group(0)).replace("{user}", match.group(1))


def alan_adi(user_format: str) -> str:
    """'{user}@mlpcare.com' -> 'mlpcare.com', 'MLPCARE\\{user}' -> 'mlpcare'."""
    user_format = (user_format or "").strip()
    if user_format.startswith("{user}@"):
        return user_format[len("{user}@"):].lower()
    if user_format.endswith("\\{user}"):
        return user_format[: -len("\\{user}")].lower()
    return ""


def adres_gecerli(url: str) -> bool:
    """Bir ya da birden çok (boşlukla ayrılmış) LDAP adresi; yalnız LDAP portları."""
    urls = adresler(url)
    if not urls or len(urls) > MAX_SERVERS:
        return False
    for item in urls:
        match = _URL_RE.match(item)
        if not match:
            return False
        port = int(match.group(3) or (636 if match.group(1).lower() == "ldaps" else 389))
        if port not in LDAP_PORTS:
            return False
    return True


def _ic_ag(host: str, port: int) -> bool:
    """Ad ya da IP iç ağa / sunucunun kendisine mi çıkıyor?"""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        return False  # çözülemeyen ad: bağlantı zaten "bulunamadı" der
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (address.is_private or address.is_loopback or address.is_link_local
                or address.is_reserved or address.is_multicast or address.is_unspecified):
            return True
    return False


def _server(settings: dict, url: str):
    match = _URL_RE.match(url)
    if not match or not adres_gecerli(url):
        raise DizinHatasi("LDAP adresi ldaps://sunucu:636 biçiminde olmalı (yalnız LDAP portları)")
    secure = match.group(1).lower() == "ldaps"
    port = int(match.group(3) or (636 if secure else 389))
    if (os.getenv("LDAP_ALLOW_PRIVATE", "false").strip().lower() not in {"1", "true", "yes", "on"}
            and _ic_ag(match.group(2), port)):
        raise DizinHatasi("Bu adres iç ağa çıkıyor; hastanenin dışarıdan erişilen adresini yazın.")
    tls = ldap3.Tls(
        validate=ssl.CERT_REQUIRED,
        version=ssl.PROTOCOL_TLS_CLIENT,
        ca_certs_data=settings["ca_pem"] or None,
        # IP ile bağlanılıp sertifikada iç ad (dc01.hastane.local) yazıyorsa o ad da kabul edilir.
        valid_names=[settings["tls_name"]] if settings.get("tls_name") else None,
    )
    server = ldap3.Server(match.group(2), port=port, use_ssl=secure, tls=tls,
                          get_info=ldap3.NONE, connect_timeout=TIMEOUT_SECONDS)
    return server, secure


def _open(settings: dict, user: str | None = None, password: str | None = None):
    """Şifreli bağlantı aç (LDAPS ya da StartTLS); bağlanmadan önce şifre gitmez.

    Birden çok etki alanı denetleyicisi (DC) yazılmışsa sırayla denenir: biri
    kapalıysa giriş öbüründen sürer. Şifre yalnız bağlanılan sunucuya gider."""
    problem = None
    for url in adresler(settings["url"]):
        try:
            server, secure = _server(settings, url)
            conn = ldap3.Connection(server, user=user, password=password,
                                    authentication=ldap3.SIMPLE if user else ldap3.ANONYMOUS,
                                    receive_timeout=TIMEOUT_SECONDS, read_only=True,
                                    raise_exceptions=False)
            conn.open()
            if not secure and not conn.start_tls():
                raise DizinHatasi("Dizin sunucusu StartTLS'i kabul etmedi")
            return conn
        except LDAPException as exc:
            problem = DizinHatasi(acikla(exc))
        except DizinHatasi as exc:
            problem = exc
    raise problem or DizinHatasi("LDAP adresi yok")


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


def dogrula(settings: dict, email: str, password: str) -> dict:
    """Kurum e-postası ve şifreyi hastanenin dizinine sor.

    {"ok": True, "display_name", "mail", "groups"} ya da {"ok": False, "reason":
    "credentials" | "group" | "unreadable"} döndürür. Dizine ulaşılamazsa DizinHatasi.
    """
    email = (email or "").strip().lower()
    bind = bind_adi(settings, email)
    # Boş şifre LDAP'ta "anonim giriş" sayılır ve BAŞARILI döner; asla gönderme.
    if not bind or not password:
        return {"ok": False, "reason": "credentials"}
    user = email.partition("@")[0]
    conn = _open(settings, bind, password)
    try:
        try:
            bound = conn.bind()
        except LDAPException as exc:
            raise DizinHatasi(f"Dizin girişi yapılamadı: {exc}") from exc
        if not bound:
            # 49: yanlış şifre / ad; 34: bu biçimde ad geçersiz (OpenLDAP e-postayı DN
            # saymaz); 32: böyle kişi yok. Üçü de "bu ad + şifre tutmadı" demektir.
            if (conn.result or {}).get("result") in _BIND_REJECTED:
                return {"ok": False, "reason": "credentials"}
            raise DizinHatasi(f"Dizin girişi reddedildi: {(conn.result or {}).get('description')}")
        info = {"ok": True, "display_name": "", "mail": "", "groups": []}
        if settings["base_dn"]:
            entry = _kendi_kaydi(conn, settings["base_dn"], email, bind, user)
            values = entry.entry_attributes_as_dict if entry is not None else {}
            if entry is None and settings["group"]:
                # Kişi doğrulandı ama kaydı (grubu) okunamadı: kapı kapalı kalır.
                return {"ok": False, "reason": "unreadable"}
            first = lambda key: str((values.get(key) or [""])[0] or "")  # noqa: E731
            info["display_name"] = first("displayName") or first("cn")
            info["mail"] = first("mail")
            member_of = [str(dn) for dn in values.get("memberOf") or []]
            info["groups"] = [dn.split(",", 1)[0].partition("=")[2] for dn in member_of][:30]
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


_ATTRS = ["displayName", "cn", "mail", "memberOf"]


def _kendi_kaydi(conn, base_dn: str, email: str, bind: str, user: str):
    """Giriş yapan kişinin dizin kaydı (ad, e-posta, gruplar); bulunamazsa None.

    Active Directory'de doğrulanmış her kullanıcı dizinde arama yapabilir. Sıkı
    izinli dizinlerde (çoğu OpenLDAP) kişi yalnız KENDİ kaydını doğrudan okuyabilir;
    arama "yok" döner. O zaman kaydı kendi adından (DN) okuruz."""
    value = escape_filter_chars(user)
    conn.search(
        base_dn,
        f"(|(mail={escape_filter_chars(email)})(userPrincipalName={escape_filter_chars(bind)})"
        f"(sAMAccountName={value})(uid={value}))",
        attributes=_ATTRS, size_limit=2,
    )
    if conn.entries:
        return conn.entries[0]
    dn = bind if "=" in bind and "," in bind else ""
    if not dn:
        try:
            who = str(conn.extend.standard.who_am_i() or "")
        except LDAPException:
            who = ""
        dn = who[3:] if who.lower().startswith("dn:") else ""
    if dn:
        conn.search(dn, "(objectClass=*)", search_scope=ldap3.BASE, attributes=_ATTRS)
        if conn.entries:
            return conn.entries[0]
    return None


def _kok(conn) -> str:
    """RootDSE (şifresiz, herkese açık "ben hangi dizinim" kaydı) -> arama kökü (Base DN)."""
    try:
        conn.search("", "(objectClass=*)", search_scope=ldap3.BASE,
                    attributes=["defaultNamingContext", "namingContexts"])
    except LDAPException:
        return ""
    if not conn.entries:
        return ""
    values = conn.entries[0].entry_attributes_as_dict
    for value in (values.get("defaultNamingContext") or []) + (values.get("namingContexts") or []):
        value = str(value or "").strip()
        if value.lower().startswith("dc="):
            return value
    return ""


def kesif(settings: dict) -> dict:
    """'Bağlantıyı dene': şifreli bağlan, sertifikayı doğrula, arama kökünü dizinden oku.

    Kimseyle giriş yapmaz; kimsenin bilgisi okunmaz (RootDSE yalnız dizinin adıdır)."""
    conn = _open(settings)
    try:
        return {"message": f"{conn.server.host}:{conn.server.port} adresine şifreli (TLS) bağlantı kuruldu, "
                           "sertifika doğrulandı.",
                "base_dn": _kok(conn)}
    finally:
        try:
            conn.unbind()
        except LDAPException:
            pass


def bicim_adaylari(base_dn: str) -> list[str]:
    """Kullanıcı biçimi bilinmiyorsa sırayla denenecekler (AD'de en yaygından başlayarak)."""
    parts = [p.strip().split("=", 1)[1] for p in (base_dn or "").split(",")
             if p.strip().lower().startswith("dc=") and "=" in p]
    dns = ".".join(parts)
    candidates = ["{email}"]
    if dns:
        candidates += ["{user}@" + dns, parts[0].upper() + "\\{user}"]
    if base_dn:
        candidates += [f"uid={{user}},ou=people,{base_dn}", f"uid={{user}},ou=users,{base_dn}",
                       f"cn={{user}},cn=users,{base_dn}"]
    return candidates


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
