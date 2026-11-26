"""25 Kasım 2026 canlı deneme (Polat Niyazi Özeken, dev COMED) sonrası.

1. Gölge imleç "Kaydet ve İmzala sizde" balonunu doktor Hizmet İstem penceresini
   açtığında da boş yerde gösteriyordu: herhangi bir tıklamada kaybolmalı.
2. COMED hizmet isteminde veritabanı hatası döndü; yan panel ve epikriz yanıt
   gövdesini (yığın izi, iç sunucu adresi, istek gövdesi) olduğu gibi gösterdi.
3. Zorunlu alan listesi değişti; görüşmede geçmeyen zorunluyu AI doldurur ve
   doktor "AI doldurdu, kontrol edin" diye görür. Nabız artık zorunlu değil.
"""
import re
import unittest
from pathlib import Path

import comed_integration
import comed_view
import main
import prompts

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "comed_bridge_extension"
RAW = ('{"description": "Veritabanı Hatası: An error occurred while updating the entries. '
       "Invalid column name 'OkuyanDoktorId'.   at Pusula.EF.PusulaEntities.SaveChanges() in "
       'C:\\\\PusulaTfs-Release\\\\HBYS\\\\x.cs:line 747", "endpoint": '
       '"http://localhost:9902/api/order/procedureOrder", "request": {"procedureModels": []}}')


class GhostCursorTests(unittest.TestCase):
    def setUp(self):
        self.js = (EXT / "content_ui.js").read_text(encoding="utf-8")

    def test_any_click_removes_the_ghost(self):
        # Tur eskisi gibi tek tek gezer; yalnız son balon herhangi bir tıklamada gider.
        self.assertIn('addEventListener("pointerdown", cleanup, {once: true, capture: true})', self.js)
        self.assertNotIn('save.addEventListener("pointerdown"', self.js)
        self.assertIn('for (const name of ["pointerdown", "keydown", "wheel"]) addEventListener(name, stop', self.js)


class ComedErrorTextTests(unittest.TestCase):
    def test_internal_error_body_is_reduced_to_a_short_reason(self):
        self.assertEqual(comed_view.kisa_hata(RAW), "COMED kaydetmedi (veritabanı hatası, COMED tarafında)")
        # Kesilmiş gövde (eski kayıtlar 200 karakterde kesiliyordu) de aynı.
        self.assertEqual(comed_view.kisa_hata(RAW[:120]), "COMED kaydetmedi (veritabanı hatası, COMED tarafında)")
        self.assertEqual(comed_view.kisa_hata("An error occurred while updating the entries"),
                         "COMED kaydetmedi (COMED tarafında hata)")
        self.assertEqual(comed_view.kisa_hata("HTTP 500"), "COMED kaydetmedi (HTTP 500)")

    def test_readable_reasons_are_kept(self):
        for text in ("COMED güvenlik kontrolü: etkileşim kontrolü yanıt vermedi",
                     "katalogda bulunamadı", "doz bilinmiyor; doz doktor tarafından girilmeli"):
            self.assertEqual(comed_view.kisa_hata(text), text)
        self.assertEqual(comed_view.kisa_hata(None), "")

    def test_side_panel_review_never_shows_the_raw_body(self):
        transfer = {"id": 1, "status": "ready_for_review", "stale": False, "error": None, "followups": [],
                    "debug": {"report": {"items": [
                        {"section": "Hizmet", "item": "Elektrokardiogram (EKG)", "status": "hata", "detail": RAW}]}}}
        review = main._panel_transfer(transfer)["review"]
        self.assertEqual(review[0]["detail"], "COMED kaydetmedi (veritabanı hatası, COMED tarafında)")

    def test_doctor_panel_hides_api_endpoints(self):
        js = (ROOT / "static" / "report_view.js").read_text(encoding="utf-8")
        self.assertIn('!location.pathname.startsWith("/doctor")', js)
        self.assertIn('${TECH ? `<code>${esc(r.uc)}</code>` : ""}', js)
        self.assertIn("${TECH && Object.keys(debug).length", js)


