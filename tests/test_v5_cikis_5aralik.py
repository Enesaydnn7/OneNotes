"""Çıkış sunucuda da geçerli (5 Aralık 2026).

Önceden çıkış yalnız çerezi siliyordu; eklentide kalan token doktor paneline
geri bağlanabiliyordu. Artık:
- /cikis doktorun (ve hastane yöneticisinin) o ana kadarki bütün token'larını düşürür.
- Eklentiden çıkış (/api/v1/mobile/auth/logout) doktor panelini de kapatır.
- Eklenti COMED oturumu yoksa / COMED'de başka doktor açıksa kendiliğinden çıkar.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import db
import main

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "comed_bridge_extension"
H = {"X-OneNotes-Console": "1"}


class _RoleBase(unittest.TestCase):
    """Şifreli hastane + doktor (bkz. test_v5_roller)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "cikis.db"))
        self.db_patch.start()
        db.init()
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.clients = [self.admin]
        hid = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={"name": "Çıkış Hastanesi"}).json()["id"]
        self.doctor = self.admin.post("/admin/api/yonetim/doctors", headers=H, json={
            "hospital_id": hid, "display_name": "Doktor Çıkış"}).json()["username"]

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.db_patch.stop()
        self.tmp.cleanup()

    def client(self):
        c = TestClient(main.app)
        self.clients.append(c)
        return c

    def make_manager(self, username):
        return self.admin.post(f"/admin/api/yonetim/doctors/{username}/manager", headers=H, json={"manager": True})


class ServerLogoutTests(_RoleBase):
    def _sessions(self):
        """Aynı doktorun web çerezi ve eklenti token'ı."""
        return auth.token_uret(self.doctor, "doctor"), auth.api_token_uret(self.doctor, "doctor")

    def _alive(self, cookie, api):
        web = self.client()
        web.cookies.set(auth.COOKIE, cookie)
        ext = self.client()
        return (web.get("/doctor/api/whoami").status_code == 200,
                ext.get("/api/v1/mobile/auth/session", headers={"Authorization": f"Bearer {api}"}).status_code == 200)

    def test_web_logout_kills_the_extension_token_too(self):
        cookie, api = self._sessions()
        self.assertEqual(self._alive(cookie, api), (True, True))
        c = self.client()
        c.cookies.set(auth.COOKIE, cookie)
        r = c.get("/cikis", follow_redirects=False)
        self.assertEqual(r.headers["location"], "/doctor/login?cikis=1")
        self.assertEqual(self._alive(cookie, api), (False, False))

    def test_extension_logout_kills_the_doctor_panel(self):
        cookie, api = self._sessions()
        ext = self.client()
        r = ext.post("/api/v1/mobile/auth/logout", headers={"Authorization": f"Bearer {api}"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._alive(cookie, api), (False, False))
        kinds = [row["kind"] for row in db.activity_list(limit=20)]
        self.assertIn("logout", kinds)

    def test_extension_logout_needs_a_valid_token(self):
        ext = self.client()
        self.assertEqual(ext.post("/api/v1/mobile/auth/logout").status_code, 401)
        self.assertEqual(ext.post("/api/v1/mobile/auth/logout",
                                  headers={"Authorization": "Bearer x.y"}).status_code, 401)

    def test_manager_session_is_killed_on_logout(self):
        self.make_manager(self.doctor)
        manager = auth.token_uret(self.doctor, "manager")
        c = self.client()
        c.cookies.set(auth.MANAGER_COOKIE, manager)
        c.get("/cikis", follow_redirects=False)
        other = self.client()
        other.cookies.set(auth.MANAGER_COOKIE, manager)
        self.assertEqual(other.get("/hastane", follow_redirects=False).status_code, 303)

    def test_cross_site_link_cannot_kill_sessions(self):
        cookie, api = self._sessions()
        c = self.client()
        c.cookies.set(auth.COOKIE, cookie)
        c.get("/cikis", headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
        self.assertEqual(self._alive(cookie, api), (True, True))


class ExtensionComedWatchTests(unittest.TestCase):
    def setUp(self):
        self.bg = (EXT / "background.js").read_text(encoding="utf-8")
        self.sp = (EXT / "sidepanel.js").read_text(encoding="utf-8")

    def test_every_extension_logout_also_ends_the_server_sessions(self):
        self.assertIn("/api/v1/mobile/auth/logout", self.bg)
        self.assertIn('logoutExtension(message.reason || "doktor", {everywhere: true})', self.bg)
        self.assertIn("logoutExtension(`COMED çıkışı (${host})`, {everywhere: true})", self.bg)

    def test_comed_session_gone_or_other_doctor_logs_out(self):
        self.assertIn("const COMED_GONE_MS = 90 * 1000;", self.bg)
        self.assertIn('sessionStorage.getItem("auth-personnel")', self.bg)
        self.assertIn('check.comed_user_state !== "mismatch"', self.bg)
        self.assertIn("logoutExtension(`COMED'de başka doktor", self.bg)
        self.assertIn("logoutExtension(`COMED oturumu yok", self.bg)
        # Yoklama: 30 sn'lik alarm, sekme kapanınca ve COMED doktoru değişince.
        self.assertIn('comedWatch("yoklama")', self.bg)
        self.assertIn('chrome.tabs.onRemoved.addListener(() => comedWatch("sekme kapandı"))', self.bg)
        self.assertIn('comedWatch("COMED doktoru değişti")', self.bg)
        self.assertIn('type: "onenotes-comed-watch"', self.sp)

    def test_watch_is_cautious(self):
        # Kayıt sürerken çıkılmaz; ulaşılamayan sekme oturum var sayılır; COMED hiç görülmediyse dokunulmaz.
        watch = self.bg[self.bg.index("async function comedWatch"):self.bg.index('chrome.tabs.onRemoved.addListener(() => comedWatch')]
        self.assertIn("await recordingNow()", watch)
        self.assertIn("sessions.any || sessions.unknown", watch)
        self.assertIn('if (!comedSeenAt || logoutWithComed === false) return', watch)
