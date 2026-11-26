"""v4.1.11: doktorun COMED'de tamamlaması gerekenler görünür.

18 Kasım canlı testi (Polat Niyazi Özeken, kayıt #19): kart "8 alan yazıldı"
dedi ama doktor yalnız atlanan iki kalemi gördü. Ağrı skoru eksikti (doktor
panelinde İngilizce "pain" yazıyordu), nabız 100 ve "1 saat önce" görüşmede
olmayan yer tutuculardı; hiçbir panelde görünmüyordu. Sol ayak bileği tanısı
da "taraf 'left' desteklenmiyor" diye atlanmıştı (test_comed_api'de).
"""
import unittest
from pathlib import Path

import comed_integration
import main

ROOT = Path(__file__).resolve().parents[1]

BUNDLE_19 = {
    "missing_required": ["pain"],
    "fallback_fields": ["complaint_start_date", "exam_simple_textarea", "is_control_suggested",
                        "patient_story", "profile.reviewed", "review_of_system_simple",
                        "treatment_note_v2", "treatment_plan_label", "vitals.pulse"],
    "requests": [{"fields": {"vitals": {"pulse": 100}, "is_control_suggested": False,
                             "complaint_start_date": {"value": 1, "unit": "hour", "before": True}}}],
}


class DoctorFollowupTests(unittest.TestCase):
    def test_missing_pain_score_and_ai_filled_fields_are_named_in_turkish(self):
        items = {(f["status"], f["section"], f["item"]) for f in comed_integration.doctor_followups(BUNDLE_19)}
        self.assertIn(("eksik", "Ağrı", "Skor (0–10)"), items)
        # 25 Kasım: görüşmede geçmeyen zorunlu alanlar değeriyle "AI doldurdu".
        self.assertIn(("ai", "Başlangıç tarihi", "1 saat önce"), items)
        self.assertIn(("ai", "Kontrol önerisi", "Önerilmedi"), items)
        self.assertNotIn("pain", {f["item"] for f in comed_integration.doctor_followups(BUNDLE_19)})
        # Nabız, öykü, sistem sorgusu artık zorunlu değil: eski paketteki yer
        # tutucuları doktora iş olarak gösterilmez; iç işaretler de yok.
        sections = {section for _, section, _ in items}
        self.assertFalse(sections & {"Vital bulgular", "Sistem sorgusu", "Ağrı skoru"})
        # Öykü 26 Kasım'dan beri boş bırakılmaz; doldurulduysa "AI doldurdu" listesinde.
        self.assertIn("Öykü", sections)
        self.assertFalse([i for i in items if "reviewed" in i[2] or "control" in i[2]])

    def test_side_panel_review_lists_them_after_the_transfer(self):
        transfer = {"id": 19, "status": "ready_for_review", "stale": False, "error": None,
                    "followups": comed_integration.doctor_followups(BUNDLE_19),
                    "debug": {"report": {"items": [
                        {"section": "Tanı", "item": "R10.4", "status": "eklendi"},
                        {"section": "İlaç", "item": "Parol", "status": "atlandı", "detail": "x"}]}}}
        panel = main._panel_transfer(transfer)
        self.assertEqual(panel["written"], 1)
        sections = [(r["section"], r["item"]) for r in panel["review"]]
        self.assertEqual(sections[0], ("İlaç", "Parol"))
        self.assertIn(("Ağrı", "Skor (0–10)"), sections)
        self.assertIn(("Kontrol önerisi", "Önerilmedi"), sections)
        self.assertNotIn("Vital bulgular", {section for section, _ in sections})
        # Aktarım bitmeden liste boş: henüz karta bir şey yazılmadı.
        self.assertEqual(main._panel_transfer({**transfer, "status": "queued", "debug": {}})["review"], [])

    def test_doctor_panel_uses_the_labels(self):
        js = (ROOT / "static" / "report_view.js").read_text(encoding="utf-8")
        self.assertIn("transfer.followups", js)
        self.assertIn("AI doldurdu, kontrol edin", js)
        side = (ROOT / "comed_bridge_extension" / "sidepanel.js").read_text(encoding="utf-8")
        self.assertIn('r.status === "ai"', side)
        self.assertIn("AI doldurdu, kontrol edin", side)


if __name__ == "__main__":
    unittest.main()
