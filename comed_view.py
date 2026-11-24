"""Doktor panelindeki epikrizi COMED'e giden veriyle aynı kaynaktan kur.

Analiz iki ayrı rapor üretiyor: ekranda görünen "doktor epikrizi" ve COMED'e
giden COMED taslağı. Bağımsız yazıldıkları için aynı görüşmeden farklı sonuç
çıkabiliyordu (13 Kasım: panelde nabız 128 + taşikardi, COMED'de tansiyon
120/80 + nabız 100). Burada epikrizin klinik alanları COMED alanlarından yeniden
yazılır:

* Kayıt aktarıldıysa COMED'e gerçekten gönderilen paketten,
* aktarılmadıysa gönderilecek paketten (comed_integration.transfer_fields).

COMED'e yazılamayan kalem (ör. ilaç etkileşimi uyarısı) listede kalır, yanına
nedeni yazılır; kayıt yapılabilsin diye yazılan varsayılan değerler işaretlenir.
Veritabanındaki kayıt değişmez; yalnız gösterilen kopya hizalanır.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import comed_alanlar
import comed_integration

VARSAYILAN = "varsayılan değer, görüşmede geçmedi"
YAZILAMADI = "COMED'e yazılamadı"
_UNITS = {"hour": "saat", "day": "gün", "week": "hafta", "month": "ay", "year": "yıl"}
_FAILED = {"atlandı", "hata"}
_PROFILE_KEYS = {
    "kronik": "diseases",
    "ameliyatlar": "operations",
    "ilaclar": "pharmacy_products",
    "alerji": "allergies",
    "aliskanlik": "addictions",
}


def _text(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def _key(value: Any) -> str:
    return _text(value).casefold()


def _effective(record: dict) -> dict | None:
    """COMED'e giden (ya da gidecek) alanlar ve aktarım sonucu."""
    transfer = record.get("comed_transfer") or {}
    bundle = transfer.get("bundle") if isinstance(transfer.get("bundle"), dict) else {}
    requests = bundle.get("requests") or []
    fields = (requests[0] or {}).get("fields") if requests and isinstance(requests[0], dict) else None
    if isinstance(fields, dict) and fields:
        debug = transfer.get("debug") if isinstance(transfer.get("debug"), dict) else {}
        return {
            "kaynak": "aktarım",
            "transfer_id": transfer.get("id"),
            "fields": fields,
            "fallback": list(bundle.get("fallback_fields") or []),
            "missing": list(bundle.get("missing_required") or []),
            "report": debug.get("report") if isinstance(debug.get("report"), dict) else {},
        }
    if not record.get("comed"):
        return None
    normalized = comed_integration.transfer_fields(record)
    return {
        "kaynak": "taslak",
        "transfer_id": None,
        "fields": normalized["fields"],
        "fallback": list(normalized.get("fallback_fields") or []),
        "missing": list(normalized.get("missing_required") or []),
        "report": {},
    }


def _failures(report: dict) -> dict[str, str]:
    """Yazılamayan kalem adı -> neden."""
    out: dict[str, str] = {}
    for item in report.get("items") or []:
        if isinstance(item, dict) and item.get("status") in _FAILED:
            out[_key(item.get("item"))] = _text(item.get("detail")) or "nedeni bildirilmedi"
    return out


def _lookup(table: dict[str, Any], name: Any) -> Any:
    """Rapordaki kalem adı bazen doz da içerir ("Parol 500 mg"): ad başı eşleşmesi."""
    key = _key(name)
    if not key:
        return None
    if key in table:
        return table[key]
    return next((value for k, value in table.items() if k.startswith(key + " ")), None)


def _mark(text: str, failed: dict[str, str], name: Any) -> str:
    reason = _lookup(failed, name)
    return f"{text} — {YAZILAMADI}: {reason}" if reason else text


def _default(text: str, key: str, fallback: list[str]) -> str:
    return f"{text} ({VARSAYILAN})" if key in fallback and text else text


def _named(items: Any) -> list[tuple[str, str]]:
    """(gösterilecek metin, COMED raporundaki kalem adı)."""
    out = []
    for item in items or []:
        if isinstance(item, dict):
            name = _text(item.get("name") or item.get("condition"))
            desc = _text(item.get("description"))
            if name:
                out.append((f"{name} ({desc})" if desc else name, name))
        elif _text(item):
            out.append((_text(item), _text(item)))
    return out


def _onset(value: Any, fallback: list[str]) -> str:
    if not isinstance(value, dict) or not value.get("value") or value.get("unit") not in _UNITS:
        return "belirtilmedi"
    text = f"{value['value']} {_UNITS[value['unit']]}" + (" önce" if value.get("before", True) else "")
    return _default(text, "complaint_start_date", fallback)


