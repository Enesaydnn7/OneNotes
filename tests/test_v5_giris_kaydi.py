"""1 Aralık: şifresiz giriş, giriş denemesi kaydı, "Görüşmede" durumu, veri seviyesi.

- Şifreli giriş kapalı (config.PASSWORD_LOGIN=False, canlının varsayılanı): kayıtlı
  olmayan e-postaya şifre sorulmaz, "kayıtlı değil" denir; gelen şifre denenmez.
- Giriş ekranına yazılan her e-posta ve sonucu admin panelinde listelenir.
- Doktor kayıttayken hastane yöneticisi "Görüşmede" görür; ses gönderilince
  "Analiz ediliyor", rapor kaydedilince "Rapor hazır".
- Yapay zekâ görüşmeyi S1/S2/S3 veri seviyesine ayırır.
"""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import config
import db
import llm
import main
import sso

H = {"X-OneNotes-Console": "1"}
TENANT = "89f96904-e340-4784-8463-e6254692d040"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "giris.db"))
        self.db_patch.start()
        self.pw_patch = patch.object(config, "PASSWORD_LOGIN", False)
        self.pw_patch.start()
        self.sso_patch = patch.object(sso, "etkin", return_value=True)
        self.sso_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]
        self.hid = db.hospital_save({"name": "Kurum Hastanesi", "login_mode": "microsoft",
                                     "sso_tenant_id": TENANT, "sso_domain": "mlpcare.com",
                                     "active": True, "seat_unlimited": True, "quota_unlimited": True})

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.sso_patch.stop()
        self.pw_patch.stop()
        self.db_patch.stop()
        self.tmp.cleanup()

    def client(self):
        c = TestClient(main.app)
        self.clients.append(c)
        return c

    def attempts(self):
        return self.admin.get("/admin/api/yonetim/login-attempts").json()["items"]


