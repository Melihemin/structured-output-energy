# Paket Blok 0–1: Girdiler, Altın Cevaplar, Doğrulama ve Puanlama

Bu klasör, deneyin **veri ve kontrol altyapısını** içerir: 15 girdi metni, 90 altın cevap, 3 şema, doğrulayıcı, puanlayıcı ve testleri.
Bu klasörde henüz **model çalıştırma veya enerji ölçümü yok** (onlar Blok 5 ve 7).

## İçerik

| Yol | Ne |
|---|---|
| `girdiler/<id>.txt` | 15 girdi metni (`t1_1` … `t3_5`) |
| `altin/<id>.<uzantı>` | 90 altın cevap: `json`, `yaml`, `toml`, `xml`, `tonl`, `toon` |
| `semalar/task{1,2,3}.schema.json` | JSON Schema Draft 2020-12 |
| `scripts/dogrula.py` | 90 dosyanın 5 katmanlı doğrulaması |
| `scripts/mutasyon_testi.py` | Doğrulayıcının kendisini sınar (kasıtlı hata sokar) |
| `scripts/skorla.py` | Puanlayıcı: valid, alan F1, key_score, TED, GCS |
| `scripts/kanit_testi.py` | Puanlayıcının kanıt testi |
| `scripts/kodla.py` | Kanonik kodlayıcılar (90 altın dosyayı bayt bayt yeniden üretir; `python3 scripts/kodla.py`) |
| `scripts/ornek_uret.py`, `istemler/ornekler/` | İstem örnekleri (3 görev × girdi + 6 format) ve denetimleri |
| `scripts/istem_uret.py` | 18 istem şablonu (`istemler/sablonlar/`) ve 90 hazır istem (`istemler/hazir/`) üretir ve denetler; istem yükü raporu `istemler/istem_yuku.csv` |
| `scripts/istem_denetimi.py` | İstemlerin üç katmanlı denetimi (biçim, anlam, uçtan uca; 87 denetim). İstemlerde her değişiklikten sonra çalıştırılmalı |
| `scripts/ep.py` | E/p (başarılı çıktı başına enerji), p için Wilson %95 aralığı ve p = 0 kuralı (`--self-test` ile kendini sınar) |
| `scripts/cikar_birlesik.py` | Birleşik kaynak dosyadan girdi ve altın dosyaları yeniden üretir |
| `scripts/surumleri_yaz.py`, `scripts/manifest.py` | Sürüm kaydı ve SHA-256 dosya listesi |
| `versions.json`, `manifest.json` | Sürüm kilidi ve dosya özetleri |

## Kurulum

```
pip3 install -r requirements.txt
npm ci
```

`npm ci`, `package-lock.json` ile `tonl 2.5.2` ve `@toon-format/cli 4.4.0` sürümlerini tam olarak kurar. `toon` Node 24 ister; daha eski Node'da uyarı verir (Node 22'de test edildi, çalıştı). Python 3.11 veya üstü gerekir (`tomllib`).

## Çalıştırma

```
python3 scripts/dogrula.py
python3 scripts/mutasyon_testi.py
python3 scripts/kanit_testi.py
python3 scripts/manifest.py --kontrol
```

Üçü de `GECTI` ile bitmeli (çıkış kodu 0). Mac'te ayrıca `python3 scripts/surumleri_yaz.py --etiket mac-mini` çalıştırılıp çıkan `versions.json` saklanmalı.

## Puanlayıcının tanımları

Tanımlar `paket_gorev_listesi.md` P1.5–P1.7 ve P3.1–P3.6'ya göre uygulandı. Tam açıklama `scripts/skorla.py` başındaki yorumdadır. Özet:

