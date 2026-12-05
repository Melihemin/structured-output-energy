#!/usr/bin/env python3
"""18 istem sablonu ve 90 hazir istem uretir (P2.1, P2.2, P2.4, P2.5, P2.6).

Istem yapisi (bes parca; P2.4):
  1 Gorev cumlesi        (gorev basina; 6 formatta ayni)
  2 Format blogu         (3 satirlik format tanimi + 1 satirlik sarmalayici satiri; formata ve goreve ozgu)
  3 Ornek                (ornek girdi + ornek cevap; istemler/ornekler/, kanonik kodlayicilarla uretilmis)
  4 Kural cumlesi        (18 sablonda harfi harfine ayni)
  5 Girdi                ({INPUT} yerine test girdisi)
Ayni gorevin 6 sablonu yalnizca format blogu ve ornek cevapta farklidir (otomatik denetlenir).
Format tanimlari 3 satir (danisman karari, 1 Aralik 2026): alti formatta ayni satir sayisi, yakin uzunluk.
Tanimlar resmi kodlayicilarin (altin cevaplari ureten araclarin) davranisini anlatir; kaynaklar FORMAT_KAYNAK'ta.

Kullanim: python3 scripts/istem_uret.py   (uretir ve denetler; cikis kodu 0 = gecti)
"""
import csv
import glob
import hashlib
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak

GOREV_CUMLESI = {
    "t1": "Read the text below and extract every person who joined, as a list of records with the fields name, role and start_date.",
    "t2": "Read the text below and extract the product as a record with the fields name, price, category and specs, where specs is a list of records with the fields name and value, and each spec value is copied as text, including any unit.",
    "t3": "Read the text below and extract the weather report as a record with the fields location, wind (with speed_kmh and direction), alerts (a list of alert texts, one item per warning, empty if there are none) and forecast (a list of days with date, low_c, high_c and precip_pct).",
}

KURAL_CUMLESI = ("Rules: write dates as YYYY-MM-DD, write numeric fields as plain numbers without units, "
                 "copy text values exactly as they appear in the input, leaving out any a, an or the placed before a value "
                 "but never removing anything from the value itself, "
                 "and output only the document with no explanation and no Markdown code fences.")

# 3 satirlik format tanimlari
FORMAT_TANIMI = {
    "json": ["Format: JSON (RFC 8259), indented with two spaces.",
             "An object is written as {\"key\": value, ...} and a list as [value, ...]; keys and text values use double quotes.",
             "Numbers are written without quotes, items are separated by commas, and an empty list is written as []."],
    "yaml": ["Format: YAML 1.1 in block style, indented with two spaces.",
             "An object is written as key: value lines, and each list item starts with \"- \" at the level of its parent key.",
             "Text that could be read as a date is put in single quotes, and an empty list is written as []."],
    "toml": ["Format: TOML 1.0, with a blank line between sections.",
             "A value is written as key = value; a nested object starts with a [name] header, and each item of a list of objects with a [[name]] header.",
             "Text values and dates use double quotes, numbers have no quotes, a list of plain values is [\"a\", \"b\"] or [], and plain values come before any header."],
    "xml":  ["Format: XML 1.0 with the declaration <?xml version=\"1.0\" ?>, indented with two spaces.",
             "Each field is an element named after the field; a list is an element that contains one child element per item.",
             "Values are written as element text without attributes, and an empty list is an empty element."],
    "tonl": ["Format: TONL (Token-Optimized Notation Language), first line #version 1.0.",
             "An object is name{key1,key2}: with key: value lines indented by two spaces; a list of objects is name[count]{key1,key2}: with one comma-separated row per item.",
             "Keys are in alphabetical order; an empty list is name[0]: and a list of plain values is name[count]: a,b."],
    "toon": ["Format: TOON (Token-Oriented Object Notation), indented with two spaces.",
             "An object is written as key: value lines; a list of objects is name[count]{key1,key2}: with one comma-separated row per item.",
             "Keys follow the field order of the task; an empty list is name: [] and a list of plain values is name[count]: a,b."],
}
FORMAT_KAYNAK = {
    "json": "RFC 8259; kodlayici: Python json.dumps(indent=2)",
    "yaml": "YAML 1.1 (PyYAML 6.0.3 bu surumu uygular; uretim safe_dump, puanlama safe_load); blok stili",
    "toml": "TOML v1.0.0 spesifikasyonu; kodlayici: tomlkit",
    "xml": "W3C XML 1.0; kodlayici: xml.dom.minidom toprettyxml",
    "tonl": "TONL (Token-Optimized Notation Language; ad npm paket tanimindan) resmi araci (tonl 2.5.2, `tonl encode`) ciktisi",
    "toon": "TOON (Token-Oriented Object Notation; ad resmi CLI README'sinden) resmi araci (@toon-format/cli 4.4.0, `toon --encode`) ciktisi",
}

