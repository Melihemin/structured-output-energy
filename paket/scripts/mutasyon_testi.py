#!/usr/bin/env python3
"""Dogrulayicinin kendisini sinar: altin dosyalara tek tek kasitli hata sokar, dogrulayici HER BIRINI yakalamali.

Kullanim: python3 scripts/mutasyon_testi.py
Cikis kodu: 0 = tum hatalar yakalandi.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dogrula
import ortak


def degistir(yol, eski, yeni, tum=False):
    s = open(yol, encoding="utf-8").read()
    if eski not in s:
        raise AssertionError("mutasyon uygulanamadi: %r bulunamadi (%s)" % (eski, yol))
    open(yol, "w", encoding="utf-8", newline="\n").write(s.replace(eski, yeni) if tum else s.replace(eski, yeni, 1))


# (ad, dosya, eski, yeni, hangi katman yakalamali)
MUTASYONLAR = [
    ("JSON sozdizimi bozuk (kapanis parantezi yok)", "altin/t1_1.json", "\n]", "\n", "syntax"),
    ("YAML'de deger bir harf degisti", "altin/t1_1.yaml", "product manager", "product managr", "semantic"),
    ("TOML'de sayi metne cevrildi (tip)", "altin/t2_1.toml", "price = 1349", 'price = "1349"', "semantic"),
    ("XML kok etiketi degisti", "altin/t2_1.xml", "product>", "item>", "syntax"),
    ("XML'de bir eleman eksik", "altin/t2_1.xml", "  <category>computers</category>\n", "", "syntax"),
    ("TONL'de bir deger degisti", "altin/t1_1.tonl", "Jordan Blake,product manager", "Jordan Blake,product manger", "semantic"),
    ("TONL sutun sirasi degisti (kanonik degil)", "altin/t3_1.tonl", "forecast[5]{date,high_c,low_c,precip_pct}", "forecast[5]{date,low_c,high_c,precip_pct}", "kanonik/semantic"),
    ("TOON dizi sayisi yanlis ([3] -> [2])", "altin/t1_1.toon", "[3]{", "[2]{", "syntax"),
    ("TOON'da satir sonu bosluk (kanonik degil)", "altin/t2_1.toon", "category: computers", "category: computers ", "kanonik"),
    ("JSON'da tarih bicimi bozuk (sema)", "altin/t1_1.json", "2026-01-12", "2026-1-12", "sema"),
    ("JSON'da fazla alan (sema, additionalProperties)", "altin/t2_1.json", '"category": "computers",', '"category": "computers", "extra": 1,', "sema"),
    ("JSON'da tamsayi ondalik yazildi (25 -> 25.0)", "altin/t3_1.json", '"speed_kmh": 25,', '"speed_kmh": 25.0,', "semantic"),
    ("Girdi metnindeki tarih degisti (girdi uyumu)", "girdiler/t1_1.txt", "2026-01-12", "2026-01-13", "girdi"),
    ("t1 altin cevapta kayit sayisi 3-8 disina dustu (girdi tasarimi)", "altin/t1_1.json", ',\n  {\n    "name": "Marcus Hill",\n    "role": "data scientist",\n    "start_date": "2026-03-17"\n  }', "", "sema"),
    ("YAML'de sayi metne cevrildi (tip)", "altin/t3_2.yaml", "speed_kmh: 18", "speed_kmh: '18'", "semantic"),
]


def main():
    yakalanan, kacan = 0, []
    # temiz kopya hatasiz gecmeli (kontrol)
    for ad, dosya, eski, yeni, katman in [(None, None, None, None, None)] + MUTASYONLAR:
        with tempfile.TemporaryDirectory() as td:
            for d in ("altin", "girdiler", "semalar"):
                shutil.copytree(os.path.join(ortak.KOK, d), os.path.join(td, d))
            if ad is not None:
                degistir(os.path.join(td, dosya), eski, yeni)
            _, hatalar = dogrula.kontrol(td)
        if ad is None:
            print("%-62s %s" % ("(kontrol) mutasyonsuz kopya hatasiz", "OK" if not hatalar else "HATA: %d" % len(hatalar)))
            if hatalar:
                sys.exit(1)
            continue
        yakaladi = bool(hatalar)
        yakalanan += yakaladi
        if not yakaladi:
            kacan.append(ad)
        print("%-62s %s" % (ad, "yakalandi" if yakaladi else "KACTI"))
    print("\nMutasyon testi: %d/%d yakalandi" % (yakalanan, len(MUTASYONLAR)))
    sys.exit(0 if not kacan else 1)


if __name__ == "__main__":
    main()
