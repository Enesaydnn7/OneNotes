"""Canli kontrol (5 Kasim) bulgulari: ozgecmis, dusme riski, agri niteligi.

Gorusmede soylenen ve taslakta OLAN bilgiler COMED'e yazilmiyordu:
- Dusme riski hep "Yok": baslikta "E29yil22.10.1997" bitisik, yas okunmuyordu.
- "Bastirici" tekrar aktarimda aç/kapa dugmesine yeniden basilip kalkiyordu.
- Egitim secenekleri .co-select__item; clickText bunlari bulamiyordu.
- Katalogda olmayan ozgecmis kaydi (isitme cihazi, fizik tedavi...) kayboluyordu.
- "Apandisit" katalogda yok, "Apendektomi" var.
"""

import unittest
from pathlib import Path

import comed_integration

ROOT = Path(__file__).resolve().parents[1]
CONTENT = (ROOT / "comed_bridge_extension" / "content.js").read_text(encoding="utf-8")


class BridgeProfileTests(unittest.TestCase):
    def test_no_first_word_retry(self):
        """CANLI: "Kan" aramasi "Tam Kan" seciyordu."""
        self.assertNotIn("chooseAutocomplete(input, firstWord)", CONTENT)

class OperationAliasTests(unittest.TestCase):
    def ops(self, name):
        out = comed_integration.normalize_draft({"profile": {"operations": [{"name": name}]}})
        return out.get("fields", out)["profile"]["operations"][0]["name"]

    def test_appendicitis(self):
        for ad in ("Apandisit Ameliyatı", "apandisit", "Apendisit ameliyatı"):
            with self.subTest(ad=ad):
                self.assertEqual(self.ops(ad), "Apendektomi")

    def test_unknown_left_alone(self):
        self.assertEqual(self.ops("Bypass"), "Bypass")


if __name__ == "__main__":
    unittest.main()


def test_aspirin_allergy_maps_to_catalogue_name():
    import comed_integration as ci
    assert ci._comed_alias("Aspirin", ci._ALLERGY_ALIASES) == "Asetilsalisilik asit"
    assert ci._comed_alias("Penisilin", ci._ALLERGY_ALIASES) == "Penisilin"

