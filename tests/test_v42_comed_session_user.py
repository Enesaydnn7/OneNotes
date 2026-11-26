"""v4.2.0 düzeltmesi 5: eklentideki OneNotes hesabı COMED'de oturum açmış doktorla aynı kişi olmalı.

24 Kasım 2026: eklentiye önce Gürkan Bey girildi, COMED'de ise Enes Aydın açıktı.
Eklenti COMED iş listesini okuyup Gürkan Bey'in hesabına eşitledi. Artık eklenti
COMED'deki doktorun personel numarasını gönderir; sunucu uyuşmazsa reddeder.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import db
import main

H = {"X-OneNotes-Console": "1"}
ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "comed_bridge_extension"
HOST = "goztepe.comed.mlpcare.com"


def patient(visit_id, name):
    return {"visit_id": visit_id, "patient_name": name, "patient_no": f"P{visit_id}",
            "protocol_no": f"V-{visit_id}", "task": "Muayene"}


@pytest.mark.real_accounts
class ComedSessionUserTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "oturum.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.client = TestClient(main.app)
        self.client.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        hid = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Göztepe", "comed_web_base": f"https://{HOST}/tr-tr/medical",
        }).json()["id"]
        self.tokens = {}
        for name in ("Gürkan Bey", "Enes Aydın"):
            created = self.client.post("/admin/api/yonetim/doctors", headers=H, json={
                "hospital_id": hid, "display_name": name}).json()
            login = self.client.post("/api/v1/mobile/auth/login", json={
                "username": created["username"], "password": created["password"],
                "client_type": "extension"}).json()
            self.tokens[created["username"]] = login["access_token"]
        self.gurkan, self.enes = list(self.tokens)

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def headers(self, user, comed_user=None):
        h = {"Authorization": f"Bearer {self.tokens[user]}", "X-OneNotes-Comed-Host": HOST}
        if comed_user:
            h["X-OneNotes-Comed-User"] = comed_user
        return h

    def sync(self, user, comed_user, visit_id="8"):
        return self.client.post("/api/v1/mobile/comed/worklist/sync", headers=self.headers(user, comed_user),
                                json={"items": [patient(visit_id, "Polat Niyazi")], "replace": True})

    def bind(self, user, comed_user):
        """Yan paneldeki "COMED'deki doktor benim" düğmesi."""
        return self.client.post("/api/v1/mobile/comed/bridge/bind", headers=self.headers(user, comed_user))

    def listed(self, user):
        return [i["visit_id"] for i in self.client.get(
            "/api/v1/mobile/comed/panel",
            headers={"Authorization": f"Bearer {self.tokens[user]}"}).json()["worklist"]]

    def test_first_comed_doctor_is_bound_only_after_confirmation(self):
        """26 Kasım: ilk görülen COMED doktoru hesaba kendiliğinden bağlanmaz
        (ortak bilgisayarda A'nın oturumu açıkken COMED'e B girerse)."""
        first = self.sync(self.gurkan, "501")
        self.assertEqual(first.status_code, 409)
        self.assertIn("COMED'deki doktor benim", first.json()["detail"])
        self.assertEqual(db.doctor_account_get(self.gurkan)["comed_personnel_id"], "")
        self.assertEqual(self.bind(self.gurkan, "501").status_code, 200)
        self.assertEqual(db.doctor_account_get(self.gurkan)["comed_personnel_id"], "501")
        self.assertEqual(self.sync(self.gurkan, "501").status_code, 200)

    def test_other_doctors_comed_session_is_refused(self):
        """Olay: eklentide Gürkan Bey, COMED'de Enes Aydın açık."""
        self.assertEqual(self.bind(self.enes, "777").status_code, 200)
        self.assertEqual(self.bind(self.gurkan, "501").status_code, 200)
        wrong = self.sync(self.gurkan, "777", visit_id="9")
        self.assertEqual(wrong.status_code, 409)
        self.assertIn("Enes Aydın", wrong.json()["detail"])
        self.assertIn("Gürkan Bey", wrong.json()["detail"])
        self.assertNotIn("9", self.listed(self.gurkan))

    def test_unbound_account_cannot_take_another_accounts_comed_doctor(self):
        self.assertEqual(self.bind(self.enes, "777").status_code, 200)
        wrong = self.sync(self.gurkan, "777")
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(self.bind(self.gurkan, "777").status_code, 409)
        self.assertEqual(db.doctor_account_get(self.gurkan)["comed_personnel_id"], "")
        self.assertEqual(self.listed(self.gurkan), [])

    def test_bound_account_refuses_unknown_comed_doctor(self):
        self.assertEqual(self.bind(self.gurkan, "501").status_code, 200)
        wrong = self.sync(self.gurkan, "999")
        self.assertEqual(wrong.status_code, 409)
        self.assertIn("personel #999", wrong.json()["detail"])

    def test_missing_comed_doctor_is_refused_for_every_bridge_call(self):
        """Eski eklenti (numara göndermeyen) COMED'e ne okur ne yazar."""
        self.assertEqual(self.sync(self.gurkan, None).status_code, 409)
        for method, path in (("get", "/api/v1/mobile/comed/bridge/transfers"),
                             ("get", "/api/v1/mobile/comed/worklist/missing-identity"),
                             ("post", "/api/v1/mobile/comed/bridge/transfers/1/api-step")):
            response = getattr(self.client, method)(path, headers=self.headers(self.gurkan),
                                                    **({"json": {}} if method == "post" else {}))
            self.assertEqual(response.status_code, 409, path)

    def test_side_panel_and_mobile_without_comed_tab_are_not_blocked(self):
        panel = self.client.get("/api/v1/mobile/comed/panel",
                                headers={"Authorization": f"Bearer {self.tokens[self.gurkan]}"})
        self.assertEqual(panel.status_code, 200)

    def test_bridge_config_reports_mismatch(self):
        self.bind(self.enes, "777")
        config = lambda comed_user: self.client.get(  # noqa: E731
            "/api/v1/mobile/comed/bridge/config", headers=self.headers(self.gurkan, comed_user)).json()
        self.assertEqual(config("501")["comed_user_state"], "confirm")
        self.bind(self.gurkan, "501")
        self.assertEqual(config("501")["comed_user_state"], "ok")
        self.assertEqual(config("777")["comed_user_state"], "mismatch")
        self.assertEqual(config(None)["comed_user_state"], "unknown")

    def test_console_unbind_resets_comed_session_binding(self):
        self.bind(self.gurkan, "501")
        response = self.client.post(f"/admin/api/yonetim/doctors/{self.gurkan}/unbind-comed", headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(db.doctor_account_get(self.gurkan)["comed_personnel_id"], "")
        self.assertEqual(self.bind(self.gurkan, "999").status_code, 200)
        self.assertEqual(self.sync(self.gurkan, "999").status_code, 200)


class ExtensionSendsComedUserTests(unittest.TestCase):
    def test_content_reads_comed_doctor_from_comeds_own_worklist_request(self):
        content = (EXTENSION / "content.js").read_text(encoding="utf-8")
        self.assertIn("getPhysicianTasks", content)
        self.assertIn("request_body?.assignedTo", content)
        self.assertIn('storeComedUser("", seen)', content)

    def test_background_and_side_panel_send_the_header(self):
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        sidepanel = (EXTENSION / "sidepanel.js").read_text(encoding="utf-8")
        self.assertIn('"X-OneNotes-Comed-User": comedUser', background)
        self.assertIn('headers["X-OneNotes-Comed-User"] = comedUser', sidepanel)
