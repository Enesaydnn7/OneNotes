"""22 Kasım 2026 dış kod incelemesi bulguları ve yük testi düzeltmeleri.

1) P1 — analizde audio_id sahipliği yoktu: başkasının ses kimliğini bilen
   onu kendi kaydına kopyalatıp asıl bekleyen sesi sildirebiliyordu.
2) P1 — bekleyen ses sınırı (20) dolunca en eski kuyruktaki iş siliniyordu;
   21. yüklemede ilk görüşme kayboluyordu.
3) P2 — doktor web analiz akışında kota kontrolü yoktu; kontrol ortak analiz
   kapısında ve atomik olmalı.
Ek: diarize modele prompt gitmez (tek STT isteği), iş havuzu 8'den geniş,
doktor paneli sesi her yenilemede yeniden indirmez.
"""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import auth
import config
import db
import main

H = {"X-OneNotes-Console": "1"}
ROOT = Path(__file__).resolve().parents[1]
RESULT = {"hasta": {"ozet": "x"}, "doktor": {"epikriz": {}}, "yonetim": {}, "comed": {}, "usage": {}}


async def fake_analyze(text, progress=None):
    return dict(RESULT)


def stream_result(response) -> dict:
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    return next(event["data"] for event in events if event.get("type") == "result")


