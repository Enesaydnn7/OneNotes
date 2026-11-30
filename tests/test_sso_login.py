"""Kurum hesabıyla giriş (Microsoft Entra ID): şifre bize gelmez, hesap kontrolü bizde.

Gerçek Microsoft yerine aynı biçimde imzalayan sahte bir Microsoft kullanılır:
RSA anahtarı testte üretilir, kimlik belgesi (id_token) RS256 ile imzalanır.
"""
import base64
import hashlib
import re
import json
import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import auth
import config
import db
import main
import sso

H = {"X-OneNotes-Console": "1"}
TENANT = "89f96904-e340-4784-8463-e6254692d040"
OTHER_TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT_ID = "0b1c2d3e-0000-4000-8000-000000000001"


# ------------------------------------------------------------ test RSA anahtarı
def _is_prime(n: int, rng: random.Random) -> bool:
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(24):
        x = pow(rng.randrange(2, n - 2), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits: int, rng: random.Random) -> int:
    while True:
        candidate = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if _is_prime(candidate, rng):
            return candidate


def _keypair():
    rng = random.Random(20261113)
    e = 65537
    while True:
        p, q = _prime(1024, rng), _prime(1024, rng)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e:
            return p * q, e, pow(e, -1, phi)


N, E, D = _keypair()


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def sign(claims: dict, kid: str = "k1", d: int = D) -> str:
    header = b64(json.dumps({"alg": "RS256", "kid": kid, "typ": "JWT"}).encode())
    payload = b64(json.dumps(claims).encode())
    k = (N.bit_length() + 7) // 8
    digest = sso._SHA256_PREFIX + hashlib.sha256(f"{header}.{payload}".encode()).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(digest) - 3) + b"\x00" + digest
    signature = pow(int.from_bytes(em, "big"), d, N).to_bytes(k, "big")
    return f"{header}.{payload}.{b64(signature)}"


JWKS = {"keys": [{"kty": "RSA", "kid": "k1", "n": b64(N.to_bytes(256, "big")), "e": b64(E.to_bytes(3, "big"))}]}


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = json.dumps(self._payload).encode()

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeMicrosoft:
    """login.microsoftonline.com'un yerine: anahtarlar, kiracı keşfi, kod -> belge."""

    def __init__(self):
        self.claims = {}
        self.posted = []
        self.token_override = None

    def get(self, url, timeout=None):
        if url.endswith("/discovery/v2.0/keys"):
            return FakeResponse(200, JWKS)
        if url.endswith("/.well-known/openid-configuration"):
            domain = url.split("/")[3]
            if domain == "mlpcare.com":
                return FakeResponse(200, {"issuer": f"https://login.microsoftonline.com/{TENANT}/v2.0"})
            return FakeResponse(400, {"error": "invalid_tenant"})
        raise AssertionError(url)

    def post(self, url, timeout=None, data=None):
        self.posted.append(data)
        if self.token_override is not None:
            return self.token_override
        return FakeResponse(200, {"id_token": sign(self.claims)})


