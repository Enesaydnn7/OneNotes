"""Admin paneli Asistanı (4 Aralık): sohbetler, akışlı cevap, maliyet, API anahtarı.

Claude'a gerçek istek gitmez; anthropic.AsyncAnthropic yerine taklit konur.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

import asistan
import auth
import config
import db
import main

ROOT = Path(__file__).resolve().parents[1]
H = {"X-OneNotes-Console": "1"}
API = "/admin/api/asistan"
KEY = "sk-ant-api03-" + "x" * 40 + "WXYZ"


class FakeStream:
    def __init__(self, parts, usage, stop_reason="end_turn", fail=None):
        self.parts, self.usage, self.stop_reason, self.fail = parts, usage, stop_reason, fail
        self.current_message_snapshot = SimpleNamespace(usage=usage)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        return self._events()

    async def _events(self):
        yield SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type="thinking"))
        for part in self.parts:
            yield SimpleNamespace(type="text", text=part)
        if self.fail:
            raise self.fail

    async def get_final_message(self):
        return SimpleNamespace(usage=self.usage, stop_reason=self.stop_reason)


class FakeClient:
    calls: list = []
    stream_factory = None
    retrieve_error = None

    def __init__(self, api_key=None, **_):
        self.api_key = api_key
        self.messages = SimpleNamespace(stream=self._stream)
        self.models = SimpleNamespace(retrieve=self._retrieve)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def _stream(self, **kwargs):
        FakeClient.calls.append({"api_key": self.api_key, **kwargs})
        return FakeClient.stream_factory()

    async def _retrieve(self, model):
        if FakeClient.retrieve_error:
            raise FakeClient.retrieve_error
        return SimpleNamespace(id=model)


def usage(inp=120, out=80, read=30000, write=0, write_1h=0):
    return SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=read,
                           cache_creation_input_tokens=write,
                           cache_creation=SimpleNamespace(ephemeral_1h_input_tokens=write_1h,
                                                          ephemeral_5m_input_tokens=write - write_1h))


class AsistanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(db, "DB_PATH", str(Path(self.tmp.name) / "asistan.db"))
        self.db_patch.start()
        db.init()
        self.env_key = patch.object(config, "ANTHROPIC_API_KEY", "")
        self.env_key.start()
        self.fake = patch.object(asistan.anthropic, "AsyncAnthropic", FakeClient)
        self.fake.start()
        FakeClient.calls = []
        FakeClient.retrieve_error = None
        FakeClient.stream_factory = lambda: FakeStream(["Evet, ", "**LDAP** desteklenir."], usage())
        self.admin = TestClient(main.app)
        self.admin.cookies.set(auth.ADMIN_COOKIE, auth.token_uret(auth.ADMIN_USER, "admin"))
        self.anon = TestClient(main.app)

    def tearDown(self):
        self.admin.close()
        self.anon.close()
        self.fake.stop()
        self.env_key.stop()
        self.db_patch.stop()
        self.tmp.cleanup()

    def new_chat(self):
        response = self.admin.post(f"{API}/sohbetler", headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def ask(self, sohbet_id, text="Müşteri LDAP olur mu diyor?"):
        response = self.admin.post(f"{API}/sohbetler/{sohbet_id}/mesaj", headers=H, json={"metin": text})
        return response, [json.loads(line) for line in response.text.splitlines() if line.strip()]

    # ---------------------------------------------------------- erişim
    def test_page_and_api_are_admin_only(self):
        self.assertEqual(self.anon.get("/admin/asistan", follow_redirects=False).status_code, 303)
        self.assertEqual(self.anon.get(f"{API}/durum").status_code, 401)
        self.assertEqual(self.anon.post(f"{API}/sohbetler", headers=H).status_code, 401)
        page = self.admin.get("/admin/asistan")
        self.assertEqual(page.status_code, 200)
        self.assertIn("/static/asistan.js", page.text)
        self.assertIn('class="pill pill-link current" href="/admin/asistan"', page.text)

    def test_doctor_or_manager_session_cannot_use_it(self):
        doctor = TestClient(main.app)
        doctor.cookies.set(auth.COOKIE, auth.token_uret("dr-enes", "doctor"))
        self.assertEqual(doctor.get(f"{API}/durum").status_code, 401)
        self.assertEqual(doctor.get("/admin/asistan", follow_redirects=False).status_code, 303)
        doctor.close()

    def test_bubble_on_admin_pages_only_and_embed_frames_same_site(self):
        for path in ("/admin", "/admin/yonetim", "/admin/eklenti"):
            self.assertIn("/static/asistan_balon.js", self.admin.get(path).text, path)
        hid = self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={"name": "Balon"}).json()["id"]
        self.admin.post(f"/admin/api/yonetim/hospitals/{hid}/managers", headers=H,
                        json={"display_name": "Yönetici", "username": "balon.yonetici", "password": "Gecici-Sifre-123"})
        manager = TestClient(main.app)
        manager.cookies.set(auth.MANAGER_COOKIE, auth.token_uret("balon.yonetici", "manager"))
        page = manager.get("/hastane")
        manager.close()
        if page.status_code == 200 and "<html" in page.text:
            self.assertNotIn("asistan_balon", page.text)
        full = self.admin.get("/admin/asistan")
        self.assertEqual(full.headers["x-frame-options"], "DENY")
        self.assertIn("frame-ancestors 'none'", full.headers["content-security-policy"])
        embed = self.admin.get("/admin/asistan?gomulu=1")
        self.assertEqual(embed.headers["x-frame-options"], "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'", embed.headers["content-security-policy"])
        self.assertIn("as-embed", embed.text)
        self.assertNotIn('class="topbar"', embed.text)
        self.assertEqual(self.anon.get("/admin/asistan?gomulu=1", follow_redirects=False).status_code, 303)

    def test_writes_need_console_header(self):
        self.assertEqual(self.admin.post(f"{API}/sohbetler").status_code, 403)

    def test_admin_pages_link_to_asistan(self):
        for path in ("/admin", "/admin/yonetim", "/admin/eklenti"):
            self.assertIn('href="/admin/asistan"', self.admin.get(path).text, path)

    # ---------------------------------------------------------- sohbet
    def test_without_key_question_is_refused_and_nothing_saved(self):
        sid = self.new_chat()
        response, _ = self.ask(sid)
        self.assertEqual(response.status_code, 409)
        self.assertIn("anahtar", response.json()["detail"])
        self.assertEqual(db.asistan_mesajlar(sid), [])
        self.assertFalse(self.admin.get(f"{API}/durum").json()["anahtar"]["var"])

    def test_streamed_answer_is_saved_with_cost_and_title(self):
        db.setting_set(asistan.KEY_SETTING, KEY)
        sid = self.new_chat()
        response, events = self.ask(sid)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/x-ndjson")
        kinds = [e["t"] for e in events]
        self.assertEqual(kinds[0], "basladi")
        self.assertEqual(kinds[-1], "son")
        self.assertEqual("".join(e["d"] for e in events if e["t"] == "metin"), "Evet, **LDAP** desteklenir.")
        final = events[-1]["mesaj"]
        self.assertEqual(final["metin"], "Evet, **LDAP** desteklenir.")
        self.assertEqual(final["model"], "Claude Opus 5.5")
        expected = (120 * 4 + 80 * 20 + 30000 * 0.20) / 1_000_000
        self.assertAlmostEqual(final["cost_usd"], expected, places=6)
        self.assertEqual(events[-1]["sohbet"]["baslik"], "Müşteri LDAP olur mu diyor?")
        self.assertAlmostEqual(events[-1]["maliyet"]["toplam"]["usd"], expected, places=6)
        # İstek: doğru model, düşünme düzeyi, bilgi bankası 1 saat önbellekte, anahtar paneldeki.
        call = FakeClient.calls[0]
        self.assertEqual(call["api_key"], KEY)
        self.assertEqual(call["model"], "claude-opus-5-5")
        self.assertEqual(call["output_config"], {"effort": config.ASISTAN_EFFORT})
        self.assertEqual(call["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"})
        self.assertIn("<bilgi_bankasi>", call["system"][0]["text"])
        self.assertIn("<sistem_durumu>", call["system"][1]["text"])
        self.assertEqual(call["messages"], [{"role": "user", "content": "Müşteri LDAP olur mu diyor?"}])

    def test_model_can_be_chosen_from_the_allowed_list_only(self):
        db.setting_set(asistan.KEY_SETTING, KEY)
        models = [m["id"] for m in self.admin.get(f"{API}/durum").json()["modeller"]]
        self.assertEqual(models, ["claude-opus-5-5", "claude-sonnet-5-5"])
        sid = self.new_chat()
        response = self.admin.post(f"{API}/sohbetler/{sid}/mesaj", headers=H,
                                   json={"metin": "soru", "model": "claude-sonnet-5-5"})
        final = [json.loads(x) for x in response.text.splitlines()][-1]["mesaj"]
        self.assertEqual(FakeClient.calls[-1]["model"], "claude-sonnet-5-5")
        self.assertEqual(final["model"], "Claude Sonnet 5.5")
        self.assertAlmostEqual(final["cost_usd"], (120 * 2 + 80 * 10 + 30000 * 0.20) / 1_000_000, places=6)
        self.admin.post(f"{API}/sohbetler/{sid}/mesaj", headers=H, json={"metin": "x", "model": "gpt-9"})
        self.assertEqual(FakeClient.calls[-1]["model"], config.ASISTAN_MODEL)

    def test_follow_up_sends_history(self):
        db.setting_set(asistan.KEY_SETTING, KEY)
        sid = self.new_chat()
        self.ask(sid)
        self.ask(sid, "Peki Entra?")
        messages = FakeClient.calls[1]["messages"]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])
        self.assertEqual(messages[-1]["content"], "Peki Entra?")

    def test_api_error_is_shown_and_not_sent_back_to_model(self):
        db.setting_set(asistan.KEY_SETTING, KEY)
        request = SimpleNamespace(method="POST", url="https://api.anthropic.com")
        error = asistan.anthropic.RateLimitError(
            "rate", response=SimpleNamespace(status_code=429, headers={}, request=request), body=None)
        FakeClient.stream_factory = lambda: FakeStream([], None, fail=error)
        sid = self.new_chat()
        _, events = self.ask(sid)
        self.assertIn("hata", [e["t"] for e in events])
        self.assertEqual(events[-1]["mesaj"]["durum"], "hata")
        self.assertIn("sınır", events[-1]["mesaj"]["metin"])
        FakeClient.stream_factory = lambda: FakeStream(["Tamam."], usage())
        self.ask(sid, "Tekrar")
        roles = [m["role"] for m in FakeClient.calls[1]["messages"]]
        self.assertEqual(roles, ["user"])  # iki soru birleşti, hata cevabı gitmedi
        self.assertIn("Tekrar", FakeClient.calls[1]["messages"][0]["content"])

    def test_stop_cuts_the_answer_and_keeps_what_was_written(self):
        db.setting_set(asistan.KEY_SETTING, KEY)
        sid = self.new_chat()

        class StoppedMidway(FakeStream):
            async def _events(self):
                for index, part in enumerate(["Bir ", "iki ", "üç ", "dört"]):
                    if index == 2:
                        asistan._STOPPED.add(sid)  # tarayıcı bu anda "Durdur"a bastı
                    yield SimpleNamespace(type="text", text=part)

            async def get_final_message(self):
                raise AssertionError("durdurulan cevapta son mesaj beklenmez")

        FakeClient.stream_factory = lambda: StoppedMidway([], usage(out=5))
        self.assertEqual(self.admin.post(f"{API}/sohbetler/{sid}/durdur", headers=H).status_code, 200)
        self.assertEqual(self.admin.post(f"{API}/sohbetler/999/durdur", headers=H).status_code, 404)
        _, events = self.ask(sid)
        final = events[-1]["mesaj"]
        self.assertEqual(final["durum"], "yarim")
        self.assertEqual(final["metin"], "Bir iki")
        self.assertGreater(final["cost_usd"], 0)
        self.assertNotIn(sid, asistan._STOPPED)
        # Sonraki soru normal cevaplanır.
        FakeClient.stream_factory = lambda: FakeStream(["Tamam."], usage())
        _, events = self.ask(sid, "devam")
        self.assertEqual(events[-1]["mesaj"]["durum"], "ok")

    def test_api_messages_rules(self):
        rows = [
            {"rol": "assistant", "metin": "artık", "durum": "ok"},
            {"rol": "user", "metin": "a"},
            {"rol": "assistant", "metin": "Hata", "durum": "hata"},
            {"rol": "user", "metin": "b"},
            {"rol": "assistant", "metin": "yarı", "durum": "yarim"},
            {"rol": "user", "metin": "c"},
        ]
        result = asistan.api_messages(rows)
        self.assertEqual([m["role"] for m in result], ["user", "assistant", "user"])
        self.assertEqual(result[0]["content"], "a\n\nb")
        self.assertIn("yarıda", result[1]["content"])

    def test_rename_delete_and_feedback(self):
        db.setting_set(asistan.KEY_SETTING, KEY)
        sid = self.new_chat()
        _, events = self.ask(sid)
        mid = events[-1]["mesaj"]["id"]
        self.assertEqual(self.admin.post(f"{API}/mesajlar/{mid}/geri-bildirim", headers=H,
                                         json={"deger": 1}).status_code, 200)
        self.assertEqual(self.admin.get(f"{API}/sohbetler/{sid}").json()["mesajlar"][-1]["geri_bildirim"], 1)
        renamed = self.admin.patch(f"{API}/sohbetler/{sid}", headers=H, json={"baslik": "LDAP sorusu"})
        self.assertEqual(renamed.json()["baslik"], "LDAP sorusu")
        cost = self.admin.get(f"{API}/durum").json()["maliyet"]["toplam"]["usd"]
        self.assertEqual(self.admin.delete(f"{API}/sohbetler/{sid}", headers=H).status_code, 200)
        self.assertEqual(self.admin.get(f"{API}/sohbetler").json()["sohbetler"], [])
        self.assertEqual(self.admin.get(f"{API}/sohbetler/{sid}").status_code, 404)
        # Silinen sohbetin harcaması toplamda kalır.
        self.assertEqual(self.admin.get(f"{API}/durum").json()["maliyet"]["toplam"]["usd"], cost)

    # ---------------------------------------------------------- anahtar
    def test_key_from_panel_is_checked_saved_and_never_returned(self):
        bad = self.admin.put(f"{API}/anahtar", headers=H, json={"anahtar": "merhaba-bu-bir-anahtar-degil"})
        self.assertEqual(bad.status_code, 400)
        request = SimpleNamespace(method="GET", url="https://api.anthropic.com")
        FakeClient.retrieve_error = asistan.anthropic.AuthenticationError(
            "no", response=SimpleNamespace(status_code=401, headers={}, request=request), body=None)
        rejected = self.admin.put(f"{API}/anahtar", headers=H, json={"anahtar": KEY})
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("geçersiz", rejected.json()["detail"])
        self.assertEqual(db.setting_get(asistan.KEY_SETTING), "")
        FakeClient.retrieve_error = None
        saved = self.admin.put(f"{API}/anahtar", headers=H, json={"anahtar": KEY})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["anahtar"], {"var": True, "kaynak": "panel", "son4": "WXYZ"})
        self.assertEqual(db.setting_get(asistan.KEY_SETTING), KEY)
        for response in (saved, self.admin.get(f"{API}/durum")):
            self.assertNotIn(KEY, response.text)
        self.assertEqual(self.admin.delete(f"{API}/anahtar", headers=H).json()["anahtar"]["var"], False)

    def test_env_key_wins_and_cannot_be_changed_from_panel(self):
        with patch.object(config, "ANTHROPIC_API_KEY", KEY):
            self.assertEqual(self.admin.get(f"{API}/durum").json()["anahtar"]["kaynak"], "env")
            self.assertEqual(self.admin.put(f"{API}/anahtar", headers=H, json={"anahtar": KEY}).status_code, 409)
            self.assertEqual(self.admin.delete(f"{API}/anahtar", headers=H).status_code, 409)

    # ---------------------------------------------------------- bilgi bankası
    def test_knowledge_base_loads_and_has_no_secrets(self):
        text, docs = asistan.bilgi_bankasi()
        self.assertGreaterEqual(len(docs), 5)
        self.assertGreater(len(text.split()), 10000)
        forbidden = [
            r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",          # IP adresi
            r"sk-ant-", r"AIza[0-9A-Za-z_-]{10,}", r"sk-[A-Za-z0-9]{20,}",
            r"(?i)ssh\s+\w+@", r"(?i)\bsudo\b", r"(?i)SESSION_SECRET\s*=", r"(?i)ADMIN_PASS\s*=",
            r"\b[1-9]\d{10}\b",                                  # TC kimlik numarası biçimi
            r"(?i)client[_ ]?secret\s*[:=]",
        ]
        for pattern in forbidden:
            self.assertIsNone(re.search(pattern, text), pattern)

    def test_checkpoint_knowledge_base_is_not_behind_the_latest_release(self):
        """Kontrol noktası (5 Aralık): her yayında CHANGELOG'a kayıt düşülür; bilgi
        bankasının "güncel durum" belgesi o tarihten eski kalırsa bu test düşer."""
        check = asistan.kontrol_noktasi()
        self.assertIsNotNone(check["bilgi_bankasi"], "00_guncel_durum.md başlığında tarih yok")
        self.assertIsNotNone(check["son_kayit_tarihi"], "CHANGELOG'un ilk başlığında tarih yok")
        self.assertFalse(check["geride"],
                         f"Bilgi bankası ({check['bilgi_bankasi']}) son yayından "
                         f"({check['son_kayit']}) eski: asistan_bilgi/00_guncel_durum.md güncellenmeli")

    def test_latest_changes_reach_the_assistant_without_secrets(self):
        entries = asistan.son_degisiklikler()
        self.assertGreaterEqual(len(entries), 3)
        text = asistan.system_blocks()[0]["text"]
        self.assertIn("<son_degisiklikler", text)
        self.assertIn(entries[0]["baslik"], text)
        changes = asistan.degisiklik_metni()
        for pattern in (r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", r"[\w.+-]+@[\w-]+\.[a-z]{2,}", r"sk-ant-"):
            self.assertIsNone(re.search(pattern, changes), pattern)
        self.assertIn("kontrol_noktasi", self.admin.get(f"{API}/durum").json())

    def test_system_summary_lists_hospitals_without_people(self):
        self.admin.post("/admin/api/yonetim/hospitals", headers=H, json={"name": "Deneme Hastanesi"})
        with patch.object(db, "extension_versions", return_value=[
                {"extension_version": "4.5.0"}, {"extension_version": "4.5.0"}, {"extension_version": ""}]):
            summary = asistan.sistem_durumu()
        self.assertIn("4.5.0: 2 doktor", summary)
        self.assertIn("henüz bağlanmadı: 1 doktor", summary)
        self.assertIn("Deneme Hastanesi", summary)
        self.assertIn(config.APP_VERSION, summary)
        self.assertNotIn("@", summary)
