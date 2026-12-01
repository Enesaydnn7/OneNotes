# -*- coding: utf-8 -*-
"""
Kurum hesabıyla giriş: Microsoft Entra ID (OpenID Connect, yetki kodu + PKCE).

Doktor "Kurum hesabıyla giriş"e basar, hastanesinin Microsoft giriş sayfasında
kendi mail ve şifresiyle (gerekirse telefon onayıyla) girer, OneNotes'a geri
döner. Şifre OneNotes'a hiç gelmez; Microsoft imzalı bir kimlik belgesi
(id_token) gönderir, biz imzayı, alıcıyı, süreyi ve tek kullanımlık nonce'u
doğrularız.

Uygulama kaydı OneNotes'un kendi Microsoft kiracısında, çok kiracılıdır: her
hastanenin bilgi işlemi bir kez "yönetici onayı" verir. Hangi kiracının
(hastanenin) girebileceğini ve kimin hesabı olduğunu yine biz belirleriz
(Yönetim Merkezi'nde hastanenin kiracı kimliği, doktor hesapları).
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx

import config

AUTHORITY = "https://login.microsoftonline.com"
# "organizations": yalnız kurum (iş/okul) hesapları; kişisel Microsoft hesabı giremez.
AUTHORIZE_URL = f"{AUTHORITY}/organizations/oauth2/v2.0/authorize"
TOKEN_URL = f"{AUTHORITY}/organizations/oauth2/v2.0/token"
CALLBACK_PATH = "/auth/microsoft/callback"
CONSENT_PATH = "/auth/microsoft/consent"
STATE_COOKIE = "onenotes_sso"
STATE_MAX_AGE = 600
CLOCK_SKEW = 120
GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
DOMAIN_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", re.IGNORECASE)
# EMSA-PKCS1-v1_5 SHA-256 DigestInfo öneki (RFC 8017 §9.2)
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")
_JWKS_TTL = 3600
_jwks_cache: dict[str, tuple[float, dict]] = {}
_jwks_lock = threading.Lock()


class GirisHatasi(Exception):
    """Doktora gösterilecek, kurum girişi başarısız mesajı."""


def etkin() -> bool:
    return bool(config.MICROSOFT_CLIENT_ID and config.MICROSOFT_CLIENT_SECRET)


def redirect_uri() -> str:
    return f"{config.PUBLIC_BASE_URL}{CALLBACK_PATH}"


def yonetici_onay_adresi(tenant_id: str) -> str:
    """Hastane bilgi işleminin bir kez açacağı Microsoft yönetici onayı bağlantısı."""
    if not (config.MICROSOFT_CLIENT_ID and GUID_RE.match(tenant_id or "")):
        return ""
    query = urlencode({"client_id": config.MICROSOFT_CLIENT_ID,
                       "redirect_uri": f"{config.PUBLIC_BASE_URL}{CONSENT_PATH}"})
    return f"{AUTHORITY}/{tenant_id}/adminconsent?{query}"


# ------------------------------------------------------------ yardımcılar
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(message: str) -> str:
    import auth  # döngüsel içe aktarmayı önle; imza anahtarı oturumlarla aynı
    return auth._sign(f"sso|{message}")


# ------------------------------------------------------------ kiracı (hastane)
def kiraci_bul(value: str) -> str:
    """'mlpcare.com' ya da kiracı kimliği -> kiracı kimliği (GUID)."""
    value = (value or "").strip().lower()
    if GUID_RE.match(value):
        return value
    if not DOMAIN_RE.match(value):
        raise GirisHatasi("Microsoft kurum alan adı (örn. hastane.com) ya da kiracı kimliği girin")
    try:
        response = httpx.get(f"{AUTHORITY}/{value}/v2.0/.well-known/openid-configuration", timeout=8)
    except httpx.HTTPError as exc:
        raise GirisHatasi(f"Microsoft'a ulaşılamadı: {exc}") from exc
    if response.status_code != 200:
        raise GirisHatasi(f"'{value}' için Microsoft kurum hesabı bulunamadı")
    issuer = str(response.json().get("issuer") or "")
    match = re.search(r"/([0-9a-f-]{36})/", issuer)
    if not match or not GUID_RE.match(match.group(1)):
        raise GirisHatasi(f"'{value}' için kiracı kimliği okunamadı")
    return match.group(1).lower()


# Kişisel Microsoft hesaplarının ortak kiracıları: kurum değil. Microsoft gmail.com,
# hotmail.com, yahoo.com gibi kişisel alanlar için 9cd80435-… döndürüyor (25 Kasım 2026 ölçüldü).
CONSUMER_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
CONSUMER_TENANTS = {CONSUMER_TENANT, "9cd80435-793b-4f48-844b-6b3f37d1c1f3"}
_DOMAIN_TTL = 86400
_domain_cache: dict[str, tuple[float, bool]] = {}
_domain_lock = threading.Lock()


def kurumsal_alan_mi(domain: str) -> bool:
    """Bu alan adı Microsoft 365 kullanan bir kurumun mu? (bir gün önbellekli)

    Giriş ekranı, müşterimiz olsun olmasın bütün kurum alan adlarına aynı yanıtı
    verebilsin diye sorulur (bkz. auth.giris_yontemi). Microsoft'a ulaşılamazsa
    "hayır" sayılır; sonuç önbelleğe yazılmaz.
    """
    domain = (domain or "").strip().lower()
    if not DOMAIN_RE.match(domain) or not config.SSO_DOMAIN_PROBE:
        return False
    now = time.time()
    with _domain_lock:
        cached = _domain_cache.get(domain)
        if cached and now - cached[0] < _DOMAIN_TTL:
            return cached[1]
    try:
        tenant = kiraci_bul(domain)
    except GirisHatasi as exc:
        if "ulaşılamadı" in str(exc):
            return False
        tenant = ""
    except Exception:  # noqa: BLE001 - Microsoft yanıtı beklenmedik
        return False
    found = bool(tenant) and tenant not in CONSUMER_TENANTS
    with _domain_lock:
        if len(_domain_cache) > 5000:
            _domain_cache.clear()
        _domain_cache[domain] = (now, found)
    return found


# ------------------------------------------------------------ başlat
APP_REQUEST_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
# Chrome eklentisinin kimlik penceresi (chrome.identity.launchWebAuthFlow) yalnız
# kendi https://<eklenti kimliği>.chromiumapp.org/ adresine dönüşü yakalar.
EXTENSION_REDIRECT_RE = re.compile(r"^https://[a-p]{32}\.chromiumapp\.org/[A-Za-z0-9/_-]{0,64}$")


def extension_redirect_ok(value: str) -> bool:
    if not EXTENSION_REDIRECT_RE.match(value or ""):
        return False
    allowed = config.EXTENSION_IDS
    return not allowed or value[8:40] in allowed


def baslat(next_path: str = "/doctor", login_hint: str = "",
           app: dict | None = None, silent: bool = False) -> tuple[str, str]:
    """(Microsoft giriş adresi, imzalı durum çerezi). Durum, nonce ve PKCE
    doğrulayıcısı çerezde imzalı durur; sunucuda oturum tutmaya gerek yok.

    Mobil uygulama (next="/mobile") doğrulayıcısının özetini verir. Giriş
    bitince sunucu tek kullanımlık kodu yalnız onenotes://giris-tamam bağlantısıyla
    telefondaki uygulamaya verir; uygulama kodu doğrulayıcıyla oturuma çevirir.
    (Eskiden uygulama sonucu sunucudan istek kimliğiyle çekiyordu; girişi
    başlatan saldırgan da çekebildiği için kaldırıldı, güvenlik incelemesi 25 Kasım.)

    Eklenti (next="/extension") dönüş adresini (kendi chromiumapp.org adresi) ve
    doğrulayıcısının özetini verir. Tek kullanımlık kodu sunucu üretir ve yalnız
    o adrese yönlendirerek verir; kod, doğrulayıcı olmadan oturuma çevrilemez.
    silent=True: Microsoft'ta açık oturum varsa hiçbir şey sorulmadan döner
    (prompt=none), yoksa "giriş gerekli" hatasıyla hemen geri gelir."""
    if not etkin():
        raise GirisHatasi("Kurum hesabıyla giriş bu sunucuda açık değil")
    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    if next_path == "/mobile":
        app = app or {}
        if not APP_REQUEST_RE.match(app.get("challenge") or ""):
            raise GirisHatasi("Uygulama giriş isteği eksik. Uygulamadan yeniden deneyin.")
        app = {"challenge": app["challenge"]}
    elif next_path == "/extension":
        app = app or {}
        if not (extension_redirect_ok(app.get("redirect") or "")
                and APP_REQUEST_RE.match(app.get("challenge") or "")):
            raise GirisHatasi("Eklenti giriş isteği geçersiz. Eklentiden yeniden deneyin.")
        app = {"redirect": app["redirect"], "challenge": app["challenge"]}
    else:
        app = None
        # Web girişi yalnız kendi panellerimize döner (açık yönlendirme yok).
        next_path = (next_path if re.fullmatch(r"/(doctor|hastane|panel|admin/yonetim)(/[\w/-]*)?", next_path or "")
                     else "/panel")
    body = _b64url(json.dumps({"s": state, "n": nonce, "v": verifier, "next": next_path,
                               "app": app, "t": int(time.time()),
                               # Giriş denemesi kaydı: Microsoft hata dönerse kim denemişti.
                               "h": (login_hint or "")[:200]}).encode())
    cookie = f"{body}.{_sign(body)}"
    params = {
        "client_id": config.MICROSOFT_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": redirect_uri(),
        "response_mode": "query",
        "scope": "openid profile email",
        "state": state,
        "nonce": nonce,
        "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
        "prompt": "none" if silent else "select_account",
    }
    if login_hint and "@" in login_hint:
        params["login_hint"] = login_hint.strip()[:200]
    return f"{AUTHORIZE_URL}?{urlencode(params)}", cookie


def durum_oku(cookie: str) -> dict | None:
    """Durum çerezini (imzası tutuyorsa) oku; hata dönüşünde akışın türünü
    (ör. eklenti) bilmek için. Geçersiz/eski çerezde None."""
    body, _, signature = (cookie or "").partition(".")
    if not body or not hmac.compare_digest(_sign(body), signature):
        return None
    try:
        data = json.loads(_b64url_decode(body))
    except ValueError:
        return None
    if time.time() - int(data.get("t", 0)) > STATE_MAX_AGE:
        return None
    return data


def _read_state(cookie: str, state: str) -> dict:
    body, _, signature = (cookie or "").partition(".")
    if not body or not hmac.compare_digest(_sign(body), signature):
        raise GirisHatasi("Giriş oturumu bulunamadı. Lütfen yeniden deneyin.")
    data = json.loads(_b64url_decode(body))
    if time.time() - int(data.get("t", 0)) > STATE_MAX_AGE:
        raise GirisHatasi("Giriş süresi doldu. Lütfen yeniden deneyin.")
    if not state or not hmac.compare_digest(str(data.get("s")), state):
        raise GirisHatasi("Giriş doğrulanamadı (durum uyuşmadı). Lütfen yeniden deneyin.")
    return data


# ------------------------------------------------------------ imza doğrulama
def _rsa_verify(n: int, e: int, signing_input: bytes, signature: bytes) -> bool:
    """RS256 (RSASSA-PKCS1-v1_5 + SHA-256) imza doğrulaması, ek kütüphanesiz."""
    k = (n.bit_length() + 7) // 8
    if len(signature) != k or k < 256:
        return False
    decoded = pow(int.from_bytes(signature, "big"), e, n).to_bytes(k, "big")
    digest_info = _SHA256_PREFIX + hashlib.sha256(signing_input).digest()
    expected = b"\x00\x01" + b"\xff" * (k - len(digest_info) - 3) + b"\x00" + digest_info
    return hmac.compare_digest(decoded, expected)


def _jwks(tenant_id: str, force: bool = False) -> dict:
    with _jwks_lock:
        cached = _jwks_cache.get(tenant_id)
        if cached and not force and time.time() - cached[0] < _JWKS_TTL:
            return cached[1]
    response = httpx.get(f"{AUTHORITY}/{tenant_id}/discovery/v2.0/keys", timeout=8)
    response.raise_for_status()
    keys = {key["kid"]: key for key in response.json().get("keys", []) if key.get("kid")}
    with _jwks_lock:
        _jwks_cache[tenant_id] = (time.time(), keys)
    return keys


def _verify_signature(token: str, tenant_id: str) -> None:
    header_b64, payload_b64, signature_b64 = token.split(".")
    header = json.loads(_b64url_decode(header_b64))
    if header.get("alg") != "RS256" or not header.get("kid"):
        raise GirisHatasi("Microsoft kimlik belgesi beklenmeyen biçimde")
    key = _jwks(tenant_id).get(header["kid"]) or _jwks(tenant_id, force=True).get(header["kid"])
    if not key or key.get("kty") != "RSA":
        raise GirisHatasi("Microsoft imza anahtarı bulunamadı")
    n = int.from_bytes(_b64url_decode(key["n"]), "big")
    e = int.from_bytes(_b64url_decode(key["e"]), "big")
    if not _rsa_verify(n, e, f"{header_b64}.{payload_b64}".encode(), _b64url_decode(signature_b64)):
        raise GirisHatasi("Microsoft kimlik belgesinin imzası doğrulanamadı")


def _claims(token: str) -> dict:
    try:
        return json.loads(_b64url_decode(token.split(".")[1]))
    except (IndexError, ValueError) as exc:
        raise GirisHatasi("Microsoft kimlik belgesi okunamadı") from exc


def kimlik_dogrula(id_token: str, nonce: str) -> dict:
    """id_token'ı doğrula; doğrulanmış talepleri (claims) döndür."""
    claims = _claims(id_token)
    tenant_id = str(claims.get("tid") or "").lower()
    if not GUID_RE.match(tenant_id):
        raise GirisHatasi("Kurum hesabı bilgisi eksik")
    _verify_signature(id_token, tenant_id)
    now = time.time()
    if claims.get("aud") != config.MICROSOFT_CLIENT_ID:
        raise GirisHatasi("Kimlik belgesi OneNotes için verilmemiş")
    if str(claims.get("iss") or "").lower() != f"{AUTHORITY}/{tenant_id}/v2.0":
        raise GirisHatasi("Kimlik belgesini veren kurum doğrulanamadı")
    if float(claims.get("exp") or 0) < now - CLOCK_SKEW or float(claims.get("nbf") or 0) > now + CLOCK_SKEW:
        raise GirisHatasi("Kimlik belgesinin süresi geçmiş")
    if not nonce or not hmac.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise GirisHatasi("Kimlik belgesi bu girişe ait değil")
    if not claims.get("oid"):
        raise GirisHatasi("Kurum hesabı kimliği eksik")
    return claims


