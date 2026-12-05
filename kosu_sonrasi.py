#!/usr/bin/env python3
"""Kosu bittikten sonra: puanlama, kosu basina JSON, butunluk listesi ve arsiv (6 Aralik ekip karari).

Olcume dokunmaz; yalniz kosu klasorunu okur, yanina yeni dosyalar yazar. Tam kosu bitince kosu.py bunu kendiliginden
calistirir (kullanicinin kendi oturumuyla, sudo'suz); elle de calistirilabilir, tekrar calistirmak zararsizdir.

Adimlar:
  1. Puanlayici oz denetimi: 90 altin cevap tam puan almali (TOON/TONL ayristiricilari, node yolu calisiyor mu).
     Gecmezse puanlama YAPILMAZ (yoksa butun TOON/TONL ciktilari yanlislikla gecersiz sayilirdi); arsiv yine yapilir.
  2. puanla.py  -> puanlar.csv, inceleme.md
  3. kosu_json.py -> kosu_json/<kosu_id>.json (her kosu bir dosya)
  4. BUTUNLUK.sha256: kosu klasorundeki ve kullanilan betik/paket dosyalarinin SHA-256 listesi (sonradan dogrulama icin)
  5. Arsiv: arsiv/<plan>_<zaman>_tam.zip (her sey, powermetrics kayitlari dahil) ve
            arsiv/<plan>_<zaman>_hafif.zip (powermetrics kayitlari pm/ haric; paylasmak ve analiz icin)
     Her zip yazildiktan sonra acilip denetlenir (CRC ve dosya sayisi).

Kullanim: python3 kosu_sonrasi.py kosular/tam
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

BURASI = os.path.dirname(os.path.abspath(__file__))
PAKET = os.path.join(BURASI, "paket")
VENV_PY = os.path.join(BURASI, ".venv", "bin", "python3")
# puanlama paketleri (PyYAML, jsonschema, zss, tomlkit) tam_kosu.sh'in kurdugu .venv'de; olcum sistem python3'uyle yapilir
if os.path.exists(VENV_PY) and os.path.realpath(sys.executable) != os.path.realpath(VENV_PY) and not os.environ.get("KOSU_SONRASI_VENV"):
    os.environ["KOSU_SONRASI_VENV"] = "1"
    os.execv(VENV_PY, [VENV_PY, os.path.abspath(__file__)] + sys.argv[1:])
BETIKLER = ["kosu.py", "enerji.py", "enerji_dogrula.py", "puanla.py", "kosu_json.py", "kosu_sonrasi.py", "plan_uret.py", "sablon_ayar.py",
            "oturum_kapisi.py", "ayar_kilidi.py", "paralel_testi.py", "yukleme_sonrasi_test.py", "models.csv"]
EK_DOSYALAR = ["ayar_kilidi_kayit.json", "oturum_gecmisi.json", "istem_tokenlari.csv"]
PAKET_HARIC = {"node_modules", "__pycache__", "_gecici"}
FORMATLAR = ["json", "yaml", "toml", "xml", "tonl", "toon"]


def sha(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for p in iter(lambda: f.read(1 << 20), b""):
            h.update(p)
    return h.hexdigest()


def puanlayici_oz_denetim():
    sys.path.insert(0, os.path.join(PAKET, "scripts"))
    try:
        import skorla                            # noqa: E402
    except Exception as e:                       # noqa: BLE001
        return ["puanlayici yuklenemedi (Python paketleri eksik: %r)" % e]
    if not os.path.isdir(os.path.join(PAKET, "node_modules")):
        return ["paket/node_modules yok (TOON/TONL ayristiricilari kurulu degil)"]
    kotu = []
    for g in (1, 2, 3):
        for i in range(1, 6):
            ist = "t%d_%d" % (g, i)
            ref = json.load(open(os.path.join(PAKET, "altin", ist + ".json"), encoding="utf-8"))
            for f in FORMATLAR:
                p = skorla.skorla(open(os.path.join(PAKET, "altin", "%s.%s" % (ist, f)), encoding="utf-8").read(), f, "t%d" % g, ref)
                if not (p.get("valid_strict") == 1 and p.get("field_f1") == 1):
                    kotu.append("%s.%s: %s" % (ist, f, "; ".join(p.get("notlar") or [])[:120]))
    return kotu


def dosyalar(klasor, haric_pm=False):
    """Arsive girecek (yol_diskte, yol_zipte) ciftleri."""
    plan_kok = os.path.basename(os.path.abspath(klasor))
    for kok, dizinler, adlar in os.walk(klasor):
        rel_kok = os.path.relpath(kok, klasor)
        if haric_pm and (rel_kok == "pm" or rel_kok.startswith("pm" + os.sep)):
            dizinler[:] = []
            continue
        dizinler.sort()
        for ad in sorted(adlar):
            if ad.endswith(".tmp"):
                continue
            yol = os.path.join(kok, ad)
            yield yol, os.path.join("kosular", plan_kok, os.path.relpath(yol, klasor))
    for ad in BETIKLER + EK_DOSYALAR:
        yol = os.path.join(BURASI, ad)
        if os.path.exists(yol):
            yield yol, os.path.join("betikler", ad)
    for kok, dizinler, adlar in os.walk(PAKET):
        dizinler[:] = sorted(d for d in dizinler if d not in PAKET_HARIC)
        for ad in sorted(adlar):
            if ad.endswith(".pyc"):
                continue
            yol = os.path.join(kok, ad)
            yield yol, os.path.join("paket", os.path.relpath(yol, PAKET))


def plan_dosyasi(klasor):
    ot = os.path.join(klasor, "oturumlar.jsonl")
    if os.path.exists(ot):
        for s in open(ot, encoding="utf-8"):
            if s.strip():
                p = json.loads(s).get("plan")
                if p:
                    return os.path.join(BURASI, os.path.basename(p))
    return None


def zip_yaz(hedef, ciftler):
    gecici = hedef + ".tmp"
    n = 0
    with zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6) as z:
        for yol, ad in ciftler:
            z.write(yol, ad)
            n += 1
    with zipfile.ZipFile(gecici) as z:
        bozuk = z.testzip()
        if bozuk:
            raise SystemExit("HATA: %s icinde bozuk dosya: %s" % (hedef, bozuk))
        if len(z.namelist()) != n:
            raise SystemExit("HATA: %s dosya sayisi tutmuyor (%d / %d)" % (hedef, len(z.namelist()), n))
    os.replace(gecici, hedef)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("klasor", nargs="?")
    ap.add_argument("--arsiv-yok", action="store_true")
    ap.add_argument("--oz-denetim", action="store_true", help="yalniz puanlayici oz denetimi (kurulum denetimi icin)")
    a = ap.parse_args()
    if a.oz_denetim:
        kotu = puanlayici_oz_denetim()
        print("puanlayici oz denetimi: %s" % ("gecti 90/90" if not kotu else "GECMEDI: %s" % kotu[:3]))
        return 0 if not kotu else 1
    if not a.klasor:
        ap.error("klasor gerekli")
    k = os.path.abspath(a.klasor)
    plan_adi = os.path.basename(k)
    print("\n== Kosu sonrasi: %s" % k, flush=True)

    print("1) puanlayici oz denetimi (90 altin cevap)", flush=True)
    kotu = puanlayici_oz_denetim()
    puanlandi = False
    if kotu:
        print("  GECMEDI (%d): %s\n  Puanlama atlandi (olcum verisi etkilenmez; puanlama arsivden sonra yapilir)." % (len(kotu), kotu[:3]))
        print("3) kosu basina JSON (puansiz)", flush=True)
        subprocess.run([sys.executable, os.path.join(BURASI, "kosu_json.py"), k, "--puansiz"])
    else:
        print("  gecti: 90/90", flush=True)
        print("2) puanlama", flush=True)
        subprocess.run([sys.executable, os.path.join(BURASI, "puanla.py"), k], check=True)
        print("3) kosu basina JSON", flush=True)
        subprocess.run([sys.executable, os.path.join(BURASI, "kosu_json.py"), k], check=True)
        puanlandi = True

    print("4) butunluk listesi", flush=True)
    plan = plan_dosyasi(k)
    ciftler = list(dosyalar(k))
    if plan and os.path.exists(plan):
        ciftler.append((plan, os.path.join("betikler", os.path.basename(plan))))
    liste_yol = os.path.join(k, "BUTUNLUK.sha256")
    with open(liste_yol + ".tmp", "w", encoding="utf-8") as f:
        for yol, ad in ciftler:
            if os.path.abspath(yol) != os.path.abspath(liste_yol):
                f.write("%s  %s\n" % (sha(yol), ad))
    os.replace(liste_yol + ".tmp", liste_yol)
    print("  %d dosya -> %s" % (len(ciftler), liste_yol), flush=True)
    if a.arsiv_yok:
        return 0 if puanlandi else 4

    print("5) arsiv", flush=True)
    arsiv = os.path.join(BURASI, "arsiv")
    os.makedirs(arsiv, exist_ok=True)
    zaman = time.strftime("%Y%m%d_%H%M")
    ciftler = list(dosyalar(k))
    if plan and os.path.exists(plan):
        ciftler.append((plan, os.path.join("betikler", os.path.basename(plan))))
    hafif = [c for c in ciftler if not c[1].startswith(os.path.join("kosular", plan_adi, "pm") + os.sep)]
    boyut = sum(os.path.getsize(y) for y, _ in ciftler)
    bos = shutil.disk_usage(arsiv).free
    yol_h = os.path.join(arsiv, "%s_%s_hafif.zip" % (plan_adi, zaman))
    n = zip_yaz(yol_h, hafif)
    print("  hafif: %d dosya, %.1f MB -> %s" % (n, os.path.getsize(yol_h) / 1e6, yol_h), flush=True)
    yol_t = os.path.join(arsiv, "%s_%s_tam.zip" % (plan_adi, zaman))
    if bos - os.path.getsize(yol_h) < 0.6 * boyut + 2e9:
        print("  UYARI: tam arsiv icin diskte yer az (bos %.1f GB, ham %.1f GB). Tam zip atlandi; veriler klasorde duruyor." % (bos / 1e9, boyut / 1e9))
    else:
        n = zip_yaz(yol_t, ciftler)
        print("  tam: %d dosya, %.1f GB -> %s" % (n, os.path.getsize(yol_t) / 1e9, yol_t), flush=True)
    print("Kosu sonrasi tamam%s." % ("" if puanlandi else " (PUANLAMA YAPILMADI, yukariya bakin)"))
    return 0 if puanlandi else 4


if __name__ == "__main__":
    sys.exit(main())
