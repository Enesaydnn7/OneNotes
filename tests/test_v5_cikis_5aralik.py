"""Çıkış sunucuda da geçerli (5 Aralık 2026).

Önceden çıkış yalnız çerezi siliyordu; eklentide kalan token doktor paneline
geri bağlanabiliyordu. Artık:
- /cikis doktorun (ve hastane yöneticisinin) o ana kadarki bütün token'larını düşürür.
- Eklentiden çıkış (/api/v1/mobile/auth/logout) doktor panelini de kapatır.
- Eklenti COMED oturumu yoksa / COMED'de başka doktor açıksa kendiliğinden çıkar.
"""
import tempfile
import time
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


class PanelClosedSessionTests(_RoleBase):
    """Panel kapanınca oturum düşer (5 Aralık): kalan çerezle ne panele girilir ne de
    eklenti kendiliğinden bağlanır."""

    def _panel(self):
        c = self.client()
        c.cookies.set(auth.COOKIE, auth.token_uret(self.doctor, "doctor"))
        return c

    def _later(self, seconds):
        return patch.object(auth.time, "time", return_value=time.time() + seconds)

    def test_closed_panel_session_dies_after_the_idle_window(self):
        c = self._panel()
        self.assertEqual(c.get("/doctor/api/whoami", headers={"X-OneNotes-Passive": "1"}).status_code, 200)
        with self._later(auth.WEB_IDLE_SECONDS + 5):
            self.assertEqual(c.get("/doctor", follow_redirects=False).status_code, 303)
            self.assertEqual(c.get("/doctor/api/extension-token").status_code, 401)

    def test_open_panel_keeps_the_session_alive(self):
        c = self._panel()
        step = auth.WEB_IDLE_SECONDS - 10
        for n in range(1, 5):
            with self._later(step * n):
                self.assertEqual(c.post("/oturum/canli").status_code, 200)
        with self._later(step * 4 + 5):
            self.assertEqual(c.get("/doctor", follow_redirects=False).status_code, 200)

    def test_closing_the_tab_ends_the_session_within_seconds(self):
        c = self._panel()
        self.assertEqual(c.post("/oturum/canli?kapandi=1").status_code, 200)
        with self._later(auth.WEB_CLOSE_GRACE + 2):
            self.assertEqual(c.get("/doctor/api/whoami", headers={"X-OneNotes-Passive": "1"}).status_code, 401)

    def test_another_open_tab_revives_after_a_close(self):
        c = self._panel()
        c.post("/oturum/canli?kapandi=1")
        self.assertEqual(c.post("/oturum/canli").status_code, 200)
        with self._later(auth.WEB_CLOSE_GRACE + 2):
            self.assertEqual(c.get("/doctor", follow_redirects=False).status_code, 200)

    def test_new_extension_check_does_not_keep_a_closed_panel_alive(self):
        c = self._panel()
        step = auth.WEB_IDLE_SECONDS - 10
        with self._later(step):
            c.get("/doctor/api/whoami", headers={"X-OneNotes-Passive": "1"})
        with self._later(step * 2):
            self.assertEqual(c.get("/doctor/api/whoami", headers={"X-OneNotes-Passive": "1"}).status_code, 401)

    def test_store_extension_check_from_comed_keeps_it_alive(self):
        # Mağazadaki 4.5.0 oturum düşünce eklentiyi kapatır; COMED'de çalışan atılmasın.
        c = self._panel()
        step = auth.WEB_IDLE_SECONDS - 10
        for n in range(1, 4):
            with self._later(step * n):
                self.assertEqual(c.get("/doctor/api/whoami").status_code, 200)

    def test_other_sites_cannot_keep_the_session_alive(self):
        c = self._panel()
        self.assertEqual(c.post("/oturum/canli", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.assertEqual(self.client().post("/oturum/canli").status_code, 401)

    def test_hospital_logout_kills_sessions_on_the_server(self):
        cookie, api = auth.token_uret(self.doctor, "doctor"), auth.api_token_uret(self.doctor, "doctor")
        c = self.client()
        c.cookies.set(auth.COOKIE, cookie)
        c.get("/hastane/logout")
        ext = self.client()
        self.assertEqual(ext.get("/api/v1/mobile/auth/session",
                                 headers={"Authorization": f"Bearer {api}"}).status_code, 401)

    def test_panels_load_the_keepalive_script(self):
        for name in ("doctor.html", "console.html"):
            html = (ROOT / "templates" / name).read_text(encoding="utf-8")
            self.assertIn("/static/oturum.js", html)
        js = (ROOT / "static" / "oturum.js").read_text(encoding="utf-8")
        self.assertIn('navigator.sendBeacon("/oturum/canli?kapandi=1")', js)
        self.assertIn("new Worker(", js)
        bg = (EXT / "background.js").read_text(encoding="utf-8")
        self.assertIn('"X-OneNotes-Passive": "1"', bg)
        self.assertIn("extensionTokenAlive(token)", bg)


class BubbleLogPrivacyTests(unittest.TestCase):
    """COMED balonundaki işlem günlüğü hasta adı taşır (5 Aralık): yalnız şu anki
    doktorun (COMED + OneNotes hesabı) son 12 saatteki satırları görünür; çıkışta ve
    doktor değişince silinir. Önceden sekmede sahipsiz duruyor, eklenti silinse de kalıyordu."""

    def setUp(self):
        self.js = (EXT / "content.js").read_text(encoding="utf-8")

    def test_entries_are_owned_and_filtered(self):
        self.assertIn("const BRIDGE_LOG_MAX_AGE_MS = 12 * 60 * 60 * 1000;", self.js)
        self.assertIn("return comed && onenotesUser ? `${comed}|${onenotesUser}` : \"\";", self.js)
        self.assertIn("entry && entry.owner === owner && Number(entry.at) > since", self.js)
        # Günlüğe yalnız sahibini yazan yoldan yazılır.
        self.assertEqual(self.js.count("sessionStorage.setItem(BRIDGE_LOG_KEY"), 1)

    def test_cleared_on_logout_and_doctor_change(self):
        self.assertIn("if (comedUserId && id !== comedUserId) clearPrivateTabState();", self.js)
        self.assertIn("if (next !== onenotesUser) clearPrivateTabState();", self.js)
        auth_screen = self.js[self.js.index("function comedAuthScreen()"):]
        self.assertLess(auth_screen.index("clearPrivateTabState();"), auth_screen.index("onenotes-comed-logout"))
        clear = self.js[self.js.index("function clearPrivateTabState()"):]
        self.assertIn("sessionStorage.removeItem(SELECTED_PATIENT_KEY);", clear[:300])
