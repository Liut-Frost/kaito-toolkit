# Kaito Toolkit — Displacement Calibration Protocol

**Document:** `forex-ict/docs/DISPLACEMENT_CALIBRATION_PROTOCOL.md`  
**Protocol version:** 1.0  
**Approval status:** STAGE 1 PROTOCOL DESIGN COMPLETE & LOCKED  
**Approved by:** Kaito  
**Approval date:** 2026-11-25  
**Execution status:** NOT AUTHORIZED — Stage 2 requires separate explicit authorization

---

## 1. Purpose and governance boundary

This protocol defines the read-only historical calibration methodology for the single-candle and multi-candle displacement qualification paths specified by MODEL_SPEC v3 Revision 3, §11.3.

The purpose is to calibrate numerical thresholds against historical Exness MT5 `EURUSDm` data while controlling lookahead, hindsight tuning, sample leakage and overfitting.

Approval of this document authorizes the protocol design only. It does **not** authorize:
- MT5 initialization, terminal/account inspection or market-data retrieval.
- Historical dataset preparation or calibration execution (Stage 2).
- Source-code or test changes.
- Threshold changes or amendments to MODEL_SPEC.
- Git staging, commits or other Git mutations.
- Gate B, Stage 2 implementation or any later project stage.

Each later activity requires its own explicit authorization. Historical calibration is analytical and read-only.

## 2. Instrument and timeframe scope

**Instrument:** Exness MT5 `EURUSDm`.

Calibration covers four independently evaluated timeframes:

| Timeframe | Historical source | Calibration role |
|---|---|---|
| H4 | Native Exness MT5 H4 bars | Higher-timeframe displacement |
| M15 | Native Exness MT5 M15 bars | Intermediate-timeframe displacement |
| M5 | Aggregated from Exness MT5 M1 | Lower-timeframe entry displacement |
| M3 | Aggregated from Exness MT5 M1 | Lower-timeframe entry displacement |

M3 and M5 candles must be constructed consistently from M1 data using their defined candle boundaries. No silent interpolation, fabricated OHLC values or concealed missing intervals are permitted.

Thresholds are evaluated independently for H4, M15, M5 and M3. A threshold calibrated on one timeframe must not be presumed valid on another.

## 3. Historical sample size and chronological split

**Target historical span:** 24 months of continuous available `EURUSDm` history.  
**Minimum fallback:** 12 months, permitted only when Exness MT5 M1 historical depth is capped earlier and prevents obtaining the 24-month target.

No shorter fallback is authorized by this protocol.

### 3.1 Twenty-four-month target

| Chronological segment | Months | Purpose |
|---|---:|---|
| Development | 1–12 | Threshold exploration and candidate selection |
| Validation | 13–18 | Check frozen candidate thresholds |
| Out-of-Sample | 19–24 | Final blind verification |

### 3.2 Twelve-month minimum fallback

| Chronological segment | Months | Purpose |
|---|---:|---|
| Development | 1–6 | Threshold exploration and candidate selection |
| Validation | 7–9 | Check frozen candidate thresholds |
| Out-of-Sample | 10–12 | Final blind verification |

There is no random shuffling. Chronological order is preserved throughout dataset preparation, labelling, calibration and evaluation. The selected span, exact UTC boundaries, available bar counts and any broker-history limitation must be recorded before analysis.

Development may be used to explore thresholds. Candidate thresholds must be frozen before Validation. Out-of-Sample remains blind until the candidate and evaluation procedure are frozen.

## 4. Data integrity, timestamps and ATR continuity

### 4.1 Timestamp and OHLC integrity

Preserve exact broker timestamps and convert timestamps to UTC without losing the original broker-time mapping. Preserve source OHLC values and record aggregation provenance for M3/M5 bars.

For ATR inputs, high, low and close must exist and be finite, with `high >= low >= 0`. Invalid rows must be recorded; they must not be silently repaired or interpolated.

Flag genuine intraday discontinuities and retain sufficient metadata to distinguish them from normal market-session closures.

### 4.2 Approved prior Wilder ATR(14) contract

For evaluation candle `e`, the ATR benchmark must use only information available before that candle begins. Candle `e` is excluded from its own ATR benchmark.

True range across continuous valid trading bars is:

`TR_i = max(H_i - L_i, abs(H_i - C_{i-1}), abs(L_i - C_{i-1}))`

The immediately preceding continuous valid close is used.

- Normal Exness MT5 forex weekend and holiday session closures do not reset ATR warm-up. Monday's first candle uses Friday's close for true range and continues Wilder smoothing.
- A corrupt/invalid OHLC row or unexpected intraday missing-bar interval breaks continuity.
- A corrupt row contributes no true-range observation.
- The first valid candle after a genuine discontinuity contributes range-only true range: `H_i - L_i`.
- After a genuine discontinuity, reset the 14-observation warm-up. ATR remains unavailable until 14 consecutive valid true-range observations have accumulated after the gap.
- Seed ATR with the simple average of those first 14 valid true-range observations, then resume Wilder smoothing.
- Fewer than 14 valid prior observations, or an ATR that is zero, negative or non-finite, is unavailable and must fail closed.

