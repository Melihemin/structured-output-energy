#!/usr/bin/env python3
"""Kosu basina enerji: powermetrics kaydi (plist) + istemci olay zamanlari -> pencere enerjileri.

Pencereler (hepsi istemci saatiyle; powermetrics ornek zamanlari ayni saatte, enerji_dogrula.load_samples hizalar):
  toplam   [t_gonder, t_bitis]               istegin tamami (chat.end'e kadar)
  prefill  [t_pp_bas, t_ilk]                  istem isleme: prompt_processing.start -> ilk token (yoksa t_gonder -> t_ilk)
  decode   [t_ilk, t_son]                     ilk token -> son token (dusunme + cevap)
  dusunme  [t_ilk_dusunme, t_dusunme_son]      yalniz dusunme olan kosularda
  cevap    [t_ilk_cevap, t_son_cevap]          message.delta penceresi
Her pencere icin: brut mWh (enerji alanlari toplami, A), ortalama birlesik guc x sure (B, birim denetimi), bilesenler (cpu/gpu/ane),
NET mWh = brut - blok basi bosta gucu x sure (bilesen bazinda; negatifse 0 ve not), kapsama orani, termal durumlar.
E_first (ep.py) = prefill + decode net enerjisi (ekip karari 1 Aralik).

Kullanim:
  python3 enerji.py --self-test
  python3 enerji.py kosular/pilot_<zaman>            (kayitlar.jsonl ve pm/ dosyalarindan butun enerjileri yeniden hesaplar -> enerji.csv)
"""
import argparse
import csv
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enerji_dogrula as ed                      # noqa: E402

BILESEN = ed.COMPONENTS
GPU_ESIK_W = 1.0                                  # yukleme_sonrasi_test.py ile ayni GPU etkinlik esigi


def bosta_taban(samples, a, b):
    w = ed.window_stats(samples, a, b)
    if w["covered_s"] <= 0:
        return None
    return {"sure_sn": round(w["covered_s"], 2), "ornek": w["n"],
            "bilesen_mw": {c: w["energy_mj"][c] / w["covered_s"] for c in BILESEN},
            "birlesik_mw": w["mean_combined_mw"],
            "termal": sorted({str(s["thermal"]) for s in samples if a <= s["end"] <= b and s["thermal"] is not None})}


def pencere(samples, a, b, bosta=None):
    if a is None or b is None or b <= a:
        return None
    w = ed.window_stats(samples, a, b)
    sure = b - a
    if w["n"] == 0:
        return {"sure_sn": round(sure, 3), "ornek": 0, "kapsama": 0.0, "brut_mwh": None, "net_mwh": None, "not": "pencerede ornek yok"}
    cov = w["covered_s"]
    brut_mj = sum(w["energy_mj"].values())
    a_mwh = brut_mj / 3600.0
    b_mwh = w["mean_combined_mw"] / 1000.0 * cov / 3.6
    r = {"sure_sn": round(sure, 3), "ornek": w["n"], "kapsama": round(cov / sure, 4),
         "brut_mwh": round(a_mwh, 4), "B_mwh": round(b_mwh, 4), "oran_A_B": round(a_mwh / b_mwh, 4) if b_mwh else None,
         "bilesen_mwh": {c.replace("_energy", ""): round(w["energy_mj"][c] / 3600.0, 4) for c in BILESEN},
         "ortalama_w": round(w["mean_combined_mw"] / 1000.0, 3), "net_mwh": None, "not": ""}
    if bosta:
        net = sum(w["energy_mj"][c] - bosta["bilesen_mw"][c] * cov for c in BILESEN)
        if net < 0:
            r["not"] = "net negatif, 0 alindi"
            net = 0.0
        r["net_mwh"] = round(net / 3600.0, 4)
    r["termal"] = sorted({str(s["thermal"]) for s in samples if a <= s["end"] <= b + 0.2 and s["thermal"] is not None})
    return r


