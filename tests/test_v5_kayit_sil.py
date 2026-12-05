"""Doktor kendi görüşme kaydını siler (5 Aralık 2026).

Aynı hastaya yanlış/tekrar alınan görüşmeler yan panelde ve doktor panelinde alt
alta birikiyordu, silinemiyordu. Artık doktor kendi kaydını silebilir; onay sorulur.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import db
import main

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "comed_bridge_extension"
H = {"X-OneNotes-Console": "1"}


class RecordDeleteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "sil.db"))
        self.db_patch.start()
        db.init()
        self.clients = []
        admin = self.client()
        admin.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        hid = admin.post("/admin/api/yonetim/hospitals", headers=H, json={"name": "Sil Hastanesi"}).json()["id"]
        self.doctor = admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": "Doktor Sil"}).json()["username"]
        self.other = admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": "Başka Doktor"}).json()["username"]
        self.kid = self.record(self.doctor)

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def client(self):
        c = TestClient(main.app)
        self.clients.append(c)
        return c

    def record(self, owner):
        return db.kaydet(transkript="t", hasta={}, doktor={}, yonetim={}, comed={}, usage={},
                         ses=b"ses", ses_mime="audio/webm", owner_user=owner,
                         metadata={"comed_patient": {"visit_id": "77", "patient_name": "Ayşe Yılmaz"}})

    def panel(self, user):
        c = self.client()
        c.cookies.set(auth.COOKIE, auth.token_uret(user, "doctor"))
        return c

    def bearer(self, user, role="doctor"):
        return {"Authorization": f"Bearer {auth.api_token_uret(user, role)}"}

    def test_doctor_deletes_own_record_from_the_panel(self):
        c = self.panel(self.doctor)
        self.assertEqual(c.delete(f"/doctor/api/records/{self.kid}").status_code, 200)
        self.assertIsNone(db.getir_for_doctor(self.kid, self.doctor))
        self.assertEqual(c.delete(f"/doctor/api/records/{self.kid}").status_code, 404)
        row = next(r for r in db.activity_list(limit=20) if r["kind"] == "record_delete")
        self.assertEqual(str(row["target"]), str(self.kid))

    def test_doctor_deletes_own_record_from_the_extension(self):
        r = self.client().delete(f"/api/v1/mobile/records/{self.kid}", headers=self.bearer(self.doctor))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(db.getir_for_doctor(self.kid, self.doctor))

    def test_cannot_delete_another_doctors_record(self):
        self.assertEqual(self.panel(self.other).delete(f"/doctor/api/records/{self.kid}").status_code, 404)
        self.assertEqual(self.client().delete(f"/api/v1/mobile/records/{self.kid}",
                                              headers=self.bearer(self.other)).status_code, 404)
        self.assertIsNotNone(db.getir_for_doctor(self.kid, self.doctor))

    def test_not_while_the_comed_transfer_is_running(self):
        transfer = db.comed_transfer_create(self.kid, {"visit_id": "77", "clinical_card_url": "https://x/kart"}, {})
        db.comed_transfer_update(transfer["id"], "filling")
        r = self.panel(self.doctor).delete(f"/doctor/api/records/{self.kid}")
        self.assertEqual(r.status_code, 409)
        self.assertIsNotNone(db.getir_for_doctor(self.kid, self.doctor))
        db.comed_transfer_update(transfer["id"], "completed")
        self.assertEqual(self.panel(self.doctor).delete(f"/doctor/api/records/{self.kid}").status_code, 200)
        self.assertIsNone(db.comed_transfer_status(self.kid))

    def test_patients_and_strangers_cannot_delete(self):
        self.assertEqual(self.client().delete(f"/api/v1/mobile/records/{self.kid}").status_code, 401)
        self.assertEqual(self.client().delete(f"/doctor/api/records/{self.kid}").status_code, 401)
        r = self.client().delete(f"/api/v1/mobile/records/{self.kid}", headers=self.bearer("12345@h1", "patient"))
        self.assertIn(r.status_code, (401, 403))
        self.assertIsNotNone(db.getir_for_doctor(self.kid, self.doctor))

    def test_both_screens_ask_before_deleting(self):
        doctor_js = (ROOT / "static" / "doctor.js").read_text(encoding="utf-8")
        self.assertIn('data-act="sil"', doctor_js)
        self.assertIn("if (!confirm(`Bu görüşme kaydı silinsin mi?", doctor_js)
        side = (EXT / "sidepanel.js").read_text(encoding="utf-8")
        self.assertIn("data-delete-yes", side)
        self.assertIn("Bu görüşme kaydı silinsin mi?", side)
        self.assertIn('{method: "DELETE"', side)
