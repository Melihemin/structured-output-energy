# Package: inputs, gold answers, validation and scoring

English translation of `README.md` in this folder. The Turkish original is kept unchanged because it is part of the package hash list (`manifest.json`, checked by `scripts/manifest.py --kontrol`).

This folder holds the experiment's **data and control infrastructure**: 15 input texts, 90 gold answers, 3 schemas, the validator, the scorer and their tests. Model execution and energy measurement are in the repository root.

## Contents

| Path | What |
|---|---|
| `girdiler/<id>.txt` | 15 input texts (`t1_1` … `t3_5`) |
| `altin/<id>.<ext>` | 90 gold answers: `json`, `yaml`, `toml`, `xml`, `tonl`, `toon` |
| `semalar/task{1,2,3}.schema.json` | JSON Schema Draft 2020-12 |
| `scripts/dogrula.py` | 5-layer validation of the 90 gold files |
| `scripts/mutasyon_testi.py` | Tests the validator itself (injects deliberate errors) |
| `scripts/skorla.py` | Scorer: validity, field F1, key_score, TED, GCS |
| `scripts/kanit_testi.py` | Proof test for the scorer |
| `scripts/kodla.py` | Canonical encoders (regenerate the 90 gold files byte for byte; `python3 scripts/kodla.py`) |
| `scripts/ornek_uret.py`, `istemler/ornekler/` | Prompt examples (3 tasks × input + 6 formats) and their checks |
| `scripts/istem_uret.py` | Generates and checks the 18 prompt templates (`istemler/sablonlar/`) and 90 ready prompts (`istemler/hazir/`); prompt-load report `istemler/istem_yuku.csv` |
| `scripts/istem_denetimi.py` | Three-layer prompt checks (form, meaning, end to end; 87 checks). Must be run after any prompt change |
| `scripts/ep.py` | E/p (energy per successful output), Wilson 95% interval for p and the p = 0 rule (`--self-test`) |
| `scripts/cikar_birlesik.py` | Regenerates input and gold files from the combined source file |
| `scripts/surumleri_yaz.py`, `scripts/manifest.py` | Version record and SHA-256 file list |
| `versions.json`, `manifest.json` | Version lock and file hashes |

## Setup

```
pip3 install -r requirements.txt
npm ci
```

`npm ci` installs exactly `tonl 2.5.2` and `@toon-format/cli 4.4.0` from `package-lock.json`. `toon` asks for Node 24; older Node versions print a warning (tested and working on Node 22). Python 3.11 or newer is required (`tomllib`).

## Running

```
python3 scripts/dogrula.py
python3 scripts/mutasyon_testi.py
python3 scripts/kanit_testi.py
python3 scripts/manifest.py --kontrol
```

All of them must end with `GECTI` (passed; exit code 0).

## Scorer definitions

Full description in the header comment of `scripts/skorla.py`. Summary:

