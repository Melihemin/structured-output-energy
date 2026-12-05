# Deviation log

> Protocol v1.4 §1: if a rule has to be departed from, the deviation is justified in writing and approved before it is applied.
> This log records, for each deviation, the protocol item, the reason, the evidence, the impact and the approval status.

This is an English translation of the Turkish log kept during the project. References to "the internal progress log" point to a detailed working notebook that is not published.

| Code | Topic | Status |
|---|---|---|
| SAP-01 | Reloading the model before every run (cache control) | **APPROVED (1 Dec 2026)** |
| SAP-02 | Method for Qwen3's thinking-off arm (`enable_thinking = false` in the chat template) | **APPROVED (1 Dec 2026)** |
| SAP-03 | Fixing `context_length` | **APPROVED (1 Dec 2026)** |
| SAP-04 | Llama-3.2-3B instead of Gemma-3-4B | Approved by advisor |
| SAP-05 | Gold answer correction (t2_2) | Applied; not a protocol deviation |
| SAP-06 | Request parameters and model defaults (repeat penalty, concurrent predictions, disk cache) | **APPROVED (1 Dec 2026)** |

---

## SAP-01 — Reloading the model before every run

**Protocol item:** §4 (generation conditions): every run starts with a new request and no chat history; the model stays loaded for the whole block and is unloaded with `lms unload` at the end of the block.

**Deviation:** the model is unloaded and explicitly reloaded **before every measured run** (`lms unload --all`, then `lms load <key>`), not at the end of the block. Loading happens outside the measurement windows; after loading, the run waits for the idle-power and thermal gate. The record keeps `reload=1` and `model_load_s`.

**Reason:**
- LM Studio's MLX engine keeps a KV cache across prompts, and the cache state can change the generation of the same prompt even at temperature 0 (mlx-lm #259; numerical differences between two computation paths). There is no documented setting that disables the cache.
- This breaks the protocol's core principle ("no history, every run independent") and the assumption that "three repeats measure only measurement noise".

**Evidence (`qwen3-4b`):**

| Setup | Prompts with identical repeats (12 prompts × 3 repeats, fixed-seed random order) |
|---|---|
| No countermeasure | 0 / 12 |
| Short unload request before every run | 1 / 12 |
| **Reload before every run** | **12 / 12** |

- The same prompt produced four different outputs depending on the history of earlier requests; the pattern repeated exactly across two loads.
- Explicit loading (`lms load`) gave the same output as automatic loading (3/3), and loading happened outside the request.
- In examples that did not hit the 256-token cap, output length changed by about 7–30% depending on the cache path.

**Impact:**
- Extra time: ≈ 3.2 hours (range 3.0–3.8); load ≈ 2.8 s for 4B and ≈ 6 s for 14B; about 6–7% of the 51-hour plan.
- Because every run starts with a full prefill, time to first token (the prefill indicator) stays comparable across runs.
- Reloading can partly overlap with the ≥ 30 s cooldown between runs, so the real extra time may be lower.

**Limitation:** verified only with `qwen3-4b`. The identity check was to be repeated in the pilot for other configurations (especially thinking-on and large models).

**Side effects to watch in the pilot (not yet measured at the time):**
- Whether the first generation after loading has a different `tokens_per_second` than later generations after loading (does first-run overhead leak into decode).
- Memory pressure and swap across 3240 loads (14B model in 24 GB, memory fragmentation).
- Thermal state at the start of measurement after loading heats the hardware, compared by model size (large models load longer); the thermal gate should catch this.
- **Seen once, not reproduced (29 Nov):** in one test there was a ≈ 3.4 s CPU phase after the request before the GPU became active. `yukleme_sonrasi_test.py` (3 explicit loads, qwen3-4b) did not show it (`pre_gpu_sn` ≤ 0.03). `pre_gpu_sn` is recorded in every run.
- **Additional evidence (29 Nov):** within the same load, a second request gave a different output (b66ef4ed) and time to first token dropped from 1.5 s to 0.048 s (cache); even a short warm-up request changed the output (3528e428). The first request after loading gave the same output across two loads (1634eb09). This strengthens the case for reloading before every run.
- **Warm-up condition (to be tested in the pilot):** the protocol's warm-up runs (uncounted runs at block start) bring the hardware to a steady state. The order is **warm-up → reload → measurement**, so that the warm-up's cache is not carried into the measurement.
- The same model gave 21.4 and 41.5 tok/s in different sessions; GPU frequency and tok/s are recorded in every run.
- Infrastructure failures (load/unload errors, runtime crashes) are logged; they do not count as measurement runs but are not deleted.

