#!/usr/bin/env python3
"""Istemlerin uc katmanli denetimi (yaniltici veya makaleyi zora sokacak sorun olmamasi icin).

KONTROL 1  Bicim: ASCII, bosluk/sekme/satir sonu, ':.' ile biten satir yok, 18 sablon / 90 istem, sablonlar yalniz format
           blogu ve ornekte farkli, kural cumlesi ayni, yeniden uretim bayt bayt ayni (istem_uret.denetle dahil).
KONTROL 2  Anlam: format tanimlarindaki HER iddia tum altin cevaplarda ve orneklerde dogru mu; tanimin bahsetmedigi bir
           kural (ornegin tirnaklama) veride gerekiyor mu; surum ve ad bilgisi araclarla uyumlu mu; sarmalayici satiri altin
           cevaplarla ayni mi; gorev cumleleri sema alanlarini eksiksiz aniyor mu; kural cumlesi veriyle celisiyor mu;
           her altin deger girdide birebir geciyor mu; ornekler test girdileriyle cakismiyor mu.
KONTROL 3  Uctan uca: istemlere kusursuz uyan model (ornek bicimindeki altin cevap) tam puan aliyor mu; ornek cevaplar
           tam puan aliyor mu; istemin davet edebilecegi kucuk sapmalarin puanlayicidaki karsiligi (bilgi amacli tablo).

Kullanim: python3 scripts/istem_denetimi.py      Cikis kodu 0 = tum zorunlu denetimler gecti.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import istem_uret as iu
import kodla
import ornek_uret as ou
import ortak
import skorla

KOK = ortak.KOK
hata = []


def k(ad, kosul, ayrinti=""):
    print("  %-86s %s" % (ad, "OK" if kosul else "HATA " + str(ayrinti)[:240]))
    if not kosul:
        hata.append(ad)


def tum(fmt):
    return {os.path.basename(p): open(p, encoding="utf-8").read() for p in sorted(glob.glob(os.path.join(KOK, "altin", "*." + fmt))) + sorted(glob.glob(os.path.join(KOK, "istemler", "ornekler", "*." + fmt)))}


def altin_jsonlar():
    return {os.path.basename(p)[:-5]: json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(KOK, "altin", "*.json")))}


def metinler(v):
    if isinstance(v, dict):
        return [x for y in v.values() for x in metinler(y)]
    if isinstance(v, list):
        return [x for y in v for x in metinler(y)]
    return [v] if isinstance(v, str) else []


def kontrol1():
    print("KONTROL 1: BICIM")
    iu.uret()
    o1 = iu.ozet()
    iu.uret()
    k("yeniden uretim bayt bayt ayni", o1 == iu.ozet())
    alt = iu.denetle()        # kendi ciktisini yazar
    k("istem_uret.denetle(): sablon yapisi, kural cumlesi, sizinti, 90 istem, uzunluk dengesi", not alt, alt)
    hazir = {os.path.basename(p): open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(KOK, "istemler", "hazir", "*.txt"))}
    k("tum istemler ASCII", all(all(ord(c) < 128 for c in v) for v in hazir.values()))
    k("sekme, CR, satir sonu boslugu yok", not any("\t" in v or "\r" in v or re.search(r" +\n", v) for v in hazir.values()))
    k("tek satir sonuyla bitiyor", all(v.endswith("\n") and not v.endswith("\n\n") for v in hazir.values()))
    satirlar = [l for f in ortak.FORMATLAR for l in iu.FORMAT_TANIMI[f]] + [iu.SARMALAYICI[g][f] for g in iu.GOREVLER for f in ortak.FORMATLAR]
    k("tanim ve sarmalayici satirlarinin hicbiri ':.' ile bitmiyor (okunurluk)", not [l for l in satirlar if l.endswith(":.")])
    k("her satir nokta ile bitiyor", all(l.endswith(".") for l in satirlar + list(iu.GOREV_CUMLESI.values()) + [iu.KURAL_CUMLESI]))


def kontrol2():
    print("\nKONTROL 2: ANLAM")
    # tanim iddialari tum altin cevaplarda ve orneklerde
    y = [(f, l.strip()) for f, t in tum("yaml").items() for l in t.split("\n") if ("'" in l or '"' in l) and not re.search(r"'\d{4}-\d{2}-\d{2}'$", l.strip())]
    k("YAML: yalniz tarihe benzeyen metin tirnakli (tanim iddiasi)", not y, y)
    k("YAML: tum tarihler tek tirnakli", all(re.search(r"'\d{4}-\d{2}-\d{2}'", l) for t in tum("yaml").values() for l in t.split("\n") if re.search(r"\d{4}-\d{2}-\d{2}", l)))
    k("YAML: tanim surumu PyYAML ile uyumlu (YAML 1.1)", "YAML 1.1" in iu.FORMAT_TANIMI["yaml"][0])
    bozuk = [(f, m.group(0)) for f, t in tum("tonl").items() for m in re.finditer(r"\{([^}]*)\}:", t) if m.group(1).split(",") != sorted(m.group(1).split(","))]
    k("TONL: tum basliklarda anahtarlar alfabetik (tanim iddiasi)", not bozuk, bozuk)
    k("TONL: tum dosyalar '#version 1.0' ile basliyor (tanim iddiasi)", all(t.startswith("#version 1.0\n") for t in tum("tonl").values()))
    k("TONL: bos liste 'name[0]:' bicimi veride bu bicimde", all(("alerts[0]:" in t) for f, t in tum("tonl").items() if f.startswith("t3_3")))
    k("TOON: bos liste 'name: []' bicimi veride bu bicimde", all(("alerts: []" in t) for f, t in tum("toon").items() if f.startswith("t3_3")))
    bozuk = []
    for gid, v in altin_jsonlar().items():
        t = open(os.path.join(KOK, "altin", gid + ".toon"), encoding="utf-8").read()
        def anahtar_listeleri(x):
            if isinstance(x, dict):
                yield list(x)
                for z in x.values():
                    yield from anahtar_listeleri(z)
            elif isinstance(x, list):
                for z in x:
                    yield from anahtar_listeleri(z)
        for a in anahtar_listeleri(v):
            for m in re.finditer(r"\{([^}]*)\}:", t):
                b = m.group(1).split(",")
                if set(b) == set(a) and b != a:
                    bozuk.append(gid)
    k("TOON: anahtar sirasi JSON ile ayni (tanim iddiasi 'keys keep their order')", not bozuk, bozuk)
    for fmt in ("tonl", "toon"):
        q = [(f, l.strip()) for f, t in tum(fmt).items() for l in t.split("\n") if '"' in l]
        k("%s: veride tirnakli deger yok (tanim tirnaklamadan bahsetmiyor)" % fmt.upper(), not q, q)
    riskli = sorted({x for v in altin_jsonlar().values() for x in metinler(v) if re.search(r"[,:\"#\[\]{}&<>]|^\s|\s$|^-", x)})
    k("hicbir metin degeri ozel karakter icermiyor (tanimlarin tirnak/kacis kurali vermemesi bu yuzden yeterli)", not riskli, riskli)
    x = [(f, l.strip()) for f, t in tum("xml").items() for l in t.split("\n") if "&" in l or re.search(r"<\w+ \w+=", l)]
    k("XML: kacis ve oznitelik yok (tanim: 'without attributes')", not x, x)
    k("XML: tum dosyalarin ilk satiri tanimdaki bildirimle ayni", all(t.split("\n")[0] == '<?xml version="1.0" ?>' for t in tum("xml").values()) and '<?xml version="1.0" ?>' in iu.FORMAT_TANIMI["xml"][0])
    k("XML: bos liste bos eleman (t3_3 <alerts/>)", "<alerts/>" in open(os.path.join(KOK, "altin", "t3_3.xml")).read())
    tl = [(f, l.strip()) for f, t in tum("toml").items() for l in t.split("\n") if "'" in l or '"""' in l]
    k("TOML: metinler cift tirnakli, tek tirnak/cok satirli yok", not tl, tl)
    ilk_tablo = []
    for f, t in tum("toml").items():
        satir = t.split("\n")
        i = next((j for j, l in enumerate(satir) if l.startswith("[")), len(satir))
        if any(re.match(r"^\w+ = ", l) for l in satir[:i]) is False and i > 0:
            pass
        sonra = [l for l in satir[i:] if l and not l.startswith("[")]
        ilk_tablo.append(all(" = " in l for l in sonra))
    k("TOML: duz degerler basliklardan once (tanim iddiasi)", all(ilk_tablo))
    k("JSON: iki bosluk girinti ve kacis yok", all(not "\\" in t and re.search(r"\n  \S", t) for t in tum("json").values()))
    # sarmalayici satiri iddialari
    kok_ad = {g: ortak.XML_DUZEN[g] for g in iu.GOREVLER}
    xml_ok = all(("<%s>" % kok_ad[g][0]) in iu.SARMALAYICI[g]["xml"] and all(("<%s>" % o) in iu.SARMALAYICI[g]["xml"] for o in kok_ad[g][1].values()) for g in iu.GOREVLER)
    k("XML sarmalayici satiri: kok ve oge adlari kodlayicinin kullandiklariyla ayni", xml_ok)
    k("TOML t1 sarmalayici satiri: [[person]] ve altin TOML'da [[person]]", "[[person]]" in iu.SARMALAYICI["t1"]["toml"] and all("[[person]]" in open(p).read() for p in glob.glob(os.path.join(KOK, "altin", "t1_*.toml"))))
    for g in iu.GOREVLER:
        bas = re.search(r"(root\S*\}:|\[count\]\{[^}]*\}:)", iu.SARMALAYICI[g]["tonl"])
        k("%s TONL sarmalayici: altin TONL ikinci satirlarinin bicimiyle uyumlu" % g, bas and all(re.sub(r"\[\d+\]", "[count]", open(p).read().split("\n")[1]) == bas.group(1) for p in glob.glob(os.path.join(KOK, "altin", g + "_*.tonl"))), bas.group(1) if bas else None)
    k("t1 TOON sarmalayici: altin TOON ilk satirlariyla uyumlu", all(re.sub(r"^\[\d+\]", "[count]", open(p).read().split("\n")[0]) == "[count]{name,role,start_date}:" for p in glob.glob(os.path.join(KOK, "altin", "t1_*.toon"))))
    # gorev cumleleri
    for g in iu.GOREVLER:
        sema = ortak.sema_yukle(g)
        def alanlar(s):
            if s.get("type") == "object":
                for a, alt in s["properties"].items():
                    yield a
                    yield from alanlar(alt)
            elif s.get("type") == "array" and "items" in s:
                yield from alanlar(s["items"])
        eksik = [a for a in set(alanlar(sema)) if not re.search(r"\b%s\b" % a, iu.GOREV_CUMLESI[g])]
        k("%s gorev cumlesi tum sema alanlarini aniyor" % g, not eksik, eksik)
    # kural cumlesi ve veri celiskisi
    birimli_metin = any(re.search(r"\d", s["value"]) for v in altin_jsonlar().values() if isinstance(v, dict) and "specs" in v for s in v["specs"])
    k("kural 'sayisal alanlar birimsiz' ile t2 ozellik degerleri (birimli metin) celismiyor: gorev cumlesi birimi koru diyor", (not birimli_metin) or ("unit" in iu.GOREV_CUMLESI["t2"]))
    sayi_alanlari = {g: [a for a, alt in ortak.sema_yukle(g).get("properties", {}).items() if alt.get("type") == "number"] for g in ("t2",)}
    k("t2'de sayi tipli alan yalniz price (birimsiz yazilacak tek alan)", sayi_alanlari["t2"] == ["price"], sayi_alanlari)
    sorun = []
    for gid, v in altin_jsonlar().items():
        girdi = open(os.path.join(KOK, "girdiler", gid + ".txt"), encoding="utf-8").read()
        def dolas(x):
            if isinstance(x, dict):
                [dolas(z) for z in x.values()]
            elif isinstance(x, list):
                [dolas(z) for z in x]
            elif isinstance(x, str) and x not in girdi:
                sorun.append((gid, x))
            elif isinstance(x, (int, float)) and not isinstance(x, bool) and not re.search(r"(?<![\d.])%s(?![\d])" % re.escape(str(x)), girdi):
                sorun.append((gid, x))
        dolas(v)
    k("her altin deger girdide birebir geciyor ('metni girdideki gibi kopyala' kurali uygulanabilir)", not sorun, sorun)
    k("tum tarihler girdide zaten YYYY-MM-DD (kural donusum istemiyor)", all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for v in altin_jsonlar().values() for d in re.findall(r"\d{4}-\d{2}-\d{2}", json.dumps(v))))
    # --- ikinci derin denetim (1 Aralik) ---
    tum_degerler = sorted({x for v in list(altin_jsonlar().values()) + list(ou.ORNEK_CEVAP.values()) for x in metinler(v)})
    k("sayiya benzeyen metin degeri yok (TONL/TOON/YAML'da tip degistirebilirdi)", not [x for x in tum_degerler if re.fullmatch(r"-?\d+(\.\d+)?([eE]-?\d+)?", x)])
    yaml11 = {"y", "Y", "yes", "Yes", "YES", "n", "N", "no", "No", "NO", "true", "True", "TRUE", "false", "False", "FALSE", "on", "On", "ON", "off", "Off", "OFF", "null", "Null", "NULL", "~"}
    k("YAML 1.1 mantiksal/bos degere benzeyen metin degeri yok", not [x for x in tum_degerler if x in yaml11])
    k("sekizlik/onaltilik/saat bicimine benzeyen metin degeri yok", not [x for x in tum_degerler if re.fullmatch(r"0x[0-9a-fA-F]+|0\d+|\d+:\d+(:\d+)?", x)])
    artikel = [x for x in tum_degerler if re.match(r"(?i)(a|an|the)\s", x)]
    k("hicbir altin/ornek metin degeri artikelle baslamiyor (artikel kurali veriyle tutarli)", not artikel, artikel)
    k("kural cumlesi artikel kuralini acikca ve degerin ONUNDEKI artikel olarak soyluyor, degerin icinden silmeyi yasakliyor", "leaving out any a, an or the placed before a value" in iu.KURAL_CUMLESI and "never removing anything from the value itself" in iu.KURAL_CUMLESI)
    k("kural cumlesinde ters tirnak (cit simgesi) yok (modeli cite ozendirmesin)", "`" not in iu.KURAL_CUMLESI)
    k("TOML tanimi tarih tirnagini ve duz liste yazimini soyluyor; altin TOML'da tarihler tirnakli, listeler [..]", "dates use double quotes" in iu.FORMAT_TANIMI["toml"][2] and all(re.search(r'date = "\d{4}-\d{2}-\d{2}"', open(p).read()) for p in glob.glob(os.path.join(KOK, "altin", "t3_*.toml"))) and "alerts = []" in open(os.path.join(KOK, "altin", "t3_3.toml")).read())
    k("TOON bos liste yazimi resmi kodlayicinin ciktisiyla ayni (alerts: [])", "name: []" in iu.FORMAT_TANIMI["toon"][2] and "alerts: []" in open(os.path.join(KOK, "altin", "t3_3.toon")).read())
    tek = sorted({(gid, x) for gid, v in altin_jsonlar().items() for x in metinler(v) if x.lower() in ("a", "an", "the")})
    k("artikel kelimesine esit deger (ornegin enerji sinifi 'A') biliniyor ve pilotta izlenecek: %s" % tek, tek == [("t2_2", "A")], tek)
    k("TOON tanimi iki bosluk girintiyi soyluyor (TOON --strict 4 bosluk girintiyi reddediyor)", "two spaces" in " ".join(iu.FORMAT_TANIMI["toon"]))
    sira_ok = True
    for g in iu.GOREVLER:
        v = altin_jsonlar()[g + "_1"]
        def anahtarlar(x):
            if isinstance(x, dict):
                out = []
                for a, y in x.items():
                    out.append(a); out += anahtarlar(y)
                return out
            if isinstance(x, list) and x:
                return anahtarlar(x[0])
            return []
        cumle = iu.GOREV_CUMLESI[g]
        konumlar, bas = [], 0
        for a in anahtarlar(v):              # her anahtari sirayla, bir oncekinden sonra ara (tekrar eden 'name' dahil)
            m = re.search(r"\b%s\b" % re.escape(a), cumle[bas:])
            if not m:
                sira_ok = False; break
            konumlar.append(bas + m.start()); bas = bas + m.end()
    k("gorev cumlelerindeki alan sirasi JSON/TOON anahtar sirasiyla ayni (TOON 'field order of the task' iddiasi)", sira_ok)
    bas_ok = True
    for t in tum("toml").values():
        s_ = t.rstrip("\n").split("\n")
        for i, l in enumerate(s_):
            if l.startswith("[") and i > 0 and s_[i - 1] != "":
                bas_ok = False
    k("TOML: her bolum basligindan once bos satir (tanim iddiasi 'blank line between sections')", bas_ok)
    hazir = {os.path.basename(p): open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(KOK, "istemler", "hazir", "*.txt"))}
    en = max(len(v) for v in hazir.values())
    k("baglam butcesi: en uzun istem (%d karakter, kotumser 2 karakter/token) + 12288 <= 16384" % en, en // 2 + 12288 <= 16384)
    k("istemlerde /no_think, <think>, sohbet sablonu isareti yok", not [a for a, s_ in hazir.items() if re.search(r"/no_think|<think>|<\|im_start\|>|enable_thinking", s_)])
    k("ornek girdiler test cumle kaliplarinda (bagimsiz cikarici ornek cevabi buluyor)", all(ortak.tip_kesin_esit(__import__("dogrula").CIKARICI[g](ou.ORNEK_GIRDI[g]), ou.ORNEK_CEVAP[g]) for g in iu.GOREVLER))
    print("  (ornek denetimi:)")
    alt = ou.denetle()
    k("ornekler: sema, kurallar, bagimsiz cikarim, test girdileriyle cakisma yok, 6 formatta geri cozum", not alt, alt)


def kontrol3():
    print("\nKONTROL 3: UCTAN UCA")
    tam = sum(1 for gid, v in altin_jsonlar().items() for f in ortak.FORMATLAR
              if (lambda r: r["valid_strict"] == 1 and r["gcs"] == 1 and r["type_exact"] == 1)(skorla.skorla(kodla.kodla(v, f, gid[:2]), f, gid[:2], v)))
    k("istemlere kusursuz uyan model 90/90 tam puan (%d/90)" % tam, tam == 90)
    k("ornek cevaplar kendilerine karsi tam puan (18/18)", all(skorla.skorla(open(os.path.join(KOK, "istemler", "ornekler", "%s.%s" % (g, f))).read(), f, g, ou.ORNEK_CEVAP[g])["gcs"] == 1 for g in iu.GOREVLER for f in ortak.FORMATLAR))
    # simetri: istem disina eklenen kucuk seyler alti formati ayni etkilemeli (formata ozgu yanlilik olmamali)
    simetri_bozuk = []
    for ad, fn in (("basta bos satirlar", lambda t: "\n\n" + t), ("basta BOM", lambda t: "\ufeff" + t), ("sonda bosluk", lambda t: t + "   \n\n"),
                   ("tek kod citi", lambda t: "```\n" + t + "\n```"), ("basa 'Output:'", lambda t: "Output:\n" + t),
                   ("basa aciklama", lambda t: "Here is the result:\n" + t), ("sona aciklama", lambda t: t + "\nDone."),
                   ("sona iki noktali not", lambda t: t + "\nNote: copied from the input."),
                   ("tum belge 2 bosluk girintili", lambda t: "\n".join("  " + l if l else l for l in t.split("\n"))),
                   ("tum belge sekme girintili", lambda t: "\n".join("\t" + l if l else l for l in t.split("\n"))),
                   ("yalniz ilk satir girintili", lambda t: "   " + t),
                   ("CRLF satir sonlari", lambda t: t.replace("\n", "\r\n")),
                   ("dusunme etiketi sizintisi", lambda t: "<think>\nThe user wants the records.\n</think>\n" + t)):
        for gid, v in altin_jsonlar().items():
            sonuc = {f: skorla.skorla(fn(kodla.kodla(v, f, gid[:2])), f, gid[:2], v)["valid_strict"] for f in ortak.FORMATLAR}
            if len(set(sonuc.values())) > 1:
                simetri_bozuk.append((ad, gid, sonuc))
    k("SIMETRI: 13 tur sapma x 15 girdi; her sapma alti formati ayni etkiliyor (formata ozgu yanlilik yok)", not simetri_bozuk, simetri_bozuk[:3])
    def yinele(t, anahtar, eski=None, yeni=None):
        satirlar = t.split("\n")
        i = next(j for j, l in enumerate(satirlar) if re.search(r"(^|[\s\"<])%s([\">:= ])" % anahtar, l))
        kopya = satirlar[i] if eski is None else satirlar[i].replace(eski, yeni)
        return "\n".join(satirlar[:i + 1] + [kopya] + satirlar[i + 1:])
    yin_bozuk = []
    for gid, anahtar in (("t2_1", "category"), ("t2_3", "category"), ("t3_1", "location"), ("t3_3", "location")):
        v = altin_jsonlar()[gid]
        deger = v[anahtar]
        for tur, (e, y) in (("ayni deger", (None, None)), ("farkli deger", (deger, deger + "x"))):
            sonuc = {f: skorla.skorla(yinele(kodla.kodla(v, f, gid[:2]), anahtar, e, y), f, gid[:2], v)["valid_strict"] for f in ortak.FORMATLAR}
            if set(sonuc.values()) != {0}:
                yin_bozuk.append((gid, tur, sonuc))
    k("SIMETRI: yinelenen anahtar (ayni/farkli deger) alti formatta ayristirma hatasi", not yin_bozuk, yin_bozuk[:3])
    print("  Bilgi: istemin davet edebilecegi sapmalarin puanlayicidaki karsiligi (t3):")
    v = json.load(open(os.path.join(KOK, "altin", "t3_1.json"))); v3 = json.load(open(os.path.join(KOK, "altin", "t3_3.json"))); v4 = json.load(open(os.path.join(KOK, "altin", "t3_4.json")))
    t2v = json.load(open(os.path.join(KOK, "altin", "t2_1.json")))
    durumlar = [
        ("TONL '#version' satiri yok", kodla.kodla(v, "tonl", "t3").split("\n", 1)[1], "tonl", "t3", v),
        ("TONL anahtarlar alfabetik degil", kodla.kodla(v, "tonl", "t3").replace("root{alerts,forecast,location,wind}", "root{location,wind,alerts,forecast}"), "tonl", "t3", v),
        ("TONL liste ayraci 'a, b'", kodla.kodla(v4, "tonl", "t3").replace(",yellow", ", yellow"), "tonl", "t3", v4),
        ("TONL bos liste 'alerts: []' (TOON bicimi)", kodla.kodla(v3, "tonl", "t3").replace("alerts[0]:", "alerts: []"), "tonl", "t3", v3),
        ("TOON bos liste 'alerts[0]:' (TONL bicimi)", kodla.kodla(v3, "toon", "t3").replace("alerts: []", "alerts[0]:"), "toon", "t3", v3),
        ("TOON satir sayisi yanlis [5]->[4]", kodla.kodla(v, "toon", "t3").replace("forecast[5]", "forecast[4]"), "toon", "t3", v),
        ("YAML tarih tirnaksiz", kodla.kodla(v, "yaml", "t3").replace("'", ""), "yaml", "t3", v),
        ("JSON tek satir", json.dumps(v), "json", "t3", v),
        ("XML bildirimsiz", kodla.kodla(v, "xml", "t3").split("\n", 1)[1], "xml", "t3", v),
        ("t2 ozellik degeri birimsiz ('1.12 kg' -> 1.12)", kodla.kodla(t2v, "json", "t2").replace('"1.12 kg"', "1.12"), "json", "t2", t2v),
        ("TOON 4 bosluk girinti", "\n".join(re.sub(r"^( +)", lambda m: m.group(1) * 2, l) for l in kodla.kodla(v, "toon", "t3").split("\n")), "toon", "t3", v),
        ("TONL 4 bosluk girinti", "\n".join(re.sub(r"^( +)", lambda m: m.group(1) * 2, l) for l in kodla.kodla(v, "tonl", "t3").split("\n")), "tonl", "t3", v),
        ("XML oge adi farkli (<person> yerine <employee>; puanlanmiyor)", kodla.kodla(json.load(open(os.path.join(KOK, "altin", "t1_1.json"))), "xml", "t1").replace("person>", "employee>"), "xml", "t1", json.load(open(os.path.join(KOK, "altin", "t1_1.json")))),
        ("t1 rol artikelle ('a product manager')", kodla.kodla(json.load(open(os.path.join(KOK, "altin", "t1_1.json"))), "json", "t1").replace('"product manager"', '"a product manager"'), "json", "t1", json.load(open(os.path.join(KOK, "altin", "t1_1.json")))),
    ]
    for ad, ham, f, g, ref in durumlar:
        r = skorla.skorla(ham, f, g, ref)
        print("    %-52s strict=%d lenient=%d F1ham=%.2f %s" % (ad, r["valid_strict"], r["valid_lenient"], r["field_f1_raw"], ("| " + r["notlar"][0][:60]) if r["notlar"] else ""))


if __name__ == "__main__":
    kontrol1()
    kontrol2()
    kontrol3()
    print("\nISTEM DENETIMI (3 KONTROL):", "GECTI" if not hata else "BASARISIZ: %s" % hata)
    sys.exit(0 if not hata else 1)
