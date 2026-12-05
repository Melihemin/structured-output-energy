#!/usr/bin/env python3
"""Kosu plani ureticisi: hangi yapilandirma, hangi istem, hangi sirada kosulacak. Plan bir kez uretilir ve degismez;
kosu.py yalniz bu dosyayi uygular (ayni tohum -> bayt bayt ayni plan).

Planlar:
  pilot  3 yapilandirma (m04 Qwen3-4B dusunme kapali, m09 Qwen3-4B dusunme acik, m11 R1-7B) x t1_1, t3_1 x 6 format x 1 tekrar = 36 kosu.
         m09 3 Aralik ekip kararıyla eklendi: kapali/acik kol gecisi (sablon degisimi) tam kosudan once gercek akista sinanir.
  pilot2 (5 Aralik) 9 yeni yapilandirma x t1_1, t2_1, t3_1 x 6 format + m04, m11, m09 x t2_1 x 6 format + m04 x t1_1 x 6 (ekran kosulu karsilastirmasi) = 186 kosu.
  tam    12 yapilandirma x 15 girdi x 6 format x 3 tekrar = 3240 kosu. Blok = (yapilandirma, tekrar), 90 kosu.
Blok icinde sira tohumlu rastgele; tam planda blok sirasi da tohumlu rastgele.

Her kosu icin: istem dosyasinin SHA-256'si (donmus listeyle ayni olmali), azami cikti (dusunme acik kollarda 12288,
digerlerinde 4096) ve baglam denetimi: istem_bayt + 256 (sohbet sablonu payi) + azami_cikti <= 16384. Bayt sayisi token
sayisinin ust sinirdir (bayt duzeyli BPE ve bayt geri dususlu SentencePiece'te her token en az 1 bayt); gercek token sayilari
`kosu.py token` ile olculur ve her kosuda kaydedilir.

Kullanim:  python3 plan_uret.py --plan pilot      ->  plan_pilot.json
           python3 plan_uret.py --plan tam        ->  plan_tam.json
"""
import argparse
import csv
import hashlib
import json
import os
import random
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
PAKET = os.path.join(BURASI, "paket")
BAGLAM = 16384
SABLON_PAYI = 256
FORMATLAR = ["json", "yaml", "toml", "xml", "tonl", "toon"]
TOHUM = 20261203


def modeller():
    with open(os.path.join(BURASI, "models.csv"), encoding="utf-8") as f:
        return {r["config_id"]: r for r in csv.DictReader(f)}


def sablon_durumu(r):
    """Qwen3 kollari ayni model dosyasini kullanir; kol sablondaki satirla secilir."""
    if r["checkpoint"].startswith("Qwen3-"):
        return "kapali" if r["thinking"] == "off" else "acik"
    return None


def azami_cikti(r):
    return 12288 if r["thinking"] == "on" else 4096


def dondurma():
    d = json.load(open(os.path.join(PAKET, "istemler", "DONDURMA.json"), encoding="utf-8"))
    if d.get("durum") != "DONDURULDU":
        sys.exit("HATA: istemler dondurulmamis")
    return d


def kosu(r, istem, fmt, tekrar, donuk):
    rel = "istemler/hazir/%s_%s.txt" % (istem, fmt)
    yol = os.path.join(PAKET, rel)
    veri = open(yol, "rb").read()
    sha = hashlib.sha256(veri).hexdigest()
    if donuk["dosyalar"].get(rel) != sha:
        sys.exit("HATA: %s donmus ozetle uyusmuyor" % rel)
    cap = azami_cikti(r)
    if len(veri) + SABLON_PAYI + cap > BAGLAM:
        sys.exit("HATA: %s baglama sigmiyor (%d bayt + %d + %d > %d)" % (rel, len(veri), SABLON_PAYI, cap, BAGLAM))
    return {"kosu_id": "%s-r%d-%s-%s" % (r["config_id"], tekrar, istem, fmt), "config": r["config_id"], "tekrar": tekrar,
            "istem": istem, "gorev": istem[:2], "format": fmt, "istem_dosya": rel, "istem_sha256": sha, "istem_bayt": len(veri),
            "max_output_tokens": cap}


