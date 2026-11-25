# KAITO TOOLKIT — STAGE 2 COMPLETION HANDOVER

**Date:** 25 November 2026  
**Prepared by:** Nova  
**Project owner:** Kaito  
**Requested reviewer:** Hermes  
**Review type:** Independent, read-only verification

## 1. Executive summary

Stage 1.1 Structure Engine has been formally accepted by Kaito, with 111/111 designated regression tests passing.

Stage 2 historical dataset generation has been completed following the approved Gate 1 and amended Gate 2 process.

Dataset root (external to this Git repository):

`C:\Users\HP\Documents\kaito-toolkit-calibration\eurusdm_v1\`

The out-of-sample partition is intended to remain sealed with status:

`SEALED_NOT_INSPECTED`

No displacement calibration or OOS performance inspection has been performed.

## 2. Gate 1 — Broker session verification

A temporary MQL5 `OnStart()` script was compiled and executed against Exness server `ExnessKE-MT5Trial10`, symbol `EURUSDm`.

Reported quote/trade session schedule:
- Sunday: 22:05–24:00
- Monday–Thursday: 00:00–24:00
- Friday: 00:00–21:59

Server timestamps were reconciled as UTC+0.

**Gate 1: PASSED.**

## 3. Gate 2 — Historical data reconciliation

Fresh read-only retrieval produced:

| Timeframe | Closed bars |
|---|---:|
| M1 | 744,367 |
| M15 | 49,721 |
| H4 | 3,215 |

Results:
- Invalid OHLC rows: zero.
- M15 versus M1 volume mismatches: zero.
- M15 OHLC-envelope mismatches: zero.
- H4 versus M1 volume mismatches: zero.
- H4 OHLC-envelope mismatches: zero.

The 475 M1 gaps were classified under Kaito's approved taxonomy:

| Classification | Count |
|---|---:|
| Weekly market closures | 104 |
| Christmas/New Year holiday closures | 4 |
| Rollover-window zero-tick intervals | 361 |
| Mid-session zero-tick interruptions | 6 |
| **Total** | **475** |

Important distinction: the 361 rollover-window intervals are not represented as formally confirmed broker-scheduled closures. They are classified under the approved rollover timing policy and supporting zero-tick/aggregate evidence.

**Gate 2: PASSED under the amended approved policy.**

## 4. Stage 2 dataset artifacts

The external dataset root contains:
- `01_raw/` — original M1, M15 and H4 exports.
- `02_utc_normalized/` — normalized M1, M3, M5, M15 and H4 data.
- `03_splits/` — Development, Validation and Out-of-Sample partitions.
- `DISCONTINUITY_AUDIT.md`
- `DATASET_MANIFEST.json`
- `DATASET_COMPLETION_SEAL.json`

Reported normalized row counts:

| Timeframe | Rows |
|---|---:|
| M1 | 744,367 |
| M3 | 247,815 |
| M5 | 148,620 |
| M15 | 49,721 |
| H4 | 3,215 |
| **Total** | **1,093,738** |

The dataset uses the approved chronological 24-month split:
- Development: first 12 months.
- Validation: next 6 months.
- OOS: final 6 months.

No random shuffling or fabricated candles were used.

## 5. OOS protection

The OOS partition was generated and sealed without inspecting its displacement metrics, quantiles or candidate labels.

Required status:

`SEALED_NOT_INSPECTED`

Hermes must not inspect OOS performance or use OOS observations for threshold selection during this review.

## 6. Requested independent review

Please perform a read-only review of:

1. Dataset directory completeness and expected artifacts.
2. Manifest schema and consistency with actual files.
3. SHA-256 integrity of every registered artifact.
4. Manifest hash recorded in the completion seal.
5. Exact chronological split boundaries, non-overlap and row conservation.
6. M1-to-M3/M5 aggregation rules and partial-bucket handling.
7. Discontinuity audit counts and ATR reset policy.
8. Whether normalized timeframe reset markers agree with the approved policy and manifest.
9. Whether the raw exports remain preserved and unchanged.
10. Whether the OOS seal is intact and no OOS performance analysis has occurred.

Report each finding as:
- VERIFIED
- DISCREPANCY
- UNVERIFIABLE
- NOT REVIEWED

Do not modify files, regenerate artifacts, inspect OOS performance, tune thresholds, connect to MT5, or begin Stage 3.

## 7. Known verification caveat

The generation workflow completed, but the final tool output confirming every registered artifact hash and all final metadata checks was not fully captured in the execution record.

Therefore, independently verify the manifest, seal and actual artifact hashes before declaring integrity fully verified.

There is also a specific item requiring inspection: actual `atr_warmup_reset` marker counts in normalized M15/H4 CSVs. Earlier generation logic may have carried M1 reset markers into those files. Do not assume the expected zero counts without checking the actual files.

If a discrepancy is found, report it. Do not repair it without Kaito's explicit authorization.

## 8. Current project boundary

- Stage 1.1 Structure Engine: ACCEPTED & CLOSED.
- Stage 2 historical dataset: GENERATED; integrity review requested.
- Stage 3 displacement calibration: NOT STARTED.
- OOS: SEALED_NOT_INSPECTED.
- No Stage 3, OOS inspection, Gate B execution or Stage 2 regeneration is authorized by this handover.

**Requested verdict:** Independent read-only Stage 2 artifact-integrity review, with explicit evidence and any unresolved discrepancies.
