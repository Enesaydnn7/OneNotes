"""Doktor panelindeki epikriz, COMED'e giden veriyle aynı olmalı (24 Kasım 2026).

13 Kasım kaydı: panel "nabız 128, taşikardi, ateş" diyordu; COMED'e "tansiyon
120/80, nabız 100 (yer tutucu), göğüs ağrısı kodları" gitti; Parol ve ayak bileği
grafisi COMED'e yazılamadı ama panel bunu söylemiyordu.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import comed_integration
import comed_view
import db
import main

DOKTOR = {"epikriz": {
    "gorusmeTarihi": "13.11.2026", "sikayet": "Kalpte sızlama, ateş",
    "fizikMuayene": "Nabız 128 (muhtemelen)", "onTani": "Taşikardi",
    "icd": [{"kod": "R00.0", "aciklama": "Taşikardi"}, {"kod": "R50.9", "aciklama": "Ateş"}],
    "lab": ["istendi: Ekokardiyografi (ECO)"], "tedavi": ["Parol"],
    "soygecmis": ["Annesinde doğaktır"],
}, "koclugu": {"guclu": ["Açık soru sordu"]}}
COMED = {
    "patient_complaint": "Kalbimde ara ara bir sızlama oluyor.",
    "patient_story": "Hasta kalbinde ara ara sızlama hissettiğini belirtiyor.",
    "vitals": {"pressure_systolic": 120, "pressure_diastolic": 80, "temperature_v2": 38.0},
    "profile": {"family_history": [{"relationship": "Annesi", "condition": "Guatr"}],
                "addictions": [{"name": "Sigara", "description": "Günde iki paket"}]},
    "diagnoses": [{"code": "R07.4", "description": "Göğüs ağrısı, tanımlanmamış",
                   "diagnosis_type": "preliminary"}],
    "requested_services": [{"name": "Ekokardiyografi", "screen": "hizmet"},
                           {"name": "Ayak Bileği Grafisi (Sağ)", "screen": "tetkik"}],
    "requested_drugs": [{"name": "Parol", "frequency_per_day": 3, "reason": "Ateş ve ağrı"}],
}
PATIENT = {"visit_id": "22207363", "clinical_card_id": "1", "patient_name": "Test"}


@pytest.mark.real_accounts
class ComedPanelEsitlemeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "t.db")),
            patch.object(db, "DEFAULT_COMED_SITE", None),
        ]
        for item in self.patches:
            item.start()
        db.init()
        db.doctor_account_create("dr-esit", "Dr. Eşit", None, auth.sifre_hashle("x"))
        self.kid = db.kaydet(transkript="Doktor: Nabzınız kaç? Hasta: 12-8.", hasta={}, doktor=DOKTOR,
                             yonetim={}, comed=COMED, usage={}, owner_user="dr-esit")
        self.client = TestClient(main.app)
        self.client.cookies.set(auth.COOKIE, auth.token_uret("dr-esit", "doctor"))

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def record(self):
        response = self.client.get(f"/doctor/api/records/{self.kid}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_before_transfer_panel_shows_what_will_be_sent(self):
        body = self.record()
        e = body["doktor"]["epikriz"]
        fields = comed_integration.transfer_fields(db.getir(self.kid))["fields"]
        self.assertEqual(body["comed_sync"]["kaynak"], "taslak")
        self.assertEqual(body["comed"], fields)
        self.assertEqual(e["sikayet"], COMED["patient_complaint"])
        self.assertEqual([i["kod"] for i in e["icd"]], ["R07.4"])
        self.assertNotIn("Taşikardi", json.dumps(e, ensure_ascii=False))
        self.assertIn("Tansiyon 120/80 mmHg", e["fizikMuayene"])
        self.assertIn(f"Nabız {fields['vitals']['pulse']}/dk ({comed_view.VARSAYILAN})", e["fizikMuayene"])
        self.assertIn(comed_view.VARSAYILAN, e["baslangic"])
        services = [s["name"] for s in fields["requested_services"]]
        self.assertEqual(e["lab"], [f"istendi: {name}" for name in services])
        self.assertEqual(e["soygecmis"], ["Annesi: Guatr"])
        self.assertEqual(e["gorusmeTarihi"], "13.11.2026")
        self.assertEqual(body["doktor"]["koclugu"], DOKTOR["koclugu"])

    def test_after_transfer_panel_shows_sent_bundle_and_unwritten_items(self):
        record = db.getir(self.kid)
        bundle = comed_integration.build_transfer_bundle(record, PATIENT)
        transfer = db.comed_transfer_create(self.kid, PATIENT, bundle, "dr-esit")
        db.comed_transfer_update(transfer["id"], "ready_for_review", debug={"report": {
            "items": [
                {"section": "İlaç", "item": "Parol", "status": "atlandı",
                 "detail": "COMED güvenlik kontrolü: ilaç etkileşimi (ATC çakışması)"},
                {"section": "Tetkik", "item": "Ayak Bileği Grafisi (Sağ)", "status": "atlandı",
                 "detail": "katalogda bulunamadı"},
                {"section": "Tanı", "item": "R07.4", "status": "eklendi"},
            ],
            "notes": ["Sistem Sorgulama 'Dolaşım Sistemi: Sızlama' COMED seçeneklerinde yok"],
        }})
        body = self.record()
        e, sync = body["doktor"]["epikriz"], body["comed_sync"]
        self.assertEqual(sync["kaynak"], "aktarım")
        self.assertEqual(body["comed"], bundle["requests"][0]["fields"])
        self.assertEqual(len(e["tedavi"]), 1)
        self.assertTrue(e["tedavi"][0].startswith("Parol"))
        self.assertIn("COMED'e yazılamadı: COMED güvenlik kontrolü", e["tedavi"][0])
        grafi = [x for x in e["lab"] if "Ayak Bileği" in x][0]
        self.assertIn("COMED'e yazılamadı: katalogda bulunamadı", grafi)
        self.assertEqual({x["kalem"] for x in sync["yazilamayan"]}, {"Parol", "Ayak Bileği Grafisi (Sağ)"})
        self.assertTrue(any("Nabız" in x for x in sync["varsayilan"]))
        self.assertEqual(sync["notlar"], ["Sistem Sorgulama 'Dolaşım Sistemi: Sızlama' COMED seçeneklerinde yok"])

    def test_stored_record_and_transfer_bundle_unchanged(self):
        before = db.getir(self.kid)
        self.record()
        after = db.getir(self.kid)
        self.assertEqual(after["doktor"], DOKTOR)
        self.assertEqual(after["comed"], before["comed"])
        bundle = comed_integration.build_transfer_bundle(after, PATIENT)
        self.assertEqual(bundle["requests"][0]["fields"], comed_integration.transfer_fields(after)["fields"])

    def test_pdf_uses_aligned_epikriz(self):
        captured = {}
        real = main.pdf_report.build_pdf

        def spy(rec, data):
            captured["data"] = data
            return real(rec, data)
        with patch.object(main.pdf_report, "build_pdf", side_effect=spy):
            response = self.client.get(f"/doctor/pdf/{self.kid}/doktor")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertEqual(captured["data"]["epikriz"]["sikayet"], COMED["patient_complaint"])

    def test_side_panel_epikriz_is_aligned(self):
        token = auth.api_token_uret("dr-esit", "doctor")
        response = TestClient(main.app).get(f"/api/v1/mobile/comed/records/{self.kid}/epikriz",
                                            headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([i["kod"] for i in response.json()["epikriz"]["icd"]], ["R07.4"])

    def test_record_without_comed_draft_is_left_alone(self):
        kid = db.kaydet(transkript="t", hasta={}, doktor=DOKTOR, yonetim={}, comed={}, usage={},
                        owner_user="dr-esit")
        body = self.client.get(f"/doctor/api/records/{kid}").json()
        self.assertEqual(body["doktor"], DOKTOR)
        self.assertNotIn("comed_sync", body)


class ReportViewScriptTests(unittest.TestCase):
    def test_regex_literals_are_on_one_line(self):
        # 24 Kasım: mark() içindeki satır sonu düzenli ifadesi dosyaya gerçek satır
        # sonu olarak yazılmış, panel JS'i SyntaxError ile hiç çalışmamıştı.
        js = (Path(main.__file__).parent / "static" / "report_view.js").read_text(encoding="utf-8")
        self.assertFalse([line for line in js.splitlines() if line.rstrip().endswith("replace(/")])
        self.assertIn("replace(/" + chr(92) + "n/g", js)


if __name__ == "__main__":
    unittest.main()