@pytest.mark.real_accounts
class PasswordlessLoginTests(_Base):
    def test_unregistered_email_gets_warning_not_password_box(self):
        r = self.client().post("/giris", data={"user": "ahmet@gmail.com"}, follow_redirects=False)
        self.assertEqual(r.status_code, 401)
        self.assertIn("kayıtlı değil", r.text)
        self.assertIn("Hastane yöneticinizle görüşün", r.text)
        self.assertNotIn('type="password"', r.text)
        self.assertNotIn("Şifrenizi girerek", r.text)
        item = self.attempts()[0]
        self.assertEqual((item["email"], item["result"], item["client"]), ("ahmet@gmail.com", "kayitsiz", "web"))
        self.assertEqual(item["result_label"], "Kayıtlı değil")

    def test_posted_password_is_never_checked(self):
        """Eski şifreli hesap (ör. şifreyle açılmış yönetici) şifreyle giremez."""
        db.manager_create("eski.yonetici", "Eski Yönetici", self.hid, auth.sifre_hashle("Gizli-12345"))
        r = self.client().post("/giris", data={"user": "eski.yonetici", "password": "Gizli-12345"},
                               follow_redirects=False)
        self.assertEqual(r.status_code, 401)
        self.assertNotIn(auth.MANAGER_COOKIE, r.cookies)
        self.assertEqual(self.attempts()[0]["result"], "kayitsiz")

    def test_old_manager_login_form_goes_to_single_login(self):
        r = self.client().post("/hastane/login", data={"user": "x", "password": "y"}, follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/giris"))

    def test_corporate_email_is_logged_as_redirected(self):
        r = self.client().post("/giris", data={"user": "dr.ali@mlpcare.com"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertIn("/auth/microsoft/start", r.headers["location"])
        self.assertEqual(self.attempts()[0]["result"], "yonlendirildi")

    def test_microsoft_return_logs_success_and_rejection(self):
        db.doctor_account_create("dr.veli@mlpcare.com", "Dr. Veli", self.hid, auth.sifre_hashle("x" * 20))
        for email, oid in (("dr.veli@mlpcare.com", "oid-1"), ("yabanci@mlpcare.com", "oid-2")):
            claim = {"tid": TENANT, "oid": oid, "preferred_username": email, "name": "Dr"}
            with patch.object(sso, "tamamla", return_value=(claim, {"next": "/panel", "app": None})):
                self.client().get(sso.CALLBACK_PATH + "?code=x&state=y", follow_redirects=False)
        rows = {item["email"]: item for item in self.attempts()}
        self.assertEqual(rows["dr.veli@mlpcare.com"]["result"], "basarili")
        self.assertEqual(rows["dr.veli@mlpcare.com"]["hospital"], "Kurum Hastanesi")
        self.assertEqual(rows["yabanci@mlpcare.com"]["result"], "reddedildi")
        self.assertTrue(rows["yabanci@mlpcare.com"]["detail"])

    def test_extension_and_mobile_never_get_a_password_step(self):
        c = self.client()
        r = c.get("/api/v1/mobile/auth/method", params={"username": "ahmet@gmail.com"}).json()
        self.assertEqual(r["method"], "kayitsiz")
        self.assertIn("kayıtlı değil", r["message"])
        self.assertEqual(c.get("/api/v1/mobile/auth/method", params={"username": "a@mlpcare.com"}).json()["method"],
                         "microsoft")
        # Eski eklenti şifre kutusunu gösterse de şifreyle girilmez.
        login = c.post("/api/v1/mobile/auth/login", json={"username": "x", "password": "y",
                                                         "client_type": "extension"})
        self.assertEqual(login.status_code, 401)
        self.assertIn("kayıtlı değil", login.json()["detail"])
        self.assertEqual(self.attempts()[0]["client"], "eklenti")

    def test_sso_lookup_gives_tenant_and_consent_link_before_save(self):
        yeni_kiraci = "11111111-2222-3333-4444-555555555555"
        with patch.object(sso, "kiraci_bul", side_effect=lambda v: {"hastane.com.tr": yeni_kiraci,
                                                                    "mlpcare.com": TENANT}[v]),                 patch.object(config, "MICROSOFT_CLIENT_ID", "app-id"):
            self.assertEqual(self.client().get("/admin/api/yonetim/sso-lookup",
                                               params={"domain": "hastane.com.tr"}).status_code, 401)
            data = self.admin.get("/admin/api/yonetim/sso-lookup", params={"domain": " Ali@Hastane.com.tr "}).json()
            self.assertEqual((data["domain"], data["tenant_id"]), ("hastane.com.tr", yeni_kiraci))
            self.assertIn(f"/{yeni_kiraci}/adminconsent?client_id=app-id", data["consent_url"])
            self.assertEqual(data["same_tenant"], [])
            db.hospital_save({"name": "MLP Hastane", "login_mode": "microsoft", "sso_tenant_id": TENANT,
                              "sso_domain": "mlpcare.com"})
            self.assertEqual(self.admin.get("/admin/api/yonetim/sso-lookup",
                                            params={"domain": "mlpcare.com"}).json()["same_tenant"], ["Kurum Hastanesi", "MLP Hastane"])
        with patch.object(sso, "kiraci_bul", return_value=sso.CONSUMER_TENANT):
            self.assertEqual(self.admin.get("/admin/api/yonetim/sso-lookup",
                                            params={"domain": "gmail.com"}).status_code, 400)

    def test_login_attempts_are_admin_only_and_filterable(self):
        self.client().post("/giris", data={"user": "a@gmail.com"})
        self.client().post("/giris", data={"user": "b@mlpcare.com"}, follow_redirects=False)
        self.assertEqual(self.client().get("/admin/api/yonetim/login-attempts").status_code, 401)
        only = self.admin.get("/admin/api/yonetim/login-attempts", params={"result": "kayitsiz"}).json()["items"]
        self.assertEqual([i["email"] for i in only], ["a@gmail.com"])
        found = self.admin.get("/admin/api/yonetim/login-attempts", params={"q": "MLPCARE"}).json()["items"]
        self.assertEqual([i["email"] for i in found], ["b@mlpcare.com"])
        self.assertIn('data-tab="logins"', self.admin.get("/admin/yonetim").text)

    def test_old_attempts_are_pruned(self):
        db.login_attempt_add("eski@gmail.com", "kayitsiz")
        with db._conn() as c:
            c.execute("UPDATE login_attempts SET at=?",
                      ((datetime.now() - timedelta(days=db.LOGIN_ATTEMPT_DAYS + 2)).isoformat(),))
        db.login_attempt_add("yeni@gmail.com", "kayitsiz")
        self.assertEqual([i["email"] for i in db.login_attempt_list()], ["yeni@gmail.com"])


@pytest.mark.real_accounts
class LiveVisitTests(_Base):
    def setUp(self):
        super().setUp()
        self.doc = "dr.canli@mlpcare.com"
        db.doctor_account_create(self.doc, "Dr. Canlı", self.hid, auth.sifre_hashle("x" * 20))
        db.manager_create("bashekim@mlpcare.com", "Başhekim", self.hid, "!sso")
        self.doctor = self.client()
        self.doctor.cookies.set(auth.COOKIE, auth.token_uret(self.doc, "doctor"))
        self.manager = self.client()
        self.manager.cookies.set(auth.MANAGER_COOKIE, auth.token_uret("bashekim@mlpcare.com", "manager"))

    def live(self):
        return self.manager.get("/hastane/api/live").json()["items"]

    def test_recording_then_cancel(self):
        self.assertEqual(self.live(), [])
        r = self.doctor.post("/doctor/api/live", json={"state": "recording", "patient": "Polat Ö. · V-8"})
        self.assertEqual(r.status_code, 200)
        item = self.live()[0]
        self.assertEqual((item["doctor"], item["state"], item["patient"], item["client"]),
                         ("Dr. Canlı", "recording", "Polat Ö. · V-8", "web"))
        self.doctor.post("/doctor/api/live", json={"state": "idle"})
        self.assertEqual(self.live(), [])

    def test_upload_and_report_move_the_state(self):
        self.doctor.post("/doctor/api/live", json={"state": "recording", "patient": "Hasta"})
        main._live_mark(self.doc, "processing")
        item = self.live()[0]
        self.assertEqual((item["state"], item["patient"]), ("processing", "Hasta"))
        # Analizdeyken "idle" (ör. sayfa kapandı) durumu silmez.
        self.doctor.post("/doctor/api/live", json={"state": "idle"})
        self.assertEqual(self.live()[0]["state"], "processing")
        main._live_mark(self.doc, "done", record_id=77)
        self.assertEqual((self.live()[0]["state"], self.live()[0]["record_id"]), ("done", 77))

    def test_stale_heartbeat_disappears(self):
        self.doctor.post("/doctor/api/live", json={"state": "recording"})
        with db._conn() as c:
            c.execute("UPDATE live_sessions SET updated_at=?",
                      ((datetime.now() - timedelta(seconds=db.LIVE_TTL["recording"] + 5)).isoformat(),))
        self.assertEqual(self.live(), [])

    def test_other_hospital_does_not_see_it(self):
        other = db.hospital_save({"name": "Başka", "login_mode": "microsoft", "sso_domain": "baska.com",
                                  "active": True})
        db.manager_create("diger@baska.com", "Diğer", other, "!sso")
        c = self.client()
        c.cookies.set(auth.MANAGER_COOKIE, auth.token_uret("diger@baska.com", "manager"))
        self.doctor.post("/doctor/api/live", json={"state": "recording"})
        self.assertEqual(c.get("/hastane/api/live").json()["items"], [])
        self.assertEqual(len(self.live()), 1)

    def test_bad_state_is_rejected_and_doctor_login_required(self):
        self.assertEqual(self.doctor.post("/doctor/api/live", json={"state": "done"}).status_code, 422)
        self.assertEqual(self.client().post("/doctor/api/live", json={"state": "recording"}).status_code, 401)


class DataLevelTests(unittest.TestCase):
    def test_level_is_normalised(self):
        self.assertEqual(llm.veri_seviyesi({"seviye": "s2", "gerekce": " Özgeçmiş var. ", "eksikler": ["Vital"]}),
                         {"seviye": "S2", "gerekce": "Özgeçmiş var.", "eksikler": ["Vital"]})
        self.assertIsNone(llm.veri_seviyesi({"seviye": "S4"}))
        self.assertIsNone(llm.veri_seviyesi(None))

    def test_level_is_saved_on_the_record(self):
        body = main.AnalyzeIn(transcript="Doktor: Merhaba", metadata={"api_user": "dr", "api_role": "doctor"})
        result = {"hasta": {}, "doktor": {}, "yonetim": {}, "comed": {},
                  "veri_seviyesi": {"seviye": "S1", "gerekce": "Yalnız şikayet", "eksikler": []}}
        kid = main._store_analysis(body, "Doktor: Merhaba", result)["kayit_id"]
        self.assertEqual(db.getir(kid)["metadata"]["veri_seviyesi"]["seviye"], "S1")


if __name__ == "__main__":
    unittest.main()


def test_card_refresh_not_blocked_by_plain_key_presses():
    """2 Aralık: aktarım sırasında basılan Ctrl/ok tuşu kartın yenilenmesini engelliyordu."""
    js = Path("comed_bridge_extension/content.js").read_text(encoding="utf-8")
    assert 'document.addEventListener("keydown", markUserInput' not in js
    assert 'document.addEventListener("input", markUserInput, true)' in js
    assert 't.closest("#onenotes-comed-bridge, #onenotes-ghost")' in js
    # Yenilenmediyse balonda uyarı görünür, "Aktarım bitti" üstüne yazılmaz.
    assert "kart yenilenmedi: kartta kaydedilmemiş yazınız var" in js
