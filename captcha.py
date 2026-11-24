# -*- coding: utf-8 -*-
"""
Giriş ekranlarında robot doğrulaması: Google reCAPTCHA v2 ("Ben robot değilim")
ya da Cloudflare Turnstile.

Sunucu .env'inde CAPTCHA_PROVIDER + CAPTCHA_SITE_KEY + CAPTCHA_SECRET_KEY
girilince yönetici, hastane yöneticisi ve doktor (şifreli) giriş formlarında
kutu görünür ve sunucu her girişte doğrular. Anahtarlar yoksa kapalıdır; giriş
eskisi gibi çalışır. Microsoft kurum girişi kendi korumasını kullanır.

Doğrulama servisine ulaşılamazsa giriş reddedilir (kapalı başarısızlık): kutu
gösterilen bir formda doğrulamayı atlamak, robotlara açık kapı bırakmak olur.
"""
import logging

import httpx

import config

logger = logging.getLogger("onenotes.captcha")

PROVIDERS = {
    "recaptcha": {
        "script": "https://www.google.com/recaptcha/api.js",
        "verify": "https://www.google.com/recaptcha/api/siteverify",
        "field": "g-recaptcha-response",
        "widget_class": "g-recaptcha",
        # CSP: betik ve çerçeve bu adreslerden gelir.
        "script_src": ("https://www.google.com/recaptcha/", "https://www.gstatic.com/recaptcha/"),
        "frame_src": ("https://www.google.com/recaptcha/", "https://recaptcha.google.com/recaptcha/"),
    },
    "turnstile": {
        "script": "https://challenges.cloudflare.com/turnstile/v0/api.js",
        "verify": "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        "field": "cf-turnstile-response",
        "widget_class": "cf-turnstile",
        "script_src": ("https://challenges.cloudflare.com",),
        "frame_src": ("https://challenges.cloudflare.com",),
    },
}

MESSAGE = "Robot doğrulaması tamamlanmadı. Kutuyu işaretleyip tekrar deneyin."


def _provider() -> dict | None:
    if not (config.CAPTCHA_SITE_KEY and config.CAPTCHA_SECRET_KEY):
        return None
    return PROVIDERS.get(config.CAPTCHA_PROVIDER)


def etkin() -> bool:
    return _provider() is not None


def sablon() -> dict | None:
    """Giriş şablonlarına: kutuyu çizmek için gerekenler (kapalıysa None)."""
    provider = _provider()
    if not provider:
        return None
    return {"script": provider["script"], "widget_class": provider["widget_class"],
            "site_key": config.CAPTCHA_SITE_KEY}


def csp_kaynaklari() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(script-src, frame-src) için eklenecek adresler."""
    provider = _provider()
    if not provider:
        return (), ()
    return provider["script_src"], provider["frame_src"]


def form_yaniti(form) -> str:
    """Gönderilen formdaki doğrulama yanıtı."""
    provider = _provider()
    if not provider:
        return ""
    return str(form.get(provider["field"]) or "")


def dogrula(token: str, ip: str | None = None) -> bool:
    """Kapalıysa her zaman True; açıksa servis "başarılı" demeli."""
    provider = _provider()
    if not provider:
        return True
    if not token:
        return False
    data = {"secret": config.CAPTCHA_SECRET_KEY, "response": token}
    if ip:
        data["remoteip"] = ip
    try:
        response = httpx.post(provider["verify"], data=data, timeout=8)
        return bool(response.json().get("success"))
    except Exception:  # noqa: BLE001 - servis yanıt vermedi: giriş reddedilir
        logger.exception("Robot doğrulaması yapılamadı")
        return False
