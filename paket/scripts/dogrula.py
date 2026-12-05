#!/usr/bin/env python3
"""90 altin cevabin bbes katmanli dogrulamasi.

Katmanlar:
  1 Syntax     her dosya kendi bicimin resmi ayristiricisiyle (TONL/TOON --strict) okunur
  2 Semantic   cozulen veri, JSON altin cevapla TIP DAHIL birebir ayni
  3 Sema       JSON Schema Draft 2020-12 (tarih bicimi, aralik, dizi uzunlugu)
  4 Girdi      altin cevap, girdi metninden BAGIMSIZ regex ile cikarilan degerlerle ayni
  5 Kanonik    TONL ve TOON dosyalari resmi encoder ciktisiyla ayni

Kullanim: python3 scripts/dogrula.py [--kok .] [--json rapor.json]
Cikis kodu: 0 = hepsi gecti, 1 = en az bir hata.
"""
import argparse
import glob
import json
import os
import re
import sys

from jsonschema import Draft202012Validator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak


# ── Katman 4: girdiden bagimsiz cikarim ─────────────────────────────────────
def cikar_t1(girdi):
    kayitlar = []
    for satir in girdi.strip().split("\n"):
        m = re.match(r"^(.+?) (?:joined|started|came on board) on (\d{4}-\d{2}-\d{2}) as an? (.+)\.$", satir)
        if m:
            kayitlar.append({"name": m.group(1), "role": m.group(3), "start_date": m.group(2)})
    return kayitlar


def _sayi(s):
    return int(s) if re.fullmatch(r"-?\d+", s) else float(s)


def cikar_t2(girdi):
    satirlar = girdi.strip().split("\n")
    m = re.match(r"^The (.+?) is an? .+? in the (.+?) category, priced at (\d+(?:\.\d+)?)\.$", satirlar[0])
    ad, kategori, fiyat = m.group(1), m.group(2), _sayi(m.group(3))
    govde = satirlar[1].rstrip(".")
    govde = re.sub(r"^(?:It features|It comes with|Its specifications include|It offers|Key specifications are) ", "", govde)
    ozellikler = []
    for parca in re.split(r", (?:and )?(?=an? )| and (?=an? )", govde):
        parca = re.sub(r"^and ", "", parca)
        mm = re.match(r"^an? (.+?) of (.+)$", parca)
        ozellikler.append({"name": mm.group(1), "value": mm.group(2)})
    return {"name": ad, "price": fiyat, "category": kategori, "specs": ozellikler}


def cikar_t3(girdi):
    s = girdi.strip().split("\n")
    konum = re.match(r"^Weather report for (.+?) as of \d{4}-\d{2}-\d{2}\.$", s[0]).group(1)
    r = re.match(r"^Wind is blowing from the (.+?) at (\d+(?:\.\d+)?) km/h\.$", s[1])
    ruzgar = {"speed_kmh": _sayi(r.group(2)), "direction": r.group(1)}
    uyarilar = []
    if not s[2].startswith("No active"):
        govde = s[2].rstrip(".")
        govde = re.sub(r" (?:is|are) in effect$", "", govde)
        for p in re.split(r" and (?=an? )", govde, flags=re.I):
            uyarilar.append(re.sub(r"^an? ", "", p, flags=re.I))
    tahmin = []
    for d, lo, hi, pr in re.findall(r"(\d{4}-\d{2}-\d{2}) low (-?\d+(?:\.\d+)?) high (-?\d+(?:\.\d+)?) precipitation (\d+(?:\.\d+)?)%", s[3]):
        tahmin.append({"date": d, "low_c": _sayi(lo), "high_c": _sayi(hi), "precip_pct": _sayi(pr)})
    return {"location": konum, "wind": ruzgar, "alerts": uyarilar, "forecast": tahmin}


CIKARICI = {"t1": cikar_t1, "t2": cikar_t2, "t3": cikar_t3}


def altin_kurallari(ref, gorev, girdi):
    """Puanlama semasinda olmayan, YALNIZ altin cevaplar icin gecerli ek kurallar (aralik, ardisiklik, takvim tarihi)."""
    import datetime
    hatalar = []
    try:
        if gorev == "t1":
            if not 3 <= len(ref) <= 8:                       # girdi tasarimi (birlesik dosya notu); puanlama semasinda degil
                hatalar.append("kayit sayisi 3-8 disinda (%d)" % len(ref))
            for k in ref:
                datetime.date.fromisoformat(k["start_date"])
        elif gorev == "t2":
            if not ref["price"] > 0:
                hatalar.append("price > 0 degil")
        else:
            rapor = datetime.date.fromisoformat(re.search(r"as of (\d{4}-\d{2}-\d{2})", girdi).group(1))
            for i, g in enumerate(ref["forecast"]):
                if datetime.date.fromisoformat(g["date"]) != rapor + datetime.timedelta(days=i + 1):
                    hatalar.append("tahmin tarihleri ardisik degil (%s)" % g["date"])
                if g["low_c"] > g["high_c"]:
                    hatalar.append("low_c > high_c (%s)" % g["date"])
                if not 0 <= g["precip_pct"] <= 100:
                    hatalar.append("precip_pct aralik disi (%s)" % g["date"])
    except Exception as e:                      # noqa: BLE001
        hatalar.append("kural hatasi: %r" % e)
    return hatalar


