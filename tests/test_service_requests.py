"""Görüşmede istenen tetkikler COMED'in "Hizmet İstem" ekranına taşınır.

Doktor görüşmede "EKG çekelim, EKO isteyelim" dediğinde bunlar eskiden yalnız
izlem-plan metnine yazılıyordu; doktor sonra COMED'de tek tek elle giriyordu.
Artık köprü bu istemleri de dolduruyor.

COMED'de hizmet istemleri muayene formunda DEĞİL, ayrı bir ekranda girilir:
``<kart adresi>?app-action=action-order-procedure``. Akış canlı ortamda
doğrulandı: hizmeti listeden seç → "Uygulayan" doktoru seç → Ekle.
"""

import unittest
from pathlib import Path

import comed_integration

ROOT = Path(__file__).resolve().parents[1]


class ServiceRequestNormalizationTests(unittest.TestCase):
    def _normalize(self, services):
        return comed_integration.normalize_draft(
            {"requested_services": services}
        )["fields"]["requested_services"]

    def test_keeps_name_and_reason(self):
        result = self._normalize([
            {"name": "Elektrokardiogram (EKG)", "reason": "eforla göğüs ağrısı"},
        ])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Elektrokardiogram (EKG)")
        self.assertEqual(result[0]["reason"], "eforla göğüs ağrısı")

    def test_accepts_plain_strings(self):
        result = self._normalize(["Ekokardiyografi"])
        self.assertEqual(result[0]["name"], "Transözofageal ekokardiografi")
        self.assertIsNone(result[0]["reason"])

    def test_drops_empty_and_duplicates(self):
        result = self._normalize([
            {"name": "EKG"},
            {"name": "  ekg  "},            # aynı hizmet, farklı yazım
            {"name": ""},                   # boş
            {"reason": "sebep var ama ad yok"},
            "   ",
        ])
        self.assertEqual([item["name"] for item in result], ["EKG"])

    def test_caps_the_list(self):
        # Sinir 8'den 25'e cikarildi: tek gorusmede 16 tetkik istenebildigi
        # canli olculdu (kardiyoloji paneli + grafi + doppler + EKG).
        result = self._normalize([{"name": f"Hizmet {i}"} for i in range(40)])
        self.assertLessEqual(len(result), 25)
        self.assertEqual(len(result), 25)

    def test_missing_field_is_not_required(self):
        """Tetkik istenmemiş olması zorunlu alan eksikliği sayılmamalı."""
        normalized = comed_integration.normalize_draft({})
        self.assertEqual(normalized["fields"]["requested_services"], [])
        self.assertNotIn("requested_services", normalized["missing_required"])

    def test_bundle_carries_the_services(self):
        record = {
            "id": 7,
            "comed": {
                "patient_complaint": "Göğüs ağrısı",
                "requested_services": [
                    {"name": "Elektrokardiogram (EKG)", "reason": "anjina şüphesi"},
                    {"name": "Ekokardiyografi"},
                ],
            },
        }
        patient = {
            "visit_id": "22207362",
            "clinical_card_id": "30416844",
            "clinical_card_url": "https://goztepetest.comed.mlpcare.com/card",
        }
        bundle = comed_integration.build_transfer_bundle(record, patient)
        istem = [r for r in bundle["requests"] if r["section"] == "service_requests"]
        self.assertEqual(len(istem), 1)
        self.assertEqual(
            [item["name"] for item in istem[0]["records"]],
            ["Elektrokardiogram (EKG)", "Transözofageal ekokardiografi"],
        )
        # İmza her durumda doktorda kalır.
        self.assertFalse(bundle["auto_sign"])
        self.assertTrue(
            any("Hizmet istemleri" in note for note in bundle["manual_review_notes"])
        )


class ServiceRequestPanelTests(unittest.TestCase):
    """Doktor, aktarımdan önce hangi istemlerin gireceğini görmeli."""

    def test_panel_lists_requested_services(self):
        # 24 Kasım 2026: istemler COMED taslağı sekmesindeki alan tablosunda satır
        # olarak görünür (comed_view.rows); tablo comed_alanlar haritasından kurulur.
        import comed_alanlar
        js = (ROOT / "static" / "report_view.js").read_text(encoding="utf-8")
        self.assertIn("comedTableHTML(k.comed_rows", js)
        self.assertTrue(any(row[0] == "requested_services" for row in comed_alanlar.LISTE_ALANLARI))
        self.assertEqual(set(comed_alanlar.ISTEM_UCLARI), {"Laboratuvar", "Radyoloji", "Hizmet"})

    def test_prompt_asks_for_services(self):
        prompts = (ROOT / "prompts.py").read_text(encoding="utf-8")
        self.assertIn("requested_services", prompts)
        # Uydurma istem üretilmesin.
        self.assertIn("AÇIKÇA istediği", prompts)


if __name__ == "__main__":
    unittest.main()
