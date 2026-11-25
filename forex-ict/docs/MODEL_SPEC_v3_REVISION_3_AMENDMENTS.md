# MODEL SPECIFICATION v3 — REVISION 3
## Consolidated approved amendments to Revision 2

**Status:** HISTORICAL AMENDMENT SNAPSHOT — superseded where inconsistent by the 2026-11-24 supplemental decision record below and the standalone Revision 3 specification.  
**Revision:** 3  
**Base document:** MODEL_SPEC v3 — Revision 2 supplied by Kaito on 2026-11-23  
**Purpose:** Consolidate all subsequently approved structure-engine decisions.  
**Implementation status:** Not authorized.

> **Document handling:** This file is retained as an amendment-history snapshot. The complete standalone Revision 3 specification is the canonical reading copy; the 2026-11-24 supplemental decision record at the end of this file supersedes conflicting open/pending statements in this historical snapshot. MODEL_SPEC v2 remains preserved and unchanged.

---

# 1. Approved decisions incorporated

## 1.1 §3.4 — Geometric ITH/ITL and LTH/LTL qualification

### Geometric ITH (ITL mirrored)

Let S be the chronologically ordered list of confirmed STH pivots, sorted by pivot_index. A candidate C = S[k] may be promoted only when all conditions hold:

1. The immediately adjacent pivots exist: L = S[k-1] and R = S[k+1].
2. R.confirmed_index <= eval_index.
3. Strict inequality: L.price < C.price and R.price < C.price.
4. For every closed candle t in (C.pivot_index, R.confirmed_index], close[t] <= C.price.
5. C has not already been promoted to ITH or LTH.

On qualification:
- C.tier = "ITH"
- C.qualification_source = "geometric"
- C.confirmed_ith_index = R.confirmed_index

ITL is the exact mirror using confirmed STL pivots, with both neighbours strictly higher than C and close[t] >= C.price.

### Geometric LTH (LTL mirrored)

Apply the same immediately-adjacent rule to the chronologically ordered list I of confirmed ITH pivots, including geometric and fvg_rebalance qualifications.

For candidate C = I[k]:
- L = I[k-1], R = I[k+1].
- R.confirmed_ith_index <= eval_index.
- L.price < C.price and R.price < C.price.
- For every closed candle t in (C.pivot_index, R.confirmed_ith_index], close[t] <= C.price.

On qualification:
- C.tier = "LTH"
- C.confirmed_lth_index = R.confirmed_ith_index

LTL mirrors the inequalities and uses ITL pivots and confirmed_itl_index.

### Historical immutability and active eligibility

A completed tier promotion is permanent historical metadata. A later structural break does not erase the historical ITH/ITL/LTH/LTL classification. A later break does, however, make that swing ineligible as an unbroken active external boundary.

For geometric qualification, adjacent-pivot selection is O(1); the unbroken-center candle check is a bounded interval scan and must inspect only closed candles through the right-flank confirmation index. No candle after that confirmation index may affect the historical promotion decision.

## 1.2 §4.1 — External transition identity and consecutive breaks

### Bullish transition

When price breaks ext_high:
- Capture the broken swing as transition_origin_high.
- Clear ext_high and both internal pointers.
- Establish/update ext_low as the lowest eligible confirmed swing low (STL, ITL, or LTL) whose pivot lies in [transition_origin_high.pivot_index, current_break_index] and whose confirmed_index <= current_break_index.
- Keep transition_origin_high fixed throughout the pending bullish transition.
- If another higher continuation break occurs while ext_high is None, expand the search endpoint to that break and recalculate ext_low over the full range from the fixed origin. Suppress duplicate external break events for the same pending transition.
- End the pending transition when a newly confirmed LTH with pivot_index > transition_origin_high.pivot_index populates ext_high; clear transition_origin_high.
- Alternatively, if price closes below the candidate ext_low, process a bearish external reversal.

### Bearish transition (exact mirror)

