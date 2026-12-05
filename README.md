# Energy cost of structured output formats in local LLMs

Code, prompts and gold answers for an experiment that **measures** (rather than estimates from token counts) the energy cost and structural correctness of six structured output formats — JSON, YAML, TOML, XML, TONL and TOON — across 12 local LLM configurations on an Apple M4 Mac mini. Energy is read from `powermetrics` at 100 ms resolution and split into prefill, decode, reasoning and answer windows using streaming event timestamps.

## Experiment at a glance

| | |
|---|---|
| Hardware | Mac mini, Apple M4, 24 GB memory, macOS 26.5.1 |
| Inference | LM Studio 1.1.9 (+6), MLX engine 1.15.2, context 16384, `--parallel 1`, temperature 0, `repeat_penalty` 1.0 |
| Energy measurement | `powermetrics` (CPU + GPU + ANE), 100 ms; idle baseline measured at the start of each block and subtracted per component |
| Models | 10 model checkpoints, 12 configurations (Qwen3 run with thinking off and on) |
| Tasks | 3 tasks × 5 inputs = 15 inputs |
| Formats | JSON, YAML, TOML, XML, TONL, TOON |
| Full run | 12 × 15 × 6 × 3 repeats = **3240 runs** in 36 blocks, seeded random order (seed 20261203) |

### Configurations

| ID | Model (MLX, 4-bit) | Parameters (B) | Thinking |
|---|---|---|---|
| m01 | Llama-3.2-1B-Instruct | 1 | none |
| m02 | Qwen2.5-3B-Instruct | 3 | none |
| m03 | Llama-3.2-3B-Instruct | 3 | none |
| m04 | Qwen3-4B | 4 | off |
| m05 | Mistral-7B-Instruct-v0.3 | 7 | none |
| m06 | Meta-Llama-3.1-8B-Instruct | 8 | none |
| m07 | Qwen3-8B | 8 | off |
| m08 | Qwen2.5-14B-Instruct | 14 | none |
| m09 | Qwen3-4B | 4 | on |
| m10 | Qwen3-8B | 8 | on |
| m11 | DeepSeek-R1-Distill-Qwen-7B | 7 | on (native) |
| m12 | DeepSeek-R1-Distill-Qwen-14B | 14 | on (native) |

Hugging Face repositories and commit SHAs are listed in `models.csv`.

### Tasks

| Task | Structure | Example input |
|---|---|---|
| t1 | Flat list of records (3–8 people) | new hires with name, role and start date |
| t2 | Nested object | a product with name, price, category and technical specs |
| t3 | Multi-level structure | weather report: location, wind, alerts, 5-day forecast |

Inputs are in `paket/girdiler/`, gold answers (each input × 6 formats) in `paket/altin/`, JSON Schemas in `paket/semalar/`. The 90 ready-to-send prompts are in `paket/istemler/hazir/` and are frozen by SHA-256 in `paket/istemler/DONDURMA.json`; the run script verifies this at the start of every session.

## Repository layout

