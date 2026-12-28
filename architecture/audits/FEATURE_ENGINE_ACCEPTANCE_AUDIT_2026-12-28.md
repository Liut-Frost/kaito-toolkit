# Feature engine independent acceptance audit — 2026-12-28

Host: `DESKTOP-0CV9UJB`. Run: `run_20261228_mt5_validation`.

Decision: **conditionally accepted** for research-feature extraction on caller-supplied, contiguous, single-offset bars.

This engine is **not** a trading model. A completed sequence is a research classification. It is not an entry and it does not authorize an order.

The decision is not based on a previous checkpoint. The suite was run again in this audit. Three safety defects were reproduced, fixed, and retested. Passing tests are necessary evidence. They are not the acceptance by themselves.

## 1. Modules reviewed

Reviewed in full, with the feature tests and `correction_v1/master_checkpoint.md`:

| Module | Role | Audit result |
|---|---|---|
| `types.py` | Frozen bars, levels, windows, feature records. Raw and normalized symbols are separate fields. | No defect. |
| `clock.py` | Aware timestamps, series order, cutoff prefix. | One safety defect, fixed. Weekend and post-cutoff gaps stay refused. |
| `candle.py` | Body, wicks, close location, returns. Zero range and zero open do not divide. | No defect. |
| `sweep.py` | Wick take is strict. Equality is a touch. The level is caller-supplied. | No safety defect. `None` is used for two different refusals. See limitations. |
| `structure.py` | Body close strictly beyond the level. Wick is not a break. Prior direction is required. | No safety defect. Same `None` ambiguity as sweeps. |
| `displacement.py` | Prior-only mean. No 70% body and no 1.5 ATR gate. A threshold is caller configuration. | No defect. |
| `fvg.py` | Three-candle gap. Bullish is `bar3.low > bar1.high`. Bearish is `bar3.high < bar1.low`. Equality is no gap. | One safety defect, fixed. |
| `fractal.py` | External swings keep the caller's price. Fractals wait for the right-side close. Ties do not confirm. | No safety defect. |
| `smt.py` | EURUSD/GBPUSD positive. EURUSD/DXY and GBPUSD/DXY inverse. Windows must overlap. | One safety defect, fixed. |
| `tier0.py` | Primitive presence. `tier0_sequence_completed` stays false. | Left as a safeguard. It does not prove order. |
| `sequence.py` | New ordered validator. | Added in this audit. |
| `__init__.py` | Exports. Does not place orders. | Updated only to export the validator. |

The parent package `kaito_training/__init__.py` does not import the feature package. Its SHA256 prefix is still `E33A312E9A264EE5`.

## 2. Defects found

### 2.1 Cross-instrument midpoint touch — major, fixed

`midpoint_interactions` chose the formation bar by comparing `raw_close_time` strings. It did not require the gap's bar ids or instrument.

A probe built a bullish EURUSD gap and passed a GBPUSD series with the same clock. The function returned a GBPUSD touch, `g4`, at `2025-04-01T13:00:00+00:00`. That is a false interaction, not an unknown.

Impact: a later bar on another feed could be stored as a touch of a gap it did not form.

### 2.2 Same instant stored under another offset — major, fixed

`datetime` equality treats `2025-04-01T12:00:00+03:00` and `2025-04-01T09:00:00+00:00` as the same instant. `validate_bar` used that equality to bind a raw stamp to the stored field.

A probe passed the `+03:00` strings with UTC fields. `candle_facts` accepted them and published `known_at_raw` as `+03:00` with `known_at` as `+00:00`. The same bind existed for cutoffs, reference levels, and event windows.

Impact: the raw broker offset could be replaced by a different label on the feature clock. The package is required to refuse that, not to convert it.

The causality pass called this non-moving because the instant does not change. The code review and the probe disagree with that conclusion. The stored offset is part of the clock. Losing it is a safety defect.

### 2.3 SMT leg header did not have to match its bars — major, fixed

`evaluate_smt` stamped `smt_leg_taken` with `leg.instrument` even when the bars and the reference belonged to another instrument.

A probe used an EURUSD header over GBPUSD bars. The result was `aligned`, `raw_symbol=EURUSDm`, `normalized_symbol=EURUSD`, `source_bar_ids=('gb0',)`, value `1.0`.

Impact: a divergence fact could name the wrong symbol. A missing counterpart is supposed to stay unknown. This path invented a leg.

### 2.4 Ordered Tier 0 proof was absent — gap, closed by a separate validator

`tier0_facts()` still returns `tier0_sequence_completed=False` when every boolean is true. That safeguard is correct and was left in place. Booleans cannot prove that the sweep, the displacement, the gap, and the midpoint touch happened in that order.