def kosu_enerjisi(samples, z, bosta=None):
    """z: zaman sozlugu (t_gonder, t_pp_bas, t_pp_son, t_ilk, t_son, t_bitis, t_ilk_dusunme, t_dusunme_son, t_ilk_cevap, t_son_cevap)."""
    g = z.get
    pp_bas = g("t_pp_bas") or g("t_gonder")
    out = {"toplam": pencere(samples, g("t_gonder"), g("t_bitis"), bosta),
           "prefill": pencere(samples, pp_bas, g("t_ilk"), bosta),
           "decode": pencere(samples, g("t_ilk"), g("t_son"), bosta),
           "dusunme": pencere(samples, g("t_ilk_dusunme"), g("t_dusunme_son"), bosta),
           "cevap": pencere(samples, g("t_ilk_cevap"), g("t_son_cevap"), bosta)}
    a_, b_ = g("t_gonder"), g("t_bitis")
    if a_ and b_:
        etkin = [s for s in samples if s["start"] < b_ and s["end"] > a_ and s["energy"]["gpu_energy"] / s["elapsed"] / 1000.0 > GPU_ESIK_W]
        out["pre_gpu_sn"] = round(max(0.0, min(s["start"] for s in etkin) - a_), 3) if etkin else None
        fr = [s["gpu_freq_mhz"] for s in samples if g("t_ilk") and g("t_son") and g("t_ilk") <= s["end"] <= g("t_son") and s.get("gpu_freq_mhz") is not None]
        out["gpu_mhz_decode"] = round(sum(fr) / len(fr)) if fr else None
    p, d = out["prefill"], out["decode"]
    out["E_first_net_mwh"] = round(p["net_mwh"] + d["net_mwh"], 4) if (p and d and p.get("net_mwh") is not None and d.get("net_mwh") is not None) else None
    out["E_first_brut_mwh"] = round(p["brut_mwh"] + d["brut_mwh"], 4) if (p and d and p.get("brut_mwh") is not None and d.get("brut_mwh") is not None) else None
    return out


def soguma_durumu(samples, simdi, bosta_birlesik_mw, pencere_sn=5.0, esik=1.10):
    """Son pencere_sn saniyenin ortalama birlesik gucu bosta tabaninin esik katini asmiyor mu, termal Nominal mi."""
    son = [s for s in samples if simdi - pencere_sn <= s["end"] <= simdi]
    if len(son) < 3:
        return False, None, None
    mw = sum(s["combined_mw"] * s["elapsed"] for s in son) / sum(s["elapsed"] for s in son)
    termal = son[-1]["thermal"]
    ok = (bosta_birlesik_mw is None or mw <= esik * bosta_birlesik_mw) and (termal in (None, "Nominal"))
    return ok, mw, termal


def soguma_esigi(bosta_mw, esik=1.10, pay_mw=0.0):
    return max(esik * bosta_mw, bosta_mw + pay_mw)


def soguma_son(kayitlar, bosta_birlesik_mw, pencere_sn=5.0, esik=1.10, pay_mw=0.0):
    """Zaman damgasiz soguma denetimi: sondan geriye ornek surelerini toplayarak son pencere_sn saniyenin ortalama gucu.
    kayitlar: [{combined_mw, elapsed, thermal}]. Doner: (tamam_mi, ortalama_mw, son_termal)."""
    son, top = [], 0.0
    for k in reversed(kayitlar):
        son.append(k)
        top += k["elapsed"]
        if top >= pencere_sn:
            break
    if top < pencere_sn * 0.9:
        return False, None, None
    mw = sum(k["combined_mw"] * k["elapsed"] for k in son) / top
    termal = son[0]["thermal"]
    ok = (bosta_birlesik_mw is None or mw <= soguma_esigi(bosta_birlesik_mw, esik, pay_mw)) and termal in (None, "Nominal")
    return ok, mw, termal


DUZ = [("toplam", "brut_mwh"), ("toplam", "net_mwh"), ("prefill", "net_mwh"), ("decode", "net_mwh"), ("dusunme", "net_mwh"),
       ("cevap", "net_mwh"), ("toplam", "ortalama_w"), ("toplam", "kapsama"), ("toplam", "oran_A_B")]


def duzlestir(e):
    r = {"E_first_net_mwh": e.get("E_first_net_mwh"), "E_first_brut_mwh": e.get("E_first_brut_mwh"), "pre_gpu_sn": e.get("pre_gpu_sn"), "gpu_mhz_decode": e.get("gpu_mhz_decode")}
    for p, k in DUZ:
        r["%s_%s" % (p, k)] = (e.get(p) or {}).get(k)
    r["termal"] = ",".join((e.get("toplam") or {}).get("termal", []))
    return r


