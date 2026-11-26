"""v4.1.8: doktor paneli görüşmeleri COMED iş listesinin tarih aralığıyla açar.

Eklenti iş listesini eşitlerken COMED başlığındaki tarih kutusunu da gönderir
("18.08.2026 - 18.11.2026"). Sunucu onu doktor hesabına yazar, panel de tarih
süzgecini bu aralıkla doldurur.
"""
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import auth
import db
import main

ROOT = Path(__file__).resolve().parents[1]


class WorklistRangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        accounts = auth._doctor_accounts()
        cls.doctor = next(iter(accounts))
        cls.password = accounts[cls.doctor]["password"]

    def setUp(self):
        self.panel = TestClient(main.app)
        self.panel.post("/doctor/login", data={"user": self.doctor, "password": self.password},
                        follow_redirects=False)
        self.bridge = TestClient(main.app)
        # Doktor yan panelde COMED hesabını onaylamış (bkz. /bridge/bind).
        db.doctor_account_update(self.doctor, comed_personnel_id="5001")
        self.headers = {"Authorization": f"Bearer {auth.api_token_uret(self.doctor, 'doctor')}", "X-OneNotes-Comed-Host": (main._allowed_comed_host(self.doctor)[0]
                                                  or next(iter(db.extension_sites(active_only=True)), {}).get("host", "")),
                        "X-OneNotes-Comed-User": "5001"}

    def tearDown(self):
        self.panel.close()
        self.bridge.close()

    def sync(self, date_range, replace=True):
        items = [{"visit_id": "22207400", "patient_name": "Aralık Testi", "patient_no": "1"}]
        response = self.bridge.post("/api/v1/mobile/comed/worklist/sync", headers=self.headers,
                                    json={"items": items, "replace": replace, "date_range": date_range})
        self.assertEqual(response.status_code, 200, response.text)

    def panel_range(self):
        response = self.panel.get("/doctor/api/overview")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["worklist_range"]

    def test_comed_range_reaches_the_panel(self):
        self.sync("18.08.2026 - 18.11.2026")
        self.assertEqual(self.panel_range(), {"from": "2026-08-18", "to": "2026-11-18"})

    def test_bad_or_partial_ranges_keep_the_last_good_one(self):
        self.sync("01.09.2026 - 30.09.2026")
        for bad in (None, "", "bugün", "31.02.2026 - 01.03.2026", "30.09.2026 - 01.09.2026"):
            with self.subTest(date_range=bad):
                self.sync(bad)
                self.assertEqual(self.panel_range(), {"from": "2026-09-01", "to": "2026-09-30"})

    def test_single_card_sync_does_not_change_the_range(self):
        """Açılan karttan gelen tek hasta (replace=False) listenin aralığı değildir."""
        self.sync("01.10.2026 - 31.10.2026")
        self.sync("05.10.2026 - 05.10.2026", replace=False)
        self.assertEqual(self.panel_range(), {"from": "2026-10-01", "to": "2026-10-31"})

    def test_extension_sends_the_picker_range(self):
        for folder in ("comed_bridge_extension", "store_assets/chrome_magaza_paketi"):
            with self.subTest(folder=folder):
                text = (ROOT / folder / "content.js").read_text(encoding="utf-8")
                self.assertIn("date_range: dateRange || null", text)

    def test_panel_defaults_to_the_comed_range(self):
        text = (ROOT / "static/doctor.js").read_text(encoding="utf-8")
        self.assertIn("applyComedRange(overview.worklist_range)", text)
        self.assertIn("setMonth(start.getMonth() - 3)", text)


if __name__ == "__main__":
    unittest.main()
