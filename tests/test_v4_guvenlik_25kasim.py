"""25 Kasım 2026 güvenlik incelemesinde bulunan açıkların regresyon testleri.

1. Hastane yöneticisi hasta oturum adı biçiminde ("476644@h2") doktor açıp hasta
   kayıtlarını okuyabiliyordu.
2. Silinen doktorun kullanıcı adıyla yeni hesap açılınca eski jeton/çerez geri
   canlanıyor, eski aktarımlar yeni hesaba geçiyordu.
3. Başka hastanenin doktoru sahte iş listesi satırıyla hastanın girişini kendi
   hastanesine çekebiliyordu.
4. Başka doktorun eşitlemesi bir aktarımın "COMED'de aç" bağlantısını yazabiliyordu.
5. Yönetici şifresi kilitsizdi; mobil girişte doğru şifre 403 ile belli oluyordu.
6. Başka siteden çerezli POST (giriş CSRF'i) kabul ediliyordu.
7. Kişisel Microsoft kiracısı (gmail) hastane alan adı olarak kaydedilebiliyordu.
"""
from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

import auth
import db
import main
import sso
from test_v43_istekler import H, _Base


@pytest.mark.real_accounts
class SecurityRegressionTests(_Base):
    def test_patient_style_usernames_are_refused(self):
        hid = self.hospital()
        for name in ("476644@h2", "476644"):
            response = self.client.post("/admin/api/yonetim/doctors", headers=H,
                                        json={"hospital_id": hid, "display_name": "Dr Sahte", "username": name})
            self.assertEqual(response.status_code, 400, (name, response.text))

    def test_same_named_doctor_cannot_read_patient_records_even_bypassing_the_name_rule(self):
        """Ad kuralı atlansa bile (hesap doğrudan veritabanına açılsa) hasta kaydı okunamaz:
        yetki kaydın sahibinin rolüne bakar, kullanıcı adının yazılışına değil."""
        h1, h2 = self.hospital(name="H1"), self.hospital(name="H2")
        real = self.doctor(h1, "gercek@h1.test")
        for patient in ("476644@h" + str(h1), "476644"):
            kid = db.kaydet(transkript="gizli öykü", hasta={}, doktor={}, yonetim={}, comed={}, usage={},
                            owner_user=patient, assigned_doctor_user=real["username"],
                            metadata={"api_role": "patient", "api_user": patient})
            self.assertEqual(db.getir(kid)["hospital_id"], h1)
            db.doctor_account_create(patient, "Sahte", h2, auth.sifre_hashle("x"))
            fake = TestClient(main.app)
            fake.cookies.set(auth.COOKIE, auth.token_uret(patient, "doctor"))
            self.assertEqual(fake.get(f"/doctor/api/records/{kid}").status_code, 404, patient)
            bearer = {"Authorization": f"Bearer {auth.api_token_uret(patient, 'doctor')}"}
            self.assertEqual(fake.get(f"/api/v1/mobile/records/{kid}", headers=bearer).status_code, 404, patient)
            self.assertNotIn(kid, [r["id"] for r in fake.get("/api/v1/mobile/records", headers=bearer).json()["records"]])
            self.assertIsNone(db.getir_for_doctor(kid, patient))
            self.assertIsNone(db.ses_getir_for_doctor(kid, patient))
            fake.close()
            # Atanan gerçek doktor görmeye devam eder.
            self.assertIsNotNone(db.getir_for_doctor(kid, real["username"]))
            db.doctor_account_delete(patient)
        # Sahte hesap varken gelen yeni hasta kaydı da o hesabın hastanesine düşmez.
        db.doctor_account_create("476644@h" + str(h1), "Sahte", h2, auth.sifre_hashle("x"))
        kid = db.kaydet(transkript="x", hasta={}, doktor={}, yonetim={}, comed={}, usage={},
                        owner_user="476644@h" + str(h1), assigned_doctor_user=real["username"],
                        metadata={"api_role": "patient"})
        self.assertEqual(db.getir(kid)["hospital_id"], h1)

    def test_recreated_username_does_not_revive_old_tokens(self):
        hid = self.hospital()
        created = self.doctor(hid, "eda@goztepe.test")
        old = auth.api_token_uret(created["username"], "doctor")
        with patch.object(auth.time, "time", return_value=auth.time.time() - 5):
            older = auth.api_token_uret(created["username"], "doctor")
        transfer_owner = created["username"]
        old_transfer = db.comed_transfer_create(
            db.kaydet(transkript="x", hasta={}, doktor={}, yonetim={}, comed={}, usage={}, owner_user=transfer_owner),
            {"visit_id": "1"}, {"requests": []}, transfer_owner)
        self.assertEqual(self.client.delete(f"/admin/api/yonetim/doctors/{created['username']}", headers=H).status_code, 200)
        with patch.object(auth.time, "time", return_value=auth.time.time() + 2):
            self.doctor(hid, "eda@goztepe.test")
        for token in (old, older):
            status = self.client.get("/api/v1/mobile/auth/session",
                                     headers={"Authorization": f"Bearer {token}"}).status_code
            self.assertEqual(status, 401)
        # Eski hesabın aktarımı aynı adla açılan yeni hesaba geçmez.
        self.assertEqual(db.comed_transfer_get(old_transfer["id"])["requested_by"], f"silindi:{transfer_owner}")

    def test_patient_matched_in_two_hospitals_is_not_bound(self):
        h1, h2 = self.hospital(name="H1"), self.hospital(name="H2")
        a, c = self.doctor(h1, "a@h1.test"), self.doctor(h2, "c@h2.test")
        number_hash = auth.patient_number_hash("476644", "1980-01-01")
        for user, visit in ((a["username"], "1"), (c["username"], "7777")):
            db.comed_worklist_sync([{"visit_id": visit, "patient_name": "X", "patient_no": "476644",
                                     "patient_number_hash": number_hash}], synced_by=user)
        self.assertEqual(len(db.comed_patient_hospitals("", number_hash)), 2)

    def test_other_doctor_cannot_set_transfer_card_link(self):
        hid = self.hospital()
        a, b = self.doctor(hid, "a@g.test"), self.doctor(hid, "b@g.test")
        kid = db.kaydet(transkript="x", hasta={}, doktor={}, yonetim={}, comed={}, usage={}, owner_user=a["username"])
        transfer = db.comed_transfer_create(kid, {"visit_id": "1001"}, {"requests": []}, a["username"])
        db.comed_worklist_sync([{"visit_id": "1001", "patient_name": "X",
                                 "clinical_card_url": "https://evil.example/comed-login"}], synced_by=b["username"])
        self.assertFalse((db.comed_transfer_get(transfer["id"]) or {}).get("clinical_card_url"))

    def test_admin_password_is_locked_and_mobile_does_not_confirm_it(self):
        auth._LOGIN_FAILURES.clear()
        with patch.object(auth, "ADMIN_USER", "yonetici"), patch.object(auth, "ADMIN_PASS", "dogru-sifre-123"):
            right = self.client.post("/api/v1/mobile/auth/login", json={"username": "yonetici", "password": "dogru-sifre-123"})
            wrong = self.client.post("/api/v1/mobile/auth/login", json={"username": "yonetici", "password": "x"})
            self.assertEqual((right.status_code, right.json()), (wrong.status_code, wrong.json()))
            for _ in range(6):
                auth.dogrula_giris("yonetici", "yanlis")
            self.assertFalse(auth.dogrula_giris("yonetici", "dogru-sifre-123"))
        auth._LOGIN_FAILURES.clear()

    def test_cross_site_cookie_post_is_refused(self):
        # Eklentinin çerezsiz isteği (şifresiz giriş kodu takası) etkilenmez.
        ext = TestClient(main.app)
        ext_response = ext.post("/api/v1/mobile/auth/sso/extension", json={},
                                headers={"Origin": "chrome-extension://abcdefghijklmnop"})
        self.assertNotEqual(ext_response.status_code, 403)
        ext.close()
        self.client.cookies.set(auth.COOKIE, "herhangi")
        response = self.client.post("/doctor/login", data={"user": "x@y.test", "password": "p"},
                                    headers={"Origin": "https://evil.example"}, follow_redirects=False)
        self.assertEqual(response.status_code, 403)
        same = self.client.post("/doctor/login", data={"user": "x@y.test"},
                                headers={"Origin": "http://testserver"}, follow_redirects=False)
        self.assertNotEqual(same.status_code, 403)
        bearer = self.client.post("/api/v1/mobile/auth/login", json={"username": "a", "password": "b"},
                                  headers={"Origin": "chrome-extension://abc", "Authorization": "Bearer x"})
        self.assertNotEqual(bearer.status_code, 403)

    def test_consumer_tenant_cannot_be_a_hospital(self):
        with patch.object(sso, "kiraci_bul", return_value=sso.CONSUMER_TENANT):
            response = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
                "name": "Gmail", "comed_web_base": "https://x.comed.mlpcare.com/tr-tr/medical",
                "seat_unlimited": True, "quota_unlimited": True, "sso_domain": "gmail.com"})
        self.assertEqual(response.status_code, 400)
