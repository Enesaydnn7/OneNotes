"""COMED istem eşleştirmesini gerçek katalog kopyasıyla ölç.

    python scripts/katalog_olcum.py            # özet
    python scripts/katalog_olcum.py --ayrinti  # her vaka

Katalog: docs/comed_katalog/*.csv (dev.comed, 3 Aralık 2026). Vakalar:
docs/comed_katalog/eslestirme/vakalar.json. COMED araması burada taklit edilir
(ad içinde geçen, Türkçe duyarsız; ilk 50/100 sonuç) ve aktarımın kullandığı
comed_api.match_by_name / choose_drug aynen çağrılır. Sunucuya, COMED'e gitmez.
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import comed_api  # noqa: E402

KATALOG = ROOT / "docs" / "comed_katalog"


def _csv(name):
    with open(KATALOG / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def katalog():
    lab = [{"name": r["Adı"], "code": r["Kod"]} for r in _csv("tetkik_laboratuvar.csv")]
    rad = [{"name": r["Adı"], "code": r["Kod"]} for r in _csv("tetkik_radyoloji.csv")]
    hizmet = [{"name": r["Adı"], "procedureName": r["İşlem adı"], "code": r["Kod"]} for r in _csv("hizmet.csv")]
    ilac = [{"title": r["Ürün adı"], "title2": r["Etken madde"]} for r in _csv("ilac.csv") if r["Temel ilaç"] == "Evet"]
    return {"lab": sorted(lab, key=lambda r: r["name"].lower()), "rad": sorted(rad, key=lambda r: r["name"].lower()),
            "hizmet": hizmet, "ilac": sorted(ilac, key=lambda r: r["title"].lower())}


def comed_ara(rows, term, keys, take):
    """COMED arama kutusunun taklidi: aranan metin adın içinde geçiyorsa."""
    t = comed_api.fold(term)
    return [r for r in rows if any(t in comed_api.fold(r.get(k)) for k in keys)][:take]


def simdiki(vaka, kat):
    """Bugünkü aktarım (comed_api.plan_next) ne seçerdi: (ad | None, neden)."""
    ad = vaka["ad"]
    if vaka["tur"] == "ilac":
        words = comed_api._words(ad)
        bulunan = comed_ara(kat["ilac"], words[0] if words else ad, ("title", "title2"), 100)
        urun, neden = comed_api.choose_drug(ad, vaka.get("doz"), bulunan)
        return (urun or {}).get("title"), neden
    if vaka["tur"] == "hizmet":
        bulunan = comed_ara(kat["hizmet"], comed_api.search_term(ad), ("name", "procedureName"), 50)
        item, neden = comed_api.match_by_name(ad, bulunan, ("name", "procedureName"))
        return (item or {}).get("name"), neden
    term = comed_api.search_term(ad)
    rad, _ = comed_api.match_by_name(ad, comed_ara(kat["rad"], term, ("name",), 50))
    lab, neden = comed_api.match_by_name(ad, comed_ara(kat["lab"], term, ("name",), 50))
    if not rad and not lab and comed_api.lab_alias(ad):
        alias = comed_api.lab_alias(ad)
        lab, _ = comed_api.match_by_name(alias, comed_ara(kat["lab"], comed_api.search_term(alias), ("name",), 50))
    secilen = rad or lab
    return (secilen or {}).get("name"), (neden if not secilen else "eşleşti")


def sinifla(vaka, secilen):
    if vaka["beklenen"] == "SOR":
        return "dogru_sordu" if secilen is None else "yanlis_ekledi"
    if secilen is None:
        return "kacirdi"
    return "dogru_ekledi" if secilen in vaka["beklenen"] else "yanlis_ekledi"


ETIKET = {"dogru_ekledi": "doğru ekledi", "dogru_sordu": "doğru: eklemedi, sordu",
          "kacirdi": "kaçırdı (eklemedi)", "yanlis_ekledi": "YANLIŞ EKLEDİ"}


def olc(secici, ayrinti=False):
    kat = katalog()
    vakalar = json.loads((KATALOG / "eslestirme" / "vakalar.json").read_text(encoding="utf-8"))["vakalar"]
    sonuc = []
    for v in vakalar:
        secilen, neden = secici(v, kat)
        sonuc.append((v, secilen, neden, sinifla(v, secilen)))
    if ayrinti:
        for v, secilen, neden, s in sonuc:
            doz = f" {v['doz']}" if v.get("doz") else ""
            print(f"{ETIKET[s]:24} | {v['tur']:6} | {v['ad']}{doz} -> {secilen or '-'}  ({neden})")
    toplam = Counter(s for *_, s in sonuc)
    print(f"\n{len(sonuc)} vaka:", ", ".join(f"{ETIKET[k]} {toplam[k]}" for k in ETIKET))
    for kat_adi in ("temiz", "gunluk", "stt", "tuzak"):
        c = Counter(s for v, *_, s in sonuc if v["kategori"] == kat_adi)
        print(f"  {kat_adi:7}", ", ".join(f"{ETIKET[k]} {c[k]}" for k in ETIKET if c[k]))
    return sonuc


if __name__ == "__main__" and "--aday" not in sys.argv:
    olc(simdiki, "--ayrinti" in sys.argv)


# ------------------------------------------------- öneri: aday bulma denemesi ---
# Yalnız ölçüm içindir (rapidfuzz geliştirme makinesinde). Amaç: doğru kalem ilk
# K aday içinde mi? İçindeyse yapay zekâ bu kısa listeden seçebilir.
ESANLAM = {
    "tam kan sayimi": "hemogram", "kan sayimi": "hemogram", "tiroid stimulan hormon": "tsh",
    "st4": "serbest t4", "ft4": "serbest t4", "sedim": "sedimantasyon", "hba1c": "hb a1c",
    "hemoglobin a1c": "hb a1c", "aclik kan sekeri": "glukoz aclik", "tam idrar tetkiki": "idrar tetkiki",
    "tit": "idrar tetkiki", "b12": "vitamin b12", "d vitamini": "vitamin d", "ldl": "ldl kolesterol",
    "total kolesterol": "kolesterol total", "pt inr": "protrombin zamani", "psa": "psa total",
    "ultrasonu": "us", "ultrason": "us", "usg": "us", "batin": "abdomen", "tum batin": "tum abdomen",
    "filmi": "grafisi", "film": "grafi", "beyin mr": "mr beyin", "lomber mr": "mr lomber vertebra",
    "iki yonlu": "iki yon", "pa": "p.a.", "ekg": "elektrokardiyogram", "elektrokardiyografi": "elektrokardiyogram",
    "eko": "ekokardiyografi", "nebul": "nebulazator", "nebulu": "nebules",
}


def _genislet(ad):
    q = comed_api.fold(ad)
    out = {q}
    for k, v in ESANLAM.items():
        if f" {k} " in f" {q} ":
            out.add(f" {q} ".replace(f" {k} ", f" {v} ").strip())
    return out


def aday_bul(vaka, kat, k=10):
    from rapidfuzz import fuzz
    sorgular = _genislet(vaka["ad"])
    if vaka["tur"] == "ilac":
        havuz = [{"name": r["Ürün adı"]} for r in _csv("ilac.csv")]
        marka = comed_api._words(vaka["ad"])[0]
        ek = " ".join(comed_api._words(vaka["ad"])[1:] + comed_api._words(vaka.get("doz") or ""))
        def puan(r):
            w = comed_api._words(r["name"])
            if not w:
                return 0
            p = fuzz.ratio(marka, w[0])
            return p * 0.7 + (fuzz.token_set_ratio(ek, comed_api.fold(r["name"])) if ek else 50) * 0.3
    else:
        havuz = kat["hizmet"] if vaka["tur"] == "hizmet" else kat["lab"] + kat["rad"]
        def puan(r):
            ad = comed_api.fold(r["name"])
            return max(max(fuzz.token_set_ratio(q, ad), fuzz.WRatio(q, ad) * 0.95) for q in sorgular)
    sirali = sorted(havuz, key=puan, reverse=True)[:k]
    return [(r["name"], round(puan(r), 1)) for r in sirali]


def aday_olc(k=10, ayrinti=False):
    kat = katalog()
    vakalar = json.loads((KATALOG / "eslestirme" / "vakalar.json").read_text(encoding="utf-8"))["vakalar"]
    icinde = 0
    for v in vakalar:
        adaylar = aday_bul(v, kat, k)
        hedef = v["aday"] if v["beklenen"] == "SOR" else v["beklenen"]
        var = any(a in hedef for a, _ in adaylar)
        icinde += var
        if ayrinti or not var:
            sira = next((i + 1 for i, (a, _) in enumerate(adaylar) if a in hedef), None)
            print(f"{'VAR ' + str(sira) if var else 'YOK':6} | {v['ad']} {v.get('doz') or ''} -> " +
                  " | ".join(f"{a} ({p})" for a, p in adaylar[:4]))
    print(f"\nDoğru kalem ilk {k} aday içinde: {icinde}/{len(vakalar)}")


if __name__ == "__main__" and "--aday" in sys.argv:
    aday_olc(10, "--ayrinti" in sys.argv)