def _vitals(vitals: Any, fallback: list[str]) -> str:
    vitals = vitals if isinstance(vitals, dict) else {}
    parts = []
    if vitals.get("pulse") is not None:
        parts.append(_default(f"Nabız {vitals['pulse']}/dk", "vitals.pulse", fallback))
    if vitals.get("pressure_systolic") is not None and vitals.get("pressure_diastolic") is not None:
        parts.append(f"Tansiyon {vitals['pressure_systolic']}/{vitals['pressure_diastolic']} mmHg")
    if vitals.get("temperature_v2") is not None:
        parts.append(f"Ateş {vitals['temperature_v2']} °C")
    if vitals.get("spo2") is not None:
        parts.append(f"SpO2 %{vitals['spo2']}")
    if vitals.get("weight") is not None:
        parts.append(f"Kilo {vitals['weight']} kg")
    if vitals.get("height") is not None:
        parts.append(f"Boy {vitals['height']} cm")
    return ", ".join(parts)


def _drug_line(drug: dict) -> str:
    detail = [_text(drug.get("dose"))]
    if drug.get("frequency_per_day"):
        detail.append(f"günde {drug['frequency_per_day']} kez")
    detail.append(_text(drug.get("reason")))
    detail = [part for part in detail if part]
    return _text(drug.get("name")) + (f" · {' · '.join(detail)}" if detail else "")


def _epicrisis(base: dict, eff: dict) -> dict:
    f, fb = eff["fields"], eff["fallback"]
    failed = _failures(eff["report"])
    e = deepcopy(base) if isinstance(base, dict) else {}

    e["sikayet"] = _default(_text(f.get("patient_complaint")), "patient_complaint", fb) or "belirtilmedi"
    e["baslangic"] = _onset(f.get("complaint_start_date"), fb)
    e["oyku"] = _default(_text(f.get("patient_story")), "patient_story", fb) or "belirtilmedi"

    pain = f.get("pain") if isinstance(f.get("pain"), dict) else {}
    if pain.get("score") is not None:
        e["agriSkoru"] = str(pain["score"])
    elif "pain" in eff["missing"]:
        e["agriSkoru"] = "belirtilmedi (COMED'de doktor girmeli)"
    else:
        e["agriSkoru"] = "belirtilmedi"

    exam = _default(_text(f.get("exam_simple_textarea")), "exam_simple_textarea", fb)
    vitals = _vitals(f.get("vitals"), fb)
    e["fizikMuayene"] = "\n".join(
        part for part in (exam, f"Vital bulgular: {vitals}" if vitals else "") if part
    ) or "belirtilmedi"

    profile = f.get("profile") if isinstance(f.get("profile"), dict) else {}
    e["ozgecmis"] = {
        target: [_mark(text, failed, name) for text, name in _named(profile.get(source))]
        for target, source in _PROFILE_KEYS.items()
    }
    e["soygecmis"] = []
    for item in profile.get("family_history") or []:
        if isinstance(item, dict):
            who, what = _text(item.get("relationship")), _text(item.get("condition"))
            text = f"{who}: {what}" if who and what else (what or who)
            desc = _text(item.get("description"))
            text = f"{text} ({desc})" if desc and text else text
        else:
            text = _text(item)
        if text:
            e["soygecmis"].append(_mark(text, failed, text))

    e["lab"] = [
        _mark(f"istendi: {_text(s.get('name'))}", failed, s.get("name"))
        for s in f.get("requested_services") or [] if isinstance(s, dict) and _text(s.get("name"))
    ]
    e["tedavi"] = [
        _mark(_drug_line(d), failed, d.get("name"))
        for d in f.get("requested_drugs") or [] if isinstance(d, dict) and _text(d.get("name"))
    ]

    diagnoses = [d for d in f.get("diagnoses") or [] if isinstance(d, dict) and _text(d.get("code"))]
    e["icd"] = [{"kod": _text(d.get("code")),
                 "aciklama": _mark(_text(d.get("description")), failed, d.get("code"))}
                for d in diagnoses]
    on = [_text(d.get("description")) for d in diagnoses if d.get("diagnosis_type") != "definitive"]
    kesin = [_text(d.get("description")) for d in diagnoses if d.get("diagnosis_type") == "definitive"]
    e["onTani"] = ", ".join(x for x in on if x) or "belirtilmedi"
    e["kesinTani"] = ", ".join(x for x in kesin if x) or "belirtilmedi"

    plan = _default(_text(f.get("treatment_plan_label")), "treatment_plan_label", fb)
    note = _default(_text(f.get("treatment_note_v2")), "treatment_note_v2", fb)
    e["plan"] = ". ".join(part for part in (plan, note) if part) or "belirtilmedi"

    control = e.get("kontrol") if isinstance(e.get("kontrol"), dict) else {}
    suggested = f.get("is_control_suggested")
    e["kontrol"] = {
        "onerildi": suggested if isinstance(suggested, bool) else None,
        "zaman": control.get("zaman") or "belirtilmedi",
        "not": _text(f.get("control_note")) or "belirtilmedi",
    }
    return e