`validate_tier0_sequence()` now requires the caller to name each step. It recomputes the sweep, the displacement comparison, the gap, and the midpoint test from those bars. It does not search the series for a replacement step.

## 3. Fixes

| Fix | File | What changed |
|---|---|---|
| Bind a gap to its three bar ids, require those bars to be consecutive, and require the stored prices to match. | `training/kaito_training/features/fvg.py` | `_confirm_gap` |
| Refuse a raw stamp whose offset differs from the stored field, before any feature is computed. | `training/kaito_training/features/clock.py` | `_bind`, used by bar, cutoff, reference, window, and `known_by` |
| Refuse an SMT leg whose header instrument is not the bar instrument. | `training/kaito_training/features/smt.py` | `_leg_scan` |
| Add the ordered research classifier. `tier0_facts()` is unchanged in behavior. | `training/kaito_training/features/sequence.py` | `validate_tier0_sequence` |
| Export the validator. | `training/kaito_training/features/__init__.py` | one export |
| Point readers at the validator without flipping the old flag. | `training/kaito_training/features/tier0.py` | docstring only |

A completed verdict forces `is_entry` false, `authorizes_order` false, and `kaito_policy` false. The displacement comparison is the caller's metric and threshold. The module contains no `0.70` and no `1.5`. If the caller omits the comparison, the sequence stays incomplete. The function does not invent a threshold and does not treat a failed comparison as a pass.

## 4. Tests that prove the fixes

New file: `training/tests/test_features_audit.py`. Synthetic bars only.

| Defect or rule | Test |
|---|---|
| Cross-instrument midpoint, and a forged midpoint on the real bars | `test_another_instrument_with_the_same_clock_is_not_the_formation` |
| `+03:00` raw stamp with a UTC field, on a bar and on a cutoff | `test_same_instant_in_another_offset_is_not_relabelled` |
| EURUSD header over GBPUSD bars | `test_smt_leg_header_must_match_its_bars` |
| Named steps complete, timestamps increase, future bar is absent, `tier0_facts()` stays false, no entry | `test_named_steps_complete_without_becoming_an_entry` |
| A true `is_entry` on a completed verdict is refused | `test_completion_cannot_be_relabelled_as_an_order` |
| Missing touch is not filled in from a later bar that does touch | `test_missing_touch_is_not_inferred_from_a_later_bar` |
| Reversed order, same-bar order, unlinked gap, equality that is only a touch | `test_wrong_order_same_bar_and_unlinked_gap_are_rejected` |
| Bearish boundary equality is no gap. A touch before formation is rejected. A caller threshold of 0.99 that fails does not complete. A short prior window is not shrunk. | `test_boundary_gap_premature_touch_and_failed_threshold` |
| Naming a bar after the cutoff does not complete the sequence and emits no feature | `test_a_named_bar_after_cutoff_does_not_complete_the_sequence` |
| Bearish `bar3.high == bar1.low` is no gap. `high == midpoint` counts only after formation. | `test_bearish_equality_is_not_a_gap_and_high_equals_midpoint_counts` |
| GBPUSD/DXY inverse, one-sided disagreement is diverged, opposite sides on a positive pair are refused | `test_gbpusd_dxy_inverse_and_disagreement` |
| No bar inside the window stays unknown, not false | `test_no_bars_in_the_window_stays_unknown` |
| Duplicate ids, a 48-hour hole, a hole after cutoff, and post-cutoff sweep or structure silence | `test_duplicate_ids_weekend_gap_and_post_cutoff_silence` |

Existing suites still cover bullish equality, overlap, formation time, a premature wide bar, EURUSD/GBPUSD, EURUSD/DXY, screenshot independence, same-date disjoint windows, takes outside the intersection, a multi-bar miss stamped on the last bar, and the always-false `tier0_facts()` flag.

## 5. Test evidence

### Baseline, before these corrections

Independent run. Not copied from the earlier checkpoint.

- Working directory: `C:\Users\Kelvin Kuria\Documents\Kaito Research Workspace\research_pipeline_runs\run_20261228_mt5_validation\training`
- Command: `python -W default -m unittest discover -s tests -t . -p "test_*.py"`
- Result: `Ran 64 tests in 0.077s` / `OK`
- Passed 64, failed 0, skipped 0, errors 0
- Exit code 0
- Warnings: none printed

### Targeted regression after the corrections

- Same working directory
- Command: `python -W default -m unittest tests.test_features_audit tests.test_features_causality tests.test_features_smt_tier0 tests.test_features_fvg_fractal -v`
- Result: `Ran 34 tests in 0.020s` / `OK`
- Exit code 0
- Warnings: none printed

### Complete suite once after the corrections

- Same working directory
- Command: `python -W default -m unittest discover -s tests -t . -p "test_*.py"`
- Result: `Ran 77 tests in 0.069s` / `OK`
- Passed 77, failed 0, skipped 0, errors 0
- Exit code 0
- Warnings: none printed
- The 13 new tests are the difference from the 64-test baseline.

