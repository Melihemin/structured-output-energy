#!/usr/bin/env python3
"""LM Studio ayar kilidi: deney boyunca surumu ve gizli durumu sabitleyen ayarlari DOSYADAN uygular (arayuz kullanilmaz).

Neden (3 Aralik 2026, ayar_anlik ozet.md incelemesi):
  - Indirilmis bekleyen uygulama guncellemesi var (1.2.4+8; kurulu 1.1.9+6). Uygulama yeniden baslarsa kurulabilir.
  - Motor paketleri kendiliginden guncelleniyor ve eskiler siliniyor (autoUpdate/autoDeleteExtensionPacks = true).
  - Yuklenmemis modele istek gelirse LM Studio onu kendi varsayilanlariyla (baglam 8192) sessizce yukluyor (JIT).
  - Prompt Disk Cache yalniz Qwen3-4B'de kapali; diger 9 modelde dosya yok (varsayilan: acik).

Adimlar (sudo GEREKMEZ, sudo ile calismaz):
  1) python3 ayar_kilidi.py                                  plan: HICBIR SEY DEGISMEZ, yapilacaklari ve motor durumunu yazar
  2) python3 ayar_kilidi.py --adim guncelleme --uygula       bekleyen guncellemeyi karantinaya TASIR (silmez). LM Studio acik olabilir.
  3) LM Studio'dan Cmd+Q ile cik.
  4) python3 ayar_kilidi.py --adim ayarlar --uygula          ayar dosyalarini degistirir. LM Studio KAPALI olmali (acikken
                                                             uygulama kapanista bellekteki ayarlari dosyaya geri yazabilir).
  5) LM Studio'yu ac, lms server start --port 1234
  6) python3 ayar_kilidi.py --denetle                        tum degerler, uygulama ve motor surumu beklenen gibi mi (cikis 0/1)
Geri alma: python3 ayar_kilidi.py --geri-al ~/lmstudio_ayar_yedek/<zaman>   (LM Studio kapaliyken)

Her degisiklikten once dosyanin kopyasi ~/lmstudio_ayar_yedek/<zaman>/ altina alinir. Yeni olusturulan dosyalar kayitta tutulur.
Gizli alanlar (token vb.) ekrana yazilmaz; bu betik zaten yalniz asagidaki anahtarlara dokunur.
"""
import argparse
import datetime
import glob
import json
import os
import plistlib
import shutil
import subprocess
import sys

EV = os.path.expanduser("~")
LMS_KOK = os.path.join(EV, ".lmstudio")
BIONIC = os.path.join(LMS_KOK, "apps", "bionic")
YEDEK_KOK = os.path.join(EV, "lmstudio_ayar_yedek")
KARANTINA_KOK = os.path.join(EV, "lmstudio_karantina")
KAYIT = "ayar_kilidi_kayit.json"

# (dosya, JSON yolu, istenen deger, neden)
GENEL = [
    ("settings.json", "developer/autoUpdateExtensionPacks", False, "motor (MLX) surumu deney boyunca degismesin"),
    ("settings.json", "developer/autoDeleteExtensionPacks", False, "eski motor surumu silinmesin, geri donulebilsin"),
    ("settings.json", "autoLoadBundledLLM", False, "acilista kendiliginden model yuklenmesin (bellek ve enerji)"),
    (".internal/settings.json", "updates/automaticDownloadsEnabled", False, "uygulama guncellemesi indirilmesin (zaten false; guvence)"),
    (".internal/settings.json", "voice/autoLoadModel", False, "ses modeli kendiliginden yuklenmesin"),
    (".internal/http-server-config.json", "justInTimeModelLoading", False,
     "yuklenmemis modele gelen istek sessizce varsayilan ayarlarla (baglam 8192) yukleme yapmasin, hata versin"),
]

# models.csv'deki 10 farkli model dosyasi (m09/m10, m04/m07 ile ayni dosyalari kullanir)
MODELLER = [
    "Llama-3.2-1B-Instruct-4bit", "Qwen2.5-3B-Instruct-4bit", "Llama-3.2-3B-Instruct-4bit", "Qwen3-4B-4bit",
    "Mistral-7B-Instruct-v0.3-4bit", "Meta-Llama-3.1-8B-Instruct-4bit", "Qwen3-8B-4bit", "Qwen2.5-14B-Instruct-4bit",
    "DeepSeek-R1-Distill-Qwen-7B-4bit", "DeepSeek-R1-Distill-Qwen-14B-4bit",
]
MODEL_KOK = os.path.join(BIONIC, ".internal", "user-concrete-model-default-config", "mlx-community")
DISK_ANAHTAR = "llm.load.mlx.diskCache"

