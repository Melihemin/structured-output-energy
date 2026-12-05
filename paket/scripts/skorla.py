#!/usr/bin/env python3
"""Model ciktisini puanlar. Tanimlar paket_gorev_listesi.md P1.5-P1.7 ve P3.1-P3.6'ya gore.

Kenar         Basta BOM ve bos satirlar, sonda bosluklar alti formatta esit atilir (satir ici girinti korunur).
Yinelenen     Ayni nesnede ayni anahtar iki kez: alti formatta ayristirma hatasi (TOML spesifikasyonu, TOON --strict ve YAML 1.1
              spesifikasyonu zaten reddeder; JSON RFC 8259 davranisi belirsiz sayar). Ekip karari, 2 Aralik 2026.
TONL kapsami  Resmi cozucu taninmayan satirlari sessizce atlayabiliyor (diger formatlar hata verir); yapi satirlari
              disindaki her satirin degerleri cozulmus veride olmali, yoksa ayristirma hatasi (ekip karari, 1 Aralik 2026).
Cit (O5)      Tek kod citi soyulur (fenced=1). Cit disinda metin, cift cit veya ortada cit: tum puanlar 0 (fence_error=1).
Ayristirma    6 resmi ayristirici (TONL/TOON --strict). Sonuc bos olmayan esleme/dizi olmali (parse_ok).
              YAML/TOML yerel tarihleri ISO metne cevrilir (type_exact=0 olur). yaml_flow bayragi tutulur.
Sarmalayici   Kok sarmalayici soyulur; gorevin beklenen sarmalayicisindan farkliysa wrapper_mismatch=1.
Sema          JSON Schema Draft 2020-12; kokte fazladan anahtar reddedilir, kayit ici fazladan alan KABUL edilir.
              schema_err siniflari: eksik_alan, tip, fazladan_kok_anahtari, desen, oge_sayisi.
valid_strict  (BIRINCIL, danisman karari 1 Aralik) parse_ok VE sema (native tipli formatlarda YEREL tiplerle: JSON, YAML, TOML,
              TONL, TOON; XML tip tasimadigi icin cast edilebilirlige gore) VE sarmalayici uyumu (XML kok etiketi, TOML tablo adi,
              genel sarmalayici). Sarmalayici adlari istemde acikca verilir.
valid_lenient (duyarlilik analizi) parse_ok VE sema, tipler sema tipine CAST edildikten sonra (sayisal metin -> sayi, sayi -> metin)
              ve sarmalayici uyumsuzlugu GORMEZDEN gelinerek. Kokte fazla anahtar, eksik alan, desen, oge sayisi yine gecersiz yapar.
Alan skoru    Duzlestirilmis (yol, deger) ciftleri uzerinden P/R/F1. Eslesme: t1 kayitlari `name`, t2 `specs` `name`,
              t3 `forecast` `date` ile; kalan listeler (alerts) KONUMSAL. Karsilastirma sema tipine cast sonrasi
              (1349 = 1349.0 = "1349"); cast gerektiren alan sayisi type_exact bayragina yansir, F1'i etkilemez.
              field_f1_raw = cast sonrasi ham F1 (her zaman hesaplanir); field_f1 = valid_strict ise raw, degilse 0;
              field_f1_lenient = valid_lenient ise raw, degilse 0.
              Fazla alan alan kesinligini dusurur (O6). Metin normalizasyonu: Unicode NFC, kenar bosluklari silinir,
              ic bosluklar tek bosluga iner, buyuk/kucuk harf korunur.
key_score     Anahtar yollari kumesi uzerinden F1 (liste ogeleri `[]` ile birlestirilir). gcs_key buna dayanir.
TED           ted_acc = max(0, 1 - TED(tahmin, altin) / TED(bos, altin)); TED(bos, altin) = altin agacin dugum sayisi.
              Nesne anahtar sirasi onemsiz, dizi sirasi onemli. Kutuphane zss (Zhang-Shasha, birim maliyet);
              plan APTED diyor, ikisi de ayni kesin TED'i verir.
GCS           gcs = 0,2 * valid_strict + 0,8 * field_f1 ;  gcs_lenient = 0,2 * valid_lenient + 0,8 * field_f1_lenient.
              gcs_key (strict) ve gcs_key_lenient ayni formul, key_score ile.

Kutuphane: skorla(ham_metin, format, gorev, referans_veri) -> dict
"""
import datetime
import json
import os
import re
import sys
import tomllib
import unicodedata
import xml.etree.ElementTree as ET

