"""26 Kasım 2026 mağaza öncesi "garip senaryolar" denemesi.

Aynı tarayıcıda iki COMED sekmesi / iki doktor, kayıt sürerken çıkış ya da
hesap değişimi, aktarım sırasında sayfa yenileme, başka hastanın kartı açıkken
kart açma gibi durumlar. Her sınıf bir bulguyu sabitler.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import auth
import db
import main

H = {"X-OneNotes-Console": "1"}
ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "comed_bridge_extension"
HOST = "goztepe.comed.mlpcare.com"


def js(name):
    return (EXT / name).read_text(encoding="utf-8")


@pytest.mark.real_accounts
class CheckDoesNotBindTests(unittest.TestCase):
    """Bağlanmadan önceki 'bu doktor mu?' sorusu hesabı o personele bağlamaz:
    başka sekmede açık başka doktor, hesabı kendine kilitleyemez."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "kontrol.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.client = TestClient(main.app)
        self.client.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        hid = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Göztepe", "comed_web_base": f"https://{HOST}/tr-tr/medical",
        }).json()["id"]
        created = self.client.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": "Deneme Doktor"}).json()
        self.user = created["username"]
        self.token = self.client.post("/api/v1/mobile/auth/login", json={
            "username": created["username"], "password": created["password"],
            "client_type": "extension"}).json()["access_token"]

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def config(self, personnel, check):
        headers = {"Authorization": f"Bearer {self.token}", "X-OneNotes-Comed-Host": HOST,
                   "X-OneNotes-Comed-User": personnel}
        if check:
            headers["X-OneNotes-Comed-Check"] = "1"
        return self.client.get("/api/v1/mobile/comed/bridge/config", headers=headers)

    def test_check_reads_without_binding(self):
        self.assertEqual(self.config("777", check=True).status_code, 200)
        self.assertEqual(db.doctor_account_get(self.user)["comed_personnel_id"], "")

    def test_only_the_doctors_confirmation_binds(self):
        self.assertEqual(self.config("501", check=False).json()["comed_user_state"], "confirm")
        self.assertEqual(db.doctor_account_get(self.user)["comed_personnel_id"], "")
        bound = self.client.post("/api/v1/mobile/comed/bridge/bind", headers={
            "Authorization": f"Bearer {self.token}", "X-OneNotes-Comed-Host": HOST,
            "X-OneNotes-Comed-User": "501"})
        self.assertEqual(bound.status_code, 200, bound.text)
        self.assertEqual(db.doctor_account_get(self.user)["comed_personnel_id"], "501")


class TransferVisitMatchTests(unittest.TestCase):
    """Kayıt X hastası için alındıysa Y hastasının kartına aktarılmaz."""

    def test_record_of_another_visit_is_refused(self):
        record = {"id": 5, "metadata": {"comed_patient": {"visit_id": "111"}}}
        with patch.object(db, "getir_for_doctor", return_value=record):
            with self.assertRaises(HTTPException) as caught:
                main._create_comed_transfer(5, {"visit_id": "222"}, "dr")
        self.assertEqual(caught.exception.status_code, 409)


class ExtensionScenarioTests(unittest.TestCase):
    def setUp(self):
        self.bg = js("background.js")
        self.content = js("content.js")
        self.panel = js("sidepanel.js")

    def test_request_uses_the_tabs_own_doctor_never_another_tabs(self):
        self.assertIn('comedUser: comedUserId || ""', self.content)
        self.assertNotIn("|| await comedSessionUser(senderUrl.hostname)", self.bg)

    def test_recording_survives_logout_and_account_switch(self):
        self.assertIn("async function recordingNow()", self.bg)
        self.assertIn("if (!message.force && await recordingNow())", self.bg)
        self.assertIn("Kayıt sürüyor; kayıt bitince bağlanılır", self.bg)
        self.assertIn("rec.token = saved.token", self.panel)
        self.assertIn("token: rec.token", self.panel)
        self.assertIn("!saved.token && !recBusy()", self.panel)
        # Bayrak zaman damgası: panel çökerse kalıcı "kayıt sürüyor" kalmaz.
        self.assertIn("recordingActive: Date.now()", self.panel)

    def test_link_check_is_read_only(self):
        self.assertIn('"X-OneNotes-Comed-Check": "1"', self.bg)
        self.assertIn('"X-OneNotes-Comed-Check": "1"', self.panel)

    def test_card_never_hijacks_a_tab_with_another_patients_card(self):
        self.assertIn("visitOf(tab.url) !== targetVisit", self.bg)

    def test_pending_navigation_fires_once(self):
        start = self.bg.index("chrome.tabs.onUpdated.addListener")
        block = self.bg[start:start + 900]
        self.assertLess(block.index("sessionRemove(PENDING_COMED_KEY)"),
                        block.index("chrome.tabs.update(tabId"))

    def test_interrupted_transfer_is_not_resumed(self):
        self.assertIn("INFLIGHT_TRANSFER_KEY", self.content)
        self.assertIn("Aktarım yarıda kaldı", self.content)

    def test_refresh_skipped_when_doctor_typed(self):
        self.assertIn("lastUserInputAt >= transferStartedAt", self.content)

    def test_login_screen_only_clears_its_own_doctor(self):
        self.assertIn('storeComedUser("", seen)', self.content)
        self.assertIn("users[location.hostname]?.id === clearOnlyId", self.content)


if __name__ == "__main__":
    unittest.main()


class IndependentReviewTests(unittest.TestCase):
    """27 Kasım bağımsız inceleme (IT): kontrol yapılamazsa köprü durur; eski şifre metni yok."""

    def test_host_check_fails_closed(self):
        content = js("content.js")
        start = content.index("async function comedHostAllowed")
        block = content[start:start + 1600]
        self.assertNotIn("allowed: true", block)
        self.assertIn("allowed: false", block)

    def test_doctor_panel_does_not_ask_for_extension_password(self):
        self.assertNotIn("kullanıcı adı ve şifrenizle", js("doctor_bridge.js"))