**Alternative and why it was not chosen:** accepting and flagging the cache (deriving the path from time to first token, keeping output length as an explanatory variable) costs nothing extra, but repeats of the same cell would stay inconsistent and the 7–30% history-dependent output difference would remain as a confounder.

**Approval (1 Dec 2026, Ferhat Uçar): APPROVED.** Conditions: (1) loading stays outside the measurement window and `model_load_s` is recorded; (2) in the pilot the output-identity check is repeated on one model per family and one thinking-on configuration; (3) the `run_id` line is not used (the advisor withdrew that suggestion); (4) the finding "output changes because of the cache at temperature 0" goes into the reproducibility paragraph of the paper; the evidence is kept.

**Note (1 Dec, first session gate):** with the protocol parameters (`repeat_penalty: 1.0`, `--parallel 1`, context 16384), the cache reduced time to first token from 1.425 s to 0.062 s (1.426 s after reload) but **did not change the output** (89c7490e in both requests). On 29–30 Nov (repeat penalty 1.1, 4 concurrent predictions, automatic context) it had changed it. **Result (1 Dec, matrix test `cache_cikti_matrisi.py`):** the output changes only when 4 concurrent predictions AND repeat penalty 1.1 are combined; with the protocol settings (1 and 1.0) the cache does not change the output, it only skips prefill (first token 1.436 → 0.062 s). The concurrent-predictions setting also changes the cold output (supports fixing it to 1 in SAP-06); context length did not change the output in any combination (supports SAP-03). The reason for reloading therefore holds on the energy and first-token side; the "output changes" reason depends on settings.

---

## SAP-02 — Method for Qwen3's thinking-off arm

**Protocol item:** §3.2: thinking is turned off in LM Studio with the `reasoning: "off"` parameter; `/no_think` is not appended to the prompt.

**Situation:** `reasoning: "off"` returned HTTP 400 for `qwen3-4b` ("does not expose reasoning configuration"); `chat_template_kwargs` was ignored. The only working path was `/no_think` (prompt +4 tokens, output 352 → 11, reasoning 301 → 1).

**Options considered (30 Nov):**

| Option | What it does | Pro | Con |
|---|---|---|---|
| 1. `/no_think` at the end of the prompt | The model writes an empty thinking block itself (≈ 1 reasoning token) | Seen to work in this version | Changes the prompt (+4 tokens), forbidden by the protocol; reportedly ignored silently in some server versions |
| 2. Edit the model's prompt template | The assistant turn starts with an empty thinking block (the vendor's official `enable_thinking=false` behaviour) | Prompt text unchanged; the extra tokens go to the input, not the output | Setting is bound to the model; must be switched between arms; template text and hash must be recorded |
| 3. Thinking toggle in the UI | Vendor-provided setting | Would be cleanest | The server's "no reasoning configuration" suggests the toggle is not available for this model |
| 4. Raw prompt via `/v1/completions` | No template; empty thinking block added by the client | Per-call switching, no restart | Measurement pipeline would differ from other models |
| 5. A separate "Instruct" checkpoint | Separate non-thinking weights | No setting problem | No longer two modes of the same weights; breaks the paired comparison |
| 6. Drop Qwen3 thinking-off | — | Problem disappears | 12 configurations become 10; the thinking on/off comparison is lost |

**Template test (30 Nov, `kapatma_testi.py --faz sablon`, `qwen3-4b`, `{%- set enable_thinking = false %}` added as the first line of the prompt template, reload before every request):**

| Request | Input tokens | Output tokens | Reasoning tokens | Output ID | Output |
|---|---|---|---|---|---|
| Baseline (template unchanged, `repeat_penalty: 1.0`) | 12 | 349 | 297 | 1f3386d9 | long reasoning |
| Template edited, A | 16 | 7 | **0** | 0d219c5e | "Red, Blue, Green." |
| Template edited, B (after reload) | 16 | 7 | **0** | 0d219c5e | "Red, Blue, Green." |

