# Glossary of Turkish identifiers

Source code, file names, console messages and output columns are in Turkish and are kept exactly as they were during measurement (so that the script hashes recorded in the session logs match this repository). This glossary gives the English meaning of every name a reader is likely to meet.

## Files and folders

| Turkish | English |
|---|---|
| `tam_kosu.sh` | full-run script |
| `kosu.py` | run script |
| `enerji.py` | energy (window computation) |
| `enerji_dogrula.py` | energy verification (powermetrics parsing, unit checks) |
| `oturum_kapisi.py` | session gate |
| `ayar_kilidi.py` | settings lock |
| `sablon_ayar.py` | template setting (Qwen3 thinking mode) |
| `plan_uret.py` | plan generator |
| `plan_tam.json`, `plan_pilot.json`, `plan_pilot2.json` | full plan, pilot plan, second pilot plan |
| `puanla.py` | score |
| `kosu_json.py` | per-run JSON export |
| `kosu_sonrasi.py` | post-run processing |
| `paralel_testi.py` | parallel-slot test |
| `yukleme_sonrasi_test.py` | post-load test |
| `KURULUM.sha256` | installation hash list |
| `BUTUNLUK.sha256` | integrity hash list (written after the run) |
| `paket/` | package (inputs, gold answers, prompts, scorer) |
| `paket/girdiler/` | inputs |
| `paket/altin/` | gold answers |
| `paket/semalar/` | schemas |
| `paket/istemler/` | prompts; `hazir/` ready-to-send, `sablonlar/` templates, `ornekler/` examples |
| `paket/istemler/DONDURMA.json` | prompt freeze record |
| `paket/scripts/skorla.py` | scorer |
| `paket/scripts/dogrula.py`, `kanit_testi.py`, `mutasyon_testi.py` | validator, proof test, mutation test |
| `paket/scripts/ep.py` | E/p (energy per success) and Wilson interval |
| `kosular/<plan>/` | runs (output folder) |
| `kayitlar.jsonl` | records (one line per attempt) |
| `bloklar.jsonl` | blocks |
| `oturumlar.jsonl` | sessions |
| `ham/` | raw outputs (`.cevap.txt` answer, `.dusunme.txt` reasoning, `.olaylar.jsonl` stream events, `.sonuc.json` server response) |
| `pm/` | powermetrics logs |
| `puanlar.csv` | scores |
| `inceleme.md` | review (invalid outputs) |
| `arsiv/` | archive (`*_tam.zip` full, `*_hafif.zip` light) |
| `oturum_gecmisi.json` | session history (gate baseline) |
| `ayar_kilidi_kayit.json` | settings-lock record |

## Command line

| Turkish | English |
|---|---|
| `kos` | run |
| `kontrol` | check (model families and warm-up) |
| `token` | measure prompt token counts |
| `--plan`, `--klasor` | plan file, output folder |
| `--sinir N` | limit (at most N runs this session) |
| `--enerjisiz` | without energy measurement (testing only) |
| `--bosta-sn` | idle measurement duration (s) |
| `--bosta-ust-mw` | idle upper limit (mW) |
| `--soguma-min`, `--soguma-esik`, `--soguma-pay-mw` | cooldown minimum (s), threshold factor, absolute margin (mW) |
| `--gpu-ref-mhz`, `--gpu-esik-oran` | GPU reference frequency, threshold ratio |
| `--ekran-paylasimi {gerekli,yasak,serbest}` | screen sharing {required, forbidden, free (does not stop the run)} |
| `--yerlesme-sn`, `--ekran-azami-bekleme-sn` | settle time after screen sharing ends, maximum wait |
| `--kapi-saat`, `--kapi-yok` | gate validity (hours), skip gate (testing only) |
| `--ayar-denetimi-yok`, `--on-denetim-yok` | skip settings check, skip preflight (testing only) |
| `--sablon-kok` | template root folder |
| `--istek-zaman-asimi` | request timeout |
| `--sonrasi-yok` | do not run post-run processing |
| `ayar_kilidi.py --denetle` | verify |
| `kosu_sonrasi.py --oz-denetim` | scorer self-check only |
| `kosu_json.py --puansiz` | without scores |

## Record and CSV fields

| Turkish | English |
|---|---|
| `kosu_id` | run ID (`<config>-r<repeat>-<input>-<format>`) |
| `deneme` | attempt number |
| `durum` | status: `tamam` completed, `hata` error, `koruma` guard triggered |
| `hata`, `uyarilar`, `notlar` | error, warnings, notes |
| `config`, `model` | configuration ID, LM Studio model key |
| `dusunme` | thinking (`on`, `off`, `na` = not applicable) |
| `sablon` | chat template state (`acik` thinking on, `kapali` thinking off) |
| `tekrar` | repeat |
| `istem`, `gorev` | prompt/input ID (`t1_1` … `t3_5`), task (`t1`–`t3`) |
| `blok`, `blok_kimligi`, `oturum` | block, block ID, session |
| `kesildi` | truncated (hit the output-token cap) |
| `cevap_bos`, `cevap_md5` | empty answer, answer MD5 |
| `soguma_sn`, `soguma_son_mw`, `soguma_esigi_mw`, `soguma_izi_5sn_mw` | cooldown time, last-5-s power, threshold, 5-s trace |
| `termal_bayrak`, `termal` | thermal flag, thermal states seen |
| `gpu_dusuk`, `gpu_mhz_decode`, `pre_gpu_sn` | low GPU frequency flag, mean decode GPU frequency, GPU-active time before prefill |
| `ekran_paylasimi`, `ekran_paylasimi_bas`, `ekran_degisti`, `ekran_belirsiz` | screen sharing at end / at start of run, changed during run, state uncertain |
| `enerji` | energy windows: `toplam` total, `prefill`, `decode`, `dusunme` reasoning, `cevap` answer |
| `brut_mwh`, `net_mwh` | gross energy, net energy (idle baseline subtracted) |
| `kapsama`, `oran_A_B` | sample coverage, ratio of two independent energy sums (unit check) |
| `ortalama_w` | mean power (W) |
| `yukleme_enerjisi`, `model_load_s` | model load energy, model load time |
| `bosta_bas`, `bosta_son`, `birlesik_mw` | idle at block start / end, combined power (mW) |
| `isinma` | warm-up run |
| `sayim_hatasi` | count error (TOON/TONL length header does not match rows) |
| `sayi_duzeltilmis_gecerli` | valid after correcting length headers (diagnostic) |
| `ilk_satir_kaymasi` | first-line indentation shift (diagnostic) |
| `basari` | success (`valid_strict` = 1 and `field_f1` = 1) |
| `degerlendirme` | evaluation (scores in the per-run JSON) |
| `girdi`, `cikti`, `metin` | input, output, text |
| `onceki_denemeler` | earlier attempts |
| `kosu_py_surum`, `betik_sha256` | run-script version, script SHA-256s |
| `kapi` | gate |

## Common console words

| Turkish | English |
|---|---|
| `bosta olcum` | idle measurement |
| `isinma kosusu (sayilmaz)` | warm-up run (not counted) |
| `BLOK ATLANDI` | block skipped |
| `OTURUM DURDU` | session stopped |
| `OTURUM BASLAYABILIR` | session may start (gate passed) |
| `DURDU` | stopped |
| `GECTI`, `GECMEDI` | passed, failed |
| `Ozet` | summary |
| `UYARI`, `HATA` | warning, error |
