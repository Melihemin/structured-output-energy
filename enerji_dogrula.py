#!/usr/bin/env python3
"""
V3: tek cagrilik enerji dogrulamasi.

Amac: powermetrics plist ciktisindan hesaplanan enerjinin (mWh) birim ve zaman hatasi
icermedigini gostermek. Onceki pilotta degerler ~50 kat dusuk cikmisti.

Iki bagimsiz hesap karsilastirilir:
  A) Ornek basina enerji alanlari (cpu_energy + gpu_energy + ane_energy, mJ) toplami / 3600 -> mWh
  B) Ortalama birlesik guc (combined_power, mW) x sure / 3600 -> mWh   (= W x s / 3,6)
A ve B ayni olcumden gelir; birim hatasi varsa birbirinden ayrilirlar.
Ayrica ekrandaki powermetrics metin ciktisindaki "Combined Power" ile gozle karsilastirma yapilir.

Kullanim:
  python3 enerji_dogrula.py --self-test                       (sudo gerekmez; ayristirici ve hesap sentetik veriyle sinanir)
  sudo python3 enerji_dogrula.py --model qwen3-4b --tokens 600 --idle 10     (Mac'te tam V3)
  python3 enerji_dogrula.py --analiz pm.plist --t0 ... --t1 ... [--idle0 ... --idle1 ...]   (mevcut yakalamayi coz)

Bilinen sinirlar:
  - Uretim penceresi, akis olaylari yerine istatistiklerden turetilir: t1 = yanit bitis zamani,
    t0 = t1 - toplam_cikti_tokeni / tokens_per_second. V3 icin yeterli (±birkac %); kosu betigi
    istemci damgalarini akis olaylarindan alacak.
  - Gercek powermetrics plist'inde 'timestamp' XML <date> olup saniye cozunurlukludur (gercek dosyada dogrulandi).
    Ornek zamanlari, damganin degistigi her saniye gecisinden (medyan ofset) kurulur; hizalama ±yarim ornek
    (~0,06 sn). Gercek veride bu yontem GPU kenarlariyla fiziksel olarak tutarli cikti; "son damga + 0,5" capasi
    ~0,25 sn kayiyordu.
  - plist alan adlari protokole gore varsayilmistir (timestamp = ornek penceresinin sonu,
    elapsed_ns, processor.cpu_energy/gpu_energy/ane_energy mJ, combined_power mW). Eksik alan
    sessizce sifir alinmaz, mevcut anahtarlar listelenerek hata verilir.
"""
import argparse
import datetime
import json
import os
import plistlib
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

COMPONENTS = ("cpu_energy", "gpu_energy", "ane_energy")


# ── plist okuma ──────────────────────────────────────────────────────────────
def _get(sample, name):
    for scope in (sample.get("processor"), sample, sample.get("gpu")):
        if isinstance(scope, dict) and name in scope:
            return scope[name]
    proc = sample.get("processor")
    avail = {"ust_anahtarlar": sorted(sample.keys()),
             "processor": sorted(proc.keys()) if isinstance(proc, dict) else None}
    raise KeyError("alan yok: %s | mevcut: %s" % (name, json.dumps(avail, ensure_ascii=False)))


def to_epoch(ts):
    if isinstance(ts, datetime.datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=datetime.timezone.utc)
        return ts.timestamp()
    if isinstance(ts, (int, float)):
        return float(ts)
    raise ValueError("timestamp bicimi taninmadi: %r" % (ts,))


