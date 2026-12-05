#!/usr/bin/env python3
"""Her kosu icin tek bir JSON dosyasi yazar (6 Aralik ekip karari): modele verilen girdi, varsa dusunme metni, cikti,
degerlendirme (puanlar ve tani sutunlari) ve o kosu boyunca saklanan butun veriler (enerji pencereleri, yukleme enerjisi,
zaman damgalari, sogumanin izi, ekran ve GPU durumu, blok bosta olcumleri, oturum bilgisi, sunucunun ham yaniti).

Kosu betiginden AYRIDIR: olcume dokunmaz, yalniz kosu klasorunu okur ve <klasor>/kosu_json/ altina yazar. Kosu surerken de,
bittikten sonra da tekrar tekrar calistirilabilir; her calistirmada dosyalar bastan uretilir (ham veriler degismez).
3240 kosu -> 3240 dosya: kosu_json/<kosu_id>.json. Her dosyada kosunun SON denemesi esas alinir; onceki denemeler
(GPU frekansi dusuk, hata vb.) "onceki_denemeler" altinda tam kayitlariyla durur.

Kullanim: python3 kosu_json.py kosular/tam
"""
import argparse
import hashlib
import json
import os
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURASI, "paket", "scripts"))
sys.path.insert(0, BURASI)
try:
    import puanla                                # noqa: E402
    import skorla                                # noqa: E402
    PUANLAYICI = None
except Exception as _e:                          # noqa: BLE001
    PUANLAYICI = repr(_e)

SEMA = 1


def jsonl(yol):
    if not os.path.exists(yol):
        return []
    return [json.loads(s) for s in open(yol, encoding="utf-8") if s.strip()]


def oku(klasor, rel):
    if not rel:
        return None
    yol = os.path.join(klasor, rel)
    return open(yol, encoding="utf-8").read() if os.path.exists(yol) else None


