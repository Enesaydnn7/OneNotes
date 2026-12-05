"""Rol tabanlı tek giriş (30 Kasım 2026).

Bir kişinin tek girişi var; rolleri (Doktor, Hastane Yöneticisi, Admin) kayıttır.
Doktor aynı zamanda hastane yöneticisi olabilir: tek girişle iki panele de girer,
panelin üstünde rol sekmeleri görünür. Eski giriş adresleri tek girişe gider.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import captcha
import db
import main
import sso

H = {"X-OneNotes-Console": "1"}
TENANT = "89f96904-e340-4784-8463-e6254692d040"


def claims(email, oid="oid-1", tenant=TENANT, name="Dr. Deneme"):
    return {"tid": tenant, "oid": oid, "preferred_username": email, "name": name}


class _RoleBase(unittest.TestCase):
    """Ortak hazırlık: şifreli hastane + doktoru, Microsoft hastanesi."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "roller.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]
        # Şifreli hastane (kurum girişi yok)
        self.pw_hid = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Şifreli Hastane"}).json()["id"]
        created = self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": self.pw_hid, "display_name": "Doktor Başhekim"}).json()
        self.doctor, self.password = created["username"], created["password"]
        # Microsoft hastanesi
        self.ms_hid = db.hospital_save({"name": "Kurum Hastanesi", "login_mode": "microsoft",
                                        "sso_tenant_id": TENANT, "sso_domain": "mlpcare.com",
                                        "active": True, "seat_unlimited": True, "quota_unlimited": True})

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def client(self):
        c = TestClient(main.app)
        self.clients.append(c)
        return c

    def make_manager(self, username, on=True, client=None):
        return (client or self.admin).post(f"/admin/api/yonetim/doctors/{username}/manager", headers=H,
                                           json={"manager": on})

    def sso_login(self, claim, next_path="/panel"):
        c = self.client()
        with patch.object(sso, "tamamla", return_value=(claim, {"next": next_path, "app": None})):
            response = c.get(sso.CALLBACK_PATH + "?code=x&state=y", follow_redirects=False)
        return c, response


