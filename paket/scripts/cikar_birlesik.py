#!/usr/bin/env python3
"""Birlesik kaynak dosyadan (gorevler_ve_altin_cevaplar_birlesik.md) girdi ve altin cevap dosyalarini uretir.

Cikti:
  girdiler/<id>.txt          15 girdi metni
  altin/<id>.<uzanti>        90 altin cevap (json, yaml, toml, xml, tonl, toon)

Kullanim: python3 scripts/cikar_birlesik.py KAYNAK.md [--cikti .]
"""
import argparse
import os
import re
import sys

FORMATLAR = {"JSON": "json", "YAML": "yaml", "TOML": "toml", "XML": "xml", "TONL": "tonl", "TOON": "toon"}


def ayristir(metin):
    parcalar = re.split(r"(?m)^### (t\d_\d)\b.*$", metin)
    gorevler = {}
    for i in range(1, len(parcalar), 2):
        gid, govde = parcalar[i], parcalar[i + 1]
        govde = govde.split("\n## ")[0]          # bir sonraki ana basliga tasmayi onle
        m = re.search(r"\*\*Girdi:\*\*\s*\n```[^\n]*\n(.*?)\n```", govde, re.S)
        if not m:
            raise ValueError("girdi blogu yok: " + gid)
        kayit = {"girdi": m.group(1)}
        for ad, uz in FORMATLAR.items():
            mm = re.search(r"\*\*%s\*\*\s*\n```[^\n]*\n(.*?)\n```" % ad, govde, re.S)
            if not mm:
                raise ValueError("%s blogu yok: %s" % (ad, gid))
            kayit[uz] = mm.group(1)
        gorevler[gid] = kayit
    return gorevler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kaynak")
    ap.add_argument("--cikti", default=".")
    a = ap.parse_args()
    g = ayristir(open(a.kaynak, encoding="utf-8").read())
    if len(g) != 15:
        sys.exit("HATA: 15 girdi beklenirdi, %d bulundu" % len(g))
    os.makedirs(os.path.join(a.cikti, "girdiler"), exist_ok=True)
    os.makedirs(os.path.join(a.cikti, "altin"), exist_ok=True)
    for gid, k in sorted(g.items()):
        with open(os.path.join(a.cikti, "girdiler", gid + ".txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write(k["girdi"] + "\n")
        for uz in FORMATLAR.values():
            with open(os.path.join(a.cikti, "altin", "%s.%s" % (gid, uz)), "w", encoding="utf-8", newline="\n") as f:
                f.write(k[uz] + "\n")
    print("yazildi: %d girdi, %d altin cevap" % (len(g), len(g) * 6))


if __name__ == "__main__":
    main()
