#!/usr/bin/env python3
"""Qwen3 dusunme kapatma satirini LM Studio'nun model ayar dosyasinda ekler/siler ve gercekten uygulandigini dogrular.

Ayar dosyasi (2 Aralik 2026'da bulundu):
  ~/.lmstudio/apps/bionic/.internal/user-concrete-model-default-config/mlx-community/<Qwen3-4B-4bit|Qwen3-8B-4bit>.json
  alan: operation.fields[key = llm.prediction.promptTemplate].value.jinjaPromptTemplate.template

Kullanim (sudo GEREKMEZ; LM Studio sunucusu acik olmali):
  python3 sablon_ayar.py --model qwen3-4b --durum goster
  python3 sablon_ayar.py --model qwen3-4b --durum acik    --dogrula
  python3 sablon_ayar.py --model qwen3-4b --durum kapali  --dogrula
Her degisiklikten once dosyanin yedegi alinir (<dosya>.yedek_<zaman>). Ciktida sablonun SHA-256 ozeti yazilir.
--dogrula: modeli bellekten atar, yeniden yukler (baglam 16384, --parallel 1), "Name three colors." gonderir;
  kapali -> dusunme token'i 0, acik -> 0'dan buyuk olmali. Degilse cikis kodu 1.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request

SATIR = "{%- set enable_thinking = false %}\n"
KOK = os.path.expanduser("~/.lmstudio/apps/bionic/.internal/user-concrete-model-default-config/mlx-community")
DOSYA = {"qwen3-4b": "Qwen3-4B-4bit.json", "qwen3-8b": "Qwen3-8B-4bit.json"}


def sablon_alani(d):
    for f in d.get("operation", {}).get("fields", []):
        if f.get("key") == "llm.prediction.promptTemplate":
            return f["value"]["jinjaPromptTemplate"]
    raise SystemExit("HATA: dosyada llm.prediction.promptTemplate alani yok. Arayuzde sablonu bir kez acip kaydedin.")


def ozet(metin):
    return hashlib.sha256(metin.encode("utf-8")).hexdigest()


def durum_oku(yol):
    d = json.load(open(yol, encoding="utf-8"))
    t = sablon_alani(d)["template"]
    return d, t, t.startswith(SATIR)


def yaz(yol, d):
    yedek = "%s.yedek_%s" % (yol, datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    n = 1
    while os.path.exists(yedek):                      # ayni anda iki degisiklik yedegin ustune yazmasin
        n += 1
        yedek = "%s.yedek_%s_%d" % (yol, datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f"), n)
    shutil.copy2(yol, yedek)
    gecici = yol + ".gecici"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(gecici, yol)
    return yedek


def dogrula(a):
    def sh(*k):
        return subprocess.run(list(k), capture_output=True, text=True)
    sh(a.lms, "unload", "--all")
    r = sh(a.lms, "load", a.model, "--context-length", "16384", "--parallel", "1")
    if r.returncode != 0:
        raise SystemExit("HATA: lms load: " + (r.stdout + r.stderr)[:300])
    govde = {"model": a.model, "input": "Name three colors.", "temperature": 0, "store": False, "max_output_tokens": 800, "repeat_penalty": 1.0}
    req = urllib.request.Request(a.base + "/api/v1/chat", json.dumps(govde).encode(), {"Content-Type": "application/json"})
    st = json.load(urllib.request.urlopen(req, timeout=300))["stats"]
    sh(a.lms, "unload", "--all")
    return st.get("reasoning_output_tokens"), st.get("total_output_tokens"), st.get("input_tokens")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=sorted(DOSYA))
    ap.add_argument("--durum", required=True, choices=["goster", "kapali", "acik"])
    ap.add_argument("--dogrula", action="store_true")
    ap.add_argument("--lms", default="lms")
    ap.add_argument("--base", default="http://localhost:1234")
    ap.add_argument("--kok", default=KOK)
    a = ap.parse_args()
    if os.geteuid() == 0 and not os.environ.get("SABLON_AYAR_TEST"):
        raise SystemExit("HATA: sudo olmadan calistirin (dosya sahipligi degismesin).")
    yol = os.path.join(a.kok, DOSYA[a.model])
    if not os.path.exists(yol):
        raise SystemExit("HATA: ayar dosyasi yok: " + yol)
    d, t, ekli = durum_oku(yol)
    print("dosya:", yol)
    print("onceki durum: %s | sablon %d karakter | SHA-256 %s" % ("KAPALI (satir ekli)" if ekli else "ACIK (satir yok)", len(t), ozet(t)))
    if a.durum != "goster":
        istenen_ekli = a.durum == "kapali"
        if istenen_ekli != ekli:
            sablon_alani(d)["template"] = (SATIR + t) if istenen_ekli else t[len(SATIR):]
            print("yedek:", yaz(yol, d))
        d, t, ekli = durum_oku(yol)
        print("yeni durum:   %s | sablon %d karakter | SHA-256 %s" % ("KAPALI (satir ekli)" if ekli else "ACIK (satir yok)", len(t), ozet(t)))
    if a.dogrula:
        reasoning, toplam, girdi = dogrula(a)
        beklenen_kapali = ekli
        ok = (reasoning == 0) if beklenen_kapali else (reasoning or 0) > 0
        print("dogrulama: dusunme token %s, toplam cikti %s, girdi %s -> %s" % (reasoning, toplam, girdi,
              "TUTARLI (LM Studio dosyadaki sablonu kullaniyor)" if ok else "TUTARSIZ (LM Studio dosyadaki degisikligi uygulamadi)"))
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