GUNCELLEME_KLASORU = os.path.join(BIONIC, ".internal", "staged-updates-app")
SHIPIT_DESEN = [os.path.join(EV, "Library", "Caches", "*ShipIt*")]       # Electron/Squirrel kapanista kurma kopyasi
MOTOR_KLASORU = os.path.join(LMS_KOK, "extensions", "backends")
MOTOR_TERCIH = os.path.join(BIONIC, ".internal", "backend-preferences-v2.json")
UYGULAMALAR = ("/Applications/Bionic.app", "/Applications/LM Studio.app")


def zaman():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def oku(yol):
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def yaz_json(yol, d):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    gecici = yol + ".gecici"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(gecici, yol)


def al(d, yol):
    for p in yol.split("/"):
        if not isinstance(d, dict) or p not in d:
            return "<yok>"
        d = d[p]
    return d


def koy(d, yol, deger):
    parcalar = yol.split("/")
    for p in parcalar[:-1]:
        d = d.setdefault(p, {})
    d[parcalar[-1]] = deger


def disk_degeri(d):
    for f in (d.get("load") or {}).get("fields", []) or []:
        if f.get("key") == DISK_ANAHTAR:
            return f.get("value")
    return "<yok>"


def disk_kapat(d):
    yuk = d.setdefault("load", {})
    alanlar = yuk.setdefault("fields", [])
    for f in alanlar:
        if f.get("key") == DISK_ANAHTAR:
            f["value"] = False
            return d
    alanlar.append({"key": DISK_ANAHTAR, "value": False})
    return d


def uygulama_surumu():
    for u in UYGULAMALAR:
        p = os.path.join(u, "Contents", "Info.plist")
        if os.path.exists(p):
            with open(p, "rb") as f:
                i = plistlib.load(f)
            return {"yol": u, "surum": i.get("CFBundleShortVersionString"), "yapi": i.get("CFBundleVersion")}
    return {"yol": None, "surum": None, "yapi": None}


def motor_durumu():
    tercih = oku(MOTOR_TERCIH) if os.path.exists(MOTOR_TERCIH) else {}
    kurulu = []
    for p in sorted(glob.glob(os.path.join(MOTOR_KLASORU, "*"))):
        kurulu.append({"ad": os.path.basename(p), "degisme": datetime.datetime.fromtimestamp(os.path.getmtime(p)).isoformat(timespec="seconds")})
    return {"secili": tercih.get("versions", {}), "varsayilan": tercih.get("formatDefaults", {}), "kurulu_klasorler": kurulu}


def bekleyenler():
    out = []
    if os.path.isdir(GUNCELLEME_KLASORU):
        out += [os.path.join(GUNCELLEME_KLASORU, a) for a in sorted(os.listdir(GUNCELLEME_KLASORU)) if not a.startswith(".")]
    for desen in SHIPIT_DESEN:
        for p in sorted(glob.glob(desen)):
            ad = os.path.basename(p).lower()
            if any(k in ad for k in ("lmstudio", "lm-studio", "bionic", "elementlabs")):
                out.append(p)
    return out


def lm_calisiyor():
    for u in UYGULAMALAR:
        r = subprocess.run(["pgrep", "-f", u + "/Contents/MacOS"], capture_output=True, text=True)
        if r.stdout.strip():
            return True
    return False


def sh(*k):
    try:
        r = subprocess.run(list(k), capture_output=True, text=True, timeout=60)
        return (r.stdout + r.stderr).strip()
    except Exception as e:                       # noqa: BLE001
        return "(calismadi: %r)" % e


def plan_satirlari():
    """Her ayar icin (dosya, yol, simdiki, istenen, neden, degisecek_mi)."""
    sat = []
    for dosya, yol, istenen, neden in GENEL:
        tam = os.path.join(BIONIC, dosya)
        simdi = al(oku(tam), yol) if os.path.exists(tam) else "<dosya yok>"
        sat.append((dosya, yol, simdi, istenen, neden, simdi != istenen))
    for m in MODELLER:
        tam = os.path.join(MODEL_KOK, m + ".json")
        simdi = disk_degeri(oku(tam)) if os.path.exists(tam) else "<dosya yok: olusturulacak>"
        sat.append(("mlx-community/" + m + ".json", "load/fields[" + DISK_ANAHTAR + "]", simdi, False,
                    "Prompt Disk Cache kapali (SAP-06 onayi)", simdi is not False))
    return sat


