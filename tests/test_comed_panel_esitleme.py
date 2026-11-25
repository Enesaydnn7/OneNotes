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
# 25 Kasım: COMED hizmet isteminde veritabanı hatası; yanıt gövdesinde yığın izi,
# iç sunucu adresi ve istek gövdesi vardı, panel hepsini olduğu gibi gösterdi.
COMED_DB_ERROR = (
    '{\n  "description": "Veritabanı Hatası: An error occurred while updating the entries. '
    "Invalid column name 'OkuyanDoktorId'.   at Pusula.EF.PusulaEntities.SaveChanges() in "
    'C:\\\\PusulaTfs-Release\\\\HBYS\\\\x.cs:line 747",\n'
    '  "endpoint": "http://localhost:9902/api/order/procedureOrder",\n'
    '  "request": {"procedureModels": [{"executerDepartmentId": 19}]}\n}')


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
        # 25 Kasım: nabız zorunlu değil; görüşmede yoksa yazılmaz (eskiden 100).
        self.assertIsNone(fields["vitals"].get("pulse"))
        self.assertNotIn("Nabız", e["fizikMuayene"])
        # Görüşmede geçmeyen zorunlu alanlar "AI doldurdu" diye işaretli.
        self.assertIn(comed_view.AI_DOLDURDU, e["baslangic"])
        self.assertIn(comed_view.AI_DOLDURDU, e["fizikMuayene"])
        self.assertEqual(e["agriSkoru"], f"yok ({comed_view.AI_DOLDURDU})")
        self.assertEqual(e["kontrol"]["not"], f"önerilmedi ({comed_view.AI_DOLDURDU})")
        self.assertNotIn(comed_view.AI_DOLDURDU, e["sikayet"])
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
                {"section": "Hizmet", "item": "Transözofageal ekokardiografi", "status": "hata",
                 "detail": COMED_DB_ERROR},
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
        self.assertEqual({x["kalem"] for x in sync["yazilamayan"]},
                         {"Parol", "Ayak Bileği Grafisi (Sağ)", "Transözofageal ekokardiografi"})
        # COMED'in iç hata ayrıntısı (adres, yığın izi, istek) doktora gösterilmez.
        eko = [x for x in e["lab"] if "ekokardiografi" in x][0]
        self.assertIn("COMED'e yazılamadı (veritabanı hatası, COMED tarafında)", eko)
        shown = json.dumps([e, sync, body["comed_rows"]], ensure_ascii=False)
        for leak in ("localhost", "PusulaTfs", "OkuyanDoktorId", "procedureModels", "endpoint"):
            self.assertNotIn(leak, shown)
        self.assertIn("Kontrol önerisi: Önerilmedi", sync["ai"])
        self.assertFalse(any("Nabız" in x for x in sync["ai"]))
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


@pytest.mark.real_accounts
class ComedAlanTablosuTests(ComedPanelEsitlemeTests):
    """COMED taslağı sekmesindeki alan tablosu (comed_view.rows)."""

    def row(self, rows, key, contains=""):
        return next(r for r in rows if r["anahtar"] == key and contains in r["deger"])

    def test_rows_before_transfer(self):
        rows = self.record()["comed_rows"]
        pulse = self.row(rows, "vitals.pulse")
        self.assertEqual((pulse["kaynak"], pulse["zorunlu"], pulse["deger"]), ("boş", False, ""))
        self.assertEqual(pulse["uc"], "forms/document/saveDocumentProcesses")
        exam = self.row(rows, "exam_simple_textarea")
        self.assertEqual((exam["kaynak"], exam["zorunlu"]), ("AI çıkarımı", True))
        complaint = self.row(rows, "patient_complaint")
        self.assertEqual((complaint["kaynak"], complaint["deger"]), ("görüşme", COMED["patient_complaint"]))
        self.assertEqual(self.row(rows, "vitals.pressure")["deger"], "120/80 mmHg")
        self.assertEqual(self.row(rows, "requested_drugs", "Parol")["uc"], "pharmacy/medication/saveOrders")
        self.assertEqual(self.row(rows, "profile.family_history")["deger"], "Annesi: Guatr")
        self.assertTrue(all(r["durum"] in {"aktarılmadı", "doktor girmeli"} for r in rows if r["deger"]))

    def test_rows_after_transfer(self):
        record = db.getir(self.kid)
        bundle = comed_integration.build_transfer_bundle(record, PATIENT)
        transfer = db.comed_transfer_create(self.kid, PATIENT, bundle, "dr-esit")
        db.comed_transfer_update(transfer["id"], "ready_for_review", debug={"report": {"items": [
            {"section": "Muayene", "item": "Muayene formu + Sistem Sorgulama", "status": "oluşturuldu",
             "detail": "belge 7"},
            {"section": "İlaç", "item": "Parol 500 mg", "status": "atlandı", "detail": "ilaç etkileşimi"},
            {"section": "Radyoloji", "item": "Ayak Bileği Grafisi (Sağ)", "status": "hata", "detail": "katalogda yok"},
            {"section": "Tanı", "item": "R07.4", "status": "eklendi"},
            {"section": "Soygeçmiş", "item": "Annesi: Guatr", "status": "mevcut"},
        ]}})
        rows = self.record()["comed_rows"]
        drug = self.row(rows, "requested_drugs", "Parol")
        self.assertEqual((drug["durum"], drug["neden"]), ("yazılamadı", "ilaç etkileşimi"))
        xray = self.row(rows, "requested_services", "Ayak")
        self.assertEqual((xray["durum"], xray["uc"]), ("yazılamadı", "radiology/saveOrders"))
        self.assertEqual(self.row(rows, "diagnoses")["durum"], "yazıldı")
        self.assertEqual(self.row(rows, "profile.family_history")["durum"], "zaten vardı")
        complaint = self.row(rows, "patient_complaint")
        self.assertEqual((complaint["durum"], complaint["neden"]), ("yazıldı", ""))
        self.assertEqual(self.row(rows, "vitals.spo2")["durum"], "boş bırakıldı")


class ReportViewScriptTests(unittest.TestCase):
    def test_regex_literals_are_on_one_line(self):
        # 24 Kasım: mark() içindeki satır sonu düzenli ifadesi dosyaya gerçek satır
        # sonu olarak yazılmış, panel JS'i SyntaxError ile hiç çalışmamıştı.
        js = (Path(main.__file__).parent / "static" / "report_view.js").read_text(encoding="utf-8")
        self.assertFalse([line for line in js.splitlines() if line.rstrip().endswith("replace(/")])
        self.assertIn("split(/" + chr(92) + "n/)", js)


if __name__ == "__main__":
    unittest.main()