When price breaks ext_low:
- Capture the broken swing as transition_origin_low.
- Clear ext_low and both internal pointers.
- Establish/update ext_high as the highest eligible confirmed swing high (STH, ITH, or LTH) whose pivot lies in [transition_origin_low.pivot_index, current_break_index] and whose confirmed_index <= current_break_index.
- Keep transition_origin_low fixed throughout the pending bearish transition.
- Consecutive lower continuation breaks expand the search endpoint while retaining the fixed origin; suppress duplicate events for the same pending transition.
- End the pending transition when a newly confirmed LTL with pivot_index > transition_origin_low.pivot_index populates ext_low; clear transition_origin_low.
- Alternatively, a close above candidate ext_high triggers bullish external reversal.

### Reference names

Use transition_origin_high and transition_origin_low. Do not use the overloaded previous_ext_low name.

For a bearish reversal during a pending bullish transition, retain the candidate/broken ext_low as broken_ext_low, use it to bound the new ext_high search, then assign it to transition_origin_low. The bullish mirror uses broken_ext_high and transition_origin_high.

The transition origin is the original broken external terminus and remains fixed across continuation breaks. Candidate selection must be deterministic. Where multiple eligible swings share the same extreme price, select the most recently confirmed candidate; if confirmation indices also tie, select the later pivot_index. This tie-break is an engineering determinism rule, not a change to the structural price extreme.

## 1.3 §4.4 — MSS structural origin

structural_origin is the pivot_index of the opposing structural extreme initiating the reversal leg leading to mss_break_index.

For bullish MSS, select the lowest eligible confirmed swing low between the broken high's pivot_index and mss_break_index. For bearish MSS, select the highest eligible confirmed swing high in the mirrored range.

Eligibility:
- swing.confirmed_index <= mss_break_index
- Any confirmed tier is eligible: STH/STL, ITH/ITL, or LTH/LTL.
- Search range is inclusive: [broken_swing.pivot_index, mss_break_index].

The selected swing's pivot_index is structural_origin. The swing must already be confirmed at the MSS decision point.

## 1.4 §4.5 — External trend initialization and event classification

External trend starts as None.

| Condition | Event | Resulting external trend |
|---|---|---|
| Break in established trend direction | EXTERNAL_BOS | Unchanged |
| Break against established trend with strong displacement and qualifying catalyst | EXTERNAL_MSS | Set to break direction |
| Break against established trend missing either requirement | EXTERNAL_CHOCH | Retain prior trend |
| First external break from None with strong displacement and qualifying catalyst | EXTERNAL_MSS | Set to break direction |
| First external break from None missing either requirement | EXTERNAL_CHOCH | Remain None |

Boundary reset/rebuild rules in §4.1 apply on every external break, including CHoCH. An informational CHoCH does not establish institutional external direction.

## 1.5 §5.3–§5.4 — Displacement status and ATR safety

Until Kaito approves definitive numerical thresholds, displacement qualification must return an explicit pending/unavailable status and fail closed. Pending/unavailable is not a strong-displacement pass.

The existing 70% body and 1.5 × ATR(14) thresholds remain provisional. FVG is not a mandatory MSS qualification condition.

Zero, unavailable, non-finite, or otherwise invalid ATR/input values must not bypass the range requirement or produce a false pass. No division by zero or infinite quality ratio is permitted. The exact approved numeric rule remains pending in §11.3.

## 1.6 §7.3 — Deterministic active dealing-range leg selection (KT-014)

The displacement-leg schema must expose:
- confirmed_index
- start_pivot_index
- end_pivot_index
- start_price
- end_price
- direction

Magnitude is abs(end_price - start_price).

Select the maximum leg by this total deterministic key:

(leg.confirmed_index, leg.end_pivot_index, leg.magnitude, leg.start_pivot_index, direction_rank)

direction_rank:
- If external_trend is established: matching direction = 1; opposite direction = 0.
- If external_trend is None: bullish = 1; bearish = 0.

This removes insertion-order dependence. All eligible legs must be considered only when confirmed by the decision point.

## 1.7 §6.3–§6.5 — Sweep query and causal rules

Retain the two-forward-candle rejection contract and confirmed_index = sweep_index + 2.

Every sweep query uses an explicit decision_index. Eligible sweeps satisfy sweep_index + 2 <= decision_index and fall within:
[max(0, decision_index - max_sweep_age), decision_index - 2].

Select the most recent qualifying sweep. The pool must be confirmed by sweep_index and must not have been consumed between pool confirmation and sweep_index, excluding the pool-confirmation candle and sweep candle. Prior pool consumption uses wick-crossing semantics.

