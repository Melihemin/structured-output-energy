# Analysis plan (frozen before the full run's data was seen)

This plan was written while the full run was in progress (6 December 2026), before any of its data had been seen. It was frozen in Turkish; the original is kept unchanged as `docs/frozen/analysis_plan_original_tr.md`, and its SHA-256 is recorded in `DEVIATIONS.md`. This file is an English translation with no change in content. Any change made after seeing the data is marked "post-plan" and recorded with its reason in `DEVIATIONS.md`; the analyses in this plan are still reported.

## 1. Data

- Sources: `kosular/tam/kayitlar.jsonl` (energy, tokens, timing), `puanlar.csv` (scores), `kosu_json/` (full per-run records).
- For each run, the **last `tamam` (completed) attempt** is used. Earlier attempts (low GPU frequency, screen sharing, errors) are not analysed; their counts are reported.
- There are no runs outside the plan. If runs are missing, their number and cells are reported; missing cells are not imputed.
- Groups (defined in advance):
  - **Non-thinking:** m02, m03, m04, m05, m06, m07, m08 (7 configurations).
  - **Thinking:** m09, m10, m11, m12 (4 configurations).
  - **m01 (Llama-3.2-1B):** reported separately and excluded from group averages (pilot validity was 6%; most outputs did not follow the format).
- Every table is given separately for each group; the two groups are never pooled (in the pilot the format effect went in opposite directions in the two groups).

## 2. Primary outcome: energy per format

- **Measure:** `E_first_net_mwh` = energy of the prefill + decode window, with the block's idle baseline subtracted per component (mWh).
- **Cell:** (configuration, input, format). The 3 repeats are averaged first (at temperature 0 repeats carry only measurement noise).
- **Paired ratio:** for each (configuration, input), `log(E_format / E_json)`. The format effect is reported as the exponential of the mean log ratio (geometric mean ratio).
- **Interval:** crossed cluster bootstrap over configurations and inputs (in each iteration configurations and inputs are resampled with replacement independently), 10 000 iterations, seed 20261203, 95% percentile interval.
- **Test:** Wilcoxon signed-rank test on the per-(configuration, input) log ratios for each format; Holm correction across the 5 formats within each group (for comparability with earlier work).
- All runs are included, valid or not: the energy is spent regardless of whether the output is valid.

## 3. Secondary energy outcomes

- Components: prefill, decode, reasoning, answer (`*_net_mwh`), with the same paired ratio and interval.
- Total window (`toplam_net_mwh`, from sending the request to the end of the stream).
- Decode energy per output token (`decode_net_mwh / total_output_tokens`) per format and group.
- Relationship between tokens and energy: in the non-thinking group, linear regression of `log(energy ratio)` on `log(output token ratio)` (slope, R²).
- Model load energy and time are reported descriptively only and are not part of the main analysis.

## 4. Correctness

- **Primary:** `valid_strict` rate per format and group, with a 95% Wilson interval (`paket/scripts/ep.py`).
- **Secondary:** `valid_lenient`, `sayi_duzeltilmis_gecerli` (valid after correcting TOON/TONL length headers), mean `field_f1`, mean `gcs` (for comparison with earlier work).
- **Error types** (each invalid output assigned to one type, in this order): length-header error only (`sayi_duzeltilmis_gecerli` = 1), first-line indentation shift (`ilk_satir_kaymasi` = 1), truncation (`kesildi` = 1), code-fence error (`fence_error` = 1), remaining syntax/schema errors. Model × format table.
- Output identity across repeats (`cevap_md5`): share of cells whose 3 repeats are identical.

## 5. Combined measure: E/p

- **Success** = `valid_strict` = 1 and `field_f1` = 1.
- **E/p** = Σ E_first / Σ successes, per format and group; ratio to JSON. Interval: crossed cluster bootstrap as in §2.
- E/p is undefined where there are no successes; the p = 0 rule in `ep.py` is applied and reported separately.
- Interpretation limit: E/p is the average cost of one successful output across the workload. Because a retry at temperature 0 returns the same output, it is not interpreted as "expected energy if retried".
- Energy–validity plot: x = energy ratio (JSON = 1), y = `valid_strict`, one panel per group.

## 6. Sensitivity analyses (defined in advance)

The primary energy outcome (§2) is recomputed on the following subsets; all are reported:

1. Successful outputs only: (configuration, input, repeat) triples in which both the format and JSON succeeded.
2. Excluding truncated runs (`kesildi` = 1).
3. Excluding runs whose screen-sharing state changed during the run (`ekran_degisti` = 1).
4. Excluding runs with `gpu_dusuk` = 1 (low GPU frequency) or `termal_bayrak` = 1 (thermal flag).
5. Median ratio instead of geometric mean.
6. Each repeat kept separately instead of averaging repeats (3 observations per cell).

## 7. Effect of thinking

- The same checkpoint run in both modes: m04 ↔ m09 (Qwen3-4B), m07 ↔ m10 (Qwen3-8B). Paired energy ratio over (input, format, repeat) and difference in validity.
- In the thinking group, reasoning tokens per format relative to JSON.

## 8. Measurement quality (reported, not used as exclusion criteria)

Distribution of decode GPU frequency, number of attempts repeated because of `gpu_dusuk`, idle baselines (block start/end), sample coverage and A/B unit ratio, cooldown time and margin below the threshold, thermal state, numbers of skipped blocks and repeated runs.

## 9. Verification (before analysis)

1. Archive: all files checked against `BUTUNLUK.sha256` (`shasum -a 256 -c`).
2. Counts: 3240 runs, 3 repeats per cell; missing runs listed.
3. Scoring: scorer self-check (90/90), then all 3240 outputs re-scored in a clean environment; if a `puanlar.csv` was produced on the Mac, it is compared row by row (difference must be 0).
4. Energy: all runs of 3 blocks chosen with seed 20261203 are recomputed from the raw powermetrics logs with `enerji.py`; the difference from the recorded value must be ≤ 0.1%.
5. Plan conformance: each record's prompt SHA-256 must match the frozen list, and the script SHA-256s in the session records must match the files in the repository.
