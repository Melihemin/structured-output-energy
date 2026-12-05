# Pilot 2 metrics (rehearsal of the full-run analysis)

Pilot 2: 5 December 2026, 15:05–18:05, screen sharing off, unattended. 12 configurations, 186 runs, each run once. Only 1 input per task (`t1_1`, `t2_1`, `t3_1`); m04, m09 and m11 did not run every task (they had run in Pilot 1). **These results are not part of the paper;** the purpose is to see in advance which tables the full-run data will produce and how reliable the numbers will be.

Definitions: **E** = run energy (prefill + decode, net of idle power, mWh). **Ratio** = format energy / JSON energy for the same model and input; averages across cells are geometric means. **Success** = `valid_strict` = 1 and `field_f1` = 1. **E/p** = energy spent per successful output (the energy of failed runs is included). **Thinking** = m09, m10, m11, m12; **non-thinking** = the rest. Unless stated otherwise, Llama-3.2-1B (m01) is excluded from non-thinking averages.

## 1. Summary

- All 186 runs completed on the first attempt; no technical errors. Valid (`valid_strict`) outputs: 151; successful (valid with all fields correct): 150.
- Energy order in non-thinking models (JSON = 1): TOON 0.68, TONL 0.77, YAML 0.78, TOML 0.85, JSON 1.00, XML 1.23.
- The order changes in thinking models: TOON 0.92, JSON 1.00, YAML 1.05, TONL 1.26, XML 1.38, TOML 1.43. Compact formats lengthen the reasoning.
- The cheapest format (TOON) is the least valid; YAML is both cheap and fully valid. Most TOON/TONL failures are length-header errors.
- Measurement quality: GPU frequency 1577–1578 MHz in all 186 runs, coverage 1.00, thermal state always Nominal, idle baseline 134–155 mW.

## 2. Energy per format

### Non-thinking models (m02–m08, 20 runs per format)

| Format | E ratio (JSON=1) | Ratio range | Median E (mWh) | Median prefill (mWh) | Median decode (mWh) | Prefill share | Mean input tokens | Mean output tokens | Mean reasoning tokens |
|---|---|---|---|---|---|---|---|---|---|
| JSON | 1.00 | 1.00–1.00 | 22.2 | 10.0 | 12.9 | 45% | 537 | 167 | 0 |
| YAML | 0.78 | 0.69–0.82 | 17.3 | 9.6 | 8.6 | 52% | 493 | 118 | 0 |
| TOML | 0.85 | 0.80–0.89 | 19.0 | 10.1 | 10.0 | 50% | 529 | 128 | 0 |
| XML | 1.23 | 1.20–1.28 | 27.4 | 10.7 | 17.5 | 38% | 594 | 220 | 0 |
| TONL | 0.77 | 0.66–0.88 | 18.2 | 10.7 | 7.4 | 57% | 522 | 103 | 0 |
| TOON | 0.68 | 0.58–0.74 | 15.3 | 9.7 | 6.1 | 60% | 487 | 84 | 0 |

### Thinking models (m09–m12, 8 runs per format)

| Format | E ratio (JSON=1) | Ratio range | Median E (mWh) | Median prefill (mWh) | Median decode (mWh) | Prefill share | Mean input tokens | Mean output tokens | Mean reasoning tokens |
|---|---|---|---|---|---|---|---|---|---|
| JSON | 1.00 | 1.00–1.00 | 102.2 | 14.8 | 87.4 | 15% | 500 | 612 | 454 |
| YAML | 1.05 | 0.78–1.74 | 112.6 | 14.1 | 94.1 | 14% | 459 | 669 | 555 |
| TOML | 1.43 | 0.89–4.42 | 129.9 | 14.9 | 115.0 | 12% | 495 | 1181 | 1060 |
| XML | 1.38 | 1.08–2.37 | 145.3 | 16.2 | 124.4 | 12% | 552 | 885 | 678 |
| TONL | 1.26 | 0.91–1.94 | 119.0 | 14.8 | 103.0 | 13% | 492 | 863 | 758 |
| TOON | 0.92 | 0.80–1.25 | 96.0 | 14.2 | 77.7 | 16% | 457 | 588 | 503 |

