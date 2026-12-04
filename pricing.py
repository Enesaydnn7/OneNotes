# -*- coding: utf-8 -*-
"""Kullanılan API modellerinin 1M token başına tahmini USD maliyeti."""
IN_TEXT = 0.30    # metin/görsel/video giriş
OUT = 2.50        # çıkış (düşünme jetonları dahil)
OPENAI_STT_IN_AUDIO = 2.50
OPENAI_STT_OUT = 10.00
OPENAI_GPT_TRANSCRIBE_PER_MINUTE = 0.0045
ELEVENLABS_SCRIBE_PER_HOUR = 0.22
ELEVENLABS_KEYTERMS_PER_HOUR = 0.05

# Admin paneli Asistanı (Claude), 1M token başına USD: giriş, çıkış, önbellekten
# okuma; önbelleğe yazma 5 dk için girişin 1,25 katı, 1 saat için 2 katı.
CLAUDE_PRICES = {
    "claude-opus-5-5": {"in": 4.00, "out": 20.00, "cache_read": 0.20},
    "claude-sonnet-5-5": {"in": 2.00, "out": 10.00, "cache_read": 0.20},
}
CLAUDE_DEFAULT = "claude-opus-5-5"

_M = 1_000_000


def text_cost(inp: int, out: int) -> float:
    return (inp / _M) * IN_TEXT + (out / _M) * OUT


def claude_cost(model: str, inp: int, out: int, cache_read: int = 0,
                cache_write_5m: int = 0, cache_write_1h: int = 0) -> float:
    price = CLAUDE_PRICES.get(model) or CLAUDE_PRICES[CLAUDE_DEFAULT]
    return (inp * price["in"] + out * price["out"] + cache_read * price["cache_read"]
            + cache_write_5m * price["in"] * 1.25 + cache_write_1h * price["in"] * 2) / _M


def openai_stt_cost(inp: int, out: int) -> float:
    return (inp / _M) * OPENAI_STT_IN_AUDIO + (out / _M) * OPENAI_STT_OUT


def openai_gpt_transcribe_cost(seconds: float) -> float:
    return (seconds / 60) * OPENAI_GPT_TRANSCRIBE_PER_MINUTE


def elevenlabs_scribe_cost(seconds: float, *, keyterms_enabled: bool = True) -> float:
    hourly = ELEVENLABS_SCRIBE_PER_HOUR
    if keyterms_enabled:
        hourly += ELEVENLABS_KEYTERMS_PER_HOUR
    return (seconds / 3600) * hourly