def blok(r, tekrar, istemler, rng, donuk, no):
    k = [kosu(r, i, f, tekrar, donuk) for i in istemler for f in FORMATLAR]
    rng.shuffle(k)
    return {"blok": "B%02d" % no, "config": r["config_id"], "model": r["lmstudio_key"], "checkpoint": r["checkpoint"],
            "dusunme": r["thinking"], "sablon": sablon_durumu(r), "tekrar": tekrar, "kosular": k}


def uret(plan, tohum):
    m = modeller()
    donuk = dondurma()
    rng = random.Random(tohum)
    if plan == "pilot":
        cfg, istemler, tekrarlar = ["m04", "m11", "m09"], ["t1_1", "t3_1"], [1]
        cift = [(c, t) for c in cfg for t in tekrarlar]
    elif plan == "pilot2":
        # 5 Aralik ekip karari: her yapilandirma, her gorev ve her format tam kosudan once en az bir kez kosulsun.
        # Pilotta denenmis 3 yapilandirmaya yalniz gorev 2 eklenir. Qwen3-8B ve 14B bloklari once: en cok bilinmeyen onlarda.
        yeni = ["m07", "m12", "m08", "m10", "m05", "m06", "m01", "m02", "m03"]
        eski = ["m04", "m11", "m09"]
        bloklar = []
        for n, c in enumerate(yeni + eski, 1):
            ist = ["t1_1", "t2_1", "t3_1"] if c in yeni else ["t2_1"]
            if c == "m04":                       # pilotta (ekran paylasimi acik) kosulan t1_1 tekrar: ekran kapali kosulla karsilastirma
                ist = ["t1_1", "t2_1"]
            bloklar.append(blok(m[c], 1, ist, rng, donuk, n))
        return {"plan": plan, "tohum": tohum, "baglam": BAGLAM, "parallel": 1, "istem_dondurma_ozeti": donuk["toplam_ozet_sha256"],
                "istek_govdesi": {"temperature": 0, "repeat_penalty": 1.0, "store": False, "stream": True},
                "kosu_sayisi": sum(len(b["kosular"]) for b in bloklar), "bloklar": bloklar}
    else:
        cfg = sorted(m)
        istemler = ["t%d_%d" % (g, i) for g in (1, 2, 3) for i in range(1, 6)]
        tekrarlar = [1, 2, 3]
        cift = [(c, t) for c in cfg for t in tekrarlar]
        rng.shuffle(cift)
    bloklar = [blok(m[c], t, istemler, rng, donuk, n) for n, (c, t) in enumerate(cift, 1)]
    return {"plan": plan, "tohum": tohum, "baglam": BAGLAM, "parallel": 1, "istem_dondurma_ozeti": donuk["toplam_ozet_sha256"],
            "istek_govdesi": {"temperature": 0, "repeat_penalty": 1.0, "store": False, "stream": True},
            "kosu_sayisi": sum(len(b["kosular"]) for b in bloklar), "bloklar": bloklar}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, choices=["pilot", "pilot2", "tam"])
    ap.add_argument("--tohum", type=int, default=TOHUM)
    ap.add_argument("--cikti")
    a = ap.parse_args()
    p = uret(a.plan, a.tohum)
    yol = a.cikti or os.path.join(BURASI, "plan_%s.json" % a.plan)
    metin = json.dumps(p, ensure_ascii=False, indent=1)
    open(yol, "w", encoding="utf-8").write(metin)
    print("%s: %d blok, %d kosu, ozet %s" % (yol, len(p["bloklar"]), p["kosu_sayisi"], hashlib.sha256(metin.encode()).hexdigest()[:12]))
    for b in p["bloklar"][:40]:
        print("  %s %s %-28s dusunme=%-3s sablon=%-6s tekrar %d  %d kosu" % (b["blok"], b["config"], b["model"], b["dusunme"], b["sablon"], b["tekrar"], len(b["kosular"])))


if __name__ == "__main__":
    main()
