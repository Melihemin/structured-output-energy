#!/usr/bin/env python3
"""Calisan ortamin yazilim surumlerini versions.json'a yazar. Mac'te de calistirilmali (ortam farkini kaydeder).

Kullanim: python3 scripts/surumleri_yaz.py [--etiket mac-mini]
"""
import argparse
import datetime
import json
import os
import platform
import subprocess
import sys
from importlib import metadata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak

PY_PAKETLER = ["PyYAML", "tomlkit", "jsonschema", "zss"]


def komut(*a):
    try:
        r = subprocess.run(list(a), capture_output=True, text=True, cwd=ortak.KOK)
        return (r.stdout or r.stderr).strip().split("\n")[0]
    except Exception as e:                      # noqa: BLE001
        return "yok: %s" % e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--etiket", default="")
    ap.add_argument("--cikti", default=os.path.join(ortak.KOK, "versions.json"))
    a = ap.parse_args()
    v = {"etiket": a.etiket, "tarih_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"),
         "isletim_sistemi": platform.platform(), "python": platform.python_version(),
         "python_paketleri": {p: metadata.version(p) for p in PY_PAKETLER},
         "node": komut("node", "--version"), "npm": komut("npm", "--version"),
         "tonl": json.load(open(os.path.join(ortak.KOK, "node_modules", "tonl", "package.json")))["version"],
         "toon_cli": json.load(open(os.path.join(ortak.KOK, "node_modules", "@toon-format", "cli", "package.json")))["version"],
         "beklenen": {"tonl": "2.5.2", "toon_cli": "4.4.0"}}
    v["beklenenle_uyumlu"] = (v["tonl"] == "2.5.2" and v["toon_cli"] == "4.4.0")
    json.dump(v, open(a.cikti, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(json.dumps(v, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
