"""v4.1.9: eklentinin çalıştığı COMED adresleri sunucuda (Yönetim Merkezi > Eklenti ayarları).

Eklenti listeyi bridge/config ile alır ve içerik betiklerini yalnız etkin
adreslere kaydeder; sunucu da listede olmayan ya da kapatılan adresten gelen
COMED isteklerini reddeder. Yeni hastane adresi için mağazaya paket gerekmez.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import db
import main

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "comed_bridge_extension"
H = {"X-OneNotes-Console": "1"}
API = "/admin/api/eklenti"


@pytest.mark.real_accounts
class ExtensionSitesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "sites.db"))
        self.db_patch.start()
        # Varsayılan COMED'i ayrı testte ölçüyoruz; burada liste boş başlasın.
        self.default_patch = patch.object(db, "DEFAULT_COMED_SITE", None)
        self.default_patch.start()
        db.init()
        auth._LOGIN_FAILURES.clear()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.client = TestClient(main.app)

    def tearDown(self):
        self.admin.close()
        self.client.close()
        self.default_patch.stop()
        self.db_patch.stop()
        self.tmp.cleanup()

    def add_site(self, web_base, api_base="", label="", active=True, expect=200):
        response = self.admin.post(f"{API}/sites", headers=H, json={
            "label": label, "web_base": web_base, "api_base": api_base, "active": active})
        self.assertEqual(response.status_code, expect, response.text)
        return response.json()

    def sites(self):
        return self.admin.get(API).json()["sites"]

    def doctor_token(self, comed_web_base="https://goztepe.comed.mlpcare.com/tr-tr/medical"):
        hid = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={
            "name": "Göztepe", "comed_web_base": comed_web_base}).json()["id"]
        created = self.admin.post("/admin/api/yonetim/doctors", headers=H,
                                  json={"hospital_id": hid, "display_name": "Dr. Ayşe"}).json()
        # Doktor yan panelde COMED hesabını onaylamış (bkz. /bridge/bind).
        db.doctor_account_update(created["username"], comed_personnel_id="5001")
        return created["username"], auth.api_token_uret(created["username"], "doctor")

    def bridge(self, token, host=None, version=None, path="/api/v1/mobile/comed/bridge/config"):
        headers = {"Authorization": f"Bearer {token}"}
        if host:
            headers["X-OneNotes-Comed-Host"] = host
            headers["X-OneNotes-Comed-User"] = "5001"
        if version:
            headers["X-OneNotes-Extension-Version"] = version
        return self.client.get(path, headers=headers)

    # ------------------------------------------------------------ yönetim
    def test_admin_manages_the_site_list(self):
        created = self.add_site("https://x.comed.mlpcare.com/tr-tr/medical/", label="X Hastanesi")
        site = next(s for s in self.sites() if s["id"] == created["id"])
        self.assertEqual(site["match"], "https://x.comed.mlpcare.com/tr-tr/medical/*")
        self.assertEqual(site["api_host"], "xapi.comed.mlpcare.com")  # MLP düzeninden türetildi
        body = {"label": "X", "web_base": site["web_base"], "api_base": "", "active": False}
        self.assertEqual(self.admin.put(f"{API}/sites/{site['id']}", headers=H, json=body).status_code, 200)
        self.assertFalse(next(s for s in self.sites() if s["id"] == site["id"])["active"])
        self.assertEqual(self.admin.delete(f"{API}/sites/{site['id']}", headers=H).status_code, 200)
        self.assertEqual(self.sites(), [])

    def test_other_domains_need_an_api_address_and_https(self):
        self.add_site("http://comed.baska.com/tr-tr/medical", expect=422)
        self.add_site("https://comed.baska.com/tr-tr/medical", expect=422)
        created = self.add_site("https://comed.baska.com/tr-tr/medical",
                                api_base="https://comedapi.baska.com/tr-tr/api/json")
        site = next(s for s in self.sites() if s["id"] == created["id"])
        self.assertEqual(site["api_host"], "comedapi.baska.com")
        self.add_site("https://comed.baska.com/baska/yol", api_base="https://a.baska.com", expect=409)

    def test_writes_need_admin_and_console_header(self):
        body = {"web_base": "https://x.comed.mlpcare.com/tr-tr/medical"}
        self.assertEqual(self.admin.post(f"{API}/sites", json=body).status_code, 403)
        self.assertEqual(TestClient(main.app).get(API).status_code, 401)
        page = TestClient(main.app).get("/admin/eklenti", follow_redirects=False)
        self.assertEqual(page.status_code, 303)

    def test_hospital_comed_address_joins_the_list(self):
        self.doctor_token("https://goztepe.comed.mlpcare.com/tr-tr/medical")
        self.assertEqual([s["host"] for s in self.sites()], ["goztepe.comed.mlpcare.com"])

    def test_existing_hospitals_seed_an_empty_list(self):
        self.doctor_token("https://goztepe.comed.mlpcare.com/tr-tr/medical")
        with db._lock, db._conn() as c:
            c.execute("DELETE FROM extension_sites")
        db.init()
        self.assertEqual([s["host"] for s in self.sites()], ["goztepe.comed.mlpcare.com"])

    def test_default_comed_is_seeded_so_nobody_is_cut_off(self):
        """Adresi girilmemiş hastanenin doktoru varsayılan COMED'i kullanır; o da listeye girer."""
        self.doctor_token("https://goztepe.comed.mlpcare.com/tr-tr/medical")
        with db._lock, db._conn() as c:
            c.execute("DELETE FROM extension_sites")
        with patch.object(db, "DEFAULT_COMED_SITE",
                          ("COMED (varsayılan)", "https://dev.comed.mlpcare.com/tr-tr/medical", "")):
            db.init()
            db.init()  # ikinci açılış listeye dokunmaz (silinen adres geri gelmez)
        self.assertEqual([s["host"] for s in self.sites()],
                         ["dev.comed.mlpcare.com", "goztepe.comed.mlpcare.com"])

    # ------------------------------------------------------------ eklenti ve kilit
    def test_config_lists_active_sites_and_records_version(self):
        username, token = self.doctor_token()
        self.add_site("https://kapali.comed.mlpcare.com/tr-tr/medical", active=False)
        config = self.bridge(token, version="4.1.9").json()
        self.assertEqual([s["origin"] for s in config["sites"]], ["https://goztepe.comed.mlpcare.com"])
        self.assertEqual(set(config["sites"][0]), {"label", "origin", "match", "api_host"})
        seen = next(d for d in self.admin.get(API).json()["versions"] if d["username"] == username)
        self.assertEqual(seen["extension_version"], "4.1.9")

    def test_server_rejects_sites_that_are_not_enabled(self):
        _, token = self.doctor_token()
        pending = "/api/v1/mobile/comed/bridge/transfers"
        self.assertEqual(self.bridge(token, "goztepe.comed.mlpcare.com", path=pending).status_code, 200)
        unknown = self.bridge(token, "comed.baska.com", path=pending)
        self.assertEqual(unknown.status_code, 403)
        self.assertIn("etkin değil", unknown.json()["detail"])
        config = self.bridge(token, "comed.baska.com").json()
        self.assertFalse(config["allowed"])
        self.assertFalse(config["site_enabled"])
        # Kapatılan adres de reddedilir; açılınca yeniden çalışır.
        site = self.sites()[0]
        body = {"label": site["label"], "web_base": site["web_base"], "api_base": "", "active": False}
        self.admin.put(f"{API}/sites/{site['id']}", headers=H, json=body)
        self.assertEqual(self.bridge(token, "goztepe.comed.mlpcare.com", path=pending).status_code, 403)
        self.admin.put(f"{API}/sites/{site['id']}", headers=H, json={**body, "active": True})
        self.assertEqual(self.bridge(token, "goztepe.comed.mlpcare.com", path=pending).status_code, 200)

    def test_admin_pages_link_each_other(self):
        for path in ("/admin", "/admin/yonetim", "/admin/eklenti"):
            with self.subTest(path=path):
                html = self.admin.get(path).text
                for link in ('href="/admin"', 'href="/admin/yonetim"', 'href="/admin/eklenti"'):
                    self.assertIn(link, html)


