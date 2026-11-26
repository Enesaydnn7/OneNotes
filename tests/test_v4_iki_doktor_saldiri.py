"""İki doktor, iki hastane: eklentinin gönderdiği isteklerin aynısıyla saldırı denemesi.

26 Kasım 2026, mağaza öncesi. Aynı hastanede Dr. A (COMED personel 501) ve
Dr. B (777), başka hastanede Dr. C (900). Her deneme bir doktorun öbürünün
hastasına, kaydına, aktarımına ya da COMED oturumuna dokunmaya çalışır.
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
HOST1 = "goztepe.comed.mlpcare.com"
HOST2 = "bahcelievler.comed.mlpcare.com"


def patient(visit_id, name="Hasta"):
    return {"visit_id": visit_id, "patient_name": name, "patient_no": f"P{visit_id}",
            "protocol_no": f"V-{visit_id}", "task": "Muayene"}


@pytest.mark.real_accounts
class TwoDoctorAttackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "saldiri.db"))
        self.db_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.client = TestClient(main.app)
        self.client.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        h1 = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Göztepe", "comed_web_base": f"https://{HOST1}/tr-tr/medical"}).json()["id"]
        h2 = self.client.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Bahçelievler", "comed_web_base": f"https://{HOST2}/tr-tr/medical"}).json()["id"]
        self.tokens, self.host, self.personnel = {}, {}, {}
        for key, hid, host, pid in (("a", h1, HOST1, "501"), ("b", h1, HOST1, "777"), ("c", h2, HOST2, "900")):
            created = self.client.post("/admin/api/yonetim/doctors", headers=H, json={
                "hospital_id": hid, "display_name": f"Doktor {key.upper()} Deneme"}).json()
            login = self.client.post("/api/v1/mobile/auth/login", json={
                "username": created["username"], "password": created["password"],
                "client_type": "extension"}).json()
            self.tokens[key] = login["access_token"]
            self.host[key] = host
            self.personnel[key] = pid
            setattr(self, key, created["username"])
            # Doktor yan panelde COMED hesabını onaylamış (bkz. /bridge/bind).
            db.doctor_account_update(created["username"], comed_personnel_id=pid)
        self.client.cookies.clear()
        # Her doktor kendi COMED'inden kendi listesini eşitler (bağ kurulur).
        for key, visits in (("a", ["101", "102"]), ("b", ["201"]), ("c", ["101"])):
            r = self.sync(key, [patient(v) for v in visits])
            self.assertEqual(r.status_code, 200, r.text)

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    # -- eklentinin gönderdiği başlıklar
    def h(self, key, personnel=None, host=None, **extra):
        out = {"Authorization": f"Bearer {self.tokens[key]}",
               "X-OneNotes-Comed-Host": host if host is not None else self.host[key],
               "X-OneNotes-Comed-User": personnel if personnel is not None else self.personnel[key]}
        out.update(extra)
        return {k: v for k, v in out.items() if v != ""}

    def sync(self, key, items, replace=True, **kw):
        return self.client.post("/api/v1/mobile/comed/worklist/sync", headers=self.h(key, **kw),
                                json={"items": items, "replace": replace})

    def listed(self, key):
        return sorted(i["visit_id"] for i in self.client.get(
            "/api/v1/mobile/comed/panel",
            headers={"Authorization": f"Bearer {self.tokens[key]}"}).json()["worklist"])

    def record(self, owner, visit_id):
        return db.kaydet("Doktor: şikâyetiniz? Hasta: baş ağrısı.", {}, {}, {}, source="extension",
                         metadata={"comed_patient": patient(visit_id)}, owner_user=owner)

    def transfer(self, key, record_id, visit_id):
        return self.client.post("/api/v1/mobile/comed/transfers",
                                headers={"Authorization": f"Bearer {self.tokens[key]}"},
                                json={"record_id": record_id, "patient": patient(visit_id)})

    # -- 1. COMED'de A açıkken eklentide B: hiçbir köprü çağrısı geçmez
    def test_b_in_extension_while_a_in_comed_is_refused_everywhere(self):
        calls = (("post", "/api/v1/mobile/comed/worklist/sync", {"items": [patient("101")], "replace": True}),
                 ("get", "/api/v1/mobile/comed/bridge/transfers", None),
                 ("get", "/api/v1/mobile/comed/worklist/missing-identity", None),
                 ("post", "/api/v1/mobile/comed/bridge/identity", {"name": "Sahte Ad"}),
                 ("post", "/api/v1/mobile/comed/bridge/card-check", {"visit_id": "101"}),
                 ("post", "/api/v1/mobile/comed/bridge/transfers/1/api-step", {}),
                 ("post", "/api/v1/mobile/comed/bridge/transfers/1/status", {"status": "failed"}))
        for method, path, body in calls:
            r = getattr(self.client, method)(path, headers=self.h("b", personnel="501"),
                                             **({"json": body} if body is not None else {}))
            self.assertEqual(r.status_code, 409, (path, r.text))
        self.assertEqual(self.listed("b"), ["201"])

    # -- 2. Personel numarasını oynatarak A'ya geçmek
    def test_personnel_number_tricks_do_not_match_another_doctor(self):
        for trick in ("0501", "501,777", "5O1", "501" * 10, "-501", "+501", "501;777", "%35%30%31"):
            r = self.sync("b", [patient("999")], personnel=trick)
            self.assertNotEqual(r.status_code, 200, trick)
        self.assertEqual(self.listed("b"), ["201"])
        self.assertEqual(db.doctor_account_get(self.b)["comed_personnel_id"], "777")

    # -- 3. Kontrol başlığı (salt okunur) köprü çağrılarında kapıyı açmaz
    def test_check_header_is_not_a_bypass(self):
        r = self.sync("b", [patient("999")], personnel="501", **{"X-OneNotes-Comed-Check": "1"})
        self.assertEqual(r.status_code, 409)
        cfg = self.client.get("/api/v1/mobile/comed/bridge/config",
                              headers=self.h("b", personnel="501", **{"X-OneNotes-Comed-Check": "1"}))
        self.assertNotEqual((cfg.json() or {}).get("comed_user_state"), "ok", cfg.text)

    # -- 4. Başlık bırakarak kilidi atlamak (eski eklenti / elle istek)
    def test_dropping_the_host_header_does_not_skip_the_lock(self):
        r = self.sync("b", [patient("999")], host="", personnel="501")
        self.assertNotEqual(r.status_code, 200, r.text)
        r = self.client.get("/api/v1/mobile/comed/bridge/transfers",
                            headers={"Authorization": f"Bearer {self.tokens['b']}"})
        self.assertNotEqual(r.status_code, 200, r.text)
        self.assertEqual(self.listed("b"), ["201"])

    # -- 5. Başka hastanenin COMED adresi
    def test_other_hospitals_comed_host_is_refused(self):
        r = self.sync("a", [patient("555")], host=HOST2)
        self.assertEqual(r.status_code, 403)
        r = self.sync("a", [patient("555")], host="evil.example.com")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.listed("a"), ["101", "102"])

    # -- 6. Aynı protokol numarası iki hastanede: listeler karışmaz
    def test_same_visit_id_in_two_hospitals_stays_separate(self):
        self.assertEqual(self.listed("a"), ["101", "102"])
        self.assertEqual(self.listed("c"), ["101"])
        self.sync("c", [patient("101", "C Hastası")])
        names = [i["patient_name"] for i in self.client.get(
            "/api/v1/mobile/comed/panel", headers={"Authorization": f"Bearer {self.tokens['a']}"}).json()["worklist"]]
        self.assertNotIn("C Hastası", names)

    # -- 7. A'nın kaydını / aktarımını B kullanamaz
    def test_records_and_transfers_are_private(self):
        rid = self.record(self.a, "101")
        self.assertEqual(self.transfer("b", rid, "201").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/mobile/comed/records/{rid}/epikriz",
                                         headers={"Authorization": f"Bearer {self.tokens['b']}"}).status_code, 404)
        t = self.transfer("a", rid, "101")
        self.assertEqual(t.status_code, 200, t.text)
        tid = t.json()["id"]
        for path, body in ((f"/api/v1/mobile/comed/bridge/transfers/{tid}/api-step", {"claim": "x"}),
                           (f"/api/v1/mobile/comed/bridge/transfers/{tid}/status", {"status": "failed"})):
            r = self.client.post(path, headers=self.h("b"), json=body)
            self.assertEqual(r.status_code, 404, (path, r.text))
        self.assertEqual(self.client.get(f"/api/v1/mobile/comed/transfers/{tid}",
                                         headers={"Authorization": f"Bearer {self.tokens['b']}"}).status_code, 404)
        self.assertEqual(self.client.get("/api/v1/mobile/comed/bridge/transfers", headers=self.h("b")).json()["items"], [])
        self.assertEqual(db.comed_transfer_get(tid)["status"], "queued")

    # -- 8. Kayıt başka hastanın kartına / listede olmayan hastaya gitmez
    def test_wrong_patient_and_foreign_patient_are_refused(self):
        rid = self.record(self.a, "101")
        self.assertEqual(self.transfer("a", rid, "102").status_code, 409)
        rid_b = self.record(self.b, "101")  # B'nin listesinde 101 yok
        self.assertEqual(self.transfer("b", rid_b, "101").status_code, 403)

    # -- 9. Aynı aktarımı iki sekme yürütemez
    def test_second_tab_cannot_steal_a_running_transfer(self):
        tid = self.transfer("a", self.record(self.a, "101"), "101").json()["id"]
        step = lambda claim: self.client.post(  # noqa: E731
            f"/api/v1/mobile/comed/bridge/transfers/{tid}/api-step", headers=self.h("a"),
            json={"results": {}, "claim": claim})
        self.assertEqual(step("sekme-1").status_code, 200)
        self.assertEqual(step("sekme-2").status_code, 409)
        self.assertEqual(step("sekme-1").status_code, 200)

    # -- 10. B'nin card-check'i A'nın aktarımına dokunmaz
    def test_card_check_on_someone_elses_visit_is_a_no_op(self):
        tid = self.transfer("a", self.record(self.a, "101"), "101").json()["id"]
        db.comed_transfer_update(tid, "ready_for_review", None, {})
        r = self.client.post("/api/v1/mobile/comed/bridge/card-check", headers=self.h("b"),
                             json={"visit_id": "101", "results": {}})
        self.assertEqual(r.json().get("calls"), [])
        self.assertEqual(db.comed_transfer_get(tid)["status"], "ready_for_review")

    # -- 11. Yeni (bağsız) doktor, başka doktorun COMED'ini kendine bağlayamaz
    def test_unbound_doctor_cannot_take_a_bound_personnel(self):
        db.doctor_account_update(self.b, comed_personnel_id="")
        self.assertEqual(self.sync("b", [patient("999")], personnel="501").status_code, 409)
        self.assertEqual(db.doctor_account_get(self.b)["comed_personnel_id"], "")

    # -- 12. Hasta / yönetici / pasif doktor anahtarıyla köprü
    def test_deactivated_doctor_token_dies(self):
        self.client.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        acc = db.doctor_account_get(self.a)
        r = self.client.post(f"/admin/api/yonetim/doctors/{acc['id']}/active", headers=H, json={"active": False})
        self.client.cookies.clear()
        if r.status_code >= 400:
            db.doctor_account_update(self.a, active=0)
        self.assertEqual(self.sync("a", [patient("101")]).status_code, 401)

    def test_garbage_tokens_are_refused(self):
        for token in ("", "x", self.tokens["a"][:-2] + "AA", self.tokens["a"] + "."):
            r = self.client.get("/api/v1/mobile/comed/bridge/transfers",
                                headers={"Authorization": f"Bearer {token}", "X-OneNotes-Comed-Host": HOST1,
                                         "X-OneNotes-Comed-User": "501"})
            self.assertEqual(r.status_code, 401, token)

    # -- 13. İş listesine sahte kart adresi sokmak
    def test_foreign_card_url_is_not_stored(self):
        evil = {**patient("103"), "clinical_card_url": "https://evil.example.com/steal"}
        self.assertEqual(self.sync("a", [evil]).status_code, 200)
        urls = [i["clinical_card_url"] for i in self.client.get(
            "/api/v1/mobile/comed/panel", headers={"Authorization": f"Bearer {self.tokens['a']}"}).json()["worklist"]]
        self.assertFalse(any("evil.example.com" in u for u in urls), urls)


if __name__ == "__main__":
    unittest.main()