- **Code fence:** a single fence is stripped (`fenced=1`). Text outside the fence, double fences or a fence in the middle: all scores 0 (`fence_error=1`).
- **Schema:** extra keys at the root are rejected; **extra fields inside a record are accepted** (penalised in field precision). Task 1 has no record-count limit (completeness is measured by field F1); "3–8 records" is only the design of the inputs and is checked on the gold answers (team decision, 1 Dec 2026). In task 3 the forecast has exactly 5 items. Error classes: `eksik_alan` (missing field), `tip` (type), `fazladan_kok_anahtari` (extra root key), `desen` (pattern), `oge_sayisi` (item count).
- **valid_strict (primary, advisor decision 1 Dec 2026)** = parse ∧ schema ∧ wrapper match. The type rule applies with native types only in natively typed formats (JSON, YAML, TOML, TONL, TOON); XML, which cannot carry types, is judged by castability (numeric text in a number field is valid, `abc` is not). Wrapper rule: XML root element and TOML table name (`person` in t1); wrapper names are given explicitly in the prompt.
- **valid_lenient (sensitivity analysis, appendix)** = parse ∧ schema after casting types to the schema type and ignoring wrapper mismatch. Extra root keys, missing fields, date-pattern and item-count errors still make it invalid.
- **Field score:** matching keys are `name` (t1 records, t2 `specs`) and `date` (t3 `forecast`); remaining lists (`alerts`) are positional. Comparison happens after casting to the schema type (`1349` = `1349.0` = `"1349"`). `field_f1_raw` is always computed; **`field_f1` = the raw value if valid_strict, otherwise 0**; `field_f1_lenient` follows the same rule with valid_lenient. `type_exact` marks whether a cast was needed and does not affect F1.
- **Edge stripping and symmetry (1 Dec 2026):** a leading BOM and blank lines and trailing whitespace are stripped equally in all six formats (otherwise XML, whose parser rejects blank lines before the declaration, was uniquely penalised). In TONL, content silently dropped by the official decoder (a trailing comment, "Note: ...") counts as a parse error, because the other formats fail in that case; every form the decoder reads correctly is accepted. `scripts/istem_denetimi.py` checks that the six formats are affected equally by 8 deviation types × 15 inputs.
- **Indentation and duplicate keys (2 Dec 2026):** if the whole document is shifted by the same amount the common indentation is removed; if only the first line is indented, that line's indentation is removed (relative indentation is kept; XML rejected whitespace before the declaration and TOON rejected an indented root line). A duplicate key in the same object is a parse error in all six formats (TOML and TOON tools and YAML 1.1 already reject it; the JSON, YAML (PyYAML), XML and TONL decoders silently kept the last one). The symmetry check now covers 13 deviation types × 15 inputs and duplicate keys.
- **Known tool bug (TONL 2.5.2):** in a document without a root wrapper, an inline list following an object block is lost in the decoder. The prompt explicitly asks for the root wrapper (`root{...}:`); the scorer flags this case with a "silent drop" note so it can be counted and reported.
- **TED:** `ted_acc = max(0, 1 − TED / number of nodes in the gold tree)`. Object key order does not matter; array order does.
- **GCS** = 0.2 × valid_strict + 0.8 × field_f1 (primary). **gcs_lenient** = 0.2 × valid_lenient + 0.8 × field_f1_lenient. **gcs_key** and **gcs_key_lenient** use the same formulas with `key_score`.
- **YAML/TOML** native dates are converted to ISO text (`type_exact=0`). A `yaml_flow` flag is kept.

Definitions not explicit in the plan text:
- `key_score`: F1 over the set of schema paths (list items joined with `[]`).
- Text normalisation: Unicode NFC, edge whitespace removed, internal whitespace collapsed to one space, case preserved.
- Wrapper stripping: a single-key root (a list in t1; a key not in the schema in t2/t3) is stripped and `wrapper_mismatch=1` is set (except the expected `person` for TOML t1).
- In `gcs_key`, `key_score` also counts only if valid (same gate as field_f1).

## E/p and the p = 0 rule (advisor, 28 October)

`scripts/ep.py` produces, for each model × format cell: p, E_first, E_prefill, E_decode (main columns) and the derived E/p (labelled **analytic estimate**).
- p is computed from 15 independent inputs (3 tasks × 5 inputs); the three repeats give the same output at T = 0 and are not independent trials (n = 15, not 45).
- If p > 0, E/p is reported with the Wilson 95% interval for p and the E/p interval derived from it.
- If p = 0, E/p is reported as "—" with the footnote: "zero successes in n trials; by the rule of three p < 3/n, so cost per success > n·E/3." No smoothing (Laplace).

Assumptions: E_first = total energy of the first (single) attempt (E_prefill + E_decode); success = `valid_strict = 1` and `field_f1 = 1`; an input's success is the majority of its three repeats (if repeats differ, `tutarsiz_girdi` (inconsistent input) is reported).

Note: `tomlkit` is the library that generated the gold TOML files; validation uses Python's built-in `tomllib`.

## Known limitations

- A flat layout (`girdiler/`, `altin/`, `semalar/`, `scripts/`) is used instead of the planned directory tree. Tests are scripts rather than `pytest`.
- TED: the plan named APTED; `zss` is used here (both give the exact tree edit distance).
- The validator's independent input extraction (layer 4) is written for the sentence patterns of these 15 inputs; extractors must be updated if inputs are added.
- The TONL tool only accepts files under the working directory; scripts write temporary files under `_gecici/` and delete them.