def load_samples(path):
    raw = open(path, "rb").read()
    chunks = [c.strip() for c in raw.split(b"\x00") if c.strip()]
    docs, skipped = [], 0
    for i, c in enumerate(chunks):
        try:
            docs.append(plistlib.loads(c))
        except Exception as e:
            if i == len(chunks) - 1:
                skipped += 1          # yarim kalmis son ornek
                continue
            raise ValueError("plist ayristirilamadi (ornek %d): %s" % (i, e))
    if not docs:
        raise ValueError("dosyada ayristirilabilen ornek yok: %s" % path)
    recs, bad = [], 0
    for d in docs:
        if "timestamp" not in d or "elapsed_ns" not in d:
            raise KeyError("timestamp/elapsed_ns yok; mevcut ust anahtarlar: %s" % sorted(d.keys()))
        el = d["elapsed_ns"] / 1e9
        if el <= 0 or el > 10:
            bad += 1
            continue
        recs.append((to_epoch(d["timestamp"]), el, d))
    if not recs:
        raise ValueError("gecerli ornek kalmadi")
    ends = [r[0] for r in recs]
    els = [r[1] for r in recs]
    cum, c = [], 0.0
    for e in els:
        c += e
        cum.append(c)
    same = sum(1 for x, y in zip(ends, ends[1:]) if x == y)
    coarse = len(ends) > 10 and same / (len(ends) - 1) > 0.3
    yontem, belirsizlik = "yuksek-cozunurluk", 0.0
    if coarse:
        # Damgalar saniye cozunurlukte (taban). Damganin degistigi her ornek, o tam saniye sinirini icerir:
        # o orneginin sonu [damga, damga+elapsed) araligindadir. Tum gecislerin medyanindan zincir ofseti kurulur.
        trans = [(ends[i], els[i], cum[i]) for i in range(1, len(ends)) if ends[i] != ends[i - 1]]
        if len(trans) >= 3:
            offs = sorted(B + e / 2 - cc for B, e, cc in trans)
            off = offs[len(offs) // 2]
            yontem = "saniye-gecisleri(%d)" % len(trans)
            belirsizlik = round(sorted(els)[len(els) // 2] / 2, 3)          # ~yarim ornek
        else:
            off = (ends[-1] + 0.5) - cum[-1]
            yontem, belirsizlik = "son-damga", 0.5
        ends = [off + cc for cc in cum]
    out = []
    for (ts, el, d), end in zip(recs, ends):
        g = d.get("gpu") if isinstance(d.get("gpu"), dict) else {}
        out.append({"end": end, "start": end - el, "elapsed": el,
                    "energy": {c_: float(_get(d, c_)) for c_ in COMPONENTS},
                    "combined_mw": float(_get(d, "combined_power")),
                    "thermal": d.get("thermal_pressure"),
                    "gpu_freq_mhz": g.get("freq_hz"), "gpu_idle_ratio": g.get("idle_ratio")})
    return out, {"yarim_son_ornek": skipped, "gecersiz_sureli_ornek": bad, "toplam": len(out),
                 "zaman_damgasi_saniye_cozunurlukte": coarse, "hizalama_yontemi": yontem,
                 "hizalama_belirsizligi_sn": belirsizlik}


# ── hesap ────────────────────────────────────────────────────────────────────
def window_stats(samples, a, b):
    cov, n, pw = 0.0, 0, 0.0
    en = {c: 0.0 for c in COMPONENTS}
    for s in samples:
        ov = min(s["end"], b) - max(s["start"], a)
        if ov <= 0:
            continue
        f = ov / s["elapsed"]
        for c in COMPONENTS:
            en[c] += s["energy"][c] * f
        pw += s["combined_mw"] * ov
        cov += ov
        n += 1
    return {"n": n, "covered_s": cov, "energy_mj": en,
            "mean_combined_mw": (pw / cov) if cov > 0 else float("nan")}


def analyze(samples, t0, t1, idle=None, tol=0.10, belirsizlik=0.0):
    dur = t1 - t0
    if dur <= 0:
        raise ValueError("pencere suresi <= 0")
    g = window_stats(samples, t0, t1)
    if g["n"] == 0:
        raise ValueError("uretim penceresinde hic ornek yok (saat hizalamasi?)")
    cov = g["covered_s"]
    e_mj = sum(g["energy_mj"].values())
    mwh_a = e_mj / 3600.0                                  # mJ -> mWh
    mean_w = g["mean_combined_mw"] / 1000.0
    mwh_b = mean_w * cov / 3.6                             # W x s / 3,6
    ratio = mwh_a / mwh_b if mwh_b else float("nan")
    res = {"pencere_sn": round(dur, 3), "kapsanan_sn": round(cov, 3), "kapsama_orani": round(cov / dur, 4),
           "ornek_sayisi": g["n"],
           "bilesen_mj": {c: round(v, 1) for c, v in g["energy_mj"].items()},
           "toplam_mj": round(e_mj, 1), "toplam_j": round(e_mj / 1000, 3),
           "A_mwh_enerji_alanlari": round(mwh_a, 3),
           "ortalama_birlesik_w": round(mean_w, 3),
           "B_mwh_guc_x_sure": round(mwh_b, 3),
           "oran_A_B": round(ratio, 4), "tolerans": tol,
           "gecti": bool(abs(ratio - 1) <= tol)}
    ortalama_bilesen_w = {c.replace("_energy", ""): round(g["energy_mj"][c] / cov / 1000, 3) for c in COMPONENTS}
    res["ortalama_bilesen_w"] = ortalama_bilesen_w
    if idle:
        i = window_stats(samples, idle[0], idle[1])
        if i["covered_s"] > 0:
            idle_mw = {c: i["energy_mj"][c] / i["covered_s"] for c in COMPONENTS}     # mJ/s = mW
            net = {c: g["energy_mj"][c] - idle_mw[c] * cov for c in COMPONENTS}       # bilesen bazinda, kirpmasiz
            total = sum(net.values())
            note = ""
            if total < 0:
                total, note = 0.0, "toplam negatif, sifira kirpildi"
            res["bosta_mw"] = {c.replace("_energy", ""): round(v, 1) for c, v in idle_mw.items()}
            res["net_mwh_bosta_cikarilmis"] = round(total / 3600.0, 3)
            res["net_not"] = note
    res["zaman_belirsizligi_sn"] = belirsizlik
    res["mwh_belirsizlik_yuzde"] = round(100 * belirsizlik / dur, 1) if belirsizlik else 0.0
    th = sorted({str(s["thermal"]) for s in samples if s["thermal"] is not None})
    res["termal_baski"] = th
    ts = sorted(s["end"] for s in samples)
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    res["ornek_araligi_medyan_sn"] = round(sorted(gaps)[len(gaps) // 2], 4) if gaps else None
    res["en_buyuk_bosluk_sn"] = round(max(gaps), 3) if gaps else None
    return res


def print_report(res, extra=None):
    print()
    print("=" * 64)
    print("V3 ENERJI DOGRULAMASI")
    print("=" * 64)
    if extra:
        for k, v in extra.items():
            print("%-34s %s" % (k, v))
    print("Uretim penceresi (sn)             %s  (kapsama %%%.1f, %d ornek)" % (res["pencere_sn"], 100 * res["kapsama_orani"], res["ornek_sayisi"]))
    print("Ortalama guc (W)  CPU/GPU/ANE     %s" % res["ortalama_bilesen_w"])
    print("Ortalama BIRLESIK guc (W)         %s    <- ekrandaki 'Combined Power' ile gozle karsilastir" % res["ortalama_birlesik_w"])
    print("Toplam enerji (mJ / J)            %s / %s" % (res["toplam_mj"], res["toplam_j"]))
    print("A) enerji alanlari  -> mWh        %s" % res["A_mwh_enerji_alanlari"])
    print("B) ortalama W x s / 3,6 -> mWh    %s" % res["B_mwh_guc_x_sure"])
    print("Oran A/B                          %s   (tolerans ±%%%d)" % (res["oran_A_B"], round(100 * res["tolerans"])))
    if "net_mwh_bosta_cikarilmis" in res:
        print("Bosta guc (mW) CPU/GPU/ANE        %s" % res["bosta_mw"])
        print("NET enerji, bosta cikarilmis (mWh) %s %s" % (res["net_mwh_bosta_cikarilmis"], res["net_not"]))
    print("Termal baski                      %s" % res["termal_baski"])
    print("Ornek araligi medyan / en buyuk bosluk (sn): %s / %s" % (res["ornek_araligi_medyan_sn"], res["en_buyuk_bosluk_sn"]))
    print("-" * 64)
    print("A/B TUTARLILIGI:", "GECTI" if res["gecti"] else "BASARISIZ (birim veya zaman hatasi olabilir)")
    if res["zaman_belirsizligi_sn"]:
        print("NOT: plist zaman damgasi saniye cozunurlukte; ornek zamanlari saniye gecislerinden kuruldu, hizalama ±%.2f sn (mWh ≈ ±%%%.1f)." % (res["zaman_belirsizligi_sn"], res["mwh_belirsizlik_yuzde"]))
        print("     A/B tutarliligi bundan etkilenmez; mutlak mWh ve bosta cikarma etkilenir.")
    if res["kapsama_orani"] < 0.95:
        print("UYARI: pencere orneklerle tam kapsanmiyor (saat hizalamasi veya powermetrics bosluklari).")
    print("Gozle kontrol: ekrandaki ortalama Combined Power, yukaridaki ortalama birlesik guc ile ±%10 icinde olmali.")
    print("=" * 64)


# ── tam V3 (Mac, sudo) ───────────────────────────────────────────────────────
def run_v3(a):
    if os.geteuid() != 0:
        sys.exit("HATA: powermetrics root ister. Calistir: sudo python3 enerji_dogrula.py --model %s ..." % a.model)
    out = os.path.abspath(a.out)
    pm = subprocess.Popen(["/usr/bin/powermetrics", "--samplers", "cpu_power,gpu_power,thermal",
                           "-i", "100", "-b", "1", "-f", "plist", "-o", out],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    time.sleep(1.5)
    if pm.poll() is not None:
        sys.exit("HATA: powermetrics baslamadi: " + pm.stderr.read().decode(errors="replace")[:300])
    try:
        print("powermetrics calisiyor; bosta guc %d sn olculuyor. Ikinci terminalde metin ciktisini izleyebilirsin:" % a.idle)
        print("  sudo powermetrics --samplers cpu_power,gpu_power -i 1000")
        idle0 = time.time()
        time.sleep(a.idle)
        idle1 = time.time()
        body = {"model": a.model, "input": a.prompt, "temperature": 0, "store": False, "max_output_tokens": a.tokens}
        req = urllib.request.Request(a.base + "/api/v1/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        print("uretim basliyor (model=%s, max_output_tokens=%d); bu sirada ekrandaki Combined Power degerlerini not et" % (a.model, a.tokens))
        r = json.load(urllib.request.urlopen(req, timeout=900))
        t_end = time.time()
        time.sleep(1.0)
    finally:
        pm.send_signal(signal.SIGINT)
        try:
            pm.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pm.kill()
    st = r["stats"]
    if st.get("model_load_time_seconds") is not None:
        print("UYARI: model istek icinde yuklendi (yukleme suresi pencereye karismis olabilir). Once 'lms load %s' calistir." % a.model)
    total, tps = st["total_output_tokens"], st["tokens_per_second"]
    decode_s = total / tps
    t0, t1 = t_end - decode_s, t_end
    samples, info = load_samples(out)
    res = analyze(samples, t0, t1, idle=(idle0, idle1), tol=a.tolerans, belirsizlik=info["hizalama_belirsizligi_sn"])
    extra = {"model": a.model, "cikti_token": total, "tokens_per_second": round(tps, 2),
             "turetilmis_decode_suresi_sn": round(decode_s, 2), "ilk_token_sn": st.get("time_to_first_token_seconds"),
             "plist ornekleri": info}
    print_report(res, extra)
    ozet = {"extra": extra, "sonuc": res, "t0": t0, "t1": t1, "idle": [idle0, idle1], "plist": out}
    with open("v3_ozet.json", "w", encoding="utf-8") as f:
        json.dump(ozet, f, ensure_ascii=False, indent=2, default=str)
    print("ozet dosyasi: v3_ozet.json (hocaya ekran goruntusuyle birlikte gonderilecek)")
    return 0 if res["gecti"] else 1


# ── sentetik kendi kendini sinama ────────────────────────────────────────────
def synth(path, t_start, idle_s, gen_s, interval=0.1, idle_mw=(300, 150, 0), gen_mw=(4000, 9000, 0),
          energy_scale=1.0, drop=None, partial_tail=True, ts_mode="float"):
    n = int((idle_s + gen_s + 2) / interval)
    chunks = []
    for k in range(1, n + 1):
        end = t_start + k * interval
        mid = end - interval / 2
        in_gen = (t_start + idle_s) <= mid < (t_start + idle_s + gen_s)
        p = gen_mw if in_gen else idle_mw
        proc = {"cpu_energy": p[0] * interval * energy_scale, "gpu_energy": p[1] * interval * energy_scale,
                "ane_energy": p[2] * interval * energy_scale, "combined_power": float(sum(p))}
        if drop:
            proc.pop(drop, None)
        if ts_mode == "float":
            ts = end                                           # yuksek cozunurluk (gercek sayi)
        else:
            ts = datetime.datetime.fromtimestamp(int(end), datetime.timezone.utc).replace(tzinfo=None)   # XML <date>: saniye
        d = {"timestamp": ts,
             "elapsed_ns": int(interval * 1e9), "thermal_pressure": "Nominal", "processor": proc}
        chunks.append(plistlib.dumps(d))
    data = b"\x00".join(chunks) + b"\x00"
    if partial_tail:
        data += b"<?xml version='1.0'?><plist><dict><key>timesta"
    with open(path, "wb") as f:
        f.write(data)
    return t_start + idle_s, t_start + idle_s + gen_s


def self_test():
    import tempfile
    ok = True
    t_start = 1_700_000_000.37          # kesirli baslangic: saniye cozunurlugunde gercekci hata
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "pm.plist")

        def check(name, cond):
            nonlocal ok
            print("%-66s %s" % (name, "OK" if cond else "HATA"))
            ok = ok and cond

        exp_gross = (4000 + 9000) * 20 / 3600.0           # 72,222 mWh
        exp_net = exp_gross - (300 + 150) * 20 / 3600.0   # 69,722 mWh

        print("-- yuksek cozunurluklu zaman damgasi --")
        g0, g1 = synth(p, t_start, 5, 20, ts_mode="float")
        s, info = load_samples(p)
        check("yarim kalmis son ornek atlandi", info["yarim_son_ornek"] == 1)
        check("damga yuksek cozunurlukte, saniye-cozunurluk ALGILANMADI", not info["zaman_damgasi_saniye_cozunurlukte"])
        r = analyze(s, g0, g1, idle=(t_start + 0.5, g0 - 0.5))
        check("brut enerji (A) = %.3f mWh" % exp_gross, abs(r["A_mwh_enerji_alanlari"] - exp_gross) < 0.1)
        check("B hesabi (W x s / 3,6) A ile ayni", abs(r["B_mwh_guc_x_sure"] - exp_gross) < 0.1)
        check("A/B orani 1 ve gecti", abs(r["oran_A_B"] - 1) < 0.01 and r["gecti"])
        check("net enerji (bosta cikarilmis) = %.3f mWh" % exp_net, abs(r["net_mwh_bosta_cikarilmis"] - exp_net) < 0.1)
        check("kapsama orani ~1", r["kapsama_orani"] > 0.99)
        r2 = analyze(s, g0 + 0.037, g1 - 0.061)
        exp2 = 13000 * (20 - 0.098) / 3600.0
        check("pencere orneklerle hizali degilse agirliklandirma dogru", abs(r2["A_mwh_enerji_alanlari"] - exp2) < 0.1)

        print("-- XML <date> saniye cozunurlugu (gercekci), farkli kesirli baslangiclar --")
        for frac in (0.02, 0.25, 0.5, 0.75, 0.98):
            ts0 = 1_700_000_000 + frac
            g0, g1 = synth(p, ts0, 5, 20, ts_mode="date")
            s, info = load_samples(p)
            r = analyze(s, g0, g1, idle=(ts0 + 0.5, g0 - 0.5), belirsizlik=info["hizalama_belirsizligi_sn"])
            err = abs(r["A_mwh_enerji_alanlari"] - exp_gross) / exp_gross
            check("kesir %.2f: saniye-gecisleri yontemi, enerji hatasi %%%.2f <= %%1" % (frac, 100 * err),
                  info["hizalama_yontemi"].startswith("saniye-gecisleri") and err <= 0.01)
        check("A/B tutarliligi zaman hatasindan etkilenmiyor", abs(r["oran_A_B"] - 1) < 0.01 and r["gecti"])
        check("belirsizlik ~yarim ornek ve raporlaniyor", 0 < r["zaman_belirsizligi_sn"] <= 0.1 and r["mwh_belirsizlik_yuzde"] > 0)

        print("-- hata yakalama --")
        synth(p, t_start, 5, 20, energy_scale=1 / 50.0)
        s, _ = load_samples(p)
        r3 = analyze(s, t_start + 5, t_start + 25)
        check("pilottaki gibi 50 kat birim hatasi A/B ile yakalaniyor", (not r3["gecti"]) and abs(r3["oran_A_B"] - 0.02) < 0.005)
        synth(p, t_start, 5, 20, energy_scale=1000.0)
        s, _ = load_samples(p)
        r4 = analyze(s, t_start + 5, t_start + 25)
        check("1000 kat birim hatasi yakalaniyor", not r4["gecti"])
        synth(p, t_start, 5, 20, drop="gpu_energy")
        try:
            load_samples(p)
            check("eksik alan hata veriyor", False)
        except KeyError as e:
            check("eksik alan hata veriyor ve mevcut anahtarlari listeliyor", "gpu_energy" in str(e) and "mevcut" in str(e))
        synth(p, t_start, 5, 20)
        s, _ = load_samples(p)
        try:
            analyze(s, t_start + 1000, t_start + 1020)
            check("pencerede ornek yoksa hata", False)
        except ValueError:
            check("pencerede ornek yoksa hata veriyor", True)
    print()
    print("SELF-TEST:", "GECTI" if ok else "BASARISIZ")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="V3 tek cagrilik enerji dogrulamasi")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--analiz", help="mevcut powermetrics plist dosyasi")
    ap.add_argument("--t0", type=float)
    ap.add_argument("--t1", type=float)
    ap.add_argument("--idle0", type=float)
    ap.add_argument("--idle1", type=float)
    ap.add_argument("--model", default="qwen3-4b")
    ap.add_argument("--tokens", type=int, default=600)
    ap.add_argument("--idle", type=int, default=10)
    ap.add_argument("--prompt", default="Write a long, detailed essay about the sea, its tides, its animals and the people who sail it.")
    ap.add_argument("--base", default="http://localhost:1234")
    ap.add_argument("--out", default="v3_pm.plist")
    ap.add_argument("--tolerans", type=float, default=0.10)
    a = ap.parse_args()
    if a.self_test:
        sys.exit(self_test())
    if a.analiz:
        if a.t0 is None or a.t1 is None:
            sys.exit("HATA: --analiz icin --t0 ve --t1 (epoch saniye) gerekli")
        samples, info = load_samples(a.analiz)
        idle = (a.idle0, a.idle1) if a.idle0 is not None and a.idle1 is not None else None
        res = analyze(samples, a.t0, a.t1, idle=idle, tol=a.tolerans, belirsizlik=info["hizalama_belirsizligi_sn"])
        print_report(res, {"plist ornekleri": info})
        sys.exit(0 if res["gecti"] else 1)
    sys.exit(run_v3(a))


if __name__ == "__main__":
    main()
