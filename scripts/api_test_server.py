"""Yayındaki sunucuya karşı kapsamlı API denemesi (gerçek OpenAI/Gemini çağrıları).

Gerçek hasta verisi kullanmaz: repodaki demo ses kayıtları ve uydurma bir test
hastası (TEST-ONENOTES) kullanılır. COMED'e hiçbir istek gitmez.
    docker run --rm --network host -v $PWD:/src:ro -w /src onenotes-app \
        python scripts/api_test_server.py https://comed.onenotes.ai
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://comed.onenotes.ai").rstrip("/")
DOCTOR = "Kullanici.kayadr;Kullanici.aydin1|tracer"
DOCTOR_PASSWORD = "1"
LONG_AUDIO = "demo_records/comed_tam_test_kayit_4_2026-11-05.m4a"
SHORT_AUDIO = "demo_records/bacak_agrisi_demo_kayit_2_2026-09-09.m4a"
TEST_VISIT = "990000001"
TEST_PATIENT_NO = "99000001"
TEST_BIRTH = "1980-01-01"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  [{'OK' if ok else 'HATA'}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return bool(ok)


def section(title: str):
    print(f"\n== {title}", flush=True)


def client(token: str | None = None) -> httpx.Client:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.Client(base_url=BASE, timeout=600, headers=headers, follow_redirects=True)


def transcribe(c: httpx.Client, path: str, prefix: str = "/api/v1/mobile") -> tuple[str, str, float]:
    started = time.time()
    with open(path, "rb") as f:
        mime = "audio/mp4" if path.endswith(".m4a") else "audio/webm"
        r = c.post(f"{prefix}/transcriptions", files={"file": (os.path.basename(path), f, mime)})
    if r.status_code not in (200, 202):
        raise AssertionError(f"yükleme {r.status_code}: {r.text[:200]}")
    job = r.json()
    while job["status"] not in {"completed", "failed"}:
        time.sleep(3)
        job = c.get(f"{prefix}/transcriptions/{job['job_id']}").json()
    if job["status"] != "completed":
        raise AssertionError(f"STT başarısız: {job.get('error')}")
    return job["job_id"], job["transcript"], time.time() - started


def analyze(c: httpx.Client, transcript: str, audio_id: str | None,
            metadata: dict, prefix: str = "/api/v1/mobile") -> tuple[dict, list[float], float]:
    started = time.time()
    progress_times, result = [], None
    with c.stream("POST", f"{prefix}/analyze/stream", json={
        "transcript": transcript, "audio_id": audio_id, "metadata": metadata,
        "client_version": "api-test",
    }) as stream:
        if stream.status_code != 200:
            raise AssertionError(f"analiz {stream.status_code}")
        for line in stream.iter_lines():
            if not line:
                continue
            event = json.loads(line)
            if event["type"] == "progress":
                progress_times.append(time.time() - started)
            elif event["type"] == "result":
                result = event["data"]
            elif event["type"] == "error":
                raise AssertionError(f"analiz hatası: {event}")
    if not result or not result.get("kayit_id"):
        raise AssertionError("analiz sonucu kayıt numarası yok")
    return result, progress_times, time.time() - started


def main() -> int:
    print(f"Hedef: {BASE}")

    section("1. Genel sayfalar ve güvenlik")
    with client() as c:
        h = c.get("/health").json()
        check("health", h.get("status") == "ok", h.get("version"))
        check("OpenAI anahtarı tanımlı", h.get("openai_stt_configured") is True)
        for path in ("/doctor/login", "/admin/login", "/gizlilik", "/api/v1/mobile/health"):
            check(f"{path} açılıyor", c.get(path).status_code == 200)
        check("girişsiz kayıt listesi reddediliyor", c.get("/api/v1/mobile/records").status_code == 401)
        check("girişsiz doktor paneli girişe yönleniyor", "/doctor/login" in str(c.get("/doctor").url))
        bad = c.post("/api/v1/mobile/auth/login", json={"username": DOCTOR, "password": "yanlis"})
        check("yanlış şifre reddediliyor", bad.status_code == 401)
        bogus = httpx.get(f"{BASE}/api/v1/mobile/records", headers={"Authorization": "Bearer sahte"}, timeout=30)
        check("sahte token reddediliyor", bogus.status_code == 401)
    if BASE.startswith("https://"):
        plain = httpx.get(BASE.replace("https://", "http://") + "/health", follow_redirects=False, timeout=30)
        check("http -> https yönlendirmesi", plain.status_code == 301 and plain.headers.get("location", "").startswith("https://"))

    section("2. Mobil doktor girişi")
    with client() as c:
        r = c.post("/api/v1/mobile/auth/login", json={
            "username": DOCTOR, "password": DOCTOR_PASSWORD, "requested_role": "doctor"})
        check("doktor girişi", r.status_code == 200)
        token = r.json()["access_token"]
    doc = client(token)
    s = doc.get("/api/v1/mobile/auth/session").json()
    check("oturum doğrulama", s.get("valid") and s["user"]["role"] == "doctor", s["user"].get("display_name"))

    section("3. COMED iş listesi (test hastası, COMED'e istek yok)")
    r = doc.post("/api/v1/mobile/comed/worklist/sync", json={"items": [{
        "visit_id": TEST_VISIT, "clinical_card_id": "", "patient_name": "TEST ONENOTES",
        "patient_no": TEST_PATIENT_NO, "protocol_no": f"V-{TEST_VISIT}",
        "department": "TEST", "doctor_name": "Test", "birth_date": TEST_BIRTH,
    }], "replace": False})
    check("iş listesi eşitleme", r.status_code == 200, f"{r.json().get('synced')} hasta")
    wl = doc.get("/api/v1/mobile/comed/worklist").json()["items"]
    item = next((i for i in wl if i["visit_id"] == TEST_VISIT), None)
    check("iş listesinde test hastası", item is not None)
    check("kart adresi üretildi", bool(item and item.get("clinical_card_url")))
    patient_payload = {k: item.get(k) for k in (
        "visit_id", "clinical_card_id", "patient_id", "patient_name", "patient_no",
        "protocol_no", "department", "doctor_name", "clinical_card_url")} if item else {}

    section("4. Uzun kayıt (2 dk 51 sn): ses -> metin -> analiz")
    job_id, transcript, stt_time = transcribe(doc, LONG_AUDIO)
    check("ses yazıya çevrildi", len(transcript) > 1000, f"{len(transcript)} karakter, {stt_time:.0f} sn")
    again = None
    with open(LONG_AUDIO, "rb") as f:
        again = doc.post("/api/v1/mobile/transcriptions", files={"file": ("tekrar.m4a", f, "audio/mp4")})
    check("aynı ses tekrar gönderilince yeniden ücretlendirilmiyor",
          again.status_code == 200 and again.json().get("job_id") == job_id)
    result, ticks, an_time = analyze(doc, transcript, job_id, {
        "platform": "api-test", "comed_patient": patient_payload})
    kid = result["kayit_id"]
    check("analiz tamamlandı", True, f"kayıt #{kid}, {an_time:.0f} sn")
    check("ilerleme canlı geliyor (nginx biriktirmiyor)",
          len(ticks) >= 3 and ticks[-1] - ticks[0] > 2, f"{len(ticks)} adım")
    ep = (result.get("doktor") or {}).get("epikriz") or {}
    check("epikriz dolu", bool(ep.get("sikayet")), str(ep.get("sikayet"))[:80])
    check("COMED taslağı üretildi", bool(result.get("comed")))

    section("5. Kayıtların geri okunması (PostgreSQL)")
    lst = doc.get("/api/v1/mobile/records").json()
    check("kayıt listesinde", any(r["id"] == kid for r in lst["records"]), f"{len(lst['records'])} kayıt")
    rec = doc.get(f"/api/v1/mobile/records/{kid}").json()
    check("kayıt detayı", rec.get("id") == kid and rec.get("ses_var") == 1)
    check("hasta bağlantısı kaydedildi",
          (rec.get("metadata") or {}).get("comed_patient", {}).get("visit_id") == TEST_VISIT)
    pdf = doc.post("/api/v1/mobile/pdf/epikriz", json={"data": rec.get("doktor") or {}})
    check("epikriz PDF", pdf.status_code == 200 and pdf.content[:4] == b"%PDF", f"{len(pdf.content)} bayt")

    section("6. COMED aktarım kuyruğu (yalnız sunucu tarafı)")
    t = doc.post("/api/v1/mobile/comed/transfers", json={"record_id": kid, "patient": patient_payload})
    check("aktarım oluşturuldu", t.status_code == 200, t.text[:120] if t.status_code != 200 else "")
    tid = t.json().get("id") if t.status_code == 200 else None
    pend = doc.get("/api/v1/mobile/comed/bridge/transfers", params={"visit_id": TEST_VISIT}).json()["items"]
    check("eklenti kuyruğunda görünüyor", any(p["id"] == tid for p in pend))
    up = doc.post(f"/api/v1/mobile/comed/bridge/transfers/{tid}/status",
                  json={"status": "completed", "debug": {"api_test": True}})
    check("aktarım durumu güncellendi", up.status_code == 200 and up.json().get("status") == "completed")
    log = doc.post("/api/v1/mobile/comed/request-log", json={"events": [{
        "method": "POST", "url": "https://goztepetestapi.comed.mlpcare.com/tr-tr/api/json/test?token=gizli&x=1",
        "status": 200, "duration_ms": 12, "request_body": {"a": 1}, "response_body": {"ok": True},
    }]})
    check("istek günlüğü kaydı", log.status_code == 200 and log.json().get("accepted") == 1)
    logs = doc.get("/api/v1/mobile/comed/request-log", params={"path_contains": "TEST"}).json()["items"]
    check("istek günlüğü arama (büyük/küçük harf)", any("token=" not in i["url"] for i in logs) and logs)

    section("7. Hasta girişi ve yetki ayrımı")
    with client() as c:
        st = c.post("/api/v1/mobile/auth/patient/otp/start",
                    json={"tckn": TEST_PATIENT_NO, "birth_date": TEST_BIRTH})
        check("hasta SMS doğrulaması başladı (test modu)", st.status_code == 200, st.text[:100] if st.status_code != 200 else "")
        if st.status_code == 200:
            vr = c.post("/api/v1/mobile/auth/patient/otp/verify",
                        json={"challenge_id": st.json()["challenge_id"], "code": "000000"})
            check("hasta girişi", vr.status_code == 200)
            pat = client(vr.json()["access_token"])
            check("hasta doktorun kaydını göremiyor", pat.get(f"/api/v1/mobile/records/{kid}").status_code == 404)
            check("hasta iş listesi eşitleyemiyor",
                  pat.post("/api/v1/mobile/comed/worklist/sync", json={"items": []}).status_code in (401, 403))
            pat.close()

    section("8. Doktor web paneli (çerezli giriş)")
    with client() as web:
        web.post("/doctor/login", data={"user": DOCTOR, "password": DOCTOR_PASSWORD})
        ov = web.get("/doctor/api/overview")
        check("doktor paneli verisi", ov.status_code == 200)
        wjob, wtext, wstt = transcribe(web, SHORT_AUDIO, prefix="/doctor/api")
        wres, _, wan = analyze(web, wtext, wjob, {"platform": "web"}, prefix="/doctor/api")
        check("panelden kayıt + analiz", bool(wres.get("kayit_id")), f"#{wres['kayit_id']}, {wstt:.0f}+{wan:.0f} sn")
        audio = web.get(f"/doctor/audio/{wres['kayit_id']}", headers={"Range": "bytes=0-1023"})
        check("ses parça parça çalınabiliyor (Range)", audio.status_code == 206)

    section("9. Aynı anda 3 analiz (yük)")
    def one(i):
        with client(token) as c:
            r, _, sec = analyze(c, transcript, None, {"platform": f"api-test-paralel-{i}"})
            return r["kayit_id"], sec
    started = time.time()
    with ThreadPoolExecutor(max_workers=3) as pool:
        outs = list(pool.map(one, range(3)))
    check("3 paralel analiz", len(outs) == 3,
          f"toplam {time.time() - started:.0f} sn; tek tek " + ", ".join(f"{s:.0f}" for _, s in outs))

    section("10. Sınırlar ve hatalı dosya")
    big = os.urandom(49 * 1024 * 1024)
    r = doc.post("/api/v1/mobile/transcriptions", files={"file": ("buyuk.m4a", big, "audio/mp4")})
    check("49 MB dosya nginx'ten geçip uygulamada reddediliyor", r.status_code == 413, str(r.status_code))
    r = doc.post("/api/v1/mobile/transcriptions", files={"file": ("bozuk.m4a", os.urandom(200_000), "audio/mp4")})
    jid = r.json().get("job_id")
    for _ in range(40):
        j = doc.get(f"/api/v1/mobile/transcriptions/{jid}").json()
        if j["status"] in {"completed", "failed"}:
            break
        time.sleep(3)
    check("bozuk ses düzgün hata veriyor (çökmüyor)", j["status"] == "failed", str(j.get("error"))[:80])
    check("sunucu hâlâ ayakta", httpx.get(f"{BASE}/health", timeout=30).status_code == 200)
    doc.close()

    failed = [n for n, ok, _ in results if not ok]
    print(f"\nSONUÇ: {len(results) - len(failed)}/{len(results)} kontrol geçti.")
    for n in failed:
        print(f"  HATA: {n}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
