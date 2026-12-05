#!/usr/bin/env python3
"""Kosu betigi: plan dosyasindaki kosulari LM Studio'da enerji olcumuyle yurutur. Pilot ve tam kosu ayni betikle yapilir.

Alt komutlar
  kos      plan_<ad>.json'u uygular (enerji icin sudo). Kaldigi yerden devam eder: kayitlar.jsonl'de "tamam" olan kosu atlanir.
  kontrol  danisman (1 Aralik) aile kontrolu ve P7.10 isinma kontrolu: yeniden yukleme sonrasi cikti ayni mi (enerjisiz).
  token    istemlerin gercek token sayisini her modelde olcer (azami cikti 1), baglama sigma denetimi (enerjisiz).

Oturum acilisi (kos): (1) ayar_kilidi.py --denetle gecmeli, (2) son 3 saatte KABUL edilmis oturum kapisi kaydi olmali ve sonrasinda
red olmamali, (3) istem dondurma ozeti plan ve DONDURMA.json ile ayni olmali, (4) sunucu yanit vermeli. Biri gecmezse kosu baslamaz.

Blok akisi: ekran paylasimi denetimi -> (Qwen3) sablon_ayar.py ile kol ayari ve dogrulama, sablon SHA-256 kaydi -> model bosaltilir,
60 sn bosta olcum (taban) -> isinma kosusu (sayilmaz) -> kosular -> model bosaltilir, 60 sn bosta olcum.
Kosu akisi: powermetrics baslar (100 ms) -> unload + lms load (baglam 16384, --parallel 1; sure model_load_s) -> `lms ps` denetimi
-> soguma (onceki kosu bitisinden >= 30 sn VE son 5 sn ortalama birlesik guc <= en buyuk(%110 x bosta tabani, taban + 250 mW) VE termal Nominal;
ust sinir 180 sn, asilirsa termal_bayrak = 1) -> akisli istek (stream: true; her olayin istemci zamani kaydedilir)
-> 1 sn kuyruk -> powermetrics durur -> enerji (enerji.py) -> korumalar.
Korumalar: Qwen3 kapali kolda dusunme token <= 1, acik kolda > 0 (bozulursa OTURUM DURUR); kesilme (cikti >= sinir - 1);
`lms ps` baglam/paralel/kimlik uyusmazligi kosuyu hata yapar. Hicbir kosu silinmez: her deneme kayitlar.jsonl'e yazilir.
Oturum sonunda (hata veya Ctrl+C dahil) degistirilen Qwen3 sablonlari varsayilana (acik) dondurulur: oturum kapisi referansi bunu bekler.

Kullanim (Mac, ~/Downloads):
  python3 plan_uret.py --plan pilot
  sudo "$(which python3)" kosu.py kos --plan plan_pilot.json --lms "$(which lms)" --sinir 2      (kuru deneme: ilk 2 kosu)
  sudo "$(which python3)" kosu.py kos --plan plan_pilot.json --lms "$(which lms)"                (pilot)
  sudo "$(which python3)" kosu.py kos --plan plan_pilot2.json --lms "$(which lms)" --ekran-paylasimi yasak   (gozetimsiz gece)
  sudo "$(which python3)" kosu.py kos --plan plan_tam.json --lms "$(which lms)" --ekran-paylasimi serbest   (tam kosu, 5 Aralik karari: paylasim kosuyu durdurmaz)
  python3 kosu.py kontrol --lms "$(which lms)"                                                   (aile + isinma kontrolu)
  python3 kosu.py token --lms "$(which lms)" --config m04,m09,m11                                (token olcumu)
Cikti: kosular/<plan>/ (oturum_*.json, bloklar.jsonl, kayitlar.jsonl, ham/, pm/). Enerji yeniden hesabi: python3 enerji.py kosular/<plan>
"""
import argparse
import csv
import datetime
import glob
import hashlib
import json
import os
import platform
import plistlib
import pwd
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import re
import shlex
import shutil

SURUM = "2026-12-06b"      # her teslimde degisir; oturum basinda yazilir ve kaydedilir (eski dosyayla kosmayi yakalamak icin)
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import enerji as en                              # noqa: E402
import enerji_dogrula as ed                      # noqa: E402

PAKET = os.path.join(BURASI, "paket")
BAGLAM = 16384
SOGUMA_MIN, SOGUMA_UST, SOGUMA_ESIK = 30.0, 180.0, 1.10
GPU_REF_MHZ = 1578         # bu Mac'te decode sirasinda GPU frekansi: pilotlarda 303/308 kosu 1577-1578 MHz (5 Aralik)
GPU_ESIK_ORAN = 0.97       # decode ortalamasi < 0,97 x referans -> kosu gecersiz, yeniden yapilir (5 Aralik gece: 1050-1510 MHz, enerji -%3..-%35)
BOSTA_UST_MW = 250.0       # blok basi bosta tabani bundan yuksekse yeniden olculur (pilotlarda 104-156 mW; gece oturumunda 678 ve 299 mW sapmalar)
SOGUMA_PAY_MW = 250.0      # kuru deneme 3 Aralik: model yuklendikten hemen sonra taban ~235-300 mW, bosta (model yok) ~104-130 mW
ISINMA_ISTEMI = ("Young painters mix bold colors in a crowded studio downtown. " * 50) + "\nName three colors."
QWEN3_DOSYA = {"qwen3-4b": "Qwen3-4B-4bit.json", "qwen3-8b": "Qwen3-8B-4bit.json"}
SABLON_SATIRI = "{%- set enable_thinking = false %}\n"


class OturumDur(Exception):
    """Sistematik sorun: oturum durur (ornegin istem dosyasi degismis)."""


class BlokAtla(OturumDur):
    """Bloga ozgu sorun (Qwen3 kol korumasi, sablon dogrulanamadi, art arda 3 hata): blok atlanir, sonraki bloga gecilir.
    Gozetimsiz gece kosusunda tek bir modelin sorunu butun geceyi kaybettirmesin diye (5 Aralik)."""


def simdi():
    return datetime.datetime.now().isoformat(timespec="seconds")


def kok_mu():
    return os.geteuid() == 0 and not os.environ.get("KOSU_TEST")


def kullanici():
    return os.environ.get("SUDO_USER") if os.geteuid() == 0 else None


def kullanici_ev():
    u = kullanici()
    return pwd.getpwnam(u).pw_dir if u else os.path.expanduser("~")


def as_user(cmd):
    u = kullanici()
    return (["sudo", "-H", "-u", u] + cmd) if u else cmd


def sh(cmd, zaman_asimi=600, kullanicida=True):
    t = time.time()
    r = subprocess.run(as_user(cmd) if kullanicida else cmd, capture_output=True, text=True, timeout=zaman_asimi, cwd=BURASI)
    return time.time() - t, r


def sha_dosya(yol):
    return hashlib.sha256(open(yol, "rb").read()).hexdigest()


# ── on denetimler ────────────────────────────────────────────────────────────
def dondurma_ozeti():
    """paket/scripts/istem_uret.py ozet() ile ayni hesap."""
    h = hashlib.sha256()
    for p in sorted(glob.glob(os.path.join(PAKET, "istemler", "sablonlar", "*.txt")) + glob.glob(os.path.join(PAKET, "istemler", "hazir", "*.txt"))):
        h.update(os.path.basename(p).encode() + b"\0" + open(p, "rb").read())
    return h.hexdigest()


