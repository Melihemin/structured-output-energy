#!/usr/bin/env python3
"""Paketin dosya listesi ve SHA-256 ozetleri.

  python3 scripts/manifest.py --yaz      manifest.json olusturur
  python3 scripts/manifest.py --kontrol  manifest.json ile diskteki dosyalari karsilastirir (degisen/eksik/fazla)
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak

KLASORLER = ["girdiler", "altin", "semalar", "scripts", "istemler"]
TEKIL = ["requirements.txt", "package.json", "package-lock.json", "versions.json", "README.md"]


def ozet(yol):
    return hashlib.sha256(open(yol, "rb").read()).hexdigest()


def tara():
    out = {}
    for k in KLASORLER:
        for kok, dizinler, dosyalar in os.walk(os.path.join(ortak.KOK, k)):
            dizinler[:] = [d for d in dizinler if d != "__pycache__"]
            for d in dosyalar:
                if d.endswith(".pyc"):
                    continue
                yol = os.path.join(kok, d)
                out[os.path.relpath(yol, ortak.KOK)] = ozet(yol)
    for t in TEKIL:
        yol = os.path.join(ortak.KOK, t)
        if os.path.exists(yol):
            out[t] = ozet(yol)
    return dict(sorted(out.items()))


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--yaz", action="store_true")
    g.add_argument("--kontrol", action="store_true")
    a = ap.parse_args()
    yol = os.path.join(ortak.KOK, "manifest.json")
    if a.yaz:
        m = tara()
        json.dump({"dosya_sayisi": len(m), "sha256": m}, open(yol, "w", encoding="utf-8"), indent=1)
        print("manifest.json yazildi: %d dosya" % len(m))
        return
    kayitli = json.load(open(yol, encoding="utf-8"))["sha256"]
    simdi = tara()
    simdi.pop("manifest.json", None)
    degisen = [k for k in kayitli if k in simdi and kayitli[k] != simdi[k]]
    eksik = [k for k in kayitli if k not in simdi]
    fazla = [k for k in simdi if k not in kayitli]
    print("degisen: %d, eksik: %d, fazla: %d" % (len(degisen), len(eksik), len(fazla)))
    for ad, liste in (("DEGISEN", degisen), ("EKSIK", eksik), ("FAZLA", fazla)):
        for k in liste[:20]:
            print("  %s %s" % (ad, k))
    sys.exit(0 if not (degisen or eksik or fazla) else 1)


if __name__ == "__main__":
    main()
