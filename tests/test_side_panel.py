"""Eklentinin yan paneli: iş listesi, açık karttaki hastanın görüşmeleri, aktarım."""
import re
import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

import auth
import db
import main

H = {"X-OneNotes-Console": "1"}
ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "comed_bridge_extension"
COMED = {"X-OneNotes-Comed-Host": "goztepe.comed.mlpcare.com", "X-OneNotes-Comed-User": "5001"}


def patient(visit_id, name):
    return {"visit_id": visit_id, "patient_name": name, "patient_no": f"P{visit_id}",
            "protocol_no": f"V-{visit_id}", "task": "Muayene"}


@pytest.mark.real_accounts
class SidePanelApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "panel.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.client = TestClient(main.app)
        self.client.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        hid = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Göztepe", "comed_web_base": "https://goztepe.comed.mlpcare.com/tr-tr/medical",
        }).json()["id"]
        self.tokens = {}
        for name in ("Dr. Ayşe Yılmaz", "Dr. Mehmet Kaya"):
            created = self.client.post("/admin/api/yonetim/doctors", headers=H, json={
                "hospital_id": hid, "display_name": name}).json()
            login = self.client.post("/api/v1/mobile/auth/login", json={
                "username": created["username"], "password": created["password"],
                "client_type": "extension"}).json()
            self.tokens[created["username"]] = login["access_token"]
        self.ayse, self.mehmet = list(self.tokens)
        # Doktor yan panelde COMED hesabını onaylamış (bkz. /bridge/bind).
        db.doctor_account_update(self.ayse, comed_personnel_id="5001")

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def auth(self, user, **extra):
        return {"Authorization": f"Bearer {self.tokens[user]}", **extra}

    def record(self, owner, visit_id, transcript):
        return db.kaydet(transcript, {}, {}, {}, source="extension",
                         metadata={"comed_patient": patient(visit_id, "x")}, owner_user=owner)

    def test_panel_returns_worklist_with_counts_and_card_records(self):
        sync = self.client.post("/api/v1/mobile/comed/worklist/sync", headers=self.auth(self.ayse, **COMED),
                                json={"items": [patient("101", "Ali Veli"), patient("102", "Zeynep Kar")],
                                      "replace": True})
        self.assertEqual(sync.status_code, 200, sync.text)
        first = self.record(self.ayse, "101", "ilk")
        second = self.record(self.ayse, "101", "ikinci")
        self.record(self.ayse, "102", "başka hasta")
        self.record(self.mehmet, "101", "başka doktor")

        listing = self.client.get("/api/v1/mobile/comed/panel", headers=self.auth(self.ayse)).json()
        counts = {item["visit_id"]: item["record_count"] for item in listing["worklist"]}
        self.assertEqual(counts, {"101": 2, "102": 1})
        self.assertEqual(listing["records"], [])
        self.assertTrue(listing["web_base_url"].startswith("https://goztepe.comed"))
        self.assertTrue(all(item["clinical_card_url"].endswith("/patient-clinical-card/")
                            for item in listing["worklist"]))

        card = self.client.get("/api/v1/mobile/comed/panel?visit_id=101", headers=self.auth(self.ayse)).json()
        self.assertEqual([r["id"] for r in card["records"]], [second, first])
        self.assertIsNone(card["records"][0]["transfer"])

        # Diğer doktor ne Ayşe'nin iş listesini ne kayıtlarını görür.
        other = self.client.get("/api/v1/mobile/comed/panel?visit_id=101", headers=self.auth(self.mehmet)).json()
        self.assertEqual(other["worklist"], [])
        self.assertEqual(len(other["records"]), 1)
        self.assertEqual(self.client.get("/api/v1/mobile/comed/panel").status_code, 401)

    def test_transfer_status_shows_on_the_card_record(self):
        self.client.post("/api/v1/mobile/comed/worklist/sync", headers=self.auth(self.ayse, **COMED),
                         json={"items": [patient("101", "Ali Veli")], "replace": True})
        record_id = self.record(self.ayse, "101", "görüşme")
        worklist = self.client.get("/api/v1/mobile/comed/panel", headers=self.auth(self.ayse)).json()["worklist"]
        created = self.client.post("/api/v1/mobile/comed/transfers", headers=self.auth(self.ayse),
                                   json={"record_id": record_id, "patient": worklist[0]})
        self.assertEqual(created.status_code, 200, created.text)
        card = self.client.get("/api/v1/mobile/comed/panel?visit_id=101", headers=self.auth(self.ayse)).json()
        transfer = card["records"][0]["transfer"]
        self.assertEqual(transfer["id"], created.json()["id"])
        self.assertEqual(transfer["status"], "queued")
        self.assertNotIn("bundle", transfer)

    def test_only_the_doctors_own_patients_enter_the_list(self):
        """Meslektaşın hastasının kartını açmak onu doktorun listesine sokmaz."""
        sync = lambda items, replace: self.client.post(  # noqa: E731
            "/api/v1/mobile/comed/worklist/sync", headers=self.auth(self.ayse, **COMED),
            json={"items": items, "replace": replace}).json()
        listed = lambda: sorted(i["visit_id"] for i in self.client.get(  # noqa: E731
            "/api/v1/mobile/comed/panel", headers=self.auth(self.ayse)).json()["worklist"])
        # COMED iş listesi sayfası: doktorun kendi listesi, olduğu gibi gelir.
        self.assertEqual(sync([patient("101", "Ali Veli")], True)["synced"], 1)
        # Açılan kart, COMED doktoru henüz bilinmiyorken: listeye girmez.
        self.assertEqual(sync([{**patient("201", "Meslektaş Hastası"), "comed_doctor_id": "77"}], False)["skipped"], 1)
        db.doctor_account_update(self.ayse, comed_user_id="44524")
        # Başka COMED doktorunun hastası: girmez.
        self.assertEqual(sync([{**patient("202", "Meslektaş Hastası"), "comed_doctor_id": "77"}], False)["skipped"], 1)
        # Doktor bilgisi okunamadıysa: girmez.
        self.assertEqual(sync([patient("203", "Bilinmeyen")], False)["skipped"], 1)
        # Kendi hastası (iş listesi aralığı dışında olsa da): girer.
        self.assertEqual(sync([{**patient("204", "Kendi Hastası"), "comed_doctor_id": "44524"}], False)["skipped"], 0)
        # Listede zaten olan hastanın kartı açılınca bilgisi güncellenir.
        self.assertEqual(sync([{**patient("101", "Ali Veli Güncel"), "comed_doctor_id": "77"}], False)["skipped"], 0)
        self.assertEqual(listed(), ["101", "204"])

    def test_side_panel_recordings_are_marked_as_extension(self):
        captured = {}

        async def fake_stream(body):
            captured["source"] = body.source
            captured["metadata"] = body.metadata
            return JSONResponse({"ok": True})

        with patch.object(main, "analyze_stream", new=AsyncMock(side_effect=fake_stream)):
            for source, expected in (("extension", "extension"), ("doctor_web", "mobile"), ("mobile", "mobile")):
                body = {"transcript": "Doktor: merhaba", "source": source,
                        "metadata": {"comed_patient": patient("101", "Ali"), "api_user": "sahte"}}
                response = self.client.post("/api/v1/mobile/analyze/stream", headers=self.auth(self.ayse),
                                            json=body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(captured["source"], expected)
                self.assertEqual(captured["metadata"]["api_user"], self.ayse)


class SidePanelScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (EXTENSION / "sidepanel.js").read_text(encoding="utf-8")
        cls.html = (EXTENSION / "sidepanel.html").read_text(encoding="utf-8")
        cls.mic = (EXTENSION / "mic.js").read_text(encoding="utf-8")

    def test_uses_the_same_api_as_the_mobile_app(self):
        for path in ("/api/v1/mobile/comed/panel", "/api/v1/mobile/transcriptions",
                     "/api/v1/mobile/analyze/stream", "/api/v1/mobile/comed/transfers",
                     "/api/v1/mobile/comed/bridge/config"):
            with self.subTest(path=path):
                self.assertIn(path, self.js)
        self.assertIn('source: "extension"', self.js)
        self.assertIn("comed_patient: patientJson(rec.patient)", self.js)

    def test_never_signs_saves_or_deletes(self):
        # Kaydet ve İmzala doktorda; yan panel COMED'e doğrudan hiçbir şey yazmaz.
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", self.js.lower(), flags=re.S)
        # Tek istisna (5 Aralık): doktor OneNotes'taki kendi görüşme kaydını siler; COMED'e dokunmaz.
        self.assertEqual(code.count('method: "delete"'), 1)
        code = re.sub(r"api\(`/api/v1/mobile/records/\$\{encodeuricomponent\(id\)\}`,\s*\{method: \"delete\"", "", code)
        for forbidden in (r"/sign", r"sign/", r"imzala", r"/delete", r'method: "delete"', r"/tr-tr/api/json"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, code)

    def test_respects_the_hospital_comed_lock(self):
        # COMED dışı sekmede de açık COMED sekmesinin adresiyle denetlenir.
        self.assertIn("const host = page.host || page.comedHost;", self.js)
        self.assertIn('"X-OneNotes-Comed-Host": host', self.js)
        self.assertIn("lock.allowed", self.js)

    def test_microphone_permission_falls_back_to_an_extension_tab(self):
        self.assertIn('chrome.runtime.getURL("mic.html")', self.js)
        self.assertIn("getUserMedia", self.mic)
        # İzin sekmesi ses kaydetmez, mikrofonu hemen bırakır.
        self.assertIn("track.stop()", self.mic)
        self.assertNotIn("MediaRecorder", self.mic)

    def test_empty_recordings_are_not_sent(self):
        self.assertIn("peak < SIGNAL_THRESHOLD", self.js)
        self.assertIn("blob.size < 1000", self.js)

    def test_shows_the_whole_report_like_the_doctor_panel(self):
        # 3 Aralık: yan panel yalnız epikrizi gösteriyordu; doktor panelindekilerin
        # hepsi alt alta (iletişim önerileri dahil). Yönetici raporu ve maliyet yok.
        self.assertIn("api(`/api/v1/mobile/records/${encodeURIComponent(id)}`)", self.js)
        for part in ("AI epikriz", "COMED formu", "Güçlü yönler", "İletişim önerileri", "Hasta özeti", "Görüşme metni"):
            with self.subTest(part=part):
                self.assertIn(f'"{part}"', self.js)
        self.assertNotIn("yonetim", self.js)
        self.assertNotIn("cost_usd", self.js)



class SidePanelDesign46Tests(unittest.TestCase):
    """5 Aralık: rapor COMED formu düzeninde, "Formu doldur", gölge fare hız düğmesi."""

    def setUp(self):
        self.js = (ROOT / "comed_bridge_extension" / "sidepanel.js").read_text(encoding="utf-8")
        self.html = (ROOT / "comed_bridge_extension" / "sidepanel.html").read_text(encoding="utf-8")

    def test_report_follows_the_comed_form_sections(self):
        for title in ("Yakınması", "Fizik muayene bulguları", "Tanılar (ICD-10)", "Özgeçmiş", "Soygeçmiş",
                      "Sistem sorgulama", "Ağrı", "Düşme riski", "Tedavi", "Kontrol", "İstemler"):
            with self.subTest(title=title):
                self.assertIn(f'title: "{title}"', self.js)
        for sub in ("Şikayeti", "Başlangıç tarihi", "Öyküsü", "Muayene notu"):
            self.assertIn(f'"{sub}"', self.js)

    def test_transfer_button_is_called_fill_the_form(self):
        self.assertIn("Formu doldur", self.js)
        self.assertIn("Formu yeniden doldur", self.js)
        self.assertNotIn("COMED'e aktar\"", self.js)
        self.assertNotIn("Yeniden aktar", self.js)

    def test_ghost_speed_button_in_header(self):
        self.assertIn('id="ghost-speed"', self.html)
        self.assertIn("ghostSpeed", self.js)
        self.assertIn("🐢", self.js)
        self.assertIn("🐇", self.js)
        # Sürüm numarası üst çubuktan alttaki satıra taşındı.
        head = self.html.split("</header>")[0]
        self.assertNotIn("ext-version", head)
        self.assertIn('id="ext-version"', self.html)


class UpdateBadgeTests(unittest.TestCase):
    """5 Aralık: güncellemeden sonra simgede "NEW" rozeti + yenilikler; panel açılınca kalkar."""

    def setUp(self):
        ext = ROOT / "comed_bridge_extension"
        self.bg = (ext / "background.js").read_text(encoding="utf-8")
        self.js = (ext / "sidepanel.js").read_text(encoding="utf-8")
        self.html = (ext / "sidepanel.html").read_text(encoding="utf-8")
        self.notes = (ext / "yenilikler.js").read_text(encoding="utf-8")
        self.version = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))["version"]

    def test_every_release_has_whats_new_notes(self):
        # Yeni sürüm çıkarken yenilikler.js'e o sürümün maddeleri yazılmalı.
        self.assertIn(f'"{self.version}": [', self.notes)

    def test_badge_shown_on_update_and_cleared_when_panel_opens(self):
        self.assertIn('importScripts("yenilikler.js")', self.bg)
        self.assertIn('setBadgeText({text: "NEW"})', self.bg)
        self.assertIn('details?.reason === "update"', self.bg)
        self.assertIn('setBadgeText({text: ""})', self.js)
        self.assertIn('<script src="yenilikler.js"></script>', self.html)
        self.assertLess(self.html.index("yenilikler.js"), self.html.index("sidepanel.js\""))