## 1.8 §7.2 and §7.6 — Typed HTF PD-array state and rejection

The common typed HTF PD-array provider must cover FVG, Order Block, Breaker Block, and Mitigation Block.

For OB/BB/MB, use the full candle wick-to-wick interval [candle.low, candle.high]. No body-only zone toggle is part of this baseline.

Maintain separate facts:
- has_interacted: price overlaps the zone without distal-close invalidation.
- has_rejected: the specified rejection condition is confirmed.
- is_mitigated: the single-use catalyst token has been consumed by confirmed rejection.
- is_valid: the array remains active rather than invalidated.

A tap alone does not consume the catalyst token and does not qualify MSS.

### Two-candle rejection formula

Let t be the first closed HTF candle overlapping the array without distal invalidation. Invalidation is evaluated before rejection on every candle.

Bearish array:
- Non-invalidation at t: close[t] <= array.high. If close[t] > array.high, invalidate immediately.
- Path 1, immediate at t: either close[t] < array.low, OR (close[t] < open[t] AND close[t] <= midpoint).
- If Path 1 fails, Path 2 may confirm at t+1: close[t+1] <= array.high AND (close[t+1] < array.low OR (close[t+1] < open[t+1] AND close[t+1] < close[t])).
- If neither path confirms by close t+1, the interaction expires and cannot qualify retroactively.

Bullish array (mirror):
- Non-invalidation at t: close[t] >= array.low. If close[t] < array.low, invalidate immediately.
- Path 1 at t: either close[t] > array.high, OR (close[t] > open[t] AND close[t] >= midpoint).
- If Path 1 fails, Path 2 at t+1: close[t+1] >= array.low AND (close[t+1] > array.high OR (close[t+1] > open[t+1] AND close[t+1] > close[t])).
- If neither path confirms by close t+1, expire.

Record rejection_confirmed_index as t or t+1. The catalyst becomes available only after the rejection-confirmation candle closes. Confirmed rejection consumes the single-use token.

### OB inversion and Breaker/Mitigation classification

When an OB is invalidated by a distal close, its original lifecycle terminates (is_valid=False). If the failed-swing precondition holds, create a new opposite-direction typed entity inheriting [ob.low, ob.high], with confirmed_index = inversion_index. Never mutate the original OB's direction.

Origin swing:
- Failed bearish OB: most recent eligible confirmed swing high belonging to the displacement leg that created the OB.
- Failed bullish OB: most recent eligible confirmed swing low belonging to the displacement leg that created the OB.
- Require origin_swing.confirmed_index <= ob.confirmed_index.

Breaker classification requires all of:
1. A confirmed LiquiditySweep matching the OB's initial impulse direction: bearish sweep for bearish OB; bullish sweep for bullish OB.
2. abs(sweep.sweep_index - origin_swing.pivot_index) <= 2.
3. sweep.sweep_index <= ob.confirmed_index.
4. sweep.confirmed_index <= inversion_index (with sweep.confirmed_index = sweep.sweep_index + 2).
5. Pool confirmation and prior-consumption eligibility satisfy §6.2 and §6.5.

If every condition is satisfied by inversion_index, classify as BreakerBlock. Otherwise classify as MitigationBlock. Both inherit the original bounds and invert the original OB direction. The original OB remains invalid and is not retyped.

## 1.9 §8.5 — SMT causality

decision_time is the closed timestamp of the primary instrument evaluation candle.

Both primary and reference swings require confirmed_time <= decision_time.

Candidate pivot_time on both instruments must lie in:
[decision_time - smt_lookback_duration, decision_time],
subject to the confirmation-time gate.

Align instruments by UTC timestamps, not raw array indices. Pair corresponding swings only when their pivot timestamps fall within smt_pivot_tolerance of the primary pivot_time. Do not fall back to an unrelated stale swing when no twin exists within tolerance.

Defaults:
- smt_lookback_duration = 300 minutes (5 elapsed UTC hours), strictly > 0.
- smt_pivot_tolerance = 30 minutes, >= 0.
- Both are elapsed UTC timedeltas and must reject booleans/non-duration values.

## 1.10 §3.1–§3.4 — Causal tier metadata

