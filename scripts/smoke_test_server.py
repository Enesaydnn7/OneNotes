"""Sunucuda uçtan uca deneme: demo ses -> yazıya çevirme -> analiz -> kayıt.

Uygulama konteynerinin içinde çalışır; gerçek OpenAI/Gemini çağrısı yapar.
Gerçek hasta verisi kullanmaz (repodaki demo kaydı).
    docker compose exec -T app python scripts/smoke_test_server.py
"""
import json
import sys
import time

import httpx

BASE = "http://127.0.0.1:8077"
DOCTOR = ("Kullanici.kayadr;Kullanici.aydin1|tracer", "1")
AUDIO = "demo_records/bacak_agrisi_demo_kayit_2_2026-09-09.m4a"


def step(text):
    print(f"\n== {text}", flush=True)


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=300, follow_redirects=True) as client:
        step("Doktor girişi")
        r = client.post("/doctor/login", data={"user": DOCTOR[0], "password": DOCTOR[1]})
        assert r.status_code == 200 and "/doctor" in str(r.url), r.status_code
        print("  tamam")

        step("Ses yükleme (demo kaydı)")
        with open(AUDIO, "rb") as f:
            r = client.post("/doctor/api/transcriptions",
                            files={"file": ("smoke.m4a", f, "audio/mp4")})
        assert r.status_code == 202, (r.status_code, r.text[:300])
        job_id = r.json()["job_id"]
        print(f"  iş açıldı: {job_id[:12]}…")

        step("Yazıya çevirme (OpenAI)")
        started = time.time()
        while True:
            job = client.get(f"/doctor/api/transcriptions/{job_id}").json()
            if job["status"] in {"completed", "failed"}:
                break
            time.sleep(3)
        assert job["status"] == "completed", job
        transcript = job["transcript"]
        print(f"  {len(transcript)} karakter, {time.time() - started:.0f} sn")
        print("  ilk satırlar: " + " | ".join(transcript.splitlines()[:3])[:200])

        step("Analiz (Gemini, canlı ilerleme)")
        started = time.time()
        result = None
        with client.stream("POST", "/doctor/api/analyze/stream", json={
            "transcript": transcript, "audio_id": job_id, "source": "web",
            "metadata": {"platform": "smoke-test"},
        }) as stream:
            for line in stream.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event["type"] == "progress":
                    print(f"  ilerleme: {event.get('step')} {event.get('status')} "
                          f"%{event.get('percent', '')}", flush=True)
                elif event["type"] == "result":
                    result = event["data"]
                elif event["type"] == "error":
                    raise AssertionError(event)
        assert result and result.get("kayit_id"), result
        kid = result["kayit_id"]
        epikriz = (result.get("doktor") or {}).get("epikriz") or {}
        print(f"  kayıt #{kid}, {time.time() - started:.0f} sn")
        print(f"  şikayet: {str(epikriz.get('sikayet'))[:120]}")

        step("Kaydın veritabanından okunması")
        record = client.get(f"/doctor/api/records/{kid}").json()
        assert record["id"] == kid and record["ses_var"] == 1, record.get("ses_var")
        audio = client.get(f"/doctor/audio/{kid}")
        assert audio.status_code in (200, 206) and len(audio.content) > 10000
        print(f"  rapor ve ses ({len(audio.content)} bayt) okunuyor")

    print("\nSONUÇ: uçtan uca deneme başarılı.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
