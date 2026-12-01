"""1 Aralık bağımsız güvenlik incelemesi: bulunan açıklar kapalı kalsın."""
from unittest.mock import patch

import pytest

import auth
import db
import main
import sso
from test_v5_roller import H, TENANT, _RoleBase, claims


@pytest.mark.real_accounts
class SecurityReviewTests(_RoleBase):
    def manager_pair(self):
        """Şifreli hastanede iki yönetici: M1 (yalnız yönetici), M2 (doktor + yönetici)."""
        self.make_manager(self.doctor)
        m1 = self.admin.post(f"/admin/api/yonetim/hospitals/{self.pw_hid}/managers", headers=H,
                             json={"display_name": "Kötü Yönetici", "username": "kotu.yonetici"}).json()
        c = self.client()
        c.post("/giris", data={"user": m1["username"], "password": m1["password"]})
        return c, m1

    def test_manager_cannot_reset_a_co_managers_password(self):
        c, _ = self.manager_pair()
        r = c.post(f"/hastane/api/doctors/{self.doctor}/reset-password", headers=H, json={})
        self.assertEqual(r.status_code, 409)
        ok = self.client().post("/giris", data={"user": self.doctor, "password": self.password},
                                follow_redirects=False)
        self.assertEqual(ok.headers["location"], "/doctor")
        # Admin sıfırlayabilir (tek şifre iki role).
        self.assertEqual(self.admin.post(f"/admin/api/yonetim/doctors/{self.doctor}/reset-password",
                                         headers=H, json={}).status_code, 200)

    def test_manager_cannot_squat_a_co_managers_username_as_doctor(self):
        c, _ = self.manager_pair()
        m2 = self.admin.post(f"/admin/api/yonetim/hospitals/{self.pw_hid}/managers", headers=H,
                             json={"display_name": "Zeynep Ak", "username": "zeynep.ak@hastane.com"}).json()
        r = c.post("/hastane/api/doctors", headers=H, json={"email": m2["username"]})
        self.assertEqual(r.status_code, 409)
        ok = self.client().post("/giris", data={"user": m2["username"], "password": m2["password"]},
                                follow_redirects=False)
        self.assertEqual(ok.headers["location"], "/hastane")

    def test_password_login_refused_for_microsoft_hospital_managers(self):
        m = self.admin.post(f"/admin/api/yonetim/hospitals/{self.pw_hid}/managers", headers=H,
                            json={"display_name": "Eski Yönetici", "username": "eski.yonetici"}).json()
        db.hospital_save({**db.hospital_get(self.pw_hid), "login_mode": "microsoft",
                          "sso_tenant_id": TENANT, "sso_domain": "mlpcare.com"}, self.pw_hid)
        for path in ("/giris", "/hastane/login"):
            r = self.client().post(path, data={"user": m["username"], "password": m["password"]},
                                   follow_redirects=False)
            self.assertNotEqual(r.headers.get("location"), "/hastane", path)

    def test_microsoft_manager_session_expires_like_doctors(self):
        email = "boss@mlpcare.com"
        self.admin.post(f"/admin/api/yonetim/hospitals/{self.ms_hid}/managers", headers=H, json={"username": email})
        import time
        with patch.object(time, "time", return_value=time.time() + 8 * 86400):
            old = auth.token_uret(email, "manager", remember=True)
        self.assertTrue(auth._yonetici_tokeni_gecerli(email, int(time.time())))
        self.assertFalse(auth._yonetici_tokeni_gecerli(email, int(time.time()) - 8 * 86400))
        self.assertIsNotNone(old)

    def test_login_forms_refuse_cross_site_posts(self):
        for path in ("/giris", "/doctor/login", "/hastane/login", "/admin/login"):
            r = self.client().post(path, headers={"Origin": "https://evil.example"},
                                   data={"user": self.doctor, "password": self.password}, follow_redirects=False)
            self.assertEqual(r.status_code, 403, path)
            self.assertNotIn(auth.COOKIE, r.headers.get("set-cookie", ""))

    def test_cross_site_link_cannot_log_out(self):
        c = self.client()
        c.post("/giris", data={"user": self.doctor, "password": self.password})
        for path in ("/cikis", "/doctor/logout", "/hastane/logout"):
            r = c.get(path, headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
            self.assertNotIn(f'{auth.COOKIE}=""', " ".join(r.headers.get_list("set-cookie")), path)
        self.assertEqual(c.get("/doctor/api/whoami").status_code, 200)

    def test_doctor_in_one_hospital_cannot_be_manager_in_another(self):
        email = "ali.veli@mlpcare.com"
        self.admin.post("/admin/api/yonetim/doctors", headers=H, json={"hospital_id": self.ms_hid, "email": email})
        other = db.hospital_save({"name": "Diğer", "login_mode": "microsoft", "sso_tenant_id": TENANT,
                                  "sso_domain": "mlpcare.com", "active": True, "seat_unlimited": True,
                                  "quota_unlimited": True})
        r = self.admin.post(f"/admin/api/yonetim/hospitals/{other}/managers", headers=H, json={"username": email})
        self.assertEqual(r.status_code, 409)

    def test_sso_next_must_match_exactly(self):
        with patch.object(sso, "etkin", return_value=True):
            _, cookie = sso.baslat("/doctor\n")
        state = sso.durum_oku(cookie)
        self.assertEqual(state["next"], "/panel")


def test_audio_mime_is_always_audio():
    for raw, name, want in (("text/html", "a.html", "audio/mpeg"), ("text/javascript", "b.js", "audio/mpeg"),
                            ("application/octet-stream", "kayit.m4a", "audio/mp4"),
                            ("audio/webm;codecs=opus", "x.webm", "audio/webm;codecs=opus"),
                            ("audio/webm;<script>", "x", "audio/webm")):
        assert main.safe_audio_mime(raw, name) == want, raw