### Llama-3.2-1B (m01, 3 runs per format)

| Format | E ratio (JSON=1) | Ratio range | Median E (mWh) | Median prefill (mWh) | Median decode (mWh) | Prefill share | Mean input tokens | Mean output tokens | Mean reasoning tokens |
|---|---|---|---|---|---|---|---|---|---|
| JSON | 1.00 | 1.00–1.00 | 4.6 | 1.3 | 3.3 | 31% | 516 | 179 | 0 |
| YAML | 0.92 | 0.60–1.61 | 5.7 | 1.2 | 4.2 | 35% | 475 | 168 | 0 |
| TOML | 3.03 | 0.84–12.92 | 11.7 | 1.4 | 10.3 | 12% | 510 | 1559 | 0 |
| XML | 3.74 | 1.92–13.10 | 9.6 | 1.4 | 8.1 | 15% | 576 | 1584 | 0 |
| TONL | 2.35 | 0.87–12.88 | 4.1 | 1.4 | 2.7 | 32% | 502 | 1455 | 0 |
| TOON | 0.77 | 0.52–0.95 | 4.1 | 1.3 | 2.1 | 39% | 467 | 121 | 0 |

**Components relative to JSON (non-thinking models):**

| Format | Prefill ratio | Decode ratio | Input token ratio | Answer token ratio |
|---|---|---|---|---|
| JSON | 1.00 | 1.00 | 1.00 | 1.00 |
| YAML | 0.91 | 0.68 | 0.92 | 0.68 |
| TOML | 0.98 | 0.76 | 1.00 | 0.76 |
| XML | 1.07 | 1.36 | 1.10 | 1.32 |
| TONL | 1.00 | 0.60 | 0.99 | 0.63 |
| TOON | 0.92 | 0.49 | 0.93 | 0.51 |

Reading: in non-thinking models the format effect comes mostly from decode (the length of the generated answer); the prefill difference comes from the length of the format example in the prompt.

**Split of energy between reasoning and answer in thinking models:**

| Format | Median reasoning energy (mWh) | Median answer energy (mWh) | Reasoning share | Reasoning token ratio (JSON=1) |
|---|---|---|---|---|
| JSON | 57.8 | 18.2 | 77% | 1.00 |
| YAML | 65.3 | 12.2 | 84% | 1.20 |
| TOML | 95.8 | 13.8 | 85% | 1.63 |
| XML | 78.3 | 25.0 | 77% | 1.42 |
| TONL | 89.8 | 11.6 | 88% | 1.54 |
| TOON | 64.5 | 9.5 | 85% | 1.07 |

## 3. Success and E/p per format

### All configurations (186 runs)

| Format | n | Strict valid | Lenient valid | Valid after count fix | Mean field_f1 | Successful | E/p (mWh) | E/p ratio (JSON=1) |
|---|---|---|---|---|---|---|---|---|
| JSON | 31 | 90% | 90% | 90% | 0.903 | 28 | 52.0 | 1.00 |
| YAML | 31 | 90% | 94% | 90% | 0.903 | 28 | 50.1 | 0.96 |
| TOML | 31 | 81% | 81% | 81% | 0.805 | 24 | 80.2 | 1.54 |
| XML | 31 | 90% | 90% | 90% | 0.903 | 28 | 72.8 | 1.40 |
| TONL | 31 | 74% | 74% | 90% | 0.742 | 23 | 72.0 | 1.39 |
| TOON | 31 | 61% | 61% | 81% | 0.613 | 19 | 62.6 | 1.21 |

### Non-thinking, excluding m01