def paket_denetle():
    """Her alt komuttan once: paket klasoru yerinde ve istemler donmus haliyle ayni mi (sablona dokunmadan once)."""
    d = os.path.join(PAKET, "istemler", "DONDURMA.json")
    if not os.path.exists(d):
        raise SystemExit("HATA: paket klasoru yok veya eksik (%s bulunamadi).\n"
                         "paket_blok0-1.zip dosyasini kosu.py ile ayni klasore acin: cd %s && unzip -o paket_blok0-1.zip" % (d, BURASI))
    n = len(glob.glob(os.path.join(PAKET, "istemler", "hazir", "*.txt")))
    if n != 90:
        raise SystemExit("HATA: paket/istemler/hazir altinda 90 istem olmali, %d bulundu" % n)
    o = dondurma_ozeti()
    if o != json.load(open(d, encoding="utf-8"))["toplam_ozet_sha256"]:
        raise SystemExit("HATA: istemler dondurulmus halinden farkli (ozet %s)" % o[:12])


def dondurma_denetle(plan):
    d = json.load(open(os.path.join(PAKET, "istemler", "DONDURMA.json"), encoding="utf-8"))
    o = dondurma_ozeti()
    if not (o == d["toplam_ozet_sha256"] == plan["istem_dondurma_ozeti"]):
        raise SystemExit("HATA: istem dondurma ozeti uyusmuyor (hesaplanan %s, DONDURMA %s, plan %s)" % (o[:12], d["toplam_ozet_sha256"][:12], plan["istem_dondurma_ozeti"][:12]))
    return o


def ayar_denetle():
    _, r = sh([sys.executable, os.path.join(BURASI, "ayar_kilidi.py"), "--denetle"], 60)
    cikti = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        raise SystemExit("HATA: ayar_kilidi.py --denetle GECMEDI:\n" + cikti)
    return cikti


def kapi_denetle(saat):
    yol = os.path.join(BURASI, "oturum_gecmisi.json")
    if not os.path.exists(yol):
        raise SystemExit("HATA: oturum_gecmisi.json yok. Once oturum kapisi: sudo \"$(which python3)\" oturum_kapisi.py --lms \"$(which lms)\"")
    g = json.load(open(yol, encoding="utf-8"))
    if not g.get("kabul"):
        raise SystemExit("HATA: kabul edilmis oturum kapisi kaydi yok")
    son = g["kabul"][-1]
    t = datetime.datetime.fromisoformat(son["tarih"])
    yas = (datetime.datetime.now() - t).total_seconds() / 3600
    sonraki_red = [r for r in g.get("reddedilen", []) if r.get("tarih", "") > son["tarih"]]
    if sonraki_red:
        raise SystemExit("HATA: son kabulden sonra reddedilen oturum kapisi var (%s). Kapiyi yeniden calistirin." % sonraki_red[-1]["tarih"])
    if yas > saat:
        raise SystemExit("HATA: son kabul edilen oturum kapisi %.1f saat once (sinir %g saat). Kapiyi yeniden calistirin:\n"
                         "  sudo \"$(which python3)\" oturum_kapisi.py --lms \"$(which lms)\"" % (yas, saat))
    if son.get("ekran_paylasimi") is False:
        raise SystemExit("HATA: son kapi ekran paylasimi kapaliyken alinmis (kapinin temeli ekran paylasimi acikken alindi; kapi hep boyle calistirilir)")
    return son


def sunucu_ayakta(base):
    try:
        urllib.request.urlopen(base + "/v1/models", timeout=10).read()
        return True
    except Exception:                            # noqa: BLE001
        return False


def saglik(base):
    try:
        urllib.request.urlopen(base + "/v1/models", timeout=5).read()
    except Exception as e:                       # noqa: BLE001
        raise SystemExit("HATA: LM Studio sunucusu yanit vermiyor (%r). Once: lms server start --port 1234" % e)


def ekran_durumu():
    """Iki isaret: screensharingd sureci (oturum kapisinin kullandigi) ve 5900 portunda kurulu TCP baglantisi (VNC/Ekran Paylasimi)."""
    surec = subprocess.run(["pgrep", "-x", "screensharingd"], capture_output=True).returncode == 0
    port = False
    try:
        r = subprocess.run(["netstat", "-an", "-p", "tcp"], capture_output=True, text=True, timeout=10)
        for satir in r.stdout.splitlines():
            p = satir.split()
            if len(p) >= 6 and p[-1] == "ESTABLISHED" and p[3].endswith(".5900"):
                port = True
                break
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"surec": surec, "port5900": port}


def ekran_paylasimi_acik():
    return ekran_durumu()["surec"]


def ekran_kapanmasini_bekle(a, neden):
    """--ekran-paylasimi yasak: olcum yalniz ekran paylasimi KAPALIYKEN yapilir. Aciksa (kullanici baglandiysa) kapanana kadar
    bekler, sonra yerlesme suresi kadar daha bekler. Doner: beklenen saniye (0 = hic acik degildi)."""
    if a.ekran_paylasimi != "yasak" or getattr(a, "ekran_belirsiz", False) or not ekran_paylasimi_acik():
        return 0.0
    bas = time.time()
    print("  [%s] ekran paylasimi acik: olcum duraklatildi, baglanti kesilince %g sn sonra devam edecek" % (neden, a.yerlesme_sn), flush=True)
    while ekran_paylasimi_acik():
        if time.time() - bas > a.ekran_azami_bekleme_sn:
            # screensharingd baglanti kesildikten sonra da yasiyorsa gece bosa gecmesin: kosu surer, her kayitta isaretlenir
            a.ekran_belirsiz = True
            print("  UYARI: %g sn icinde ekran paylasimi kapanmadi (durum %s). Kosu devam ediyor; bu oturumdaki kayitlar "
                  "'ekran_belirsiz' olarak isaretlenecek." % (a.ekran_azami_bekleme_sn, ekran_durumu()), flush=True)
            return round(time.time() - bas, 1)
        time.sleep(10)
    if a.enerjili:                               # ekran durumu her kosuda ayni olsun: ekrani hemen uyut
        try:
            subprocess.run(["pmset", "displaysleepnow"], capture_output=True)
        except OSError:
            pass
    time.sleep(a.yerlesme_sn)
    print("  ekran paylasimi kapandi, devam (%.0f sn beklendi)" % (time.time() - bas), flush=True)
    return round(time.time() - bas, 1)


# ── LM Studio ────────────────────────────────────────────────────────────────
def ps_oku(lms):
    _, r = sh([lms, "ps"], 60)
    satirlar = [s for s in ANSI.sub("", r.stdout).split("\n") if s.strip()]
    bas = next((i for i, s in enumerate(satirlar) if "IDENTIFIER" in s and "CONTEXT" in s), None)
    if bas is None:
        return [], satirlar
    baslik = satirlar[bas]
    sutun = [(ad, baslik.index(ad)) for ad in ("IDENTIFIER", "MODEL", "STATUS", "SIZE", "CONTEXT", "PARALLEL", "LOAD CONFIG", "DEVICE", "TTL") if ad in baslik]
    sutun.sort(key=lambda x: x[1])
    kayit = []
    for s in satirlar[bas + 1:]:
        d = {}
        for i, (ad, b) in enumerate(sutun):
            son = sutun[i + 1][1] if i + 1 < len(sutun) else len(s)
            d[ad] = s[b:son].strip()
        kayit.append(d)
    return kayit, satirlar


def yukle(a, model):
    sh([a.lms, "unload", "--all"], 120)
    t0 = time.time()
    sure, r = sh([a.lms, "load", model, "--context-length", str(BAGLAM), "--parallel", "1"], 600)
    t1 = time.time()
    if r.returncode != 0:
        raise RuntimeError("lms load basarisiz: " + (r.stdout + r.stderr).strip()[:300])
    ps, ham = ps_oku(a.lms)
    if len(ps) != 1 or ps[0].get("IDENTIFIER") != model or ps[0].get("CONTEXT") != str(BAGLAM) or ps[0].get("PARALLEL") != "1":
        raise RuntimeError("lms ps beklenen degil (tek model %s, baglam %d, paralel 1): %s" % (model, BAGLAM, " | ".join(ham)))
    return {"model_load_s": round(sure, 3), "t_yukle_bas": t0, "t_yukle_son": t1, "ps": ps[0]}


