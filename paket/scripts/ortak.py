"""Ortak yardimcilar: format ayristirma (resmi araclarla), tip-kesin karsilastirma."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import xml.etree.ElementTree as ET

import yaml

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORMATLAR = ["json", "yaml", "toml", "xml", "tonl", "toon"]
GOREVLER = {"t1": "task1", "t2": "task2", "t3": "task3"}

# XML ve TOML sarmalayici adlari (altin cevaplarin kullandigi): gorev -> (kok etiket, dizi ogesi etiketi)
XML_DUZEN = {"t1": ("people", {"": "person"}),
             "t2": ("product", {"specs": "spec"}),
             "t3": ("weather", {"alerts": "alert", "forecast": "day"})}
TOML_SARMALA_T1 = "person"


def arac(ad):
    yol = os.path.join(KOK, "node_modules", ".bin", ad)
    if os.path.exists(yol):
        return yol
    p = shutil.which(ad)
    if p:
        return p
    raise FileNotFoundError("%s bulunamadi (npm install gerekli)" % ad)


def tip_kesin_esit(a, b):
    """JSON verisi icin tip dahil birebir esitlik (bool != int, int != float, str != sayi)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(tip_kesin_esit(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(tip_kesin_esit(x, y) for x, y in zip(a, b))
    return a == b


def _sayi_ya_da_metin(metin, sayisal):
    if sayisal:
        if re.fullmatch(r"-?\d+", metin):
            return int(metin)
        return float(metin)
    return metin


def xml_coz(metin, gorev, sema):
    """XML -> veri. Dizi/sayi bilgisi semadan alinir (XML'de tip ve dizi bilgisi yoktur)."""
    kok = ET.fromstring(metin)
    kok_etiket, dizi_adlari = XML_DUZEN[gorev]
    if kok.tag != kok_etiket:
        raise ValueError("XML kok etiketi %r beklenirdi %r" % (kok.tag, kok_etiket))

    def don(el, s):
        t = s.get("type")
        if t == "object":
            out = {}
            for ad, alt in s["properties"].items():
                cocuk = el.find(ad)
                if cocuk is None:
                    if ad in s.get("required", []):
                        raise ValueError("XML'de zorunlu eleman yok: " + ad)
                    continue
                out[ad] = don(cocuk, alt)
            fazla = [c.tag for c in el if c.tag not in s["properties"]]
            if fazla:
                raise ValueError("XML'de beklenmeyen eleman: %s" % fazla)
            return out
        if t == "array":
            ogeler = list(el)
            return [don(o, s["items"]) for o in ogeler]
        if len(el):
            raise ValueError("yaprak elemanin cocugu var: " + el.tag)
        return _sayi_ya_da_metin(el.text or "", t == "number")

    if gorev == "t1":
        return [don(o, sema["items"]) for o in kok]
    return don(kok, sema)


def toml_coz(metin, gorev):
    veri = tomllib.loads(metin)
    if gorev == "t1":
        if list(veri.keys()) != [TOML_SARMALA_T1]:
            raise ValueError("TOML t1 icin tek anahtar %r beklenirdi: %s" % (TOML_SARMALA_T1, list(veri)))
        return veri[TOML_SARMALA_T1]
    return veri


def _gecici_yaz(metin, uzanti):
    """tonl CLI yalnizca calisma klasorunun altindaki yollari kabul eder; dosyayi paket icinde gecici olarak yazar."""
    d = os.path.join(KOK, "_gecici")
    os.makedirs(d, exist_ok=True)
    yol = os.path.join(d, "x_%d%s" % (os.getpid(), uzanti))
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        f.write(metin)
    return yol


def tonl_coz(yol):
    return tonl_coz_metin(open(yol, encoding="utf-8").read())


def tonl_coz_metin(metin):
    gecici = _gecici_yaz(metin, ".tonl")
    try:
        r = subprocess.run([arac("tonl"), "decode", os.path.relpath(gecici, KOK), "--strict"],
                           capture_output=True, text=True, cwd=KOK)
    finally:
        os.remove(gecici)
    if r.returncode != 0:
        raise ValueError("tonl decode hatasi: " + (r.stderr or r.stdout)[:300])
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise ValueError("tonl decode ciktisi JSON degil: " + r.stdout[:200])


def toon_coz(yol):
    r = subprocess.run([arac("toon"), "--decode", "--strict", yol], capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError("toon decode hatasi: " + (r.stderr or r.stdout)[:300])
    return json.loads(r.stdout)


def tonl_kodla(json_yol):
    gecici = _gecici_yaz(open(json_yol, encoding="utf-8").read(), ".json")
    try:
        r = subprocess.run([arac("tonl"), "encode", os.path.relpath(gecici, KOK)], capture_output=True, text=True, cwd=KOK)
    finally:
        os.remove(gecici)
    if r.returncode != 0:
        raise ValueError("tonl encode hatasi: " + (r.stderr or r.stdout)[:300])
    return r.stdout


def toon_kodla(json_yol):
    r = subprocess.run([arac("toon"), "--encode", json_yol], capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError("toon encode hatasi: " + (r.stderr or r.stdout)[:300])
    return r.stdout


def sema_yukle(gorev, kok=KOK):
    return json.load(open(os.path.join(kok, "semalar", GOREVLER[gorev] + ".schema.json"), encoding="utf-8"))


def coz(format_, metin, yol, gorev, sema):
    """Verilen biçimdeki metni resmi araca/ayrıştırıcıya göre veriye çevirir."""
    if format_ == "json":
        return json.loads(metin)
    if format_ == "yaml":
        return yaml.safe_load(metin)
    if format_ == "toml":
        return toml_coz(metin, gorev)
    if format_ == "xml":
        return xml_coz(metin, gorev, sema)
    if format_ == "tonl":
        return tonl_coz(yol)
    if format_ == "toon":
        return toon_coz(yol)
    raise ValueError(format_)


# ── Puanlama icin yumusak (lenient) XML cozucu ──────────────────────────────
def xml_coz_serbest(metin, gorev, sema):
    """Model ciktisi icin: bilinmeyen eleman/alanlari atmaz (fazla alan alan kesinliginden cezalanir).
    Doner: (veri, kok_uyusmazligi). Ayristirma hatasinda ET.ParseError firlatir."""
    kok = ET.fromstring(metin)
    kok_etiket, _ = XML_DUZEN[gorev]
    uyusmazlik = kok.tag != kok_etiket

    def genel(el):
        if not len(el):
            return el.text or ""
        out = {}
        for c in el:
            v = genel(c)
            if c.tag in out:
                if not isinstance(out[c.tag], list):
                    out[c.tag] = [out[c.tag]]
                out[c.tag].append(v)
            else:
                out[c.tag] = v
        return out

    def don(el, s):
        if s is None:
            return genel(el)
        t = s.get("type")
        if t == "object":
            out = {}
            for c in el:
                if c.tag in out:
                    raise ValueError("xml: yinelenen eleman <%s>" % c.tag)
                out[c.tag] = don(c, s.get("properties", {}).get(c.tag))
            return out
        if t == "array":
            return [don(c, s.get("items")) for c in el]
        if len(el):
            return genel(el)
        metin_ = (el.text or "")
        if t == "number" and re.fullmatch(r"-?\d+(?:\.\d+)?", metin_.strip()):
            return _sayi_ya_da_metin(metin_.strip(), True)
        return metin_

    if gorev == "t1":
        return [don(o, sema["items"]) for o in kok], uyusmazlik
    return don(kok, sema), uyusmazlik
