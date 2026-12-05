#!/usr/bin/env python3
"""Kosu ciktilarini puanlar (paket/scripts/skorla.py) ve pilot incelemesi icin ozet uretir. Kosudan ayri calisir; tekrar tekrar
calistirilabilir (ham ciktilar degismez, puanlar yeniden hesaplanir).

Girdi: kosular/<plan>/kayitlar.jsonl (her kosunun SON "tamam" denemesi) ve ham/<kosu>_d<n>.cevap.txt (yalniz type = message metni;
dusunme metni puanlamaya karismaz).
Cikti: puanlar.csv (kosu basina butun puan alanlari + enerji ozeti), inceleme.md (gecersiz ciktilar: hata notu ve ciktinin basi),
ekrana config x format ozeti (valid_strict, valid_lenient, ortalama field_f1, kesilen sayisi).
Kullanim: python3 puanla.py kosular/pilot
"""
import argparse
import csv
import io
import json
import os
import re
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURASI, "paket", "scripts"))
sys.path.insert(0, BURASI)
import enerji as en                              # noqa: E402
import skorla                                    # noqa: E402

ALANLAR = ["parse_ok", "schema_ok", "wrapper_mismatch", "fenced", "fence_error", "yaml_flow", "type_exact", "valid_strict", "valid_lenient",
           "field_precision", "field_recall", "field_f1_raw", "field_f1", "field_f1_lenient", "key_score", "gcs", "gcs_lenient", "ted_acc"]


BASLIK = re.compile(r"^(\s*)([^\s\[\]:]*)\[(\d+)\](\{[^}]*\})?:(.*)$")


def sayilari_duzelt(metin):
    """TOON/TONL: her 'ad[N]...' basligindaki N'yi gercek eleman sayisiyla degistirir (tani amacli; 5 Aralik ekip karari).
    Satir ici dizi ('ad[N]: a,b'): virgulle ayrilan deger sayisi (tirnaklar korunur). Blok ('ad[N]{..}:' ya da 'ad[N]:' altinda
    satirlar): basliktan daha girintili, en az girintili duzeydeki dogrudan alt satir sayisi. Doner: (yeni_metin, degisti_mi)."""
    sat = metin.split("\n")
    g = lambda l: len(l) - len(l.lstrip(" \t"))
    degisti = False
    for i, l in enumerate(sat):
        m = BASLIK.match(l)
        if not m:
            continue
        girinti, ad, n, alanlar, kalan = m.groups()
        if kalan.strip():
            gercek = len(next(csv.reader(io.StringIO(kalan.strip()), skipinitialspace=True)))
        else:
            alt = []
            for l2 in sat[i + 1:]:
                if not l2.strip():
                    continue
                if g(l2) <= len(girinti):
                    break
                alt.append(l2)
            if not alt:
                gercek = 0
            else:
                ci = min(g(x) for x in alt)
                gercek = sum(1 for x in alt if g(x) == ci)
        if gercek != int(n):
            sat[i] = "%s%s[%d]%s:%s" % (girinti, ad, gercek, alanlar or "", kalan)
            degisti = True
    return "\n".join(sat), degisti


def ilk_satir_kaymasi(metin):
    """Tani: ilk dolu satir digerlerinden tam bir bosluk az girintili mi (ana puana etkisi yok; 5 Aralik ekip karari)."""
    dolu = [l for l in metin.lstrip("\ufeff").split("\n") if l.strip()]
    if len(dolu) < 2:
        return 0
    g = lambda l: len(l) - len(l.lstrip(" \t"))
    ilk, kalan = g(dolu[0]), min(g(l) for l in dolu[1:])
    return int(ilk > 0 and ilk == kalan - 1)


def puan_alanlari(p, ham, fmt, gorev, ref):
    """skorla sonucundan puan alanlari + tani sutunlari (puanla.py ve kosu_json.py ayni fonksiyonu kullanir)."""
    d = {k: p.get(k) for k in ALANLAR}
    d["schema_err"] = ";".join(p.get("schema_err") or [])
    d["notlar"] = " | ".join(p.get("notlar") or [])
    # tani (puani degistirmez): TOON/TONL'de bildirilen eleman sayisi ile satir sayisi uyusmazligi (pilot 5 Aralik)
    d["sayim_hatasi"] = int(bool(re.search(r"length mismatch|tabular rows|inline-form values|list items", d["notlar"], re.I)))
    # tani: sayi duzeltilmis gecerlilik (TOON/TONL). Ana puan (valid_strict) DEGISMEZ.
    d["sayi_duzeltilmis_gecerli"] = p.get("valid_strict")
    if fmt in ("toon", "tonl") and not p.get("valid_strict"):
        duz, degisti = sayilari_duzelt(ham)
        if degisti:
            p2 = skorla.skorla(duz, fmt, gorev, ref)
            d["sayi_duzeltilmis_gecerli"] = p2.get("valid_strict")
            if p2.get("valid_strict"):
                d["sayim_hatasi"] = 1
    d["ilk_satir_kaymasi"] = ilk_satir_kaymasi(ham)
    return d


