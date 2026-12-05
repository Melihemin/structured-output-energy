#!/usr/bin/env python3
"""
Yukleme sonrasi ilk istek testi.

V3 olcumunde, istek gonderildikten sonra GPU devreye girmeden once ~3,4 sn'lik, GPU'suz ve CPU-yogun
(~5 W) bir faz gorundu; bu faz stats'taki ilk token suresinde (0,109 sn) gorunmuyor. Sorular:
  1) Bu faz yuklemeden sonraki ILK isteğe mi ozgu? Ikinci (ayni) istekte kayboluyor mu?
  2) Her yuklemeden sonra ayni sure/enerjiyle tekrar ediyor mu?
  3) Yukleme -> kisa isinma istegi (B) -> asil istek duzeninde faz isinma istegine mi kayiyor?
  4) Ilk istek ile sonrakinin tokens_per_second ve GPU frekansi ayni mi?

Kullanim:
  python3 yukleme_sonrasi_test.py --self-test
  sudo "$(which python3)" yukleme_sonrasi_test.py --lms "$(which lms)"
Gerekli: enerji_dogrula.py ayni klasorde. LM Studio sunucusu acik olmali.
"""
import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enerji_dogrula as ed
import inspect
if "hizalama_yontemi" not in inspect.getsource(ed):
    sys.exit("HATA: Downloads'taki enerji_dogrula.py ESKI surum. Guncel enerji_dogrula.py dosyasini indirip ustune yaz, sonra tekrar dene.\n"
             "Kontrol: grep -c hizalama_yontemi ~/Downloads/enerji_dogrula.py  (1 veya daha buyuk cikmali)")

X_TEXT = "Young painters mix bold colors in a crowded studio downtown."
X = (X_TEXT + " ") * 50 + "\nName three colors."      # S3c'deki P10; yukleme sonrasi soguk ozeti 1634eb09 (cap 256)
B = "Reply with the single word: ok"
COLD_HASH = "1634eb09"
GPU_THR_W = 1.0


# ── analiz ───────────────────────────────────────────────────────────────────
def gpu_w(s):
    return s["energy"]["gpu_energy"] / s["elapsed"] / 1000.0


def analyze_request(samples, rec, tail=0.3):
    a, b = rec["t_send"], rec["t_end"] + tail
    act = [s for s in samples if min(s["end"], b) - max(s["start"], a) > 0 and gpu_w(s) > GPU_THR_W]
    out = {"etiket": rec["etiket"], "istemci_sn": round(rec["t_end"] - rec["t_send"], 2), "ttft_sn": rec["ttft"],
           "cikti_token": rec["tokens"], "tps": round(rec["tps"], 1) if rec["tps"] else None,
           "istekte_yukleme_sn": rec["load_s"], "ozet": rec["hash"]}
    if not act:
        out.update({"gpu_etkin_sn": None, "pre_gpu_sn": None, "pre_gpu_cpu_w": None, "pre_gpu_mwh": None,
                    "gpu_penceresi_mwh": None, "gpu_mhz": None})
        return out
    rise, fall = min(s["start"] for s in act), max(s["end"] for s in act)
    pre = ed.window_stats(samples, rec["t_send"], rise)
    gpu = ed.window_stats(samples, rise, fall)
    freqs = [s["gpu_freq_mhz"] for s in act if s.get("gpu_freq_mhz") is not None]
    out.update({"gpu_etkin_sn": round(fall - rise, 2),
                "pre_gpu_sn": round(max(0.0, rise - rec["t_send"]), 2),
                "pre_gpu_cpu_w": round(pre["energy_mj"]["cpu_energy"] / pre["covered_s"] / 1000.0, 2) if pre["covered_s"] > 0 else 0.0,
                "pre_gpu_mwh": round(sum(pre["energy_mj"].values()) / 3600.0, 2),
                "gpu_penceresi_mwh": round(sum(gpu["energy_mj"].values()) / 3600.0, 2),
                "gpu_mhz": round(sum(freqs) / len(freqs)) if freqs else None})
    return out


def print_table(rows):
    cols = [("etiket", 26), ("istemci_sn", 10), ("ttft_sn", 8), ("cikti_token", 11), ("tps", 6), ("gpu_etkin_sn", 12),
            ("pre_gpu_sn", 10), ("pre_gpu_cpu_w", 13), ("pre_gpu_mwh", 11), ("gpu_penceresi_mwh", 17), ("gpu_mhz", 8), ("ozet", 9)]
    print()
    print(" ".join(n[:w].ljust(w) for n, w in cols))
    for r in rows:
        print(" ".join(str(r.get(n)).ljust(w) for n, w in cols))
    print()
    print("istekte_yukleme_sn (stats'ta model_load_time_seconds):", [(r["etiket"], r["istekte_yukleme_sn"]) for r in rows if r["istekte_yukleme_sn"] is not None] or "hicbirinde yok")