@pytest.mark.real_accounts
class RoleLoginTests(_RoleBase):
    # ---------------------------------------------------------------- şifreli giriş
    def test_doctor_who_is_also_manager_gets_both_panels_with_one_login(self):
        self.assertEqual(self.make_manager(self.doctor).status_code, 200)
        c = self.client()
        r = c.post("/giris", data={"user": self.doctor, "password": self.password}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/doctor")
        self.assertEqual(c.get("/doctor").status_code, 200)
        self.assertEqual(c.get("/hastane").status_code, 200)
        page = c.get("/doctor").text
        self.assertIn('role-tabs', page)
        self.assertIn('href="/hastane"', page)
        self.assertIn("Hastane Yönetimi", c.get("/hastane").text)

    def test_single_role_doctor_sees_no_role_tabs(self):
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": self.password})
        self.assertNotIn('role-tabs', c.get("/doctor").text)
        self.assertEqual(c.get("/hastane", follow_redirects=False).headers["location"], "/doctor")

    def test_removing_the_role_closes_the_manager_panel(self):
        self.make_manager(self.doctor)
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": self.password})
        self.assertEqual(c.get("/hastane").status_code, 200)
        self.assertEqual(self.make_manager(self.doctor, on=False).json()["manager"], False)
        self.assertEqual(c.get("/hastane/api/overview").status_code, 401)
        self.assertEqual(c.get("/doctor").status_code, 200)

    def test_only_admin_grants_the_manager_role(self):
        """Yönetici rolünü yalnız admin verir; hastane yöneticisinin panelinde bu yetki yok."""
        self.make_manager(self.doctor)
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": self.password})
        for on in (True, False):
            r = c.post(f"/hastane/api/doctors/{self.doctor}/manager", headers=H, json={"manager": on})
            self.assertIn(r.status_code, (404, 405))
        self.assertIsNotNone(db.manager_get(self.doctor))
        self.assertEqual(c.post(f"/admin/api/yonetim/doctors/{self.doctor}/manager", headers=H,
                                json={"manager": False}).status_code, 401)
        overview = c.get("/hastane/api/overview").json()
        self.assertNotIn("managers", overview)
        self.assertEqual(overview["manager_users"], [self.doctor])

    def test_admin_adds_manager_who_is_also_doctor(self):
        email = "bashekim@mlpcare.com"
        r = self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H,
                            json={"username": email, "doctor": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNotNone(db.doctor_account_get(email))
        self.assertIsNotNone(db.manager_get(email))
        c, login = self.sso_login(claims(email, oid="oid-7"))
        self.assertEqual(login.headers["location"], "/doctor")
        self.assertIn("role-tabs", c.get("/hastane").text)

    def test_tab_for_role_without_open_session_leads_through_login(self):
        """Yalnız yönetici olarak girmiş doktor da "Görüşmelerim" sekmesini görür."""
        email = "basekim@mlpcare.com"
        self.admin.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": self.ms_hid, "email": email})
        self.make_manager(email)
        c = self.client()
        c.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(email, "manager"))
        page = c.get("/hastane").text
        self.assertIn('href="/rol/doctor"', page)
        with patch.object(auth, "giris_yontemi", return_value="microsoft"):
            r = c.get("/rol/doctor", follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/auth/microsoft/start?hint=basekim%40mlpcare.com&next=/doctor"))
        # Rolü olmayan sekmeye gidilemez.
        stranger = self.client()
        stranger.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(email, "manager"))
        self.make_manager(email, on=False)
        self.assertEqual(stranger.get("/rol/manager", follow_redirects=False).headers["location"], "/giris")

    def test_password_reset_keeps_one_password_for_both_roles(self):
        self.make_manager(self.doctor)
        new = self.admin.post(f"/admin/api/yonetim/doctors/{self.doctor}/reset-password",
                              headers=H, json={}).json()["password"]
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": new})
        self.assertEqual(c.get("/hastane").status_code, 200)

    # ---------------------------------------------------------------- Microsoft
    def test_microsoft_doctor_and_manager_roles_open_together(self):
        email = "basekim@mlpcare.com"
        self.admin.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": self.ms_hid, "email": email})
        self.make_manager(email)
        c, r = self.sso_login(claims(email))
        self.assertEqual(r.headers["location"], "/doctor")
        cookies = r.headers.get_list("set-cookie")
        self.assertTrue(any(x.startswith(auth.COOKIE + "=") for x in cookies))
        self.assertTrue(any(x.startswith(auth.MANAGER_COOKIE + "=") for x in cookies))
        self.assertEqual(c.get("/hastane").status_code, 200)
        self.assertEqual(db.manager_get(email)["sso_subject"], f"{TENANT}:oid-1")

    def test_manager_only_person_gets_no_doctor_account(self):
        email = "bilgi.islem@mlpcare.com"
        self.assertEqual(self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H,
                                         json={"username": email}).status_code, 200)
        c, r = self.sso_login(claims(email, oid="oid-2"))
        self.assertEqual(r.headers["location"], "/hastane")
        self.assertIsNone(db.doctor_account_get(email))
        self.assertEqual(c.get("/doctor", follow_redirects=False).headers["location"], "/hastane")

    def test_manager_identity_is_pinned_after_first_login(self):
        email = "bilgi.islem@mlpcare.com"
        self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H, json={"username": email})
        self.sso_login(claims(email, oid="oid-2"))
        _, r = self.sso_login(claims(email, oid="baska-kisi"))
        self.assertEqual(r.status_code, 401)

    def test_manager_of_another_tenant_is_refused(self):
        email = "bilgi.islem@mlpcare.com"
        self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H, json={"username": email})
        _, r = self.sso_login(claims(email, tenant="11111111-2222-3333-4444-555555555555"))
        self.assertEqual(r.status_code, 401)

    def test_admin_stays_separate_from_the_role_login(self):
        """Admin paneli ayrı: Microsoft/tek giriş admin oturumu açmaz, rol sekmesinde görünmez."""
        email = "enes.aydin1@mlpcare.com"
        self.admin.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": self.ms_hid, "email": email})
        with patch.dict("os.environ", {"ADMIN_EMAILS": email}):
            c, r = self.sso_login(claims(email))
        self.assertEqual(r.headers["location"], "/doctor")
        self.assertNotIn(auth.ADMIN_COOKIE, " ".join(r.headers.get_list("set-cookie")))
        self.assertEqual(c.get("/admin/api/yonetim/overview").status_code, 401)
        self.assertEqual(c.get("/admin/yonetim", follow_redirects=False).headers["location"], "/admin/login")
        self.assertNotIn("/admin/yonetim", c.get("/doctor").text)
        # Admin kendi girişiyle girer, kendi çıkışıyla çıkar; doktor oturumuna dokunmaz.
        a = self.client()
        a.post("/admin/login", data={"user": auth.ADMIN_USER, "password": auth.ADMIN_PASS})
        self.assertEqual(a.get("/admin/yonetim").status_code, 200)
        out = a.get("/admin/logout", follow_redirects=False)
        self.assertEqual(out.headers["location"], "/admin/login")
        self.assertNotIn(f'{auth.COOKIE}=""', " ".join(out.headers.get_list("set-cookie")))

    def test_manager_password_cannot_be_used_on_microsoft_hospital(self):
        email = "bilgi.islem@mlpcare.com"
        created = self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H,
                                  json={"username": email}).json()
        self.assertIsNone(created["password"])
        self.assertEqual(self.admin.post(f"/admin/api/yonetim/managers/{email}/reset-password",
                                         headers=H, json={}).status_code, 409)
        r = self.client().post("/giris", data={"user": email, "password": auth.SSO_PASSWORD_HASH},
                               follow_redirects=False)
        self.assertEqual(r.status_code, 401)

    # ---------------------------------------------------------------- tek kapı
    def test_old_login_addresses_lead_to_the_single_login(self):
        c = self.client()
        self.assertEqual(c.get("/hastane/login", follow_redirects=False).headers["location"], "/giris")
        self.assertEqual(c.get("/", follow_redirects=False).headers["location"], "/giris")
        page = c.get("/doctor/login")
        self.assertEqual(page.status_code, 200)
        self.assertIn('action="/giris"', page.text)
        self.assertNotIn("Hastane yöneticisi girişi", page.text)

    def test_logout_closes_every_role_and_tells_the_extension(self):
        self.make_manager(self.doctor)
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": self.password})
        r = c.get("/cikis", follow_redirects=False)
        self.assertEqual(r.headers["location"], "/doctor/login?cikis=1")
        cleared = " ".join(r.headers.get_list("set-cookie"))
        for name in (auth.COOKIE, auth.MANAGER_COOKIE):
            self.assertIn(f'{name}=""', cleared)
        # /hastane/logout da /cikis'ten geçer (oturumlar sunucuda kapanır).
        self.assertEqual(c.get("/hastane/logout", follow_redirects=False).headers["location"], "/cikis")
        self.assertEqual(c.get("/doctor/logout", follow_redirects=False).headers["location"], "/doctor/login?cikis=1")

    def test_robot_check_is_on_every_step_of_the_single_login(self):
        with patch.object(captcha, "etkin", return_value=True), \
                patch.object(captcha, "dogrula", return_value=False):
            r = self.client().post("/giris", data={"user": "biri@mlpcare.com"})
            self.assertEqual(r.status_code, 400)
            r = self.client().post("/giris", data={"user": self.doctor, "password": self.password})
            self.assertEqual(r.status_code, 400)

    def test_foreign_origin_cannot_post_with_role_cookies(self):
        c = self.client()
        c.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        r = c.post("/admin/api/yonetim/hospitals", headers={**H, "Origin": "https://evil.example"},
                   json={"name": "x"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()


@pytest.mark.real_accounts
class HospitalDeleteAndNameTests(_RoleBase):
    """30 Kasım: hastane çöp kutusuyla silinir; yöneticinin adı elle girilmez."""

    def test_hospital_delete_removes_accounts_but_keeps_records(self):
        rid = db.kaydet("Doktor: merhaba", {}, {}, {}, source="mobile", owner_user=self.doctor)
        self.make_manager(self.doctor)
        r = self.admin.delete(f"/admin/api/yonetim/hospitals/{self.pw_hid}", headers=H)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["doctors"], r.json()["managers"]), (1, 1))
        self.assertIsNone(db.doctor_account_get(self.doctor))
        self.assertIsNone(db.manager_get(self.doctor))
        self.assertIsNotNone(db.getir(rid))
        self.assertNotIn(self.pw_hid, [h["id"] for h in db.hospital_list()])
        c = self.client()
        r = c.post("/giris", data={"user": self.doctor, "password": self.password}, follow_redirects=False)
        self.assertEqual(r.status_code, 401)
        # Yönetim Merkezi dışından silinemez.
        mc = self.client()
        mc.cookies.set(auth.MANAGER_COOKIE, auth.token_uret("x", "manager"))
        self.assertEqual(mc.delete(f"/admin/api/yonetim/hospitals/{self.ms_hid}", headers=H).status_code, 401)

    def test_manager_name_follows_the_doctor_and_microsoft(self):
        email = "basekim@mlpcare.com"
        self.admin.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": self.ms_hid, "email": email})
        self.make_manager(email)
        db.doctor_account_update(email, display_name="PROF. DR. COMED ADI", name_source="comed")
        self.assertEqual(db.manager_get(email)["display_name"], "PROF. DR. COMED ADI")
        only = "bilgi.islem@mlpcare.com"
        self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H, json={"username": only})
        self.sso_login(claims(only, oid="oid-9", name="Ali Veli"))
        self.assertEqual(db.manager_get(only)["display_name"], "Ali Veli")


