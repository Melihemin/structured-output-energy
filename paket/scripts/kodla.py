#!/usr/bin/env python3
"""Kanonik kodlayicilar: JSON verisini alti formata, altin cevaplarla AYNI yazim kurallariyla cevirir.

Amac: istemlerdeki ornek cevaplarin altin cevaplarla ayni bicim aliskanliklarini tasimasi (girinti, tirnak, bos satir,
sarmalayici adlari). Dogrulama: `python3 scripts/kodla.py --dogrula` 90 altin dosyayi bu kodlayicilarla yeniden uretir
ve bayt bayt karsilastirir.

Kurallar (altin dosyalardan cikarildi):
  JSON  json.dumps(indent=2, ensure_ascii=False)
  YAML  yaml.safe_dump(sort_keys=False, allow_unicode=True, default_flow_style=False)  (tarihe benzeyen metin tirnaklanir)
  TOML  tomlkit; t1 [[person]] tablolari; basit degerler ve diziler tablolardan once
  XML   xml.dom.minidom toprettyxml(indent="  "); kok ve oge adlari gorev basina (ortak.XML_DUZEN)
  TONL  resmi `tonl encode` (ortak.tonl_kodla)
  TOON  resmi `toon --encode` (ortak.toon_kodla)
"""
import json
import os
import sys
import tempfile
import xml.dom.minidom as md

import tomlkit
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak


def json_kodla(v):
    return json.dumps(v, indent=2, ensure_ascii=False)


def yaml_kodla(v):
    return yaml.safe_dump(v, sort_keys=False, allow_unicode=True, default_flow_style=False).rstrip("\n")


def toml_kodla(v, gorev):
    if gorev == "t1":
        v = {ortak.TOML_SARMALA_T1: v}
    # basit degerler ve diziler (tablo olmayanlar) once, tablolar sonra (TOML kurali)
    def tablo_mu(x):
        return isinstance(x, dict) or (isinstance(x, list) and x and all(isinstance(e, dict) for e in x))
    sirali = {k: x for k, x in v.items() if not tablo_mu(x)}
    sirali.update({k: x for k, x in v.items() if tablo_mu(x)})
    doc = tomlkit.document()
    for k, x in sirali.items():
        if isinstance(x, list) and x and all(isinstance(e, dict) for e in x):
            aot = tomlkit.aot()
            for e in x:
                t = tomlkit.table()
                for kk, vv in e.items():
                    t.add(kk, vv)
                aot.append(t)
            doc.add(k, aot)
        elif isinstance(x, dict):
            t = tomlkit.table()
            for kk, vv in x.items():
                t.add(kk, vv)
            doc.add(k, t)
        else:
            doc.add(k, x)
    return tomlkit.dumps(doc).strip("\n")


def xml_kodla(v, gorev):
    kok_ad, dizi_adlari = ortak.XML_DUZEN[gorev]
    d = md.Document()
    kok = d.createElement(kok_ad)
    d.appendChild(kok)

    def metin(x):
        if isinstance(x, bool):
            return "true" if x else "false"
        if isinstance(x, float) and x == int(x):
            return str(x)
        return str(x)

    def ekle(ebeveyn, ad, x, oge_adi=None):
        el = d.createElement(ad)
        ebeveyn.appendChild(el)
        doldur(el, x, oge_adi)

    def doldur(el, x, oge_adi=None):
        if isinstance(x, dict):
            for k, y in x.items():
                ekle(el, k, y, dizi_adlari.get(k))
        elif isinstance(x, list):
            for y in x:
                ekle(el, oge_adi, y)
        else:
            el.appendChild(d.createTextNode(metin(x)))

    if gorev == "t1":
        for kayit in v:
            ekle(kok, dizi_adlari[""], kayit)
    else:
        doldur(kok, v)
    return d.toprettyxml(indent="  ").strip("\n")


def kodla(v, fmt, gorev):
    if fmt == "json":
        return json_kodla(v)
    if fmt == "yaml":
        return yaml_kodla(v)
    if fmt == "toml":
        return toml_kodla(v, gorev)
    if fmt == "xml":
        return xml_kodla(v, gorev)
    if fmt in ("tonl", "toon"):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False)
            yol = f.name
        try:
            return (ortak.tonl_kodla(yol) if fmt == "tonl" else ortak.toon_kodla(yol)).strip("\n")
        finally:
            os.remove(yol)
    raise ValueError(fmt)


def dogrula(kok=ortak.KOK):
    hatalar, n = [], 0
    for ad in sorted(os.listdir(os.path.join(kok, "altin"))):
        if not ad.endswith(".json"):
            continue
        gid = ad[:-5]
        v = json.load(open(os.path.join(kok, "altin", ad), encoding="utf-8"))
        for fmt in ortak.FORMATLAR:
            n += 1
            beklenen = open(os.path.join(kok, "altin", "%s.%s" % (gid, fmt)), encoding="utf-8").read().strip("\n")
            uretilen = kodla(v, fmt, gid[:2])
            if uretilen != beklenen:
                hatalar.append((gid, fmt, beklenen, uretilen))
    return n, hatalar


if __name__ == "__main__":
    n, hatalar = dogrula()
    print("Kodlayici dogrulamasi: %d/%d altin dosya bayt bayt ayni" % (n - len(hatalar), n))
    for gid, fmt, b, u in hatalar[:6]:
        print("--- FARK %s.%s\n[beklenen]\n%s\n[uretilen]\n%s" % (gid, fmt, b[:300], u[:300]))
    sys.exit(0 if not hatalar else 1)