import yaml
import zss
from jsonschema import Draft202012Validator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak

ESLESTIRME = {"t1": {"": "name"}, "t2": {"specs": "name"}, "t3": {"forecast": "date"}}
UZANTI = {"json": ".json", "yaml": ".yaml", "toml": ".toml", "xml": ".xml", "tonl": ".tonl", "toon": ".toon"}
SEMA_SINIFI = {"required": "eksik_alan", "type": "tip", "additionalProperties": "fazladan_kok_anahtari",
               "pattern": "desen", "minItems": "oge_sayisi", "maxItems": "oge_sayisi"}


# ── cit ──────────────────────────────────────────────────────────────────────
def cit_ayir(ham):
    """-> (govde, fenced, fence_error)"""
    s = ham.strip()
    if "```" not in s:
        return ham, 0, 0
    m = re.fullmatch(r"```[A-Za-z0-9_+\-]*[ \t]*\n(.*?)\n?```", s, re.S)
    if m and "```" not in m.group(1):
        return m.group(1) + "\n", 1, 0
    return ham, 0, 1


# ── normalizasyon ────────────────────────────────────────────────────────────
def norm_metin(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()


def tarihleri_cevir(v):
    """YAML/TOML yerel tarih nesnelerini ISO metne cevirir. Doner: (veri, cevrilen_sayisi)."""
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat(), 1
    if isinstance(v, dict):
        out, n = {}, 0
        for k, x in v.items():
            out[str(k)], c = tarihleri_cevir(x)
            n += c
        return out, n
    if isinstance(v, list):
        out, n = [], 0
        for x in v:
            y, c = tarihleri_cevir(x)
            out.append(y)
            n += c
        return out, n
    return v, 0


def sayi_metni(x):
    if isinstance(x, float) and x == int(x):
        return str(int(x))
    return str(x)


def yaprak_norm(v):
    return norm_metin(v) if isinstance(v, str) else v


def duzlestir(veri, gorev):
    """veri -> {yol: deger}. Eslestirme anahtarli listelerde ogeler anahtar degeriyle, digerleri konumla adreslenir."""
    esl = ESLESTIRME[gorev]
    cikti = {}

    def ekle(yol, deger):
        y, n = yol, 1
        while y in cikti:                       # yinelenen anahtar: fazlaliklar ayri sayilir (eslesmeyen kayit = hata)
            n += 1
            y = "%s#%d" % (yol, n)
        cikti[y] = deger

    def yuru(v, yol):
        if isinstance(v, dict):
            if not v:
                ekle(yol + "{}", True)
            for k, x in v.items():
                yuru(x, "%s.%s" % (yol, k) if yol else str(k))
        elif isinstance(v, list):
            anahtar = esl.get(yol)
            if not v:
                ekle(yol + "[]", True)
            for i, x in enumerate(v):
                if isinstance(x, dict) and anahtar and isinstance(x.get(anahtar), (str, int, float)) and not isinstance(x.get(anahtar), bool):
                    yuru(x, "%s[%s]" % (yol, yaprak_norm(x[anahtar]) if isinstance(x[anahtar], str) else sayi_metni(x[anahtar])))
                else:
                    yuru(x, "%s[%d]" % (yol, i))             # konumsal
        else:
            ekle(yol or "$", yaprak_norm(v))

    yuru(veri, "")
    return cikti


def tur(v):
    return "bool" if isinstance(v, bool) else "sayi" if isinstance(v, (int, float)) else "metin" if isinstance(v, str) else "diger"


def esit_cast(g, p):
    """Altin degere gore tahmini sema tipine cast ederek karsilastirir. Doner: (esit, cast_gerekti)."""
    tg, tp = tur(g), tur(p)
    if tg == tp:
        return (g == p), False
    if tg == "sayi" and tp == "metin":
        try:
            return float(p.strip()) == float(g), True
        except ValueError:
            return False, True
    if tg == "metin" and tp == "sayi":
        return norm_metin(sayi_metni(p)) == g, True
    return False, True


def alan_skor(gd, pd):
    tp = cast = 0
    for y, g in gd.items():
        if y in pd:
            e, c = esit_cast(g, pd[y])
            if e:
                tp += 1
                cast += int(c)
    fp, fn = len(pd) - tp, len(gd) - tp
    pr = tp / (tp + fp) if tp + fp else 1.0
    rc = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 1.0
    return {"precision": pr, "recall": rc, "f1": f1, "tp": tp, "fp": fp, "fn": fn, "cast_gereken": cast}


def anahtar_yollari(veri):
    out = set()

    def yuru(v, yol):
        if isinstance(v, dict):
            for k, x in v.items():
                y = "%s.%s" % (yol, k) if yol else str(k)
                out.add(y)
                yuru(x, y)
        elif isinstance(v, list):
            for x in v:
                yuru(x, yol + "[]")
    yuru(veri, "")
    return out


def anahtar_skoru(g, p):
    a, b = anahtar_yollari(g), anahtar_yollari(p)
    if not a and not b:
        return 1.0
    tp = len(a & b)
    return 2 * tp / (2 * tp + len(b - a) + len(a - b))


def agac(v):
    if isinstance(v, dict):
        n = zss.Node("{}")
        for k, x in sorted(v.items(), key=lambda kv: str(kv[0])):    # nesne anahtar sirasi anlam tasimaz
            kn = zss.Node("k:" + str(k))
            kn.addkid(agac(x))
            n.addkid(kn)
        return n
    if isinstance(v, list):
        n = zss.Node("[]")
        for x in v:
            n.addkid(agac(x))
        return n
    return zss.Node("v:" + json.dumps(yaprak_norm(v), ensure_ascii=False))


def dugum_sayisi(n):
    return 1 + sum(dugum_sayisi(c) for c in zss.Node.get_children(n))


def ted_acc(g, p):
    a, b = agac(g), agac(p)
    d = zss.simple_distance(a, b, zss.Node.get_children, zss.Node.get_label, lambda x, y: 0 if x == y else 1)
    return d, max(0.0, 1 - d / dugum_sayisi(a))


# ── ayristirma ve sarmalayici ────────────────────────────────────────────────
def yaml_flow_var(metin):
    kok = yaml.compose(metin)
    yigin = [kok] if kok is not None else []
    while yigin:
        n = yigin.pop()
        if getattr(n, "flow_style", None) is True:
            return True
        if isinstance(n, yaml.SequenceNode):
            yigin.extend(n.value)
        elif isinstance(n, yaml.MappingNode):
            for k, v in n.value:
                yigin.extend([k, v])
    return False


def tonl_kapsam_denetimi(govde, veri):
    """TONL cozucusu taninmayan satirlari (sondaki aciklama, 'Note: ...' gibi) hata vermeden atlayabiliyor; diger bes format
    bu durumda hata verir ya da fazla alan sayar. Simetri icin: yapi satirlari (yonerge, baslik) disindaki her satirin
    degerleri cozulmus veride bulunmali; bulunmayan icerik 'sessiz dusme' sayilir ve ayristirma hatasi verilir.
    Resmi cozucunun DOGRU okudugu her bicim (ornegin girintisiz tablo satirlari) kabul edilir (ekip karari, 1 Aralik 2026)."""
    import csv as _csv
    degerler = set()

    def topla(x):
        if isinstance(x, dict):
            for k_, y in x.items():
                topla(y)
        elif isinstance(x, list):
            for y in x:
                topla(y)
        elif isinstance(x, bool):
            degerler.add(str(x).lower())
        elif isinstance(x, (int, float)):
            degerler.add(sayi_metni(x))
        elif isinstance(x, str):
            degerler.add(norm_metin(x))
    topla(veri)

    def parcala(metin):
        return [norm_metin(p).strip('"') for p in next(_csv.reader([metin], skipinitialspace=True))]

    for s_no, satir in enumerate(govde.split("\n"), 1):
        t = satir.strip()
        if not t or t.startswith("#") or (t.endswith(":") and not t.endswith("::")):
            continue                                            # bos, yonerge/yorum, baslik ('ad{..}:', 'ad[n]:', 'ad:')
        if ": " in t:
            anahtar, deger = t.split(": ", 1)
            parcalar = parcala(deger) if re.search(r"\[\d+\]$", anahtar.strip()) else [norm_metin(deger).strip('"')]
        else:
            parcalar = parcala(t)                               # tablo satiri
        eksik = [p for p in parcalar if p and p not in degerler]
        if eksik:
            raise ValueError("tonl: satir %d icerigi cozulmus veride yok (sessiz dusme): %r" % (s_no, t[:60]))


def _json_tekil(ciftler):
    gorulen = set()
    for k_, _ in ciftler:
        if k_ in gorulen:
            raise ValueError("json: yinelenen anahtar %r" % k_)
        gorulen.add(k_)
    return dict(ciftler)


class _YamlTekilYukleyici(yaml.SafeLoader):
    """YAML 1.1 eslemede anahtarlarin tekil olmasini ister; PyYAML yinelenen anahtarda sessizce sonuncuyu alir."""


def _yaml_esleme(loader, node, deep=False):
    gorulen = set()
    for k_node, _ in node.value:
        k_ = loader.construct_object(k_node, deep=deep)
        if k_ in gorulen:
            raise ValueError("yaml: yinelenen anahtar %r" % (k_,))
        gorulen.add(k_)
    return loader.construct_mapping(node, deep=deep)


_YamlTekilYukleyici.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _yaml_esleme)


