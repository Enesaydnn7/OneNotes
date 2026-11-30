"""v4.1.4: hastane yöneticisinin görüşme raporları, yan panel özeti, güvenlik başlıkları."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import config
import db
import main

H = {"X-OneNotes-Console": "1"}
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.real_accounts
class HospitalReportsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "reports.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def hospital(self, name):
        response = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": name, "comed_web_base": "https://dev.comed.mlpcare.com/tr-tr/medical"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def doctor(self, hid, name):
        response = self.admin.post("/admin/api/yonetim/doctors", headers=H,
                                   json={"hospital_id": hid, "display_name": name})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["username"]

    def manager(self, hid):
        created = self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                                  json={"display_name": "Bilgi İşlem"}).json()
        client = TestClient(main.app)
        self.clients.append(client)
        client.post("/hastane/login", data={"user": created["username"], "password": created["password"]},
                    follow_redirects=False)
        return client

    def record(self, owner, genel=80, risk="yok"):
        return db.kaydet(
            "Doktor: Merhaba. Hasta: Başım ağrıyor.", {"ozet": "x"},
            {"epikriz": {"sikayet": "Baş ağrısı", "onTani": "Migren"}},
            {"skor": {"genel": genel, "empati": 70, "netlik": 90, "dinleme": 60, "verimlilik": 75}, "risk": risk},
            usage={"analiz": {"cost_usd": 0.01, "model": "gizli-model"}},
            ses=b"RIFF" + b"0" * 2000, ses_mime="audio/webm", owner_user=owner)

    def test_manager_sees_own_hospital_calls_scores_and_audio_only(self):
        own, other = self.hospital("Göztepe"), self.hospital("Bahçelievler")
        ayse, mehmet = self.doctor(own, "Dr. Ayşe Yılmaz"), self.doctor(other, "Dr. Mehmet Kaya")
        mine = self.record(ayse, genel=80)
        self.record(ayse, genel=60, risk="orta")
        theirs = self.record(mehmet)
        client = self.manager(own)

        data = client.get("/hastane/api/records").json()
        self.assertEqual({item["username"] for item in data["items"]}, {ayse})
        stat = data["doctors"][0]
        self.assertEqual((stat["count"], stat["flags"], stat["scores"]["genel"]), (2, 1, 70))
        text = str(data)
        self.assertNotIn("gizli-model", text)
        self.assertNotIn("cost", text)

        detail = client.get(f"/hastane/api/records/{mine}").json()
        self.assertEqual(detail["doktor"]["epikriz"]["onTani"], "Migren")
        self.assertIn("skor", detail["yonetim"])
        self.assertNotIn("usage", detail)
        self.assertEqual(client.get(f"/hastane/api/records/{mine}/audio").status_code, 200)

        # Başka hastanenin kaydı yokmuş gibi davranılır.
        self.assertEqual(client.get(f"/hastane/api/records/{theirs}").status_code, 404)
        self.assertEqual(client.get(f"/hastane/api/records/{theirs}/audio").status_code, 404)
        # Oturumsuz erişim yok.
        anon = TestClient(main.app)
        self.clients.append(anon)
        self.assertEqual(anon.get("/hastane/api/records").status_code, 401)
        self.assertEqual(anon.get(f"/hastane/api/records/{mine}/audio").status_code, 401)

    def test_manager_can_no_longer_reset_a_doctors_comed_identity(self):
        hid = self.hospital("Göztepe")
        username = self.doctor(hid, "Dr. Ayşe Yılmaz")
        db.doctor_account_update(username, comed_user_id="17")
        client = self.manager(hid)
        response = client.post(f"/hastane/api/doctors/{username}/unbind-comed", headers=H)
        self.assertIn(response.status_code, {404, 405})
        self.assertEqual(db.doctor_account_get(username)["comed_user_id"], "17")
        js = (ROOT / "static" / "console.js").read_text(encoding="utf-8")
        self.assertIn('${ADMIN && (d.comed_user_id || d.comed_personnel_id) ?', js)

    def test_side_panel_epikriz_is_only_for_the_records_doctor(self):
        hid = self.hospital("Göztepe")
        ayse, zeynep = self.doctor(hid, "Dr. Ayşe Yılmaz"), self.doctor(hid, "Dr. Zeynep Ak")
        rid = self.record(ayse)
        api = TestClient(main.app)
        self.clients.append(api)
        own = api.get(f"/api/v1/mobile/comed/records/{rid}/epikriz",
                      headers={"Authorization": f"Bearer {auth.api_token_uret(ayse, 'doctor')}"})
        self.assertEqual(own.status_code, 200, own.text)
        self.assertEqual(own.json()["epikriz"], {"sikayet": "Baş ağrısı", "onTani": "Migren"})
        other = api.get(f"/api/v1/mobile/comed/records/{rid}/epikriz",
                        headers={"Authorization": f"Bearer {auth.api_token_uret(zeynep, 'doctor')}"})
        self.assertEqual(other.status_code, 404)


class PanelTransferSummaryTests(unittest.TestCase):
    def test_items_left_for_the_doctor_are_named(self):
        summary = main._panel_transfer({"id": 5, "status": "ready_for_review", "stale": False, "debug": {
            "report": {"items": [
                {"section": "Tanı", "item": "R10.4", "status": "eklendi"},
                {"section": "İlaç", "item": "Parol", "status": "atlandı", "detail": "etkileşim kontrolü yanıt vermedi"},
                {"section": "Tanı", "item": "M25.57", "status": "atlandı", "detail": "taraf 'left' desteklenmiyor"},
            ]}}})
        self.assertEqual(summary["written"], 1)
        self.assertEqual([(r["section"], r["item"]) for r in summary["review"]],
                         [("İlaç", "Parol"), ("Tanı", "M25.57")])
        self.assertNotIn("debug", summary)


class SecurityHeaderTests(unittest.TestCase):
    def test_pages_cannot_be_framed_and_send_security_headers(self):
        with patch.object(config, "COOKIE_SECURE", True):
            client = TestClient(main.app)
            page = client.get("/doctor/login")
        self.assertEqual(page.headers["x-frame-options"], "DENY")
        self.assertEqual(page.headers["x-content-type-options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        self.assertIn("max-age=", page.headers["strict-transport-security"])
        self.assertEqual(page.headers["cache-control"], "no-store")

    def test_session_cookies_are_secure_on_https(self):
        from fastapi.responses import RedirectResponse
        import roller
        with patch.object(config, "COOKIE_SECURE", True):
            response = RedirectResponse("/doctor")
            roller.cerez_yaz(response, "doctor", "dr-enes")
        self.assertIn("secure", response.headers["set-cookie"].lower())

    def test_patient_test_code_is_off_unless_explicitly_enabled(self):
        source = (ROOT / "auth.py").read_text(encoding="utf-8")
        self.assertIn('os.getenv("PATIENT_TEST_OTP_ENABLED", "false")', source)

    def test_public_scripts_do_not_name_the_ai_vendor(self):
        import re
        for path in (ROOT / "static").glob("*.js"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"gemini|openai|\bscribe\b|gpt-", text, re.I), path.name)
        for path in (ROOT / "comed_bridge_extension").glob("*.js"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"gemini|openai|gpt-", text, re.I), path.name)


class OpenCardWithoutLeavePromptTests(unittest.TestCase):
    def test_side_panel_opens_cards_by_clicking_the_worklist_row(self):
        ext = ROOT / "comed_bridge_extension"
        background = (ext / "background.js").read_text(encoding="utf-8")
        content = (ext / "content.js").read_text(encoding="utf-8")
        # Önce sayfanın içinde "Göreve Git" denenir; adres değişikliği yalnız yedek yol.
        click = background.index("await openVisitInPage(tab.id, visitId)")
        navigate = background.index("...(yonlendirilecek ? {url: target.href} : {})")
        self.assertLess(click, navigate)
        self.assertIn('message?.type === "onenotes-open-visit"', content)
        handler = content[content.index('message?.type === "onenotes-open-visit"'):][:900]
        self.assertIn('textOf(item) === "Göreve Git"', handler)
        self.assertIn("button.click()", handler)
