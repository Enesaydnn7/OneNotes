"""v4.1.6: aktarılanlar COMED kartından silinince panel bunu görür."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import comed_api
import db
import main

ROOT = Path(__file__).resolve().parents[1]
SINCE = datetime(2026, 11, 17, 11, 0)


def ok(data):
    return {"ok": True, "status": 200, "data": {"data": data}}


def card(documents=(), diagnoses=(), plans=()):
    return {"visit": ok([{"id": 8, "patientId": 3}]), "documents": ok(list(documents)),
            "visit_diagnoses": ok(list(diagnoses)), "plans": ok(list(plans))}


EXAM = {"document": "examination_v2", "documentProcessState": 1,
        "values": {"patient_complaint": [{"values": [{"text": "Karın ağrısı"}]}]}}
EMPTY_EXAM = {"document": "examination_v2", "documentProcessState": 1,
              "values": {"patient_complaint": [{"values": [{"text": ""}]}], "complaint_start_date": [{"values": ["1"]}]}}


class CardCheckPlanTests(unittest.TestCase):
    def test_reads_visit_first_then_cards_contents_only_with_read_calls(self):
        first = comed_api.card_check(8, SINCE, {})
        self.assertEqual([c["id"] for c in first["calls"]], ["visit"])
        second = comed_api.card_check(8, SINCE, {"visit": ok([{"id": 8, "patientId": 3}])})
        self.assertEqual({c["id"] for c in second["calls"]}, {"documents", "visit_diagnoses", "plans"})
        for call in first["calls"] + second["calls"]:
            self.assertRegex(call["path"], r"/get")

    def test_cleared_card_is_reported_as_removed(self):
        self.assertIs(comed_api.card_check(8, SINCE, card(documents=[EMPTY_EXAM]))["present"], False)
        self.assertIs(comed_api.card_check(8, SINCE, card(diagnoses=[{"icd": {"code": "R10.4"}, "disabled": True}]))["present"], False)

    def test_anything_left_on_the_card_keeps_the_transfer(self):
        self.assertTrue(comed_api.card_check(8, SINCE, card(documents=[EXAM]))["present"])
        self.assertTrue(comed_api.card_check(8, SINCE, card(diagnoses=[{"icd": {"code": "R10.4"}}]))["present"])
        self.assertTrue(comed_api.card_check(8, SINCE, card(plans=[{"title": "Hemogram"}]))["present"])

    def test_only_the_latest_exam_document_counts(self):
        """25 Kasım 2026: eski taslakta metin kaldı diye boş kart "karta yazıldı" görünüyordu."""
        step = comed_api.card_check(8, SINCE, card(documents=[EMPTY_EXAM, EXAM], plans=[{"title": "EKG"}]))
        self.assertTrue(step["present"])
        self.assertEqual(step["parts"], {"text": False, "dx": False, "plan": True})
        self.assertIs(comed_api.card_check(8, SINCE, card(documents=[EMPTY_EXAM, EXAM]))["present"], False)

    def test_failed_read_never_decides(self):
        results = card()
        results["plans"] = {"ok": False, "status": 500, "data": None, "error": "x"}
        self.assertIsNone(comed_api.card_check(8, SINCE, results)["present"])


class CardCheckEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "check.db"))
        self.db_patch.start()
        db.init()
        self.client = TestClient(main.app)
        self.headers = {"Authorization": f"Bearer {auth.api_token_uret('dr-enes', 'doctor')}",
                        "X-OneNotes-Comed-Host": "goztepetest.comed.mlpcare.com"}  # varsayılan COMED

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def transfer(self, status="ready_for_review", user="dr-enes"):
        rid = db.kaydet("x", {"ozet": "x"}, {"epikriz": {}}, {}, owner_user=user)
        t = db.comed_transfer_create(rid, {"visit_id": "8"}, {}, requested_by=user)
        db.comed_transfer_update(t["id"], status, None, {"report": {"items": [
            {"section": "Tanı", "item": "M25.57", "status": "atlandı"}]}})
        return rid, t["id"]

    def post(self, results):
        return self.client.post("/api/v1/mobile/comed/bridge/card-check", headers=self.headers,
                                json={"visit_id": "8", "results": results})

    def test_cleared_card_marks_transfer_removed_and_panels_show_it_unsent(self):
        rid, tid = self.transfer()
        response = self.post({})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["quiet"])
        self.assertEqual(response.json()["calls"][0]["id"], "visit")
        self.assertTrue(self.post(card(documents=[EMPTY_EXAM])).json()["removed"])
        self.assertEqual(db.comed_transfer_get(tid)["status"], "removed")
        # Bir daha yoklanacak aktarım kalmadı.
        self.assertEqual(self.post({}).json(), {"calls": [], "done": True, "quiet": True})

    def test_card_with_content_keeps_status(self):
        _rid, tid = self.transfer()
        self.assertNotIn("removed", self.post(card(documents=[EXAM])).json())
        self.assertEqual(db.comed_transfer_get(tid)["status"], "ready_for_review")

    def test_other_doctors_transfer_is_not_touched(self):
        _rid, tid = self.transfer(user="dr-baska")
        self.assertEqual(self.post(card()).json()["calls"], [])
        self.assertEqual(db.comed_transfer_get(tid)["status"], "ready_for_review")


class PanelsTreatRemovedAsUnsentTests(unittest.TestCase):
    def test_side_panel_and_doctor_panel_offer_a_fresh_transfer(self):
        side = (ROOT / "comed_bridge_extension" / "sidepanel.js").read_text(encoding="utf-8")
        self.assertIn('removed: ["Karttan silinmiş"', side)
        self.assertIn('!["failed", "removed"].includes(t.status)', side)
        doctor = (ROOT / "static" / "doctor.js").read_text(encoding="utf-8")
        self.assertIn('"ready_for_review", "removed"].includes(r.comed_status)', doctor)
        content = (ROOT / "comed_bridge_extension" / "content.js").read_text(encoding="utf-8")
        self.assertIn("await checkCardStillHasTransfer()", content)
        background = (ROOT / "comed_bridge_extension" / "background.js").read_text(encoding="utf-8")
        self.assertIn("!data?.quiet", background)