class ExtensionSitesClientTests(unittest.TestCase):
    """Eklenti tarafı: COMED adresleri paketin içinde sabit değil."""

    def test_manifest_has_no_fixed_comed_scripts(self):
        for folder in (EXTENSION, ROOT / "store_assets/chrome_magaza_paketi"):
            with self.subTest(folder=folder.name):
                manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                scripts = [js for block in manifest["content_scripts"] for js in block["js"]]
                # Yalnız OneNotes panelinin kendi adresinde: köprü + balon görünümü (content_ui.js).
                self.assertEqual(scripts, ["doctor_bridge.js", "content_ui.js"])
                matches = [m for block in manifest["content_scripts"] for m in block["matches"]]
                self.assertFalse([m for m in matches if "comed.mlpcare" in m], matches)
                self.assertEqual(manifest["optional_host_permissions"], ["https://*/*"])

    def test_background_registers_scripts_from_the_server_list(self):
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        self.assertIn("chrome.scripting.registerContentScripts", background)
        self.assertIn('onenotesFetch("/api/v1/mobile/comed/bridge/config")', background)
        self.assertIn("chrome.permissions.contains", background)
        self.assertNotIn("const COMED_DOMAIN", background)

    def test_pages_use_the_configured_api_host(self):
        content = (EXTENSION / "content.js").read_text(encoding="utf-8")
        trace = (EXTENSION / "page_trace.js").read_text(encoding="utf-8")
        panel = (EXTENSION / "sidepanel.js").read_text(encoding="utf-8")
        self.assertIn('API_HOST_ATTR = "data-onenotes-comed-api"', content)
        self.assertIn('API_HOST_ATTR = "data-onenotes-comed-api"', trace)
        self.assertNotIn('endsWith(".comed.mlpcare.com")', content)
        self.assertIn("chrome.permissions.request", panel)


if __name__ == "__main__":
    unittest.main()