@pytest.mark.real_accounts
class Inceleme422Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "i.db")),
            patch.object(db, "DEFAULT_COMED_SITE", None),
            patch.object(main, "_ensure_transcription_task"),
        ]
        for item in self.patches:
            item.start()
        db.init()
        main._QUOTA_INFLIGHT.clear()
        self.admin = TestClient(main.app, headers=H)
        self.admin.cookies.set(auth.COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))

    def tearDown(self):
        self.admin.close()
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def hospital(self, quota=0) -> int:
        return self.admin.post("/admin/api/yonetim/hospitals", json={
            "name": f"H{quota}", "comed_web_base": "https://dev.comed.mlpcare.com/tr-tr/medical",
            "monthly_quota": quota}).json()["id"]

    def doctor(self, hid, name) -> str:
        return self.admin.post("/admin/api/yonetim/doctors", json={
            "hospital_id": hid, "display_name": name}).json()["username"]

    def web(self, username) -> TestClient:
        client = TestClient(main.app)
        client.cookies.set(auth.COOKIE, auth.token_uret(username, "doctor"))
        return client

    def completed_job(self, job_id, owner, audio=b"ses-a" * 100):
        db.transcription_job_create(job_id, audio, "audio/mp4", "a.m4a", requested_by=owner)
        db.transcription_job_complete(job_id, "Doktor: Merhaba", {"provider": "test"})

    # ---- 1) ses sahipliği ----
    def test_other_users_audio_id_is_refused_and_audio_survives(self):
        hid = self.hospital()
        a, b = self.doctor(hid, "Dr. Sahip"), self.doctor(hid, "Dr. Saldırgan")
        self.completed_job("job-a", a)
        body = {"transcript": "Doktor: Merhaba", "audio_id": "job-a"}
        with patch.object(main.llm, "analyze_all", side_effect=fake_analyze) as analyze:
            web = self.web(b).post("/doctor/api/analyze/stream", json=body)
            bearer = {"Authorization": f"Bearer {auth.api_token_uret(b, 'doctor')}"}
            mobile = TestClient(main.app).post("/api/v1/mobile/analyze/stream", json=body, headers=bearer)
        self.assertEqual(web.status_code, 404)
        self.assertEqual(mobile.status_code, 404)
        analyze.assert_not_called()
        self.assertIsNotNone(db.bekleyen_ses_al("job-a", sil=False), "asıl ses silinmemeli")

        with patch.object(main.llm, "analyze_all", side_effect=fake_analyze):
            own = self.web(a).post("/doctor/api/analyze/stream", json=body)
        self.assertEqual(own.status_code, 200)
        kid = stream_result(own)["kayit_id"]
        self.assertTrue(db.getir(kid)["ses_var"])
        self.assertIsNone(db.bekleyen_ses_al("job-a", sil=False), "ses kayda taşındı")

    def test_store_step_also_checks_owner(self):
        hid = self.hospital()
        a, b = self.doctor(hid, "Dr. Bir"), self.doctor(hid, "Dr. İki")
        self.completed_job("job-x", a)
        body = main.AnalyzeIn(transcript="t", audio_id="job-x",
                              metadata={"api_user": b, "api_role": "doctor"})
        stored = main._store_analysis(body, "t", dict(RESULT))
        self.assertFalse(db.getir(stored["kayit_id"])["ses_var"])
        self.assertIsNotNone(db.bekleyen_ses_al("job-x", sil=False))

    # ---- 2) kuyruk silinmez ----
    def test_twenty_five_uploads_keep_every_queued_job(self):
        for i in range(25):
            db.transcription_job_create(f"job-{i:02d}", b"s" * 64, "audio/mp4", "a.m4a",
                                        requested_by=f"dr{i}")
        for i in range(25):
            self.assertEqual(db.transcription_job_get(f"job-{i:02d}")["status"], "queued")
            self.assertIsNotNone(db.bekleyen_ses_al(f"job-{i:02d}", sil=False))

    def test_capacity_full_refuses_new_job_without_deleting(self):
        for i in range(3):
            db.transcription_job_create(f"g{i}", b"s", "audio/mp4", "a", requested_by=f"u{i}",
                                        max_active=3)
        with self.assertRaises(db.PendingCapacityFull) as full:
            db.transcription_job_create("g3", b"s", "audio/mp4", "a", requested_by="u3", max_active=3)
        self.assertEqual(full.exception.scope, "global")
        self.assertTrue(all(db.transcription_job_get(f"g{i}") for i in range(3)))
        # Aynı sesi tekrar göndermek yer tutmaz.
        again = db.transcription_job_create("g0", b"s", "audio/mp4", "a", requested_by="u0", max_active=3)
        self.assertEqual(again["status"], "queued")

    def test_per_user_limit_returns_429_over_http(self):
        hid = self.hospital()
        doc = self.doctor(hid, "Dr. Yoğun")
        client = self.web(doc)
        with patch.object(config, "STT_MAX_ACTIVE_PER_USER", 2):
            codes = [client.post("/doctor/api/transcriptions",
                                 files={"file": ("k.webm", bytes([i]) * 900, "audio/webm")}).status_code
                     for i in range(3)]
            last = client.post("/doctor/api/transcriptions",
                               files={"file": ("k.webm", bytes([9]) * 900, "audio/webm")})
        self.assertEqual(codes[:2], [202, 202])
        self.assertEqual(codes[2], 429)
        self.assertEqual(last.headers.get("retry-after"), "15")

    def test_only_expired_entries_are_cleaned(self):
        self.completed_job("eski", "dr-a")
        self.completed_job("taze", "dr-b")
        with db._lock, db._conn() as c:
            c.execute("UPDATE transcription_jobs SET updated_at='2000-01-01T00:00:00.000000' WHERE id='eski'")
            c.execute("UPDATE bekleyen_sesler SET olusturma='2000-01-01T00:00:00.000000' WHERE id='eski'")
        db.transcription_job_create("yeni", b"s", "audio/mp4", "a", requested_by="dr-c")
        self.assertIsNone(db.transcription_job_get("eski"))
        self.assertIsNone(db.bekleyen_ses_al("eski", sil=False))
        # Analize taşınmamış tamamlanmış ses süre dolmadan kalır.
        self.assertIsNotNone(db.bekleyen_ses_al("taze", sil=False))

    # ---- 3) ortak, atomik kota ----
    def test_doctor_web_analysis_respects_quota(self):
        hid = self.hospital(quota=1)
        doc = self.doctor(hid, "Dr. Kotalı")
        db.activity_add(doc, "analysis", hospital_id=hid)
        with patch.object(main.llm, "analyze_all", side_effect=fake_analyze) as analyze:
            response = self.web(doc).post("/doctor/api/analyze/stream", json={"transcript": "t"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("hakkı doldu", response.json()["detail"])
        analyze.assert_not_called()

    def test_quota_reservation_is_atomic(self):
        hid = self.hospital(quota=1)
        doc = self.doctor(hid, "Dr. Aynı Anda")
        release = main._reserve_quota(doc)
        with self.assertRaises(HTTPException):
            main._reserve_quota(doc)
        release()
        main._reserve_quota(doc)()

    def test_successful_analysis_counts_once_and_frees_slot(self):
        hid = self.hospital(quota=2)
        doc = self.doctor(hid, "Dr. Sayaç")
        with patch.object(main.llm, "analyze_all", side_effect=fake_analyze):
            ok = self.web(doc).post("/doctor/api/analyze/stream", json={"transcript": "t"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(db.activity_count("analysis", hospital_id=hid), 1)
        self.assertEqual(main._QUOTA_INFLIGHT.get(hid, {}), {})


class LoadFixesTests(unittest.TestCase):
    def test_thread_pool_is_wider_than_cpu_default(self):
        async def check():
            await main._wide_thread_pool()
            return asyncio.get_running_loop()._default_executor._max_workers
        self.assertEqual(asyncio.run(check()), config.WORKER_THREADS)
        self.assertGreaterEqual(config.WORKER_THREADS, 32)

    def test_static_assets_carry_content_hash(self):
        version = main.templates.env.globals["asset_v"]
        self.assertTrue(version.startswith(config.APP_VERSION + "."))
        page = TestClient(main.app).get("/doctor/login")
        self.assertIn(f"auth.css?v={version}", page.text)

    def test_doctor_panel_reuses_audio_and_skips_hidden_refresh(self):
        js = (ROOT / "static" / "doctor.js").read_text(encoding="utf-8")
        park = js[js.index("function parkLiveAudio"):js.index("function dropParkedAudio")]
        self.assertNotIn("paused", park, "duran ses de parka alınmalı")
        self.assertIn("dropParkedAudio();", js)
        self.assertIn("if (!document.hidden) load({silent: true})", js)


if __name__ == "__main__":
    unittest.main()