def _summary(eff: dict) -> dict:
    report = eff["report"]
    pulse = ((eff["fields"].get("vitals") or {}) if isinstance(eff["fields"].get("vitals"), dict) else {}).get("pulse")
    unwritten = [
        {"bolum": _text(i.get("section")), "kalem": _text(i.get("item")),
         "neden": _text(i.get("detail")) or "nedeni bildirilmedi"}
        for i in report.get("items") or [] if isinstance(i, dict) and i.get("status") in _FAILED
    ]
    defaults = [
        comed_integration.FALLBACK_LABELS[k][1].format(pulse=pulse if pulse is not None else "")
        for k in eff["fallback"] if k in comed_integration.FALLBACK_LABELS
    ]
    missing = [comed_integration.MISSING_LABELS[k][0] + ": " + comed_integration.MISSING_LABELS[k][1]
               for k in eff["missing"] if k in comed_integration.MISSING_LABELS]
    return {
        "kaynak": eff["kaynak"],
        "transfer_id": eff["transfer_id"],
        "yazilamayan": unwritten,
        "varsayilan": defaults,
        "eksik": missing,
        "notlar": [_text(n) for n in report.get("notes") or [] if _text(n)],
    }


def align(record: dict | None) -> dict | None:
    """Gösterim için kaydın kopyası: epikriz ve COMED sekmesi COMED verisiyle aynı."""
    if not record:
        return record
    eff = _effective(record)
    if not eff:
        return record
    out = dict(record)
    doctor = deepcopy(record.get("doktor") or {})
    if not isinstance(doctor, dict):
        doctor = {}
    doctor["epikriz"] = _epicrisis(doctor.get("epikriz") or {}, eff)
    out["doktor"] = doctor
    out["comed"] = eff["fields"]
    out["comed_sync"] = _summary(eff)
    out["comed_rows"] = rows(eff)
    return out


# ---------------------------------------------------------------- alan tablosu
_DURUM = {"eklendi": "yazıldı", "oluşturuldu": "yazıldı", "güncellendi": "yazıldı",
          "mevcut": "zaten vardı", "atlandı": "yazılamadı", "hata": "yazılamadı"}


def _value(fields: dict, key: str) -> Any:
    if key == "vitals.pressure":
        vitals = fields.get("vitals") if isinstance(fields.get("vitals"), dict) else {}
        s, d = vitals.get("pressure_systolic"), vitals.get("pressure_diastolic")
        return {"s": s, "d": d} if s is not None and d is not None else None
    node: Any = fields
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def _format(key: str, value: Any) -> str:
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if key == "complaint_start_date":
        return _onset(value, []).replace("belirtilmedi", "")
    if key == "vitals.pressure":
        return f"{value['s']}/{value['d']} mmHg"
    units = {"vitals.pulse": "/dk", "vitals.temperature_v2": " °C", "vitals.spo2": " %",
             "vitals.weight": " kg", "vitals.height": " cm"}
    if key in units:
        return f"{value}{units[key]}"
    if isinstance(value, bool):
        return "Evet" if value else "Hayır"
    if key == "pain" and isinstance(value, dict):
        if not value.get("exists"):
            return "Ağrı yok"
        parts = ["Ağrı var"]
        if value.get("score") is not None:
            parts.append(f"skor {value['score']}")
        if _text(value.get("location")):
            parts.append(_text(value.get("location")))
        return " · ".join(parts)
    if key == "fall_risk" and isinstance(value, dict):
        return "Risk var" if value.get("exists") else "Risk yok"
    if key == "psychological_status" and isinstance(value, dict):
        return ", ".join(_text(x) for x in value.get("states") or [] if _text(x))
    if key == "review_of_system" and isinstance(value, dict):
        return "; ".join(f"{group}: {', '.join(map(str, items))}" for group, items in value.items() if items)
    return _text(value)


def _item_text(key: str, item: Any) -> tuple[str, str]:
    """(gösterilecek değer, rapordaki kalem adı)."""
    if not isinstance(item, dict):
        return _text(item), _text(item)
    if key == "diagnoses":
        code, desc = _text(item.get("code")), _text(item.get("description"))
        kind = "kesin" if item.get("diagnosis_type") == "definitive" else "ön tanı"
        return f"{code} · {desc} ({kind})", code
    if key == "requested_drugs":
        return _drug_line(item), _text(item.get("name"))
    if key == "profile.family_history":
        who, what = _text(item.get("relationship")), _text(item.get("condition"))
        text = f"{who}: {what}" if who and what else (what or who)
        return text, text
    name = _text(item.get("name") or item.get("condition"))
    desc = _text(item.get("description"))
    return (f"{name} ({desc})" if desc else name), name