- All five checks passed: reasoning tokens 0, input +4 tokens, very short output, output does not start with `<think>`, same output after reload.
- **Difference from `/no_think`:** with `/no_think` the output was 11 tokens with 1 reasoning token (the model wrote the empty block itself). With the template, output is 7 tokens and reasoning 0: the same +4 tokens now go to the input instead of the output. With `/no_think` every run would have added about 4 empty reasoning tokens to the output — a systematic bias relevant to "do token counts predict energy".

**Template test, `qwen3-8b` (30 Nov):**

| Request | Input tokens | Output tokens | Reasoning tokens | Output ID | Output |
|---|---|---|---|---|---|
| Baseline | 12 | 300 | 279 | 5102ce6e | long reasoning |
| Template edited, A | 16 | 8 | **0** | 256c3663 | "Red, blue, and green." |
| Template edited, B (after reload) | 16 | 8 | **0** | 256c3663 | "Red, blue, and green." |

All five checks passed; same behaviour as `qwen3-4b`.

**Approval (1 Dec 2026, Ferhat Uçar): APPROVED** (template method). Conditions: (1) the template text and its SHA-256 are recorded; (2) the run script guards automatically: reasoning tokens 0 in the off arm, > 0 in the on arm; (3) the method section states in one sentence that the off arm's input is 4 tokens longer; this is on the prefill side and equal across formats, so it does not bias the format comparison.

---

## SAP-03 — Fixing `context_length`

**Protocol item:** not defined in the protocol.

