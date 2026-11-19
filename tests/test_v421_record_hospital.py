"""v4.2.1: görüşme, kaydedildiği hastanede kalır.

Yönetici paneli kayıtları doktorun *şu anki* hastanesine göre süzüyordu: doktor
A'dan B'ye taşınınca A'daki görüşmeleri (transkript, ses) B'nin yöneticisine
geçiyor, A'nın yöneticisinden kayboluyordu. Doktor da B'deyken A'nın
hastalarının kayıtlarını açabiliyordu.
"""
import tempfile
import unittest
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
class RecordStaysInHospitalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "h.db")),
            patch.object(db, "DEFAULT_COMED_SITE", None),
        ]
        for item in self.patches:
            item.start()
        db.init()
        self.admin = TestClient(main.app, headers=H)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.ha = self.hospital("A", "https://dev.comed.mlpcare.com/tr-tr/medical")
        self.hb = self.hospital("B", "https://goztepe.comed.mlpcare.com/tr-tr/medical")
        self.doctor = self.admin.post("/admin/api/yonetim/doctors", json={
            "hospital_id": self.ha, "display_name": "Dr. Taşınan"}).json()["username"]
        self.ma = self.manager(self.ha)
        self.mb = self.manager(self.hb)
        self.kid = db.kaydet("A HASTASI", {}, {}, {}, ses=b"x" * 64, ses_mime="audio/wav",
                             owner_user=self.doctor, assigned_doctor_user=self.doctor)

    def tearDown(self):
        self.admin.close()
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def hospital(self, name, web_base):
        return self.admin.post("/admin/api/yonetim/hospitals", json={
            "name": name, "comed_web_base": web_base}).json()["id"]

    def manager(self, hid):
        username = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers",
                                   json={"display_name": f"Yönetici {hid}"}).json()["username"]
        client = TestClient(main.app, headers=H)
        client.cookies.set(console.MANAGER_COOKIE, auth.token_uret(username, "manager"))
        return client

    def move_doctor(self):
        self.admin.put(f"/admin/api/yonetim/doctors/{self.doctor}", json={"hospital_id": self.hb})

    def test_record_stays_with_old_hospital_after_move(self):
        self.move_doctor()
        self.assertEqual(self.ma.get(f"/hastane/api/records/{self.kid}").status_code, 200)
        self.assertIn(str(self.kid), self.ma.get("/hastane/api/records").text)
        response = self.mb.get(f"/hastane/api/records/{self.kid}")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("A HASTASI", response.text)
        self.assertEqual(self.mb.get(f"/hastane/api/records/{self.kid}/audio").status_code, 404)
        self.assertNotIn(f'"id":{self.kid}', self.mb.get("/hastane/api/records").text.replace(" ", ""))

    def test_moved_doctor_cannot_open_old_hospital_records(self):
        self.move_doctor()
        web = TestClient(main.app)
        web.cookies.set(auth.COOKIE, auth.token_uret(self.doctor, "doctor"))
        self.assertEqual(web.get(f"/doctor/api/records/{self.kid}").status_code, 404)
        self.assertEqual(web.get(f"/doctor/audio/{self.kid}").status_code, 404)
        bearer = {"Authorization": f"Bearer {auth.api_token_uret(self.doctor, 'doctor')}"}
        self.assertEqual(web.get(f"/api/v1/mobile/records/{self.kid}", headers=bearer).status_code, 404)
        self.assertEqual(web.get("/api/v1/mobile/records", headers=bearer).json()["records"], [])
        # Yeni hastanedeki kaydı açılır.
        new = db.kaydet("B HASTASI", {}, {}, {}, owner_user=self.doctor, assigned_doctor_user=self.doctor)
        self.assertEqual(web.get(f"/doctor/api/records/{new}").status_code, 200)
        self.assertEqual(self.mb.get(f"/hastane/api/records/{new}").status_code, 200)
        self.assertEqual(self.ma.get(f"/hastane/api/records/{new}").status_code, 404)

    def test_old_records_get_their_hospital_on_upgrade(self):
        with db._lock, db._conn() as c:
            c.execute("UPDATE kayitlar SET hospital_id=NULL")
        db.init()
        self.move_doctor()
        self.assertEqual(self.ma.get(f"/hastane/api/records/{self.kid}").status_code, 200)
        self.assertEqual(self.mb.get(f"/hastane/api/records/{self.kid}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