def istek(a, model, metin, cap, olay_yolu=None):
    """Akisli istek. Doner: (zaman, sonuc, olay_sayaci). Zamanlar time.time() (powermetrics ile ayni saat)."""
    govde = {"model": model, "input": metin, "temperature": 0, "repeat_penalty": 1.0, "max_output_tokens": cap, "store": False, "stream": True}
    req = urllib.request.Request(a.base + "/api/v1/chat", json.dumps(govde).encode(), {"Content-Type": "application/json", "Accept": "text/event-stream"})
    z = {"t_gonder": time.time()}
    olaylar, sonuc, hata, sayac = [], None, None, {}
    olay, veri = None, []

    def isle(tip, d):
        nonlocal sonuc, hata
        t = time.time()
        sayac[tip] = sayac.get(tip, 0) + 1
        icerik = d.get("content") if isinstance(d, dict) else None
        olaylar.append({"t": t, "tip": tip, "n": len(icerik) if isinstance(icerik, str) else None})
        if tip == "prompt_processing.start":
            z.setdefault("t_pp_bas", t)
        elif tip == "prompt_processing.end":
            z["t_pp_son"] = t
        elif tip in ("reasoning.delta", "message.delta"):
            z.setdefault("t_ilk", t)
            z["t_son"] = t
            if tip == "reasoning.delta":
                z.setdefault("t_ilk_dusunme", t)
                z["t_dusunme_son"] = t
            else:
                z.setdefault("t_ilk_cevap", t)
                z["t_son_cevap"] = t
        elif tip == "model_load.start":
            hata = hata or "istekte model yuklemesi oldu (JIT): olcum gecersiz"
        elif tip == "error":
            hata = "sunucu hatasi: %s" % json.dumps(d.get("error"), ensure_ascii=False)[:300]
        elif tip == "chat.end":
            sonuc = d.get("result")
            z["t_bitis"] = t

    try:
        with urllib.request.urlopen(req, timeout=a.istek_zaman_asimi) as yanit:
            for ham in yanit:
                s = ham.decode("utf-8", errors="replace").rstrip("\r\n")
                if s.startswith("event:"):
                    olay = s[6:].strip()
                elif s.startswith("data:"):
                    veri.append(s[5:].strip())
                elif s == "" and (olay or veri):
                    try:
                        d = json.loads("\n".join(veri)) if veri else {}
                    except ValueError:
                        d = {"_cozulemedi": "\n".join(veri)[:200]}
                    isle(olay or (d.get("type") if isinstance(d, dict) else "?"), d)
                    olay, veri = None, []
    except urllib.error.HTTPError as e:
        hata = "HTTP %s: %s" % (e.code, e.read().decode(errors="replace")[:300])
    z.setdefault("t_bitis", time.time())
    if olay_yolu:
        with open(olay_yolu, "w", encoding="utf-8") as f:
            for o in olaylar:
                f.write(json.dumps(o) + "\n")
    if sonuc is None and not hata:
        hata = "chat.end gelmedi"
    return z, sonuc, sayac, hata


def metinler(sonuc):
    cevap, dusunme = [], []
    for o in (sonuc or {}).get("output", []):
        if isinstance(o, dict):
            if o.get("type") == "message":
                cevap.append(o.get("content") or "")
            elif o.get("type") == "reasoning":
                dusunme.append(o.get("content") or "")
    return "".join(cevap), "".join(dusunme)


# ── sablon ───────────────────────────────────────────────────────────────────
def sablon_kok(a):
    return a.sablon_kok or os.path.join(kullanici_ev(), ".lmstudio/apps/bionic/.internal/user-concrete-model-default-config/mlx-community")


def sablon_oku(a, model):
    yol = os.path.join(sablon_kok(a), QWEN3_DOSYA[model])
    d = json.load(open(yol, encoding="utf-8"))
    for f in d.get("operation", {}).get("fields", []):
        if f.get("key") == "llm.prediction.promptTemplate":
            t = f["value"]["jinjaPromptTemplate"]["template"]
            return {"dosya": yol, "durum": "kapali" if t.startswith(SABLON_SATIRI) else "acik",
                    "sha256": hashlib.sha256(t.encode("utf-8")).hexdigest(), "uzunluk": len(t)}
    raise RuntimeError("sablon alani yok: " + yol)


def sablon_ayarla(a, model, durum, dogrula=True):
    k = [sys.executable, os.path.join(BURASI, "sablon_ayar.py"), "--model", model, "--durum", durum, "--lms", a.lms, "--base", a.base, "--kok", sablon_kok(a)]
    if dogrula:
        k.append("--dogrula")
    _, r = sh(k, 900)
    cikti = (r.stdout + r.stderr).strip()
    print("    " + cikti.replace("\n", "\n    "))
    if r.returncode != 0:
        raise BlokAtla("sablon_ayar.py %s %s basarisiz (kol ayarlanamadi):\n%s" % (model, durum, cikti))
    s = sablon_oku(a, model)
    if s["durum"] != durum:
        raise BlokAtla("sablon dosyasi %s bekleniyordu, %s okundu" % (durum, s["durum"]))
    s["sablon_ayar_ciktisi"] = cikti
    return s