def tonl_yinelenen_anahtar(govde):
    """Ayni ust blok altinda ayni anahtar iki kez yaziliysa hata. (TOML ve TOON resmi araclari zaten reddeder;
    JSON, YAML, XML ve TONL cozuculeri sessizce sonuncuyu alir. Simetri icin alti formatta ayristirma hatasi.)"""
    seviyeler = {}                                       # girinti -> o bloktaki anahtarlar
    for s_no, satir in enumerate(govde.split("\n"), 1):
        if not satir.strip() or satir.lstrip().startswith("#"):
            continue
        m = re.match(r"^([ \t]*)([A-Za-z_][\w]*)(?:\[\d+\])?(?:\{[^}]*\})?:", satir)
        if not m:
            continue                                     # tablo satiri
        girinti = len(m.group(1).expandtabs(2))
        for g in [g for g in seviyeler if g > girinti]:
            del seviyeler[g]                             # alt bloklar kapandi
        kume = seviyeler.setdefault(girinti, set())
        if m.group(2) in kume:
            raise ValueError("tonl: yinelenen anahtar %r (satir %d)" % (m.group(2), s_no))
        kume.add(m.group(2))
        for g in [g for g in seviyeler if g > girinti]:
            del seviyeler[g]


def ayristir(govde, fmt, gorev, sema):
    """-> (yerel_veri, xml_kok_uyusmazligi, yaml_flow). Hata: ValueError. Yinelenen anahtar alti formatta hatadir."""
    if fmt == "json":
        return json.loads(govde, object_pairs_hook=_json_tekil), False, False
    if fmt == "yaml":
        return yaml.load(govde, Loader=_YamlTekilYukleyici), False, yaml_flow_var(govde)
    if fmt == "toml":
        return tomllib.loads(govde), False, False
    if fmt == "xml":
        try:
            v, wm = ortak.xml_coz_serbest(govde, gorev, sema)
        except ET.ParseError as e:
            raise ValueError("xml: %s" % e)
        return v, wm, False
    if fmt == "tonl":
        tonl_yinelenen_anahtar(govde)
        veri = ortak.tonl_coz_metin(govde)
        tonl_kapsam_denetimi(govde, veri)
        return veri, False, False
    if fmt == "toon":
        gecici = ortak._gecici_yaz(govde, ".toon")
        try:
            return ortak.toon_coz(gecici), False, False
        finally:
            os.remove(gecici)
    raise ValueError(fmt)