class RequiredFieldTests(unittest.TestCase):
    def test_required_list_matches_the_doctors_list(self):
        self.assertEqual(list(comed_integration.AI_FIELD_LABELS), [
            "patient_complaint", "complaint_start_date", "patient_story", "exam_simple_textarea", "diagnoses",
            "profile",
            "fall_risk", "pain", "treatment_note_v2", "treatment_plan_label", "is_control_suggested"])
        self.assertNotIn("patient_story", comed_integration.REQUIRED_FIELDS)
        self.assertEqual(comed_integration.EXAM_NOTE_MIN, 30)

    def test_prompt_asks_the_model_to_infer_and_flag_required_fields(self):
        text = prompts.SYSTEM_COMED
        self.assertIn('"ai_inferred"', text)
        self.assertIn("EN AZ 30 karakter", text)
        self.assertIn("Nabız, tansiyon, ateş söylenmediyse null bırak", text)
        for key in comed_integration.AI_FIELD_LABELS:
            self.assertIn(key, text)

    def test_empty_conversation_fills_every_required_field_without_a_pulse(self):
        normalized = comed_integration.normalize_draft({})
        fields = normalized["fields"]
        self.assertIsNone(fields["vitals"].get("pulse"))
        self.assertFalse(fields.get("patient_story"))
        self.assertEqual(normalized["missing_required"], ["diagnosis"])
        # Görüşmede şikâyet yoksa öykü uydurulmaz.
        self.assertEqual(set(normalized["ai_fields"]),
                         set(comed_integration.AI_FIELD_LABELS) - {"diagnoses", "patient_story"})

    def test_story_is_filled_from_conversation_epikriz_or_complaint(self):
        # 26 Kasım: öykü boş kalıyordu; doktor "doldurabileceğin yerleri doldur" dedi.
        n = comed_integration.normalize_draft({"patient_complaint": "İshal",
                                               "complaint_start_date": {"value": 2, "unit": "day"}})
        self.assertEqual(n["fields"]["patient_story"], "Hasta ishal şikâyetiyle başvurdu; şikâyeti 2 gün önce başlamış.")
        self.assertIn("patient_story", n["ai_fields"])
        record = {"comed": {"patient_complaint": "Baş ağrısı"},
                  "doktor": {"epikriz": {"oyku": "Üç gündür artan zonklayıcı baş ağrısı."}}}
        f = comed_integration.transfer_fields(record)
        self.assertEqual(f["fields"]["patient_story"], "Üç gündür artan zonklayıcı baş ağrısı.")
        self.assertIn("patient_story", f["ai_fields"])
        told = comed_integration.normalize_draft({"patient_complaint": "X", "patient_story": "Anlattı."})
        self.assertNotIn("patient_story", told["ai_fields"])

    def test_explicit_fall_statement_is_not_flagged_as_ai(self):
        import llm
        comed = {"fall_risk": {"exists": None}, "ai_inferred": ["fall_risk", "pain"]}
        result = llm._reconcile_comed_with_epicrisis("Hasta: Hiç düşmedim.", {}, comed)
        self.assertEqual(result["ai_inferred"], ["pain"])
        result = llm._reconcile_comed_with_epicrisis(
            "Hasta: ağrı", {"epikriz": {"agriSkoru": "6/10"}}, {"ai_inferred": ["pain"]})
        self.assertEqual(result["ai_inferred"], [])


if __name__ == "__main__":
    unittest.main()


class UnloadPromptTests(unittest.TestCase):
    def test_card_open_suppresses_comed_leave_prompt_in_the_page_itself(self):
        # 26 Kasım: eklenti yenilenince sayfadaki page_trace.js sahipsiz kaldı ve
        # yan panelden hasta kartına basınca COMED'in "Siteden çıkılsın mı?" uyarısı çıktı.
        js = (EXT / "background.js").read_text(encoding="utf-8")
        body = js[js.index("async function suppressUnloadPrompt"):js.index("/* Doktor panelindeki balon")]
        self.assertIn('world: "MAIN"', body)
        self.assertIn('{capture: true, once: true}', body)
        self.assertIn("event.stopImmediatePropagation()", body)


class OrphanCopyTests(unittest.TestCase):
    def test_reloaded_extension_stops_the_old_copy_through_the_page(self):
        # 26 Kasım: eklenti yenilenip sekme yenilenmeyince iki kopya balonu sırayla kurdu.
        ui = (EXT / "content_ui.js").read_text(encoding="utf-8")
        self.assertIn("document.documentElement.dataset.onenotesUi = TOKEN", ui)
        self.assertIn("chrome.runtime?.id", ui[:2000])
        content = (EXT / "content.js").read_text(encoding="utf-8")
        self.assertIn("document.documentElement.dataset.onenotesBridge = INSTANCE_TOKEN", content)
        self.assertNotIn("globalThis.__onenotesUiToken", ui)


class SingleLogoutTests(unittest.TestCase):
    def test_panel_logout_also_logs_the_extension_out(self):
        # 26 Kasım: doktor panelinden ve COMED'den çıkınca eklentide ad kalıyordu.
        from fastapi.testclient import TestClient
        response = TestClient(main.app).get("/doctor/logout", follow_redirects=False)
        self.assertEqual(response.headers["location"], "/doctor/login?cikis=1")
        bridge = (EXT / "doctor_bridge.js").read_text(encoding="utf-8")
        self.assertIn('location.pathname === "/doctor/login"', bridge)
        self.assertIn('type: "onenotes-logout"', bridge)

    def test_extension_stays_linked_only_while_the_onenotes_session_lives(self):
        from fastapi.testclient import TestClient
        self.assertEqual(TestClient(main.app).get("/doctor/api/whoami").status_code, 401)
        bg = (EXT / "background.js").read_text(encoding="utf-8")
        self.assertIn("async function verifyPanelSession", bg)
        self.assertIn('if (!interactive) return {ok: false, code: "login_required"', bg)
        self.assertIn("onenotes-verify-session", (EXT / "content.js").read_text(encoding="utf-8"))
        self.assertIn("onenotes-verify-session", (EXT / "sidepanel.js").read_text(encoding="utf-8"))


class ComedReloadPromptTests(unittest.TestCase):
    def test_card_refresh_clears_comeds_own_onbeforeunload_in_the_page(self):
        # 26 Kasım: COMED açılışta koşulsuz window.onbeforeunload kuruyor ("Sayfalar
        # Kapatmak istiyor musunuz"); aktarım sonrası kart yenilenirken uyarı çıkıyordu.
        content = (EXT / "content.js").read_text(encoding="utf-8")
        self.assertIn('type: "onenotes-reload-tab"', content)
        bg = (EXT / "background.js").read_text(encoding="utf-8")
        block = bg[bg.index('message?.type === "onenotes-reload-tab"'):][:900]
        self.assertIn('world: "MAIN"', block)
        self.assertIn("window.onbeforeunload = null; location.reload();", block)