def goster(v):
    return json.dumps(v, ensure_ascii=False) if not (isinstance(v, str) and v.startswith("<")) else v


def plan(a):
    u = uygulama_surumu()
    print("UYGULAMA: %s  surum %s  yapi %s" % (u["yol"], u["surum"], u["yapi"]))
    print("LM Studio calisiyor mu:", "EVET" if lm_calisiyor() else "hayir")
    m = motor_durumu()
    print("\nMOTOR (backend-preferences-v2.json):")
    for k, v in m["secili"].items():
        print("  secili %-48s %s" % (k, v))
    print("  kurulu motor klasorleri (%s):" % MOTOR_KLASORU)
    for k in m["kurulu_klasorler"]:
        print("    %-60s degisme %s" % (k["ad"], k["degisme"]))
    print("\nlms runtime ls:\n" + "\n".join("  " + s for s in sh(a.lms, "runtime", "ls").splitlines()))
    b = bekleyenler()
    print("\nBEKLEYEN GUNCELLEME (adim 'guncelleme' bunlari %s/<zaman>/ altina TASIR):" % KARANTINA_KOK)
    for p in b:
        print("  " + p)
    if not b:
        print("  (yok)")
    print("\nAYARLAR (adim 'ayarlar'):")
    for dosya, yol, simdi, istenen, neden, degisir in plan_satirlari():
        print("  %s %-42s %-40s %s -> %s   [%s]" % ("DEGISECEK" if degisir else "zaten tamam", dosya, yol, goster(simdi), goster(istenen), neden))
    print("\nNot: Qwen3 sablonlarina dokunulmaz (sablon_ayar.py yonetir); yalniz load alanina disk onbellegi eklenir.")


def yedek_klasoru():
    k = os.path.join(YEDEK_KOK, zaman())
    n = 1
    while os.path.exists(k):
        n += 1
        k = os.path.join(YEDEK_KOK, "%s_%d" % (zaman(), n))
    os.makedirs(k)
    return k


def adim_guncelleme():
    b = bekleyenler()
    if not b:
        print("Bekleyen guncelleme yok; yapilacak bir sey yok.")
        return
    hedef = os.path.join(KARANTINA_KOK, zaman())
    os.makedirs(hedef, exist_ok=True)
    for p in b:
        alt = "shipit" if "ShipIt" in p else "staged-updates-app"
        os.makedirs(os.path.join(hedef, alt), exist_ok=True)
        shutil.move(p, os.path.join(hedef, alt, os.path.basename(p)))
        print("tasindi:", p, "->", os.path.join(hedef, alt))
    kalan = bekleyenler()
    print("kalan bekleyen:", kalan or "yok")
    sys.exit(1 if kalan else 0)