**Decision:** 16384 for all configurations (every model's `max_context_length` is ≥ 32768), passed at load time and recorded.

**Result (29 Nov, `context_length_test.py`, qwen3-4b):** the model loaded explicitly with `--context-length 16384` gave **exactly the same output** as with the default context on three different prompts (3/3). `lms ps` showed an effective context of 16384.

**Approval (1 Dec 2026, Ferhat Uçar): APPROVED.** The run script keeps the check `prompt_tokens + max_output_tokens ≤ context_length`.

---

## SAP-04 — Llama-3.2-3B instead of Gemma-3-4B

**Protocol item:** §3.2: if Gemma-3-4B cannot be found as an mlx-lm text-only conversion, Llama-3.2-3B is used.

**Deviation:** Gemma-3-4B was replaced by Llama-3.2-3B without a pilot attempt (the `mlx-community` Gemma-3-4B repository was converted with mlx-vlm; single-engine rule).

**Approval:** the advisor approved it in the 27 October feedback.

---

## SAP-05 — Gold answer correction (t2_2)

The t2_2 input said "a maximum spin speed of 1400 rpm" while the gold answer used the field name `spin speed` (in t2_3, "maximum" was kept as `maximum video resolution`). The field name was corrected to `maximum spin speed` and all six formats were regenerated with the official tools.

**Type:** not a protocol deviation; an input–gold consistency fix made before any measurement.

---

## SAP-06 — Request parameters and model defaults

**Protocol item:** temperature 0, `repeat_penalty` 1.0, presence and frequency penalty 0, empty system prompt.

**Situation (30 Nov, `qwen3-4b` model defaults):** the model defaults differed from the protocol: temperature 0.8; **repeat penalty on at 1.1**; top-k 100; max concurrent predictions 4; automatic context sizing on; **prompt disk cache on**; context overflow "Truncate Middle"; reasoning section parsing on; random seed. Until then only `temperature: 0` had been sent, so earlier tests most likely ran with repeat penalty 1.1.

**Baseline test (30 Nov, `kapatma_testi.py --faz taban`, reload before each request):**

| Model | Request | Output tokens | Reasoning tokens | Output ID |
|---|---|---|---|---|
| qwen3-4b | temperature 0 only (default 1.1 penalty) | 352 | 301 | 4b83c5f0 |
| qwen3-4b | `repeat_penalty: 1.0` sent | 349 | 297 | 1f3386d9 |
| qwen3-4b | default again | 352 | 301 | 4b83c5f0 |
| qwen3-8b | temperature 0 only | 508 | 466 | e2bc876e |
| qwen3-8b | `repeat_penalty: 1.0` sent | 300 | 279 | 5102ce6e |
| qwen3-8b | default again | 508 | 466 | e2bc876e |

- The server **accepts** `repeat_penalty`, and sending it **changes** the output: when it is not sent, the model default (1.1) applies.
- The effect varies strongly by model: 1% in qwen3-4b, about 40% shorter reasoning in qwen3-8b. In structured output (repeated keys, brackets, commas) the penalty may affect formats unequally, which is why the protocol's 1.0 matters.
- Prompt disk cache: no cache leak after reload was found; disabling it did not change any output ID. It is kept off in all models.

**Approval (1 Dec 2026, Ferhat Uçar): APPROVED.** All parameters are sent explicitly in every request; concurrent predictions fixed at 1; prompt disk cache off.

---

## Advisor decisions (1 Dec 2026, Ferhat Uçar)

| # | Topic | Decision | Implementation |
|---|---|---|---|
| 1 | Reload before every run (SAP-01) | Approved | Load outside the measurement window, `model_load_s` recorded; pilot identity check on one model per family and one thinking-on configuration; no `run_id` |
| 2 | Context length 16384 (SAP-03) | Approved | `prompt + max_output ≤ context` check stays in the run script |
| 3 | Qwen3 off via template (SAP-02) | Approved | Template text and SHA-256 recorded; guard: reasoning 0 when off, > 0 when on; "+4 tokens" sentence in the method |
| 4 | Scoring rules | **Conditionally approved** | (a) Type rule only for natively typed formats (JSON, YAML, TOML, TONL, TOON); XML, which cannot carry types, is judged by castability. (b) Root-element rule accepted and applied to the TOML table name as well; the wrapper name is given explicitly in the prompt. The scorer produces two validities: `valid_strict` (primary) and `valid_lenient` (cast- and wrapper-tolerant; sensitivity analysis in the appendix) |
| 5 | Format definition | 3 lines | Same number of lines and similar token length in all six formats |
| 6 | Task 3 example | To be edited | The "2 records" rule applies only to variable-length arrays; fixed structures follow the schema: the example has a 5-day forecast and 1 alert; city and dates differ from the 5 test inputs |
| 7 | Measure name | Approved | "Energy per successful output"; defined as E/p with the advisor's 28 October rule for p = 0 (n = 15 independent inputs; Wilson interval; "—" and a lower-bound footnote at p = 0). Implemented in `paket/scripts/ep.py` |
| SAP-06 | Request parameters | Approved | All parameters explicit in every request; concurrent predictions 1; disk cache off |

**The one issue the advisor asked to resolve before the pilot:** the same model giving 21.4 and 41.5 tok/s in different sessions. A twofold speed difference ties energy to the session, and within-block random order does not fix that. Requested: (1) check low-power mode, power source, background jobs (Spotlight etc.) and display state, and record `pmset -g`; (2) a fixed reference run at the start of every session (same model, same prompt), with the session not starting unless tok/s and energy are within 5% of earlier sessions. Implemented as `oturum_kapisi.py` (environment record + reference-run gate). **Status (1 Dec):** worked in two sessions (39.0 and 38.8 tok/s; 24.33 and 24.55 mWh; same output ID). The cause of the old 21.4 measurement cannot be traced (no environment record for that session); the gate now catches such a deviation before a session starts.

**Measurement condition (1 Dec 2026):** following the advisor's "check the display state" item, the first session gate found the macOS Screen Sharing connection open (the Mac was operated remotely). Decision at the time: measure **always with screen sharing on**, keep the condition constant, and have the gate refuse to start otherwise. *(Superseded on 5 and 6 Dec; see below.)*

**Team decisions (1 Dec 2026; no separate message sent to the advisor):** decisions were taken within the team and are **presented to the advisor in the pilot report**.

| Topic | Decision | Reason and cost of reversing |
|---|---|---|
| Measurement condition | Always with screen sharing on; checked by the gate | The protocol does not define display state; the condition is recorded every session (later changed) |
| Cache finding in the paper | "With LM Studio defaults (repeat penalty 1.1, 4 concurrent predictions), output at temperature 0 depended on the cache state; with the protocol settings it did not; in both cases the cache changed prefill time and energy" | Shown by the matrix test (one model, one prompt) |
| `ep.py` assumptions | E_first = E_prefill + E_decode (k = 1, single attempt); success = `valid_strict = 1` and `field_f1 = 1`; input-level success = majority of the three repeats | Analysis stage; can be recomputed from raw data |
| Task 1 record count (scoring schema) | The 3–8 limit removed from the scoring schema and moved to a gold-only check; task 3 keeps "exactly 5 forecasts" | The limit was not in the plan; validity measures structure, field F1 measures completeness, so an output with missing records is not penalised twice |
| Symmetry across formats in scoring | Leading blank lines and trailing whitespace are stripped equally in all six formats; content silently dropped by the TONL decoder counts as a parse error | Otherwise a leading blank line penalised only XML and a trailing comment went unpenalised only in TONL — format-specific bias unrelated to content. A permanent symmetry check (8 deviation types × 15 inputs) was added |
| Indentation and duplicate keys (2 Dec) | A common indentation of the whole document, or an indentation of only the first line, is removed; a duplicate key in the same object is a parse error in all six formats | Indentation affected XML and TOON differently, duplicate keys affected TOML and TOON differently (format-specific bias). The duplicate-key rule follows the TOML and YAML 1.1 specifications and TOON strict mode |

**Prompt corrections (2 Dec 2026, manual review and team decision):** wording of the rule sentence ("Markdown code fences"), task 2 ("each spec value"), task 3 ("one item per warning"), the TOML definition (date quoting, flat list) and the TONL definition (two-space indent) were changed. A TOON empty-list suggestion was not applied because it contradicted the official encoder's output. Not a protocol deviation (prompts were not yet frozen).

**Prompts frozen (2 Dec 2026):** SHA-256 `fbdccd9230db7e9c268cca6c8686ca6f225e9c43d72b478e344a53672670a181` (18 templates + 90 prompts; `paket/istemler/DONDURMA.json`). Any later prompt change is recorded here as a deviation. *(None occurred.)*

**Parameter acceptance test (2 Dec 2026, `parametre_testi.py` v2, `qwen2.5-3b-instruct`, reload before each request):**

| Setting | Server | Applied? | Decision |
|---|---|---|---|
| `temperature`, `repeat_penalty` | Accepted | Yes | Sent in every request: 0 and 1.0 |
| `frequency_penalty` | **Rejected** ("Unrecognized key") | — | Not sent; no such penalty on the server, effectively 0 |
| `seed` | **Rejected** | — | Not sent; meaningless at temperature 0 |
| `presence_penalty` | Accepted | **No:** even 2.0 did not change a 169-token output | Not sent (sending it would give false assurance); effectively 0 |
| `top_k`, `top_p`, `min_p` | Accepted | Yes at temperature 1; at temperature 0 none of them changed the output | Not sent |

Paper sentence: "Greedy decoding was used at temperature 0; we verified experimentally that different values of top_k, top_p and min_p did not change the output under this condition."

**Request body (final):** `model`, `input`, `temperature: 0`, `repeat_penalty: 1.0`, `max_output_tokens` (4096 / 12288), `store: false`; `stream: true` from 3 Dec. At load time: `--context-length 16384 --parallel 1`.

**Automatic template management from file (2 Dec 2026, `sablon_ayar.py`):** the template lives in LM Studio's per-model config file (`operation.fields[llm.prediction.promptTemplate].value.jinjaPromptTemplate.template`). The script added and removed the line and verified each time after reloading:

| Step | Template SHA-256 | Reasoning tokens | Total output | Input tokens |
|---|---|---|---|---|
| Line removed (on) | `fdc52c0a1809793dd287dbbfad6527a5c272f239127b8b5822492913685c3af5` | 350 | 402 | 12 |
| Line added (off) | `70bc39c033c42f02a1a364fafbbb91c90af4c0af5d8cca66a7f2af002cb9b02b` | 0 | 7 | 16 |
| Line removed again (on) | `fdc52c0a…` | 350 | 402 | 12 |

LM Studio applies an external file change at the next load. **Decision:** the run script sets, verifies and records the template itself before Qwen3 blocks; the Qwen3 template is no longer edited in the UI.

**LM Studio version and pending update (3 Dec 2026):** installed app **1.1.9+6**; an update **1.2.4+8** was downloaded but not installed. All tests so far ran on 1.1.9+6. Automatic engine-pack updates and deletion were on. **Decision:** the experiment stays on 1.1.9+6; automatic updates are disabled through the config files and the pending update is moved to quarantine.

**Settings lock (3 Dec 2026, `ayar_kilidi.py`).** The app-update download setting was already `false`, yet the update had been downloaded, so the setting is not trusted: the pending update is quarantined and its absence is checked every session. **Engine version:** selected `mlx-llm` 1.15.2 (installed 1 Dec 15:05; earlier tests on 1.13.1). The full run uses a single engine; all session-gate baseline sessions were on 1.15.2, so the baseline is valid. Settings changed from file: `autoUpdateExtensionPacks` and `autoDeleteExtensionPacks` → `false`; `justInTimeModelLoading` → `false` (so a request to an unloaded model does not silently load it with context 8192); `autoLoadBundledLLM` and `voice.autoLoadModel` → `false`; prompt disk cache `false` in all 10 models. **Applied 3 Dec 15:48;** `--denetle` passed; functional test passed (JIT off returns `model_not_found`; loads with context 16384 and parallel 1; check passes after restarting LM Studio).

**Pilot design and run script (3 Dec 2026, team decision; presented in the pilot report):**

| Topic | Decision | Reason |
|---|---|---|
| Pilot configurations | **m09 (Qwen3-4B thinking on)** added to the planned 2 configurations (m04, m11); pilot 24 → 36 runs | Switching arms is done by changing the template; it should be tested in the real flow before the full run |
| Family check (advisor, 1 Dec) | m01, m02, m05, m11; 2 prompts × 2 loads each | Identity after reload in all five families |
| Context condition | Strict upper bound in the plan (bytes + 256 + max output ≤ 16384), real token counts measured on the Mac | Each token is at least 1 byte; the bound is tokenizer-independent |
| Timestamps | Streaming requests (`stream: true`); the prefill window is measured from the `prompt_processing.start` event (instead of estimating "first token − TTFT") | Windows taken directly from events |
| Session start | No run without a settings-lock check and a session gate accepted within the last 3 hours | Catch environment and setting changes before measurement |

**Cooldown threshold (3 Dec 2026, team decision; the protocol says "thresholds are validated in the pilot"):** the protocol rule "mean power over the last 5 s ≤ 110% of the pre-block idle mean" was never met in the dry run; both runs hit the 180 s cap. Two causes: (1) the script re-parsed the whole power log every second, raising CPU power from 530 mW to 3900 mW (fixed); (2) with an idle baseline of 130 mW, 110% leaves only 13 mW, while the baseline reachable with a model in memory is ~235–300 mW. **New rule:** threshold = max(1.10 × baseline, baseline + 250 mW). The Nominal thermal state and ≥ 30 s conditions are unchanged.

**Pilot (5 Dec 2026):** 36/36 runs, 34 valid. The two invalid outputs (m04 `t1_1` TOON and TONL: `[4]` in the header with 3 rows below) and two partial scores (m09 `t3_1`: "is in effect" added to the alert text) were classified as model errors. Prompts and scorer were not touched; the freeze holds. A diagnostic column `sayim_hatasi` (declared count does not match rows in TOON/TONL) was added; it does not change scores.

**Second pilot (5 Dec 2026, team decision):** the protocol's pilot (P7.4) had 2 configurations; the first pilot used 3. A second pilot (186 runs) was added before the full run so that every one of the 12 configurations, 3 tasks and 6 formats runs at least once. Reason: the 14B models, the Qwen3-8B template switch and the task 2 prompts had never been tried. Pilot results are not part of the paper.

**Screen-sharing condition changed (5 Dec 2026, team):** the full run was to be done with screen sharing **off**, unattended. Reason: in 85 matched runs with sharing on (night of 5 Dec) and off (afternoon of 5 Dec), the energy difference had median −0.5% and range −1.5%…+2.6%; outputs were identical 90/90. In the night session, when sharing ended, the GPU frequency dropped to 1050–1510 MHz and 5 runs measured 3–35% low. A GPU-frequency guard (< 0.97 × 1578 MHz → rerun) and an idle-baseline guard (> 250 mW → remeasure) were therefore added. This replaced the 1 Dec "always with screen sharing on" decision.

**Two diagnostic columns in scoring (5 Dec 2026, team decision):** `sayi_duzeltilmis_gecerli` (valid once the TOON/TONL length header is replaced with the real count) and `ilk_satir_kaymasi` (first line indented exactly one space less than the rest). Neither changes the primary (`valid_strict`) or lenient (`valid_lenient`) score; both are reported to count error types. Pilot 2: 11 of 20 invalid TOON/TONL outputs were count errors only; first-line shift 4/186.

**Screen sharing does not stop the run (6 Dec 2026, team decision; replaces the 5 Dec "off" decision):** during the full run, opening screen sharing does not pause measurement (`--ekran-paylasimi serbest`). Reason: with sharing constantly on or constantly off, the energy difference over 85 matched runs is at measurement-noise level (median −0.5%); the only problem was the GPU frequency drop at the moment sharing ended, which the GPU-frequency guard catches. `kosu.py` records the sharing state at the start and end of every run (`ekran_degisti` = 1 if it changed). The GPU and idle guards remain. Runs with `ekran_degisti` = 1 are excluded in a sensitivity analysis.

**Stopping on environment failures (6 Dec 2026, team):** after a block is skipped, if the LM Studio server does not respond it is restarted once, and the session stops if that fails; the session also stops if two blocks in a row are skipped. This does not change the measurement method; it prevents the remaining blocks from being burned as "skipped" when the server crashes. The full-run duration estimate was updated to ~50–55 hours from Pilot 2 block times.

**Full-run decisions and per-run JSON (6 Dec 2026):** the full run is done in a single session; Llama-3.2-1B stays in the plan; room temperature is not recorded. A separate JSON file per run (input, reasoning, output, evaluation and every measurement stored for that run) is produced by `kosu_json.py`, separately from measurement.

**Full run started before advisor approval (6 Dec 2026):** the pilot report could not be shown to the advisor at the time; the full run started without waiting for approval, and the report is presented afterwards as "the run has started; decisions for your review". Decisions that can be reversed later (scoring, diagnostic columns, analysis rules, the `ekran_degisti` sensitivity analysis) can be recomputed from raw data. For decisions that determine the measurement itself (cooldown threshold, GPU/idle guards, screen sharing not stopping the run, request body, template), an objection from the advisor would require rerunning the affected part.

**Automatic post-run archive (6 Dec 2026):** when the plan finishes, `kosu_sonrasi.py` runs automatically: scorer self-check, scoring, per-run JSON, SHA-256 integrity list, full and light zip archives. Analysis and verification are done afterwards from this archive. If the scorer cannot run on the measurement machine (e.g. no Node), the per-run JSON files are written without scores and regenerated later; measurement is unaffected.

**Full run started (6 Dec 2026 01:09):** `plan_tam.json`, 3240 runs, 36 blocks, `--ekran-paylasimi serbest`, `kosu.py` version 2026-12-06b.

**Analysis plan frozen (6 Dec 2026 01:30, while the full run was in progress, before any data was seen):** the Turkish original `docs/frozen/analysis_plan_original_tr.md`, SHA-256 `db0eb5eb168b3ac6363d8c5c6ec0e2329ea5feaa7387d38b08ee104f01e15607`. Primary outcome: paired format/JSON energy ratio, separately for non-thinking and thinking groups (geometric mean, crossed configuration × input cluster bootstrap 95% interval), all runs included; correctness (`valid_strict`, Wilson), E/p and six predefined sensitivity analyses. Any later analysis change is recorded here as "post-plan".

**English translation of the documentation (6 Dec 2026):** README and documents translated to English for publication. `docs/ANALYSIS_PLAN.md` is a translation of the frozen plan with no change in content; the frozen Turkish file is kept byte-identical. Source code, file names and output columns stay in Turkish so that the script hashes recorded during measurement match the repository (`docs/GLOSSARY.md`).

**Repository language (6 Dec 2026):** documentation is in English; source code, file names, console messages and output columns stay in Turkish exactly as used during measurement, so that the recorded script SHA-256s match the repository. Turkish names are explained in `docs/GLOSSARY.md`.
