"""2 Aralık: sunucu Türkiye saatinde; UTC yazılmış eski saatler bir kez +3 saat kayar."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import db


class SaatTrTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "saat.db"))
        self.db_patch.start()
        with patch.dict(os.environ, {"TZ": ""}):
            db.init()

    def tearDown(self):
        self.db_patch.stop()
        self.tmp.cleanup()

    def test_bicim_korunur(self):
        self.assertEqual(db._tr_shifted("2026-12-01T15:28:04"), "2026-12-01T18:28:04")
        self.assertEqual(db._tr_shifted("2026-12-01T22:10:00.123"), "2026-12-02T01:10:00.123")
        self.assertEqual(db._tr_shifted("2026-12-01T22:10:00.123456"), "2026-12-02T01:10:00.123456")
        self.assertEqual(db._tr_shifted("2026-12-01 15:28"), "2026-12-01 18:28")
        for value in ("", None, "2026-12-01", "2026-12-01T15:28:04Z", "2026-12-01T15:28:04+03:00", "abc"):
            self.assertIsNone(db._tr_shifted(value), value)

    def _insert(self, at: str, table: str = "activity_log") -> None:
        with db._lock, db._conn() as c:
            if table == "activity_log":
                c.execute("INSERT INTO activity_log (at, actor, kind) VALUES (?, 'x', 'test')", (at,))
            else:
                c.execute("INSERT INTO login_attempts (at, result) VALUES (?, 'basarili')", (at,))

    def _values(self, table: str) -> list[str]:
        with db._lock, db._conn() as c:
            return sorted(row["at"] for row in c.execute(f"SELECT at FROM {table} WHERE at LIKE '2026-%'"))

    def test_tek_sefer_ve_cakismasiz(self):
        # 12:00 → 15:00 olurken eski 15:00 kaydı ikinci kez kaymamalı.
        for at in ("2026-12-01T12:00:00", "2026-12-01T15:00:00", "2026-12-01T15:00:00"):
            self._insert(at)
        self._insert("2026-12-01T18:00:00", "login_attempts")
        with db._lock, db._conn() as c:
            c.execute("""INSERT INTO live_sessions (doctor_user, state, started_at, updated_at)
                         VALUES ('dr', 'recording', '2026-12-01T12:00:00', '2026-12-01T12:00:00')""")
        with patch.dict(os.environ, {"TZ": "Europe/Istanbul"}):
            db.init()
            db.init()  # ikinci açılışta tekrar kaymaz
        self.assertEqual(self._values("activity_log"),
                         ["2026-12-01T15:00:00", "2026-12-01T18:00:00", "2026-12-01T18:00:00"])
        self.assertEqual(self._values("login_attempts"), ["2026-12-01T18:00:00"])
        with db._lock, db._conn() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM live_sessions").fetchone())

    def test_tr_saati_yoksa_kaydirilmaz(self):
        self._insert("2026-12-01T12:00:00")
        with patch.dict(os.environ, {"TZ": ""}):
            db.init()
        self.assertEqual(self._values("activity_log"), ["2026-12-01T12:00:00"])
