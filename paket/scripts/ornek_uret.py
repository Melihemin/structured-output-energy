#!/usr/bin/env python3
"""Istem ornekleri (one-shot): 3 gorev icin ornek girdi + ornek cevap, alti formatta.

Kurallar (danisman, 1 Aralik 2026): degisken uzunluklu dizilerde 2 kayit (kisiler, ozellikler, uyarilar);
semanin sabit istedigi yapi semaya uyar (gorev 3: 5 gunluk tahmin ve 1 uyari); sehir ve tarihler test girdilerinden farkli.
Ornekler test girdileriyle hicbir metin degerini ve tarihi paylasmaz (otomatik denetlenir).
Ornek cevaplar `kodla.py`'nin kanonik kodlayicilariyla (altin cevaplarla ayni yazim) uretilir.

Kullanim: python3 scripts/ornek_uret.py      ->  istemler/ornekler/ altina yazar ve tum denetimleri calistirir
"""
import glob
import json
import os
import re
import sys

from jsonschema import Draft202012Validator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dogrula
import kodla
import ortak

ORNEK_GIRDI = {
    "t1": ("The design studio welcomed two new members this year.\n"
           "Grace Lindqvist joined on 2025-06-02 as a graphic designer.\n"
           "Hugo Brennan started on 2025-07-14 as a project coordinator."),
    "t2": ("The Kestrel Ridge 30 is a hiking backpack in the outdoor category, priced at 129.\n"
           "It features a volume of 30 liters and a frame material of aluminum."),
    "t3": ("Weather report for Lisbon as of 2025-03-09.\n"
           "Wind is blowing from the southeast at 21 km/h.\n"
           "An orange warning for coastal flooding is in effect.\n"
           "Five-day forecast: 2025-03-10 low 9 high 16 precipitation 70%, 2025-03-11 low 8 high 14 precipitation 85%, "
           "2025-03-12 low 10 high 17 precipitation 40%, 2025-03-13 low 11 high 19 precipitation 15%, "
           "2025-03-14 low 12 high 20 precipitation 5%."),
}
ORNEK_CEVAP = {
    "t1": [{"name": "Grace Lindqvist", "role": "graphic designer", "start_date": "2025-06-02"},
           {"name": "Hugo Brennan", "role": "project coordinator", "start_date": "2025-07-14"}],
    "t2": {"name": "Kestrel Ridge 30", "price": 129, "category": "outdoor",
           "specs": [{"name": "volume", "value": "30 liters"}, {"name": "frame material", "value": "aluminum"}]},
    "t3": {"location": "Lisbon", "wind": {"speed_kmh": 21, "direction": "southeast"},
           "alerts": ["orange warning for coastal flooding"],
           "forecast": [{"date": "2025-03-10", "low_c": 9, "high_c": 16, "precip_pct": 70},
                        {"date": "2025-03-11", "low_c": 8, "high_c": 14, "precip_pct": 85},
                        {"date": "2025-03-12", "low_c": 10, "high_c": 17, "precip_pct": 40},
                        {"date": "2025-03-13", "low_c": 11, "high_c": 19, "precip_pct": 15},
                        {"date": "2025-03-14", "low_c": 12, "high_c": 20, "precip_pct": 5}]},
}


def metin_degerleri(v):
    out = []
    if isinstance(v, dict):
        for x in v.values():
            out += metin_degerleri(x)
    elif isinstance(v, list):
        for x in v:
            out += metin_degerleri(x)
    elif isinstance(v, str):
        out.append(v)
    return out


def denetle(kok=ortak.KOK):
    hata, sonuc = [], []

    def k(ad, kosul, ayrinti=""):
        sonuc.append((ad, kosul))
        print("%-78s %s" % (ad, "OK" if kosul else "HATA " + str(ayrinti)[:200]))
        if not kosul:
            hata.append(ad)

    test_metinleri = {os.path.basename(p)[:-4]: open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(kok, "girdiler", "*.txt"))}
    test_degerleri = set()
    for p in glob.glob(os.path.join(kok, "altin", "*.json")):
        test_degerleri.update(metin_degerleri(json.load(open(p, encoding="utf-8"))))
    for g in ("t1", "t2", "t3"):
        cevap, girdi = ORNEK_CEVAP[g], ORNEK_GIRDI[g]
        sema = ortak.sema_yukle(g, kok)
        k("%s: ornek cevap semaya uyuyor" % g, not list(Draft202012Validator(sema).iter_errors(cevap)))
        kural = [h for h in dogrula.altin_kurallari(cevap, g, girdi) if not h.startswith("kayit sayisi")]   # 3-8 kayit yalniz test girdilerinin tasarimi
        k("%s: altin cevap kurallari (aralik, ardisiklik, takvim tarihi; kayit sayisi haric)" % g, not kural, kural)
        bagimsiz = dogrula.CIKARICI[g](girdi)
        k("%s: girdiden bagimsiz cikarim ornek cevapla ayni" % g, ortak.tip_kesin_esit(bagimsiz, cevap), json.dumps(bagimsiz, ensure_ascii=False))
        # cakisma: ornegin hicbir metin degeri (ve tarihi) test girdilerinde ya da altin cevaplarinda gecmemeli
        cakisan = sorted({d for d in metin_degerleri(cevap) if d in test_degerleri or any(re.search(r"\b%s\b" % re.escape(d), t) for t in test_metinleri.values())})
        k("%s: test girdileriyle cakisan metin degeri / tarih yok" % g, not cakisan, cakisan)
        # kayit sayisi kurali
        if g == "t1":
            k("t1: 2 kayit (degisken uzunluklu dizi)", len(cevap) == 2)
        elif g == "t2":
            k("t2: 2 ozellik (degisken uzunluklu dizi)", len(cevap["specs"]) == 2)
        else:
            k("t3: 5 gunluk tahmin ve 1 uyari", len(cevap["forecast"]) == 5 and len(cevap["alerts"]) == 1)
        # alti format: kodla -> resmi araclarla geri coz -> ayni veri
        for fmt in ortak.FORMATLAR:
            metin = kodla.kodla(cevap, fmt, g)
            yol = os.path.join(kok, "istemler", "ornekler", "%s.%s" % (g, fmt))
            veri = ortak.coz(fmt, metin, yol, g, sema)
            k("%s.%s: kodla -> geri coz ayni (tip dahil)" % (g, fmt), ortak.tip_kesin_esit(veri, cevap))
    return hata


def yaz(kok=ortak.KOK):
    d = os.path.join(kok, "istemler", "ornekler")
    os.makedirs(d, exist_ok=True)
    for g in ("t1", "t2", "t3"):
        with open(os.path.join(d, "%s_girdi.txt" % g), "w", encoding="utf-8", newline="\n") as f:
            f.write(ORNEK_GIRDI[g] + "\n")
        for fmt in ortak.FORMATLAR:
            with open(os.path.join(d, "%s.%s" % (g, fmt)), "w", encoding="utf-8", newline="\n") as f:
                f.write(kodla.kodla(ORNEK_CEVAP[g], fmt, g) + "\n")
    return d


if __name__ == "__main__":
    d = yaz()
    print("yazildi:", d)
    h = denetle()
    print("\nORNEK DENETIMI:", "GECTI" if not h else "BASARISIZ: %s" % h)
    sys.exit(0 if not h else 1)