Preserve distinct pivot and confirmation timestamps. The Swing schema must expose all four tier-confirmation fields: confirmed_ith_index, confirmed_itl_index, confirmed_lth_index, and confirmed_ltl_index (each nullable until that tier is achieved). These supplement, and do not replace, confirmed_index/confirmed_time. Promotion timestamps are tier-specific:
- Geometric ITH: confirmed_ith_index = right adjacent STH.confirmed_index.
- Geometric ITL: confirmed_itl_index = right adjacent STL.confirmed_index.
- Geometric LTH: confirmed_lth_index = right adjacent ITH.confirmed_ith_index.
- Geometric LTL: confirmed_ltl_index = right adjacent ITL.confirmed_itl_index.

A downstream consumer must respect the applicable tier-confirmation timestamp, not merely the original pivot confirmation. An LTH may populate ext_high only at confirmed_lth_index when ext_high is None (including cold start) and the LTH has not been broken by that evaluation index. LTL mirrors this rule for ext_low at confirmed_ltl_index. No ordinary STH/STL or unqualified swing may seed an external boundary.

---

# 2. §11.2 — Structure-engine open items

The following previously open decisions are resolved by Kaito approval on 2026-11-23:
- Geometric hierarchy: immediately adjacent confirmed pivots, strict inequality, body-close unbroken check through right-flank confirmation.
- Consecutive external transition identity and mirrored transition behaviour.
- structural_origin tier eligibility and confirmation cutoff.
- Initial external CHoCH leaves external_trend as None.
- Deterministic dealing-range leg sort tuple and tie-breaks.
- SMT UTC duration window, confirmation-time gates, and pivot pairing tolerance.
- Typed HTF PD-array architecture, zone bounds, interaction/rejection/mitigation/validity separation.
- Two-candle HTF rejection formula and confirmation timing.
- Breaker vs Mitigation classification, including explicit sweep.confirmed_index <= inversion_index gate.

Any further edge cases identified by Hermes must be raised as review findings, not silently changed.

---

# 3. Outstanding items retained from Revision 2

## 3.1 §11.1 — Strategy decisions (still pending)

No new strategy rule is inferred by Revision 3. The following remain pending Kaito confirmation:
- Exact H4 swing definition and initial backtest bias.
- ADR period and reachability thresholds.
- Immediate opposing structure blocking rule.
- Daily/H4 POI containment requirement.
- Minimum FVG size and maximum age.
- Which timeframe close invalidates an HTF zone.
- POI waiting timeout.
- Exact entry-model cancellation conditions.
- Final displacement thresholds.
- Stop distance above 10 pips: skip or cap.
- Stop buffer and sweep-wick interpretation.
- Target handling when available liquidity offers less than 1:3.
- Partials, break-even, and trailing.
- Maximum daily loss and spread assumptions.
- Final trade counter and session limits.

## 3.2 §11.3 — Displacement thresholds (still pending)

The existing 70% body and 1.5 × ATR(14) values remain proposals, not approved mandatory criteria. The engine must return an explicit pending/unavailable result and fail closed until Kaito approves the final numerical definition. FVG remains separate from MSS displacement qualification.

---

# 4. Change control and authorization

- MODEL_SPEC v2 remains preserved and unchanged.
- The frozen KT-001–KT-015 audit register remains the official repair baseline.
- This specification remains a proposed review draft until Kaito explicitly approves it.
- No source edits, test edits, test execution, Git mutations, MT5 access, Gate B execution, or Stage 2 are authorized.
- The document does not authorize implementation.
- Hermes must independently review the complete merged Revision 3 for consistency, causality, omissions, and ambiguity.
- Kaito retains final approval authority.

**Historical approval status:** This snapshot predates the Kaito-approved 2026-11-24 supplemental decisions. It is retained for traceability only; the standalone Revision 3 specification and the supplemental record below control.


---

# Supplemental approved decision record — 2026-11-24

**Authority:** Kaito explicitly approved the decisions summarized below. Nova was explicitly authorized to make document-only amendments to the standalone Revision 3 specification and amendment records. This addendum records those decisions; the complete normative wording is in `MODEL_SPEC_v3_REVISION_3_STANDALONE_REVIEW_DRAFT.md`, R3 §§1.11–1.12, base §§5.3–5.4, §6.5, §7.6, §11.2–§11.3, and the KT-004 traceability row.

