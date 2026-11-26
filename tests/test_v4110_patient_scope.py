"""v4.1.10: hasta oturumu hastaneye bağlı.

Hasta numarası her hastanenin COMED'inde 1'den başlar. Önceden hasta yalnız
numarasıyla oturum açıyordu: X Hastanesi'nin 1 numaralı hastası MLP'nin 1
numaralı hastasının randevusunu ve ses kaydı/raporunu görebiliyordu.
"""
from urllib.parse import urlsplit
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import db
import main

H = {"X-OneNotes-Console": "1"}
BIRTH = "01.09.1994"


@pytest.mark.real_accounts
class PatientHospitalScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "scope.db")),
            patch.object(db, "DEFAULT_COMED_SITE", None),
            patch.object(auth, "PATIENT_TEST_OTP_ENABLED", True),
        ]
        for item in self.patches:
            item.start()
        db.init()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.client = TestClient(main.app)
        self.mlp = self.doctor("MLP", "https://dev.comed.mlpcare.com/tr-tr/medical")
        self.x = self.doctor("X Hastanesi", "https://goztepe.comed.mlpcare.com/tr-tr/medical")
        # İki hastanede aynı hasta numarası, aynı doğum tarihi değil.
        self.sync(self.mlp, "1001", "Ali (MLP)", "476644", "01.09.1994")
        self.sync(self.x, "5001", "Veli (X)", "476644", "02.02.1980")

    def tearDown(self):
        self.admin.close()
        self.client.close()
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def doctor(self, hospital, web_base):
        hid = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": hospital, "comed_web_base": web_base}).json()["id"]
        username = self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": f"Dr. {hospital}"}).json()["username"]
        # Doktor yan panelde COMED hesabını onaylamış (bkz. /bridge/bind).
        db.doctor_account_update(username, comed_personnel_id=str(4000 + int(hid)))
        return {"user": username, "hid": hid, "token": auth.api_token_uret(username, "doctor"),
                "host": urlsplit(web_base).hostname}

    def sync(self, doctor, visit_id, name, patient_no, birth):
        response = self.client.post("/api/v1/mobile/comed/worklist/sync", headers={
            "Authorization": f"Bearer {doctor['token']}", "X-OneNotes-Comed-Host": doctor["host"],
            "X-OneNotes-Comed-User": str(4000 + int(doctor["hid"]))}, json={"items": [{
                "visit_id": visit_id, "patient_name": name, "patient_no": patient_no,
                "birth_date": birth}], "replace": True})
        self.assertEqual(response.status_code, 200, response.text)

    def login(self, number, birth):
        start = self.client.post("/api/v1/mobile/auth/patient/otp/start",
                                 json={"tckn": number, "birth_date": birth})
        self.assertEqual(start.status_code, 200, start.text)
        verify = self.client.post("/api/v1/mobile/auth/patient/otp/verify", json={
            "challenge_id": start.json()["challenge_id"], "code": auth.PATIENT_TEST_OTP})
        self.assertEqual(verify.status_code, 200, verify.text)
        return verify.json()

    def worklist(self, token):
        return [item["patient_name"] for item in self.client.get(
            "/api/v1/mobile/comed/worklist", headers={"Authorization": f"Bearer {token}"}).json()["items"]]

    def test_same_patient_number_in_two_hospitals_stays_apart(self):
        ali = self.login("476644", "01.09.1994")
        veli = self.login("476644", "02.02.1980")
        self.assertEqual(ali["user"]["username"], f"476644@h{self.mlp['hid']}")
        self.assertEqual(ali["user"]["patient_no"], "476644")
        self.assertEqual(ali["user"]["display_name"], "Ali (MLP)")
        self.assertEqual(veli["user"]["display_name"], "Veli (X)")
        self.assertEqual(self.worklist(ali["access_token"]), ["Ali (MLP)"])
        self.assertEqual(self.worklist(veli["access_token"]), ["Veli (X)"])

    def test_patient_records_are_not_shared_across_hospitals(self):
        ali = auth.patient_user("476644", self.mlp["hid"])
        veli = auth.patient_user("476644", self.x["hid"])
        kid = db.kaydet("metin", {}, {}, {}, metadata={"api_role": "patient", "api_user": ali},
                        owner_user=ali, assigned_doctor_user=self.mlp["user"])
        records = lambda user: [r["id"] for r in self.client.get(
            "/api/v1/mobile/records", headers={
                "Authorization": f"Bearer {auth.api_token_uret(user, 'patient')}"}).json()["records"]]
        self.assertEqual(records(ali), [kid])
        self.assertEqual(records(veli), [])

    def test_patient_recording_goes_to_own_hospital_doctor(self):
        # Aynı hasta no ve aynı ziyaret no iki hastanede: kayıt kendi doktoruna düşer.
        self.sync(self.x, "1001", "Veli (X)", "476644", "02.02.1980")
        self.assertEqual(db.comed_assigned_doctor("476644", "1001", hospital_id=self.mlp["hid"]),
                         self.mlp["user"])
        self.assertEqual(db.comed_assigned_doctor("476644", "1001", hospital_id=self.x["hid"]),
                         self.x["user"])

    def test_old_patient_records_move_to_their_hospital(self):
        with db._lock, db._conn() as c:
            c.execute(
                "INSERT INTO kayitlar (olusturma, transkript, metadata, owner_user, assigned_doctor_user)"
                " VALUES (?,?,?,?,?)",
                ("2026-11-01T10:00:00", "eski", json.dumps({"api_role": "patient"}), "476644", self.x["user"]))
        db.init()
        db.init()  # ikinci açılış bir şey değiştirmez
        with db._lock, db._conn() as c:
            owner = c.execute("SELECT owner_user FROM kayitlar WHERE transkript='eski'").fetchone()[0]
        self.assertEqual(owner, f"476644@h{self.x['hid']}")

    def test_token_scope_round_trip(self):
        self.assertEqual(auth.patient_scope(auth.patient_user("476644", 3)), ("476644", 3))
        self.assertEqual(auth.patient_scope("476644"), ("476644", 0))
        self.assertEqual(auth.patient_user("476644", 0), "476644")


if __name__ == "__main__":
    unittest.main()
