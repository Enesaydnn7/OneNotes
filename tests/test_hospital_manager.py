"""Hastane yöneticisi (/hastane): yalnız kendi hastanesi, koltuk sınırı, oturumlar."""
import tempfile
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
class HospitalManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "manager.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    # ------------------------------------------------------------ yardımcılar
    def hospital(self, name="Göztepe", **extra) -> int:
        body = {"name": name, "comed_web_base": "https://goztepe.comed.mlpcare.com/tr-tr/medical",
                "comed_api_base": "https://goztepeapi.comed.mlpcare.com/tr-tr/api/json",
                "notes": "iç sözleşme notu", "seat_limit": 0, "monthly_quota": 0, **extra}
        response = self.admin.post("/admin/api/yonetim/hospitals", json=body, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def admin_doctor(self, hospital_id: int, name: str) -> dict:
        response = self.admin.post("/admin/api/yonetim/doctors",
                                   json={"hospital_id": hospital_id, "display_name": name}, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def manager(self, hospital_id: int, name="Bilgi İşlem Ali Veli", username=None) -> dict:
        response = self.admin.post(f"/admin/api/yonetim/hospitals/{hospital_id}/managers",
                                   json={"display_name": name, "username": username}, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def manager_client(self, created: dict) -> TestClient:
        client = TestClient(main.app)
        self.clients.append(client)
        response = client.post("/hastane/login", data={"user": created["username"],
                                                        "password": created["password"]},
                               follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        self.assertEqual(response.headers["location"], "/hastane")
        return client

    # ------------------------------------------------------------ testler
    def test_admin_opens_manager_and_only_hash_is_stored(self):
        hid = self.hospital()
        created = self.manager(hid)
        self.assertEqual(created["username"], "bilgi.veli")
        self.assertRegex(created["password"], r"^[A-Za-z2-9]{4}-[A-Za-z2-9]{4}-[A-Za-z2-9]{4}$")
        stored = db.manager_get(created["username"], with_hash=True)
        self.assertNotIn(created["password"], stored["password_hash"])
        managers = self.admin.get("/admin/api/yonetim/overview").json()["managers"]
        self.assertEqual([m["username"] for m in managers], [created["username"]])
        self.assertNotIn("password_hash", managers[0])

    def test_manager_and_doctor_usernames_never_collide(self):
        hid = self.hospital()
        doctor = self.admin_doctor(hid, "Dr. Ali Veli")
        response = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers",
                                   json={"display_name": "X", "username": doctor["username"]}, headers=H)
        self.assertEqual(response.status_code, 409)
        manager = self.manager(hid, "Ali Veli")  # önerilen ad alınmış: ali.veli2
        self.assertNotEqual(manager["username"], doctor["username"])
        response = self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": "Y", "username": manager["username"]})
        self.assertEqual(response.status_code, 409)

    def test_manager_panel_shows_only_own_hospital_without_internal_fields(self):
        own = self.hospital("Göztepe")
        other = self.hospital("Bahçelievler")
        self.admin_doctor(own, "Dr. Ayşe Yılmaz")
        self.admin_doctor(other, "Dr. Mehmet Kaya")
        client = self.manager_client(self.manager(own))
        page = client.get("/hastane")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Göztepe", page.text)
        self.assertNotIn("Yeni hastane", page.text)
        self.assertNotIn("Demo talebi", page.text)
        data = client.get("/hastane/api/overview").json()
        self.assertEqual([h["name"] for h in data["hospitals"]], ["Göztepe"])
        self.assertNotIn("notes", data["hospitals"][0])
        self.assertNotIn("comed_api_base", data["hospitals"][0])
        self.assertEqual([d["display_name"] for d in data["doctors"]], ["Dr. Ayşe Yılmaz"])
        self.assertNotIn("managers", data)
        self.assertEqual(data["summary"]["doctors"], 1)

    def test_manager_adds_doctors_only_to_own_hospital_within_seats(self):
        own = self.hospital("Göztepe", seat_limit=2)
        other = self.hospital("Bahçelievler")
        client = self.manager_client(self.manager(own))
        # Gövdeye başka hastane yazılsa da doktor kendi hastanesine açılır.
        created = client.post("/hastane/api/doctors", headers=H,
                              json={"display_name": "Dr. Ayşe Yılmaz", "hospital_id": other})
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(db.doctor_account_get(created.json()["username"])["hospital_id"], own)
        self.assertTrue(created.json()["password"])
        too_many = client.post("/hastane/api/doctors/bulk", headers=H,
                               json={"names": "Dr. Bir\nDr. İki"})
        self.assertEqual(too_many.status_code, 409)
        self.assertIn("1 boş doktor koltuğu", too_many.json()["detail"])
        one = client.post("/hastane/api/doctors/bulk", headers=H, json={"names": "Dr. Bir"})
        self.assertEqual(one.status_code, 200, one.text)
        full = client.post("/hastane/api/doctors", headers=H, json={"display_name": "Dr. Üç"})
        self.assertEqual(full.status_code, 409)
        self.assertEqual(db.doctor_account_list(other), [])

    def test_manager_cannot_touch_other_hospitals_doctors(self):
        own = self.hospital("Göztepe")
        other = self.hospital("Bahçelievler")
        foreign = self.admin_doctor(other, "Dr. Mehmet Kaya")["username"]
        client = self.manager_client(self.manager(own))
        for path, body in (("reset-password", {}), ("active", {"active": False}), ("unbind-comed", {})):
            response = client.post(f"/hastane/api/doctors/{foreign}/{path}", headers=H, json=body)
            self.assertEqual(response.status_code, 404, path)
        self.assertTrue(db.doctor_account_get(foreign)["active"])

    def test_manager_reset_and_disable_drop_doctor_sessions(self):
        own = self.hospital()
        doctor = self.admin_doctor(own, "Dr. Ayşe Yılmaz")
        token = auth.token_uret(doctor["username"], "doctor")
        client = self.manager_client(self.manager(own))
        reset = client.post(f"/hastane/api/doctors/{doctor['username']}/reset-password", headers=H, json={})
        self.assertEqual(reset.status_code, 200)
        self.assertNotEqual(reset.json()["password"], doctor["password"])
        account, _ = auth.doktor_girisi(doctor["username"], reset.json()["password"])
        self.assertIsNotNone(account)
        off = client.post(f"/hastane/api/doctors/{doctor['username']}/active", headers=H,
                          json={"active": False})
        self.assertEqual(off.status_code, 200)
        self.assertIsNone(auth.token_bilgisi(token))
        actions = [item for item in db.activity_list(kind="admin")
                   if item["actor"] == db.manager_list()[0]["username"]]
        self.assertEqual(len(actions), 2)

    def test_manager_activity_is_scoped_and_never_shows_leads(self):
        own = self.hospital("Göztepe")
        other = self.hospital("Bahçelievler")
        db.activity_add("dr.own", "analysis", target="kayıt #1", hospital_id=own)
        db.activity_add("dr.other", "analysis", target="kayıt #2", hospital_id=other)
        db.activity_add("site", "lead", target="demo", detail={"e-posta": "x@y.z"})
        client = self.manager_client(self.manager(own))
        actors = {item["actor"] for item in client.get("/hastane/api/activity").json()["items"]}
        self.assertIn("dr.own", actors)
        self.assertNotIn("dr.other", actors)
        self.assertNotIn("site", actors)
        # Bizim işlemlerimiz hastaneye "OneNotes" diye görünür.
        self.assertIn("OneNotes", actors)
        self.assertNotIn(auth.ADMIN_USER, actors)
        self.assertEqual(client.get("/hastane/api/activity?kind=lead").json()["items"], [])
        # hastane_id parametresiyle başka hastane istenemez
        response = client.get(f"/hastane/api/activity?hospital_id={other}").json()["items"]
        self.assertNotIn("dr.other", {item["actor"] for item in response})

    def test_writes_need_console_header(self):
        client = self.manager_client(self.manager(self.hospital()))
        response = client.post("/hastane/api/doctors", json={"display_name": "Dr. X"})
        self.assertEqual(response.status_code, 403)

    def test_roles_do_not_cross(self):
        hid = self.hospital()
        created = self.manager(hid)
        client = self.manager_client(created)
        # Yönetici çerezi bizim panele, doktor paneline geçmez.
        self.assertEqual(client.get("/admin/api/yonetim/overview").status_code, 401)
        self.assertEqual(client.get("/admin/yonetim", follow_redirects=False).status_code, 303)
        # Rol tabanlı giriş: doktor paneline giremeyen yönetici kendi paneline gider.
        self.assertEqual(client.get("/doctor", follow_redirects=False).headers["location"], "/hastane")
        # Yönetici kimliğiyle eklenti/mobil ya da doktor paneli girişi olmaz.
        api = client.post("/api/v1/mobile/auth/login", json={
            "username": created["username"], "password": created["password"], "client_type": "extension"})
        self.assertEqual(api.status_code, 401)
        # Tek giriş (30 Kasım): yönetici aynı formdan girer ama yalnız kendi paneline.
        web = client.post("/giris", data={"user": created["username"],
                                          "password": created["password"]}, follow_redirects=False)
        self.assertEqual(web.headers["location"], "/hastane")
        self.assertNotIn(auth.COOKIE + "=", web.headers.get("set-cookie", ""))
        # Bizim yönetici çerezi /hastane API'sine geçmez; doktor jetonu da.
        self.assertEqual(self.admin.get("/hastane/api/overview").status_code, 401)
        doctor = self.admin_doctor(hid, "Dr. Ayşe Yılmaz")
        stranger = TestClient(main.app)
        self.clients.append(stranger)
        stranger.cookies.set(console.MANAGER_COOKIE, auth.token_uret(doctor["username"], "doctor"))
        self.assertEqual(stranger.get("/hastane/api/overview").status_code, 401)
        # Ana sayfa yöneticiyi kendi paneline yollar.
        self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/hastane")

    def test_disabled_manager_or_hospital_loses_access(self):
        hid = self.hospital()
        created = self.manager(hid)
        client = self.manager_client(created)
        self.assertEqual(client.get("/hastane/api/overview").status_code, 200)
        off = self.admin.post(f"/admin/api/yonetim/managers/{created['username']}/active",
                              headers=H, json={"active": False})
        self.assertEqual(off.status_code, 200)
        self.assertEqual(client.get("/hastane/api/overview").status_code, 401)
        again = TestClient(main.app)
        self.clients.append(again)
        refused = again.post("/hastane/login", data={"user": created["username"],
                                                      "password": created["password"]})
        self.assertEqual(refused.status_code, 401)
        self.assertIn("kapalı", refused.text)
        # Yeniden açılınca girer; hastane kapanınca yine düşer.
        self.admin.post(f"/admin/api/yonetim/managers/{created['username']}/active",
                        headers=H, json={"active": True})
        client = self.manager_client(created)
        hospital = db.hospital_get(hid)
        self.admin.put(f"/admin/api/yonetim/hospitals/{hid}", headers=H, json={**hospital, "active": False})
        self.assertEqual(client.get("/hastane/api/overview").status_code, 401)

    def test_expired_license_blocks_login(self):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        created = self.manager(self.hospital(license_until=yesterday))
        client = TestClient(main.app)
        self.clients.append(client)
        response = client.post("/hastane/login", data={"user": created["username"],
                                                        "password": created["password"]})
        self.assertEqual(response.status_code, 401)
        self.assertIn("lisans", response.text)

    def test_manager_password_reset_by_us(self):
        created = self.manager(self.hospital())
        reset = self.admin.post(f"/admin/api/yonetim/managers/{created['username']}/reset-password",
                                headers=H, json={})
        self.assertEqual(reset.status_code, 200)
        old, _ = auth.yonetici_girisi(created["username"], created["password"])
        self.assertIsNone(old)
        new, _ = auth.yonetici_girisi(created["username"], reset.json()["password"])
        self.assertIsNotNone(new)

    def test_wrong_password_and_login_is_logged(self):
        hid = self.hospital()
        created = self.manager(hid)
        client = TestClient(main.app)
        self.clients.append(client)
        bad = client.post("/hastane/login", data={"user": created["username"], "password": "yanlis"})
        self.assertEqual(bad.status_code, 401)
        self.manager_client(created)
        logins = db.activity_list(kind="login", hospital_id=hid)
        self.assertEqual(logins[0]["actor"], created["username"])
        self.assertTrue(db.manager_get(created["username"])["last_login_at"])


if __name__ == "__main__":
    unittest.main()
