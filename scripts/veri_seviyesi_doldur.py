"""Seviyesi olmayan eski görüşmelere Ziyaret Diyalog Veri Seviyesi (S1/S2/S3) yaz.

Yeni görüşmelerde seviye analizle birlikte gelir (llm.analyze_all); bu betik
1 Aralık'tan önceki kayıtlar içindir. Her kayıt için bir Gemini çağrısı yapar,
yalnız kaydın metadata.veri_seviyesi alanını yazar. Sunucuda uygulama kabında:
    docker exec -w /app -e PYTHONPATH=/app onenotes-app-1 python scripts/veri_seviyesi_doldur.py [--hepsi]
--hepsi verilmezse silinmiş (sahibi "silindi:") kayıtlar atlanır.
"""
import json
import sys

import db
import llm


def main() -> None:
    every = "--hepsi" in sys.argv
    with db._conn() as c:
        rows = [dict(row) for row in c.execute(
            "SELECT id, transkript, metadata, owner_user FROM kayitlar ORDER BY id").fetchall()]
    for row in rows:
        metadata = json.loads(row["metadata"] or "{}")
        if metadata.get("veri_seviyesi") or not (row["transkript"] or "").strip():
            continue
        if not every and str(row["owner_user"] or "").startswith("silindi:"):
            continue
        try:
            level = llm.seviye_belirle(row["transkript"])
        except Exception as exc:  # noqa: BLE001
            print(f"#{row['id']}: alınamadı ({exc})")
            continue
        if not level:
            print(f"#{row['id']}: geçersiz yanıt")
            continue
        metadata["veri_seviyesi"] = level
        with db._lock, db._conn() as c:
            c.execute("UPDATE kayitlar SET metadata=? WHERE id=?",
                      (json.dumps(metadata, ensure_ascii=False), row["id"]))
        print(f"#{row['id']}: {level['seviye']} — {level['gerekce']}")


if __name__ == "__main__":
    main()