**Document status:** Incorporated into the standalone specification on 2026-11-24. The supplemental text has not yet received independent Hermes review. No implementation authorization is implied.

## C2 — Equal-price external-transition tie-break — RESOLVED

Select the most recent geometric anchor (`pivot_index`) among equal-price qualified, unbroken LTH/LTL candidates. Bullish `ext_low`: `min(candidates, key=lambda s: (s.price, -s.pivot_index))`. Bearish `ext_high`: `max(candidates, key=lambda s: (s.price, -s.pivot_index))`. The selected anchor is deterministic but is not asserted to have causally authored the breakout.

## Decision 2 — Prior liquidity-pool mitigation — RESOLVED

A prior wick touch consumes the original pool. For intermediate candles `pool.confirmed_index < k < sweep_index`, buy-side is consumed when `high[k] >= pool.price`; sell-side when `low[k] <= pool.price`. Exact equality counts. The original pool is permanently consumed. An intermediate candle is not automatically a replacement pool; it must independently satisfy swing/plateau confirmation rules and have its own confirmation index.

## Decision 3 — SMT causality and pairing — RESOLVED

All four swings (`S1_primary`, `S2_primary`, `S1_ref`, `S2_ref`) must be confirmed by `decision_time` and have pivot times within the inclusive preceding 300-minute UTC window. Unconfirmed live wick raids cannot substitute for S2. Each primary swing receives an unused reference swing within 30 minutes, selected by minimum absolute time delta, then most extreme price for the required kind, then latest pivot time. Reference swings must be distinct and chronological on both instruments. If nearest-time matching violates uniqueness or chronology, no valid pair exists.

## Decision 4 — Breaker Block same-leg sweep linkage — RESOLVED

Replace the temporary two-bar sweep proximity test with a structural leg-interval test. `prior_opposing_swing` is the most recent opposite-side swing preceding `origin_swing` and confirmed no later than it. Require the sweep index between that swing's pivot and `ob.candle_index`; no intervening same-side swing may lie strictly between the sweep and origin pivots and be confirmed by inversion. Sweep confirmation must precede/equal inversion, and pool confirmation/prior-consumption rules must pass. Otherwise classify the inverted OB as a MitigationBlock.

## Decision 5 — KT-004 unified typed HTF PD-array provider — RESOLVED

A unified typed `HTFPDArrayProvider` for FVG, OrderBlock, BreakerBlock, and MitigationBlock is the sole active source for MSS catalyst queries and strategy POI consumption. The legacy standalone PD matrix is retired/bypassed from active paths; no silent fallback is allowed when the typed provider is empty. Future separately authorized implementation must audit legacy consumers, preserve unrelated functionality, and test consistent zone bounds, timestamps, and lifecycle state across both consumers.

## Decision 6 — Displacement measurement architecture — RESOLVED DISPOSITION; NUMERIC CONTRACT OPEN

Option C is approved: 70% body and 1.5 × ATR(14) remain provisional, not mandatory; FVG is not an MSS displacement requirement; `DisplacementStatus.UNAVAILABLE_PENDING` fails closed and cannot satisfy strong displacement. Invalid/unavailable ATR fails closed.

- **6A:** displacement and ATR use the evaluation timeframe; structural-break timeframe is separate; no automatic lower-timeframe promotion to HTF qualification.
- **6B:** hybrid independent single-candle and multi-candle-leg paths. Either can qualify independently; one failing does not invalidate the other; one movement is not double-counted. Leg boundaries/direction/aggregate measurement remain provisional.
- **6C:** use prior Wilder ATR(14) from the evaluation timeframe, available before evaluation candle `i` begins; exclude candle `i`. Initialize with the simple average of the first 14 valid true-range observations, then Wilder smoothing. Fail closed until 14 valid observations are complete.

Still open before numeric approval: exact timeframe-specific thresholds, single-candle body/range measurement, multi-candle leg boundaries and aggregate measurement, and formal valid-true-range / ATR warm-up availability conventions.

## Change-control boundary

These are specification decisions only. They do not authorize source-code edits, test edits or execution, Git mutations, MT5 access, Gate B execution, or Stage 2. Kaito retains final approval authority. Hermes must independently review the supplemental amendments before they are treated as externally reviewed.