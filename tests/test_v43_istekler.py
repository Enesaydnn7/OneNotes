"""v4.2.0 düzeltmesi 6 (25 Kasım 2026 PoC öncesi istekler).

- Eklenti yalnız kendi hastanesinin COMED adresini görür (başka hastaneler sızmaz).
- Giriş ekranı hangi kurumlarla çalıştığımızı ele vermez.
- Lisans başlangıç/bitiş; doktor koltuğu ve görüşme hakkı için "Sınırsız" kutucukları.
- Doktor yalnız e-postayla açılır; adı COMED'den (ya da Microsoft'tan) gelir.
- Ses kayıtları: saklansın mı, hastane yöneticisi dinlesin mi, doktor dinlesin mi.
- Eklenti COMED'e girince şifresiz bağlanır (Microsoft, chrome.identity), COMED'den
  çıkınca çıkar; yan panelde Duraklat; balonu küçült/gizle; gölge fare; ayarlar sayfası.
- Yöneticinin açılış sayfası Yönetim Merkezi; robot doğrulaması (anahtar girilince).
"""
import base64
import hashlib
import json
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import auth
import captcha
import config
import console
import db
import main
import sso

H = {"X-OneNotes-Console": "1"}
ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "comed_bridge_extension"
TENANT = "11111111-2222-3333-4444-555555555555"
EXT_REDIRECT = "https://abcdefghijklmnopabcdefghijklmnop.chromiumapp.org/onenotes"


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "v43.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.client = TestClient(main.app)
        self.client.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def hospital(self, **extra) -> int:
        body = {"name": extra.pop("name", "Göztepe"), "comed_web_base": "https://goztepe.comed.mlpcare.com/tr-tr/medical",
                "seat_unlimited": True, "quota_unlimited": True, **extra}
        response = self.client.post("/admin/api/yonetim/hospitals", headers=H, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def doctor(self, hid, email):
        response = self.client.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": hid, "email": email})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def token(self, created):
        login = self.client.post("/api/v1/mobile/auth/login", json={
            "username": created["username"], "password": created["password"], "client_type": "extension"})
        self.assertEqual(login.status_code, 200, login.text)
        return login.json()["access_token"]


@pytest.mark.real_accounts
class ExtensionSeesOnlyOwnHospitalTests(_Base):
    def test_bridge_config_lists_only_the_doctors_hospital(self):
        goz = self.hospital(name="Göztepe")
        self.hospital(name="Acıbadem Maslak", comed_web_base="https://acibadem.comed.mlpcare.com/tr-tr/medical")
        self.hospital(name="Başka Hastane", comed_web_base="https://baska.comed.mlpcare.com/tr-tr/medical")
        # Varsayılan COMED de listede: toplam en az dört etkin site var.
        self.assertGreaterEqual(len(db.extension_sites(active_only=True)), 4)
        token = self.token(self.doctor(goz, "ayse.yilmaz@goztepe.test"))
        config_ = self.client.get("/api/v1/mobile/comed/bridge/config",
                                  headers={"Authorization": f"Bearer {token}"}).json()
        hosts = [site["origin"] for site in config_["sites"]]
        self.assertEqual(hosts, ["https://goztepe.comed.mlpcare.com"])
        text = json.dumps(config_, ensure_ascii=False)
        self.assertNotIn("acibadem", text.lower())
        self.assertNotIn("Başka", text)


class LoginMethodHidesCustomersTests(unittest.TestCase):
    def test_any_microsoft_org_domain_gets_the_same_answer(self):
        with patch.object(sso, "etkin", return_value=True), \
             patch.object(db, "sso_domain_active", side_effect=lambda d: d == "musteri.com"), \
             patch.object(db, "doctor_account_get", return_value=None), \
             patch.object(sso, "kurumsal_alan_mi", side_effect=lambda d: d in {"musteri.com", "baska-kurum.com"}):
            self.assertEqual(auth.giris_yontemi("a@musteri.com"), "microsoft")
            # Müşterimiz olmayan Microsoft 365 kurumu da aynı yanıtı alır.
            self.assertEqual(auth.giris_yontemi("a@baska-kurum.com"), "microsoft")
            self.assertEqual(auth.giris_yontemi("a@gmail.com"), "password")

    def test_password_account_with_email_still_gets_password(self):
        with patch.object(sso, "etkin", return_value=True), \
             patch.object(db, "sso_domain_active", return_value=False), \
             patch.object(db, "doctor_account_get", return_value={"login_mode": "password"}), \
             patch.object(sso, "kurumsal_alan_mi", return_value=True):
            self.assertEqual(auth.giris_yontemi("dr@kurum.com"), "password")

    def test_consumer_microsoft_tenant_is_not_an_org(self):
        with patch.object(config, "SSO_DOMAIN_PROBE", True), \
             patch.object(sso, "kiraci_bul", return_value=sso.CONSUMER_TENANT):
            sso._domain_cache.clear()
            self.assertFalse(sso.kurumsal_alan_mi("hotmail.com"))
        # gmail/yahoo/hotmail için Microsoft'un döndürdüğü kişisel kiracı (canlıda ölçüldü).
        with patch.object(config, "SSO_DOMAIN_PROBE", True),              patch.object(sso, "kiraci_bul", return_value="9cd80435-793b-4f48-844b-6b3f37d1c1f3"):
            sso._domain_cache.clear()
            self.assertFalse(sso.kurumsal_alan_mi("gmail.com"))
        with patch.object(config, "SSO_DOMAIN_PROBE", True), patch.object(sso, "kiraci_bul", return_value=TENANT):
            sso._domain_cache.clear()
            self.assertTrue(sso.kurumsal_alan_mi("kurum.com.tr"))
        sso._domain_cache.clear()


@pytest.mark.real_accounts
class LicenseAndLimitTests(_Base):
    def test_new_hospital_license_starts_today_and_end_is_editable(self):
        hid = self.hospital(license_until=(date.today() + timedelta(days=365)).isoformat())
        h = db.hospital_get(hid)
        self.assertEqual(h["license_from"], date.today().isoformat())
        later = (date.today() + timedelta(days=500)).isoformat()
        r = self.client.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H, json={
            **{k: h[k] for k in ("name", "comed_web_base", "seat_limit", "monthly_quota")},
            "seat_unlimited": True, "quota_unlimited": True,
            "license_from": h["license_from"], "license_until": later})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(db.hospital_get(hid)["license_until"], later)

    def test_end_before_start_is_refused(self):
        r = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "X", "seat_unlimited": True, "quota_unlimited": True,
            "license_from": "2026-12-01", "license_until": "2026-11-01"})
        self.assertEqual(r.status_code, 400)

    def test_future_license_start_blocks_login(self):
        start = (date.today() + timedelta(days=3)).isoformat()
        hid = self.hospital(license_from=start)
        created = self.doctor(hid, "mehmet.kaya@goztepe.test")
        login = self.client.post("/api/v1/mobile/auth/login", json={
            "username": created["username"], "password": created["password"]})
        self.assertEqual(login.status_code, 401)
        self.assertIn("başlıyor", login.json()["detail"])

    def test_zero_without_unlimited_box_is_refused(self):
        r = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Sıfır", "seat_limit": 0, "seat_unlimited": False, "quota_unlimited": True})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Sınırsız", r.json()["detail"])

    def test_seat_limit_and_unlimited_box(self):
        hid = self.hospital(seat_limit=1, seat_unlimited=False)
        self.doctor(hid, "bir@goztepe.test")
        full = self.client.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": hid, "email": "iki@goztepe.test"})
        self.assertEqual(full.status_code, 409)
        h = db.hospital_get(hid)
        self.client.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H, json={
            "name": h["name"], "comed_web_base": h["comed_web_base"], "seat_limit": 1, "seat_unlimited": True,
            "quota_unlimited": True})
        self.doctor(hid, "iki@goztepe.test")

    def test_monthly_quota_counts_unless_unlimited(self):
        hid = self.hospital(monthly_quota=1, quota_unlimited=False)
        created = self.doctor(hid, "kota@goztepe.test")
        main._reserve_quota(created["username"])()   # yer ayır ve bırak: sayılmaz
        db.activity_add(created["username"], "analysis", hospital_id=hid)
        with self.assertRaises(main.HTTPException) as caught:
            main._reserve_quota(created["username"])
        self.assertEqual(caught.exception.status_code, 403)
        db.hospital_save({"quota_unlimited": True}, hid)
        main._reserve_quota(created["username"])()

    def test_old_client_zero_still_means_unlimited(self):
        r = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={"name": "Eski", "seat_limit": 0, "monthly_quota": 0})
        self.assertEqual(r.status_code, 200)
        h = db.hospital_get(r.json()["id"])
        self.assertTrue(h["seat_unlimited"] and h["quota_unlimited"])

    def test_zero_limits_migrate_to_unlimited_once(self):
        with db._lock, db._conn() as c:
            c.execute("INSERT INTO hospitals (name, seat_limit, monthly_quota, seat_unlimited, quota_unlimited, "
                      "active, created_at) VALUES ('Eski kayıt', 0, 0, 0, 0, 1, '2026-01-01')")
            c.execute("DELETE FROM app_migrations WHERE name='unlimited_flags_v1'")
        db.init()
        old = next(h for h in db.hospital_list() if h["name"] == "Eski kayıt")
        self.assertTrue(old["seat_unlimited"] and old["quota_unlimited"])
        db.hospital_save({"seat_unlimited": False, "seat_limit": 5}, old["id"])
        db.init()   # ikinci açılışta dönüşüm yeniden çalışmaz
        self.assertFalse(db.hospital_get(old["id"])["seat_unlimited"])