def son_tamamlar(klasor):
    son = {}
    for s in open(os.path.join(klasor, "kayitlar.jsonl"), encoding="utf-8"):
        if s.strip():
            r = json.loads(s)
            if r.get("durum") == "tamam":
                son[r["kosu_id"]] = r
    return son


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("klasor")
    a = ap.parse_args()
    kayit = son_tamamlar(a.klasor)
    satirlar, inceleme = [], []
    for kid in sorted(kayit):
        r = kayit[kid]
        ham = open(os.path.join(a.klasor, r["cevap_dosya"]), encoding="utf-8").read()
        ref = json.load(open(os.path.join(BURASI, "paket", "altin", r["istem"] + ".json"), encoding="utf-8"))
        p = skorla.skorla(ham, r["format"], r["gorev"], ref)
        satir = {"kosu_id": kid, "deneme": r["deneme"], "config": r["config"], "model": r["model"], "dusunme": r["dusunme"], "tekrar": r["tekrar"],
                 "istem": r["istem"], "gorev": r["gorev"], "format": r["format"], "input_tokens": r.get("input_tokens"),
                 "total_output_tokens": r.get("total_output_tokens"), "reasoning_output_tokens": r.get("reasoning_output_tokens"),
                 "kesildi": r.get("kesildi"), "tokens_per_second": r.get("tokens_per_second"), "model_load_s": r.get("model_load_s"),
                 "soguma_sn": r.get("soguma_sn"), "termal_bayrak": r.get("termal_bayrak"), "gpu_dusuk": r.get("gpu_dusuk"),
                 "ekran_paylasimi": r.get("ekran_paylasimi"), "ekran_degisti": r.get("ekran_degisti")}
        satir.update(puan_alanlari(p, ham, r["format"], r["gorev"], ref))
        if r.get("enerji"):
            satir.update(en.duzlestir(r["enerji"]))
        satirlar.append(satir)
        if not p.get("valid_strict"):
            inceleme.append((r, p, ham))
    if not satirlar:
        print("puanlanacak 'tamam' kosu yok")
        return 1
    alanlar = []
    for s in satirlar:
        for k in s:
            if k not in alanlar:
                alanlar.append(k)
    with open(os.path.join(a.klasor, "puanlar.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=alanlar)
        w.writeheader()
        w.writerows(satirlar)
    with open(os.path.join(a.klasor, "inceleme.md"), "w", encoding="utf-8") as f:
        f.write("# Gecersiz ciktilar (valid_strict = 0): %d / %d\n\n" % (len(inceleme), len(satirlar)))
        for r, p, ham in inceleme:
            f.write("## %s (deneme %d)\n\n- valid_lenient %s, parse_ok %s, schema_ok %s, wrapper_mismatch %s, fence_error %s, kesildi %s\n- sema hatalari: %s\n- notlar: %s\n\n```\n%s\n```\n\n" % (
                r["kosu_id"], r["deneme"], p.get("valid_lenient"), p.get("parse_ok"), p.get("schema_ok"), p.get("wrapper_mismatch"), p.get("fence_error"),
                r.get("kesildi"), ", ".join(p.get("schema_err") or []) or "-", " | ".join(p.get("notlar") or []) or "-", ham[:1500].replace("```", "'''")))
    print("%d kosu puanlandi -> %s/puanlar.csv; gecersiz %d -> inceleme.md\n" % (len(satirlar), a.klasor, len(inceleme)))
    grup = {}
    for s in satirlar:
        grup.setdefault((s["config"], s["format"]), []).append(s)
    print("%-5s %-5s %3s %7s %8s %9s %8s %12s %9s" % ("cfg", "fmt", "n", "strict", "lenient", "field_f1", "kesildi", "E_first mWh", "sayi_duz"))
    for (c, f_), g in sorted(grup.items()):
        e = [x.get("E_first_net_mwh") for x in g if x.get("E_first_net_mwh") is not None]
        print("%-5s %-5s %3d %7.2f %8.2f %9.3f %8d %12s %9.2f" % (c, f_, len(g), sum(x["valid_strict"] for x in g) / len(g), sum(x["valid_lenient"] for x in g) / len(g),
              sum(x["field_f1"] for x in g) / len(g), sum(x["kesildi"] or 0 for x in g), ("%.1f" % (sum(e) / len(e))) if e else "-",
              sum(x["sayi_duzeltilmis_gecerli"] for x in g) / len(g)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
