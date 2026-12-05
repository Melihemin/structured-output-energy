#!/usr/bin/env python3
"""E/p (basarili cikti basina enerji) ve p = 0 kurallari (danisman 28 Ekim eki).

Kurallar (danisman):
  1. p, model x format duzeyinde 15 BAGIMSIZ girdiden (3 gorev x 5 girdi) hesaplanir. Uc olcum tekrari T=0'da ayni ciktiyi verdigi
     icin bagimsiz deneme sayilmaz: n = 15, 45 degil.
  2. p > 0 ise E/p raporlanir; yaninda p icin Wilson %95 guven araligi ve ondan turetilen E/p araligi.
  3. p = 0 ise E/p yerine "—" ve dipnot: "n denemede sifir basari; uclar kuraliyla p < 3/n, dolayisiyla basari basina maliyet > n·E/3."
     Yumusatma (Laplace) yok: sifir sifir olarak gosterilir.
Tablo ana sutunlari: p, E_first, E_prefill, E_decode. E/p TURETILMISTIR ve "analitik kestirim" etiketlidir.

Varsayimlar (belirsiz; protokol metniyle dogrulanmali):
  - E_first = ilk (tek) denemenin toplam enerjisi (k = 1): E_prefill + E_decode (kayitta E_first varsa o kullanilir).
  - Basari tanimi: valid_strict = 1 VE field_f1 = 1 (cikti tamamen dogru). `--basari` ile degistirilebilir (kutuphanede `basari=` parametresi).
  - Bir girdinin basarisi, tekrarlarin cogunlugu basarili ise (3 tekrarda >= 2) basarilidir; tekrarlar birbirinden farkliysa
    `tutarsiz_girdi` sayisi raporlanir (T=0'da aynidir, farklilik tekrarlanabilirlik uyarisidir).

Girdi CSV sutunlari: model, format, girdi_id, tekrar, valid_strict, field_f1, E_prefill, E_decode [, E_first]   (enerjiler mWh)
Kullanim: python3 scripts/ep.py --csv kayit.csv [--cikti ep_tablosu.csv]    |    python3 scripts/ep.py --self-test
"""
import argparse
import csv
import math
import statistics as st
import sys
from collections import defaultdict

Z95 = 1.959963984540054
BEKLENEN_N = 15


def wilson(k, n, z=Z95):
    """Binom orani icin Wilson skor araligi: (alt, ust)."""
    if n <= 0:
        raise ValueError("n > 0 olmali")
    p = k / n
    payda = 1 + z * z / n
    merkez = (p + z * z / (2 * n)) / payda
    yari = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / payda
    return max(0.0, merkez - yari), min(1.0, merkez + yari)


def varsayilan_basari(kayit):
    return float(kayit["valid_strict"]) == 1 and abs(float(kayit["field_f1"]) - 1.0) < 1e-9


def girdi_basarisi(tekrarlar):
    """tekrarlar: [bool]. Doner: (basarili mi, tutarsiz mi). Cogunluk kurali (3 tekrarda >= 2)."""
    s = sum(1 for t in tekrarlar if t)
    return (s * 2 > len(tekrarlar)), (0 < s < len(tekrarlar))


def f(x):
    return float(x) if x not in (None, "") else None


def hucre_ozeti(kayitlar, basari=varsayilan_basari):
    """Tek bir model x format hucresinin kayitlarindan (girdi_id basina birden cok tekrar olabilir) ozet cikarir."""
    girdiler = defaultdict(list)
    for k in kayitlar:
        girdiler[k["girdi_id"]].append(k)
    n = len(girdiler)
    basarili, tutarsiz = 0, 0
    e_first, e_pre, e_dec = [], [], []
    for gid, ks in girdiler.items():
        ok, tut = girdi_basarisi([basari(k) for k in ks])
        basarili += ok
        tutarsiz += tut
        pre = [f(k["E_prefill"]) for k in ks]
        dec = [f(k["E_decode"]) for k in ks]
        ef = [f(k.get("E_first")) if f(k.get("E_first")) is not None else (p_ + d_) for k, p_, d_ in zip(ks, pre, dec)]
        e_pre.append(st.mean(pre)); e_dec.append(st.mean(dec)); e_first.append(st.mean(ef))   # girdi basina tekrar ortalamasi, sonra girdiler arasi
    p = basarili / n
    lo, hi = wilson(basarili, n)
    E = st.mean(e_first)
    o = {"n": n, "basarili": basarili, "p": p, "p_lo": lo, "p_hi": hi, "E_first": E, "E_prefill": st.mean(e_pre), "E_decode": st.mean(e_dec),
         "tutarsiz_girdi": tutarsiz, "uyari": ([] if n == BEKLENEN_N else ["n = %d (beklenen %d bagimsiz girdi)" % (n, BEKLENEN_N)])}
    if basarili > 0:
        o.update({"E_per_p": E / p, "E_per_p_lo": E / hi, "E_per_p_hi": E / lo, "dipnot": None})     # p arttikca E/p azalir: alt sinir p_hi ile
        o["E_per_p_metin"] = "%.1f [%.1f; %.1f]" % (o["E_per_p"], o["E_per_p_lo"], o["E_per_p_hi"])
    else:
        o.update({"E_per_p": None, "E_per_p_lo": None, "E_per_p_hi": None, "E_per_p_metin": "—",
                  "alt_sinir_E_per_p": n * E / 3,
                  "dipnot": "%d denemede sıfır başarı; üçler kuralıyla p < 3/%d, dolayısıyla başarı başına maliyet > %d·E/3 = %.1f mWh." % (n, n, n, n * E / 3)})
    return o