# ------------------------------------------------------------ geri dönüş
def tamamla(code: str, state: str, cookie: str) -> tuple[dict, dict]:
    """Microsoft'tan dönen kodu kimliğe çevir: (doğrulanmış talepler, giriş durumu).

    Durumda "next" (sonraki sayfa) ve mobil girişte "app" (istek kimliği) var."""
    data = _read_state(cookie, state)
    if not code:
        raise GirisHatasi("Microsoft giriş kodu gelmedi")
    try:
        response = httpx.post(TOKEN_URL, timeout=12, data={
            "client_id": config.MICROSOFT_CLIENT_ID,
            "client_secret": config.MICROSOFT_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri(),
            "code_verifier": data["v"],
            "scope": "openid profile email",
        })
    except httpx.HTTPError as exc:
        raise GirisHatasi("Microsoft'a ulaşılamadı. Biraz sonra tekrar deneyin.") from exc
    payload = response.json() if response.content else {}
    if response.status_code != 200 or not payload.get("id_token"):
        raise GirisHatasi(hata_mesaji(payload.get("error"), payload.get("error_description")))
    return kimlik_dogrula(payload["id_token"], data["n"]), data


def hata_mesaji(error: str | None, description: str | None = None) -> str:
    """Microsoft hata kodunu doktorun anlayacağı cümleye çevir."""
    text = f"{error or ''} {description or ''}"
    if "AADSTS65001" in text or "consent" in text.lower():
        return ("Kurumunuzun bilgi işleminin OneNotes'a bir kez 'yönetici onayı' vermesi gerekiyor. "
                "Hastane yöneticinize iletin.")
    if "AADSTS50105" in text:
        return "Kurum hesabınıza OneNotes erişimi verilmemiş. Bilgi işleminize başvurun."
    if error in {"interaction_required", "login_required", "account_selection_required"}:
        return "Microsoft'ta açık oturum yok; bir kez Microsoft hesabınızla girin."
    if error == "access_denied":
        return "Giriş iptal edildi."
    return "Kurum hesabıyla giriş tamamlanamadı. Lütfen yeniden deneyin."