@pytest.mark.real_accounts
class DoctorByEmailTests(_Base):
    def test_password_hospital_doctor_is_email_with_generated_password(self):
        hid = self.hospital()
        created = self.doctor(hid, "Ayse.Yilmaz@Goztepe.test")
        self.assertEqual(created["username"], "ayse.yilmaz@goztepe.test")
        self.assertTrue(created["password"])
        self.assertTrue(created["name_pending"])
        account = db.doctor_account_get(created["username"])
        self.assertEqual(account["display_name"], "Ayse Yilmaz")
        self.assertEqual(account["name_source"], "email")
        self.token(created)

    def test_bad_and_duplicate_emails(self):
        hid = self.hospital()
        bad = self.client.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": hid, "email": "ayse"})
        self.assertEqual(bad.status_code, 400)
        self.doctor(hid, "ayse@goztepe.test")
        dup = self.client.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": hid, "email": "ayse@goztepe.test"})
        self.assertEqual(dup.status_code, 409)

    def test_bulk_emails(self):
        hid = self.hospital()
        r = self.client.post("/admin/api/yonetim/doctors/bulk", headers=H, json={
            "hospital_id": hid, "names": "a.bir@goztepe.test\nb.iki@goztepe.test\n"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([i["username"] for i in r.json()["items"]], ["a.bir@goztepe.test", "b.iki@goztepe.test"])

    def test_microsoft_hospital_doctor_has_no_password(self):
        hid = db.hospital_save({"name": "MLP", "login_mode": "microsoft", "sso_tenant_id": TENANT,
                                "sso_domain": "mlp.test", "seat_limit": 0, "monthly_quota": 0})
        created = self.doctor(hid, "enes.aydin@mlp.test")
        self.assertIsNone(created["password"])
        stored = db.doctor_account_get("enes.aydin@mlp.test", with_hash=True)
        self.assertEqual(stored["password_hash"], auth.SSO_PASSWORD_HASH)

    def test_manual_edit_locks_the_name(self):
        hid = self.hospital()
        created = self.doctor(hid, "ad@goztepe.test")
        self.client.put(f"/admin/api/yonetim/doctors/{created['username']}", headers=H, json={"display_name": "Dr. Elle"})
        self.assertEqual(db.doctor_account_get(created["username"])["name_source"], "")

    def test_microsoft_name_replaces_email_placeholder(self):
        hid = db.hospital_save({"name": "MLP", "login_mode": "microsoft", "sso_tenant_id": TENANT,
                                "sso_domain": "mlp.test", "seat_limit": 0, "monthly_quota": 0})
        self.doctor(hid, "zeynep.demir@mlp.test")
        account, problem = auth.kurum_hesabi_girisi({"tid": TENANT, "oid": "o1", "name": "Zeynep Demir",
                                                     "preferred_username": "zeynep.demir@mlp.test"})
        self.assertIsNone(problem)
        stored = db.doctor_account_get("zeynep.demir@mlp.test")
        self.assertEqual((stored["display_name"], stored["name_source"]), ("Zeynep Demir", "microsoft"))


@pytest.mark.real_accounts
class ComedNameTests(_Base):
    HOST = "goztepe.comed.mlpcare.com"

    def headers(self, token, personnel="501", host=True):
        h = {"Authorization": f"Bearer {token}", "X-OneNotes-Comed-User": personnel}
        if host:
            h["X-OneNotes-Comed-Host"] = self.HOST
        return h

    def test_name_comes_from_comed_once_account_is_bound(self):
        hid = self.hospital()
        created = self.doctor(hid, "ayse@goztepe.test")
        db.doctor_account_update(created["username"], comed_personnel_id="501")  # yan panelde onaylandı
        token = self.token(created)
        r = self.client.post("/api/v1/mobile/comed/bridge/identity", headers=self.headers(token),
                             json={"name": "AYŞE YILMAZ"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["updated"])
        account = db.doctor_account_get(created["username"])
        self.assertEqual((account["display_name"], account["name_source"]), ("AYŞE YILMAZ", "comed"))

    def test_name_needs_the_comed_tab_and_the_same_comed_doctor(self):
        hid = self.hospital()
        a = self.doctor(hid, "a@goztepe.test")
        b = self.doctor(hid, "b@goztepe.test")
        ta, tb = self.token(a), self.token(b)
        db.doctor_account_update(a["username"], comed_personnel_id="501")  # yan panelde onaylandı
        no_host = self.client.post("/api/v1/mobile/comed/bridge/identity", headers=self.headers(ta, host=False),
                                   json={"name": "Sahte Ad"})
        self.assertEqual(no_host.status_code, 409)
        self.client.post("/api/v1/mobile/comed/bridge/identity", headers=self.headers(ta, "501"), json={"name": "Doktor A"})
        # B'nin eklentisi A'nın COMED oturumundan ad yazamaz.
        other = self.client.post("/api/v1/mobile/comed/bridge/identity", headers=self.headers(tb, "501"),
                                 json={"name": "Doktor A"})
        self.assertEqual(other.status_code, 409)
        self.assertNotEqual(db.doctor_account_get(b["username"])["display_name"], "Doktor A")

    def test_manual_name_is_kept(self):
        hid = self.hospital()
        created = self.doctor(hid, "elle@goztepe.test")
        db.doctor_account_update(created["username"], display_name="Prof. Dr. Elle", name_source="",
                                 comed_personnel_id="501")
        r = self.client.post("/api/v1/mobile/comed/bridge/identity", headers=self.headers(self.token(created)),
                             json={"name": "COMED ADI"})
        self.assertFalse(r.json()["updated"])
        self.assertEqual(db.doctor_account_get(created["username"])["display_name"], "Prof. Dr. Elle")


@pytest.mark.real_accounts
class AudioPermissionTests(_Base):
    def setUp(self):
        super().setUp()
        self.hid = self.hospital()
        self.created = self.doctor(self.hid, "ses@goztepe.test")
        self.kid = db.kaydet(transkript="t", hasta={}, doktor={}, yonetim={}, comed={}, usage={},
                             ses=b"RIFF" + b"0" * 2000, ses_mime="audio/webm", ses_ad="k.webm",
                             owner_user=self.created["username"], metadata={"api_user": self.created["username"]})
        mpw = self.client.post(f"/admin/api/yonetim/hospitals/{self.hid}/managers", headers=H,
                               json={"display_name": "Bilgi İşlem"}).json()
        self.manager = TestClient(main.app)
        r = self.manager.post("/hastane/login", data={"user": mpw["username"], "password": mpw["password"]},
                              follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.doc = TestClient(main.app)
        self.doc.cookies.set(auth.COOKIE, auth.token_uret(self.created["username"], "doctor"))

    def tearDown(self):
        self.manager.close()
        self.doc.close()
        super().tearDown()

    def test_doctor_access_is_toggled_by_manager(self):
        self.assertEqual(self.doc.get(f"/doctor/audio/{self.kid}").status_code, 200)
        r = self.manager.post(f"/hastane/api/doctors/{self.created['username']}/audio", headers=H, json={"allowed": False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.doc.get(f"/doctor/audio/{self.kid}").status_code, 403)
        listed = self.doc.get("/doctor/api/overview").json()["records"]
        self.assertFalse(listed[0]["ses_var"])
        self.assertFalse(self.doc.get(f"/doctor/api/records/{self.kid}").json()["ses_var"])

    def test_manager_permission_comes_from_admin(self):
        self.assertEqual(self.manager.get(f"/hastane/api/records/{self.kid}/audio").status_code, 200)
        h = db.hospital_get(self.hid)
        self.client.put(f"/admin/api/yonetim/hospitals/{self.hid}", headers=H, json={
            "name": h["name"], "comed_web_base": h["comed_web_base"], "seat_unlimited": True,
            "quota_unlimited": True, "audio_manager": False})
        self.assertEqual(self.manager.get(f"/hastane/api/records/{self.kid}/audio").status_code, 403)
        self.assertFalse(self.manager.get(f"/hastane/api/records/{self.kid}").json()["ses_var"])
        denied = self.manager.post(f"/hastane/api/doctors/{self.created['username']}/audio", headers=H, json={"allowed": False})
        self.assertEqual(denied.status_code, 403)
        # Biz (Yönetim Merkezi) her zaman değiştirebiliriz.
        ok = self.client.post(f"/admin/api/yonetim/doctors/{self.created['username']}/audio", headers=H, json={"allowed": False})
        self.assertEqual(ok.status_code, 200)

    def test_audio_not_stored_when_hospital_says_so(self):
        self.assertTrue(main._hospital_keeps_audio(self.created["username"]))
        db.hospital_save({"audio_store": False}, self.hid)
        self.assertFalse(main._hospital_keeps_audio(self.created["username"]))


@pytest.mark.real_accounts
class ExtensionMicrosoftLoginTests(_Base):
    def setUp(self):
        super().setUp()
        self.patches = [patch.object(config, "MICROSOFT_CLIENT_ID", "client-id"),
                        patch.object(config, "MICROSOFT_CLIENT_SECRET", "secret"),
                        patch.object(config, "PUBLIC_BASE_URL", "http://testserver")]
        for item in self.patches:
            item.start()
        self.hid = db.hospital_save({"name": "MLP", "login_mode": "microsoft", "sso_tenant_id": TENANT,
                                     "sso_domain": "mlp.test", "seat_limit": 0, "monthly_quota": 0})
        self.doctor(self.hid, "enes.aydin@mlp.test")
        self.verifier = "v" * 60
        self.ext = TestClient(main.app)

    def tearDown(self):
        self.ext.close()
        for item in reversed(self.patches):
            item.stop()
        super().tearDown()

    def start(self, silent=True, redirect=EXT_REDIRECT):
        return self.ext.get("/auth/microsoft/start", params={
            "next": "/extension", "ext_redirect": redirect, "app_challenge": _challenge(self.verifier),
            "silent": "1" if silent else "", "hint": "enes.aydin@mlp.test"}, follow_redirects=False)

    def fake_finish(self, code, state, cookie):
        return ({"tid": TENANT, "oid": "oid-1", "name": "Enes Aydın",
                 "preferred_username": "enes.aydin@mlp.test"}, sso._read_state(cookie, state))

    def test_silent_start_asks_microsoft_without_prompting(self):
        r = self.start()
        self.assertEqual(r.status_code, 303)
        query = parse_qs(urlsplit(r.headers["location"]).query)
        self.assertEqual(query["prompt"], ["none"])
        self.assertEqual(query["login_hint"], ["enes.aydin@mlp.test"])
        self.assertEqual(parse_qs(urlsplit(self.start(silent=False).headers["location"]).query)["prompt"],
                         ["select_account"])

    def test_foreign_redirect_is_refused(self):
        r = self.start(redirect="https://kotu.example.com/geri")
        self.assertEqual(r.status_code, 400)

    def test_code_goes_only_to_the_extension_and_needs_the_verifier(self):
        r = self.start()
        state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        with patch.object(sso, "tamamla", side_effect=self.fake_finish):
            back = self.ext.get("/auth/microsoft/callback", params={"code": "ms-code", "state": state},
                                follow_redirects=False)
        self.assertEqual(back.status_code, 303)
        location = back.headers["location"]
        self.assertTrue(location.startswith(EXT_REDIRECT + "?code="), location)
        code = parse_qs(urlsplit(location).query)["code"][0]
        wrong = self.ext.post("/api/v1/mobile/auth/sso/extension", json={"code": code, "verifier": "x" * 60})
        self.assertEqual(wrong.status_code, 403)
        ok = self.ext.post("/api/v1/mobile/auth/sso/extension", json={"code": code, "verifier": self.verifier})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["user"]["username"], "enes.aydin@mlp.test")
        again = self.ext.post("/api/v1/mobile/auth/sso/extension", json={"code": code, "verifier": self.verifier})
        self.assertEqual(again.status_code, 401)
        # Ad Microsoft'tan geldi (hesap yalnız e-postayla açılmıştı).
        self.assertEqual(db.doctor_account_get("enes.aydin@mlp.test")["display_name"], "Enes Aydın")

    def test_no_microsoft_session_returns_to_the_extension_with_an_error(self):
        r = self.start()
        state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        back = self.ext.get("/auth/microsoft/callback", params={"error": "interaction_required", "state": state},
                            follow_redirects=False)
        self.assertEqual(back.status_code, 303)
        query = parse_qs(urlsplit(back.headers["location"]).query)
        self.assertTrue(back.headers["location"].startswith(EXT_REDIRECT))
        self.assertEqual(query["error"], ["interaction_required"])

    def test_unknown_account_is_reported_to_the_extension(self):
        r = self.start()
        state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        stranger = lambda code, st, cookie: ({"tid": TENANT, "oid": "o9", "name": "X",  # noqa: E731
                                              "preferred_username": "yok@mlp.test"}, sso._read_state(cookie, st))
        with patch.object(sso, "tamamla", side_effect=stranger):
            back = self.ext.get("/auth/microsoft/callback", params={"code": "c", "state": state}, follow_redirects=False)
        query = parse_qs(urlsplit(back.headers["location"]).query)
        self.assertEqual(query["error"], ["account"])
        self.assertIn("hesab", query["message"][0])


@pytest.mark.real_accounts
class AdminHomeAndCaptchaTests(_Base):
    def test_admin_lands_on_management_center(self):
        fresh = TestClient(main.app)
        r = fresh.post("/admin/login", data={"user": auth.ADMIN_USER, "password": auth.ADMIN_PASS}, follow_redirects=False)
        fresh.close()
        if r.status_code == 303:
            self.assertEqual(r.headers["location"], "/admin/yonetim")
        self.assertEqual(self.client.get("/admin/login", follow_redirects=False).headers["location"], "/admin/yonetim")

    def test_captcha_is_off_without_keys_and_enforced_with_them(self):
        self.assertFalse(captcha.etkin())
        with patch.object(config, "CAPTCHA_PROVIDER", "turnstile"), \
             patch.object(config, "CAPTCHA_SITE_KEY", "site"), patch.object(config, "CAPTCHA_SECRET_KEY", "secret"):
            self.assertTrue(captcha.etkin())
            fresh = TestClient(main.app)
            r = fresh.post("/hastane/login", data={"user": "x", "password": "y"})
            self.assertEqual(r.status_code, 400)
            self.assertIn("Robot doğrulaması", r.text)
            with patch.object(captcha, "dogrula", return_value=True):
                r = fresh.post("/hastane/login", data={"user": "x", "password": "y", "cf-turnstile-response": "t"})
                self.assertEqual(r.status_code, 401)   # doğrulama geçti, şifre yanlış
            fresh.close()
            scripts, frames = captcha.csp_kaynaklari()
            self.assertIn("https://challenges.cloudflare.com", scripts + frames)

    def test_manager_cookie_dies_with_the_browser_even_with_remember(self):
        mpw = self.client.post(f"/admin/api/yonetim/hospitals/{self.hospital()}/managers", headers=H,
                               json={"display_name": "Yönetici"}).json()
        fresh = TestClient(main.app)
        r = fresh.post("/hastane/login", data={"user": mpw["username"], "password": mpw["password"], "remember": "1"},
                       follow_redirects=False)
        fresh.close()
        # 5 Aralık: yönetici oturumu yalnız panel açıkken yaşar; çerez süresiz yazılır.
        self.assertIn(auth.MANAGER_COOKIE, r.headers["set-cookie"])
        self.assertNotIn("Max-Age=", r.headers["set-cookie"])


class FrontendSourceTests(unittest.TestCase):
    """Arayüz değişiklikleri: kaynakta durmaları gerekenler."""

    def read(self, *parts):
        return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")

    def test_ghost_cursor_never_clicks(self):
        ui = self.read("comed_bridge_extension", "content_ui.js")
        self.assertIn("pointer-events:none", ui)
        # Tek tıklama navClick içinde: yalnız istem ekranını açan/kapatan üç düğme
        # (istem çubuğu oku, menüdeki istem adı, "Geri"). Kaydet/İmzala asla.
        self.assertEqual(len(re.findall(r"\.click\(", ui)), 1)
        self.assertIn("    if (allowed) el.click();", ui)
        self.assertEqual(ui.count("navClick("), 5)
        guard = ui[ui.index("function navClick"):ui.index("if (allowed) el.click();")]
        self.assertNotIn("Kaydet", guard)
        self.assertNotIn("dispatchEvent", ui)
        # content.js kurye kalır; "Kaydet ve İmzala"yı yalnız gölge fare (konum için) arar.
        self.assertNotIn('textOf(button) === "Kaydet ve İmzala"', self.read("comed_bridge_extension", "content.js"))

    def test_ghost_speed_scales_waits_and_glide(self):
        # 3 Aralık: hız ayarı yalnız bekleyişi değiştiriyordu, imleç her hızda
        # 0,75 sn'de kaydığı için "Hızlı"da hedefe varmadan geçiyordu.
        ui = self.read("comed_bridge_extension", "content_ui.js")
        self.assertIn("const GHOST_SPEED = {slow: 1.8, normal: 1, fast: 0.5};", ui)
        self.assertIn('layer?.style.setProperty("--g-move", `${0.75 * factor}s`);', ui)
        # 5 Aralık: hız tur sırasında da değişir (yan paneldeki kaplumbağa/tavşan).
        self.assertIn("chrome.storage.onChanged.addListener(onSpeed)", ui)
        self.assertIn("chrome.storage.onChanged.removeListener(onSpeed)", ui)
        self.assertIn("left -= step / factor;", ui)
        self.assertIn("transition:transform var(--g-move,.75s)", ui)
        self.assertIn("transition:all var(--g-halo,.45s)", ui)
        # En kısa durak (900 ms) her hızda imlecin kayma süresinden (750 ms) uzun.
        waits = [int(n) for n in re.findall(r"await sleep\((\d+)\)", ui) if int(n) > 100]
        self.assertGreater(min(waits), 750)

    def test_pause_and_settings_in_side_panel(self):
        js = self.read("comed_bridge_extension", "sidepanel.js")
        self.assertIn("rec.media.pause()", js)
        self.assertIn("rec.media.resume()", js)
        self.assertIn('rec.media.state === "inactive"', js)
        self.assertIn("chrome.runtime.openOptionsPage()", js)
        self.assertIn('id="ms-login"', self.read("comed_bridge_extension", "sidepanel.html"))

    def test_extension_signs_in_with_pkce_and_logs_out_with_comed(self):
        bg = self.read("comed_bridge_extension", "background.js")
        self.assertIn("chrome.identity.launchWebAuthFlow", bg)
        self.assertIn('crypto.subtle.digest("SHA-256"', bg)
        self.assertIn("/api/v1/mobile/auth/sso/extension", bg)
        self.assertIn("recordingActive", bg)   # kayıt sürerken çıkış bekletilir
        manifest = json.loads(self.read("comed_bridge_extension", "manifest.json"))
        self.assertIn("identity", manifest["permissions"])
        self.assertEqual(manifest["options_page"], "settings.html")
        content = self.read("comed_bridge_extension", "content.js")
        self.assertIn("onenotes-comed-logout", content)
        self.assertIn("/api/v1/mobile/comed/bridge/identity", content)

    def test_bubble_can_be_minimized_and_hidden(self):
        content = self.read("comed_bridge_extension", "content.js")
        ui = self.read("comed_bridge_extension", "content_ui.js")
        for marker in ("data-onenotes-min", "data-onenotes-hide-tab", "data-onenotes-hide-all"):
            self.assertIn(marker, content)
            self.assertIn(marker, ui)
        self.assertIn('data-mode="mini"', content)
        settings = self.read("comed_bridge_extension", "settings.html")
        for key in ('name="bubbleMode"', 'data-key="ghostCursor"', 'data-key="logoutWithComed"', "chrome görünüm"):
            self.assertIn(key.lower(), settings.lower())

    def test_console_has_unlimited_switches_and_masked_password(self):
        html = self.read("templates", "console.html")
        js = self.read("static", "console.js")
        self.assertNotIn("0 = sınırsız", html)
        for name in ('name="seat_unlimited"', 'name="quota_unlimited"', 'name="license_from"',
                     'name="audio_store"', 'name="audio_manager"', 'name="email"'):
            self.assertIn(name, html)
        self.assertIn("●●●●", js)
        self.assertIn('data-copy="password"', js)
        self.assertIn("perf-card clickable", js)

    def test_remember_is_a_switch_and_player_is_shared(self):
        # Tek giriş sayfası (30 Kasım): doktor ve hastane yöneticisi aynı formdan girer.
        self.assertIn('class="remember switch"', self.read("templates", "giris.html"))
        self.assertIn("function createAudioPlayer(src)", self.read("static", "report_view.js"))
        for name in ("doctor.js", "admin.js", "console.js"):
            self.assertIn("createAudioPlayer(", self.read("static", name))
