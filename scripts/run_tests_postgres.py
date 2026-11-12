"""Tüm test paketini PostgreSQL'e karşı çalıştırır.

Testler kendi geçici SQLite dosyalarını (db.DB_PATH) kullanarak birbirinden
ayrılıyor. Burada her DB_PATH ayrı bir Postgres şemasına eşlenir; böylece
testler aynı veritabanında birbirinin verisini görmez. Bitince şemalar silinir.

Kullanım (sunucuda, boş bir test veritabanıyla):
    DATABASE_URL=postgresql://... python scripts/run_tests_postgres.py
"""
import hashlib
import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

if not os.getenv("DATABASE_URL"):
    sys.exit("DATABASE_URL tanımlı değil; bu betik yalnız PostgreSQL için.")

import db  # noqa: E402

_original_conn = db._conn
_schemas: set[str] = set()


def _schema_for(path: str) -> str:
    return "t_" + hashlib.sha1(path.encode("utf-8")).hexdigest()[:16]


@contextmanager
def _isolated_conn():
    schema = _schema_for(str(db.DB_PATH))
    _schemas.add(schema)
    with _original_conn() as c:
        c.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        c.execute(f"SET search_path TO {schema}")
        yield c


db._conn = _isolated_conn


def main() -> int:
    # pytest: tests/conftest.py (geçici veritabanı, test doktorları) yalnız
    # pytest altında devreye girer; unittest koşucusu onu görmez.
    import pytest

    code = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests")])
    with _original_conn() as c:
        for schema in sorted(_schemas):
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    print(f"PostgreSQL: {len(_schemas)} geçici şema kullanıldı ve silindi.")
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