# sarmalayici satiri (format blogunun 4. satiri): XML kok/oge adlari ve TOML tablo adi acikca (danisman kosulu)
SARMALAYICI = {
    "t1": {"json": "Top level: a list of records, with no wrapper key.",
           "yaml": "Top level: a list of records, with no wrapper key.",
           "toml": "Top level: each record is a [[person]] table.",
           "xml":  "Top level: the root element is <people>, and each record is a <person> element.",
           "tonl": "Top level: root[count]{name,role,start_date}: starts the list, which is named root.",
           "toon": "Top level: [count]{name,role,start_date}: starts the list, which has no name."},
    "t2": {"json": "Top level: a single object, with no wrapper key.",
           "yaml": "Top level: a single object, with no wrapper key.",
           "toml": "Top level: the fields are at the top of the document, and each item of specs is a [[specs]] table.",
           "xml":  "Top level: the root element is <product>, and each item of specs is a <spec> element.",
           "tonl": "Top level: root{category,name,price,specs}: starts the object, which is named root.",
           "toon": "Top level: the fields are at the top of the document, with no wrapper key."},
    "t3": {"json": "Top level: a single object, with no wrapper key.",
           "yaml": "Top level: a single object, with no wrapper key.",
           "toml": "Top level: the fields are at the top of the document; wind is a [wind] table and each forecast day a [[forecast]] table.",
           "xml":  "Top level: the root element is <weather>; each alert is an <alert> element and each forecast day a <day> element.",
           "tonl": "Top level: root{alerts,forecast,location,wind}: starts the object, which is named root.",
           "toon": "Top level: the fields are at the top of the document, with no wrapper key."},
}
GOREVLER = ("t1", "t2", "t3")


def oku(yol):
    return open(yol, encoding="utf-8").read().rstrip("\n")


def sablon(g, fmt, kok=ortak.KOK):
    d = os.path.join(kok, "istemler", "ornekler")
    parcalar = [
        GOREV_CUMLESI[g],
        "\n".join(FORMAT_TANIMI[fmt] + [SARMALAYICI[g][fmt]]),
        "Example input:\n" + oku(os.path.join(d, "%s_girdi.txt" % g)),
        "Example output:\n" + oku(os.path.join(d, "%s.%s" % (g, fmt))),
        KURAL_CUMLESI,
        "Input:\n{INPUT}",
    ]
    return "\n\n".join(parcalar) + "\n"


