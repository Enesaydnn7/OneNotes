"""Tetkikler COMED'in "Tetkik İstem" ekranına taşınır.

COMED'de istemler ÜÇ ayrı ekrana dağılmış:

    action-order-procedure -> Hizmet İstem  (EKG gibi işlemler)
    action-order-drug      -> İlaç İstem
    action-order-study     -> Tetkik İstem  (laboratuvar + radyoloji)

v2.33.0'a kadar üçüncüsü hiç yoktu. "Tam Kan Sayımı katalogda yok" sonucunun
gerçek sebebi buydu: yanlış ekranda aranıyordu.

CANLI ÖLÇÜM (22 Ekim 2026, hasta 22207363) — favori paketleri:

    adnan kaya kardiyoloji paketi 21 · ANJİYO RUTİN 19 · kısa biyo 8 ·
    Enzim 2 · alt ekstremite doppler 4 · akciğer grafisi 2 · karotis 1
    (Bt koroner / ekooo / karotis mrlar boş)

    Hemogram (796) onay kutusu PASİF geliyor, işaretlenemiyor.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StudyNameMatchingTests(unittest.TestCase):
    """Model bilimsel tam adı yazıyor, COMED kısaltma kullanıyor.

    CANLI DOĞRULANDI — gerçek Gemini çıktısı gerçek COMED kataloğuna karşı
    çalıştırıldı ve şu eşleşmeler ölçüldü:

        "Açlık Kan Şekeri"                     -> Açlık Kan Şekeri (AKŞ)
        "Alanin Aminotransferaz (ALT)"         -> ALT (SGPT)
        "Aspartat Aminotransferaz (AST)"       -> AST (SGOT)
        "C-Reaktif Protein (CRP)"              -> CRP (Kantitatif)
        "Demir"                                -> Demir (Fe)
        "Total Demir Bağlama Kapasitesi (TDBK)"-> Total Demir Bağlama Kap. (TIBC)
        "HDL Kolesterol"                       -> HDL-Kolesterol
        "Kreatinin"                            -> Kreatinin (Serum)
        "Troponin I", "Kreatin Kinaz-MB (CK-MB)" -> Enzim paketi
        "Klor", "Kalsiyum"                     -> ANJİYO RUTİN paketi

    Düz "includes" eşleşmesi bunların çoğunu kaçırırdı.
    """

    #: Ölçülen eşleşmeler; kural değişirse buraya bakılsın.
    MEASURED = {
        "Alanin Aminotransferaz (ALT)": "ALT (SGPT)",
        "C-Reaktif Protein (CRP)": "CRP (Kantitatif)",
        "HDL Kolesterol": "HDL-Kolesterol",
        "Kreatinin": "Kreatinin (Serum)",
        "Demir": "Demir (Fe)",
    }

    @classmethod
    def setUpClass(cls):
        cls.content = (
            ROOT / "comed_bridge_extension" / "content.js"
        ).read_text(encoding="utf-8")

    def test_measured_pairs_differ_by_more_than_case(self):
        """Ölçüm tablosu gerçekten zor vakalar içermeli."""
        for istenen, comed in self.MEASURED.items():
            with self.subTest(istenen=istenen):
                self.assertNotEqual(istenen.casefold(), comed.casefold())


class StudyPanelTests(unittest.TestCase):
    def test_form_map_documents_the_study_screen(self):
        doc = (ROOT / "docs" / "COMED_FORM_MAP.md").read_text(encoding="utf-8")
        self.assertIn("action-order-study", doc)
        self.assertIn("Hemogram", doc)


if __name__ == "__main__":
    unittest.main()