## 6. Overly restrictive validation

These rules refuse inputs that a later session calendar might allow. They do not leak future bars. They were not loosened.

- `validate_series` requires every next open to equal the previous close, including bars that close after the cutoff. A weekend-sized hole of 48 hours raises `timeframe_continuity`. A one-hour hole after the cutoff also refuses the whole series, so a valid prefix is not returned.
- Bar duration must equal the timeframe exactly. `D1` is 86400 seconds and `W1` is 604800 seconds. A broker week that is not that length is refused.
- `make_swing_reference` validates the whole supplied series with no cutoff. A later broken bar vetoes the call. It cannot replace the swing price.
- `sweep_bar` and `structure_bar` return `None` both when the level is not yet known and when the bar closes after the cutoff. Nothing is emitted. The caller cannot tell those two causes apart from the return value alone.
- Screenshot strings are checked for naive or unknown text, then ignored. A screenshot in a different offset does not reject a valid overlap, and it does not create one.

U-LONDON, U-ROLLOVER, and U-DXY remain unresolved. This audit does not invent a session calendar or a dollar series.

## 7. Remaining limitations

- The engine has not been run on real MT5 bars. Naive historical stamps are refused. An unknown server offset is refused. A `Z` suffix does not set `server_offset_known`.
- `tier0_facts()` can list four established primitives and still be incomplete. Order is proven only by `validate_tier0_sequence()`, and only for the bars the caller names.
- Sequence completion uses the caller's displacement comparison. That comparison is recorded on the verdict. It is not Kaito policy. A low caller threshold can mark a structurally ordered series complete. The verdict still is not an entry.
- A sweep or structure reference keeps `source_bar_id`, but the price is not re-read from that bar. `make_swing_reference` does require the price to be that bar's high or low. Callers must not treat those two objects as the same check.
- DXY is context only. The engine will not choose a DXY feed.
- No feature reads a Discord annotation. An annotation is not market proof.
- The eight archive rows were not relabelled. They still lack the paired numeric swings, one shared event window, and an established server offset that this engine would require.

## 8. Acceptance

**Conditionally accepted** for research-feature extraction.

The condition is the input contract:

- One instrument per series, with raw symbol, normalized symbol, broker feed, and role stored separately.
- Timezone-aware open and close, one offset, and `server_offset_known` true because that offset was established outside this package.
- Contiguous bars whose open, close, and timeframe duration agree.
- An explicit cutoff. Bars that close after it are not feature values.
- Caller-supplied levels, swings, SMT relationship, and any displacement threshold.
- Ordered Tier 0 claims go through `validate_tier0_sequence()`. `tier0_facts()` stays incomplete.

**Rejected** as a trading model, an entry engine, an order engine, a reader of raw MT5 history, and a labeler of the current archive rows.

Explicit confirmation: this is not yet a trading model. No coefficient was fit. No score, order, modification, or close is produced. `EXECUTION_AUTHORIZED` is not granted by this package.

## Protected files

SHA256 prefixes checked after the edits. They match the pre-audit record.

| File | Prefix | Bytes |
|---|---|---|
| `dataset/records.json` | `920E1729D005549B` | 49594 |
| `dataset/eligibility_audit.json` | `1F3B1B844EA12A62` | 14134 |
| `labels/review_queue.json` | `543AAC0A8773BA2D` | 17104 |
| `labels/label_workflow.md` | `78F6320CDBF4C548` | 8160 |
| `labels/label_record.schema.json` | `F8EC2B943D3B17CF` | 20668 |
| `training/kaito_training/dataset.py` | `51D55A24BCE297FA` | 9586 |
| `training/kaito_training/eligibility.py` | `1A196C91287FFE02` | 15366 |
| `training/kaito_training/gate.py` | `0C98784EF0E45D9D` | 24438 |
| `training/kaito_training/split.py` | `7A6FA033130278BD` | 9405 |
| `training/kaito_training/model.py` | `33C3BCE9A4498011` | 5856 |
| `training/kaito_training/__init__.py` | `E33A312E9A264EE5` | 191 |
| `training/tests/test_adversarial_gate.py` | `37273079C1A37CE1` | 15183 |
| `training/tests/test_timestamp_regression.py` | `EC941FE37CB634A6` | 7779 |
| `training/tests/test_train_gate.py` | `2988001938B1BD95` | 15912 |
| `training/train_when_eligible.py` | `EBD7DC718E6B912B` | 875 |

No real MT5 bars were pulled. No dataset row or label was edited. No model was trained. No production repository, dashboard, journal, or broker connection was changed. No order was sent. No Git commit or push was made. The run directory has no `.git` directory.
