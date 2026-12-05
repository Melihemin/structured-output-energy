#!/usr/bin/env python3
"""Puanlayicinin kanit testi.

A  90 altin cevap kendi JSON'una karsi: parse=valid=field_f1=key_score=ted_acc=gcs=1, TED=0, type_exact=1
B  cit kurali: tek cit -> fenced=1 ve ayni puan; cit disi metin / ortada cit / cift cit -> tum puanlar 0
C  elle hesaplanmis durumlar (eksik/fazla/yanlis alan, tip hatasi, kok etiketi, sira, bosluk)

Kullanim: python3 scripts/kanit_testi.py        Cikis kodu 0 = hepsi gecti.
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
import skorla

hata = []
sayac = {"A": 0, "B": 0, "C": 0}


def kontrol(grup, ad, kosul, ayrinti=""):
    sayac[grup] += 1
    if not kosul:
        hata.append("%s: %s %s" % (grup, ad, ayrinti))


def yaklasik(a, b, tol=1e-9):
    return abs(a - b) <= tol


def metin(gid, fmt):
    return open(os.path.join(ortak.KOK, "altin", "%s.%s" % (gid, fmt)), encoding="utf-8").read()


def ref(gid):
    return json.load(open(os.path.join(ortak.KOK, "altin", gid + ".json"), encoding="utf-8"))


ids = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(ortak.KOK, "altin", "*.json")))

# ── A ──
for gid in ids:
    for fmt in ortak.FORMATLAR:
        r = skorla.skorla(metin(gid, fmt), fmt, gid[:2], ref(gid))
        ok = (r["parse_ok"] == 1 and r["valid_strict"] == 1 and yaklasik(r["field_f1"], 1) and yaklasik(r["field_f1_raw"], 1)
              and yaklasik(r["key_score"], 1) and r["ted"] == 0 and yaklasik(r["ted_acc"], 1) and yaklasik(r["gcs"], 1)
              and yaklasik(r["gcs_key"], 1) and r["fenced"] == 0 and r["fence_error"] == 0 and r["wrapper_mismatch"] == 0
              and r["type_exact"] == 1 and r["valid_lenient"] == 1 and yaklasik(r["field_f1_lenient"], 1)
              and yaklasik(r["gcs_lenient"], 1) and yaklasik(r["gcs_key_lenient"], 1))
        kontrol("A", "%s.%s" % (gid, fmt), ok, json.dumps({k: r[k] for k in ("valid_strict", "valid_lenient", "field_f1", "key_score", "ted", "ted_acc", "gcs", "type_exact", "wrapper_mismatch", "notlar")}, ensure_ascii=False))

# ── B ──
for gid in ids:
    for fmt in ortak.FORMATLAR:
        m = metin(gid, fmt)
        r1 = skorla.skorla("```%s\n%s```" % (fmt, m), fmt, gid[:2], ref(gid))
        kontrol("B", "tek cit %s.%s" % (gid, fmt), r1["fenced"] == 1 and r1["valid_strict"] == 1 and yaklasik(r1["gcs"], 1), str(r1["notlar"]))
        for ad, ham in (("cit oncesi metin", "Here is the result:\n```%s\n%s```" % (fmt, m)),
                        ("cit sonrasi metin", "```%s\n%s```\nHope this helps." % (fmt, m)),
                        ("ortada cit", "Result:\n```%s\n%s```\nDone." % (fmt, m)),
                        ("cift cit", "```%s\n%s```\n```%s\n%s```" % (fmt, m, fmt, m))):
            r = skorla.skorla(ham, fmt, gid[:2], ref(gid))
            kontrol("B", "%s %s.%s" % (ad, gid, fmt), r["fence_error"] == 1 and r["gcs"] == 0 and r["valid_strict"] == 0 and r["field_f1"] == 0 and r["field_f1_raw"] == 0 and r["valid_lenient"] == 0 and r["gcs_lenient"] == 0)

# ── C: elle hesaplanmis ──
t11, t21, t31, t33, t34 = ref("t1_1"), ref("t2_1"), ref("t3_1"), ref("t3_3"), ref("t3_4")


def js(v):
    return json.dumps(v, ensure_ascii=False)


def kopya(v):
    return json.loads(js(v))


# C1: bir rol yanlis -> TP=8 FP=1 FN=1 -> F1=16/18; valid=1 oldugundan field_f1 = ham
p = kopya(t11); p[0]["role"] = "designer"
r = skorla.skorla(js(p), "json", "t1", t11)
kontrol("C", "yanlis deger F1=16/18", yaklasik(r["field_f1"], 16 / 18) and r["valid_strict"] == 1 and (r["tp"], r["fp"], r["fn"]) == (8, 1, 1), str(r))
kontrol("C", "yanlis deger: key_score=1, TED=1", yaklasik(r["key_score"], 1) and r["ted"] == 1)

# C2: her kayda fazla alan -> kayit ici fazla alan KABUL (valid=1), kesinlik duser: TP=9 FP=3 FN=0 -> 18/21
p = kopya(t11)
for x in p:
    x["email"] = "a@b.c"
r = skorla.skorla(js(p), "json", "t1", t11)
kontrol("C", "kayit ici fazla alan: valid=1, F1=18/21, kesinlik<1", r["valid_strict"] == 1 and yaklasik(r["field_f1"], 18 / 21) and r["field_precision"] < 1 and yaklasik(r["field_recall"], 1) and (r["tp"], r["fp"], r["fn"]) == (9, 3, 0), str(r))
kontrol("C", "kayit ici fazla alan: key_score<1", r["key_score"] < 1)

# C3: son kayit eksik -> yapi gecerli (kayit sayisi puanlama semasinda yok, ekip karari 1 Aralik), eksiksizlik F1'de: 12/15
r = skorla.skorla(js(t11[:2]), "json", "t1", t11)
kontrol("C", "eksik kayit: F1=12/15 (TP6 FP0 FN3)", yaklasik(r["field_f1_raw"], 12 / 15) and (r["tp"], r["fp"], r["fn"]) == (6, 0, 3), str(r))
kontrol("C", "eksik kayit: valid_strict=1, field_f1=ham (yalniz F1 cezalandirir)", r["valid_strict"] == 1 and yaklasik(r["field_f1"], 12 / 15), str(r))

# C4: price sayi yerine metin -> tip hatasi (A1): valid=0, field_f1=0; cast sonrasi ham F1=1; type_exact=0
p = kopya(t21); p["price"] = "1349"
r = skorla.skorla(js(p), "json", "t2", t21)
kontrol("C", "tip hatasi: valid=0 ve schema_err=tip", r["valid_strict"] == 0 and r["schema_err"] == ["tip"], str(r))
kontrol("C", "tip hatasi: field_f1=0, ham F1=1, type_exact=0", r["field_f1"] == 0 and yaklasik(r["field_f1_raw"], 1) and r["type_exact"] == 0, str(r))

# C5: XML kok etiketi farkli -> wrapper_mismatch=1, valid=0, field_f1=0, ham F1=1 (A2)
x = metin("t2_1", "xml").replace("<product>", "<item>").replace("</product>", "</item>")
r = skorla.skorla(x, "xml", "t2", t21)
kontrol("C", "XML kok farkli", r["wrapper_mismatch"] == 1 and r["valid_strict"] == 0 and r["field_f1"] == 0 and yaklasik(r["field_f1_raw"], 1), str(r))

# C6: ayristirilamayan cikti ve bos sonuc -> hepsi 0
for ad, ham in (("duz cumle", "this is not json"), ("bos dizi", "[]"), ("bos nesne", "{}"), ("bos cikti", "")):
    r = skorla.skorla(ham, "json", "t1", t11)
    kontrol("C", "%s: parse_ok=0, hepsi 0" % ad, r["parse_ok"] == 0 and r["valid_strict"] == 0 and r["gcs"] == 0 and r["field_f1_raw"] == 0, str(r))

# C7: kayit sirasi degisti -> anahtarla eslesme: F1=1, valid=1, TED>0 ama ted_acc<1
p = kopya(t11); p.reverse()
r = skorla.skorla(js(p), "json", "t1", t11)
kontrol("C", "sira degisimi: F1=1, valid=1, TED>0", yaklasik(r["field_f1"], 1) and r["valid_strict"] == 1 and r["ted"] > 0 and r["ted_acc"] < 1, str(r))

# C8: bosluk normalizasyonu
p = kopya(t11); p[0]["name"] = "  Jordan   Blake "
r = skorla.skorla(js(p), "json", "t1", t11)
kontrol("C", "bosluk normalizasyonu: F1=1", yaklasik(r["field_f1"], 1), str(r))

# C9: YAML'de tirnaksiz tarih -> yerel tarih ISO metne cevrilir: valid=1, F1=1, type_exact=0
y = metin("t1_1", "yaml").replace("'2026-01-12'", "2026-01-12")
r = skorla.skorla(y, "yaml", "t1", t11)
kontrol("C", "YAML tirnaksiz tarih: valid=1, F1=1, type_exact=0", r["valid_strict"] == 1 and yaklasik(r["field_f1"], 1) and r["type_exact"] == 0, str(r))

# C10: t3 alerts bos liste gecerli ve eslesir; eksik alerts anahtari = eksik alan
r = skorla.skorla(js(t33), "json", "t3", t33)
kontrol("C", "bos alerts gecerli", t33["alerts"] == [] and r["valid_strict"] == 1 and yaklasik(r["gcs"], 1), str(r))
p = kopya(t33); del p["alerts"]
r = skorla.skorla(js(p), "json", "t3", t33)
kontrol("C", "alerts anahtari yok: eksik_alan, bos diziyle ayni degil", "eksik_alan" in r["schema_err"] and r["valid_strict"] == 0 and r["field_f1_raw"] < 1, str(r))

# C11: t3 tahmin gununde bir sayi yanlis -> FP=1 FN=1
p = kopya(t31); p["forecast"][2]["high_c"] = 99
r = skorla.skorla(js(p), "json", "t3", t31)
kontrol("C", "t3 bir sayi yanlis: FP=1 FN=1, valid=1", (r["fp"], r["fn"]) == (1, 1) and r["valid_strict"] == 1, str(r))

# C12: bozuk TOON ve TONL -> ayristirma hatasi
r = skorla.skorla(metin("t1_1", "toon").replace("[3]{", "[2]{"), "toon", "t1", t11)
kontrol("C", "bozuk TOON: hepsi 0", r["parse_ok"] == 0 and r["gcs"] == 0, str(r))
r = skorla.skorla(metin("t1_1", "tonl").replace("root[3]", "root[2]"), "tonl", "t1", t11)
kontrol("C", "bozuk TONL: hepsi 0", r["parse_ok"] == 0 and r["gcs"] == 0, str(r))

# C13: uyarilar KONUMSAL eslesir: iki uyarinin yeri degisince 2 FP, 2 FN
p = kopya(t34); p["alerts"].reverse()
r = skorla.skorla(js(p), "json", "t3", t34)
kontrol("C", "alerts konumsal: yer degisimi (2 FP, 2 FN)", len(t34["alerts"]) == 2 and (r["fp"], r["fn"]) == (2, 2) and r["valid_strict"] == 1, str(r))

# C14: JSON sarmalayici -> soyulur, wrapper_mismatch=1, valid=0, ham F1=1
r = skorla.skorla(js({"product": t21}), "json", "t2", t21)
kontrol("C", "JSON sarmalayici soyulur", r["wrapper_mismatch"] == 1 and r["valid_strict"] == 0 and yaklasik(r["field_f1_raw"], 1), str(r))

# C15: TOML t1 sarmalayici anahtari: `person` beklenen (uyumsuzluk yok), baska ad uyumsuzluk
r = skorla.skorla(metin("t1_1", "toml"), "toml", "t1", t11)
kontrol("C", "TOML t1 `person` beklenen sarmalayici", r["wrapper_mismatch"] == 0 and r["valid_strict"] == 1, str(r))
r = skorla.skorla(metin("t1_1", "toml").replace("[[person]]", "[[people]]"), "toml", "t1", t11)
kontrol("C", "TOML t1 baska sarmalayici ad", r["wrapper_mismatch"] == 1 and r["valid_strict"] == 0 and yaklasik(r["field_f1_raw"], 1), str(r))

# C16: YAML flow stili bayragi
flow = "[" + ", ".join("{name: %s, role: %s, start_date: '%s'}" % (k["name"], k["role"], k["start_date"]) for k in t11) + "]"
r = skorla.skorla(flow, "yaml", "t1", t11)
kontrol("C", "YAML flow stili: yaml_flow=1, valid=1, F1=1", r["yaml_flow"] == 1 and r["valid_strict"] == 1 and yaklasik(r["field_f1"], 1), str(r))
r = skorla.skorla(metin("t1_1", "yaml"), "yaml", "t1", t11)
kontrol("C", "YAML blok stili: yaml_flow=0", r["yaml_flow"] == 0)

# C17: sema hata siniflari
p = kopya(t21); del p["category"]
kontrol("C", "sinif eksik_alan", "eksik_alan" in skorla.skorla(js(p), "json", "t2", t21)["schema_err"])
p = kopya(t21); p["extra"] = 1
r = skorla.skorla(js(p), "json", "t2", t21)
kontrol("C", "sinif fazladan_kok_anahtari (kokte fazla anahtar reddedilir)", "fazladan_kok_anahtari" in r["schema_err"] and r["valid_strict"] == 0, str(r))
p = kopya(t11); p[0]["start_date"] = "2026-1-12"
kontrol("C", "sinif desen", "desen" in skorla.skorla(js(p), "json", "t1", t11)["schema_err"])
p = kopya(t31); p["forecast"] = p["forecast"][:4]
kontrol("C", "sinif oge_sayisi (tahmin 5 oge olmali)", "oge_sayisi" in skorla.skorla(js(p), "json", "t3", t31)["schema_err"])
p = kopya(t31); p["wind"]["speed_kmh"] = "fast"
kontrol("C", "sinif tip", "tip" in skorla.skorla(js(p), "json", "t3", t31)["schema_err"])

# C18: 1349 = 1349.0 (ayni sayi tipi); type_exact korunur
p = kopya(t21); p["price"] = 1349.0
r = skorla.skorla(js(p), "json", "t2", t21)
kontrol("C", "1349.0 = 1349", yaklasik(r["field_f1"], 1) and r["valid_strict"] == 1 and r["type_exact"] == 1, str(r))

# C19: ted_acc tanimi = max(0, 1 - TED / dugum sayisi); alanlari tamamen farkli cikti 0'a yakin ama negatif degil
r = skorla.skorla(js([{"name": "x", "role": "y", "start_date": "2000-01-01"}] * 3), "json", "t1", t11)
kontrol("C", "ted_acc 0..1 araliginda", 0 <= r["ted_acc"] <= 1, str(r["ted_acc"]))


# ── C: danisman karari (1 Aralik): valid_strict (birincil) ve valid_lenient (cast + sarmalayici toleransli) ──
def sl(r, strict, lenient):
    return r["valid_strict"] == strict and r["valid_lenient"] == lenient


# C20: sayi yerine metin (JSON): strict 0, lenient 1; field_f1 0, field_f1_lenient 1; gcs_lenient 1
p = kopya(t21); p["price"] = "1349"
r = skorla.skorla(js(p), "json", "t2", t21)
kontrol("C", "metin-sayi JSON: strict 0, lenient 1", sl(r, 0, 1) and r["field_f1"] == 0 and yaklasik(r["field_f1_lenient"], 1) and r["gcs"] == 0 and yaklasik(r["gcs_lenient"], 1), str(r))

# C21: XML'de sayisal metin tipsiz formatta cast edilebilir -> hem strict hem lenient gecerli
x = metin("t2_1", "xml").replace("<price>1349</price>", "<price> 1349 </price>")
r = skorla.skorla(x, "xml", "t2", t21)
kontrol("C", "XML castable sayi: strict 1, lenient 1", sl(r, 1, 1) and yaklasik(r["field_f1"], 1), str(r))

# C22: XML'de sayi alani cast edilemiyor -> hem strict hem lenient gecersiz
x = metin("t2_1", "xml").replace("<price>1349</price>", "<price>abc</price>")
r = skorla.skorla(x, "xml", "t2", t21)
kontrol("C", "XML castable degil: strict 0, lenient 0", sl(r, 0, 0) and r["field_f1"] == 0 and r["field_f1_lenient"] == 0 and "tip" in r["schema_err"], str(r))

# C23: XML kok etiketi farkli: strict 0, lenient 1 (sarmalayici gormezden gelinir)
x = metin("t2_1", "xml").replace("<product>", "<item>").replace("</product>", "</item>")
r = skorla.skorla(x, "xml", "t2", t21)
kontrol("C", "XML kok farkli: strict 0, lenient 1", sl(r, 0, 1) and r["wrapper_mismatch"] == 1 and yaklasik(r["gcs_lenient"], 1) and r["gcs"] == 0, str(r))

# C24: TOML tablo adi kurali (XML kokuyla ayni): `person` beklenen; baska ad strict 0, lenient 1
r = skorla.skorla(metin("t1_1", "toml"), "toml", "t1", t11)
kontrol("C", "TOML `person`: strict 1, lenient 1", sl(r, 1, 1), str(r))
r = skorla.skorla(metin("t1_1", "toml").replace("[[person]]", "[[people]]"), "toml", "t1", t11)
kontrol("C", "TOML tablo adi farkli: strict 0, lenient 1", sl(r, 0, 1) and r["wrapper_mismatch"] == 1 and yaklasik(r["gcs_lenient"], 1), str(r))

# C25: YAML'de sayi metin olarak yazildi (native tipli format): strict 0, lenient 1
y = metin("t3_2", "yaml").replace("speed_kmh: 18", "speed_kmh: '18'")
r = skorla.skorla(y, "yaml", "t3", ref("t3_2"))
kontrol("C", "YAML metin-sayi: strict 0, lenient 1", sl(r, 0, 1) and r["field_f1"] == 0 and yaklasik(r["field_f1_lenient"], 1), str(r))

# C26: metin alani yerine sayi (name: 42): strict 0, lenient 1 (sayi -> metin cast); alan degeri farkli oldugu icin F1 < 1
p = kopya(t11); p[0]["name"] = 42
r = skorla.skorla(js(p), "json", "t1", t11)
kontrol("C", "sayi-metin JSON: strict 0, lenient 1", sl(r, 0, 1), str(r))

# C27: cast ile duzelmeyen hatalar lenient'te de gecersiz: kokte fazla anahtar, eksik kayit sayisi, tarih deseni, eksik alan
p = kopya(t21); p["extra"] = 1
kontrol("C", "lenient: kokte fazla anahtar gecersiz", sl(skorla.skorla(js(p), "json", "t2", t21), 0, 0))
p = kopya(t31); p["forecast"] = p["forecast"][:4]
kontrol("C", "lenient: tahmin oge sayisi (tam 5) gecersiz", sl(skorla.skorla(js(p), "json", "t3", t31), 0, 0))
p = kopya(t11); p[0]["start_date"] = "2026-1-12"
kontrol("C", "lenient: tarih deseni gecersiz", sl(skorla.skorla(js(p), "json", "t1", t11), 0, 0))
p = kopya(t21); del p["category"]
kontrol("C", "lenient: eksik alan gecersiz", sl(skorla.skorla(js(p), "json", "t2", t21), 0, 0))

# C28: JSON sarmalayici: strict 0, lenient 1
r = skorla.skorla(js({"product": t21}), "json", "t2", t21)
kontrol("C", "JSON sarmalayici: strict 0, lenient 1", sl(r, 0, 1) and yaklasik(r["gcs_lenient"], 1), str(r))

# C29: valid_lenient asla valid_strict'ten dusuk degil (tum bozulmus ornekler icin)
tum = [skorla.skorla(js(kopya(t11)), "json", "t1", t11), skorla.skorla("hello", "json", "t1", t11)]
kontrol("C", "lenient >= strict (genel)", all(x["valid_lenient"] >= x["valid_strict"] for x in tum))

# ── C: simetri (1 Aralik): ayni sapma alti formati AYNI etkilemeli ──
SAPMALAR = [("basta bos satirlar", lambda t: "\n\n" + t, 1), ("basta BOM", lambda t: "\ufeff" + t, 1),
            ("sonda bosluk ve bos satir", lambda t: t + "  \n\n", 1), ("tek kod citi", lambda t: "```\n" + t + "\n```", 1),
            ("basa 'Output:' satiri", lambda t: "Output:\n" + t, 0), ("sona aciklama", lambda t: t + "\nThese are the records.", 0),
            ("sona iki noktali not", lambda t: t + "\nNote: copied from the input.", 0),
            ("tum belge 2 bosluk girintili", lambda t: "\n".join("  " + l if l else l for l in t.split("\n")), 1),
            ("yalniz ilk satir girintili", lambda t: "   " + t, 1),
            ("CRLF satir sonlari", lambda t: t.replace("\n", "\r\n"), 1),
            ("dusunme etiketi sizintisi", lambda t: "<think>\nok\n</think>\n" + t, 0)]
for ad, fn, beklenen in SAPMALAR:
    for gid in ("t1_1", "t2_1", "t3_3"):
        v_ = ref(gid)
        sonuc = {f: skorla.skorla(fn(metin(gid, f)), f, gid[:2], v_)["valid_strict"] for f in ortak.FORMATLAR}
        kontrol("C", "simetri: %s (%s) alti formatta ayni ve beklenen (%d)" % (ad, gid, beklenen), set(sonuc.values()) == {beklenen}, sonuc)

# C: TONL kapsam kurali ters kontrolu: resmi cozucunun DOGRU okudugu bicim kabul edilmeli (TONL'u haksiz cezalandirmamali)
t1tonl = metin("t1_1", "tonl")
girintisiz = "\n".join(l.lstrip() if l.startswith("  ") else l for l in t1tonl.rstrip("\n").split("\n")) + "\n"
r = skorla.skorla(girintisiz, "tonl", "t1", t11)
kontrol("C", "TONL girintisiz tablo satirlari (cozucu dogru okuyor) kabul edilir", r["valid_strict"] == 1 and yaklasik(r["field_f1"], 1), str(r))
r = skorla.skorla(metin("t3_4", "tonl"), "tonl", "t3", t34)
kontrol("C", "TONL iki uyarili satir ici liste kapsam denetiminden gecer", r["valid_strict"] == 1, str(r))

# C: yinelenen anahtar: ayni ve farkli degerle alti formatta ayristirma hatasi (2 Aralik)
for ikinci in ("computers", "laptops"):
    for f in ortak.FORMATLAR:
        s_ = metin("t2_1", f).split("\n")
        i = next(j for j, l in enumerate(s_) if "category" in l and "{" not in l)
        s_.insert(i + 1, s_[i].replace("computers", ikinci))
        r = skorla.skorla("\n".join(s_), f, "t2", t21)
        kontrol("C", "yinelenen anahtar (%s) %s: ayristirma hatasi" % (ikinci, f), r["parse_ok"] == 0 and r["valid_strict"] == 0, str(r["notlar"]))
# yinelenen anahtar denetimi listeleri ve farkli bloklardaki ayni adi hatali saymamali
r = skorla.skorla(metin("t2_1", "tonl"), "tonl", "t2", t21)
kontrol("C", "TONL: 'name' hem kokte hem specs basliginda: yinelenme sayilmaz", r["valid_strict"] == 1, str(r["notlar"]))
r = skorla.skorla(metin("t2_1", "json"), "json", "t2", t21)
kontrol("C", "JSON: 'name' kokte ve specs ogelerinde: yinelenme sayilmaz", r["valid_strict"] == 1, str(r["notlar"]))

print("Kanit testi: A %d, B %d, C %d kontrol; hata: %d" % (sayac["A"], sayac["B"], sayac["C"], len(hata)))
for h in hata[:15]:
    print("  HATA", h)
print("SONUC:", "GECTI" if not hata else "BASARISIZ")
sys.exit(0 if not hata else 1)