The session-closure interpretation is based on the Exness MT5 forex session calendar. Discontinuity detection and every reset must be auditable in the prepared dataset.

## 5. Ground-truth reference methodology

The reference methodology has two complementary layers. The complete event population describes the distribution of structural breaks; the independently labelled audit subset provides a human-reviewed reference for displacement discrimination.

### 5.1 Layer 1 — Complete external-break distribution

Evaluate all eligible external structural breaks emitted by the frozen Stage 1.1 structure engine within each chronological split and timeframe.

For each eligible event, record at minimum:
- Instrument, timeframe, event timestamp and decision index.
- Structural-break direction and event identity.
- Single-candle range/prior-ATR expansion, body/range ratio and directional close location.
- Multi-candle expansion `E`, expansion speed `Q`, duration `N` and diagnostic path efficiency `F`.
- Single-path and multi-path evaluation statuses.
- Event-level `qualified` and `qualified_by` results.
- Relevant data-quality, ATR-availability and discontinuity flags.

Inspect the empirical distributions, including the 10th, 25th, 50th, 75th and 90th percentiles. Quantiles are descriptive evidence; they are not ground-truth labels and do not by themselves establish genuine ICT displacement.

### 5.2 Layer 2 — Independently labelled audit subset

Create a manually reviewed audit subset from each timeframe and chronological split. Each reviewed event receives exactly one of these labels:

1. **Clear displacement** — convincing directional expansion associated with structural delivery.
2. **Slow drift / non-displacement** — gradual movement that should not qualify as displacement.
3. **Ambiguous** — insufficient evidence for a confident positive or negative classification.

Mandatory safeguards:
- Reviewers must not see candidate numerical thresholds or calculated qualification outcomes while assigning labels.
- Labels must be based on price-action evidence, not whether a proposed formula passes.
- Review context must stop at the event's decision time; future candles must not influence the label.
- Record the reason for each classification.
- Freeze Development labels before candidate threshold selection.
- Validation and Out-of-Sample labels must not be used to tune thresholds.

The complete event distribution and manually labelled subset must remain distinguishable in reports. Do not represent unlabelled events as manually verified ground truth.

## 6. Measurement architecture and event-level attribution

The measurement architecture below is locked. Numerical qualification thresholds remain pending calibration and subsequent approval.

### 6.1 Single-candle path

For evaluation candle with high `H`, low `L`, open `O`, close `C`, and valid prior ATR benchmark `A`:

- Total range: `R = H - L`.
- Body: `B = abs(C - O)`.
- Range expansion: `E_R = R / A`.
- Body dominance: `D = B / R`.
- Directional alignment: bullish when `C > O`; bearish when `C < O`.
- Bullish close location: `(C - L) / R`.
- Bearish close location: `(H - C) / R`.

Zero-range and invalid-data guards must run before any division by range. Invalid or unavailable ATR fails closed. Numerical thresholds and mandatory qualification criteria for range expansion, body dominance and close location remain unapproved.

### 6.2 Multi-candle path

The multi-candle leg is fixed at the structural event boundary:

- `o = structural_origin.pivot_index`.
- `e = mss_break_index`.
- The leg is the inclusive interval `[o, e]`, immutable at decision index `e`.
- No retrospective launch-candle selection or later endpoint confirmation is permitted.

For bullish movement:

`M = C_e - L_o`

For bearish movement:

`M = H_o - C_e`

With valid prior ATR `A`:

- Net expansion: `E = M / A`, requiring `M > 0`.
- Candle-interval count: `N = e - o`; `N = 0` makes the multi-candle path inapplicable; `N >= 1` is valid.
- Expansion speed: `Q = M / (A * N) = E / N`, the primary anti-slow-drift measurement.
- Path efficiency diagnostic: `F = abs(C_e - C_o) / sum(abs(C_i - C_{i-1}))` for `i = o+1 ... e`.

All closes used by `F` must be valid and finite. If any is invalid, `F` is NaN/None. If all are valid and the denominator is zero, `F = 1.0`. `F` is diagnostic only, not an independent qualification gate.

An optional `max_displacement_bars` may be None or a configurable integer >= 1. It is independent of `max_catalyst_lookback`. Leg measurement and numerical thresholds remain pending approval.

### 6.3 Independent paths and event-level precedence

Single-candle and multi-candle paths independently evaluate the same structural break. Each path retains its own status and diagnostic result.

The event-level result is:
- `qualified: true` and `qualified_by: "single_candle"` if the single-candle path qualifies.
- Otherwise, `qualified: true` and `qualified_by: "multi_candle"` if the multi-candle path qualifies.
- Otherwise, `qualified: false` and `qualified_by: null`.

If both paths qualify, single-candle wins event-level attribution while the multi-candle pass remains visible diagnostically. One movement must not be double-counted as two qualified events. Until numerical thresholds are approved, both paths remain fail-closed as `UNAVAILABLE_PENDING` where the pending contract applies.

