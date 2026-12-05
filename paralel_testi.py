#!/usr/bin/env python3
"""Max Concurrent Predictions (lms load --parallel) 4'e karsi 1 testi.

Soru: LM Studio'nun varsayilani 4; biz istekleri tek tek gonderecegiz. Ayar 4 ve 1 iken ayni istem
  - ayni cikti kimligini mi,
  - ayni ilk token suresini ve hizi mi,
  - ayni enerjiyi mi verir?
Not: Dokumantasyona gore bu ayar llama.cpp motoru icin; bizim MLX motoru icin etkisi belirsiz (bu test onu olcer).

Siralama ABAB: 4, 1, 4, 1 (her olcumden once yeniden yukleme). Boylece zamanla kayma (isinma, ortam) ayardan ayrilir.
Her istek: ayni uzun istem (X), sicaklik 0, repeat_penalty 1.0 acikca gonderilir, 256 token sinir.

Kullanim (enerji dahil, sudo gerekir; enerji_dogrula.py ve yukleme_sonrasi_test.py ayni klasorde olmali):
  lms server start --port 1234
  sudo "$(which python3)" paralel_testi.py --lms "$(which lms)"
Enerjisiz hizli surum (sudo gerekmez):
  python3 paralel_testi.py --enerjisiz
Gerekli: LM Studio >= 0.4.1 (lms load --parallel). Cikti: paralel_ozet.json
"""
import argparse
import hashlib
import json
import os
import re
import signal
import statistics as st
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yukleme_sonrasi_test as ys     # X istemi, sh/as_user ve analyze_request burada
import enerji_dogrula as ed

SIRA = [4, 1, 4, 1]


def parallel_oku(lms):
    """`lms ps` ciktisindan PARALLEL sutununu okur; doner: (deger|None, ham_satirlar)."""
    _, r = ys.sh([lms, "ps"])
    satirlar = [l for l in r.stdout.split("\n") if l.strip()]
    if len(satirlar) < 2:
        return None, satirlar
    baslik, veri = satirlar[0], satirlar[1]
    try:
        a = baslik.index("PARALLEL")
        b = baslik.index("LOAD CONFIG")
        return int(veri[a:b].strip()), satirlar
    except (ValueError, IndexError):
        return None, satirlar


def yukle(a, p):
    ys.sh([a.lms, "unload", "--all"])
    sec, r = ys.sh([a.lms, "load", a.model, "--context-length", str(a.ctx), "--parallel", str(p)])
    if r.returncode != 0:
        cikti = (r.stdout + r.stderr).strip()
        ek = "\nIpucu: `lms load --parallel` LM Studio 0.4.1 ve ustunde var; surumu guncelleyin." if "parallel" in cikti.lower() or "unknown" in cikti.lower() else ""
        raise RuntimeError("lms load basarisiz: %s%s" % (cikti[:300], ek))
    time.sleep(a.bekle)
    okunan, satirlar = parallel_oku(a.lms)
    if okunan != p:
        print("  UYARI: istenen PARALLEL=%s, `lms ps` %s gosteriyor:\n    %s" % (p, okunan, "\n    ".join(satirlar)))
    return sec, okunan, satirlar


