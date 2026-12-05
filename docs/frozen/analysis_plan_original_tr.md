# Analiz planı (tam koşu öncesi donduruldu)

Bu plan tam koşu verisi görülmeden, koşu sürerken (6 Aralık 2026) yazıldı ve SHA-256 özeti `SAPMALAR.md`'ye kaydedildi. Veriyi gördükten sonra yapılan her değişiklik "plan sonrası" diye işaretlenip gerekçesiyle `SAPMALAR.md`'ye yazılır; bu plandaki analizler yine raporlanır.

## 1. Veri

- Kaynak: `kosular/tam/kayitlar.jsonl` (enerji, token, zaman), `puanlar.csv` (puanlar), `kosu_json/` (koşu başına tam kayıt).
- Her koşunun **son `tamam` denemesi** kullanılır. Önceki denemeler (GPU frekansı düşük, ekran, hata) analize girmez, sayıları raporlanır.
- Plan dışı koşu yok; eksik koşu varsa sayısı ve hangi hücreler olduğu raporlanır, eksik hücre doldurulmaz (imputation yok).
- Gruplar (önceden tanımlı):
  - **Düşünmeyen:** m02, m03, m04, m05, m06, m07, m08 (7 yapılandırma).
  - **Düşünen:** m09, m10, m11, m12 (4 yapılandırma).
  - **m01 (Llama-3.2-1B):** ayrı raporlanır, grup ortalamalarına girmez (pilotta geçerlilik %6; çıktıların çoğu formatın dışında).
- Bütün tablolar her grup için ayrı verilir; iki grup birleştirilmez (pilotta format etkisi gruplar arasında ters yönde).

## 2. Birincil sonuç: format başına enerji