- **Çit (O5):** tek çit soyulur (`fenced=1`). Çit dışı metin, çift çit veya ortada çit: tüm puanlar 0 (`fence_error=1`).
- **Şema:** kökte fazladan anahtar reddedilir, **kayıt içi fazladan alan kabul edilir** (alan kesinliğinden cezalanır, O6). Görev 1'de kayıt sayısı sınırı yoktur (eksiksizlik alan F1'de ölçülür); "3–8 kayıt" yalnız girdilerin tasarımıdır ve altın cevaplarda denetlenir (ekip kararı, 1 Aralık 2026). Görev 3'te tahmin tam 5 öğedir. Hata sınıfları: `eksik_alan`, `tip`, `fazladan_kok_anahtari`, `desen`, `oge_sayisi`.
- **valid_strict (birincil, danışman kararı 1 Aralık 2026)** = ayrıştırma ∧ şema ∧ sarmalayıcı uyumu. Tip kuralı yalnız native tipli formatlarda (JSON, YAML, TOML, TONL, TOON) yerel tiplerle uygulanır; XML tip taşıyamadığı için cast edilebilirliğe göre yargılanır (sayı alanında sayısal metin geçerli, `abc` geçersiz). Sarmalayıcı kuralı: XML kök etiketi ve TOML tablo adı (t1'de `person`); sarmalayıcı adları istemde açıkça verilir.
- **valid_lenient (duyarlilik analizi, ekte)** = ayrıştırma ∧ şema, tipler şema tipine cast edildikten sonra ve sarmalayıcı uyumsuzluğu görmezden gelinerek. Kökte fazla anahtar, eksik alan, tarih deseni ve öğe sayısı hataları yine geçersiz yapar.
- **Alan skoru:** Eşleştirme anahtarları `name` (t1 kayıtları, t2 `specs`) ve `date` (t3 `forecast`); kalan listeler (`alerts`) konumsal. Karşılaştırma şema tipine cast sonrası yapılır (`1349` = `1349.0` = `"1349"`). `field_f1_raw` her zaman hesaplanır; **`field_f1` = valid_strict ise ham değer, değilse 0**; `field_f1_lenient` aynı kural valid_lenient ile. `type_exact` cast gerekip gerekmediğini işaretler, F1'i etkilemez.
- **Kenar temizleme ve simetri (1 Aralık 2026):** çıktının başındaki BOM ve boş satırlar ile sonundaki boşluklar altı formatta eşit atılır (XML ayrıştırıcısı bildirimden önce boş satıra izin vermediği için aksi halde XML'e özgü bir yanlılık oluşuyordu). TONL'da resmî çözücünün sessizce attığı içerik (sondaki açıklama, "Note: ...") ayrıştırma hatası sayılır, çünkü diğer formatlar bu durumda hata verir; çözücünün doğru okuduğu her biçim kabul edilir. `scripts/istem_denetimi.py` 8 tür sapma × 15 girdide altı formatın aynı etkilendiğini denetler.
- **Girinti ve yinelenen anahtar (2 Aralık 2026):** bütün belge aynı miktarda kaymışsa ortak girinti, yalnız ilk satır girintiliyse o satırın girintisi atılır (göreli girinti korunur; XML bildirimden önce boşluğu, TOON girintili kök satırını reddediyordu). Aynı nesnede yinelenen anahtar altı formatta ayrıştırma hatasıdır (TOML ve TOON araçları ile YAML 1.1 zaten reddeder; JSON, YAML (PyYAML), XML ve TONL çözücüleri sessizce sonuncuyu alıyordu). Simetri denetimi artık 13 tür sapma × 15 girdi ve yinelenen anahtar.
- **Bilinen araç hatası (TONL 2.5.2):** kök sarmalayıcısız bir belgede, nesne bloğundan sonra gelen satır içi liste çözücüde kaybolur. İstem kök sarmalayıcıyı (`root{...}:`) açıkça ister; puanlayıcı bu durumu "sessiz düşme" notuyla işaretler, böylece sayılabilir ve raporlanabilir.
- **TED:** `ted_acc = max(0, 1 − TED / altın ağacın düğüm sayısı)`. Nesne anahtar sırası önemsiz, dizi sırası önemli.
- **GCS** = 0,2 × valid_strict + 0,8 × field_f1 (birincil). **gcs_lenient** = 0,2 × valid_lenient + 0,8 × field_f1_lenient. **gcs_key** ve **gcs_key_lenient** aynı formüller, `key_score` ile.
- **YAML/TOML** yerel tarihleri ISO metne çevrilir (`type_exact=0`). `yaml_flow` bayrağı tutulur.

Bana ait, plan metninde açık olmayan tanımlar (protokol metniyle karşılaştırılmalı):
- `key_score`: şema yolları kümesi üzerinden F1 (liste öğeleri `[]` ile birleştirilir). Planda yalnızca "ayrıca" yazıyor.
- Metin normalizasyonu: Unicode NFC, kenar boşluğu silinir, iç boşluklar tek boşluğa iner, büyük/küçük harf korunur. Danışmanın normalizasyon metni elimde yok.
- Sarmalayıcı soyma: tek anahtarlı kök (t1'de liste, t2/t3'te şemada olmayan anahtar) soyulur ve `wrapper_mismatch=1` olur (TOML t1 için beklenen `person` hariç).
- `gcs_key` içinde `key_score` da valid ise sayılır (field_f1 ile aynı kapı).

## E/p ve p = 0 kuralları (danışman, 28 Ekim eki)

`scripts/ep.py` model × format hücresi için şunları üretir: p, E_first, E_prefill, E_decode (ana sütunlar) ve türetilmiş E/p (**analitik kestirim** etiketli).
- p, 15 bağımsız girdiden (3 görev × 5 girdi) hesaplanır; üç tekrar T=0'da aynı çıktıyı verdiği için bağımsız deneme sayılmaz (n = 15, 45 değil).
- p > 0 ise E/p, p için Wilson %95 aralığı ve ondan türeyen E/p aralığıyla raporlanır.
- p = 0 ise E/p yerine "—" ve dipnot: "n denemede sıfır başarı; üçler kuralıyla p < 3/n, dolayısıyla başarı başına maliyet > n·E/3." Yumuşatma (Laplace) yoktur.

Varsayımlar (protokol metniyle doğrulanmalı): E_first = ilk (tek) denemenin toplam enerjisi (E_prefill + E_decode); başarı = `valid_strict = 1` ve `field_f1 = 1`; bir girdinin başarısı üç tekrarın çoğunluğuyla belirlenir (tekrarlar farklıysa `tutarsiz_girdi` raporlanır).

Not: `tomlkit`, altın TOML dosyalarını üreten kütüphanedir; doğrulamada Python'un yerleşik `tomllib` modülü kullanılır.

## Bilinen sınırlar

- Plandaki dizin ağacı (`varliklar/`, `skorlama/`, `testler/`) yerine bu pakette düz bir düzen var (`girdiler/`, `altin/`, `semalar/`, `scripts/`); Blok 6'da planın ağacına taşınacak. Testler `pytest` yerine betik olarak yazıldı.
- `NORMALIZASYON.md`, `SOZLESME.md`, `fields.json`, ayrıntılı bozuk-örnek ve TONL/TOON mutasyon testleri (P4.2–P4.8) henüz yok.
- TED için plan APTED diyor, burada `zss` kullanıldı (ikisi de aynı kesin ağaç düzenleme mesafesini verir).
- Doğrulayıcının bağımsız girdi çıkarımı (katman 4) bu 15 girdinin cümle kalıplarına göre yazıldı; yeni girdi eklenirse çıkarıcılar güncellenmeli.
- Puanlayıcı gerçek model çıktılarıyla henüz denenmedi (pilotta denenecek).
- TONL aracı yalnızca çalışma klasörünün altındaki dosyaları kabul ediyor; betikler geçici dosyaları `_gecici/` altına yazıp siler.