def json_oku(yol):
    return json.load(open(yol, encoding="utf-8")) if os.path.exists(yol) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("klasor")
    ap.add_argument("--cikti", help="varsayilan: <klasor>/kosu_json")
    ap.add_argument("--puansiz", action="store_true", help="degerlendirme yazma (puanlayici kurulu degilse; sonra yeniden calistirilir)")
    a = ap.parse_args()
    puansiz = a.puansiz or PUANLAYICI is not None
    if puansiz:
        print("UYARI: puanlama yapilmadan yaziliyor (%s); 'degerlendirme' alanlari bos olacak" % (PUANLAYICI or "--puansiz"))
    k = a.klasor
    cikti = a.cikti or os.path.join(k, "kosu_json")
    os.makedirs(cikti, exist_ok=True)

    kayitlar = jsonl(os.path.join(k, "kayitlar.jsonl"))
    oturumlar = {o["oturum"]: o for o in jsonl(os.path.join(k, "oturumlar.jsonl"))}
    bloklar = {b["blok_kimligi"]: b for b in jsonl(os.path.join(k, "bloklar.jsonl"))}
    denemeler = {}
    for r in kayitlar:
        denemeler.setdefault(r["kosu_id"], []).append(r)

    yazilan = tamam = 0
    for kid, liste in sorted(denemeler.items()):
        tamamlar = [r for r in liste if r.get("durum") == "tamam"]
        r = tamamlar[-1] if tamamlar else liste[-1]
        onceki = [x for x in liste if x is not r]
        ist_rel = os.path.join("istemler", "hazir", "%s_%s.txt" % (r["istem"], r["format"]))
        ist_yol = os.path.join(BURASI, "paket", ist_rel)
        girdi = open(ist_yol, encoding="utf-8").read() if os.path.exists(ist_yol) else None
        girdi_sha = hashlib.sha256(open(ist_yol, "rb").read()).hexdigest() if girdi is not None else None
        cevap = oku(k, r.get("cevap_dosya"))
        dusunme = oku(k, r.get("dusunme_dosya"))
        taban = r.get("cevap_dosya", "")[:-len(".cevap.txt")] if r.get("cevap_dosya") else None
        sunucu = json_oku(os.path.join(k, taban + ".sonuc.json")) if taban else None

        degerlendirme = None
        if r.get("durum") == "tamam" and cevap is not None and not puansiz:
            ref = json.load(open(os.path.join(BURASI, "paket", "altin", r["istem"] + ".json"), encoding="utf-8"))
            p = skorla.skorla(cevap, r["format"], r["gorev"], ref)
            degerlendirme = puanla.puan_alanlari(p, cevap, r["format"], r["gorev"], ref)
            degerlendirme["basari"] = int(p.get("valid_strict") == 1 and p.get("field_f1") == 1)   # E/p tanimi
            altin_yol = os.path.join(BURASI, "paket", "altin", "%s.%s" % (r["istem"], r["format"]))
            degerlendirme["altin_cevap"] = open(altin_yol, encoding="utf-8").read() if os.path.exists(altin_yol) else None
        if r.get("durum") == "tamam":
            tamam += 1

        o = oturumlar.get(r.get("oturum"), {})
        b = bloklar.get(r.get("blok_kimligi"), {})
        dosya = {
            "sema_surumu": SEMA,
            "kosu_id": kid,
            "durum": r.get("durum"),
            "deneme": r.get("deneme"),
            "deneme_sayisi": len(liste),
            "yapilandirma": {k_: r.get(k_) for k_ in ("config", "model", "dusunme", "sablon", "sablon_sha256", "tekrar", "max_output_tokens")},
            "girdi": {"istem": r.get("istem"), "gorev": r.get("gorev"), "format": r.get("format"), "istem_dosya": ist_rel,
                      "istem_sha256": r.get("istem_sha256"), "sha_dogrulandi": girdi_sha == r.get("istem_sha256"),
                      "input_tokens": r.get("input_tokens"), "metin": girdi},
            "dusunme": {"var": bool(dusunme), "reasoning_output_tokens": r.get("reasoning_output_tokens"), "metin": dusunme or None},
            "cikti": {"metin": cevap, "total_output_tokens": r.get("total_output_tokens"), "kesildi": r.get("kesildi"),
                      "cevap_bos": r.get("cevap_bos"), "cevap_md5": r.get("cevap_md5"), "tokens_per_second": r.get("tokens_per_second"),
                      "ttft_sunucu_sn": r.get("ttft_sunucu_sn")},
            "degerlendirme": degerlendirme,
            "degerlendirme_notu": None if degerlendirme is not None or r.get("durum") != "tamam" else "puanlama yapilmadi; kosu_json.py puanlayici kurulu ortamda yeniden calistirilinca dolar",
            "enerji": r.get("enerji"),
            "yukleme_enerjisi": r.get("yukleme_enerjisi"),
            "model_load_s": r.get("model_load_s"),
            "zaman": {"baslangic": r.get("baslangic"), "bitis": r.get("bitis"), "damgalar": r.get("zaman"), "olay_sayilari": r.get("olay_sayilari")},
            "soguma": {k_: r.get(k_) for k_ in ("soguma_sn", "soguma_son_mw", "soguma_esigi_mw", "soguma_termal", "soguma_izi_5sn_mw", "termal_bayrak")},
            "ortam": {k_: r.get(k_) for k_ in ("gpu_dusuk", "ekran_paylasimi_bas", "ekran_paylasimi", "ekran_degisti", "ekran_port5900",
                                              "ekran_bekleme_sn", "ekran_belirsiz", "uyarilar", "ps", "pm_dosya", "pm_bilgi")},
            "blok": {"blok_kimligi": r.get("blok_kimligi"), "blok": r.get("blok"), "bosta_bas": b.get("bosta_bas"), "bosta_son": b.get("bosta_son"),
                     "bosta_yuksek_olcumler": b.get("bosta_yuksek_olcumler"), "isinma": b.get("isinma"), "sablon": b.get("sablon"),
                     "ekran_durumu": b.get("ekran_durumu")},
            "oturum": {k_: o.get(k_) for k_ in ("oturum", "baslangic", "plan", "plan_sha256", "istem_dondurma", "kosu_py_surum", "betik_sha256",
                                                 "ayar_kilidi", "kapi", "python", "platform", "argumanlar")},
            "sunucu_yaniti": sunucu,
            "kosu_kaydi": r,
            "onceki_denemeler": onceki,
        }
        hedef = os.path.join(cikti, kid + ".json")
        gecici = hedef + ".tmp"
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(dosya, f, ensure_ascii=False, indent=1)
        os.replace(gecici, hedef)
        yazilan += 1
    print("%d kosu dosyasi yazildi -> %s (%d tamam, %d tamamlanmamis)" % (yazilan, cikti, tamam, yazilan - tamam))
    return 0


if __name__ == "__main__":
    sys.exit(main())