| Format | n | Strict valid | Lenient valid | Valid after count fix | Mean field_f1 | Successful | E/p (mWh) | E/p ratio (JSON=1) |
|---|---|---|---|---|---|---|---|---|
| JSON | 20 | 95% | 95% | 95% | 0.950 | 19 | 32.0 | 1.00 |
| YAML | 20 | 100% | 100% | 100% | 1.000 | 20 | 23.9 | 0.75 |
| TOML | 20 | 85% | 85% | 85% | 0.850 | 17 | 30.3 | 0.94 |
| XML | 20 | 100% | 100% | 100% | 1.000 | 20 | 37.5 | 1.17 |
| TONL | 20 | 75% | 75% | 100% | 0.750 | 15 | 30.5 | 0.95 |
| TOON | 20 | 55% | 55% | 85% | 0.550 | 11 | 36.4 | 1.14 |

### Thinking

| Format | n | Strict valid | Lenient valid | Valid after count fix | Mean field_f1 | Successful | E/p (mWh) | E/p ratio (JSON=1) |
|---|---|---|---|---|---|---|---|---|
| JSON | 8 | 100% | 100% | 100% | 1.000 | 8 | 103.8 | 1.00 |
| YAML | 8 | 100% | 100% | 100% | 1.000 | 8 | 113.5 | 1.09 |
| TOML | 8 | 100% | 100% | 100% | 0.995 | 7 | 184.9 | 1.78 |
| XML | 8 | 100% | 100% | 100% | 1.000 | 8 | 146.1 | 1.41 |
| TONL | 8 | 100% | 100% | 100% | 1.000 | 8 | 136.0 | 1.31 |
| TOON | 8 | 100% | 100% | 100% | 1.000 | 8 | 97.2 | 0.94 |

Note: E/p divides total energy by total successes; the large energy of thinking models dominates the "all configurations" table. Groups should be reported separately in the paper.

## 4. Model size, family and thinking