def uret(kok=ortak.KOK):
    sd = os.path.join(kok, "istemler", "sablonlar")
    hd = os.path.join(kok, "istemler", "hazir")
    os.makedirs(sd, exist_ok=True)
    os.makedirs(hd, exist_ok=True)
    yuk = []
    for g in GOREVLER:
        for fmt in ortak.FORMATLAR:
            s = sablon(g, fmt, kok)
            open(os.path.join(sd, "%s_%s.txt" % (g, fmt)), "w", encoding="utf-8", newline="\n").write(s)
            sabit = s.replace("{INPUT}", "")
            tanim = "\n".join(FORMAT_TANIMI[fmt])
            yuk.append({"gorev": g, "format": fmt, "girdi_haric_karakter": len(sabit), "format_tanimi_karakter": len(tanim),
                        "sarmalayici_karakter": len(SARMALAYICI[g][fmt]), "ornek_cevap_karakter": len(oku(os.path.join(kok, "istemler", "ornekler", "%s.%s" % (g, fmt)))),
                        "token": ""})
    for p in sorted(glob.glob(os.path.join(kok, "girdiler", "*.txt"))):
        gid = os.path.basename(p)[:-4]
        girdi = oku(p)
        for fmt in ortak.FORMATLAR:
            s = open(os.path.join(sd, "%s_%s.txt" % (gid[:2], fmt)), encoding="utf-8").read()
            open(os.path.join(hd, "%s_%s.txt" % (gid, fmt)), "w", encoding="utf-8", newline="\n").write(s.replace("{INPUT}", girdi))
    with open(os.path.join(kok, "istemler", "istem_yuku.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(yuk[0]))
        w.writeheader()
        w.writerows(yuk)
    return yuk


def ozet(kok=ortak.KOK):
    h = hashlib.sha256()
    for p in sorted(glob.glob(os.path.join(kok, "istemler", "sablonlar", "*.txt")) + glob.glob(os.path.join(kok, "istemler", "hazir", "*.txt"))):
        h.update(os.path.basename(p).encode() + b"\0" + open(p, "rb").read())
    return h.hexdigest()


def denetle(kok=ortak.KOK):
    hata = []

    def k(ad, kosul, ayrinti=""):
        print("%-82s %s" % (ad, "OK" if kosul else "HATA " + str(ayrinti)[:220]))
        if not kosul:
            hata.append(ad)

    sd = os.path.join(kok, "istemler", "sablonlar")
    sab = {(g, f): open(os.path.join(sd, "%s_%s.txt" % (g, f)), encoding="utf-8").read() for g in GOREVLER for f in ortak.FORMATLAR}
    k("18 sablon var", len(sab) == 18)
    k("her format tanimi tam 3 satir", all(len(v) == 3 for v in FORMAT_TANIMI.values()))
    k("her format blogu tam 4 satir (3 tanim + 1 sarmalayici)", all(len(sablon(g, f, kok).split("\n\n")[1].split("\n")) == 4 for g in GOREVLER for f in ortak.FORMATLAR))
    k("kural cumlesi 18 sablonda harfi harfine ayni ve bir kez", all(s.count(KURAL_CUMLESI) == 1 for s in sab.values()))
    k("her sablonda tek bir {INPUT} yer tutucusu, en sonda", all(s.count("{INPUT}") == 1 and s.rstrip("\n").endswith("{INPUT}") for s in sab.values()))
    # ayni gorevin sablonlari yalniz format blogu ve ornek cevapta farkli
    def iskelet(s, g, f):
        blok = "\n".join(FORMAT_TANIMI[f] + [SARMALAYICI[g][f]])
        ornek = oku(os.path.join(kok, "istemler", "ornekler", "%s.%s" % (g, f)))
        assert s.count(blok) == 1 and s.count("Example output:\n" + ornek + "\n\n") == 1
        return s.replace(blok, "<FORMAT>").replace("Example output:\n" + ornek + "\n\n", "Example output:\n<ORNEK>\n\n")
    for g in GOREVLER:
        iskeletler = {iskelet(sab[(g, f)], g, f) for f in ortak.FORMATLAR}
        k("%s: 6 sablon yalniz format blogu ve ornek cevapta farkli" % g, len(iskeletler) == 1)
    # sarmalayici adlari acik
    k("XML sablonlarinda kok ve oge adlari acik", all(x in sab[("t1", "xml")] for x in ("<people>", "<person>")) and all(x in sab[("t2", "xml")] for x in ("<product>", "<spec>")) and all(x in sab[("t3", "xml")] for x in ("<weather>", "<alert>", "<day>")))
    k("TOML t1 sablonunda [[person]] tablo adi acik", "[[person]]" in sab[("t1", "toml")].split("Example input:")[0])
    # test degerleri sablonlara sizmiyor
    test_metinleri = [oku(p) for p in glob.glob(os.path.join(kok, "girdiler", "*.txt"))]
    import json
    degerler = set()
    for p in glob.glob(os.path.join(kok, "altin", "*.json")):
        def topla(v):
            if isinstance(v, dict):
                [topla(x) for x in v.values()]
            elif isinstance(v, list):
                [topla(x) for x in v]
            elif isinstance(v, str) and len(v) >= 4:
                degerler.add(v)
        topla(json.load(open(p, encoding="utf-8")))
    sizan = sorted({d for d in degerler for s in sab.values() if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(d), s)})
    k("hicbir test degeri (4+ karakter, kelime olarak) sablonlarda gecmiyor", not sizan, sizan)
    # hazir istemler
    hd = os.path.join(kok, "istemler", "hazir")
    hazir = sorted(glob.glob(os.path.join(hd, "*.txt")))
    k("90 hazir istem var", len(hazir) == 90, len(hazir))
    ok_girdi = True
    for p in hazir:
        ad = os.path.basename(p)[:-4]
        gid, fmt = ad.rsplit("_", 1)
        s = open(p, encoding="utf-8").read()
        girdi = oku(os.path.join(kok, "girdiler", gid + ".txt"))
        if not (s.rstrip("\n").endswith(girdi) and "{INPUT}" not in s and s.replace(girdi, "{INPUT}", 1) == sab[(gid[:2], fmt)]):
            ok_girdi = False
    k("her hazir istem = sablon + kendi girdisi (birebir)", ok_girdi)
    # uzunluk dengesi
    uz = {f: len("\n".join(FORMAT_TANIMI[f])) for f in ortak.FORMATLAR}
    ort = st.mean(uz.values())
    sapma = {f: 100.0 * (v - ort) / ort for f, v in uz.items()}
    k("format tanimlari uzunlugu ortalamanin ±%%15'i icinde (karakter; token Mac'te olculecek) %s" % {f: "%+.0f%%" % x for f, x in sapma.items()}, all(abs(x) <= 15 for x in sapma.values()))
    return hata


if __name__ == "__main__":
    uret()
    o1 = ozet()
    uret()
    o2 = ozet()
    h = denetle()
    print("%-82s %s" % ("yeniden uretim bayt bayt ayni (SHA-256 %s)" % o1[:12], "OK" if o1 == o2 else "HATA"))
    if o1 != o2:
        h.append("yeniden uretim")
    print("\nISTEM DENETIMI:", "GECTI" if not h else "BASARISIZ: %s" % h)
    sys.exit(0 if not h else 1)
