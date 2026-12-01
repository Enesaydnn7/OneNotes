"""Kurumsal giriş (LDAP / AD): şifre bizde durmaz, hesap kontrolü yine bizde."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import db
import ldap_auth
import main

H = {"X-OneNotes-Console": "1"}
LDAP = {"login_mode": "ldap", "ldap_url": "ldaps://dc01.mlpcare.com:636",
        "ldap_user_format": "{user}@mlpcare.com", "ldap_base_dn": "DC=mlpcare,DC=com"}
# Sahte dizin: kullanıcı -> (şifre, görünen ad)
DIRECTORY = {"enes.aydin1": ("Dizin-Sifresi-1", "Enes Aydın"),
             "ayse.yilmaz": ("Ayse-Sifre-2", "Prof. Dr. Ayşe Yılmaz")}


def fake_directory(settings, user, password):
    user = user.lower()
    if user not in DIRECTORY or DIRECTORY[user][0] != password:
        return {"ok": False, "reason": "credentials"}
    if settings.get("group") == "OneNotes-Doktorlar" and user != "enes.aydin1":
        return {"ok": False, "reason": "group"}
    return {"ok": True, "display_name": DIRECTORY[user][1], "mail": f"{user}@mlpcare.com"}


@pytest.mark.real_accounts
class LdapLoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "ldap.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.directory = patch.object(ldap_auth, "dogrula", side_effect=fake_directory)
        self.calls = self.directory.start()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.directory.stop()
        self.db_patch.stop()
        self.tmp.cleanup()

    # ------------------------------------------------------------ yardımcılar
    def client(self) -> TestClient:
        client = TestClient(main.app)
        self.clients.append(client)
        return client

    def hospital(self, name="MLP Göztepe", **extra) -> int:
        body = {"name": name, "comed_web_base": "https://goztepe.comed.mlpcare.com/tr-tr/medical",
                **LDAP, **extra}
        response = self.admin.post("/admin/api/yonetim/hospitals", json=body, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def add_doctor(self, hospital_id, username, name="Enes Aydın"):
        return self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hospital_id, "display_name": name, "username": username})

    def panel_login(self, user, password):
        return self.client().post("/doctor/login", data={"user": user, "password": password},
                                  follow_redirects=False)

    def api_login(self, user, password):
        return self.client().post("/api/v1/mobile/auth/login", json={
            "username": user, "password": password, "client_type": "extension"})

    # ------------------------------------------------------------ ayarlar
    def test_ldap_settings_are_validated_and_hidden_from_managers(self):
        bad = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                              json={"name": "Eksik", "login_mode": "ldap"})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("LDAP adresi", bad.json()["detail"])
        plain = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                                json={"name": "Düz", **LDAP, "ldap_url": "http://dc01:389"})
        self.assertEqual(plain.status_code, 400)
        no_user = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                                  json={"name": "Biçimsiz", **LDAP, "ldap_user_format": "mlpcare"})
        self.assertEqual(no_user.status_code, 400)

        hid = self.hospital()
        stored = db.hospital_get(hid)
        self.assertEqual(stored["login_mode"], "ldap")
        self.assertEqual(stored["ldap_url"], "ldaps://dc01.mlpcare.com:636")
        # Eski istemci alanları göndermezse ayar silinmez.
        update = self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H,
                                json={"name": "MLP Göztepe", "seat_limit": 5})
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(db.hospital_get(hid)["login_mode"], "ldap")

        manager = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                  json={"display_name": "Bilgi İşlem"}).json()
        mc = self.client()
        # Kurum girişli hastanede yönetici şifreyle giremez (1 Aralık); kurum oturumu açılmış gibi.
        mc.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(manager["username"], "manager"))
        hospital = mc.get("/hastane/api/overview").json()["hospitals"][0]
        self.assertEqual(hospital["login_mode"], "ldap")
        self.assertNotIn("ldap_url", hospital)
        self.assertNotIn("ldap_ca_pem", hospital)

    def test_ldap_test_endpoint_reports_without_logging_anyone_in(self):
        hid = self.hospital()
        with patch.object(ldap_auth, "baglanti_testi", return_value="TLS tamam"):
            ok = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/ldap-test", headers=H)
        self.assertEqual(ok.json(), {"ok": True, "message": "TLS tamam"})
        with patch.object(ldap_auth, "baglanti_testi", side_effect=ldap_auth.DizinHatasi("zaman aşımı")):
            down = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/ldap-test", headers=H)
        self.assertEqual(down.json(), {"ok": False, "message": "zaman aşımı"})
        self.assertEqual(self.client().post(f"/admin/api/yonetim/hospitals/{hid}/ldap-test",
                                            headers=H).status_code, 401)

    # ------------------------------------------------------------ hesap açma
    def test_ldap_doctor_gets_no_password_and_username_is_normalized(self):
        hid = self.hospital()
        created = self.add_doctor(hid, "MLPCARE\\Enes.Aydin1")
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()
        self.assertEqual(body["username"], "enes.aydin1")
        self.assertIsNone(body["password"])
        self.assertEqual(body["login"], "ldap")
        self.assertEqual(db.doctor_account_get("enes.aydin1", with_hash=True)["password_hash"],
                         auth.LDAP_PASSWORD_HASH)
        self.assertEqual(self.add_doctor(hid, "").status_code, 400)
        self.assertEqual(self.add_doctor(hid, "enes.aydin1@mlpcare.com").status_code, 409)
        reset = self.admin.post("/admin/api/yonetim/doctors/enes.aydin1/reset-password", headers=H)
        self.assertEqual(reset.status_code, 409)
        self.assertIn("kurumsal", reset.json()["detail"])

    def test_bulk_ldap_doctors_need_usernames(self):
        hid = self.hospital()
        response = self.admin.post("/admin/api/yonetim/doctors/bulk", headers=H, json={
            "hospital_id": hid, "names": "Prof. Dr. Ayşe Yılmaz; ayse.yilmaz\nenes.aydin1"})
        self.assertEqual(response.status_code, 200, response.text)
        items = response.json()["items"]
        self.assertEqual([i["username"] for i in items], ["ayse.yilmaz", "enes.aydin1"])
        self.assertEqual(items[0]["display_name"], "Prof. Dr. Ayşe Yılmaz")
        self.assertTrue(all(i["password"] is None for i in items))
        bad = self.admin.post("/admin/api/yonetim/doctors/bulk", headers=H, json={
            "hospital_id": hid, "names": "Dr. Mehmet Kaya"})
        self.assertEqual(bad.status_code, 400)

    # ------------------------------------------------------------ giriş
    def test_doctor_logs_in_with_directory_password_in_any_name_form(self):
        hid = self.hospital()
        self.add_doctor(hid, "enes.aydin1", name="enes.aydin1")
        for typed in ("enes.aydin1", "Enes.Aydin1@mlpcare.com", "MLPCARE\\enes.aydin1"):
            response = self.panel_login(typed, "Dizin-Sifresi-1")
            self.assertEqual(response.status_code, 303, (typed, response.text))
            session = auth.token_bilgisi(response.cookies.get(auth.COOKIE))
            self.assertEqual(session["user"], "enes.aydin1")
        # Kullanıcı adıyla açılan hesaba dizindeki ad yazılır.
        self.assertEqual(db.doctor_account_get("enes.aydin1")["display_name"], "Enes Aydın")
        api = self.api_login("MLPCARE\\Enes.Aydin1", "Dizin-Sifresi-1")
        self.assertEqual(api.status_code, 200, api.text)
        self.assertEqual(api.json()["user"]["username"], "enes.aydin1")
        self.assertEqual(api.json()["user"]["display_name"], "Enes Aydın")
        info = auth.api_token_bilgisi(api.json()["access_token"])
        self.assertEqual((info["user"], info["role"]), ("enes.aydin1", "doctor"))
        # Şifre yalnız dizine gider; bizde hiçbir yerde durmaz.
        self.assertNotIn("Dizin-Sifresi-1", str(db.doctor_account_get("enes.aydin1", with_hash=True)))

    def test_admin_given_name_is_not_overwritten(self):
        hid = self.hospital()
        self.add_doctor(hid, "ayse.yilmaz", name="Dr. Ayşe Y.")
        self.assertEqual(self.panel_login("ayse.yilmaz", "Ayse-Sifre-2").status_code, 303)
        self.assertEqual(db.doctor_account_get("ayse.yilmaz")["display_name"], "Dr. Ayşe Y.")

    def test_wrong_password_counts_and_locks(self):
        hid = self.hospital()
        self.add_doctor(hid, "enes.aydin1")
        for _ in range(auth.LOGIN_MAX_FAILURES):
            response = self.panel_login("enes.aydin1", "yanlis")
            self.assertEqual(response.status_code, 401)
            self.assertIn("hatalı", response.text)
        locked = self.panel_login("enes.aydin1", "Dizin-Sifresi-1")
        self.assertEqual(locked.status_code, 401)
        self.assertIn("5 dakika", locked.text)

    def test_directory_down_is_not_a_wrong_password(self):
        hid = self.hospital()
        self.add_doctor(hid, "enes.aydin1")
        with patch.object(ldap_auth, "dogrula", side_effect=ldap_auth.DizinHatasi("timeout")):
            for _ in range(auth.LOGIN_MAX_FAILURES + 1):
                response = self.api_login("enes.aydin1", "Dizin-Sifresi-1")
                self.assertEqual(response.status_code, 401)
                self.assertIn("dizinine", response.json()["detail"])
        self.assertEqual(self.api_login("enes.aydin1", "Dizin-Sifresi-1").status_code, 200)

    def test_group_membership_is_enforced(self):
        hid = self.hospital(ldap_group="OneNotes-Doktorlar")
        self.add_doctor(hid, "ayse.yilmaz")
        response = self.panel_login("ayse.yilmaz", "Ayse-Sifre-2")
        self.assertEqual(response.status_code, 401)
        self.assertIn("grubunda", response.text)

    def test_we_still_control_the_account(self):
        hid = self.hospital()
        self.add_doctor(hid, "enes.aydin1")
        token = self.api_login("enes.aydin1", "Dizin-Sifresi-1").json()["access_token"]
        self.admin.post("/admin/api/yonetim/doctors/enes.aydin1/active", headers=H, json={"active": False})
        self.assertIsNone(auth.api_token_bilgisi(token))
        closed = self.panel_login("enes.aydin1", "Dizin-Sifresi-1")
        self.assertEqual(closed.status_code, 401)
        self.assertIn("kapalı", closed.text)
        # Dizinde olan ama bizde hesabı olmayan kişi giremez (kendiliğinden katılım kapalı).
        stranger = self.panel_login("ayse.yilmaz", "Ayse-Sifre-2")
        self.assertEqual(stranger.status_code, 401)
        self.assertIsNone(db.doctor_account_get("ayse.yilmaz"))
        # Hastane şifreli girişe dönerse kurumsal hesap OneNotes şifresiyle açılamaz.
        self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H,
                       json={"name": "MLP Göztepe", "login_mode": "password"})
        self.admin.post("/admin/api/yonetim/doctors/enes.aydin1/active", headers=H, json={"active": True})
        self.assertEqual(self.panel_login("enes.aydin1", auth.LDAP_PASSWORD_HASH).status_code, 401)

    def test_auto_join_creates_closed_pending_account_until_approved(self):
        hid = self.hospital(ldap_auto_join=True, seat_limit=1)
        first = self.api_login("Ayse.Yilmaz@mlpcare.com", "Ayse-Sifre-2")
        self.assertEqual(first.status_code, 401)
        self.assertIn("onayını bekliyor", first.json()["detail"])
        account = db.doctor_account_get("ayse.yilmaz")
        self.assertEqual((account["active"], account["pending"], account["hospital_id"]), (False, True, hid))
        self.assertEqual(account["display_name"], "Prof. Dr. Ayşe Yılmaz")
        again = self.api_login("ayse.yilmaz", "Ayse-Sifre-2")
        self.assertIn("onayını bekliyor", again.json()["detail"])
        # Yanlış şifre hesap açtırmaz.
        self.assertEqual(self.api_login("enes.aydin1", "yanlis").status_code, 401)
        self.assertIsNone(db.doctor_account_get("enes.aydin1"))

        manager = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                  json={"display_name": "Başhekim"}).json()
        mc = self.client()
        # Kurum girişli hastanede yönetici şifreyle giremez (1 Aralık); kurum oturumu açılmış gibi.
        mc.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(manager["username"], "manager"))
        doctors = mc.get("/hastane/api/overview").json()["doctors"]
        self.assertEqual([(d["username"], d["pending"]) for d in doctors], [("ayse.yilmaz", True)])
        approve = mc.post("/hastane/api/doctors/ayse.yilmaz/active", headers=H, json={"active": True})
        self.assertEqual(approve.status_code, 200, approve.text)
        self.assertFalse(db.doctor_account_get("ayse.yilmaz")["pending"])
        self.assertEqual(self.api_login("ayse.yilmaz", "Ayse-Sifre-2").status_code, 200)
        actions = [json.loads(i["detail"] or "{}").get("action")
                   for i in db.activity_list(hospital_id=hid, kind="admin")]
        self.assertIn("doctor.ldap_join", actions)
        self.assertIn("doctor.approve", actions)

        # Koltuk doluyken ikinci kişi onaylanamaz.
        self.api_login("enes.aydin1", "Dizin-Sifresi-1")
        full = mc.post("/hastane/api/doctors/enes.aydin1/active", headers=H, json={"active": True})
        self.assertEqual(full.status_code, 409)
        reject = mc.post("/hastane/api/doctors/enes.aydin1/active", headers=H, json={"active": False})
        self.assertEqual(reject.status_code, 200)
        self.assertFalse(db.doctor_account_get("enes.aydin1")["pending"])
        self.assertIn("kapalı", self.api_login("enes.aydin1", "Dizin-Sifresi-1").json()["detail"])

    def test_auto_join_needs_a_single_hospital_per_directory(self):
        self.hospital("MLP Göztepe", ldap_auto_join=True)
        self.hospital("MLP Bahçelievler", ldap_auto_join=True)
        response = self.api_login("ayse.yilmaz", "Ayse-Sifre-2")
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(db.doctor_account_get("ayse.yilmaz"))

    def test_password_doctors_are_unaffected(self):
        hid = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                              json={"name": "Şifreli Hastane"}).json()["id"]
        created = self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": "Dr. Ali Veli"}).json()
        self.assertTrue(created["password"])
        self.assertEqual(self.panel_login(created["username"], created["password"]).status_code, 303)
        self.calls.assert_not_called()


class LdapModuleTests(unittest.TestCase):
    SETTINGS = {"url": "ldaps://10.255.255.1:636", "user_format": "{user}@mlpcare.com",
                "base_dn": "", "group": "", "ca_pem": ""}

    def test_empty_password_never_reaches_the_directory(self):
        # Boş şifre LDAP'ta anonim giriş sayılıp başarılı döner; sunucuya hiç gitmemeli.
        with patch.object(ldap_auth, "_open", side_effect=AssertionError("bağlanmamalı")):
            self.assertEqual(ldap_auth.dogrula(self.SETTINGS, "enes.aydin1", ""),
                             {"ok": False, "reason": "credentials"})
            self.assertEqual(ldap_auth.dogrula(self.SETTINGS, "x)(uid=*", "sifre"),
                             {"ok": False, "reason": "credentials"})

    def test_settings_and_names(self):
        self.assertIsNone(ldap_auth.ayar({**LDAP, "login_mode": "password"}))
        self.assertIsNone(ldap_auth.ayar({**LDAP, "ldap_user_format": "mlpcare"}))
        self.assertEqual(ldap_auth.ayar(LDAP)["url"], "ldaps://dc01.mlpcare.com:636")
        self.assertEqual(ldap_auth.alan_adi("{user}@mlpcare.com"), "mlpcare.com")
        self.assertEqual(ldap_auth.alan_adi("MLPCARE\\{user}"), "mlpcare")
        self.assertTrue(ldap_auth.adres_gecerli("ldap://dc01.mlpcare.com"))
        self.assertFalse(ldap_auth.adres_gecerli("http://dc01.mlpcare.com"))
        self.assertTrue(ldap_auth._in_group(["CN=OneNotes-Doktorlar,OU=Gruplar,DC=mlpcare,DC=com"],
                                            "OneNotes-Doktorlar"))
        self.assertTrue(ldap_auth._in_group(["CN=X,DC=mlpcare,DC=com"], "cn=x,dc=mlpcare,dc=com"))
        self.assertFalse(ldap_auth._in_group(["CN=Hemşireler,DC=mlpcare,DC=com"], "OneNotes-Doktorlar"))

    def test_unreachable_directory_raises(self):
        with patch.object(ldap_auth, "TIMEOUT_SECONDS", 1):
            with self.assertRaises(ldap_auth.DizinHatasi):
                ldap_auth.baglanti_testi(self.SETTINGS)
