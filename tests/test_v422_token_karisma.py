"""23 Kasım 2026 güvenlik testi: mobil Bearer token web çerezi olarak kullanılınca
token_bilgisi onu "v2.8 yönetici çerezi" sayıp admin yetkisi veriyordu. Doktor ya da
hasta anahtarını klinik_session çerezine koyan Yönetim Merkezi'ne giriyordu.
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


@pytest.mark.real_accounts
class TokenKarismaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "t.db")),
            patch.object(db, "DEFAULT_COMED_SITE", None),
        ]
        for item in self.patches:
            item.start()
        db.init()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def test_mobile_tokens_are_not_web_sessions(self):
        for role, user in [("doctor", "dr-a"), ("patient", "12345678901"), ("admin", auth.ADMIN_USER)]:
            with self.subTest(role=role):
                self.assertIsNone(auth.token_bilgisi(auth.api_token_uret(user, role)))

    def test_mobile_token_cookie_cannot_open_admin(self):
        kid = db.kaydet(transkript="gizli test dökümü", hasta={}, doktor={}, yonetim={},
                        comed={}, usage={}, owner_user="dr-a")
        for role, user in [("doctor", "dr-a"), ("patient", "12345678901")]:
            client = TestClient(main.app, follow_redirects=False)
            client.cookies.set(auth.COOKIE, auth.api_token_uret(user, role))
            with self.subTest(role=role):
                for url in ["/admin/api/yonetim/overview", f"/admin/kayit/{kid}"]:
                    response = client.get(url)
                    self.assertIn(response.status_code, {401, 303, 403}, url)
                    self.assertNotIn("gizli test dökümü", response.text)

    def test_unknown_signed_format_rejected(self):
        msg = "dr-a|1700000000"
        forged = f"{auth._b64_encode(msg)}.{auth._sign(msg)}"
        self.assertIsNone(auth.token_bilgisi(forged))

    def test_admin_role_only_for_admin_user(self):
        self.assertIsNone(auth.token_bilgisi(auth.token_uret("baskasi", "admin")))
        info = auth.token_bilgisi(auth.token_uret(auth.ADMIN_USER, "admin"))
        self.assertEqual(info["role"], "admin")

    def test_doctor_web_token_still_works(self):
        db.doctor_account_create("dr-web", "Dr. Web", None, auth.sifre_hashle("x"))
        info = auth.token_bilgisi(auth.token_uret("dr-web", "doctor"))
        self.assertEqual((info or {}).get("role"), "doctor")


if __name__ == "__main__":
    unittest.main()
