"""25 Kasım 2026: Yönetim Merkezi düzenlemeleri.

- Doktor/yönetici "Kapat" yalnız pasifleştiriyordu, silme yoktu: çöp kutusu kalıcı siler.
  "Kapat/Aç" adları "Pasifleştir/Aktifleştir" oldu, "COMED'i sıfırla" ne yaptığını söyler.
- Doktor girişi yalnız kurum hesabı (Microsoft Entra): şifre/LDAP seçeneği arayüzden kalktı,
  doktora "Şifre sıfırla" yok (hastane yöneticisinde var).
- Üst menüde yönetici adı rozeti yok; sıra her sayfada aynı (Yönetim Merkezi ilk).
"""
import re
from pathlib import Path

import pytest

import db
from test_v43_istekler import H, _Base

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.real_accounts
class DeleteAccountTests(_Base):
    def test_admin_deletes_a_doctor_but_keeps_records(self):
        hid = self.hospital()
        created = self.doctor(hid, "silinecek@goztepe.test")
        kid = db.kaydet(transkript="x", hasta={}, doktor={}, yonetim={}, comed={}, usage={},
                        owner_user=created["username"])
        response = self.client.delete(f"/admin/api/yonetim/doctors/{created['username']}", headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(db.doctor_account_get(created["username"]))
        self.assertIsNotNone(db.getir(kid))
        self.assertEqual(self.client.delete(f"/admin/api/yonetim/doctors/{created['username']}",
                                            headers=H).status_code, 404)

    def test_admin_deletes_a_manager(self):
        hid = self.hospital()
        db.manager_create("bilgi.islem", "Bilgi İşlem", hid, "x")
        response = self.client.delete("/admin/api/yonetim/managers/bilgi.islem", headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(db.manager_get("bilgi.islem"))

    def test_delete_needs_the_console_header(self):
        hid = self.hospital()
        created = self.doctor(hid, "baslik@goztepe.test")
        self.assertNotEqual(self.client.delete(f"/admin/api/yonetim/doctors/{created['username']}").status_code, 200)
        self.assertIsNotNone(db.doctor_account_get(created["username"]))


def test_console_buttons_say_what_they_do():
    js = (ROOT / "static" / "console.js").read_text(encoding="utf-8")
    for text in ('data-act="d-delete"', 'data-act="m-delete"', "Pasifleştir", "Aktifleştir",
                 "COMED eşleşmesini sıfırla", 'method: "DELETE"'):
        assert text in js
    assert 'data-act="d-reset"' not in js
    assert ">${d.active ? \"Kapat\" : \"Aç\"}<" not in js


def test_only_institution_logins_are_offered_for_doctors():
    """2 Aralık: hastane Microsoft ya da kurumsal LDAP seçer; OneNotes şifresi seçeneği yok."""
    html = (ROOT / "templates" / "console.html").read_text(encoding="utf-8")
    assert '<input type="radio" name="login_mode" value="microsoft" checked>' in html
    assert '<input type="radio" name="login_mode" value="ldap">' in html
    assert 'value="password"' not in html
    assert "OneNotes şifresi (şifreyi biz üretiriz)" not in html


def test_admin_menu_has_no_name_badge_and_a_fixed_order():
    for name in ("admin.html", "extension.html", "console.html"):
        html = (ROOT / "templates" / name).read_text(encoding="utf-8")
        # Yönetici kısmı: üst menü (console.html'de {% else %} sonrası hastane yöneticisinin).
        header = html.split('class="topbar-meta"', 1)[1].split("</header>", 1)[0].split("{% else %}")[0]
        menu = re.findall(r'href="(/admin(?:/yonetim|/eklenti|/logout)?)"', header)
        assert menu == ["/admin/yonetim", "/admin", "/admin/eklenti", "/admin/logout"], (name, menu)
        assert "{{ user }}" not in header, name
        assert '<span class="pill"><i class="bi bi-shield-lock"></i> {{ user }}</span>\n        {% if admin %}' not in html
