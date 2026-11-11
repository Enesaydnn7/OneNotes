"""SQLite / PostgreSQL ortak sorgu katmanı.

Sunucu PostgreSQL kullanıyor, yerel testler SQLite. Sorgular tek SQL ile
yazılıyor; motor farkı yalnız db.py'deki çeviriyle kapanıyor. Tam paketin
PostgreSQL'de koşması için: scripts/run_tests_postgres.py
"""

import unittest

import db


class PgTranslationTests(unittest.TestCase):
    def test_placeholders_become_psycopg_style(self):
        self.assertEqual(
            db._pg_sql("SELECT * FROM kayitlar WHERE id=? AND owner_user=?"),
            "SELECT * FROM kayitlar WHERE id=%s AND owner_user=%s",
        )

    def test_literal_percent_is_escaped(self):
        self.assertEqual(db._pg_sql("SELECT '100%' WHERE a=?"), "SELECT '100%%' WHERE a=%s")

    def test_sqlite_unbounded_limit_is_dropped(self):
        self.assertEqual(
            db._pg_sql("SELECT id FROM t ORDER BY o DESC LIMIT -1 OFFSET ?"),
            "SELECT id FROM t ORDER BY o DESC OFFSET %s",
        )

    def test_like_stays_case_insensitive(self):
        self.assertEqual(db._pg_sql("WHERE url LIKE ?"), "WHERE url ILIKE %s")


class PortableQueryTests(unittest.TestCase):
    def test_no_sqlite_only_insert_outside_legacy_migration(self):
        source = db.__loader__.get_source(db.__name__)
        runtime = source.split("def _backfill(c):", 1)[1]
        self.assertNotIn("INSERT OR REPLACE", runtime)
        self.assertNotIn("lastrowid", runtime)
        self.assertNotIn("IS NOT NULL) AS ses_var", runtime)


if __name__ == "__main__":
    unittest.main()