def tablo(kayitlar, basari=varsayilan_basari):
    hucreler = defaultdict(list)
    for k in kayitlar:
        hucreler[(k["model"], k["format"])].append(k)
    return {anahtar: hucre_ozeti(v, basari) for anahtar, v in sorted(hucreler.items())}


def yaz_csv(sonuc, yol):
    with open(yol, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["model", "format", "n", "basarili", "p", "p_wilson_alt", "p_wilson_ust", "E_first_mWh", "E_prefill_mWh", "E_decode_mWh",
                    "E_per_p_mWh (analitik kestirim)", "E_per_p_alt", "E_per_p_ust", "tutarsiz_girdi", "dipnot"])
        for (m, fm), o in sonuc.items():
            w.writerow([m, fm, o["n"], o["basarili"], "%.4f" % o["p"], "%.4f" % o["p_lo"], "%.4f" % o["p_hi"], "%.3f" % o["E_first"],
                        "%.3f" % o["E_prefill"], "%.3f" % o["E_decode"], "—" if o["E_per_p"] is None else "%.3f" % o["E_per_p"],
                        "" if o["E_per_p_lo"] is None else "%.3f" % o["E_per_p_lo"], "" if o["E_per_p_hi"] is None else "%.3f" % o["E_per_p_hi"],
                        o["tutarsiz_girdi"], o["dipnot"] or ""])