def istek(base, model, prompt, cap, etiket):
    govde = {"model": model, "input": prompt, "temperature": 0, "store": False, "max_output_tokens": cap, "repeat_penalty": 1.0}
    req = urllib.request.Request(base + "/api/v1/chat", json.dumps(govde).encode(), {"Content-Type": "application/json"})
    bitti = threading.Event()

    def nabiz():
        t = time.time()
        while not bitti.wait(5):
            print("    ... %s bekleniyor (%d sn)" % (etiket, time.time() - t), flush=True)
    threading.Thread(target=nabiz, daemon=True).start()
    print("  [%s] istek gonderildi" % etiket, flush=True)
    t_send = time.time()
    try:
        r = json.load(urllib.request.urlopen(req, timeout=180))
    except Exception as e:                   # noqa: BLE001
        bitti.set()
        raise RuntimeError("%s istegi basarisiz (%.0f sn sonra): %r" % (etiket, time.time() - t_send, e))
    bitti.set()
    t_end = time.time()
    s = r["stats"]
    metin = "".join(o.get("content", "") for o in r["output"] if isinstance(o, dict))
    return {"etiket": etiket, "t_send": t_send, "t_end": t_end, "ttft": s.get("time_to_first_token_seconds"),
            "tokens": s["total_output_tokens"], "tps": s.get("tokens_per_second"), "load_s": s.get("model_load_time_seconds"),
            "hash": hashlib.md5(metin.encode()).hexdigest()[:8]}


def yuzde(a, b):
    return 100.0 * (a - b) / b if b else 0.0


def rapor(satirlar, enerjili):
    print()
    kolonlar = [("etiket", 12), ("parallel", 9), ("ttft_sn", 8), ("tps", 6), ("cikti_token", 11), ("ozet", 9)]
    if enerjili:
        kolonlar += [("gpu_penceresi_mwh", 17), ("gpu_mhz", 8), ("pre_gpu_sn", 10)]
    print(" ".join(n[:w].ljust(w) for n, w in kolonlar))
    for s in satirlar:
        print(" ".join(str(s.get(n)).ljust(w) for n, w in kolonlar))
    print()
    g4 = [s for s in satirlar if s["parallel"] == 4]
    g1 = [s for s in satirlar if s["parallel"] == 1]
    ozetler = {s["ozet"] for s in satirlar}
    sonuc = {"cikti_ayni": len(ozetler) == 1}
    print("Cikti kimligi: %s (%s)" % ("HEPSI AYNI" if len(ozetler) == 1 else "FARKLI", ", ".join(sorted(ozetler))))
    fark_ttft = yuzde(st.mean(s["ttft_sn"] for s in g1), st.mean(s["ttft_sn"] for s in g4))
    fark_tps = yuzde(st.mean(s["tps"] for s in g1), st.mean(s["tps"] for s in g4))
    print("Ilk token suresi: 1'e karsi 4 farki %+.1f%%   Hiz (tok/sn): %+.1f%%" % (fark_ttft, fark_tps))
    sonuc.update({"ttft_fark_yuzde": fark_ttft, "tps_fark_yuzde": fark_tps})
    enerji_fark = None
    if enerjili and all(s.get("gpu_penceresi_mwh") for s in satirlar):
        e4 = [s["gpu_penceresi_mwh"] for s in g4]
        e1 = [s["gpu_penceresi_mwh"] for s in g1]
        enerji_fark = yuzde(st.mean(e1), st.mean(e4))
        print("Enerji (GPU penceresi): 4 -> %s mWh (ort %.2f), 1 -> %s mWh (ort %.2f), fark %+.1f%%" % (e4, st.mean(e4), e1, st.mean(e1), enerji_fark))
        sonuc["enerji_fark_yuzde"] = enerji_fark
    print()
    etkili = (not sonuc["cikti_ayni"]) or abs(fark_tps) > 5 or abs(fark_ttft) > 15 or (enerji_fark is not None and abs(enerji_fark) > 3)
    if not etkili:
        print("SONUC: Max Concurrent Predictions 4 ve 1 arasinda fark yok (cikti ayni, hiz ve enerji kayda deger degismedi).")
        print("       Ayar bu motorda etkisiz gorunuyor. Yine de her yuklemede --parallel 1 verilmesi onerilir (gizli durum birakmamak icin).")
    else:
        print("SONUC: FARK VAR. Ayrintilar yukarida; asil kosuda --parallel 1 ile yukleyin ve bu ciktiyi bana iletin.")
    sonuc["etkili"] = etkili
    return sonuc


