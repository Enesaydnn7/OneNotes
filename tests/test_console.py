"""OneNotes Yönetim Merkezi: hastane, doktor hesabı, şifre, kota ve kilitler."""
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import console
import db
import main

H = {"X-OneNotes-Console": "1"}


@pytest.mark.real_accounts
class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "console.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))

    def tearDown(self):
        self.admin.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def hospital(self, **extra) -> int:
        body = {"name": "Test Hastanesi", "comed_web_base": "https://test.comed.mlpcare.com/tr-tr/medical",
                "seat_limit": 0, "monthly_quota": 0, **extra}
        response = self.admin.post("/admin/api/yonetim/hospitals", json=body, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def doctor(self, hospital_id: int, name: str = "Prof. Dr. Ayşe Yılmaz") -> dict:
        response = self.admin.post("/admin/api/yonetim/doctors",
                                   json={"hospital_id": hospital_id, "display_name": name}, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        created = response.json()
        # Doktor yan panelde COMED hesabını onaylamış (bkz. /bridge/bind).
        db.doctor_account_update(created["username"], comed_personnel_id="5001")
        return created

    def login(self, username: str, secret: str):
        return TestClient(main.app).post(
            "/api/v1/mobile/auth/login",
            json={"username": username, "password": secret, "client_type": "extension"},
        )

    def test_doctor_gets_generated_password_and_only_hash_is_stored(self):
        created = self.doctor(self.hospital())
        self.assertEqual(created["username"], "ayse.yilmaz")
        self.assertRegex(created["password"], r"^[A-Za-z2-9]{4}-[A-Za-z2-9]{4}-[A-Za-z2-9]{4}$")
        stored = db.doctor_account_get("ayse.yilmaz", with_hash=True)
        self.assertNotIn(created["password"], stored["password_hash"])
        self.assertTrue(stored["password_hash"].startswith("pbkdf2_sha256$"))
        response = self.login("ayse.yilmaz", created["password"])
        self.assertEqual(response.status_code, 200, response.text)
        user = response.json()["user"]
        self.assertEqual(user["display_name"], "Prof. Dr. Ayşe Yılmaz")
        self.assertEqual(user["hospital"]["name"], "Test Hastanesi")
        # Giriş, etkinlik kaydına ve son giriş bilgisine yazılır.
        self.assertEqual(db.doctor_account_get("ayse.yilmaz")["last_login_client"], "extension")
        self.assertEqual(db.activity_list(kind="login")[0]["actor"], "ayse.yilmaz")

    def test_bulk_create_respects_seats_and_unique_usernames(self):
        hid = self.hospital(seat_limit=3)
        response = self.admin.post("/admin/api/yonetim/doctors/bulk", json={
            "hospital_id": hid, "names": "Dr. Ali Kaya\nUzm. Dr. Ali Kaya\n",
        }, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        names = [item["username"] for item in response.json()["items"]]
        self.assertEqual(names, ["ali.kaya", "ali.kaya2"])
        too_many = self.admin.post("/admin/api/yonetim/doctors/bulk", json={
            "hospital_id": hid, "names": "Dr. Bir\nDr. İki",
        }, headers=H)
        self.assertEqual(too_many.status_code, 409)
        self.assertIn("1 boş", too_many.json()["detail"])

    def test_reset_password_kills_old_password_and_sessions(self):
        created = self.doctor(self.hospital())
        old_token = self.login(created["username"], created["password"]).json()["access_token"]
        self.assertIsNotNone(auth.api_token_bilgisi(old_token))
        time.sleep(1.05)
        reset = self.admin.post(f"/admin/api/yonetim/doctors/{created['username']}/reset-password",
                                json={}, headers=H)
        self.assertEqual(reset.status_code, 200)
        self.assertIsNone(auth.api_token_bilgisi(old_token))
        self.assertEqual(self.login(created["username"], created["password"]).status_code, 401)
        self.assertEqual(self.login(created["username"], reset.json()["password"]).status_code, 200)

    def test_disabled_doctor_and_closed_hospital_are_locked_out(self):
        hid = self.hospital()
        created = self.doctor(hid)
        token = self.login(created["username"], created["password"]).json()["access_token"]
        self.admin.post(f"/admin/api/yonetim/doctors/{created['username']}/active",
                        json={"active": False}, headers=H)
        self.assertIsNone(auth.api_token_bilgisi(token))
        refused = self.login(created["username"], created["password"])
        self.assertEqual(refused.status_code, 401)
        self.assertIn("kapalı", refused.json()["detail"])
        self.admin.post(f"/admin/api/yonetim/doctors/{created['username']}/active",
                        json={"active": True}, headers=H)
        self.assertEqual(self.login(created["username"], created["password"]).status_code, 200)
        expired = (date.today() - timedelta(days=1)).isoformat()
        self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", json={
            "name": "Test Hastanesi", "license_until": expired}, headers=H)
        refused = self.login(created["username"], created["password"])
        self.assertIn("lisans", refused.json()["detail"])

    def test_monthly_quota_blocks_new_recordings(self):
        hid = self.hospital(monthly_quota=1)
        created = self.doctor(hid)
        db.activity_add(created["username"], "analysis", hospital_id=hid)
        token = self.login(created["username"], created["password"]).json()["access_token"]
        response = TestClient(main.app).post(
            "/api/v1/mobile/transcriptions",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("a.m4a", b"123", "audio/mp4")},
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("hakkı doldu", response.json()["detail"])

    def test_console_requires_admin_and_custom_header(self):
        anon = TestClient(main.app)
        self.assertEqual(anon.get("/admin/api/yonetim/overview").status_code, 401)
        self.assertEqual(anon.get("/admin/yonetim", follow_redirects=False).status_code, 303)
        no_header = self.admin.post("/admin/api/yonetim/hospitals", json={"name": "X"})
        self.assertEqual(no_header.status_code, 403)
        overview = self.admin.get("/admin/api/yonetim/overview").json()
        self.assertEqual(overview["summary"]["hospitals"], 0)
        page = self.admin.get("/admin/yonetim")
        self.assertIn("Yönetim Merkezi", page.text)

    def test_repeated_wrong_passwords_lock_the_account_briefly(self):
        created = self.doctor(self.hospital())
        for _ in range(auth.LOGIN_MAX_FAILURES):
            self.assertEqual(self.login(created["username"], "yanlis").status_code, 401)
        locked = self.login(created["username"], created["password"])
        self.assertEqual(locked.status_code, 401)
        self.assertIn("Çok fazla", locked.json()["detail"])

    def test_username_suggestion_folds_turkish_and_drops_titles(self):
        self.assertEqual(console.suggest_username("Doç. Dr. Çağrı Öztürk"), "cagri.ozturk")
        self.assertEqual(console.suggest_username("Op. Dr. İsmail Hakkı Şen"), "ismail.sen")
        self.assertEqual(console.suggest_username("Dr."), "doktor")

    def test_account_tracks_its_comed_doctor_without_blocking(self):
        created = self.doctor(self.hospital())
        username = created["username"]
        visit = lambda doctor_id: {"visit": {"ok": True, "data": {"data": [{"doctorId": doctor_id}]}}}
        self.assertIsNone(main._comed_identity_lock(username, visit(44524)))
        self.assertEqual(db.doctor_account_get(username)["comed_user_id"], "44524")
        # Meslektaşın hastası: engellenmez ama Yönetim Merkezi'ne düşer.
        self.assertIsNone(main._comed_identity_lock(username, visit(99999)))
        self.assertEqual(db.doctor_account_get(username)["comed_user_id"], "44524")
        details = [item["detail"] for item in db.activity_list(kind="comed_lock")]
        self.assertTrue(any("farklı COMED doktoru" in d for d in details))
        # Yönetici sıfırlayınca bir sonraki aktarımın doktoruna bağlanır.
        self.admin.post(f"/admin/api/yonetim/doctors/{username}/unbind-comed", json={}, headers=H)
        main._comed_identity_lock(username, visit(99999))
        self.assertEqual(db.doctor_account_get(username)["comed_user_id"], "99999")
        self.assertIsNone(main._comed_identity_lock(username, {"visit": {"ok": False}}))

    def test_card_urls_use_the_doctors_hospital_comed_address(self):
        hid = self.hospital(comed_web_base="https://baskahastane.comed.mlpcare.com/tr-tr/medical")
        created = self.doctor(hid)
        self.assertEqual(
            main.comed_clinical_card_url("123", main._comed_web_base(created["username"])),
            "https://baskahastane.comed.mlpcare.com/tr-tr/medical/hasta-tibbi-karti/123/patient-clinical-card/",
        )
        token = self.login(created["username"], created["password"]).json()["access_token"]
        client = TestClient(main.app)
        headers = {"Authorization": f"Bearer {token}"}
        client.post("/api/v1/mobile/comed/worklist/sync",
                    headers={**headers, "X-OneNotes-Comed-Host": "baskahastane.comed.mlpcare.com",
                             "X-OneNotes-Comed-User": "5001"},
                    json={"items": [{"visit_id": "777", "patient_name": "Test"}], "replace": True})
        items = client.get("/api/v1/mobile/comed/worklist", headers=headers).json()["items"]
        self.assertTrue(items[0]["clinical_card_url"].startswith("https://baskahastane.comed.mlpcare.com/"))

    def test_account_only_works_on_its_hospitals_comed(self):
        """Hastane–COMED kilidi: Göztepe hesabıyla devcomed açılınca hiçbir şey eşitlenmez."""
        hid = self.hospital(comed_web_base="https://goztepetest.comed.mlpcare.com/tr-tr/medical")
        created = self.doctor(hid)
        token = self.login(created["username"], created["password"]).json()["access_token"]
        client = TestClient(main.app)

        def headers(host=None):
            h = {"Authorization": f"Bearer {token}"}
            if host:
                h["X-OneNotes-Comed-Host"] = host
                h["X-OneNotes-Comed-User"] = "5001"
            return h

        item = {"items": [{"visit_id": "8", "patient_name": "Test"}], "replace": False}
        # devcomed eklentinin çalıştığı sitelerden biri; yine de Göztepe hesabına kapalı.
        db.extension_site_save(None, "Dev", "https://dev.comed.mlpcare.com/tr-tr/medical", "", True)
        wrong = client.post("/api/v1/mobile/comed/worklist/sync", headers=headers("dev.comed.mlpcare.com"), json=item)
        self.assertEqual(wrong.status_code, 403)
        self.assertIn("kullanılamaz", wrong.json()["detail"])
        self.assertEqual(client.get("/api/v1/mobile/comed/worklist", headers=headers()).json()["items"], [])
        for path in ("/api/v1/mobile/comed/bridge/transfers", "/api/v1/mobile/comed/worklist/missing-identity"):
            self.assertEqual(client.get(path, headers=headers("dev.comed.mlpcare.com")).status_code, 403, path)
        self.assertEqual(client.post("/api/v1/mobile/comed/bridge/transfers/1/api-step",
                                     headers=headers("dev.comed.mlpcare.com"), json={}).status_code, 403)
        config = client.get("/api/v1/mobile/comed/bridge/config", headers=headers("dev.comed.mlpcare.com")).json()
        self.assertFalse(config["allowed"])
        self.assertEqual(config["comed_host"], "goztepetest.comed.mlpcare.com")
        # Doğru COMED: çalışır; büyük/küçük harf farkı önemsiz.
        right = client.post("/api/v1/mobile/comed/worklist/sync",
                            headers=headers("GoztepeTest.comed.mlpcare.com"), json=item)
        self.assertEqual(right.status_code, 200)
        self.assertTrue(client.get("/api/v1/mobile/comed/bridge/config",
                                   headers=headers("goztepetest.comed.mlpcare.com")).json()["allowed"])

    def test_hospital_without_comed_address_is_not_restricted(self):
        # Hastane kilidi yok; adres yine de eklentinin çalıştığı sitelerden biri olmalı.
        db.extension_site_save(None, "Dev", "https://dev.comed.mlpcare.com/tr-tr/medical", "", True)
        hid = self.hospital(comed_web_base="")
        created = self.doctor(hid)
        token = self.login(created["username"], created["password"]).json()["access_token"]
        response = TestClient(main.app).post(
            "/api/v1/mobile/comed/worklist/sync",
            headers={"Authorization": f"Bearer {token}", "X-OneNotes-Comed-Host": "dev.comed.mlpcare.com",
                     "X-OneNotes-Comed-User": "5001"},
            json={"items": [{"visit_id": "8"}], "replace": False})
        self.assertEqual(response.status_code, 200)

    def test_seed_imports_env_doctors_once_with_hashed_password(self):
        self.assertEqual(auth.hesaplari_hazirla(), len(auth._doctor_accounts()))
        self.assertEqual(auth.hesaplari_hazirla(), 0)
        username, info = next(iter(auth._doctor_accounts().items()))
        account, problem = auth.doktor_girisi(username, info["password"])
        self.assertIsNone(problem)
        self.assertEqual(account["hospital_name"], "Göztepe (COMED test)")


class PublicSurfaceTests(unittest.TestCase):
    """Dışarıdan bakan biri servis/model ayrıntısı ve uç listesi göremez."""

    @pytest.mark.real_accounts
    def test_default_admin_password_is_refused_on_the_live_server(self):
        with patch.object(db, "DATABASE_URL", "postgresql://canli"),                 patch.object(auth, "ADMIN_PASS", "admin"):
            self.assertFalse(auth.dogrula_giris(auth.ADMIN_USER, "admin"))
        with patch.object(db, "DATABASE_URL", "postgresql://canli"),                 patch.object(auth, "ADMIN_PASS", "uzun-rastgele-sifre"):
            self.assertTrue(auth.dogrula_giris(auth.ADMIN_USER, "uzun-rastgele-sifre"))

    def test_doctor_never_receives_the_management_report(self):
        record = {"id": 1, "doktor": {"a": 1}, "yonetim": {"gizli": 1}, "usage": {"total": 5}}
        self.assertEqual(set(main._without_vendor(record)), {"id", "doktor"})

    def test_unauthenticated_clients_see_no_vendor_or_api_map(self):
        client = TestClient(main.app)
        health = client.get("/health").json()
        self.assertEqual(set(health), {"status", "version"})
        mobile = client.get("/api/v1/mobile/health").text.lower()
        for vendor in ("gemini", "openai", "elevenlabs", "model"):
            self.assertNotIn(vendor, mobile)
        self.assertEqual(client.get("/openapi.json").status_code, 404)
        self.assertEqual(client.get("/docs").status_code, 404)
        for path in ("/analyze", "/analyze/stream", "/pdf"):
            self.assertEqual(client.post(path, json={}).status_code, 401, path)
        self.assertEqual(client.post("/transcribe").status_code, 401)
        self.assertEqual(client.get("/legacy", follow_redirects=False).status_code, 303)
        landing = client.get("/").text.lower()
        for vendor in ("gemini", "openai", "elevenlabs", "admin/login"):
            self.assertNotIn(vendor, landing)


if __name__ == "__main__":
    unittest.main()