def yeniden_hesapla(klasor):
    kayit = [json.loads(s) for s in open(os.path.join(klasor, "kayitlar.jsonl"), encoding="utf-8") if s.strip()]
    bloklar = {}
    p = os.path.join(klasor, "bloklar.jsonl")
    if os.path.exists(p):
        for s in open(p, encoding="utf-8"):
            if s.strip():
                b = json.loads(s)
                bloklar[b["blok_kimligi"]] = b
    satirlar = []
    for k in kayit:
        if k.get("durum") != "tamam" or not k.get("pm_dosya"):
            continue
        samples, _ = ed.load_samples(os.path.join(klasor, k["pm_dosya"]))
        bosta = (bloklar.get(k["blok_kimligi"]) or {}).get("bosta_bas")
        e = kosu_enerjisi(samples, k["zaman"], bosta)
        satirlar.append(dict({"kosu_id": k["kosu_id"], "deneme": k["deneme"], "config": k["config"], "format": k["format"], "istem": k["istem"]}, **duzlestir(e)))
    yol = os.path.join(klasor, "enerji.csv")
    if satirlar:
        with open(yol, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(satirlar[0]))
            w.writeheader()
            w.writerows(satirlar)
    print("%d kosu yeniden hesaplandi -> %s" % (len(satirlar), yol))


def self_test():
    d = tempfile.mkdtemp()
    yol = os.path.join(d, "pm.plist")
    t0 = 1_800_000_000.0
    g0, g1 = ed.synth(yol, t0, idle_s=10, gen_s=20, idle_mw=(300, 100, 0), gen_mw=(3000, 9000, 0))
    s, _ = ed.load_samples(yol)
    b = bosta_taban(s, t0 + 1, t0 + 9)
    ok = []
    ok.append(("bosta birlesik ~400 mW", abs(b["birlesik_mw"] - 400) < 1))
    z = {"t_gonder": g0 - 0.5, "t_pp_bas": g0, "t_ilk": g0 + 2, "t_son": g1, "t_bitis": g1 + 0.3, "t_ilk_cevap": g0 + 2, "t_son_cevap": g1}
    e = kosu_enerjisi(s, z, b)
    ok.append(("decode brut 60 mWh", abs(e["decode"]["brut_mwh"] - 60.0) < 0.5))
    ok.append(("decode net = (12000-400) mW x 18 s = 58 mWh", abs(e["decode"]["net_mwh"] - 58.0) < 0.5))
    ok.append(("A/B orani 1", abs(e["toplam"]["oran_A_B"] - 1) < 0.01))
    ok.append(("E_first = prefill + decode", abs(e["E_first_net_mwh"] - (e["prefill"]["net_mwh"] + e["decode"]["net_mwh"])) < 1e-3))
    ok.append(("dusunmesiz kosuda dusunme penceresi yok", e["dusunme"] is None))
    ok.append(("GPU oncesi sure ~0,5 sn", e["pre_gpu_sn"] is not None and abs(e["pre_gpu_sn"] - 0.5) <= 0.11))
    durum, mw, _ = soguma_durumu(s, t0 + 9.5, b["birlesik_mw"])
    ok.append(("bostayken soguma tamam", durum))
    durum2, _, _ = soguma_durumu(s, g0 + 10, b["birlesik_mw"])
    ok.append(("uretim sirasinda soguma tamam degil", not durum2))
    kay = [{"combined_mw": x["combined_mw"], "elapsed": x["elapsed"], "thermal": x["thermal"]} for x in s if x["end"] <= t0 + 9.5]
    ok.append(("soguma_son: bostayken tamam", soguma_son(kay, b["birlesik_mw"])[0]))
    kay2 = [{"combined_mw": x["combined_mw"], "elapsed": x["elapsed"], "thermal": x["thermal"]} for x in s if x["end"] <= g0 + 10]
    ok.append(("soguma_son: uretimde tamam degil", not soguma_son(kay2, b["birlesik_mw"])[0]))
    ok.append(("soguma_son: mutlak pay esigi genisletir", soguma_esigi(130, 1.10, 100) == 230))
    for ad, v in ok:
        print("  %-48s %s" % (ad, "GECTI" if v else "BASARISIZ"))
    gecti = all(v for _, v in ok)
    print("SELF-TEST:", "GECTI" if gecti else "BASARISIZ")
    return 0 if gecti else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("klasor", nargs="?")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        sys.exit(self_test())
    if not a.klasor:
        ap.error("kosu klasoru verin")
    yeniden_hesapla(a.klasor)


if __name__ == "__main__":
    main()