- **Ölçüt:** `E_first_net_mwh` = prefill + decode penceresi enerjisi, blok başı boşta tabanı bileşen bazında çıkarılmış (mWh).
- **Hücre:** (yapılandırma, girdi, format). Önce 3 tekrarın ortalaması alınır (sıcaklık 0'da tekrarlar yalnız ölçüm gürültüsünü taşır).
- **Eşleşik oran:** her (yapılandırma, girdi) için `log(E_format / E_json)`. Format etkisi bu log oranların ortalamasının üssü (geometrik ortalama oran) olarak raporlanır.
- **Güven aralığı:** yapılandırma ve girdi üzerinden çapraz küme bootstrap (her yinelemede yapılandırmalar ve girdiler ayrı ayrı yerine koyarak çekilir), 10 000 yineleme, tohum 20261203, %95 yüzdelik aralığı.
- **Test:** her format için (yapılandırma, girdi) düzeyindeki log oranlarda Wilcoxon işaretli sıra testi; 5 format × grup içinde Holm düzeltmesi. (Önceki çalışmalarla karşılaştırılabilirlik için.)
- Bütün koşular dahil (geçerli ve geçersiz): enerji çıktının geçerliliğinden bağımsız olarak harcanır.

## 3. İkincil enerji sonuçları

- Bileşenler: prefill, decode, düşünme, cevap (`*_net_mwh`) için aynı eşleşik oran ve aralık.
- Toplam pencere (`toplam_net_mwh`, istek gönderiminden akışın sonuna).
- Token başına decode enerjisi (`decode_net_mwh / total_output_tokens`) format ve grup başına.
- Token ile enerji ilişkisi: düşünmeyen grupta `log(E oranı) ~ log(çıktı token oranı)` doğrusal regresyonu (eğim, R²).
- Model yükleme enerjisi ve süresi yalnız tanımlayıcı olarak verilir; ana analize girmez.

## 4. Doğruluk

- **Birincil:** `valid_strict` oranı, format ve grup başına; Wilson %95 aralığı (`paket/scripts/ep.py`).
- **İkincil:** `valid_lenient`, `sayi_duzeltilmis_gecerli`, ortalama `field_f1`, ortalama `gcs` (önceki çalışmayla karşılaştırma için).
- **Hata türleri** (her geçersiz çıktı tek türe, bu sırayla): yalnız eleman sayısı hatası (`sayi_duzeltilmis_gecerli` = 1), ilk satır kayması (`ilk_satir_kaymasi` = 1), kesilme (`kesildi` = 1), kod çiti hatası (`fence_error` = 1), kalan sözdizimi/şema hatası. Model × format tablosu.
- Tekrarlar arasında çıktı özdeşliği (`cevap_md5`): her hücrede 3 tekrarın aynı olma oranı.

## 5. Birleşik ölçüt: E/p

- **Başarı** = `valid_strict` = 1 ve `field_f1` = 1.
- **E/p** = Σ E_first / Σ başarı, format ve grup başına; JSON'a oranı. Aralık: §2'deki çapraz küme bootstrap.
- Başarı 0 olan hücrede E/p tanımsızdır; `ep.py`'deki p = 0 kuralı uygulanır ve ayrıca raporlanır.
- Yorum sınırı: E/p, iş yükü genelinde bir başarılı çıktının ortalama maliyetidir. Sıcaklık 0'da yeniden deneme aynı çıktıyı verdiği için "tekrar denenirse beklenen enerji" diye yorumlanmaz.
- Enerji–geçerlilik grafiği: x = enerji oranı (JSON = 1), y = `valid_strict`, grup başına bir panel.

## 6. Duyarlılık analizleri (önceden tanımlı)

Birincil enerji sonucu (§2) şu alt kümelerle yeniden hesaplanır; hepsi raporlanır:

1. Yalnız başarılı çıktılar: format ve JSON'un ikisi de başarılı olan (yapılandırma, girdi, tekrar) üçlüleri.
2. Kesilen koşular (`kesildi` = 1) çıkarılarak.
3. Ekran paylaşımı durumu koşu sırasında değişen koşular (`ekran_degisti` = 1) çıkarılarak.
4. `gpu_dusuk` = 1 ya da `termal_bayrak` = 1 olan koşular çıkarılarak.
5. Geometrik ortalama yerine ortanca oran.
6. Tekrar ortalaması yerine her tekrar ayrı (hücre başına 3 gözlem).

## 7. Düşünmenin etkisi

- Aynı model dosyası iki kolda: m04 ↔ m09 (Qwen3-4B), m07 ↔ m10 (Qwen3-8B). (Girdi, format, tekrar) eşleşik enerji oranı ve geçerlilik farkı.
- Düşünen grupta düşünme tokeninin format başına JSON'a oranı.

## 8. Ölçüm kalitesi (raporlanır, dışlama ölçütü değil)

GPU decode frekansı dağılımı, `gpu_dusuk` ile yeniden yapılan deneme sayısı, boşta tabanlar (blok başı/sonu), örnek kapsaması ve A/B birim oranı, soğuma süresi ve eşiğe pay, termal durum, atlanan blok ve tekrar edilen koşu sayıları.

## 9. Doğrulama (analizden önce)

1. Arşiv: `BUTUNLUK.sha256` ile bütün dosyalar (`shasum -a 256 -c`).
2. Sayım: 3240 koşu, her hücrede 3 tekrar; eksikler listelenir.
3. Puanlama: puanlayıcı öz denetimi (90/90), ardından 3240 çıktının temiz ortamda yeniden puanlanması; Mac'te üretilmiş `puanlar.csv` varsa satır satır karşılaştırma (fark 0 olmalı).
4. Enerji: tohum 20261203 ile seçilen 3 bloğun bütün koşuları ham powermetrics kayıtlarından `enerji.py` ile yeniden hesaplanır; kayıtlı değerle fark ≤ %0,1 olmalı.
5. Plan uyumu: her kaydın istem SHA-256'sı donmuş listeyle, oturum kaydındaki betik SHA-256'ları depodaki dosyalarla aynı olmalı.