def adim_ayarlar():
    if lm_calisiyor():
        raise SystemExit("HATA: LM Studio acik. Once Cmd+Q ile cikin (acikken kapanista ayarlar geri yazilabilir).")
    yk = yedek_klasoru()
    kayit = {"zaman": zaman(), "yedek": yk, "degisen": [], "olusturulan": [], "ayni": []}
    dosyalar = {}
    for dosya, yol, istenen, _ in GENEL:
        dosyalar.setdefault(dosya, []).append((yol, istenen))
    for dosya, isler in dosyalar.items():
        tam = os.path.join(BIONIC, dosya)
        if not os.path.exists(tam):
            print("UYARI: dosya yok, atlandi:", tam)
            continue
        d = oku(tam)
        degisti = False
        for yol, istenen in isler:
            if al(d, yol) != istenen:
                kayit["degisen"].append({"dosya": dosya, "yol": yol, "once": al(d, yol), "sonra": istenen})
                koy(d, yol, istenen)
                degisti = True
            else:
                kayit["ayni"].append({"dosya": dosya, "yol": yol, "deger": istenen})
        if degisti:
            os.makedirs(os.path.join(yk, os.path.dirname(dosya)), exist_ok=True)
            shutil.copy2(tam, os.path.join(yk, dosya))
            yaz_json(tam, d)
            print("degisti:", dosya)
    for m in MODELLER:
        tam = os.path.join(MODEL_KOK, m + ".json")
        rel = os.path.join("model-config", m + ".json")
        if os.path.exists(tam):
            d = oku(tam)
            if disk_degeri(d) is False:
                kayit["ayni"].append({"dosya": m, "yol": DISK_ANAHTAR, "deger": False})
                continue
            os.makedirs(os.path.join(yk, "model-config"), exist_ok=True)
            shutil.copy2(tam, os.path.join(yk, rel))
            kayit["degisen"].append({"dosya": m, "yol": DISK_ANAHTAR, "once": disk_degeri(d), "sonra": False})
            yaz_json(tam, disk_kapat(d))
            print("degisti:", m)
        else:
            yaz_json(tam, disk_kapat({"preset": "", "operation": {"fields": []}}))
            kayit["olusturulan"].append(tam)
            print("olusturuldu:", m)
    kayit["uygulama"] = uygulama_surumu()
    kayit["motor"] = motor_durumu()
    json.dump(kayit, open(os.path.join(yk, "kayit.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    json.dump(kayit, open(KAYIT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("yedek klasoru:", yk)
    print("kayit:", KAYIT, "| degisen %d, olusturulan %d, zaten dogru %d" % (len(kayit["degisen"]), len(kayit["olusturulan"]), len(kayit["ayni"])))
    print("Simdi LM Studio'yu acin, sunucuyu baslatin ve: python3 ayar_kilidi.py --denetle")


def denetle():
    hatalar = []
    for dosya, yol, simdi, istenen, _, degisir in plan_satirlari():
        if degisir:
            hatalar.append("%s %s = %s (beklenen %s)" % (dosya, yol, goster(simdi), goster(istenen)))
    b = bekleyenler()
    if b:
        hatalar.append("bekleyen guncelleme var: " + ", ".join(b))
    u = uygulama_surumu()
    m = motor_durumu()
    if os.path.exists(KAYIT):
        k = oku(KAYIT)
        ku = k.get("uygulama", {})
        if (u["surum"], u["yapi"]) != (ku.get("surum"), ku.get("yapi")):
            hatalar.append("uygulama surumu degismis: %s+%s (kayit %s+%s)" % (u["surum"], u["yapi"], ku.get("surum"), ku.get("yapi")))
        if m["secili"] != k.get("motor", {}).get("secili"):
            hatalar.append("motor surumu degismis: %s (kayit %s)" % (m["secili"], k.get("motor", {}).get("secili")))
    else:
        hatalar.append("%s yok (once --adim ayarlar --uygula)" % KAYIT)
    print("uygulama %s (yapi %s) | motor %s" % (u["surum"], u["yapi"], m["secili"]))
    for h in hatalar:
        print("HATA:", h)
    print("DENETIM:", "GECTI" if not hatalar else "BASARISIZ (%d)" % len(hatalar))
    sys.exit(0 if not hatalar else 1)


def geri_al(klasor):
    if lm_calisiyor():
        raise SystemExit("HATA: LM Studio acik. Once Cmd+Q ile cikin.")
    k = oku(os.path.join(klasor, "kayit.json"))
    for dosya in sorted({g[0] for g in GENEL}):
        kaynak = os.path.join(klasor, dosya)
        if os.path.exists(kaynak):
            shutil.copy2(kaynak, os.path.join(BIONIC, dosya))
            print("geri yuklendi:", dosya)
    for p in glob.glob(os.path.join(klasor, "model-config", "*.json")):
        shutil.copy2(p, os.path.join(MODEL_KOK, os.path.basename(p)))
        print("geri yuklendi:", os.path.basename(p))
    hedef = os.path.join(klasor, "_olusturulanlar")
    for p in k.get("olusturulan", []):
        if os.path.exists(p):
            os.makedirs(hedef, exist_ok=True)
            shutil.move(p, os.path.join(hedef, os.path.basename(p)))
            print("kaldirildi (yedege tasindi):", p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adim", choices=["guncelleme", "ayarlar"])
    ap.add_argument("--uygula", action="store_true")
    ap.add_argument("--denetle", action="store_true")
    ap.add_argument("--geri-al")
    ap.add_argument("--lms", default="lms")
    a = ap.parse_args()
    if os.geteuid() == 0 and not os.environ.get("AYAR_KILIDI_TEST"):
        raise SystemExit("HATA: sudo olmadan calistirin (dosya sahipligi degismesin).")
    if a.geri_al:
        geri_al(os.path.expanduser(a.geri_al))
    elif a.denetle:
        denetle()
    elif a.adim and a.uygula:
        adim_guncelleme() if a.adim == "guncelleme" else adim_ayarlar()
    else:
        plan(a)
        print("\nPLAN MODU: hicbir sey degismedi.")


if __name__ == "__main__":
    main()