@pytest.mark.real_accounts
class SsoLoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "sso.db")),
            patch.object(config, "MICROSOFT_CLIENT_ID", CLIENT_ID),
            patch.object(config, "MICROSOFT_CLIENT_SECRET", "test-secret"),
            patch.object(config, "PUBLIC_BASE_URL", "http://testserver"),
        ]
        for item in self.patches:
            item.start()
        self.ms = FakeMicrosoft()
        self.patches += [patch.object(sso.httpx, "get", self.ms.get), patch.object(sso.httpx, "post", self.ms.post)]
        self.patches[-1].start()
        self.patches[-2].start()
        sso._jwks_cache.clear()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]

    def tearDown(self):
        for client in self.clients:
            client.close()
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    # ------------------------------------------------------------ yardımcılar
    def client(self) -> TestClient:
        client = TestClient(main.app)
        self.clients.append(client)
        return client

    def hospital(self, name="MLP Göztepe", **extra) -> int:
        response = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": name, "login_mode": "microsoft", "sso_domain": "mlpcare.com", **extra})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def doctor(self, hid, username="enes.aydin1@mlpcare.com", name="Dr. Enes Aydın"):
        return self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": name, "username": username})

    def claims(self, nonce, **extra):
        now = int(time.time())
        return {"aud": CLIENT_ID, "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
                "tid": TENANT, "oid": "oid-enes", "preferred_username": "Enes.Aydin1@mlpcare.com",
                "name": "Enes Aydın", "nonce": nonce, "iat": now, "nbf": now - 5, "exp": now + 3600,
                **extra}

    def login(self, client=None, **claim_overrides):
        client = client or self.client()
        start = client.get("/auth/microsoft/start", follow_redirects=False)
        self.assertEqual(start.status_code, 303, start.text)
        query = parse_qs(urlsplit(start.headers["location"]).query)
        self.ms.claims = {**self.claims(query["nonce"][0]), **claim_overrides}
        callback = client.get(f"/auth/microsoft/callback?code=kod123&state={query['state'][0]}",
                              follow_redirects=False)
        return client, query, callback

    def session_user(self, response):
        token = response.cookies.get(auth.COOKIE)
        return (auth.token_bilgisi(token) or {}).get("user") if token else None

    # ------------------------------------------------------------ testler
    def test_signature_check_accepts_only_the_right_key(self):
        token = sign({"a": 1})
        sso._verify_signature(token, TENANT)  # hata yok
        forged = sign({"a": 1}, d=D + 2)
        with self.assertRaises(sso.GirisHatasi):
            sso._verify_signature(forged, TENANT)
        header, payload, signature = token.split(".")
        tampered = f"{header}.{b64(json.dumps({'a': 2}).encode())}.{signature}"
        with self.assertRaises(sso.GirisHatasi):
            sso._verify_signature(tampered, TENANT)

    def test_start_redirects_to_microsoft_with_pkce_and_signed_state(self):
        client, query, _ = self.login()
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertEqual(query["redirect_uri"], ["http://testserver/auth/microsoft/callback"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["scope"], ["openid profile email"])
        posted = self.ms.posted[-1]
        self.assertEqual(posted["client_secret"], "test-secret")
        challenge = b64(hashlib.sha256(posted["code_verifier"].encode()).digest())
        self.assertEqual(query["code_challenge"], [challenge])

    def test_doctor_with_account_logs_in_and_is_bound_to_the_microsoft_identity(self):
        hid = self.hospital()
        created = self.doctor(hid, username="Enes.Aydin1@MLPCARE.com", name="enes.aydin1@mlpcare.com").json()
        self.assertEqual((created["username"], created["password"], created["login"]),
                         ("enes.aydin1@mlpcare.com", None, "microsoft"))
        _, _, callback = self.login()
        self.assertEqual(callback.status_code, 303, callback.text)
        self.assertEqual(callback.headers["location"], "/doctor")
        self.assertEqual(self.session_user(callback), "enes.aydin1@mlpcare.com")
        account = db.doctor_account_get("enes.aydin1@mlpcare.com")
        self.assertEqual(account["sso_subject"], f"{TENANT}:oid-enes")
        self.assertEqual(account["display_name"], "Enes Aydın")
        # Panel açılınca eklenti aynı doktora bağlanabilir (doctor_bridge.js bu ucu çağırır).
        panel = self.client()
        panel.cookies.set(auth.COOKIE, callback.cookies.get(auth.COOKIE))
        self.assertEqual(panel.get("/doctor/api/extension-token").json()["username"], "enes.aydin1@mlpcare.com")

    def test_corporate_sessions_are_rechecked_with_microsoft_after_a_week(self):
        hid = self.hospital()
        self.doctor(hid)
        _, _, callback = self.login()
        token = callback.cookies.get(auth.COOKIE)
        self.assertIsNotNone(auth.token_bilgisi(token))
        api = auth.api_token_uret("enes.aydin1@mlpcare.com", "doctor")
        later = time.time() + auth.DIRECTORY_MAX_AGE + 5
        with patch("auth.time.time", return_value=later):
            self.assertIsNone(auth.token_bilgisi(token))
            self.assertIsNone(auth.api_token_bilgisi(api))

    def test_same_name_with_a_different_microsoft_identity_is_refused(self):
        hid = self.hospital()
        self.doctor(hid)
        self.assertEqual(self.login()[2].status_code, 303)
        _, _, other = self.login(oid="oid-baska-kisi")
        self.assertEqual(other.status_code, 401)
        self.assertIn("eşleşmiyor", other.text)

    def test_tenant_must_be_registered_and_account_must_exist(self):
        _, _, unknown_tenant = self.login(tid=OTHER_TENANT,
                                          iss=f"https://login.microsoftonline.com/{OTHER_TENANT}/v2.0")
        self.assertEqual(unknown_tenant.status_code, 401)
        self.assertIn("açılmamış", unknown_tenant.text)
        self.hospital()
        _, _, no_account = self.login()
        self.assertEqual(no_account.status_code, 401)
        self.assertIn("hesabınız yok", no_account.text)
        self.assertIsNone(db.doctor_account_get("enes.aydin1@mlpcare.com"))

    def test_auto_join_creates_a_closed_pending_account(self):
        hid = self.hospital(ldap_auto_join=True)
        _, _, first = self.login()
        self.assertEqual(first.status_code, 401)
        self.assertIn("onayını bekliyor", first.text)
        account = db.doctor_account_get("enes.aydin1@mlpcare.com")
        self.assertEqual((account["active"], account["pending"], account["hospital_id"]), (False, True, hid))
        approve = self.admin.post("/admin/api/yonetim/doctors/enes.aydin1@mlpcare.com/active",
                                  headers=H, json={"active": True})
        self.assertEqual(approve.status_code, 200)
        self.assertEqual(self.login()[2].status_code, 303)

    def test_closed_account_and_closed_hospital_cannot_enter(self):
        hid = self.hospital()
        self.doctor(hid)
        self.admin.post("/admin/api/yonetim/doctors/enes.aydin1@mlpcare.com/active", headers=H,
                        json={"active": False})
        closed = self.login()[2]
        self.assertEqual(closed.status_code, 401)
        self.assertIn("kapalı", closed.text)
        self.admin.post("/admin/api/yonetim/doctors/enes.aydin1@mlpcare.com/active", headers=H,
                        json={"active": True})
        self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H,
                       json={"name": "MLP Göztepe", "active": False})
        self.assertEqual(self.login()[2].status_code, 401)

    def test_forged_or_stale_tokens_are_refused(self):
        hid = self.hospital()
        self.doctor(hid)
        cases = {
            "aud": {"aud": "baska-uygulama"},
            "iss": {"iss": f"https://login.microsoftonline.com/{OTHER_TENANT}/v2.0"},
            "exp": {"exp": int(time.time()) - 3600},
            "nonce": {"nonce": "baska-giris"},
        }
        for name, override in cases.items():
            with self.subTest(name=name):
                callback = self.login(**override)[2]
                self.assertEqual(callback.status_code, 401, name)
                self.assertIsNone(self.session_user(callback))

    def test_state_must_match_the_browser_that_started(self):
        hid = self.hospital()
        self.doctor(hid)
        client, query, _ = self.login()
        stranger = self.client()  # durum çerezi yok
        response = stranger.get(f"/auth/microsoft/callback?code=x&state={query['state'][0]}",
                                follow_redirects=False)
        self.assertEqual(response.status_code, 401)
        wrong_state = self.client()
        wrong_state.get("/auth/microsoft/start", follow_redirects=False)
        response = wrong_state.get("/auth/microsoft/callback?code=x&state=sahte", follow_redirects=False)
        self.assertEqual(response.status_code, 401)

    def test_microsoft_errors_become_readable_messages(self):
        self.hospital()
        response = self.client().get(
            "/auth/microsoft/callback?error=consent_required&error_description=AADSTS65001",
            follow_redirects=False)
        self.assertEqual(response.status_code, 401)
        self.assertIn("yönetici onayı", response.text)

    def test_password_form_points_microsoft_accounts_to_the_button(self):
        hid = self.hospital()
        self.doctor(hid)
        # Web formu kurum e-postasını şifre sormadan Microsoft'a gönderir.
        response = self.client().post("/doctor/login", data={"user": "enes.aydin1@mlpcare.com", "password": "x"},
                                      follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.headers["location"].startswith("/auth/microsoft/start"))
        api = self.client().post("/api/v1/mobile/auth/login", json={
            "username": "enes.aydin1@mlpcare.com", "password": auth.SSO_PASSWORD_HASH})
        self.assertEqual(api.status_code, 401)
        self.assertIn("Kurum hesabıyla giriş", api.json()["detail"])
        reset = self.admin.post("/admin/api/yonetim/doctors/enes.aydin1@mlpcare.com/reset-password", headers=H)
        self.assertEqual(reset.status_code, 409)

    def test_admin_settings_resolve_the_tenant_and_offer_the_consent_link(self):
        bad = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                              json={"name": "Eksik", "login_mode": "microsoft"})
        self.assertEqual(bad.status_code, 400)
        unknown = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                                  json={"name": "Yok", "login_mode": "microsoft", "sso_domain": "olmayan.example"})
        self.assertEqual(unknown.status_code, 400)
        hid = self.hospital()
        self.assertEqual(db.hospital_get(hid)["sso_tenant_id"], TENANT)
        overview = self.admin.get("/admin/api/yonetim/overview").json()
        self.assertTrue(overview["sso_ready"])
        link = next(h for h in overview["hospitals"] if h["id"] == hid)["sso_consent_url"]
        self.assertTrue(link.startswith(f"https://login.microsoftonline.com/{TENANT}/adminconsent?client_id={CLIENT_ID}"))
        # Microsoft kurum girişinde doktor hesabı kurum e-postasıyla açılır.
        self.assertEqual(self.doctor(hid, username="enes.aydin1").status_code, 400)
        bulk = self.admin.post("/admin/api/yonetim/doctors/bulk", headers=H, json={
            "hospital_id": hid, "names": "Dr. Ayşe Yılmaz; ayse.yilmaz@mlpcare.com\nmehmet.kaya@mlpcare.com"})
        self.assertEqual([i["username"] for i in bulk.json()["items"]],
                         ["ayse.yilmaz@mlpcare.com", "mehmet.kaya@mlpcare.com"])
        # Hastane yöneticisi (bilgi işlem) onay bağlantısını kendi panelinde görür.
        # Microsoft hastanesinde yönetici kurum e-postasıyla eklenir, şifresi yoktur.
        self.assertEqual(self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                         json={"display_name": "Bilgi İşlem"}).status_code, 400)
        manager = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                  json={"username": "bilgi.islem@mlpcare.com"}).json()
        self.assertIsNone(manager["password"])
        mc = self.client()
        mc.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(manager["username"], "manager"))
        own = mc.get("/hastane/api/overview").json()["hospitals"][0]
        self.assertEqual(own["sso_consent_url"], link)
        self.assertNotIn("sso_tenant_id", own)

    def test_login_page_health_and_consent_page(self):
        # İlk ekranda yalnız e-posta: ayrı Microsoft düğmesi ve şifre kutusu yok.
        page = self.client().get("/doctor/login")
        self.assertIn('name="user"', page.text)
        self.assertNotIn('name="password"', page.text)
        self.assertNotIn("/auth/microsoft/start", page.text)
        self.assertEqual(self.client().get("/api/v1/mobile/health").json()["sso"], ["microsoft"])
        done = self.client().get(f"/auth/microsoft/consent?admin_consent=True&tenant={TENANT}")
        self.assertEqual(done.status_code, 200)
        self.assertIn("Onay verildi", done.text)
        with patch.object(config, "MICROSOFT_CLIENT_ID", ""):
            self.assertEqual(self.client().get("/api/v1/mobile/health").json()["sso"], [])
            self.assertEqual(self.client().get("/auth/microsoft/start", follow_redirects=False).status_code, 400)

    def test_next_page_cannot_leave_the_doctor_panel(self):
        url, _ = sso.baslat("https://kotu.example/", "")
        hid = self.hospital()
        self.doctor(hid)
        client = self.client()
        start = client.get("/auth/microsoft/start?next=//kotu.example", follow_redirects=False)
        query = parse_qs(urlsplit(start.headers["location"]).query)
        self.ms.claims = self.claims(query["nonce"][0])
        callback = client.get(f"/auth/microsoft/callback?code=k&state={query['state'][0]}", follow_redirects=False)
        self.assertEqual(callback.headers["location"], "/doctor")

    def test_mobile_app_gets_the_code_only_through_its_own_link(self):
        """Güvenlik incelemesi 25 Kasım: eskiden uygulama girişi sunucudan istek
        kimliğiyle çekiyordu; girişi başlatıp bağlantıyı doktora gönderen saldırgan
        da çekebiliyordu. Artık kod yalnız onenotes:// bağlantısıyla telefona gider."""
        hid = self.hospital()
        self.doctor(hid)
        verifier = b64(b"uygulamanin-gizli-dogrulayicisi-0123456789")
        challenge = b64(hashlib.sha256(verifier.encode()).digest())
        browser = self.client()
        # Doğrulayıcı özeti olmadan mobil giriş başlamaz.
        self.assertEqual(browser.get("/auth/microsoft/start?next=/mobile", follow_redirects=False).status_code, 400)
        start = browser.get(f"/auth/microsoft/start?next=/mobile&app_challenge={challenge}", follow_redirects=False)
        query = parse_qs(urlsplit(start.headers["location"]).query)
        self.ms.claims = self.claims(query["nonce"][0])
        done = browser.get(f"/auth/microsoft/callback?code=k&state={query['state'][0]}", follow_redirects=False)
        self.assertEqual(done.status_code, 200)
        self.assertIsNone(self.session_user(done))  # tarayıcıda oturum açılmaz
        code = re.search(r'onenotes://giris-tamam\?code=([A-Za-z0-9_-]+)', done.text).group(1)
        app = self.client()
        exchange = lambda v=verifier, c=code: app.post("/api/v1/mobile/auth/sso/mobile",  # noqa: E731
                                                       json={"code": c, "verifier": v})
        self.assertEqual(exchange("baska-dogrulayici-0123456789-0123456789").status_code, 403)
        ok = exchange()
        self.assertEqual(ok.status_code, 200, ok.text)
        info = auth.api_token_bilgisi(ok.json()["access_token"])
        self.assertEqual((info["user"], info["role"]), ("enes.aydin1@mlpcare.com", "doctor"))
        self.assertEqual(exchange().status_code, 401)  # tek kullanımlık
        # Eklenti kodu mobil uçta, mobil kodu eklenti ucunda geçmez.
        self.assertEqual(app.post("/api/v1/mobile/auth/sso/extension",
                                  json={"code": code, "verifier": verifier}).status_code, 401)
        # Eski çekme yolu kapalı.
        self.assertEqual(app.post("/api/v1/mobile/auth/sso/collect",
                                  json={"request_id": "x" * 40, "verifier": verifier}).status_code, 410)

    def test_corporate_email_goes_to_microsoft_without_a_password(self):
        self.hospital()
        methods = {u: self.client().get(f"/api/v1/mobile/auth/method?username={u}").json()["method"]
                   for u in ("Enes.Aydin1@MLPCARE.com", "baska@ornek.com", "enes.aydin1", "")}
        self.assertEqual(methods, {"Enes.Aydin1@MLPCARE.com": "microsoft", "baska@ornek.com": "password",
                                   "enes.aydin1": "password", "": "password"})
        # Doktor giriş formu: kurum e-postası yazılınca şifre sorulmadan Microsoft'a gider.
        response = self.client().post("/doctor/login", data={"user": "enes.aydin1@mlpcare.com", "password": ""},
                                      follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/auth/microsoft/start?hint=enes.aydin1%40mlpcare.com&next=/panel")
        # Şifreli hesap: ikinci adımda şifre kutusu açılır, kullanıcı adı korunur.
        step = self.client().post("/doctor/login", data={"user": "kaya", "password": ""})
        self.assertEqual(step.status_code, 200)
        self.assertIn('name="password"', step.text)
        self.assertIn('value="kaya"', step.text)
        with patch.object(config, "MICROSOFT_CLIENT_ID", ""):
            self.assertEqual(self.client().get("/api/v1/mobile/auth/method?username=a@mlpcare.com").json()["method"],
                             "password")


    def test_corporate_email_cannot_be_opened_in_a_password_branch(self):
        self.hospital()
        plain = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={"name": "Şifreli Şube"}).json()["id"]
        wrong = self.doctor(plain, username="gurkan.caglioglu@mlpcare.com")
        self.assertEqual(wrong.status_code, 400)
        self.assertIn("kurum girişi açık şubeye", wrong.json()["detail"])
        self.assertIsNone(db.doctor_account_get("gurkan.caglioglu@mlpcare.com"))
        self.assertEqual(self.doctor(plain, username="kaya.test").status_code, 200)