# ── powermetrics ─────────────────────────────────────────────────────────────
class Guc:
    def __init__(self, a, yol):
        self.a, self.yol, self.p = a, yol, None

    def __enter__(self):
        if not self.a.enerjili:
            return self
        self.p = subprocess.Popen([self.a.powermetrics, "--samplers", "cpu_power,gpu_power,thermal", "-i", "100", "-b", "1", "-f", "plist", "-o", self.yol],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        bas = time.time()
        while time.time() - bas < 10:
            if self.p.poll() is not None:
                raise RuntimeError("powermetrics baslamadi: " + self.p.stderr.read().decode(errors="replace")[:300])
            if self.ornekler():
                return self
            time.sleep(0.3)
        raise RuntimeError("powermetrics 10 sn icinde ornek yazmadi")

    def ornekler(self):
        """Yalniz YENI baytlari okur (dosyanin tamamini her saniye yeniden cozmek CPU harciyor ve gucu yukseltiyordu, 3 Aralik kuru deneme).
        Doner: [{combined_mw, elapsed, thermal}] (zaman damgasi gerekmez; soguma son ornek suresinin toplamina bakar)."""
        if not hasattr(self, "_son"):
            self._son, self._poz, self._art = [], 0, b""
        try:
            with open(self.yol, "rb") as f:
                f.seek(self._poz)
                yeni = f.read()
        except OSError:
            return self._son
        self._poz += len(yeni)
        parca = (self._art + yeni).split(b"\x00")
        self._art = parca.pop()                  # son parca yarim olabilir
        for c in parca:
            c = c.strip()
            if not c:
                continue
            try:
                d = plistlib.loads(c)
                el = d["elapsed_ns"] / 1e9
                if 0 < el <= 10:
                    self._son.append({"combined_mw": float(ed._get(d, "combined_power")), "elapsed": el, "thermal": d.get("thermal_pressure")})
            except Exception:                    # noqa: BLE001
                continue
        return self._son

    def __exit__(self, *x):
        if self.p is not None and self.p.poll() is None:
            self.p.send_signal(signal.SIGINT)
            try:
                self.p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.p.kill()
        return False


def bosta_olc(a, yol, sure):
    if not a.enerjili or sure <= 0:
        return None
    with Guc(a, yol) as g:
        bas = time.time()
        time.sleep(sure)
        son = time.time()
    s, _ = ed.load_samples(yol)
    return en.bosta_taban(s, bas + min(2.0, sure / 4), son)


def sogu(a, g, bosta, onceki_bitis):
    """Doner: (bekleme_sn, termal_bayrak, son_guc_mw, termal)."""
    bas = time.time()
    if not a.enerjili:
        kalan = a.soguma_min - (bas - onceki_bitis) if onceki_bitis else 0
        if kalan > 0:
            time.sleep(kalan)
        return round(time.time() - bas, 1), 0, None, None, []
    mw = termal = None
    iz = []
    while True:
        t = time.time()
        if t - bas >= SOGUMA_UST:
            return round(t - bas, 1), 1, mw, termal, iz
        yeterli = (onceki_bitis is None or t - onceki_bitis >= a.soguma_min) and t - bas >= min(5.0, a.soguma_min)
        ok, mw, termal = en.soguma_son(g.ornekler(), bosta["birlesik_mw"] if bosta else None, esik=a.soguma_esik, pay_mw=a.soguma_pay_mw)
        if mw is not None and int(t - bas) % 5 == 0:
            iz.append((round(t - bas), round(mw)))
        if yeterli and ok:
            return round(t - bas, 1), 0, mw, termal, iz
        time.sleep(1.0)


# ── kayit ────────────────────────────────────────────────────────────────────
def jsonl_ekle(yol, d):
    with open(yol, "a", encoding="utf-8") as f:
        f.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")
        f.flush()
        os.fsync(f.fileno())


def jsonl_oku(yol):
    if not os.path.exists(yol):
        return []
    return [json.loads(s) for s in open(yol, encoding="utf-8") if s.strip()]


def koruma(blok, st):
    """Qwen3 kol korumasi (danisman 1 Aralik). Doner: (hata_metni|None, uyari|None)."""
    r = st.get("reasoning_output_tokens")
    if blok["sablon"] == "kapali" and (r is None or r > 1):
        return "Qwen3 KAPALI kolda dusunme token %s (<= 1 olmaliydi): sablon uygulanmamis" % r, None
    if blok["sablon"] == "acik" and not (r or 0) > 0:
        return "Qwen3 ACIK kolda dusunme token %s (> 0 olmaliydi)" % r, None
    if blok["dusunme"] == "on" and not blok["sablon"] and not (r or 0) > 0:
        return None, "dusunme acik modelde dusunme token 0 (LM Studio dusunmeyi ayiramamis olabilir)"
    return None, None


def kosu_yap(a, k, blok, ctx, deneme):
    kid = "%s_d%d" % (k["kosu_id"], deneme)
    rec = {"kosu_id": k["kosu_id"], "deneme": deneme, "oturum": ctx["oturum"], "blok": blok["blok"], "blok_kimligi": ctx["blok_kimligi"],
           "config": blok["config"], "model": blok["model"], "dusunme": blok["dusunme"], "sablon": blok["sablon"],
           "sablon_sha256": ctx.get("sablon_sha256"), "tekrar": k["tekrar"], "istem": k["istem"], "gorev": k["gorev"], "format": k["format"],
           "istem_sha256": k["istem_sha256"], "max_output_tokens": k["max_output_tokens"], "baslangic": simdi(), "uyarilar": []}
    yol = os.path.join(PAKET, k["istem_dosya"])
    metin_b = open(yol, "rb").read()
    if hashlib.sha256(metin_b).hexdigest() != k["istem_sha256"]:
        raise OturumDur("istem dosyasi degismis: " + k["istem_dosya"])
    metin = metin_b.decode("utf-8")
    pm_rel = "pm/%s.plist" % kid
    try:
        with Guc(a, os.path.join(ctx["klasor"], pm_rel)) as g:
            y = yukle(a, blok["model"])
            rec.update({"model_load_s": y["model_load_s"], "ps": y["ps"]})
            bekle, bayrak, mw, termal, iz = sogu(a, g, ctx.get("bosta"), ctx.get("onceki_bitis"))
            rec.update({"soguma_sn": bekle, "termal_bayrak": bayrak, "soguma_son_mw": mw, "soguma_termal": termal, "soguma_izi_5sn_mw": iz,
                        "soguma_esigi_mw": en.soguma_esigi(ctx["bosta"]["birlesik_mw"], a.soguma_esik, a.soguma_pay_mw) if ctx.get("bosta") else None})
            z, sonuc, sayac, hata = istek(a, blok["model"], metin, k["max_output_tokens"], os.path.join(ctx["klasor"], "ham", kid + ".olaylar.jsonl"))
            if a.enerjili:
                time.sleep(1.0)
        ctx["onceki_bitis"] = time.time()
        z.update({"t_yukle_bas": y["t_yukle_bas"], "t_yukle_son": y["t_yukle_son"]})
        rec.update({"zaman": z, "olay_sayilari": sayac})
        if hata:
            rec.update({"durum": "hata", "hata": hata})
            return rec
        st = sonuc.get("stats", {})
        cevap, dusunme = metinler(sonuc)
        for ad, icerik in (("cevap", cevap), ("dusunme", dusunme)):
            p = "ham/%s.%s.txt" % (kid, ad)
            open(os.path.join(ctx["klasor"], p), "w", encoding="utf-8").write(icerik)
            rec[ad + "_dosya"] = p
        json.dump(sonuc, open(os.path.join(ctx["klasor"], "ham", kid + ".sonuc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        rec.update({"stats": st, "input_tokens": st.get("input_tokens"), "total_output_tokens": st.get("total_output_tokens"),
                    "reasoning_output_tokens": st.get("reasoning_output_tokens"), "tokens_per_second": st.get("tokens_per_second"),
                    "ttft_sunucu_sn": st.get("time_to_first_token_seconds"),
                    "kesildi": int((st.get("total_output_tokens") or 0) >= k["max_output_tokens"] - 1),
                    "cevap_md5": hashlib.md5(cevap.encode()).hexdigest()[:8], "cevap_bos": int(not cevap.strip())})
        if st.get("model_load_time_seconds"):
            rec["uyarilar"].append("istekte model yukleme suresi var: %s" % st["model_load_time_seconds"])
        if (st.get("input_tokens") or 0) > k["istem_bayt"] + 256:
            rec["uyarilar"].append("input_tokens bayt ust sinirini asti")
        hata, uyari = koruma(blok, st)
        if uyari:
            rec["uyarilar"].append(uyari)
        if a.enerjili:
            s, info = ed.load_samples(os.path.join(ctx["klasor"], pm_rel))
            rec["pm_dosya"] = pm_rel
            rec["pm_bilgi"] = info
            rec["enerji"] = en.kosu_enerjisi(s, z, ctx.get("bosta"))
            rec["yukleme_enerjisi"] = en.pencere(s, y["t_yukle_bas"], y["t_yukle_son"], ctx.get("bosta"))
        if hata:
            rec.update({"durum": "koruma", "hata": hata})
            return rec
        rec["durum"] = "tamam"
        return rec
    except OturumDur:
        raise
    except KeyboardInterrupt:
        rec.update({"durum": "hata", "hata": "kullanici durdurdu (Ctrl+C)"})
        raise
    except Exception as e:                       # noqa: BLE001
        rec.update({"durum": "hata", "hata": "%s: %s" % (type(e).__name__, str(e)[:300])})
        return rec
    finally:
        rec["bitis"] = simdi()


def ozet_satiri(r):
    e = (r.get("enerji") or {})
    return "%-24s %-6s %5s tok %6s dusunme  %5s tok/sn  E_first %s mWh  soguma %ss (son %s mW, esik %s)%s%s" % (
        r["kosu_id"], r["durum"], r.get("total_output_tokens"), r.get("reasoning_output_tokens"),
        ("%.1f" % r["tokens_per_second"]) if r.get("tokens_per_second") else "-", e.get("E_first_net_mwh", "-"), r.get("soguma_sn"), ("%.0f" % r["soguma_son_mw"]) if r.get("soguma_son_mw") else "-",
        ("%.0f" % r["soguma_esigi_mw"]) if r.get("soguma_esigi_mw") else "-",
        "  KESILDI" if r.get("kesildi") else "", ("  HATA: " + r["hata"]) if r.get("hata") else "")


def on_denetim(a, bekleyen, klasor):
    """Kullanici ayrilmadan once: plandaki her model yuklenebiliyor mu (lms ps denetimiyle), Qwen3 sablon dosyalari okunuyor mu,
    diskte yer var mi. Gece bir modelin anahtari yanlis ya da yuklenemez cikip butun geceyi kaybettirmesin (5 Aralik)."""
    print("\n== On denetim (kullanici ayrilmadan once)")
    modeller_ = []
    for b, _ in bekleyen:
        if b["model"] not in modeller_:
            modeller_.append(b["model"])
    sorun = []
    for m in modeller_:
        if m in QWEN3_DOSYA:
            try:
                s_ = sablon_oku(a, m)
                print("  sablon dosyasi %-28s %s, SHA %s" % (m, s_["durum"], s_["sha256"][:8]))
            except Exception as e:               # noqa: BLE001
                sorun.append("%s sablon dosyasi okunamadi: %r" % (m, e))
        try:
            y = yukle(a, m)
            print("  yukleme %-36s TAMAM  %.1f sn  %s" % (m, y["model_load_s"], y["ps"].get("SIZE", "")))
        except Exception as e:                   # noqa: BLE001
            sorun.append("%s yuklenemedi: %s" % (m, str(e)[:200]))
            print("  yukleme %-36s HATA" % m)
    sh([a.lms, "unload", "--all"], 120)
    bos_gb = shutil.disk_usage(klasor).free / 1e9
    gerek_gb = len(bekleyen) * 0.03 + 1.0 if a.enerjili else 0.5     # powermetrics kaydi ~0,25 MB/sn; kosu basina ~30 MB pay
    print("  disk: bos %.1f GB, tahmini gereken %.1f GB" % (bos_gb, gerek_gb))
    if bos_gb < gerek_gb:
        sorun.append("diskte yer yetersiz (%.1f GB bos, %.1f GB gerekli)" % (bos_gb, gerek_gb))
    if sorun:
        raise SystemExit("HATA: on denetim gecmedi; kosu baslamadi:\n  - " + "\n  - ".join(sorun))
    print("  on denetim GECTI")


# ── alt komut: kos ───────────────────────────────────────────────────────────
def kos(a):
    a.enerjili = not a.enerjisiz
    if a.enerjili and os.geteuid() != 0:
        raise SystemExit('HATA: enerji icin powermetrics root ister: sudo "$(which python3)" kosu.py kos ...  (deneme icin --enerjisiz)')
    plan = json.load(open(a.plan, encoding="utf-8"))
    plan_sha = sha_dosya(a.plan)
    klasor = a.klasor or os.path.join(BURASI, "kosular", plan["plan"])
    for alt in ("", "ham", "pm"):
        os.makedirs(os.path.join(klasor, alt), exist_ok=True)
    kayit_yolu = os.path.join(klasor, "kayitlar.jsonl")
    onceki = jsonl_oku(kayit_yolu)
    eski_plan = [o for o in jsonl_oku(os.path.join(klasor, "oturumlar.jsonl")) if o.get("plan_sha256") != plan_sha]
    if eski_plan:
        raise SystemExit("HATA: %s klasoru baska bir plan dosyasiyla baslatilmis; plan degistirilemez (yeni klasor: --klasor)" % klasor)
    tamam = {r["kosu_id"] for r in onceki if r.get("durum") == "tamam"}
    denemeler = {}
    for r in onceki:
        denemeler[r["kosu_id"]] = max(denemeler.get(r["kosu_id"], 0), r["deneme"])

    print("== Oturum acilisi (kosu.py surum %s)" % SURUM)
    dondurma = dondurma_denetle(plan)
    print("istem dondurma ozeti: %s (plan ve DONDURMA.json ile ayni)" % dondurma[:12])
    ayar = ayar_denetle() if not a.ayar_denetimi_yok else "(atlandi: --ayar-denetimi-yok)"
    print("ayar kilidi: " + ayar.splitlines()[-1])
    kapi = kapi_denetle(a.kapi_saat) if not a.kapi_yok else None
    print("oturum kapisi: %s" % ("kabul %s, %.1f tok/sn" % (kapi["tarih"], kapi["tps"]) if kapi else "(atlandi: --kapi-yok)"))
    saglik(a.base)
    oturum = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    bekleyen = [(b, k) for b in plan["bloklar"] for k in b["kosular"] if k["kosu_id"] not in tamam]
    if a.sinir:
        bekleyen = bekleyen[:a.sinir]
    _, lv = sh([a.lms, "version"], 60)
    oturum_kaydi = {"oturum": oturum, "baslangic": simdi(), "plan": a.plan, "plan_sha256": plan_sha, "plan_adi": plan["plan"],
                    "istem_dondurma": dondurma, "ayar_kilidi": ayar, "kapi": kapi, "enerjili": a.enerjili, "sinir": a.sinir,
                    "tamam_onceden": len(tamam), "bu_oturumda_planlanan": len(bekleyen), "python": sys.version.split()[0],
                    "platform": platform.platform(), "lms_version": lv.stdout.strip()[-200:], "argumanlar": {k: v for k, v in vars(a).items() if k != "func"},
                    "kosu_py_surum": SURUM, "betik_sha256": {f: sha_dosya(os.path.join(BURASI, f)) for f in ("kosu.py", "enerji.py", "enerji_dogrula.py", "sablon_ayar.py") if os.path.exists(os.path.join(BURASI, f))}}
    jsonl_ekle(os.path.join(klasor, "oturumlar.jsonl"), oturum_kaydi)
    print("plan %s: %d kosu, %d tamam, bu oturumda %d kosu (klasor %s)" % (plan["plan"], plan["kosu_sayisi"], len(tamam), len(bekleyen), klasor))
    if not bekleyen:
        print("Kosulacak bir sey yok.")
        return 0
    if not a.on_denetim_yok:
        on_denetim(a, bekleyen, klasor)
    degisen_sablon = set()
    durum = 0
    uyku = None
    if a.enerjili:                               # gece gozetimsiz kosu: sistem uykusunu engelle (ekranin uyumasina izin verilir)
        try:
            uyku = subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            print("UYARI: caffeinate baslatilamadi; sistem uykusu engellenmedi")
    if a.ekran_paylasimi == "yasak":
        print("\nEKRAN PAYLASIMI KAPALIYKEN OLCUM: simdi ekran paylasimindan cikabilirsiniz. Olcum baglanti kesildikten %g sn sonra baslar;"
              "\nkosu sirasinda baglanirsaniz olcum duraklar, ciktiginizda devam eder." % a.yerlesme_sn, flush=True)
        oturum_kaydi["ilk_ekran_bekleme_sn"] = ekran_kapanmasini_bekle(a, "oturum basi")
    try:
        sira = []
        for b, k in bekleyen:
            if not sira or sira[-1][0] is not b:
                sira.append((b, []))
            sira[-1][1].append(k)
        atlanan = []
        ardisik_atlanan = 0
        for b, kosular in sira:
            blok_kimligi = "%s@%s" % (b["blok"], oturum)
            try:
                print("\n== Blok %s: %s (%s), dusunme %s, sablon %s, %d kosu" % (b["blok"], b["config"], b["model"], b["dusunme"], b["sablon"], len(kosular)))
                ekran_bekleme = ekran_kapanmasini_bekle(a, "blok %s basi" % b["blok"])
                ekran = ekran_paylasimi_acik()
                if a.ekran_paylasimi == "gerekli" and not ekran:
                    raise OturumDur("ekran paylasimi kapali (karar: olcumler hep ekran paylasimi acikken)")
                bk = {"blok_kimligi": blok_kimligi, "blok": b["blok"], "oturum": oturum, "config": b["config"], "model": b["model"],
                      "ekran_paylasimi": ekran, "ekran_durumu": ekran_durumu(), "ekran_bekleme_sn": ekran_bekleme,
                      "ekran_belirsiz": bool(getattr(a, "ekran_belirsiz", False)), "baslangic": simdi()}
                sablon = None
                if b["sablon"]:
                    print("  sablon: %s -> %s (dogrulamali)" % (b["model"], b["sablon"]))
                    degisen_sablon.add(b["model"])
                    sablon = sablon_ayarla(a, b["model"], b["sablon"])
                    bk["sablon"] = {k_: v for k_, v in sablon.items() if k_ != "sablon_ayar_ciktisi"}
                    bk["sablon_ayar_ciktisi"] = sablon["sablon_ayar_ciktisi"]
                sh([a.lms, "unload", "--all"], 120)
                print("  bosta olcum %g sn" % a.bosta_sn)
                for _b in range(5):
                    bosta = bosta_olc(a, os.path.join(klasor, "pm", "%s_bosta_bas.plist" % blok_kimligi.replace("@", "_")), a.bosta_sn)
                    if a.ekran_paylasimi == "yasak" and not getattr(a, "ekran_belirsiz", False) and ekran_paylasimi_acik():
                        print("  bosta olcum sirasinda ekran paylasimi acildi; yeniden olculecek")
                        ekran_kapanmasini_bekle(a, "bosta olcum")
                        continue
                    if bosta and bosta["birlesik_mw"] > a.bosta_ust_mw and _b < 4:
                        print("  bosta taban yuksek (%.0f mW > %g): 60 sn sonra yeniden olculecek" % (bosta["birlesik_mw"], a.bosta_ust_mw), flush=True)
                        bk.setdefault("bosta_yuksek_olcumler", []).append(round(bosta["birlesik_mw"]))
                        time.sleep(60)
                        continue
                    break
                bk["bosta_bas"] = bosta
                if bosta:
                    print("  bosta taban: %.0f mW (termal %s)" % (bosta["birlesik_mw"], ",".join(bosta["termal"])))
                print("  isinma kosusu (sayilmaz)")
                try:
                    y = yukle(a, b["model"])
                    z, sonuc, _, hata = istek(a, b["model"], ISINMA_ISTEMI, 256)
                    bk["isinma"] = {"model_load_s": y["model_load_s"], "hata": hata, "sure_sn": round(z["t_bitis"] - z["t_gonder"], 2),
                                    "cevap_md5": hashlib.md5(metinler(sonuc)[0].encode()).hexdigest()[:8] if sonuc else None}
                except Exception as e:               # noqa: BLE001
                    bk["isinma"] = {"hata": repr(e)[:300]}
                denemeler_gpu = {}
                ctx = {"oturum": oturum, "blok_kimligi": blok_kimligi, "klasor": klasor, "bosta": bosta, "onceki_bitis": time.time(),
                       "sablon_sha256": sablon["sha256"] if sablon else None}
                for i, k in enumerate(kosular, 1):
                    for _ekran_deneme in range(5):
                        deneme = denemeler.get(k["kosu_id"], 0) + 1
                        denemeler[k["kosu_id"]] = deneme
                        eb = ekran_kapanmasini_bekle(a, k["kosu_id"])
                        if eb:
                            ctx["onceki_bitis"] = time.time()
                        try:
                            ed0 = ekran_durumu()
                            r = kosu_yap(a, k, b, ctx, deneme)
                            ed_ = ekran_durumu()
                            # 5 Aralik karari: ekran paylasimi kosuyu durdurmaz (serbest); durum kosu basinda ve sonunda kaydedilir
                            r["ekran_paylasimi_bas"] = ed0["surec"]
                            r["ekran_degisti"] = int(ed0["surec"] != ed_["surec"])
                            r["ekran_paylasimi"] = ed_["surec"]
                            r["ekran_port5900"] = ed_["port5900"]
                            r["ekran_bekleme_sn"] = eb
                            r["ekran_belirsiz"] = bool(getattr(a, "ekran_belirsiz", False))
                        except KeyboardInterrupt:
                            jsonl_ekle(kayit_yolu, {"kosu_id": k["kosu_id"], "deneme": deneme, "oturum": oturum, "blok_kimligi": blok_kimligi,
                                                    "durum": "hata", "hata": "kullanici durdurdu (Ctrl+C)", "bitis": simdi()})
                            raise
                        # yasak modunda kosu sirasinda ekran paylasimi acildiysa olcum kosul disi: kayit tutulur, kosu yeniden yapilir
                        gecersiz_ekran = (a.ekran_paylasimi == "yasak" and not getattr(a, "ekran_belirsiz", False)
                                          and r["ekran_paylasimi"] and r["durum"] == "tamam")
                        if gecersiz_ekran:
                            r.update({"durum": "hata", "hata": "ekran paylasimi kosu sirasinda acildi (olcum kosul disi, yeniden yapilacak)"})
                        # GPU frekans korumasi (5 Aralik gece oturumu: frekans 1050-1510 MHz'e dustu, enerji %3-35 dustu, termal Nominal)
                        mhz = (r.get("enerji") or {}).get("gpu_mhz_decode")
                        gpu_dusuk = r["durum"] == "tamam" and mhz is not None and mhz < a.gpu_esik_oran * a.gpu_ref_mhz
                        r["gpu_dusuk"] = int(bool(gpu_dusuk))
                        tekrar_gpu = gpu_dusuk and denemeler_gpu.get(k["kosu_id"], 0) < 2
                        if tekrar_gpu:
                            denemeler_gpu[k["kosu_id"]] = denemeler_gpu.get(k["kosu_id"], 0) + 1
                            r.update({"durum": "hata", "hata": "GPU frekansi dusuk (%s MHz < %.0f): olcum kosul disi, yeniden yapilacak" % (mhz, a.gpu_esik_oran * a.gpu_ref_mhz)})
                        elif gpu_dusuk:
                            r["uyarilar"].append("GPU frekansi 3 denemede de dusuk (%s MHz); kosu isaretli olarak tutuldu" % mhz)
                        jsonl_ekle(kayit_yolu, r)
                        print("  [%d/%d] %s" % (i, len(kosular), ozet_satiri(r)), flush=True)
                        if tekrar_gpu:
                            print("        GPU frekansi dusuk: 60 sn ek bekleme, kosu yeniden yapilacak", flush=True)
                            time.sleep(60)
                            ctx["onceki_bitis"] = time.time()
                            continue
                        if not gecersiz_ekran:
                            break
                    ctx["ardisik_hata"] = ctx.get("ardisik_hata", 0) + 1 if r["durum"] == "hata" else 0
                    for u in r.get("uyarilar", []):
                        print("        UYARI: " + u)
                    if r["durum"] == "koruma":
                        raise BlokAtla(r["hata"])
                    if ctx["ardisik_hata"] >= 3:
                        raise BlokAtla("art arda 3 kosu hata verdi (son: %s)" % r.get("hata"))
                sh([a.lms, "unload", "--all"], 120)
                bk["bosta_son"] = bosta_olc(a, os.path.join(klasor, "pm", "%s_bosta_son.plist" % blok_kimligi.replace("@", "_")), a.bosta_sn)
                bk["bitis"] = simdi()
                jsonl_ekle(os.path.join(klasor, "bloklar.jsonl"), bk)
            except BlokAtla as e:
                print("\nBLOK ATLANDI (%s): %s\nSonraki bloga geciliyor." % (b["blok"], e), flush=True)
                atlanan.append(b["blok"])
                durum = 2
                try:
                    sh([a.lms, "unload", "--all"], 120)
                except Exception:                # noqa: BLE001
                    pass
                jsonl_ekle(os.path.join(klasor, "bloklar.jsonl"), {"blok_kimligi": blok_kimligi, "blok": b["blok"], "oturum": oturum,
                                                                   "config": b["config"], "atlandi": True, "neden": str(e)[:500], "bitis": simdi()})
                # 6 Aralik: sunucu cokmusse ya da ust uste iki blok atlandiysa sorun modelde degil ortamda; kalan bloklari
                # dakikalar icinde "atlandi" diye harcamak yerine bir kez sunucuyu yeniden baslatmayi dene, olmazsa oturumu durdur.
                ardisik_atlanan += 1
                if not sunucu_ayakta(a.base):
                    print("  LM Studio sunucusu yanit vermiyor: bir kez yeniden baslatiliyor", flush=True)
                    try:
                        sh([a.lms, "server", "start", "--port", a.base.rsplit(":", 1)[-1].strip("/")], 120)
                    except Exception:            # noqa: BLE001
                        pass
                    time.sleep(30)
                    if not sunucu_ayakta(a.base):
                        raise OturumDur("LM Studio sunucusu yeniden baslatilamadi (blok %s atlandiktan sonra). Ayni komutla devam edin." % b["blok"])
                if ardisik_atlanan >= 2:
                    raise OturumDur("ust uste iki blok atlandi (son: %s): sorun ortamda olabilir. Kayitlara bakip ayni komutla devam edin." % b["blok"])
                continue
            ardisik_atlanan = 0
        if atlanan:
            print("\nATLANAN BLOKLAR: %s (ayni komut yeniden calistirilinca yeniden denenir)" % ", ".join(atlanan))
    except OturumDur as e:
        print("\nOTURUM DURDU: %s" % e)
        durum = 2
    except KeyboardInterrupt:
        print("\nKullanici durdurdu. Kaldigi yerden devam icin ayni komutu yeniden calistirin.")
        durum = 130
    finally:
        sh([a.lms, "unload", "--all"], 120)
        if kullanici():                          # sudo ile yazilan dosyalar kullaniciya gecsin (puanla.py, enerji.py yazabilsin)
            subprocess.run(["chown", "-R", kullanici(), os.path.dirname(os.path.abspath(klasor)) if os.path.basename(os.path.dirname(os.path.abspath(klasor))) == "kosular" else klasor])
        for m in sorted(degisen_sablon):
            try:
                s = sablon_oku(a, m)
                if s["durum"] != "acik":
                    print("sablon varsayilana donduruluyor: %s -> acik" % m)
                    sablon_ayarla(a, m, "acik", dogrula=False)
            except Exception as e:               # noqa: BLE001
                print("UYARI: %s sablonu varsayilana dondurulemedi: %r (elle: python3 sablon_ayar.py --model %s --durum acik)" % (m, e, m))
                durum = durum or 3
    tum = jsonl_oku(kayit_yolu)
    son = {}
    for r in tum:
        son[r["kosu_id"]] = r
    sayim = {}
    for r in son.values():
        sayim[r["durum"]] = sayim.get(r["durum"], 0) + 1
    print("\nOzet (her kosunun son denemesi): %s | plan %d kosu, tamam %d" % (sayim, plan["kosu_sayisi"], sayim.get("tamam", 0)))
    # 6 Aralik: plan tamamlandiysa kosu sonrasi islemler (puanlama, kosu basina JSON, butunluk listesi, zip) kendiliginden.
    # Kullanicinin kendi oturum kabuguyla calisir (sudo'nun PATH'inde node olmayabilir; TOON/TONL ayristiricilari node ister).
    if sayim.get("tamam", 0) == plan["kosu_sayisi"] and not a.sonrasi_yok:
        komut = "cd %s && python3 kosu_sonrasi.py %s" % (shlex.quote(BURASI), shlex.quote(os.path.abspath(klasor)))
        try:
            if kullanici():
                subprocess.run(["sudo", "-u", kullanici(), "-H", (pwd.getpwnam(kullanici()).pw_shell or "/bin/zsh"), "-lc", komut])
            else:
                subprocess.run(["/bin/sh", "-c", komut])
        except Exception as e:                   # noqa: BLE001
            print("UYARI: kosu sonrasi islemler calismadi (%r). Elle: python3 kosu_sonrasi.py %s" % (e, klasor))
    return durum


# ── alt komut: kontrol ───────────────────────────────────────────────────────
def modeller():
    with open(os.path.join(BURASI, "models.csv"), encoding="utf-8") as f:
        return {r["config_id"]: r for r in csv.DictReader(f)}


def kol(r):
    s = ("kapali" if r["thinking"] == "off" else "acik") if r["checkpoint"].startswith("Qwen3-") else None
    return {"config": r["config_id"], "model": r["lmstudio_key"], "dusunme": r["thinking"], "sablon": s,
            "cap": 12288 if r["thinking"] == "on" else 4096}


def istem_metni(istem, fmt):
    return open(os.path.join(PAKET, "istemler", "hazir", "%s_%s.txt" % (istem, fmt)), encoding="utf-8").read()


def tek(a, k, metin, cap):
    y = yukle(a, k["model"])
    z, sonuc, _, hata = istek(a, k["model"], metin, cap)
    if hata:
        raise RuntimeError(hata)
    st = sonuc.get("stats", {})
    c, d = metinler(sonuc)
    return {"model_load_s": y["model_load_s"], "cevap_md5": hashlib.md5(c.encode()).hexdigest()[:8], "dusunme_md5": hashlib.md5(d.encode()).hexdigest()[:8],
            "ttft": st.get("time_to_first_token_seconds"), "tokens": st.get("total_output_tokens"), "reasoning": st.get("reasoning_output_tokens")}


def kontrol(a):
    a.enerjili = False
    saglik(a.base)
    m = modeller()
    sonuc = {"tarih": simdi(), "aile": [], "isinma": []}
    degisen = set()
    try:
        if a.tur in ("aile", "hepsi"):
            print("== Aile kontrolu (danisman 1 Aralik): yeniden yukle -> ayni istem -> cikti ayni mi")
            for c in a.aile.split(","):
                k = kol(m[c])
                if k["sablon"]:
                    degisen.add(k["model"])
                    sablon_ayarla(a, k["model"], k["sablon"])
                for istem, fmt in (("t1_1", "json"), ("t3_1", "yaml")):
                    r1 = tek(a, k, istem_metni(istem, fmt), k["cap"])
                    r2 = tek(a, k, istem_metni(istem, fmt), k["cap"])
                    ayni = r1["cevap_md5"] == r2["cevap_md5"] and r1["dusunme_md5"] == r2["dusunme_md5"] and r1["tokens"] == r2["tokens"]
                    sonuc["aile"].append({"config": c, "model": k["model"], "istem": "%s_%s" % (istem, fmt), "A": r1, "B": r2, "ayni": ayni})
                    print("  %-4s %-30s %s_%s  A %s/%s tok  B %s/%s tok  -> %s" % (c, k["model"], istem, fmt, r1["cevap_md5"], r1["tokens"], r2["cevap_md5"], r2["tokens"], "AYNI" if ayni else "FARKLI"))
        if a.tur in ("isinma", "hepsi"):
            k = kol(m[a.isinma_config])
            print("== Isinma kontrolu (P7.10): %s. (a) yukle -> istem; (b) yukle -> isinma -> yukle -> istem" % k["model"])
            if k["sablon"]:
                degisen.add(k["model"])
                sablon_ayarla(a, k["model"], k["sablon"])
            for istem, fmt in (("t1_1", "json"), ("t3_1", "toon"), ("t2_1", "xml")):
                h0 = tek(a, k, istem_metni(istem, fmt), k["cap"])
                tek(a, k, ISINMA_ISTEMI, 256)
                h1 = tek(a, k, istem_metni(istem, fmt), k["cap"])
                soguk = h0["ttft"] and h1["ttft"] and abs(h1["ttft"] - h0["ttft"]) / h0["ttft"] < 0.25
                ayni = h0["cevap_md5"] == h1["cevap_md5"] and h0["tokens"] == h1["tokens"]
                sonuc["isinma"].append({"istem": "%s_%s" % (istem, fmt), "H0": h0, "H1": h1, "ayni": ayni, "ilk_token_soguk": bool(soguk)})
                print("  %s_%s  H0 %s ilk token %.3f sn | H1 %s ilk token %.3f sn -> %s, ilk token %s" % (istem, fmt, h0["cevap_md5"], h0["ttft"] or 0, h1["cevap_md5"], h1["ttft"] or 0,
                      "AYNI" if ayni else "FARKLI", "soguk (isinma sizmiyor)" if soguk else "FARKLI DUZEY"))
    finally:
        sh([a.lms, "unload", "--all"], 120)
        for mo in sorted(degisen):
            if sablon_oku(a, mo)["durum"] != "acik":
                print("sablon varsayilana donduruluyor: %s -> acik" % mo)
                sablon_ayarla(a, mo, "acik", dogrula=False)
    tum = [x["ayni"] for x in sonuc["aile"]] + [x["ayni"] and x["ilk_token_soguk"] for x in sonuc["isinma"]]
    sonuc["gecti"] = all(tum) if tum else None
    yol = os.path.join(BURASI, "kontrol_%s.json" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    json.dump(sonuc, open(yol, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\nKONTROL: %s -> %s" % ("GECTI" if sonuc["gecti"] else "BASARISIZ", yol))
    return 0 if sonuc["gecti"] else 1


# ── alt komut: token ─────────────────────────────────────────────────────────
def token(a):
    a.enerjili = False
    saglik(a.base)
    m = modeller()
    yol = os.path.join(BURASI, "istem_tokenlari.csv")
    satirlar = []
    istemler = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(PAKET, "istemler", "hazir", "*.txt")))
    degisen = set()
    sorun = 0
    try:
        for c in a.config.split(","):
            k = kol(m[c])
            if k["sablon"]:
                degisen.add(k["model"])
                sablon_ayarla(a, k["model"], k["sablon"])
            yukle(a, k["model"])
            for ad in istemler:
                metin = open(os.path.join(PAKET, "istemler", "hazir", ad + ".txt"), encoding="utf-8").read()
                _, sonuc, _, hata = istek(a, k["model"], metin, 1)
                if hata:
                    raise RuntimeError("%s %s: %s" % (c, ad, hata))
                n = sonuc["stats"]["input_tokens"]
                sig = n + k["cap"] <= BAGLAM
                sorun += not sig
                satirlar.append({"config": c, "model": k["model"], "istem": ad.rsplit("_", 1)[0], "format": ad.rsplit("_", 1)[1],
                                 "bayt": len(metin.encode()), "input_tokens": n, "azami_cikti": k["cap"], "baglama_sigar": int(sig)})
            print("  %-4s %-30s %d istem, input_tokens %d-%d" % (c, k["model"], len(istemler), min(s["input_tokens"] for s in satirlar if s["config"] == c), max(s["input_tokens"] for s in satirlar if s["config"] == c)))
    finally:
        sh([a.lms, "unload", "--all"], 120)
        for mo in sorted(degisen):
            if sablon_oku(a, mo)["durum"] != "acik":
                sablon_ayarla(a, mo, "acik", dogrula=False)
    eski = []
    if os.path.exists(yol):
        eski = [r for r in csv.DictReader(open(yol, encoding="utf-8")) if r["config"] not in a.config.split(",")]
    tum = eski + satirlar
    with open(yol, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(satirlar[0]))
        w.writeheader()
        w.writerows(tum)
    print("TOKEN: %d satir -> %s; baglama sigmayan: %d" % (len(satirlar), yol, sorun))
    return 1 if sorun else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    alt = ap.add_subparsers(dest="komut", required=True)
    ortak = argparse.ArgumentParser(add_help=False)
    ortak.add_argument("--lms", default="lms")
    ortak.add_argument("--base", default="http://localhost:1234")
    ortak.add_argument("--sablon-kok", help="Qwen3 ayar dosyalari klasoru (varsayilan: kullanicinin ~/.lmstudio/... mlx-community)")
    ortak.add_argument("--istek-zaman-asimi", type=float, default=900, help="akista iki veri arasi en uzun bekleme (sn)")
    ortak.add_argument("--soguma-min", type=float, default=SOGUMA_MIN)
    ortak.add_argument("--soguma-esik", type=float, default=SOGUMA_ESIK, help="son 5 sn ortalama guc <= esik x bosta tabani")
    ortak.add_argument("--soguma-pay-mw", type=float, default=SOGUMA_PAY_MW, help="esige eklenen mutlak pay (mW); kuru denemeden (3 Aralik)")
    k = alt.add_parser("kos", parents=[ortak])
    k.add_argument("--plan", required=True)
    k.add_argument("--klasor")
    k.add_argument("--sinir", type=int, help="bu oturumda en fazla N kosu (kuru deneme)")
    k.add_argument("--enerjisiz", action="store_true", help="powermetrics olmadan (yalniz deneme; olcum sayilmaz)")
    k.add_argument("--powermetrics", default="/usr/bin/powermetrics")
    k.add_argument("--bosta-sn", type=float, default=60.0)
    k.add_argument("--kapi-saat", type=float, default=3.0, help="oturum kapisi kabulunun en fazla kac saat once olabilecegi")
    k.add_argument("--kapi-yok", action="store_true", help="(yalniz deneme) oturum kapisi denetimini atla")
    k.add_argument("--ayar-denetimi-yok", action="store_true", help="(yalniz deneme) ayar_kilidi denetimini atla")
    k.add_argument("--ekran-paylasimi", choices=["gerekli", "yasak", "serbest"], default="gerekli",
                   help="gerekli: olcum ekran paylasimi acikken; yasak: olcum yalniz kapaliyken; serbest: paylasim kosuyu durdurmaz, kosu basi/sonu durumu kaydedilir (tam kosu, 5 Aralik)")
    k.add_argument("--yerlesme-sn", type=float, default=120.0, help="yasak modunda baglanti kesildikten sonra beklenecek sure")
    k.add_argument("--ekran-azami-bekleme-sn", type=float, default=1800.0,
                   help="yasak modunda paylasimin kapanmasi icin en uzun bekleme; asilirsa kosu surer, kayitlar 'ekran_belirsiz' olur")
    k.add_argument("--on-denetim-yok", action="store_true", help="(yalniz deneme) modellerin on yukleme denetimini atla")
    k.add_argument("--gpu-ref-mhz", type=float, default=GPU_REF_MHZ)
    k.add_argument("--gpu-esik-oran", type=float, default=GPU_ESIK_ORAN)
    k.add_argument("--bosta-ust-mw", type=float, default=BOSTA_UST_MW)
    k.add_argument("--sonrasi-yok", action="store_true", help="plan bitince kosu_sonrasi.py'yi (puanlama, JSON, zip) calistirma")
    c = alt.add_parser("kontrol", parents=[ortak])
    c.add_argument("--tur", choices=["aile", "isinma", "hepsi"], default="hepsi")
    c.add_argument("--aile", default="m01,m02,m05,m11", help="aile basina bir model (Qwen3 daha once denendi; m11 dusunme acik kol)")
    c.add_argument("--isinma-config", default="m04")
    t = alt.add_parser("token", parents=[ortak])
    t.add_argument("--config", default="m01,m02,m03,m04,m05,m06,m07,m08,m09,m10,m11,m12")
    a = ap.parse_args()
    paket_denetle()
    if a.komut in ("kontrol", "token") and kok_mu():
        raise SystemExit("HATA: %s sudo olmadan calistirilir" % a.komut)
    sys.exit({"kos": kos, "kontrol": kontrol, "token": token}[a.komut](a))


if __name__ == "__main__":
    main()