def kontrol(kok):
    sonuc, hatalar = [], []
    for ref_yol in sorted(glob.glob(os.path.join(kok, "altin", "*.json"))):
        gid = os.path.basename(ref_yol)[:-5]
        gorev = gid[:2]
        sema = ortak.sema_yukle(gorev, kok)
        dogrulayici = Draft202012Validator(sema)
        try:
            ref = json.load(open(ref_yol, encoding="utf-8"))
        except Exception as e:                      # noqa: BLE001
            for f in ortak.FORMATLAR:               # referans bozuksa o girdinin 6 dosyasi da basarisiz sayilir
                k = {"id": gid, "format": f, "syntax": False, "semantic": False, "sema": False, "girdi": False,
                     "kanonik": False if f in ("tonl", "toon") else None,
                     "not": ["syntax: referans JSON okunamadi: %s" % str(e)[:120]]}
                sonuc.append(k)
                hatalar.append(k)
            continue
        girdi = open(os.path.join(kok, "girdiler", gid + ".txt"), encoding="utf-8").read()

        # katman 3 (JSON uzerinde) ve katman 4
        sema_hata = [e.message for e in dogrulayici.iter_errors(ref)] + altin_kurallari(ref, gorev, girdi)
        try:
            bagimsiz = CIKARICI[gorev](girdi)
            girdi_uyumu = ortak.tip_kesin_esit(bagimsiz, ref)
            girdi_not = "" if girdi_uyumu else "bagimsiz cikarim farkli: " + json.dumps(bagimsiz, ensure_ascii=False)[:160]
        except Exception as e:                      # noqa: BLE001
            girdi_uyumu, girdi_not = False, "cikarim hatasi: %r" % e

        for f in ortak.FORMATLAR:
            yol = os.path.join(kok, "altin", "%s.%s" % (gid, f))
            metin = open(yol, encoding="utf-8").read()
            k = {"id": gid, "format": f, "syntax": False, "semantic": False, "sema": False, "girdi": False, "kanonik": None, "not": []}
            veri = None
            try:
                veri = ortak.coz(f, metin, yol, gorev, sema)
                k["syntax"] = True
            except Exception as e:                  # noqa: BLE001
                k["not"].append("syntax: %s" % str(e)[:200])
            if k["syntax"]:
                k["semantic"] = ortak.tip_kesin_esit(veri, ref)
                if not k["semantic"]:
                    k["not"].append("semantic: JSON ile tip dahil ayni degil")
                hatalar_f = [e.message for e in dogrulayici.iter_errors(veri)]
                k["sema"] = (not hatalar_f) and (not sema_hata)
                if hatalar_f:
                    k["not"].append("sema: " + hatalar_f[0][:150])
            k["girdi"] = girdi_uyumu
            if not girdi_uyumu:
                k["not"].append("girdi: " + girdi_not)
            if sema_hata:
                k["not"].append("sema(JSON): " + sema_hata[0][:150])
            if f in ("tonl", "toon"):
                try:
                    enc = ortak.tonl_kodla(ref_yol) if f == "tonl" else ortak.toon_kodla(ref_yol)
                    k["kanonik"] = enc.strip() == metin.strip()
                    if not k["kanonik"]:
                        k["not"].append("kanonik: resmi encoder ciktisindan farkli")
                except Exception as e:              # noqa: BLE001
                    k["kanonik"] = False
                    k["not"].append("kanonik: %s" % str(e)[:150])
            sonuc.append(k)
            if k["not"]:
                hatalar.append(k)
    return sonuc, hatalar


def ozet(sonuc):
    n = len(sonuc)
    sat = lambda ad: sum(1 for k in sonuc if k[ad])        # noqa: E731
    kanon = [k for k in sonuc if k["kanonik"] is not None]
    return {"dosya": n, "syntax_gecen": sat("syntax"), "semantic_gecen": sat("semantic"), "sema_gecen": sat("sema"),
            "girdi_gecen": sat("girdi"), "kanonik_gecen": sum(1 for k in kanon if k["kanonik"]), "kanonik_toplam": len(kanon)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kok", default=ortak.KOK)
    ap.add_argument("--json", help="ayrintili raporu bu dosyaya yaz")
    a = ap.parse_args()
    sonuc, hatalar = kontrol(a.kok)
    o = ozet(sonuc)
    print("Dogrulama (%d dosya)" % o["dosya"])
    print("  1 Syntax   : %d/%d" % (o["syntax_gecen"], o["dosya"]))
    print("  2 Semantic : %d/%d" % (o["semantic_gecen"], o["dosya"]))
    print("  3 Sema     : %d/%d" % (o["sema_gecen"], o["dosya"]))
    print("  4 Girdi    : %d/%d" % (o["girdi_gecen"], o["dosya"]))
    print("  5 Kanonik  : %d/%d (yalniz TONL ve TOON)" % (o["kanonik_gecen"], o["kanonik_toplam"]))
    for h in hatalar[:20]:
        print("  HATA", h["id"], h["format"], "|", " | ".join(h["not"]))
    if a.json:
        json.dump({"ozet": o, "ayrinti": sonuc}, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = (not hatalar) and o["dosya"] == 90
    print("SONUC:", "GECTI" if ok else "BASARISIZ")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
