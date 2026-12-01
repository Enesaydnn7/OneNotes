"""Ortak test düzeni.

1. Testler geliştirme veritabanını (kayitlar.db) bozmasın: oturum başına geçici
   bir SQLite dosyası kullanılır.
2. Doktor jetonları artık veritabanındaki hesapla doğrulanıyor. Hesap sistemiyle
   ilgisi olmayan eski testler "dr-enes" gibi uydurma doktor adlarıyla jeton
   üretiyor; bu adlar burada etkin test hesabı sayılır. Gerçek hesap davranışını
   ölçen testler ``real_accounts`` işaretiyle bu kolaylığı kapatır.
"""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="onenotes-test-")
os.environ.setdefault("DB_PATH", os.path.join(_TMP, "test.db"))
# Test istemcisi http üzerinden konuşur; Secure çerezler geri gönderilmezdi.
os.environ.setdefault("COOKIE_SECURE", "false")
# Hasta girişi akışı testlerde sabit test koduyla sınanır (canlıda varsayılan kapalı).
os.environ.setdefault("PATIENT_TEST_OTP_ENABLED", "true")
# Giriş ekranı alan adını Microsoft'a sormasın (ağ yok, testler kendi taklidini kurar).
os.environ.setdefault("SSO_DOMAIN_PROBE", "false")
# Eski testler doktor/yöneticiye şifreyle girer; canlıda şifreli giriş kapalı
# (config.PASSWORD_LOGIN). Kapalı hâli tests/test_v5_giris_kaydi.py ölçer.
os.environ.setdefault("PASSWORD_LOGIN", "true")

import pytest  # noqa: E402

TEST_DOCTORS = {
    "dr-enes": "Dr. Enes",
    "dr": "Dr. Test",
    "doctor": "Doktor",
    "dr-panel": "Dr. Panel",
    "baska-doktor": "Dr. Başka",
    "Kullanici.kayadr;Kullanici.aydin1|tracer": "Prof. Dr. Personel Kaya",
}


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "real_accounts: test yalnız veritabanındaki gerçek hesapları kullanır"
    )


@pytest.fixture(autouse=True)
def _test_admin_password(request, monkeypatch):
    """Eski testler yöneticiye admin/admin ile girer. Canlıda (PostgreSQL) bu
    şifre reddedilir; PostgreSQL'de koşan test paketi de bundan etkilenmesin.
    Kuralın kendisini ölçen testler real_accounts işaretiyle onu açık tutar."""
    if request.node.get_closest_marker("real_accounts"):
        return
    import auth

    monkeypatch.setattr(auth, "WEAK_ADMIN_PASSWORDS", {""})


@pytest.fixture(autouse=True)
def _known_test_doctors(request, monkeypatch):
    if request.node.get_closest_marker("real_accounts"):
        return
    import db

    original = db.doctor_account_get

    def lookup(username, with_hash=False):
        try:
            found = original(username, with_hash=with_hash)
        except Exception:  # noqa: BLE001 - geçici DB'de tablo olmayabilir
            found = None
        if found or username not in TEST_DOCTORS:
            return found
        return {
            "id": 0, "username": username, "display_name": TEST_DOCTORS[username],
            "hospital_id": None, "active": True, "hospital_active": True,
            "comed_user_id": None, "tokens_valid_after": 0, "license_until": None,
            "monthly_quota": 0, "seat_limit": 0, "hospital_name": "",
            "comed_web_base": "", "comed_api_base": "",
        }

    monkeypatch.setattr(db, "doctor_account_get", lookup)