@pytest.mark.real_accounts
class AccessEndsEverywhereTests(_RoleBase):
    """1 Aralık: hesap/hastane kapanınca açık panel, eklenti ve mobil oturumu hemen biter."""

    def sessions(self):
        self.make_manager(self.doctor)
        panel = self.client()
        panel.post("/giris", data={"user": self.doctor, "password": self.password})
        token = self.client().post("/api/v1/mobile/auth/login", json={
            "username": self.doctor, "password": self.password, "client_type": "extension"}).json()["access_token"]
        return panel, token

    def assert_all_closed(self, panel, token, why):
        self.assertEqual(panel.get("/doctor/api/whoami").status_code, 401, why)
        self.assertEqual(panel.get("/hastane/api/whoami").status_code, 401, why)
        self.assertNotEqual(panel.get("/doctor", follow_redirects=False).status_code, 200, why)
        bearer = self.client().get("/api/v1/mobile/comed/panel", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(bearer.status_code, 401, why)

    def test_hospital_deleted(self):
        panel, token = self.sessions()
        self.assertEqual(panel.get("/doctor/api/whoami").status_code, 200)
        self.admin.delete(f"/admin/api/yonetim/hospitals/{self.pw_hid}", headers=H)
        self.assert_all_closed(panel, token, "hastane silindi")

    def test_hospital_access_closed(self):
        panel, token = self.sessions()
        hospital = db.hospital_get(self.pw_hid)
        self.admin.put(f"/admin/api/yonetim/hospitals/{self.pw_hid}", headers=H,
                       json={**{k: hospital[k] for k in ("name", "comed_web_base")}, "active": False})
        self.assert_all_closed(panel, token, "hastane erişimi kapatıldı")

    def test_license_expired(self):
        panel, token = self.sessions()
        db.hospital_save({**db.hospital_get(self.pw_hid), "license_until": "2020-01-01"}, self.pw_hid)
        self.assert_all_closed(panel, token, "lisans bitti")

    def test_doctor_disabled_and_deleted(self):
        panel, token = self.sessions()
        self.admin.post(f"/admin/api/yonetim/doctors/{self.doctor}/active", headers=H, json={"active": False})
        self.assertEqual(panel.get("/doctor/api/whoami").status_code, 401)
        self.assertEqual(self.client().get("/api/v1/mobile/comed/panel",
                                           headers={"Authorization": f"Bearer {token}"}).status_code, 401)
        self.admin.delete(f"/admin/api/yonetim/doctors/{self.doctor}", headers=H)
        self.assertEqual(panel.get("/doctor/api/whoami").status_code, 401)

    def test_open_panels_notice_within_seconds(self):
        root = Path(main.__file__).resolve().parent
        doctor_js = (root / "static" / "doctor.js").read_text(encoding="utf-8")
        self.assertIn('location.replace("/doctor/login?cikis=1")', doctor_js)
        self.assertIn('setInterval(() => { json("/doctor/api/whoami")', doctor_js)
        console_js = (root / "static" / "console.js").read_text(encoding="utf-8")
        self.assertIn('api("/hastane/api/whoami")', console_js)

    def test_test_site_is_labelled(self):
        with patch.dict(main.templates.env.globals, {"ortam": "test"}):
            self.assertIn("TEST ORTAMI", self.client().get("/giris").text)
        self.assertNotIn("TEST ORTAMI", self.client().get("/giris").text)


@pytest.mark.real_accounts
class ReopenedAccountTests(_RoleBase):
    def test_reopened_account_does_not_inherit_old_counts(self):
        for kind in ("analysis", "transfer", "transfer"):
            db.activity_add(self.doctor, kind, hospital_id=self.pw_hid)
        listed = lambda: next(d for d in db.doctor_account_list() if d["username"] == self.doctor)  # noqa: E731
        self.assertEqual((listed()["month_analyses"], listed()["month_transfers"]), (1, 2))
        self.admin.delete(f"/admin/api/yonetim/doctors/{self.doctor}", headers=H)
        db.doctor_account_create(self.doctor, "Aynı Kişi", self.pw_hid, auth.sifre_hashle("x"))
        self.assertEqual((listed()["month_analyses"], listed()["month_transfers"]), (0, 0))


@pytest.mark.real_accounts
class LoginPageRedirectTests(_RoleBase):
    def test_signed_in_doctor_goes_to_panel_but_logout_shows_form(self):
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": self.password})
        self.assertEqual(c.get("/doctor/login", follow_redirects=False).headers["location"], "/doctor")
        self.assertEqual(c.get("/doctor/login?cikis=1", follow_redirects=False).status_code, 200)
        admin_only = self.client()
        admin_only.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.assertEqual(admin_only.get("/doctor/login", follow_redirects=False).status_code, 200)


@pytest.mark.real_accounts
class AudioTierTests(_RoleBase):
    """1 Aralık: ses izni üç kademe — hastane -> yönetici -> doktor; yönetici düzenleme."""

    def manager_session(self, email):
        c = self.client()
        c.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(email, "manager"))
        return c

    def add_manager(self, email, **body):
        r = self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H,
                            json={"username": email, **body})
        self.assertEqual(r.status_code, 200, r.text)

    def set_hospital(self, **flags):
        h = db.hospital_get(self.ms_hid)
        db.hospital_save({**h, **flags}, self.ms_hid)

    def test_three_tiers(self):
        self.set_hospital(audio_store=True, audio_manager=True)
        self.add_manager("acik@mlpcare.com", audio=True)
        self.add_manager("kapali@mlpcare.com", audio=False)
        doc = self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": self.ms_hid, "email": "dr@mlpcare.com", "audio": False}).json()["username"]
        self.assertFalse(db.doctor_account_get(doc)["audio_access"])
        open_ = self.manager_session("acik@mlpcare.com")
        closed = self.manager_session("kapali@mlpcare.com")
        self.assertTrue(open_.get("/hastane/api/overview").json()["can_hear"])
        self.assertFalse(closed.get("/hastane/api/overview").json()["can_hear"])
        self.assertEqual(open_.post(f"/hastane/api/doctors/{doc}/audio", headers=H, json={"allowed": True}).status_code, 200)
        self.assertEqual(closed.post(f"/hastane/api/doctors/{doc}/audio", headers=H, json={"allowed": False}).status_code, 403)
        # Ses izni olmayan yönetici doktor eklerken ses izni veremez (varsayılan kalır).
        made = closed.post("/hastane/api/doctors", headers=H, json={"email": "dr2@mlpcare.com", "audio": False}).json()
        self.assertTrue(db.doctor_account_get(made["username"])["audio_access"])
        made = open_.post("/hastane/api/doctors", headers=H, json={"email": "dr3@mlpcare.com", "audio": False}).json()
        self.assertFalse(db.doctor_account_get(made["username"])["audio_access"])
        # Hastane kademesi kapanınca açık yönetici de dinleyemez.
        self.set_hospital(audio_manager=False)
        self.assertFalse(open_.get("/hastane/api/overview").json()["can_hear"])
        self.set_hospital(audio_manager=True, audio_store=False)
        self.assertFalse(open_.get("/hastane/api/overview").json()["can_hear"])

    def test_manager_edit_audio_and_doctor_role(self):
        email = "yonetici@mlpcare.com"
        self.add_manager(email, audio=False)
        r = self.admin.put(f"/admin/api/yonetim/managers/{email}", headers=H, json={"audio": True, "doctor": True})
        self.assertEqual(r.json(), {"username": email, "audio": True, "doctor": True})
        self.assertIsNotNone(db.doctor_account_get(email))
        r = self.admin.put(f"/admin/api/yonetim/managers/{email}", headers=H, json={"doctor": False})
        self.assertFalse(r.json()["doctor"])
        self.assertIsNone(db.doctor_account_get(email))
        self.assertIsNotNone(db.manager_get(email))
        # Yalnız admin düzenler.
        self.assertEqual(self.manager_session(email).put(f"/admin/api/yonetim/managers/{email}", headers=H,
                                                         json={"audio": True}).status_code, 401)


def test_hidden_switch_rows_are_really_hidden():
    """.c-switch/.c-switch-row display'i !important; .hidden onları da gizlemeli."""
    css = (Path(main.__file__).resolve().parent / "static" / "console.css").read_text(encoding="utf-8")
    assert ".c-switch.hidden,.c-switch-row.hidden{display:none !important}" in css
