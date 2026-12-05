#!/usr/bin/env python3
"""Oturum kapisi: her olcum oturumunun BASINDA calistirilir (danisman karari, 1 Aralik 2026).

Neden: Ayni model farkli oturumlarda 21,4 ve 41,5 token/sn verdi (nedeni bilinmiyor). Iki kat hiz farki enerjiyi de
oturuma baglar; blok ici rastgele siralama bunu duzeltmez. Bu betik
  1) ortami kaydeder (pmset -g, guc kaynagi, dusuk guc modu, Spotlight/arka plan islemleri, uzaktan ekran oturumu, termal durum),
  2) sabit bir REFERANS KOSU yapar: ayni model, ayni istem, her olcumden once yeniden yukleme, 3 tekrar, medyan,
  3) token/sn, enerji ve cikti kimligini onceki KABUL EDILEN oturumlarin medyanlariyla karsilastirir;
     fark %5'ten buyukse (veya cikti kimligi degistiyse) OTURUM BASLAMAZ (cikis kodu 1).

Kesin durdurma (referans kosusuna bile gecilmez): dusuk guc modu acik, guc kaynagi pil, ekran paylasimi kosulu saglanmiyor
(karar 1 Aralik 2026: olcumler HEP ekran paylasimi acikken yapilir; --ekran-paylasimi gerekli varsayilandir).
Uyari (kayda gecer, karari referans kosu verir): yuksek CPU kullanan arka plan islemleri, uzaktan ekran oturumu, Spotlight indeksleme,
  termal hiz siniri, varsayilan olmayan enerji modu.

Ek: CACHE_CHECK (danisman 28 Ekim eki, 3. onlem): ayni istemi art arda iki kez gonderir (arada yeniden yukleme yok), sonra yeniden
yukleyip bir kez daha gonderir. Ikinci istegin ilk token suresi belirgin kisaysa (< %50) onbellek calisiyordur; yeniden yukleme sonrasi
ilk token suresi ve cikti kimligi ilk istekle ayniysa yeniden yukleme onbellegi temizliyordur (SAP-01 varsayimi). Yeniden yukleme
temizlemiyorsa oturum BASLAMAZ. Sonuc cache_check.json (machine.txt'nin yanina konmali) ve referans.json icine yazilir.

Ilk oturum (gecmis bos): temel olusturulur, oturum kabul edilir ama "dogrulanmadi" notu duser; ikinci oturumdan itibaren kapi isler.
Reddedilen oturum gecmise EKLENMEZ. Temel kasitli sifirlanacaksa `--yeni-temel` (eski gecmis arsivlenir; bu danismana bildirilmelidir).

Kullanim (enerji dahil; sudo gerekir; yukleme_sonrasi_test.py, enerji_dogrula.py ve paralel_testi.py ayni klasorde olmali):
  lms server start --port 1234
  sudo "$(which python3)" oturum_kapisi.py --lms "$(which lms)"
Enerjisiz (yalniz ortam + token/sn + cikti kimligi; sudo gerekmez):
  python3 oturum_kapisi.py --enerjisiz
Cikti: oturum_<tarih>/ (ortam.txt, referans.json) ve oturum_gecmisi.json. Cikis kodu: 0 = baslayabilir, 1 = baslamaz.
Not: Referans koşuda Qwen3 modelinin sablonunda `enable_thinking` satiri OLMAMALI (thinking acik); satir varsa cikti kimligi degisir ve kapi durdurur.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import statistics as st
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enerji_dogrula as ed
import paralel_testi as pt
import yukleme_sonrasi_test as ys

GECMIS = "oturum_gecmisi.json"
# 3 Aralik: uygulama /Applications/Bionic.app olarak kurulu (eski ad LM Studio.app)
UYGULAMA = next((u for u in ("/Applications/Bionic.app", "/Applications/LM Studio.app") if os.path.isdir(u)), "/Applications/Bionic.app")

ORTAM_KOMUTLARI = [
    ("date", ["date"]),
    ("sw_vers", ["sw_vers"]),
    ("uptime", ["uptime"]),
    ("pmset -g", ["pmset", "-g"]),
    ("pmset -g custom", ["pmset", "-g", "custom"]),
    ("pmset -g assertions", ["pmset", "-g", "assertions"]),
    ("pmset -g therm", ["pmset", "-g", "therm"]),
    ("pmset -g batt", ["pmset", "-g", "batt"]),
    ("mdutil -s /", ["mdutil", "-s", "/"]),
    ("who", ["who"]),
    ("ps (tum islemler)", ["ps", "-Ao", "pid,pcpu,comm"]),
]
UZAKTAN = r"screensharingd|ARDAgent|AppleVNCServer|vnc|anydesk|teamviewer|parsec|remotedesktop|chrome-remote|rustdesk|splashtop"
ADI_GECEN_NORMAL = r"powermetrics|python|LM Studio|lms|node|kernel_task|ps$|WindowServer|Terminal|zsh|bash|login|sudo"


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def temizle(metin):
    """Terminal renk kodlarini (ANSI) siler."""
    return ANSI.sub("", metin)


def surum_ayikla(metin):
    """Surum metninden (ASCII sanat basligi, renk kodlari olabilir) surum numarasini ayiklar. Doner: (surum|None, temiz_ham)."""
    t = temizle(metin).strip()
    m = re.search(r"(?:version|ver\.?|\bv)\s*[:=]?\s*(\d+\.\d+(?:\.\d+)?[\w.+-]*)", t, re.I) or re.search(r"\b(\d+\.\d+\.\d+[\w.+-]*)\b", t)
    return (m.group(1) if m else None), t[:600]


def calistir(komut, zaman_asimi=20):
    try:
        r = subprocess.run(komut, capture_output=True, text=True, timeout=zaman_asimi)
        return temizle(r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return "(komut yok: %s)" % komut[0]
    except Exception as e:                       # noqa: BLE001
        return "(hata: %r)" % e


def ortam_topla(lms="lms"):
    o = {ad: calistir(k) for ad, k in ORTAM_KOMUTLARI}
    ek = [("lms version", ys.as_user([lms, "version"])), ("lms runtime ls", ys.as_user([lms, "runtime", "ls"])),
          ("LM Studio uygulama surumu", ["defaults", "read", UYGULAMA + "/Contents/Info", "CFBundleShortVersionString"]),
          ("LM Studio uygulama build", ["defaults", "read", UYGULAMA + "/Contents/Info", "CFBundleVersion"]),
          ("motor tercihleri", ["cat", os.path.expanduser("~/.lmstudio/apps/bionic/.internal/backend-preferences-v2.json")]),
          ("bekleyen guncelleme", ["ls", "-la", os.path.expanduser("~/.lmstudio/apps/bionic/.internal/staged-updates-app")])]
    for ad, k in ek:
        o[ad] = calistir(k)
    return o


def ortam_incele(o):
    """Ortam metinlerinden bayraklari cikarir. Doner: (bayraklar, kesin_durdurma, uyarilar)."""
    pm = (o.get("pmset -g", "") + "\n" + o.get("pmset -g custom", "")).lower()
    batt = o.get("pmset -g batt", "")
    ps_satirlari = []
    for s in o.get("ps (tum islemler)", "").split("\n")[1:]:
        m = re.match(r"\s*(\d+)\s+([\d.,]+)\s+(.+)$", s)
        if m:
            ps_satirlari.append((m.group(3).strip(), float(m.group(2).replace(",", "."))))
    b = {"dusuk_guc_modu": bool(re.search(r"lowpowermode\s+1", pm)),
         "powermode": ",".join(sorted(set(re.findall(r"(?<![a-z])powermode\s+(\d+)", pm)))) or None,
         "guc_kaynagi": "pil" if re.search(r"battery power", batt, re.I) else ("ac" if re.search(r"ac power", batt, re.I) else None),
         "uzaktan_ekran": sorted({os.path.basename(c) for c, _ in ps_satirlari if re.search(UZAKTAN, c, re.I) and "CoreParsec" not in c}),
         "yuksek_cpu": [(c, p) for c, p in sorted(ps_satirlari, key=lambda x: -x[1])[:15]
                        if p >= 10.0 and not re.search(ADI_GECEN_NORMAL, c)],
         "spotlight_islemi": sorted({c for c, p in ps_satirlari if re.search(r"mds|mdworker|corespotlightd", c) and p >= 5.0}),
         "spotlight_durumu": o.get("mdutil -s /", "").strip().split("\n")[-1] if o.get("mdutil -s /") else None,
         "ekran_uykusu_engelli": bool(re.search(r"PreventUserIdleDisplaySleep\s+1", o.get("pmset -g assertions", ""))),
         "termal_hiz_siniri": None}
    m = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", o.get("pmset -g therm", ""))
    if m:
        b["termal_hiz_siniri"] = int(m.group(1))
    durdur, uyari = [], []
    if b["dusuk_guc_modu"]:
        durdur.append("Dusuk guc modu ACIK (pmset lowpowermode 1). Kapatin: Sistem Ayarlari > Enerji/Pil > Dusuk Guc Modu.")
    if b["guc_kaynagi"] == "pil":
        durdur.append("Guc kaynagi PIL. Fise takin.")
    if b["powermode"] and any(v != "0" for v in b["powermode"].split(",")):
        uyari.append("powermode=%s (varsayilan degil; enerji modunu kontrol edin)" % b["powermode"])
    if b["uzaktan_ekran"]:
        uyari.append("Uzaktan ekran oturumu islemleri bulundu: %s (ekran paylasimi GPU/CPU yuku ekleyebilir; olcumu uzaktan ekran kapaliyken veya SSH ile baslatmayi dusunun)" % ", ".join(b["uzaktan_ekran"]))
    if b["yuksek_cpu"]:
        uyari.append("Yuksek CPU kullanan arka plan islemleri: " + ", ".join("%s %.0f%%" % x for x in b["yuksek_cpu"]))
    if b["spotlight_islemi"]:
        uyari.append("Spotlight/indeksleme islemleri etkin: " + ", ".join(b["spotlight_islemi"]))
    if b["termal_hiz_siniri"] is not None and b["termal_hiz_siniri"] < 100:
        uyari.append("Termal hiz siniri: CPU_Speed_Limit=%d" % b["termal_hiz_siniri"])
    if b["ekran_uykusu_engelli"]:
        uyari.append("Ekran uykusu engelli (PreventUserIdleDisplaySleep); ekran acik kaliyor")
    return b, durdur, uyari


def ekran_kosulu(bayrak, uyari, mod):
    """Sabit olcum kosulu (karar 1 Aralik 2026: olcumler HEP ekran paylasimi acikken yapilir).
    mod: gerekli | yasak | serbest. Doner: (ekran_paylasimi_acik, ek_durdurma, uyari_listesi)."""
    acik = "screensharingd" in bayrak.get("uzaktan_ekran", [])
    durdur = []
    if mod == "gerekli":
        uyari = [u for u in uyari if not u.startswith("Uzaktan ekran oturumu")]       # beklenen kosul: uyari degil
        diger = [x for x in bayrak.get("uzaktan_ekran", []) if x != "screensharingd"]
        if diger:
            uyari.append("Ekran paylasimi disinda uzaktan erisim islemleri: %s" % ", ".join(diger))
        if not acik:
            durdur.append("Olcum kosulu: ekran paylasimi ACIK olmali (karar 1 Aralik 2026), ama screensharingd calismiyor. Ekran paylasimiyla baglanip tekrar calistirin.")
    elif mod == "yasak" and acik:
        durdur.append("Olcum kosulu: ekran paylasimi KAPALI olmali, ama screensharingd calisiyor.")
    return acik, durdur, uyari


def yuzde(a, b):
    return 100.0 * (a - b) / b if b else 0.0


def karsilastir(kabul, tps, mwh, ozet, tol):
    """kabul: onceki kabul edilen oturumlar [{tps, mwh, ozet}]. Doner: sonuc sozlugu."""
    if not kabul:
        return {"durum": "ilk", "gerekce": ["Gecmis bos: temel olusturuluyor (dogrulanmadi)."], "farklar": {}}
    t0 = st.median(k["tps"] for k in kabul)
    ozet0 = st.multimode(k["ozet"] for k in kabul)[0]
    gerekce, farklar = [], {}
    farklar["tps_yuzde"] = yuzde(tps, t0)
    if abs(farklar["tps_yuzde"]) > tol:
        gerekce.append("token/sn temelden %%%+.1f sapti (temel %.1f, simdi %.1f, sinir ±%%%g)" % (farklar["tps_yuzde"], t0, tps, tol))
    mw = [k["mwh"] for k in kabul if k.get("mwh")]
    if mwh and mw:
        m0 = st.median(mw)
        farklar["mwh_yuzde"] = yuzde(mwh, m0)
        if abs(farklar["mwh_yuzde"]) > tol:
            gerekce.append("enerji temelden %%%+.1f sapti (temel %.2f mWh, simdi %.2f mWh, sinir ±%%%g)" % (farklar["mwh_yuzde"], m0, mwh, tol))
    if ozet != ozet0:
        gerekce.append("cikti kimligi degisti (temel %s, simdi %s): model, sablon veya ayar farkli olabilir" % (ozet0, ozet))
    return {"durum": "red" if gerekce else "kabul", "gerekce": gerekce, "farklar": farklar, "temel": {"tps": t0, "ozet": ozet0}}


def cache_check(a):
    """yukle -> X -> X (yeniden yukleme yok) -> yukle -> X. Doner: sozluk."""
    pt.yukle(a, 1)
    r1 = pt.istek(a.base, a.model, ys.X, 256, "CC #1 (soguk)")
    r2 = pt.istek(a.base, a.model, ys.X, 256, "CC #2 (ayni istem, art arda)")
    pt.yukle(a, 1)
    r3 = pt.istek(a.base, a.model, ys.X, 256, "CC #3 (yeniden yukleme sonrasi)")
    ys.sh([a.lms, "unload", "--all"])
    t1, t2, t3 = r1["ttft"], r2["ttft"], r3["ttft"]
    sonuc = {"tarih": datetime.datetime.now().isoformat(timespec="seconds"), "model": a.model, "context_length": a.ctx, "parallel": 1,
             "ttft_1_sn": t1, "ttft_2_sn": t2, "ttft_3_sn": t3, "hash_1": r1["hash"], "hash_2": r2["hash"], "hash_3": r3["hash"]}
    if not (t1 and t2 and t3):
        sonuc.update({"hata": "ilk token suresi okunamadi", "cache_aktif": None, "yukleme_temizliyor": None})
        return sonuc
    sonuc["oran_ttft_2_1"] = t2 / t1
    sonuc["cache_aktif"] = t2 < 0.5 * t1                                        # ikinci istek belirgin kisaysa onbellek calisiyor
    sonuc["yukleme_temizliyor"] = abs(t3 - t1) / t1 < 0.25 and r1["hash"] == r3["hash"]
    for ad in ("version", "--version"):
        _, r = ys.sh([a.lms, ad])
        if r.returncode == 0 and r.stdout.strip():
            sonuc["lms_surum"], sonuc["lms_surum_ham"] = surum_ayikla(r.stdout)
            break
    return sonuc


def referans_kos(a, klasor, enerjili):
    pm = None
    plist = os.path.join(klasor, "pm.plist")
    if enerjili:
        pm = subprocess.Popen(["/usr/bin/powermetrics", "--samplers", "cpu_power,gpu_power,thermal", "-i", "100", "-b", "1",
                               "-f", "plist", "-o", plist], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        time.sleep(1.5)
        if pm.poll() is not None:
            sys.exit("HATA: powermetrics baslamadi: " + pm.stderr.read().decode(errors="replace")[:300])
        print("powermetrics calisiyor; 6 sn bosta bekleniyor")
        time.sleep(6)
    kayitlar = []
    try:
        for i in range(a.tekrar):
            etiket = "REF #%d" % (i + 1)
            sec, okunan, _ = pt.yukle(a, 1)
            print("  [%s] yukleme %.2f sn (PARALLEL=%s)" % (etiket, sec, okunan))
            rec = pt.istek(a.base, a.model, ys.X, 256, etiket)
            kayitlar.append(rec)
            print("  [%s] %d token, %.1f tok/sn, ilk token %.3f sn, cikti kimligi %s" % (etiket, rec["tokens"], rec["tps"] or 0, rec["ttft"] or 0, rec["hash"]))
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
    satirlar = []
    if enerjili:
        samples, info = ed.load_samples(plist)
        satirlar = [ys.analyze_request(samples, r) for r in kayitlar]
    return kayitlar, satirlar


def gecmis_yukle():
    if os.path.exists(GECMIS):
        return json.load(open(GECMIS, encoding="utf-8"))
    return {"kabul": [], "reddedilen": [], "yeni_temel": []}


def calis(a):
    enerjili = not a.enerjisiz
    if enerjili and os.geteuid() != 0:
        sys.exit('HATA: enerji icin powermetrics root ister. Calistirin: sudo "$(which python3)" oturum_kapisi.py --lms "$(which lms)"  (enerjisiz: --enerjisiz)')
    gecmis = gecmis_yukle()
    if a.yeni_temel:
        gecmis["yeni_temel"].append({"tarih": datetime.datetime.now().isoformat(timespec="seconds"), "arsivlenen_kabul": gecmis["kabul"]})
        gecmis["kabul"] = []
        print("UYARI: --yeni-temel: eski gecmis arsivlendi. Bu degisiklik danismana bildirilmeli (neden: ...).")
    klasor = "oturum_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    n = 1
    while os.path.exists(klasor):                # ayni saniyede iki oturum birbirinin ustune yazmasin
        n += 1
        klasor = "oturum_%s_%d" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), n)
    os.makedirs(klasor)

    # 1) ortam
    ortam = ortam_topla(a.lms)
    with open(os.path.join(klasor, "ortam.txt"), "w", encoding="utf-8") as f:
        for ad, metin in ortam.items():
            f.write("===== %s =====\n%s\n\n" % (ad, metin))
    ortam_sha = hashlib.sha256(ortam.get("pmset -g custom", "").encode()).hexdigest()[:12]
    bayrak, durdur, uyari = ortam_incele(ortam)
    ekran_acik, ek_durdur, uyari = ekran_kosulu(bayrak, uyari, a.ekran_paylasimi)
    durdur = durdur + ek_durdur
    print("Ortam kaydi: %s/ortam.txt" % klasor)
    print("  guc kaynagi: %s | dusuk guc modu: %s | powermode: %s | Spotlight: %s | ekran paylasimi: %s (kosul: %s)" % (bayrak["guc_kaynagi"], "ACIK" if bayrak["dusuk_guc_modu"] else "kapali", bayrak["powermode"], bayrak["spotlight_durumu"], "acik" if ekran_acik else "kapali", a.ekran_paylasimi))
    for u in uyari:
        print("  UYARI:", u)
    sonuc = {"tarih": datetime.datetime.now().isoformat(timespec="seconds"), "klasor": klasor, "ortam_bayraklari": bayrak, "uyarilar": uyari, "ekran_paylasimi": ekran_acik, "ekran_kosulu": a.ekran_paylasimi,
             "model": a.model, "tolerans_yuzde": a.tolerans}
    if durdur:
        for d in durdur:
            print("  DURDUR:", d)
        sonuc.update({"durum": "red", "gerekce": durdur})
        gecmis["reddedilen"].append({"tarih": sonuc["tarih"], "gerekce": durdur, "asama": "ortam"})
        json.dump(gecmis, open(GECMIS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(sonuc, open(os.path.join(klasor, "referans.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        print("\nOTURUM BASLAMAZ (ortam).")
        return 1

    # 2) saglik + referans kosu
    import urllib.request
    try:
        urllib.request.urlopen(a.base + "/v1/models", timeout=5).read()
    except Exception as e:                       # noqa: BLE001
        sys.exit("HATA: LM Studio sunucusu yanit vermiyor (%r). Once: lms server start --port 1234" % e)
    print("\nReferans kosu: %s, %d tekrar (her biri yeniden yuklemeyle)" % (a.model, a.tekrar))
    kayitlar, satirlar = referans_kos(a, klasor, enerjili)
    hashler = {r["hash"] for r in kayitlar}
    tps = st.median(r["tps"] for r in kayitlar)
    mwh = st.median(s["gpu_penceresi_mwh"] for s in satirlar) if satirlar and all(s.get("gpu_penceresi_mwh") for s in satirlar) else None
    ozet = kayitlar[0]["hash"]
    print("\nReferans medyanlari: %.1f tok/sn, %s mWh, cikti kimligi %s" % (tps, "%.2f" % mwh if mwh else "- (enerjisiz)", ozet))
    ic_tutarsiz = len(hashler) > 1
    cc = None
    if not a.cache_check_yok:
        print("\nCache check: ayni istem art arda iki kez, sonra yeniden yukleme")
        cc = cache_check(a)
        json.dump(cc, open("cache_check.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        if cc.get("oran_ttft_2_1") is not None:
            print("  ilk token: %.3f sn -> %.3f sn (art arda, oran %.2f) -> yeniden yukleme sonrasi %.3f sn" % (cc["ttft_1_sn"], cc["ttft_2_sn"], cc["oran_ttft_2_1"], cc["ttft_3_sn"]))
            print("  onbellek %s; yeniden yukleme onbellegi %s (cache_check.json)" % ("CALISIYOR" if cc["cache_aktif"] else "belirgin degil", "TEMIZLIYOR" if cc["yukleme_temizliyor"] else "TEMIZLEMIYOR"))
    k = karsilastir(gecmis["kabul"], tps, mwh, ozet, a.tolerans)
    ek = []
    if cc is not None and cc.get("yukleme_temizliyor") is False:
        ek.append("cache_check: yeniden yukleme onbellegi TEMIZLEMIYOR (yukleme sonrasi ilk token %.3f sn, ilk istekte %.3f sn; cikti kimlikleri %s / %s): SAP-01 varsayimi bozuldu" % (cc["ttft_3_sn"], cc["ttft_1_sn"], cc["hash_1"], cc["hash_3"]))
    if ic_tutarsiz:
        ek.append("3 referans kosusunun cikti kimligi birbirinden farkli: %s (yeniden yukleme sonrasi tekrarlanabilirlik bozuk)" % sorted(hashler))
    if ek:
        k = {"durum": "red", "gerekce": ek + (k["gerekce"] if k["durum"] == "red" else []), "farklar": k.get("farklar", {})}
    sonuc.update({"cache_check": cc, "tps_medyan": tps, "mwh_medyan": mwh, "ozet": ozet, "kosular": [{"tps": r["tps"], "ttft": r["ttft"], "hash": r["hash"], "tokens": r["tokens"]} for r in kayitlar],
                  "enerji_satirlari": satirlar, "karsilastirma": k, "durum": k["durum"]})
    kayit = {"tarih": sonuc["tarih"], "tps": tps, "mwh": mwh, "ozet": ozet, "pmset_custom_sha": ortam_sha, "enerjili": enerjili, "ekran_paylasimi": ekran_acik}
    if k["durum"] == "red":
        gecmis["reddedilen"].append(dict(kayit, gerekce=k["gerekce"]))
        json.dump(gecmis, open(GECMIS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(sonuc, open(os.path.join(klasor, "referans.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        print()
        for g in k["gerekce"]:
            print("  RED:", g)
        print("\nOTURUM BASLAMAZ. Ortam kaydini (%s/ortam.txt) inceleyin; nedeni bulmadan olcume baslamayin." % klasor)
        return 1
    gecmis["kabul"].append(kayit)
    json.dump(gecmis, open(GECMIS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(sonuc, open(os.path.join(klasor, "referans.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    if k["durum"] == "ilk":
        print("\nILK OTURUM: temel olusturuldu (dogrulanmadi). Kapi ikinci oturumdan itibaren isler. Oturum kabul edildi.")
    else:
        f = k["farklar"]
        print("\nTemelden fark: token/sn %+.1f%%%s (sinir ±%%%g)" % (f.get("tps_yuzde", 0), (", enerji %+.1f%%" % f["mwh_yuzde"]) if "mwh_yuzde" in f else "", a.tolerans))
        print("OTURUM BASLAYABILIR.")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lms", default="lms")
    ap.add_argument("--model", default="qwen3-4b", help="referans model (varsayilan qwen3-4b, thinking acik, varsayilan sablon)")
    ap.add_argument("--base", default="http://localhost:1234")
    ap.add_argument("--ctx", type=int, default=16384)
    ap.add_argument("--bekle", type=float, default=3.0)
    ap.add_argument("--tekrar", type=int, default=3, help="referans kosu tekrar sayisi (medyan alinir)")
    ap.add_argument("--tolerans", type=float, default=5.0, help="izin verilen sapma (yuzde)")
    ap.add_argument("--cache-check-yok", action="store_true", help="ardisik iki istek (cache_check) adimini atla")
    ap.add_argument("--enerjisiz", action="store_true")
    ap.add_argument("--yeni-temel", action="store_true", help="eski gecmisi arsivleyip temeli sifirla (danismana bildirilmeli)")
    ap.add_argument("--ekran-paylasimi", choices=["gerekli", "yasak", "serbest"], default="gerekli",
                    help="olcum kosulu (karar 1 Aralik 2026: gerekli = olcumler hep ekran paylasimi acikken)")
    a = ap.parse_args()
    try:
        sys.exit(calis(a))
    except RuntimeError as e:
        sys.exit("HATA: %s" % e)


if __name__ == "__main__":
    main()