def calis(a):
    enerjili = not a.enerjisiz
    if enerjili and os.geteuid() != 0:
        sys.exit('HATA: enerji icin powermetrics root ister. Calistirin: sudo "$(which python3)" paralel_testi.py --lms "$(which lms)"  (enerjisiz: --enerjisiz)')
    try:
        urllib.request.urlopen(a.base + "/v1/models", timeout=5).read()
    except Exception as e:                   # noqa: BLE001
        sys.exit("HATA: LM Studio sunucusu yanit vermiyor (%r). Once: lms server start --port 1234" % e)
    pm = None
    out = os.path.abspath(a.out)
    if enerjili:
        pm = subprocess.Popen(["/usr/bin/powermetrics", "--samplers", "cpu_power,gpu_power,thermal", "-i", "100", "-b", "1",
                               "-f", "plist", "-o", out], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        time.sleep(1.5)
        if pm.poll() is not None:
            sys.exit("HATA: powermetrics baslamadi: " + pm.stderr.read().decode(errors="replace")[:300])
        print("powermetrics calisiyor; 6 sn bosta bekleniyor")
        time.sleep(6)
    kayitlar, yuklemeler, ps_satirlari = [], [], []
    try:
        for i, p in enumerate(SIRA, 1):
            etiket = "P%d #%d" % (p, i)
            print("Olcum %d/%d: --parallel %d" % (i, len(SIRA), p))
            sec, okunan, satirlar = yukle(a, p)
            yuklemeler.append((etiket, sec))
            ps_satirlari.append((etiket, satirlar))
            print("  [%s] yukleme %.2f sn, `lms ps` PARALLEL=%s" % (etiket, sec, okunan))
            rec = istek(a.base, a.model, ys.X, 256, etiket)
            rec["parallel"] = p
            kayitlar.append(rec)
            print("  [%s] istemci %.2f sn, %d token, %.1f tok/sn" % (etiket, rec["t_end"] - rec["t_send"], rec["tokens"], rec["tps"] or 0))
        if enerjili:
            time.sleep(2)
    finally:
        if pm is not None:
            pm.send_signal(signal.SIGINT)
            try:
                pm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pm.kill()
        ys.sh([a.lms, "unload", "--all"])
    satirlar_tablo = []
    info = None
    if enerjili:
        samples, info = ed.load_samples(out)
        print("\nhizalama:", info["hizalama_yontemi"], "±%.3f sn" % info["hizalama_belirsizligi_sn"])
        for rec in kayitlar:
            s = ys.analyze_request(samples, rec)
            s["parallel"] = rec["parallel"]
            satirlar_tablo.append(s)
    else:
        for rec in kayitlar:
            satirlar_tablo.append({"etiket": rec["etiket"], "parallel": rec["parallel"], "ttft_sn": rec["ttft"], "tps": round(rec["tps"], 1) if rec["tps"] else None,
                                   "cikti_token": rec["tokens"], "ozet": rec["hash"]})
    sonuc = rapor(satirlar_tablo, enerjili)
    json.dump({"satirlar": satirlar_tablo, "yuklemeler": yuklemeler, "ps": ps_satirlari, "sonuc": sonuc, "plist_bilgi": info},
              open("paralel_ozet.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2, default=str)
    print("ozet dosyasi: paralel_ozet.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lms", default="lms")
    ap.add_argument("--model", default="qwen3-4b")
    ap.add_argument("--base", default="http://localhost:1234")
    ap.add_argument("--ctx", type=int, default=16384)
    ap.add_argument("--bekle", type=float, default=3.0, help="yuklemeden sonra bekleme (sn)")
    ap.add_argument("--enerjisiz", action="store_true", help="powermetrics kullanma (sudo gerekmez)")
    ap.add_argument("--out", default="paralel_pm.plist")
    a = ap.parse_args()
    try:
        calis(a)
    except RuntimeError as e:
        sys.exit("HATA: %s" % e)


if __name__ == "__main__":
    main()