def _report_index(report: dict) -> dict[str, dict[str, dict]]:
    """Rapordaki bölüm -> kalem adı -> rapor satırı."""
    out: dict[str, dict[str, dict]] = {}
    for item in report.get("items") or []:
        if isinstance(item, dict):
            out.setdefault(_text(item.get("section")), {})[_key(item.get("item"))] = item
    return out


def _status(report_item: dict | None, transferred: bool) -> tuple[str, str]:
    if not transferred:
        return "aktarılmadı", ""
    if not report_item:
        return "rapor yok", "Aktarım raporunda bu kalem yer almıyor."
    status = _DURUM.get(report_item.get("status"), _text(report_item.get("status")))
    return status, _text(report_item.get("detail"))


def rows(eff: dict) -> list[dict]:
    """Görüşmeden çıkan her alan için tablo satırı: değer, kaynak, zorunlu, COMED'de
    nereye (bölüm + API ucu) ve aktarım durumu."""
    fields, fallback, missing = eff["fields"], eff["fallback"], eff["missing"]
    transferred = eff["kaynak"] == "aktarım"
    index = _report_index(eff["report"])
    exam = next(iter(index.get("Muayene", {}).values()), None)
    fall = next(iter(index.get("Düşme riski", {}).values()), None)
    out: list[dict] = []

    for key, label, section, endpoint in comed_alanlar.FORM_ALANLARI:
        text = _format(key, _value(fields, key))
        value = _value(fields, key)
        note = ""
        if key == "review_of_system" and isinstance(value, dict) and value:
            # Grup grup: konuşulan bulgu görüşmeden, konuşulmayan gruplar "Özellik Yok".
            heard = any(str(v).casefold() not in {"özellik yok", "komplikasyon yok"}
                        for items in value.values() for v in (items or []))
            source = "görüşme" if heard else "varsayılan"
            note = "Görüşmede geçmeyen gruplara 'Özellik Yok' yazıldı." if heard else ""
        elif key in fallback:
            source = "varsayılan"
        elif key in missing:
            source = "eksik"
        elif text:
            source = "görüşme"
        else:
            source = "boş"
        if key in missing:
            status = "doktor girmeli"
            detail = ("Görüşmede eksik bilgi var; COMED'de doktor tamamlamalı." if text
                      else "Görüşmede yok; COMED'de doktor tamamlamalı.")
        elif not text:
            status, detail = ("boş bırakıldı", "") if transferred else ("aktarılmadı", "")
        else:
            status, detail = _status(fall if key == "fall_risk" else exam, transferred)
            if status == "yazıldı" and detail.startswith("belge "):
                detail = ""
        if note:
            detail = f"{detail} {note}".strip()
        out.append({"anahtar": key, "bolum": section, "alan": label, "deger": text, "kaynak": source,
                    "zorunlu": key in comed_alanlar.ZORUNLU, "uc": endpoint,
                    "durum": status, "neden": detail})

    for key, label, section, endpoint, report_sections in comed_alanlar.LISTE_ALANLARI:
        items = _value(fields, key) or []
        if not items:
            out.append({"anahtar": key, "bolum": section, "alan": label, "deger": "", "kaynak": "boş",
                        "zorunlu": key in comed_alanlar.ZORUNLU, "uc": endpoint,
                        "durum": "boş bırakıldı" if transferred else "aktarılmadı", "neden": ""})
            continue
        for item in items:
            text, name = _item_text(key, item)
            hit, hit_section = None, ""
            for report_section in report_sections:
                hit = _lookup(index.get(report_section, {}), name)
                if hit:
                    hit_section = report_section
                    break
            item_section, item_endpoint = section, endpoint
            if key == "requested_services":
                guess = hit_section if hit_section in comed_alanlar.ISTEM_UCLARI else (
                    "Hizmet" if isinstance(item, dict) and item.get("screen") == "hizmet" else "")
                if guess:
                    item_section, item_endpoint = comed_alanlar.ISTEM_UCLARI[guess]
                else:
                    item_section, item_endpoint = "Tetkik istemi", "laboratory | radiology/saveOrders"
            if not hit and key.startswith("profile.") and transferred:
                hit = index.get("Özgeçmiş", {}).get(_key("Özgeçmiş listeleri"))
            status, detail = _status(hit, transferred)
            out.append({"anahtar": key, "bolum": item_section, "alan": label, "deger": text,
                        "kaynak": "görüşme", "zorunlu": key in comed_alanlar.ZORUNLU,
                        "uc": item_endpoint, "durum": status, "neden": detail})
    return out