def sarmalayici_soy(veri, gorev, sema, fmt):
    """Tek anahtarli kok sarmalayiciyi soyar. Doner: (veri, wrapper_mismatch)."""
    if isinstance(veri, dict) and len(veri) == 1:
        k, v = next(iter(veri.items()))
        if gorev == "t1" and isinstance(v, list):
            return v, not (fmt == "toml" and k == ortak.TOML_SARMALA_T1)   # TOML t1'in beklenen sarmalayicisi `person`
        if gorev != "t1" and k not in sema["properties"] and isinstance(v, dict):
            return v, True
    return veri, False


def cast_sema(v, sema):
    """Veriyi sema tipine cast eder (yalniz valid_lenient icin): sayisal metin -> sayi, sayi -> metin."""
    t = sema.get("type")
    if t == "object" and isinstance(v, dict):
        return {k: (cast_sema(x, sema["properties"][k]) if k in sema.get("properties", {}) else x) for k, x in v.items()}
    if t == "array" and isinstance(v, list):
        return [cast_sema(x, sema["items"]) if "items" in sema else x for x in v]
    if t == "number" and isinstance(v, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", v.strip()):
        return int(v) if re.fullmatch(r"-?\d+", v.strip()) else float(v)
    if t == "string" and isinstance(v, (int, float)) and not isinstance(v, bool):
        return sayi_metni(v)
    return v


def sifir(**ek):
    d = {"parse_ok": 0, "schema_ok": 0, "schema_err": [], "wrapper_mismatch": 0, "fenced": 0, "fence_error": 0,
         "yaml_flow": 0, "type_exact": 0, "valid_strict": 0, "valid_lenient": 0, "field_precision": 0.0, "field_recall": 0.0,
         "field_f1_raw": 0.0, "field_f1": 0.0, "field_f1_lenient": 0.0, "key_score": 0.0, "gcs": 0.0, "gcs_lenient": 0.0,
         "gcs_key": 0.0, "gcs_key_lenient": 0.0, "ted": None, "ted_acc": 0.0, "tp": 0, "fp": 0, "fn": 0, "notlar": []}
    d.update(ek)
    return d


def kenar_temizle(metin):
    """Basta BOM ve bos satirlari, butun belgenin ortak girintisini ve ilk satirin girintisini, sonda bosluklari atar
    (alti formatta ESIT). Satirlar arasi GORELI girintiye dokunmaz (YAML ve TOON'da anlam tasir).
    Ek neden (2 Aralik): XML bildirimden once bosluga, TOON ise girintili kok satirina izin vermiyor; diger formatlar umursamiyor.
    Neden: XML ayristiricisi bildirimden once bos satira izin vermez; temizlenmezse cevaba bos satirla baslayan model
    yalnizca XML'de sifir alirdi (formata ozgu yanlilik; ekip karari, 1 Aralik 2026)."""
    import textwrap
    metin = metin.lstrip("\ufeff")
    metin = re.sub(r"\A(?:[ \t]*\r?\n)+", "", metin)
    dolu = [l for l in metin.split("\n") if l.strip()]
    if dolu:
        girinti = lambda l: len(l) - len(l.lstrip(" \t"))          # noqa: E731
        ortak_g = min(girinti(l) for l in dolu)
        if ortak_g > 0 and girinti(dolu[0]) == ortak_g:
            metin = textwrap.dedent(metin)    # butun belge ayni miktarda kaymis: ortak girinti atilir (goreli girinti korunur)
    metin = metin.lstrip(" \t")              # yalniz ilk satir girintiliyse yalniz o satirin girintisi atilir
    return metin.rstrip() + "\n"


def skorla(ham, fmt, gorev, referans):
    sema = ortak.sema_yukle(gorev)
    ham = kenar_temizle(ham)
    govde, fenced, fence_error = cit_ayir(ham)
    if fence_error:
        return sifir(fence_error=1, notlar=["cit disi metin, cift cit veya ortada cit: tum puanlar 0"])
    try:
        veri, xml_wm, yflow = ayristir(govde, fmt, gorev, sema)
    except Exception as e:                       # noqa: BLE001
        return sifir(fenced=fenced, notlar=["ayristirma hatasi: %s" % str(e)[:160]])
    veri, n_tarih = tarihleri_cevir(veri)
    veri, wm = sarmalayici_soy(veri, gorev, sema, fmt)
    wm = bool(wm or xml_wm)
    if not isinstance(veri, (dict, list)) or len(veri) == 0:
        return sifir(fenced=fenced, yaml_flow=int(yflow), wrapper_mismatch=int(wm),
                     notlar=["ayristirma sonucu bos veya esleme/dizi degil"])
    notlar = []
    hatalar = list(Draft202012Validator(sema).iter_errors(veri))
    siniflar = sorted({SEMA_SINIFI.get(e.validator, str(e.validator)) for e in hatalar})
    schema_ok = not hatalar
    if hatalar:
        notlar.append("sema: " + hatalar[0].message[:140])
    if wm:
        notlar.append("wrapper_mismatch: sarmalayici beklenenden farkli")
    valid = int(schema_ok and not wm)                       # valid_strict
    lenient_hatalar = list(Draft202012Validator(sema).iter_errors(cast_sema(veri, sema)))
    valid_lenient = int(not lenient_hatalar)                # cast sonrasi sema, sarmalayici gormezden gelinir
    g = referans
    gd, pd = duzlestir(g, gorev), duzlestir(veri, gorev)
    a = alan_skor(gd, pd)
    ks = anahtar_skoru(g, veri)
    d, ta = ted_acc(g, veri)
    f1 = a["f1"] if valid else 0.0
    f1_len = a["f1"] if valid_lenient else 0.0
    return {"parse_ok": 1, "schema_ok": int(schema_ok), "schema_err": siniflar, "wrapper_mismatch": int(wm),
            "fenced": fenced, "fence_error": 0, "yaml_flow": int(yflow),
            "type_exact": int(a["cast_gereken"] == 0 and n_tarih == 0), "valid_strict": valid, "valid_lenient": valid_lenient,
            "field_precision": a["precision"], "field_recall": a["recall"], "field_f1_raw": a["f1"], "field_f1": f1,
            "field_f1_lenient": f1_len, "key_score": ks, "gcs": 0.2 * valid + 0.8 * f1, "gcs_lenient": 0.2 * valid_lenient + 0.8 * f1_len,
            "gcs_key": 0.2 * valid + 0.8 * (ks if valid else 0.0), "gcs_key_lenient": 0.2 * valid_lenient + 0.8 * (ks if valid_lenient else 0.0),
            "ted": d, "ted_acc": ta, "tp": a["tp"], "fp": a["fp"], "fn": a["fn"], "notlar": notlar}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Tek bir cikti dosyasini puanla")
    ap.add_argument("cikti")
    ap.add_argument("--format", required=True, choices=list(UZANTI))
    ap.add_argument("--gorev-id", required=True, help="orn. t1_1")
    a_ = ap.parse_args()
    ref = json.load(open(os.path.join(ortak.KOK, "altin", a_.gorev_id + ".json"), encoding="utf-8"))
    print(json.dumps(skorla(open(a_.cikti, encoding="utf-8").read(), a_.format, a_.gorev_id[:2], ref), indent=1, ensure_ascii=False))