def self_test():
    hata = []

    def k(ad, kosul, ayrinti=""):
        print("%-76s %s" % (ad, "OK" if kosul else "HATA " + str(ayrinti)))
        if not kosul:
            hata.append(ad)

    # Wilson
    lo, hi = wilson(0, 15)
    k("Wilson 0/15: alt 0, ust ~0,2039 (üçler kuralı 0,2'ye yakın)", lo == 0 and abs(hi - 0.2039) < 5e-4, (lo, hi))
    lo, hi = wilson(15, 15)
    k("Wilson 15/15: alt ~0,7961, ust 1", abs(lo - 0.7961) < 5e-4 and abs(hi - 1.0) < 1e-9, (lo, hi))
    a, b = wilson(7, 15), wilson(8, 15)
    k("Wilson simetri: alt(7/15) = 1 - ust(8/15)", abs(a[0] - (1 - b[1])) < 1e-12)
    # Bağımsız doğrulama: Wilson aralığı (p - p̂)² = z²·p(1-p)/n denkleminin iki kökü; ikiye bölme yöntemiyle sayısal çözülür
    def kok(kk, nn, alt, ust):
        ph = kk / nn
        g = lambda p: (p - ph) ** 2 - Z95 ** 2 * p * (1 - p) / nn          # noqa: E731
        for _ in range(200):
            orta = (alt + ust) / 2
            if (g(alt) > 0) == (g(orta) > 0):
                alt = orta
            else:
                ust = orta
        return (alt + ust) / 2
    for kk, nn in ((7, 15), (3, 15), (12, 15), (1, 15), (14, 15)):
        lo, hi = wilson(kk, nn)
        ph = kk / nn
        k("Wilson %d/%d bağımsız sayısal çözümle aynı (%.4f; %.4f)" % (kk, nn, lo, hi),
          abs(lo - kok(kk, nn, 0.0, ph)) < 1e-9 and abs(hi - kok(kk, nn, ph, 1.0)) < 1e-9, (lo, hi))
    # tablo: 15 girdi x 3 tekrar, 10 basari
    kay = []
    for i in range(15):
        for t in range(3):
            kay.append({"model": "m1", "format": "json", "girdi_id": "g%d" % i, "tekrar": t, "valid_strict": 1, "field_f1": 1.0 if i < 10 else 0.5,
                        "E_prefill": 10.0, "E_decode": 20.0})
    o = hucre_ozeti(kay)
    k("n = 15 (45 değil), 10 başarı, p = 2/3", o["n"] == 15 and o["basarili"] == 10 and abs(o["p"] - 10 / 15) < 1e-12, o)
    k("E_first = prefill + decode = 30", abs(o["E_first"] - 30.0) < 1e-9 and abs(o["E_prefill"] - 10.0) < 1e-9 and abs(o["E_decode"] - 20.0) < 1e-9)
    k("E/p = 30 / (2/3) = 45", abs(o["E_per_p"] - 45.0) < 1e-9)
    k("E/p aralığı p aralığının tersi: alt < nokta < üst", o["E_per_p_lo"] < o["E_per_p"] < o["E_per_p_hi"], (o["E_per_p_lo"], o["E_per_p"], o["E_per_p_hi"]))
    k("E/p aralık uçları E/p_ust ve E/p_alt", abs(o["E_per_p_lo"] - 30 / o["p_hi"]) < 1e-9 and abs(o["E_per_p_hi"] - 30 / o["p_lo"]) < 1e-9)
    k("tutarsız girdi yok", o["tutarsiz_girdi"] == 0 and o["dipnot"] is None)
    # p = 0
    sifir = [dict(r, field_f1=0.0) for r in kay]
    o0 = hucre_ozeti(sifir)
    k("p = 0: E/p None, metin \"—\"", o0["p"] == 0 and o0["E_per_p"] is None and o0["E_per_p_metin"] == "—")
    k("p = 0: dipnot 'n denemede sıfır başarı', 'p < 3/n', 'n·E/3'", "15 denemede sıfır başarı" in o0["dipnot"] and "p < 3/15" in o0["dipnot"] and "15·E/3" in o0["dipnot"], o0["dipnot"])
    k("p = 0: alt sınır = n·E/3 = 15·30/3 = 150", abs(o0["alt_sinir_E_per_p"] - 150.0) < 1e-9)
    k("p = 0: Laplace yok (p tam 0, alt Wilson 0)", o0["p"] == 0.0 and o0["p_lo"] == 0.0)
    # tekrarlar tutarsiz
    tut = [dict(r) for r in kay]
    tut[0]["field_f1"] = 0.0                     # g0'ın 1. tekrarı başarısız, diğer ikisi başarılı: çoğunluk başarılı
    o1 = hucre_ozeti(tut)
    k("tekrarlar tutarsız: çoğunlukla başarılı sayılır, tutarsız_girdi = 1", o1["basarili"] == 10 and o1["tutarsiz_girdi"] == 1, o1)
    tut2 = [dict(r) for r in kay]
    tut2[0]["field_f1"] = 0.0; tut2[1]["field_f1"] = 0.0     # g0'da 2/3 başarısız: girdi başarısız
    o2 = hucre_ozeti(tut2)
    k("tekrarların çoğunluğu başarısız: girdi başarısız (9 başarı)", o2["basarili"] == 9 and o2["tutarsiz_girdi"] == 1, o2)
    # n uyarısı
    kisa = [r for r in kay if r["girdi_id"] != "g0"]
    k("14 girdi: n uyarısı verir", len(hucre_ozeti(kisa)["uyari"]) == 1)
    # E_first alanı varsa o kullanılır
    ek = [dict(r, E_first=99.0) for r in kay]
    k("kayıtta E_first varsa o kullanılır", abs(hucre_ozeti(ek)["E_first"] - 99.0) < 1e-9)
    # başarı tanımı değiştirilebilir (yalnız geçerlilik)
    o3 = hucre_ozeti(kay, basari=lambda r: float(r["valid_strict"]) == 1)
    k("başarı tanımı parametreyle değişir (yalnız valid_strict: p = 1)", o3["p"] == 1.0)
    # tablo gruplama
    kay2 = kay + [dict(r, format="xml") for r in kay]
    t = tablo(kay2)
    k("tablo model x format ayırır (2 hücre)", set(t) == {("m1", "json"), ("m1", "xml")})
    print("\nSELF-TEST:", "GECTI" if not hata else "BASARISIZ: %s" % hata)
    return 0 if not hata else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="kayit CSV'si (sutunlar dosya basinda yazili)")
    ap.add_argument("--cikti", default="ep_tablosu.csv")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        sys.exit(self_test())
    if not a.csv:
        ap.error("--csv veya --self-test gerekli")
    kayitlar = list(csv.DictReader(open(a.csv, encoding="utf-8")))
    sonuc = tablo(kayitlar)
    yaz_csv(sonuc, a.cikti)
    for (m, fm), o in sonuc.items():
        print("%-28s %-6s p=%.3f [%.3f; %.3f] E_first=%.2f E_prefill=%.2f E_decode=%.2f E/p=%s%s" % (
            m, fm, o["p"], o["p_lo"], o["p_hi"], o["E_first"], o["E_prefill"], o["E_decode"], o["E_per_p_metin"], ("  * " + o["dipnot"]) if o["dipnot"] else ""))
    print("\nE/p türetilmiştir ve analitik kestirimdir. Yazıldı:", a.cikti)


if __name__ == "__main__":
    main()