## 7. Quantitative acceptance criteria — pre-committed

The following eight criteria are approved before historical data access. They apply independently to each timeframe: H4, M15, M5 and M3.

### 7.1 Clear-displacement recall

**Cutoff: >= 80%.**

Among manually labelled Clear displacement events, at least 80% must have event-level `qualified == true`.

### 7.2 Slow-drift false-positive rate

**Cutoff: <= 10%.**

Among manually labelled Slow drift / non-displacement events, no more than 10% may have event-level `qualified == true`.

### 7.3 Ambiguous-event qualification cap

**Cutoff: <= 35%.**

No more than 35% of manually labelled Ambiguous events may qualify.

### 7.4 Multi-candle incremental contribution

**Cutoff: 10–50% of all event-level qualified events.**

Calculate:

`(Multi-only qualified events / All qualified events) * 100`

A Multi-only event is one for which the multi-candle path qualifies and the single-candle path does not, so that `qualified_by == "multi_candle"`.

Separately report the multi-candle path's total pass rate, including events where it passes but single-candle precedence determines event-level attribution. This avoids confusing exclusive event attribution with the path's total diagnostic contribution.

### 7.5 Overall external-break qualification rate

**Diagnostic guardrail: 20–65%.**

Calculate the percentage of all eligible external structural breaks that qualify. This is a diagnostic sanity check, never a target to game or a reason to force thresholds to a desired signal frequency. Labelled discrimination metrics take priority.

### 7.6 Validation and Out-of-Sample stability

Relative to Development:
- Clear-displacement recall may drop by no more than 10 percentage points.
- Slow-drift false-positive rate may increase by no more than 5 percentage points.

Apply these comparisons separately to Validation and Out-of-Sample, for every timeframe. Candidate thresholds must be frozen before Validation and remain unchanged for blind Out-of-Sample verification.

### 7.7 Prefix invariance and reproducibility

**Cutoff: 100%, zero mismatches.**

Qualification results must be identical under truncated-prefix replay and repeated runs on identical historical inputs. Any mismatch is a failure; no tolerance is permitted.

### 7.8 Minimum labelled audit sample size

Minimum per timeframe, per chronological split:

| Split | Clear displacement | Slow drift / non-displacement | Ambiguous | Total minimum |
|---|---:|---:|---:|---:|
| Development | 20 | 20 | 20 | 60 |
| Validation | 20 | 20 | 20 | 60 |
| Out-of-Sample | 20 | 20 | 20 | 60 |

These minimums apply independently to H4, M15, M5 and M3. Report actual denominators and 95% confidence intervals alongside all percentage metrics.

If any timeframe/split/category fails its minimum, record **INSUFFICIENT SAMPLE — NOT APPROVED** for that timeframe. Do not relax or revise sample requirements after seeing results. A combined sample across timeframes cannot compensate for an insufficient individual timeframe.

### 7.9 Metric interpretation and failure handling

A timeframe must satisfy the applicable labelled performance, stability, reproducibility and sample-size criteria. The 20–65% overall qualification rate remains diagnostic only and must not override labelled evidence.

If a timeframe fails an acceptance criterion, record the failure. Do not tune against its Out-of-Sample results. Any renewed calibration requires a newly versioned calibration cycle, threshold exploration confined to Development data, frozen candidates before Validation, and fresh unseen data reserved for a subsequent blind Out-of-Sample evaluation.

Report denominators, numerators, percentages and 95% confidence intervals. Do not present a point-estimate pass as proof of statistical certainty.

## 8. Calibration workflow and authorization gates

1. **Stage 1 — Protocol design:** define and approve this written protocol and pre-committed acceptance criteria. Status: COMPLETE & LOCKED.
2. **Stage 2 — Historical dataset preparation:** requires separate explicit authorization before any MT5 access, historical retrieval or dataset preparation. Work is read-only.
3. **Development calibration:** explore candidate numerical thresholds using Development only.
4. **Validation:** evaluate frozen candidate thresholds on Validation; do not tune using Validation outcomes.
5. **Out-of-Sample:** perform final blind verification using the frozen candidate thresholds.
6. **Threshold decision:** present the complete evidence, failures and limitations for Kaito's explicit review and approval. Numerical thresholds are not approved merely because calibration has been run.
7. **Specification amendment:** only after explicit threshold approval may MODEL_SPEC v3 §11.3 be amended under the project's document-control process.

No later stage is automatically authorized by completion of an earlier stage.

---

## Approval record

**Kaito decision — 2026-11-25:** Approved Protocol §§1–8, including the 24-month target / 12-month minimum fallback, chronological split, H4/M15/M5/M3 scope, two-layer ground-truth methodology, and refined eight quantitative acceptance criteria with all three methodological refinements.

**Status:** STAGE 1 PROTOCOL DESIGN COMPLETE & LOCKED.

**Boundary:** This approval is for the written calibration protocol only. Stage 2 historical MT5 dataset preparation and all subsequent work require separate explicit authorization.

*End of protocol.*