| File | Purpose |
|---|---|
| `tam_kosu.sh` | Setup checks + session gate + full run (single command) |
| `kosu.py` | Run script: model loading, streaming requests, powermetrics, cooldown, guards, resume |
| `enerji.py`, `enerji_dogrula.py` | Reading powermetrics logs, energy windows, idle baseline, unit checks |
| `oturum_kapisi.py` | Session gate: environment record and reference run (±5% of the baseline) |
| `ayar_kilidi.py` | Locks and verifies LM Studio settings (auto-update, auto-load, disk cache) through its config files |
| `sablon_ayar.py` | Sets and verifies the Qwen3 thinking mode through the chat template |
| `plan_uret.py`, `plan_*.json` | Run plans (pilot 36, pilot 2 186, full 3240 runs); the same seed reproduces the plan byte for byte |
| `puanla.py` | Scores outputs → `puanlar.csv`, `inceleme.md` |
| `kosu_json.py` | One JSON per run: input, reasoning, output, evaluation and all measurements |
| `kosu_sonrasi.py` | After the run: scorer self-check, scoring, per-run JSON, SHA-256 integrity list, zip archives |
| `paralel_testi.py`, `yukleme_sonrasi_test.py` | Helper tests used by the session gate |
| `paket/` | Inputs, gold answers, schemas, prompts, scorer (`scripts/skorla.py`) and its tests; see `paket/README.en.md` |
| `docs/ANALYSIS_PLAN.md` | Analysis plan frozen before any full-run data was seen (English translation) |
| `docs/frozen/analysis_plan_original_tr.md` | The frozen original (Turkish), byte-identical to the file whose SHA-256 was recorded |
| `docs/DEVIATIONS.md` | Protocol deviations and team decisions, with reasons |
| `docs/pilot2_metrics.md` | Pilot 2 metrics (analysis rehearsal; not part of the paper's results) |
| `docs/GLOSSARY.md` | Turkish identifiers used in code, files and CSV columns, with English meanings |
| `KURULUM.sha256` | SHA-256 list of the repository files (checked by `tam_kosu.sh` in its first step) |

**Language note:** documentation is in English. Source code, file names, console messages, output column names, the prompt-package README (`paket/README.md`, covered by the package hash list; English version `paket/README.en.md`) and the frozen analysis plan are in Turkish and are kept exactly as they were when the measurements were taken, so that the SHA-256 hashes recorded in every session log match the files in this repository. `docs/GLOSSARY.md` maps every Turkish name to its meaning.

## Measurement procedure (summary)

1. **Session start:** settings-lock check, a session gate passed within the last 3 hours, prompt freeze hash, every model loaded once, disk check.
2. **Block** (configuration × repeat, 90 runs): for Qwen3, set and verify the chat template → 60 s idle measurement (repeated if > 250 mW) → warm-up run (not counted) → 90 runs → 60 s idle measurement.
3. **Run:** the model is unloaded and reloaded with `lms load --context-length 16384 --parallel 1`; cooldown: ≥ 30 s since the previous run, mean power over the last 5 s ≤ max(1.10 × baseline, baseline + 250 mW) and thermal state Nominal (at most 180 s); streaming request (`stream: true`); windows from event timestamps: prefill (processing start → first token), decode, reasoning, answer.
4. **Guards:** if the mean GPU frequency during decode is < 0.97 × 1578 MHz the run is repeated after 60 s (at most twice); Qwen3 thinking-mode check; 3 consecutive errors → block skipped; if the server crashes it is restarted once, and the session stops if that fails or if two blocks in a row are skipped.
5. **Records:** the full record of every attempt (`kayitlar.jsonl`); raw answer, reasoning, event stream and server response (`ham/`); powermetrics log (`pm/`); block and session records, including the version and SHA-256 of each script.

Scoring: `valid_strict` (parse ∧ schema ∧ wrapper; primary), `valid_lenient`, field F1, tree edit distance, GCS, and two diagnostic columns (`sayi_duzeltilmis_gecerli`: valid once TOON/TONL length headers are corrected; `ilk_satir_kaymasi`: first line indented one space less). Definitions are in `paket/README.en.md` and `paket/scripts/skorla.py`.

## Running

Requirements: macOS on Apple Silicon, LM Studio with the `lms` CLI, models downloaded at the commits in `models.csv`, Python ≥ 3.11 (no extra packages are needed for measurement). Scoring additionally needs Node ≥ 24 and npm (official TOON and TONL tools).

```
./tam_kosu.sh
```

The script, in order: verifies files against `KURULUM.sha256` → checks tools → sets up the scoring environment (`.venv` + `npm ci`) separately from measurement and tests it on the 90 gold answers → checks macOS auto-update, disk space and the LM Studio server → settings lock → session gate → full run. If interrupted, running the same command resumes where it stopped. When the plan finishes, `kosu_sonrasi.py` runs automatically and writes two archives to `arsiv/` (`*_tam.zip`: everything; `*_hafif.zip`: everything except the powermetrics logs).

Step by step:

```
python3 ayar_kilidi.py --denetle
sudo "$(which python3)" oturum_kapisi.py --lms "$(which lms)"
sudo "$(which python3)" kosu.py kos --plan plan_tam.json --lms "$(which lms)" --ekran-paylasimi serbest
python3 kosu_sonrasi.py kosular/tam
```

Testing the scorer and gold answers without measurement:

```
cd paket && pip3 install -r requirements.txt && npm ci
python3 scripts/dogrula.py && python3 scripts/kanit_testi.py && python3 scripts/mutasyon_testi.py
```

## Post-run evaluation

Defined in `docs/ANALYSIS_PLAN.md`; in short:

1. **Verification:** the archive is checked against `BUTUNLUK.sha256`; runs and repeats are counted; outputs are re-scored in a clean environment; the energy of 3 randomly chosen blocks is recomputed from the raw powermetrics logs and compared with the recorded values.
2. **Primary outcome:** separately for non-thinking and thinking models, the energy of each format relative to JSON for the same model and input (geometric mean), with a 95% interval from a crossed cluster bootstrap over configurations and inputs. All runs are included, valid or not.
3. **Correctness and E/p:** `valid_strict` rate (Wilson interval), error types, energy per successful output.
4. **Sensitivity:** successful outputs only, truncated runs excluded, runs whose screen-sharing state changed excluded, GPU/thermal-flagged runs excluded, median ratio, repeats kept separate.

## Data

The measurement data (including roughly 50 GB of raw powermetrics logs) is not in this repository. `kosular/`, `arsiv/` and machine-specific records (`oturum_*`, `oturum_gecmisi.json`, `ayar_kilidi_kayit.json`) are excluded via `.gitignore`.

## License and citation

To be added when the paper is published.
