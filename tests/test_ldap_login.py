"""Kurumsal giriş (LDAP / AD): doktor kurum e-postası + hastane şifresiyle girer.

2 Aralık: hastane Microsoft ya da LDAP seçer. LDAP'ta hesap kurum e-postasıyla
durur; giriş ekranı e-postanın alan adından hastaneyi bulur ve "Hastane şifreniz"
kutusunu açar. Şifre bizde durmaz, yalnız hastanenin dizinine sorulur; hesabı
açıp kapatmak yine bizde ve hastane yöneticisinde.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import config
import db
import ldap_auth
import main
import sso

H = {"X-OneNotes-Console": "1"}
DOMAIN = "poc-hastane.com.tr"
LDAP = {"login_mode": "ldap", "ldap_url": "ldaps://dc01.poc-hastane.local:636",
        "ldap_user_format": "{email}", "ldap_base_dn": "DC=poc,DC=local", "sso_domain": DOMAIN}
ENES = f"enes.aydin@{DOMAIN}"
AYSE = f"ayse.yilmaz@{DOMAIN}"
# Sahte dizin: e-posta -> (şifre, görünen ad)
DIRECTORY = {ENES: ("Dizin-Sifresi-1", "Enes Aydın"),
             AYSE: ("Ayse-Sifre-2", "Prof. Dr. Ayşe Yılmaz")}


def fake_directory(settings, email, password):
    email = email.lower()
    if email not in DIRECTORY or DIRECTORY[email][0] != password:
        return {"ok": False, "reason": "credentials"}
    if settings.get("group") == "OneNotes-Doktorlar" and email != ENES:
        return {"ok": False, "reason": "group"}
    return {"ok": True, "display_name": DIRECTORY[email][1], "mail": email, "groups": ["Doktorlar"]}


@pytest.mark.real_accounts
class LdapLoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "ldap.db"))
        self.db_patch.start()
        # Canlıdaki gibi: OneNotes şifresiyle giriş kapalı; yalnız kurum hesapları.
        self.pw_patch = patch.object(config, "PASSWORD_LOGIN", False)
        self.pw_patch.start()
        self.sso_patch = patch.object(sso, "etkin", return_value=True)
        self.sso_patch.start()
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
        self.sso_patch.stop()
        self.pw_patch.stop()
        self.db_patch.stop()
        self.tmp.cleanup()

    # ------------------------------------------------------------ yardımcılar
    def client(self) -> TestClient:
        client = TestClient(main.app)
        self.clients.append(client)
        return client

    def hospital(self, name="POC Hastanesi", **extra) -> int:
        body = {"name": name, "comed_web_base": "https://poc.comed.mlpcare.com/tr-tr/medical", **LDAP, **extra}
        response = self.admin.post("/admin/api/yonetim/hospitals", json=body, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def add_doctor(self, hospital_id, email):
        return self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hospital_id, "email": email})

    def panel_login(self, user, password, client=None):
        return (client or self.client()).post("/giris", data={"user": user, "password": password},
                                              follow_redirects=False)

    def api_login(self, user, password):
        return self.client().post("/api/v1/mobile/auth/login", json={
            "username": user, "password": password, "client_type": "extension"})

    # ------------------------------------------------------------ ayarlar
    def test_settings_are_validated(self):
        bad = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                              json={"name": "Eksik", "login_mode": "ldap", "sso_domain": DOMAIN})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("LDAP adresi", bad.json()["detail"])
        for broken in ({"ldap_url": "http://dc01:389"}, {"ldap_user_format": "poc"},
                       {"ldap_user_format": "{user}{email}"}, {"sso_domain": ""}, {"sso_domain": "poc"}):
            response = self.admin.post("/admin/api/yonetim/hospitals", headers=H,
                                       json={"name": "Bozuk", **LDAP, **broken})
            self.assertEqual(response.status_code, 400, (broken, response.text))
        hid = self.hospital()
        stored = db.hospital_get(hid)
        self.assertEqual((stored["login_mode"], stored["sso_domain"], stored["sso_tenant_id"]),
                         ("ldap", DOMAIN, ""))
        # Eski istemci alanları göndermezse ayar silinmez.
        update = self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H,
                                json={"name": "POC Hastanesi", "seat_limit": 5})
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(db.hospital_get(hid)["login_mode"], "ldap")
        # "ali@poc-hastane.com.tr" yazılsa da alan adı alınır; LDAP'ta Microsoft'a sorulmaz.
        with patch.object(sso, "kiraci_bul", side_effect=AssertionError("sorulmamalı")):
            self.assertEqual(self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H, json={
                "name": "POC Hastanesi", "sso_domain": f"ali@{DOMAIN.upper()}"}).status_code, 200)
        self.assertEqual(db.hospital_get(hid)["sso_domain"], DOMAIN)

    def test_same_domain_can_be_microsoft_in_one_hospital_and_ldap_in_another(self):
        """2 Aralık: @mlpcare.com Göztepe'de Entra, devarge'da LDAP. Giriş ekranı önce hesaba bakar."""
        tenant = "11111111-2222-3333-4444-555555555555"
        with patch.object(sso, "kiraci_bul", return_value=tenant):
            ms = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={
                "name": "Göztepe (Entra)", "login_mode": "microsoft", "sso_domain": DOMAIN})
        self.assertEqual(ms.status_code, 200, ms.text)
        ldap_id = self.hospital("devarge (LDAP)")
        self.assertEqual(self.add_doctor(ldap_id, ENES).status_code, 200)
        self.assertEqual(self.add_doctor(ms.json()["id"], AYSE).status_code, 200)
        method = lambda u: self.client().get("/api/v1/mobile/auth/method", params={"username": u}).json()["method"]
        self.assertEqual(method(ENES.upper()), "ldap")
        self.assertEqual(method(AYSE), "microsoft")
        self.assertEqual(method(f"hesapsiz@{DOMAIN}"), "microsoft")
        self.assertEqual(method("biri@gmail.com"), "kayitsiz")
        # LDAP doktoru hastane şifresiyle girer; Entra doktoru şifreyle giremez.
        self.assertEqual(self.api_login(ENES, "Dizin-Sifresi-1").status_code, 200)
        self.assertEqual(self.api_login(AYSE, "Ayse-Sifre-2").status_code, 401)
        # LDAP doktoru Microsoft'tan dönse de Entra hastanesine giremez.
        account, problem = auth.kurum_hesabi_girisi({"tid": tenant, "oid": "x", "preferred_username": ENES})
        self.assertIsNone(account)
        self.assertIn("başka bir kurumda", problem)
        # Yönetici de hesabına göre yönlenir.
        self.admin.post(f"/admin/api/yonetim/hospitals/{ldap_id}/managers", headers=H,
                        json={"username": f"bashekim@{DOMAIN}"})
        self.assertEqual(method(f"bashekim@{DOMAIN}"), "ldap")

    def test_manager_sees_domain_but_not_directory_settings(self):
        hid = self.hospital()
        manager = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                  json={"username": f"bilgi.islem@{DOMAIN}"})
        self.assertEqual(manager.status_code, 200, manager.text)
        self.assertEqual((manager.json()["login"], manager.json()["password"]), ("ldap", None))
        mc = self.client()
        mc.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(f"bilgi.islem@{DOMAIN}", "manager"))
        hospital = mc.get("/hastane/api/overview").json()["hospitals"][0]
        self.assertEqual((hospital["login_mode"], hospital["sso_domain"]), ("ldap", DOMAIN))
        for secret in ("ldap_url", "ldap_ca_pem", "ldap_base_dn", "ldap_group"):
            self.assertNotIn(secret, hospital)
        # Başka alan adındaki yönetici eklenemez; şifre sıfırlama yok.
        other = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                json={"username": "biri@gmail.com"})
        self.assertEqual(other.status_code, 400)
        reset = self.admin.post(f"/admin/api/yonetim/managers/bilgi.islem@{DOMAIN}/reset-password", headers=H)
        self.assertEqual(reset.status_code, 409)

    def test_try_endpoint_checks_connection_and_user_without_logging_in(self):
        hid = self.hospital()
        form = {k: v for k, v in LDAP.items() if k.startswith("ldap_")}
        with patch.object(ldap_auth, "kesif", return_value={"message": "TLS tamam", "base_dn": "DC=poc,DC=local"}):
            ok = self.admin.post("/admin/api/yonetim/ldap-test", headers=H, json=form)
        self.assertEqual(ok.json(), {"ok": True, "message": "TLS tamam", "base_dn": "DC=poc,DC=local"})
        with patch.object(ldap_auth, "kesif", side_effect=ldap_auth.DizinHatasi("zaman aşımı")):
            down = self.admin.post("/admin/api/yonetim/ldap-test", headers=H, json=form)
        self.assertEqual(down.json(), {"ok": False, "message": "zaman aşımı"})
        user = self.admin.post("/admin/api/yonetim/ldap-test", headers=H,
                               json={**form, "hospital_id": hid, "email": ENES.upper(), "password": "Dizin-Sifresi-1"})
        body = user.json()
        self.assertTrue(body["ok"], body)
        self.assertEqual((body["display_name"], body["bind"]), ("Enes Aydın", ENES))
        self.assertNotIn(auth.COOKIE, user.cookies)
        wrong = self.admin.post("/admin/api/yonetim/ldap-test", headers=H,
                                json={**form, "email": AYSE, "password": "yanlis"}).json()
        self.assertFalse(wrong["ok"])
        # Şifre hiçbir kayda yazılmaz.
        dump = json.dumps(db.activity_list(limit=50), ensure_ascii=False)
        self.assertIn("ldap.user_test", dump)
        self.assertNotIn("Dizin-Sifresi-1", dump)
        self.assertNotIn("yanlis", dump)
        # Yalnız admin.
        for client in (self.client(),):
            self.assertEqual(client.post("/admin/api/yonetim/ldap-test", headers=H, json=form).status_code, 401)
        self.assertEqual(self.admin.post("/admin/api/yonetim/ldap-test", headers=H,
                                         json={**form, "ldap_url": "http://x"}).status_code, 400)

    def test_user_format_and_base_dn_are_found_automatically(self):
        """Biçim ve arama kökü boş: kök dizinden okunur, biçimler sırayla denenir."""
        def ad(settings, email, password):
            ok = settings["user_format"] == "POC\{user}" and password == "Dizin-Sifresi-1"
            return {"ok": True, "display_name": "Enes Aydın", "mail": email, "groups": []} if ok                 else {"ok": False, "reason": "credentials"}
        form = {"ldap_url": "ldaps://dc01.poc.local:636"}
        with patch.object(ldap_auth, "kesif", return_value={"message": "", "base_dn": "DC=poc,DC=local"}),                 patch.object(ldap_auth, "dogrula", side_effect=ad) as calls:
            body = self.admin.post("/admin/api/yonetim/ldap-test", headers=H,
                                   json={**form, "email": ENES, "password": "Dizin-Sifresi-1"}).json()
            self.assertTrue(body["ok"], body)
            self.assertEqual((body["user_format"], body["base_dn"]), ("POC\{user}", "DC=poc,DC=local"))
            tried = [c.args[0]["user_format"] for c in calls.call_args_list]
            self.assertEqual(tried, ["{email}", "{user}@poc.local", "POC\{user}"])
            wrong = self.admin.post("/admin/api/yonetim/ldap-test", headers=H,
                                    json={**form, "email": ENES, "password": "yanlis"}).json()
        self.assertFalse(wrong["ok"])
        self.assertIn("hiçbiri tutmadı", wrong["message"])

    # ------------------------------------------------------------ hesap açma
    def test_doctors_are_added_by_email_in_the_hospital_domain(self):
        hid = self.hospital()
        created = self.add_doctor(hid, ENES.upper())
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()
        self.assertEqual((body["username"], body["password"]), (ENES, None))
        self.assertEqual(db.doctor_account_get(ENES, with_hash=True)["password_hash"], auth.LDAP_PASSWORD_HASH)
        wrong = self.add_doctor(hid, "ali.veli@baska-hastane.com")
        self.assertEqual(wrong.status_code, 400)
        self.assertIn(DOMAIN, wrong.json()["detail"])
        self.assertEqual(self.add_doctor(hid, ENES).status_code, 409)
        reset = self.admin.post(f"/admin/api/yonetim/doctors/{ENES}/reset-password", headers=H)
        self.assertEqual(reset.status_code, 409)
        bulk = self.admin.post("/admin/api/yonetim/doctors/bulk", headers=H, json={
            "hospital_id": hid, "names": f"{AYSE}\nmehmet.kaya@{DOMAIN}"})
        self.assertEqual(bulk.status_code, 200, bulk.text)
        self.assertTrue(all(i["password"] is None for i in bulk.json()["items"]))

    # ------------------------------------------------------------ giriş
    def test_login_page_asks_hospital_password_for_ldap_domains_only(self):
        self.hospital()
        method = self.client().get("/api/v1/mobile/auth/method", params={"username": ENES}).json()
        self.assertEqual((method["method"], method["password_label"]), ("ldap", "Hastane şifreniz"))
        self.assertIn("saklamaz", method["message"])
        step = self.client().post("/giris", data={"user": ENES})
        self.assertEqual(step.status_code, 200)
        self.assertIn("Hastane şifreniz", step.text)
        self.assertIn('name="password"', step.text)
        # Gmail ve hesapsız alan adı: şifre kutusu yok.
        for email in ("ali@gmail.com", "ali@baska.com"):
            page = self.client().post("/giris", data={"user": email})
            self.assertNotIn('name="password"', page.text)
            self.assertIn("kayıtlı değil", page.text)

    def test_doctor_logs_in_on_web_extension_and_mobile(self):
        hid = self.hospital()
        self.add_doctor(hid, ENES)
        response = self.panel_login(ENES.upper(), "Dizin-Sifresi-1")
        self.assertEqual(response.status_code, 303, response.text)
        self.assertEqual(auth.token_bilgisi(response.cookies.get(auth.COOKIE))["user"], ENES)
        self.assertEqual(db.doctor_account_get(ENES)["display_name"], "Enes Aydın")
        api = self.api_login(ENES, "Dizin-Sifresi-1")
        self.assertEqual(api.status_code, 200, api.text)
        self.assertEqual(api.json()["user"]["username"], ENES)
        info = auth.api_token_bilgisi(api.json()["access_token"])
        self.assertEqual((info["user"], info["role"]), (ENES, "doctor"))
        # Şifre yalnız dizine gider; bizde hiçbir yerde durmaz.
        self.assertNotIn("Dizin-Sifresi-1", str(db.doctor_account_get(ENES, with_hash=True)))
        attempts = db.login_attempt_list(limit=20)
        self.assertIn("Hastane şifresiyle (LDAP)", [a["detail"] for a in attempts])
        self.assertNotIn("Dizin-Sifresi-1", json.dumps(attempts, ensure_ascii=False))
        # Şifreli giriş kapalıyken kurumsal olmayan e-posta yine şifreyle giremez.
        self.assertEqual(self.api_login("ali@gmail.com", "x").status_code, 401)

    def test_wrong_passwords_stop_before_the_hospital_locks_the_account(self):
        hid = self.hospital()
        self.add_doctor(hid, ENES)
        for _ in range(auth.LDAP_MAX_FAILURES):
            response = self.panel_login(ENES, "yanlis")
            self.assertEqual(response.status_code, 401)
            self.assertIn("hatalı", response.text)
        sent = self.calls.call_count
        locked = self.panel_login(ENES, "Dizin-Sifresi-1")
        self.assertEqual(locked.status_code, 401)
        self.assertIn("15 dakika", locked.text)
        self.assertIn("15 dakika", self.api_login(ENES, "Dizin-Sifresi-1").json()["detail"])
        # Kilitliyken dizine hiç sorulmaz (AD'nin sayacı artmaz).
        self.assertEqual(self.calls.call_count, sent)

    def test_one_ip_cannot_spray_many_accounts(self):
        hid = self.hospital()
        emails = [f"dr{i}@{DOMAIN}" for i in range(4)]
        for email in emails:
            self.add_doctor(hid, email)
        with patch.object(auth, "LDAP_IP_MAX_FAILURES", 3):
            for email in emails[:3]:
                self.assertIn("hatalı", self.panel_login(email, "Yaz2026!").text)
            sent = self.calls.call_count
            self.assertIn("15 dakika", self.panel_login(emails[3], "Yaz2026!").text)
            self.assertEqual(self.calls.call_count, sent)

    def test_directory_down_is_not_a_wrong_password(self):
        hid = self.hospital()
        self.add_doctor(hid, ENES)
        with patch.object(ldap_auth, "dogrula", side_effect=ldap_auth.DizinHatasi("timeout")):
            for _ in range(auth.LDAP_MAX_FAILURES + 1):
                response = self.api_login(ENES, "Dizin-Sifresi-1")
                self.assertEqual(response.status_code, 401)
                self.assertIn("ulaşılamıyor", response.json()["detail"])
        self.assertEqual(self.api_login(ENES, "Dizin-Sifresi-1").status_code, 200)

    def test_group_membership_is_enforced(self):
        hid = self.hospital(ldap_group="OneNotes-Doktorlar")
        self.add_doctor(hid, AYSE)
        response = self.panel_login(AYSE, "Ayse-Sifre-2")
        self.assertEqual(response.status_code, 401)
        self.assertIn("grubunda", response.text)

    def test_unreadable_group_keeps_the_door_closed(self):
        hid = self.hospital(ldap_group="OneNotes-Doktorlar")
        self.add_doctor(hid, ENES)
        with patch.object(ldap_auth, "dogrula", return_value={"ok": False, "reason": "unreadable"}):
            response = self.panel_login(ENES, "Dizin-Sifresi-1")
        self.assertEqual(response.status_code, 401)
        self.assertIn("grup bilginiz dizinden okunamadı", response.text)

    def test_we_still_control_the_account(self):
        hid = self.hospital()
        self.add_doctor(hid, ENES)
        token = self.api_login(ENES, "Dizin-Sifresi-1").json()["access_token"]
        self.admin.post(f"/admin/api/yonetim/doctors/{ENES}/active", headers=H, json={"active": False})
        self.assertIsNone(auth.api_token_bilgisi(token))
        closed = self.panel_login(ENES, "Dizin-Sifresi-1")
        self.assertEqual(closed.status_code, 401)
        self.assertIn("kapalı", closed.text)
        # Dizinde olan ama bizde hesabı olmayan kişi giremez; dizine de sorulmaz.
        sent = self.calls.call_count
        stranger = self.panel_login(AYSE, "Ayse-Sifre-2")
        self.assertEqual(stranger.status_code, 401)
        self.assertIn("hesabınız yok", stranger.text)
        self.assertEqual(self.calls.call_count, sent)
        self.assertIsNone(db.doctor_account_get(AYSE))

    def test_auto_join_creates_closed_pending_account_until_approved(self):
        hid = self.hospital(ldap_auto_join=True, seat_limit=1)
        first = self.api_login(AYSE.upper(), "Ayse-Sifre-2")
        self.assertEqual(first.status_code, 401)
        self.assertIn("onayını bekliyor", first.json()["detail"])
        account = db.doctor_account_get(AYSE)
        self.assertEqual((account["active"], account["pending"], account["hospital_id"]), (False, True, hid))
        self.assertEqual(account["display_name"], "Prof. Dr. Ayşe Yılmaz")
        self.assertIn("onayını bekliyor", self.api_login(AYSE, "Ayse-Sifre-2").json()["detail"])
        # Yanlış şifre hesap açtırmaz.
        self.assertEqual(self.api_login(ENES, "yanlis").status_code, 401)
        self.assertIsNone(db.doctor_account_get(ENES))

        self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                        json={"username": f"bashekim@{DOMAIN}"})
        mc = self.client()
        mc.cookies.set(auth.MANAGER_COOKIE, auth.token_uret(f"bashekim@{DOMAIN}", "manager"))
        doctors = mc.get("/hastane/api/overview").json()["doctors"]
        self.assertEqual([(d["username"], d["pending"]) for d in doctors], [(AYSE, True)])
        approve = mc.post(f"/hastane/api/doctors/{AYSE}/active", headers=H, json={"active": True})
        self.assertEqual(approve.status_code, 200, approve.text)
        self.assertEqual(self.api_login(AYSE, "Ayse-Sifre-2").status_code, 200)
        actions = [json.loads(i["detail"] or "{}").get("action")
                   for i in db.activity_list(hospital_id=hid, kind="admin")]
        self.assertIn("doctor.ldap_join", actions)
        self.assertIn("doctor.approve", actions)

    def test_auto_join_needs_a_single_hospital_per_domain(self):
        self.hospital("POC Merkez", ldap_auto_join=True)
        self.hospital("POC Şube", ldap_auto_join=True)
        sent = self.calls.call_count
        response = self.api_login(AYSE, "Ayse-Sifre-2")
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(db.doctor_account_get(AYSE))
        self.assertEqual(self.calls.call_count, sent)

    def test_ldap_manager_logs_in_with_hospital_password(self):
        hid = self.hospital()
        self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H, json={"username": AYSE})
        manager = self.panel_login(AYSE, "Ayse-Sifre-2")
        self.assertEqual(manager.status_code, 303, manager.text)
        self.assertEqual(manager.headers["location"], "/hastane")
        self.assertEqual(auth.token_bilgisi(manager.cookies.get(auth.MANAGER_COOKIE))["user"], AYSE)
        self.assertEqual(db.manager_get(AYSE)["display_name"], "Prof. Dr. Ayşe Yılmaz")
        self.assertEqual(self.panel_login(AYSE, "yanlis").status_code, 401)
        # Doktor + yönetici aynı kişi: tek şifre, dizine bir kez sorulur, iki oturum açılır.
        self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                        json={"username": ENES, "doctor": True})
        auth._LOGIN_FAILURES.clear()
        sent = self.calls.call_count
        both = self.panel_login(ENES, "Dizin-Sifresi-1")
        self.assertEqual(both.status_code, 303, both.text)
        self.assertEqual(self.calls.call_count, sent + 1)
        self.assertIsNotNone(both.cookies.get(auth.COOKIE))
        self.assertIsNotNone(both.cookies.get(auth.MANAGER_COOKIE))

    def test_switching_to_microsoft_closes_the_password_door(self):
        hid = self.hospital()
        self.add_doctor(hid, ENES)
        with patch.object(sso, "kiraci_bul", return_value="11111111-2222-3333-4444-555555555555"):
            switched = self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H, json={
                "name": "POC Hastanesi", "login_mode": "microsoft", "sso_domain": DOMAIN})
        self.assertEqual(switched.status_code, 200, switched.text)
        self.assertEqual(self.api_login(ENES, "Dizin-Sifresi-1").status_code, 401)
        self.assertEqual(self.client().get("/api/v1/mobile/auth/method",
                                           params={"username": ENES}).json()["method"], "microsoft")


class LdapModuleTests(unittest.TestCase):
    SETTINGS = {"url": "ldaps://10.255.255.1:636", "user_format": "{email}",
                "base_dn": "", "group": "", "ca_pem": ""}

    def test_bind_name_formats(self):
        email = "Ali.Veli@Hastane.com.tr"
        for fmt, expected in (("{email}", "ali.veli@hastane.com.tr"),
                              ("HASTANE\\{user}", "HASTANE\\ali.veli"),
                              ("{user}@hastane.local", "ali.veli@hastane.local"),
                              ("uid={user},ou=people,dc=h,dc=local", "uid=ali.veli,ou=people,dc=h,dc=local")):
            self.assertEqual(ldap_auth.bind_adi({"user_format": fmt}, email), expected)
        # DN / filtre enjeksiyonu ve bozuk adres reddedilir.
        for bad in ("a)(uid=*@x.com", "ali,ou=admins@x.com", "ali@x", "*@x.com", "ali veli@x.com", ""):
            self.assertIsNone(ldap_auth.bind_adi({"user_format": "{email}"}, bad), bad)

    def test_empty_password_never_reaches_the_directory(self):
        # Boş şifre LDAP'ta anonim giriş sayılıp başarılı döner; sunucuya hiç gitmemeli.
        with patch.object(ldap_auth, "_open", side_effect=AssertionError("bağlanmamalı")):
            self.assertEqual(ldap_auth.dogrula(self.SETTINGS, "enes.aydin@x.com", ""),
                             {"ok": False, "reason": "credentials"})
            self.assertEqual(ldap_auth.dogrula(self.SETTINGS, "x)(uid=*@x.com", "sifre"),
                             {"ok": False, "reason": "credentials"})

    def test_settings_and_groups(self):
        base = {"login_mode": "ldap", "ldap_url": "ldaps://dc01:636", "ldap_user_format": "{email}"}
        self.assertIsNone(ldap_auth.ayar({**base, "login_mode": "password"}))
        self.assertIsNone(ldap_auth.ayar({**base, "ldap_user_format": "hastane"}))
        self.assertIsNone(ldap_auth.ayar({**base, "ldap_user_format": "{user}-{email}"}))
        self.assertEqual(ldap_auth.ayar(base)["url"], "ldaps://dc01:636")
        self.assertTrue(ldap_auth.adres_gecerli("ldap://dc01.hastane.com"))
        self.assertFalse(ldap_auth.adres_gecerli("http://dc01.hastane.com"))
        self.assertTrue(ldap_auth._in_group(["CN=OneNotes-Doktorlar,OU=Gruplar,DC=h,DC=com"], "OneNotes-Doktorlar"))
        self.assertTrue(ldap_auth._in_group(["CN=X,DC=h,DC=com"], "cn=x,dc=h,dc=com"))
        self.assertFalse(ldap_auth._in_group(["CN=Hemşireler,DC=h,DC=com"], "OneNotes-Doktorlar"))

    def test_unreachable_directory_raises(self):
        with patch.object(ldap_auth, "TIMEOUT_SECONDS", 1):
            with self.assertRaises(ldap_auth.DizinHatasi):
                ldap_auth.baglanti_testi(self.SETTINGS)


def test_connection_errors_are_explained_in_turkish():
    expired = ldap_auth.acikla(Exception("certificate verify failed: certificate has expired"))
    assert expired.startswith("Sunucunun sertifikasının süresi dolmuş")
    assert "213.250.146.158" in ldap_auth.acikla(Exception("socket connection error: timed out"))
    assert "kök sertifika" in ldap_auth.acikla(Exception("self-signed certificate in certificate chain"))


def test_addresses_ports_and_private_networks():
    assert ldap_auth.adres_gecerli("ldaps://dc01.h.com:636 ldaps://dc02.h.com:636")
    assert ldap_auth.adres_gecerli("ldap://dc01.h.com, ldaps://dc02.h.com:3269")
    assert not ldap_auth.adres_gecerli("ldaps://dc01.h.com:5432")  # LDAP dışı port (SSRF)
    assert not ldap_auth.adres_gecerli("ldaps://a:636 ldaps://b:636 ldaps://c:636 ldaps://d:636 ldaps://e:636")
    settings = {"url": "ldaps://127.0.0.1:636", "user_format": "{email}", "base_dn": "", "group": "",
                "ca_pem": "", "tls_name": ""}
    with patch.dict("os.environ", {"LDAP_ALLOW_PRIVATE": "false"}):
        with pytest.raises(ldap_auth.DizinHatasi, match="iç ağa"):
            ldap_auth.baglanti_testi(settings)


def test_second_domain_controller_is_tried_when_first_is_down():
    settings = {"url": "ldaps://dc01.h.com:636 ldaps://dc02.h.com:636", "user_format": "{email}",
                "base_dn": "", "group": "", "ca_pem": "", "tls_name": "dc01.h.local"}
    tried = []

    class FakeConn:
        def __init__(self, server, **_):
            self.server = server

        def open(self):
            tried.append(self.server.host)
            if self.server.host == "dc01.h.com":
                raise ldap_auth.LDAPException("timed out")

        def unbind(self):
            pass

    with patch.object(ldap_auth, "_ic_ag", return_value=False), \
            patch.object(ldap_auth.ldap3, "Connection", FakeConn):
        message = ldap_auth.baglanti_testi(settings)
    assert tried == ["dc01.h.com", "dc02.h.com"]
    assert "dc02.h.com:636" in message
    with patch.object(ldap_auth, "_ic_ag", return_value=False):
        server, _ = ldap_auth._server(settings, "ldaps://dc02.h.com:636")
    # IP ile bağlanılsa da sertifikadaki iç ad kabul edilir.
    assert server.tls.valid_names == ["dc01.h.local"]