| Config | Model | Parameters (B) | Thinking | n | Strict valid | Successful | Median E (mWh) | E/p (mWh) | Mean speed (tok/s) | Median load (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| m01 | llama-3.2-1b-instruct | 1 | na | 18 | 6% | 1 | 5.1 | 389.1 | 121.0 | 2.2 |
| m02 | qwen2.5-3b-instruct | 3 | na | 18 | 78% | 14 | 9.5 | 16.1 | 52.4 | 2.1 |
| m03 | llama-3.2-3b-instruct | 3 | na | 18 | 78% | 14 | 9.0 | 14.5 | 50.2 | 2.3 |
| m04 | qwen3-4b | 4 | off | 12 | 75% | 9 | 10.1 | 14.4 | 39.9 | 2.3 |
| m05 | mistral-7b-instruct-v0.3 | 7 | na | 18 | 89% | 16 | 25.6 | 37.3 | 23.9 | 2.1 |
| m06 | meta-llama-3.1-8b-instruct | 8 | na | 18 | 83% | 15 | 21.1 | 32.2 | 22.8 | 2.3 |
| m07 | qwen3-8b | 8 | off | 18 | 89% | 16 | 22.1 | 33.2 | 22.3 | 2.4 |
| m08 | qwen2.5-14b-instruct | 14 | na | 18 | 100% | 18 | 43.7 | 57.7 | 12.4 | 3.8 |
| m09 | qwen3-4b | 4 | on | 6 | 100% | 6 | 75.2 | 110.1 | 37.9 | 2.4 |
| m10 | qwen3-8b | 8 | on | 18 | 100% | 17 | 126.3 | 149.6 | 21.8 | 2.5 |
| m11 | deepseek-r1-distill-qwen-7b | 7 | on | 6 | 100% | 6 | 55.3 | 56.8 | 24.0 | 2.5 |
| m12 | deepseek-r1-distill-qwen-14b | 14 | on | 18 | 100% | 18 | 133.8 | 140.1 | 12.3 | 4.2 |

**Thinking on/off, same checkpoint (Qwen3):**

| Comparison | Paired runs | Off: valid | On: valid | Off: median E | On: median E | E ratio (on/off, geo) |
|---|---|---|---|---|---|---|
| Qwen3-8B (m07 → m10) | 18 | 89% | 100% | 22.1 | 126.3 | 4.98 |
| Qwen3-4B (m04 → m09) | 6 | 83% | 100% | 9.9 | 75.2 | 8.90 |

Reading: turning thinking on brings validity to 100% but multiplies energy several times. The Qwen3-4B comparison covers only `t2_1` (6 runs).

## 5. Effect of task

| Task | n | Strict valid | JSON valid | YAML valid | TOML valid | XML valid | TONL valid | TOON valid | Non-thinking: TOON ratio | Non-thinking: XML ratio |
|---|---|---|---|---|---|---|---|---|---|---|
| t1 | 60 | 73% | 90% | 90% | 80% | 90% | 50% | 40% | 0.71 | 1.23 |
| t2 | 72 | 86% | 92% | 92% | 83% | 92% | 83% | 75% | 0.70 | 1.23 |
| t3 | 54 | 83% | 89% | 89% | 78% | 89% | 89% | 67% | 0.61 | 1.24 |

Reading: TOON/TONL validity is lowest in task 1 (length-header errors). Energy ratios are similar across tasks.

## 6. Repeatability

Each run was done once in Pilot 2; repeat data comes from two sources.

**Night session ↔ Pilot 2 (same run ID, screen sharing on ↔ off):** 90 matched runs; output identical in 90/90 (md5).
In the 85 pairs with normal GPU frequency, E difference (Pilot 2 / night − 1): median +0.5%, range -2.5%…+1.5%, median absolute difference 0.5%.
5 night runs with dropped GPU frequency (1366 MHz, 1256 MHz, 1050 MHz, 1510 MHz, 1241 MHz): difference +18%, +26%, +53%, +3%, +20%.

**Pilot 1 ↔ Pilot 2 (m04 × `t1_1` × 6 formats, screen sharing on ↔ off):**

| Format | Pilot 1 E | Pilot 2 E | Difference | Same validity |
|---|---|---|---|---|
| JSON | 12.6 | 12.6 | -0.3% | yes |
| YAML | 10.1 | 10.3 | +1.8% | yes |
| TOML | 11.0 | 11.0 | -0.0% | yes |
| XML | 15.1 | 15.3 | +1.1% | yes |
| TONL | 9.6 | 9.7 | +1.3% | yes |
| TOON | 8.7 | 8.7 | +0.1% | yes |

Reading: when the same run is repeated, energy stays within ±3%; differences between formats (15–30%) are far larger.

## 7. Tokens and energy

| Group | Format | Decode energy per output token (mWh/token, median) | Ratio (JSON=1) |
|---|---|---|---|
| Non-thinking | JSON | 0.105 | 1.00 |
| Non-thinking | YAML | 0.105 | 0.99 |
| Non-thinking | TOML | 0.105 | 0.99 |
| Non-thinking | XML | 0.110 | 1.03 |
| Non-thinking | TONL | 0.098 | 0.95 |
| Non-thinking | TOON | 0.098 | 0.96 |
| Thinking | JSON | 0.125 | 1.00 |
| Thinking | YAML | 0.126 | 1.00 |
| Thinking | TOML | 0.129 | 1.03 |
| Thinking | XML | 0.128 | 1.02 |
| Thinking | TONL | 0.128 | 1.00 |
| Thinking | TOON | 0.126 | 1.00 |

Non-thinking models (within the same model and input), log(E ratio) ~ log(output token ratio): slope 0.64, R² 0.96. Most of the energy difference between formats is explained by the number of generated tokens; the rest comes from prefill (input length) and differences in cost per token.

## 8. Error types

Invalid outputs: 35 / 186. By main type; each output is counted once, in this order: Llama-1B, length-header error only, first-line shift, truncation, remaining syntax/schema. (So the first-line shift appears 2 times here, while the diagnostic column flags it 4 times across all outputs.)

| Type | Count |
|---|---|
| Llama-1B general breakdown | 17 |
| Length-header error only | 11 |
| Syntax / schema error | 5 |
| First-line indentation shift | 2 |

**Invalid outputs by model × format:**

| Format | m01 | m02 | m03 | m04 | m05 | m06 | m07 | m08 | m09 | m10 | m11 | m12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| JSON | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| YAML | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| TOML | 3 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| XML | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| TONL | 3 | 1 | 1 | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| TOON | 3 | 1 | 2 | 2 | 1 | 2 | 1 | 0 | 0 | 0 | 0 | 0 |

Partially scored outputs (valid but `field_f1` < 1): 1. Truncated (reached the output cap): 3 (m01-r1-t3_1-toml, m01-r1-t3_1-tonl, m01-r1-t3_1-xml).

## 9. Measurement quality

| Check | Value | Limit / expected |
|---|---|---|
| Decode GPU frequency | 1577–1578 MHz | ≥ 1531 MHz (0.97 × 1578) |
| Idle baseline (24 measurements) | 134–155 mW | ≤ 250 mW |
| Sample coverage | 1.000–1.000 | 1.00 |
| A/B unit consistency | 1.000–1.000 | 1.00 |
| Cooldown time | median 27 s, max 27 s (always set by the 30 s minimum; the rest is spent in record keeping) | 180 s cap |
| Smallest margin below cooldown threshold | 17 mW | > 0 |
| Thermal flag | 0 | 0 |

## 10. Model loading (supplementary; not part of the main analysis)

| Config | Median load time (s) | Median load energy (mWh) | Relative to run energy (median) |
|---|---|---|---|
| m01 | 2.2 | 3.9 | 76% |
| m02 | 2.1 | 3.8 | 40% |
| m03 | 2.3 | 4.1 | 46% |
| m04 | 2.3 | 4.1 | 41% |
| m05 | 2.1 | 3.4 | 13% |
| m06 | 2.3 | 3.9 | 18% |
| m07 | 2.4 | 4.2 | 20% |
| m08 | 3.8 | 5.2 | 12% |
| m09 | 2.4 | 3.6 | 5% |
| m10 | 2.5 | 3.7 | 3% |
| m11 | 2.5 | 4.0 | 7% |
| m12 | 4.2 | 5.2 | 4% |

## 11. Expected precision in the full run

Using the spread observed in Pilot 2 and the full-run sample (non-thinking 7 configurations × 15 inputs, thinking 4 × 15; at temperature 0 repeats only reduce measurement noise), the rough expected ±95% interval:

| Format | Non-thinking ratio | ±95% | Thinking ratio | ±95% |
|---|---|---|---|---|
| YAML | 0.78 | ±0.9% | 1.05 | ±7.4% |
| TOML | 0.85 | ±0.7% | 1.43 | ±15.2% |
| XML | 1.23 | ±0.3% | 1.38 | ±6.8% |
| TONL | 0.77 | ±1.6% | 1.26 | ±6.2% |
| TOON | 0.68 | ±1.5% | 0.92 | ±3.7% |

This estimate is optimistic: the pilot had 1 input per task and few models. The analysis must compute intervals clustered at the model and input level.

## 12. Limitations

- One input per task; variation across inputs is unknown.
- One repeat; repeat data only from the night session and Pilot 1 matches.
- 8 runs per format in the thinking group; ratios in this group have wide ranges.
- m04, m09 and m11 did not run every task; rows in the model table do not share the same task mix.
- Most Llama-3.2-1B outputs are invalid; its E/p value is not meaningful.