# ── calistirma ───────────────────────────────────────────────────────────────
def as_user(cmd):
    user = os.environ.get("SUDO_USER")
    return (["sudo", "-u", user] + cmd) if (os.geteuid() == 0 and user) else cmd


def sh(cmd):
    t = time.time()
    r = subprocess.run(as_user(cmd), capture_output=True, text=True)
    return round(time.time() - t, 2), r


def request(base, model, prompt, cap, etiket):
    import threading
    body = {"model": model, "input": prompt, "temperature": 0, "store": False, "max_output_tokens": cap}
    req = urllib.request.Request(base + "/api/v1/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    done = threading.Event()

    def nabiz():
        t = time.time()
        while not done.wait(5):
            print("    ... %s bekleniyor (%d sn)" % (etiket, time.time() - t), flush=True)
    threading.Thread(target=nabiz, daemon=True).start()
    print("  [%s] istek gonderildi" % etiket, flush=True)
    t_send = time.time()
    try:
        r = json.load(urllib.request.urlopen(req, timeout=120))
    except Exception as e:
        done.set()
        raise RuntimeError("%s istegi basarisiz (%.0f sn sonra): %r" % (etiket, time.time() - t_send, e))
    done.set()
    t_end = time.time()
    st = r["stats"]
    text = "".join(o.get("content", "") for o in r["output"])
    return {"etiket": etiket, "t_send": t_send, "t_end": t_end, "ttft": st.get("time_to_first_token_seconds"),
            "tokens": st["total_output_tokens"], "tps": st.get("tokens_per_second"), "load_s": st.get("model_load_time_seconds"),
            "hash": hashlib.md5(text.encode()).hexdigest()[:8]}


def saglik(base):
    try:
        urllib.request.urlopen(base + "/v1/models", timeout=5).read()
        return True
    except Exception as e:
        print("UYARI: sunucuya (root olarak) ulasilamadi:", repr(e))
        return False


def run(a):
    if os.geteuid() != 0:
        sys.exit('HATA: powermetrics root ister. Calistir: sudo "$(which python3)" yukleme_sonrasi_test.py --lms "$(which lms)"')
    if not saglik(a.base):
        sys.exit('HATA: LM Studio sunucusu yanit vermiyor. Once: lms server start --port 1234')
    out = os.path.abspath(a.out)
    pm = subprocess.Popen(["/usr/bin/powermetrics", "--samplers", "cpu_power,gpu_power,thermal", "-i", "100", "-b", "1",
                           "-f", "plist", "-o", out], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    time.sleep(1.5)
    if pm.poll() is not None:
        sys.exit("HATA: powermetrics baslamadi: " + pm.stderr.read().decode(errors="replace")[:300])
    recs, loads = [], []
    try:
        print("powermetrics calisiyor; 6 sn bosta bekleniyor")
        time.sleep(6)

        def yukle(etiket):
            sh([a.lms, "unload", "--all"])
            sec, r = sh([a.lms, "load", a.model])
            if r.returncode != 0:
                raise RuntimeError("lms load basarisiz: " + (r.stdout + r.stderr)[:300])
            loads.append((etiket, sec))
            print("  [%s] yukleme %.2f sn" % (etiket, sec))
            time.sleep(a.bekle)

        def ist(etiket, prompt, cap):
            rec = request(a.base, a.model, prompt, cap, etiket)
            recs.append(rec)
            print("  [%s] istemci %.2f sn, %d token, %.1f tok/sn" % (etiket, rec["t_end"] - rec["t_send"], rec["tokens"], rec["tps"] or 0))

        print("Senaryo 1: yukleme -> X (ilk) -> X (ikinci)")
        yukle("S1")
        ist("S1 X ilk", X, 256)
        ist("S1 X ikinci", X, 256)
        print("Senaryo 2: yukleme -> X (ilk), tekrar")
        yukle("S2")
        ist("S2 X ilk", X, 256)
        print("Senaryo 3: yukleme -> B (isinma) -> X")
        yukle("S3")
        ist("S3 B isinma", B, 16)
        ist("S3 X B'den sonra", X, 256)
        time.sleep(2)
    finally:
        pm.send_signal(signal.SIGINT)
        try:
            pm.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pm.kill()
        sh([a.lms, "unload", "--all"])
    samples, info = ed.load_samples(out)
    rows = [analyze_request(samples, r) for r in recs]
    print("\nhizalama:", info["hizalama_yontemi"], "±%.3f sn" % info["hizalama_belirsizligi_sn"])
    print_table(rows)
    print("beklenen soguk ozet (S3c, P10, 256): %s | 'S1 X ilk' bunu vermeli (aksi halde acik yukleme yolu farkli)" % COLD_HASH)
    with open("yukleme_sonrasi_ozet.json", "w", encoding="utf-8") as f:
        json.dump({"satirlar": rows, "yuklemeler": loads, "plist_bilgi": info}, f, ensure_ascii=False, indent=2)
    print("ozet dosyasi: yukleme_sonrasi_ozet.json")


# ── sentetik test ────────────────────────────────────────────────────────────
def self_test():
    import datetime
    import plistlib
    import tempfile
    ok = True

    def check(name, cond):
        nonlocal ok
        print("%-70s %s" % (name, "OK" if cond else "HATA"))
        ok = ok and cond

    t0 = 1_700_000_000.31
    seg = [(0, 10, (100, 30, 0)),            # bosta
           (10, 13.4, (5000, 40, 0)),        # istek 1: GPU'suz CPU fazi (3,4 sn)
           (13.4, 19.4, (500, 8600, 0)),     # GPU decode (6 sn)
           (19.4, 30, (100, 30, 0)),         # bosta
           (30, 36, (500, 8600, 0)),         # istek 2: faz yok, dogrudan GPU
           (36, 40, (100, 30, 0))]
    n, iv, chunks = int(40 / 0.1), 0.1, []
    for k in range(1, n + 1):
        end = t0 + k * iv
        mid = (k - 0.5) * iv
        p = next(pw for a_, b_, pw in seg if a_ <= mid < b_)
        ts = datetime.datetime.fromtimestamp(int(end), datetime.timezone.utc).replace(tzinfo=None)
        d = {"timestamp": ts, "elapsed_ns": int(iv * 1e9), "thermal_pressure": "Nominal",
             "processor": {"cpu_energy": p[0] * iv, "gpu_energy": p[1] * iv, "ane_energy": 0.0, "combined_power": float(p[0] + p[1])},
             "gpu": {"freq_hz": 1578.0 if p[1] > 1000 else 740.0, "idle_ratio": 0.0}}
        chunks.append(plistlib.dumps(d))
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "pm.plist")
        open(path, "wb").write(b"\x00".join(chunks) + b"\x00")
        samples, info = ed.load_samples(path)
        check("saniye cozunurluk algilandi, saniye-gecisleri yontemi", info["hizalama_yontemi"].startswith("saniye-gecisleri"))
        r1 = analyze_request(samples, {"etiket": "i1", "t_send": t0 + 10.0, "t_end": t0 + 19.4, "ttft": 0.1, "tokens": 255, "tps": 42.0, "load_s": None, "hash": "x"})
        r2 = analyze_request(samples, {"etiket": "i2", "t_send": t0 + 30.0, "t_end": t0 + 36.0, "ttft": 0.1, "tokens": 255, "tps": 42.0, "load_s": None, "hash": "y"})
        check("istek 1: GPU'suz faz ~3,4 sn bulundu (%.2f)" % r1["pre_gpu_sn"], abs(r1["pre_gpu_sn"] - 3.4) < 0.2)
        exp = (5000 + 40) * 3.4 / 3600.0
        check("istek 1: faz enerjisi ~%.2f mWh (%.2f)" % (exp, r1["pre_gpu_mwh"]), abs(r1["pre_gpu_mwh"] - exp) < 0.25)
        check("istek 1: faz CPU gucu ~5 W (%.2f)" % r1["pre_gpu_cpu_w"], abs(r1["pre_gpu_cpu_w"] - 5.0) < 0.4)
        check("istek 1: GPU etkin ~6 sn (%.2f)" % r1["gpu_etkin_sn"], abs(r1["gpu_etkin_sn"] - 6.0) < 0.3)
        check("istek 2: faz yok (%.2f sn)" % r2["pre_gpu_sn"], r2["pre_gpu_sn"] < 0.3)
        check("GPU frekansi okunuyor (1578 MHz)", r1["gpu_mhz"] == 1578)
    print()
    print("SELF-TEST:", "GECTI" if ok else "BASARISIZ")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--lms", default="lms", help="lms yolu; sudo ile: --lms \"$(which lms)\"")
    ap.add_argument("--model", default="qwen3-4b")
    ap.add_argument("--base", default="http://localhost:1234")
    ap.add_argument("--bekle", type=float, default=3.0, help="yuklemeden sonra bekleme (sn)")
    ap.add_argument("--out", default="ys_pm.plist")
    a = ap.parse_args()
    if a.self_test:
        sys.exit(self_test())
    run(a)


if __name__ == "__main__":
    main()
